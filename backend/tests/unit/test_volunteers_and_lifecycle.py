"""Unit tests for Phase 4 volunteer profiles, nearby lookup, atomic claim, and lifecycle."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from app.api.dependencies import get_report_repository, get_volunteer_repository
from app.core.config import Settings
from app.core.errors import ConflictError
from app.main import create_app
from app.repositories.dynamodb.report_repository import (
    DynamoDBReportRepository,
    to_dynamodb_value,
)
from app.repositories.report_repository import InMemoryReportRepository
from app.repositories.volunteer_repository import InMemoryVolunteerRepository
from app.schemas.enums import ReportStatus, VolunteerAvailability
from app.schemas.report import Report


def _make_client() -> tuple[TestClient, InMemoryReportRepository, InMemoryVolunteerRepository]:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, AUTH_MODE="local_dev")
    app = create_app(settings)
    report_repo = InMemoryReportRepository()
    vol_repo = InMemoryVolunteerRepository()
    app.dependency_overrides[get_report_repository] = lambda: report_repo
    app.dependency_overrides[get_volunteer_repository] = lambda: vol_repo
    return TestClient(app), report_repo, vol_repo


def _seed_report(repo: InMemoryReportRepository, status: ReportStatus = ReportStatus.OPEN) -> Report:
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    return repo.create_report(
        Report(
            report_id=rid,
            description="Stray dog in cold rain",
            latitude=26.7606,
            longitude=83.3732,
            image_key=f"reports/{rid}/abc123.jpg",
            status=status,
            created_at=ts,
            updated_at=ts,
        )
    )


def _register_volunteer(
    client: TestClient,
    token_id: str,
    *,
    name: str = "Asha",
    contact_info: str = "asha@example.org",
    latitude: float = 26.7610,
    longitude: float = 83.3735,
    max_radius_km: float = 10.0,
    availability: str = "available",
) -> dict:
    resp = client.post(
        "/api/v1/volunteers",
        headers={"Authorization": f"Bearer dev-{token_id}"},
        json={
            "name": name,
            "contact_info": contact_info,
            "latitude": latitude,
            "longitude": longitude,
            "max_radius_km": max_radius_km,
            "availability": availability,
        },
    )
    assert resp.status_code == 200
    return resp.json()


def test_volunteer_profile_requires_auth_and_binds_identity() -> None:
    client, _, _ = _make_client()

    unauth = client.get("/api/v1/volunteers/me")
    assert unauth.status_code == 401

    saved = _register_volunteer(client, "vol-1", name="Asha Verma")
    assert saved["volunteer_id"] == "vol-1"
    assert saved["contact_info"] == "asha@example.org"

    me = client.get("/api/v1/volunteers/me", headers={"Authorization": "Bearer dev-vol-1"})
    assert me.status_code == 200
    assert me.json()["name"] == "Asha Verma"


def test_nearby_volunteers_filters_and_hides_private_fields() -> None:
    client, _, _ = _make_client()
    # Very close & available
    _register_volunteer(
        client, "vol-near", name="Near", latitude=26.7610, longitude=83.3735, max_radius_km=5
    )
    # Close but unavailable
    _register_volunteer(
        client,
        "vol-off",
        name="Offline",
        latitude=26.7610,
        longitude=83.3735,
        availability="unavailable",
    )
    # Available but max_radius_km too small (~11 km away with 2 km limit)
    _register_volunteer(
        client, "vol-small-r", name="SmallR", latitude=26.8600, longitude=83.3732, max_radius_km=2
    )

    resp = client.get(
        "/api/v1/volunteers/nearby?latitude=26.7606&longitude=83.3732&radius_km=15",
        headers={"Authorization": "Bearer dev-vol-near"},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    match = items[0]
    assert match["volunteer_id"] == "vol-near"
    assert "contact_info" not in match
    assert "latitude" not in match
    assert "longitude" not in match


def test_competing_claims_allow_only_one_winner() -> None:
    client, report_repo, _ = _make_client()
    report = _seed_report(report_repo, status=ReportStatus.OPEN)
    _register_volunteer(client, "vol-a", name="Vol A")
    _register_volunteer(client, "vol-b", name="Vol B")

    def attempt_claim(vol_id: str) -> int:
        return client.post(
            f"/api/v1/reports/{report.report_id}/claim",
            headers={"Authorization": f"Bearer dev-{vol_id}"},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_claim, ["vol-a", "vol-b"]))

    assert sorted(results) == [200, 409]
    final = report_repo.get_report(report.report_id)
    assert final is not None
    assert final.status == ReportStatus.CLAIMED
    assert final.assigned_volunteer_id in {"vol-a", "vol-b"}


def test_claim_rejects_unregistered_or_unavailable_or_non_open_report() -> None:
    client, report_repo, _ = _make_client()
    open_report = _seed_report(report_repo, status=ReportStatus.OPEN)
    proc_report = _seed_report(report_repo, status=ReportStatus.PROCESSING)

    unregistered = client.post(
        f"/api/v1/reports/{open_report.report_id}/claim",
        headers={"Authorization": "Bearer dev-stranger"},
    )
    assert unregistered.status_code == 403

    _register_volunteer(client, "vol-busy", availability="unavailable")
    busy = client.post(
        f"/api/v1/reports/{open_report.report_id}/claim",
        headers={"Authorization": "Bearer dev-vol-busy"},
    )
    assert busy.status_code == 409

    _register_volunteer(client, "vol-ok", availability="available")
    not_open = client.post(
        f"/api/v1/reports/{proc_report.report_id}/claim",
        headers={"Authorization": "Bearer dev-vol-ok"},
    )
    assert not_open.status_code == 409


def test_status_transition_matrix_and_authorization() -> None:
    client, report_repo, _ = _make_client()
    report = _seed_report(report_repo, status=ReportStatus.OPEN)
    _register_volunteer(client, "vol-owner", name="Owner")
    _register_volunteer(client, "vol-other", name="Other")

    claimed = client.post(
        f"/api/v1/reports/{report.report_id}/claim",
        headers={"Authorization": "Bearer dev-vol-owner"},
    )
    assert claimed.status_code == 200

    # Other volunteer cannot update owner's claimed report
    forbidden = client.patch(
        f"/api/v1/reports/{report.report_id}/status",
        headers={"Authorization": "Bearer dev-vol-other"},
        json={"status": "in_progress"},
    )
    assert forbidden.status_code == 403

    # Owner cannot skip claimed -> rescued
    invalid = client.patch(
        f"/api/v1/reports/{report.report_id}/status",
        headers={"Authorization": "Bearer dev-vol-owner"},
        json={"status": "rescued"},
    )
    assert invalid.status_code == 409

    # Valid path: claimed -> in_progress -> rescued -> closed
    for next_status in ("in_progress", "rescued", "closed"):
        resp = client.patch(
            f"/api/v1/reports/{report.report_id}/status",
            headers={"Authorization": "Bearer dev-vol-owner"},
            json={"status": next_status},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == next_status


def test_release_claimed_report_clears_assignee() -> None:
    client, report_repo, _ = _make_client()
    report = _seed_report(report_repo, status=ReportStatus.OPEN)
    _register_volunteer(client, "vol-1")
    client.post(
        f"/api/v1/reports/{report.report_id}/claim",
        headers={"Authorization": "Bearer dev-vol-1"},
    )

    released = client.patch(
        f"/api/v1/reports/{report.report_id}/status",
        headers={"Authorization": "Bearer dev-vol-1"},
        json={"status": "open", "note": "Unable to reach site"},
    )
    assert released.status_code == 200
    assert released.json()["status"] == "open"
    assert released.json()["assigned_volunteer_id"] is None


def test_failed_report_transition_requires_admin() -> None:
    client, report_repo, _ = _make_client()
    failed = _seed_report(report_repo, status=ReportStatus.FAILED)

    denied = client.patch(
        f"/api/v1/reports/{failed.report_id}/status",
        headers={"Authorization": "Bearer dev-vol-1"},
        json={"status": "closed"},
    )
    assert denied.status_code == 403

    allowed = client.patch(
        f"/api/v1/reports/{failed.report_id}/status",
        headers={"Authorization": "Bearer dev-admin-1"},
        json={"status": "closed"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "closed"


def test_dynamodb_claim_report_uses_conditional_expression() -> None:
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    updated_report = Report(
        report_id=rid,
        description="Dog",
        latitude=26.76,
        longitude=83.37,
        image_key=f"reports/{rid}/a.jpg",
        status=ReportStatus.CLAIMED,
        assigned_volunteer_id="vol-1",
        created_at=ts,
        updated_at=ts,
    )
    table = MagicMock()
    table.update_item.return_value = {
        "Attributes": to_dynamodb_value(updated_report.model_dump(mode="json"))
    }
    resource = MagicMock()
    resource.Table.return_value = table
    repo = DynamoDBReportRepository(
        dynamodb_resource=resource,
        table_name="pawshield-reports",
        status_index_name="gsi_status_created_at",
    )

    result = repo.claim_report(report_id=rid, volunteer_id="vol-1", updated_at=ts)
    assert result.assigned_volunteer_id == "vol-1"
    kwargs = table.update_item.call_args.kwargs
    assert "#status = :open" in kwargs["ConditionExpression"]
    assert "attribute_not_exists(assigned_volunteer_id)" in kwargs["ConditionExpression"]

    table.update_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "race"}},
        "UpdateItem",
    )
    with pytest.raises(ConflictError):
        repo.claim_report(report_id=rid, volunteer_id="vol-2", updated_at=ts)
