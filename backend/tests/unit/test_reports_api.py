"""Unit tests for Phase 2 report API routes using the in-memory mock repository."""

from datetime import datetime, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import get_report_repository
from app.core.config import Settings
from app.main import create_app
from app.repositories.report_repository import InMemoryReportRepository
from app.schemas.enums import AnimalType, ReportStatus, RiskLevel
from app.schemas.report import Report


def _make_client() -> tuple[TestClient, InMemoryReportRepository]:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True)
    app = create_app(settings)
    repo = InMemoryReportRepository()
    app.dependency_overrides[get_report_repository] = lambda: repo
    return TestClient(app), repo


def _valid_payload(**overrides) -> dict:
    base = {
        "description": "Stray dog shivering near station",
        "latitude": 26.7606,
        "longitude": 83.3732,
        "content_type": "image/jpeg",
        "file_size_bytes": 245760,
    }
    base.update(overrides)
    return base


def test_create_and_get_report_lifecycle() -> None:
    client, _ = _make_client()

    create_resp = client.post("/api/v1/reports", json=_valid_payload())
    assert create_resp.status_code == 201
    created = create_resp.json()
    report_id = created["report_id"]
    assert created["status"] == "processing"
    assert created["image_key"].startswith(f"reports/{report_id}/")
    assert created["image_key"].endswith(".jpg")
    assert created["expires_in_seconds"] == 300
    assert created["upload_url"].startswith("https://mock-s3.local/reports/")

    get_resp = client.get(f"/api/v1/reports/{report_id}")
    assert get_resp.status_code == 200
    detail = get_resp.json()
    assert detail["report_id"] == report_id
    assert detail["status"] == "processing"
    assert detail["animal_type"] == "unknown"
    assert detail["rekognition_labels"] == []
    assert detail["weather"] is None
    assert detail["vulnerability_score"] is None
    assert detail["risk_level"] is None
    assert detail["assigned_volunteer_id"] is None
    assert "_internal_pk" not in detail
    assert detail["created_at"].endswith("Z")
    assert detail["updated_at"].endswith("Z")


def test_create_report_rejects_client_injected_ai_and_status_fields() -> None:
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/reports",
        json=_valid_payload(
            vulnerability_score=99,
            risk_level="critical",
            status="open",
            assigned_volunteer_id="vol-evil",
        ),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_create_report_rejects_file_exceeding_configured_max_size() -> None:
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/reports",
        json=_valid_payload(file_size_bytes=10_485_761),
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bad_request"


def test_get_missing_report_returns_404_error_envelope() -> None:
    client, _ = _make_client()
    resp = client.get(f"/api/v1/reports/{uuid4()}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_failed_report_remains_explicitly_failed() -> None:
    client, repo = _make_client()
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    repo.create_report(
        Report(
            report_id=rid,
            description="Corrupt image upload",
            latitude=26.76,
            longitude=83.37,
            image_key=f"reports/{rid}/image.png",
            status=ReportStatus.FAILED,
            processing_error="Rekognition rejected image format",
            created_at=ts,
            updated_at=ts,
        )
    )

    resp = client.get(f"/api/v1/reports/{rid}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "failed"
    assert body["processing_error"] == "Rekognition rejected image format"


def test_list_reports_filters_and_paginates() -> None:
    client, repo = _make_client()
    for i in range(5):
        rid = uuid4()
        ts = datetime(2026, 12, 19, 18, i, 0, tzinfo=timezone.utc)
        repo.create_report(
            Report(
                report_id=rid,
                description=f"Report {i}",
                latitude=26.76,
                longitude=83.37,
                image_key=f"reports/{rid}/image.jpg",
                animal_type=AnimalType.DOG,
                status=ReportStatus.OPEN if i < 4 else ReportStatus.PROCESSING,
                risk_level=RiskLevel.CRITICAL if i % 2 == 0 else RiskLevel.LOW,
                created_at=ts,
                updated_at=ts,
            )
        )

    page1 = client.get("/api/v1/reports?status=open&limit=2")
    assert page1.status_code == 200
    data1 = page1.json()
    assert len(data1["items"]) == 2
    assert data1["next_token"] is not None
    assert data1["items"][0]["description"] == "Report 3"
    assert data1["items"][1]["description"] == "Report 2"

    page2 = client.get(
        f"/api/v1/reports?status=open&limit=2&next_token={data1['next_token']}"
    )
    assert page2.status_code == 200
    data2 = page2.json()
    assert len(data2["items"]) == 2
    assert data2["next_token"] is None
    assert data2["items"][0]["description"] == "Report 1"
    assert data2["items"][1]["description"] == "Report 0"

    filtered = client.get("/api/v1/reports?status=open&risk_level=critical")
    assert filtered.status_code == 200
    assert len(filtered.json()["items"]) == 2


def test_list_reports_rejects_invalid_token_and_limit() -> None:
    client, _ = _make_client()
    bad_token = client.get("/api/v1/reports?next_token=!!!not-a-token!!!")
    assert bad_token.status_code == 400
    assert bad_token.json()["error"]["code"] == "bad_request"

    bad_limit = client.get("/api/v1/reports?limit=500")
    assert bad_limit.status_code == 422
    assert bad_limit.json()["error"]["code"] == "validation_error"


def test_heatmap_route_returns_contract_shape_without_uuid_collision() -> None:
    client, _ = _make_client()
    resp = client.get("/api/v1/reports/heatmap?status=open&risk_level=critical")
    assert resp.status_code == 200
    body = resp.json()
    assert body["points"] == []
    assert body["generated_at"].endswith("Z")
