"""Unit tests for R10 (no webp), R8/D1 (HS256 JWT + SSM), and R4 (CareGapHeatmapProvider)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_report_repository
from app.core.auth import verify_hs256_jwt
from app.core.config import Settings
from app.core.errors import UnauthorizedError
from app.main import create_app
from app.repositories.report_repository import InMemoryReportRepository
from app.schemas.common import utc_now
from app.schemas.enums import ImageContentType, ReportStatus, RiskLevel
from app.schemas.report import Report
from app.services.heatmap_service import CareGapHeatmapProvider


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _sign_hs256(payload: dict, secret: str, *, alg: str = "HS256") -> str:
    header_b64 = _b64url(json.dumps({"alg": alg, "typ": "JWT"}).encode("utf-8"))
    payload_b64 = _b64url(json.dumps(payload).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url(sig)}"


def test_webp_is_removed_from_enum_config_and_api() -> None:
    assert [e.value for e in ImageContentType] == ["image/jpeg", "image/png"]
    settings = Settings()
    assert settings.ALLOWED_IMAGE_CONTENT_TYPES == ["image/jpeg", "image/png"]

    client = TestClient(create_app(settings))
    resp = client.post(
        "/api/v1/reports",
        json={
            "description": "Stray dog",
            "latitude": 26.76,
            "longitude": 83.37,
            "content_type": "image/webp",
            "file_size_bytes": 1024,
        },
    )
    assert resp.status_code == 422


def test_ssm_jwt_secret_parameter_loading() -> None:
    settings = Settings(
        AUTH_MODE="jwt_hs256",
        JWT_SECRET_KEY=None,
        JWT_SECRET_PARAMETER_NAME="/pawshield/dev/jwt-secret",
    )
    ssm_mock = MagicMock()
    ssm_mock.get_parameter.return_value = {"Parameter": {"Value": "super-secret-from-ssm"}}

    assert settings.resolve_jwt_secret(ssm_client=ssm_mock) == "super-secret-from-ssm"
    ssm_mock.get_parameter.assert_called_once_with(
        Name="/pawshield/dev/jwt-secret",
        WithDecryption=True,
    )


def test_verify_hs256_jwt_valid_and_failure_cases() -> None:
    secret = "test-signing-secret"
    now = int(time.time())

    valid = _sign_hs256({"sub": "vol-1", "role": "volunteer", "exp": now + 300}, secret)
    claims = verify_hs256_jwt(valid, secret, now=now)
    assert claims["sub"] == "vol-1"
    assert claims["role"] == "volunteer"

    expired = _sign_hs256({"sub": "vol-1", "exp": now - 10}, secret)
    with pytest.raises(UnauthorizedError):
        verify_hs256_jwt(expired, secret, now=now)

    wrong_sig = _sign_hs256({"sub": "vol-1", "exp": now + 300}, "other-secret")
    with pytest.raises(UnauthorizedError):
        verify_hs256_jwt(wrong_sig, secret, now=now)

    alg_none = _sign_hs256({"sub": "vol-1", "exp": now + 300}, secret, alg="none")
    with pytest.raises(UnauthorizedError):
        verify_hs256_jwt(alg_none, secret, now=now)

    no_exp = _sign_hs256({"sub": "vol-1"}, secret)
    with pytest.raises(UnauthorizedError):
        verify_hs256_jwt(no_exp, secret, now=now)

    no_sub = _sign_hs256({"exp": now + 300}, secret)
    with pytest.raises(UnauthorizedError):
        verify_hs256_jwt(no_sub, secret, now=now)


def test_jwt_hs256_auth_protects_volunteer_endpoint() -> None:
    secret = "local-jwt-test-secret"
    settings = Settings(
        APP_ENV="dev",
        USE_MOCK_AWS=True,
        AUTH_MODE="jwt_hs256",
        JWT_SECRET_KEY=secret,
    )
    client = TestClient(create_app(settings))

    assert client.get("/api/v1/volunteers/me").status_code == 401

    token = _sign_hs256({"sub": "jwt-vol-1", "role": "volunteer", "exp": int(time.time()) + 300}, secret)
    saved = client.post(
        "/api/v1/volunteers",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "JWT Volunteer",
            "latitude": 26.76,
            "longitude": 83.37,
            "max_radius_km": 10,
            "availability": "available",
        },
    )
    assert saved.status_code == 200
    assert saved.json()["volunteer_id"] == "jwt-vol-1"


def test_care_gap_heatmap_provider_maps_hotspots_and_excludes_inactive() -> None:
    repo = InMemoryReportRepository()
    now = utc_now()
    for status, risk in (
        (ReportStatus.OPEN, RiskLevel.CRITICAL),
        (ReportStatus.OPEN, RiskLevel.HIGH),
        (ReportStatus.CLOSED, RiskLevel.CRITICAL),
    ):
        rid = uuid4()
        repo.create_report(
            Report(
                report_id=rid,
                description="Test report",
                latitude=26.76,
                longitude=83.37,
                image_key=f"reports/{rid}/a.jpg",
                status=status,
                risk_level=risk,
                created_at=now,
                updated_at=now,
            )
        )

    captured: list[dict] = []

    def fake_aggregate(items, *, radius_km: float = 2.0):
        captured.extend(items)
        return [
            SimpleNamespace(
                center_latitude=26.7601,
                center_longitude=83.3702,
                report_count=2,
                highest_risk_level="critical",
            )
        ]

    provider = CareGapHeatmapProvider(repository=repo, aggregator=fake_aggregate)
    resp = provider.get_heatmap()
    assert len(captured) == 2  # CLOSED report excluded
    assert len(resp.points) == 1
    pt = resp.points[0]
    assert pt.latitude == 26.7601
    assert pt.longitude == 83.3702
    assert pt.report_count == 2
    assert pt.max_risk_level == RiskLevel.CRITICAL
    assert 0.0 <= pt.intensity <= 1.0


def test_care_gap_heatmap_provider_handles_empty_or_missing_ai_service() -> None:
    repo = InMemoryReportRepository()
    provider = CareGapHeatmapProvider(
        repository=repo,
        aggregator=lambda items, radius_km=2.0: [],
    )
    assert provider.get_heatmap().points == []
