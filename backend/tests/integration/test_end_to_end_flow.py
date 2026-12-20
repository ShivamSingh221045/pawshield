"""Offline end-to-end integration test covering the full PawShield backend flow."""

from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_object_storage_service,
    get_report_repository,
    get_volunteer_repository,
)
from app.core.config import Settings
from app.integrations.s3 import InMemoryObjectStorageService
from app.main import create_app
from app.repositories.report_repository import InMemoryReportRepository
from app.repositories.volunteer_repository import InMemoryVolunteerRepository
from app.services.processing_service import ProcessingResultService


def test_full_end_to_end_backend_flow_with_mocks() -> None:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, AUTH_MODE="local_dev")
    app = create_app(settings)
    report_repo = InMemoryReportRepository()
    vol_repo = InMemoryVolunteerRepository()
    storage = InMemoryObjectStorageService(presigned_url_ttl_seconds=300)

    app.dependency_overrides[get_report_repository] = lambda: report_repo
    app.dependency_overrides[get_volunteer_repository] = lambda: vol_repo
    app.dependency_overrides[get_object_storage_service] = lambda: storage

    client = TestClient(app)

    # 1. Public user submits report metadata
    create_resp = client.post(
        "/api/v1/reports",
        json={
            "description": "Stray dog shivering under bus stop",
            "latitude": 26.7606,
            "longitude": 83.3732,
            "content_type": "image/jpeg",
            "file_size_bytes": 123456,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    report_id = created["report_id"]
    image_key = created["image_key"]
    assert created["status"] == "processing"

    # 2. Simulated direct browser PUT to private S3
    storage.put_mock_object(
        image_key=image_key,
        content_type="image/jpeg",
        content_length=123456,
    )

    # 3. Confirm upload verifies object without marking AI complete
    confirm_resp = client.post(f"/api/v1/reports/{report_id}/confirm-upload")
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["status"] == "processing"

    # 4. Member 3 AI processing result persisted idempotently
    processor = ProcessingResultService(repository=report_repo)
    outcome = processor.apply_result(
        {
            "report_id": report_id,
            "animal_type": "dog",
            "rekognition_labels": [{"name": "Dog", "confidence": 98.5}],
            "weather": {"temperature_c": 4.0, "condition": "cold", "precipitation": 0},
            "vulnerability_score": 88,
            "risk_level": "critical",
            "processing_status": "completed",
        }
    )
    assert outcome.outcome == "applied"
    assert outcome.report.status.value == "open"

    # 5. Late duplicate confirm-upload does not regress status
    repeat_confirm = client.post(f"/api/v1/reports/{report_id}/confirm-upload")
    assert repeat_confirm.status_code == 200
    assert repeat_confirm.json()["status"] == "open"

    # 6. Public list & heatmap endpoints respond with contract shape
    list_resp = client.get("/api/v1/reports?status=open&risk_level=critical")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["items"]) == 1

    heatmap_resp = client.get("/api/v1/reports/heatmap?status=open")
    assert heatmap_resp.status_code == 200
    assert "points" in heatmap_resp.json()

    # 7. Two volunteers register; nearby hides private contact/location
    for vid, name in (("vol-1", "Asha"), ("vol-2", "Rohan")):
        reg = client.post(
            "/api/v1/volunteers",
            headers={"Authorization": f"Bearer dev-{vid}"},
            json={
                "name": name,
                "contact_info": f"{vid}@example.org",
                "latitude": 26.7610,
                "longitude": 83.3735,
                "max_radius_km": 10,
                "availability": "available",
            },
        )
        assert reg.status_code == 200

    nearby = client.get(
        "/api/v1/volunteers/nearby?latitude=26.7606&longitude=83.3732&radius_km=5",
        headers={"Authorization": "Bearer dev-vol-1"},
    )
    assert nearby.status_code == 200
    assert len(nearby.json()["items"]) == 2
    for match in nearby.json()["items"]:
        assert "contact_info" not in match
        assert "latitude" not in match
        assert "longitude" not in match

    # 8. Atomic claim: first volunteer succeeds, second gets 409 Conflict
    c1 = client.post(
        f"/api/v1/reports/{report_id}/claim",
        headers={"Authorization": "Bearer dev-vol-1"},
    )
    c2 = client.post(
        f"/api/v1/reports/{report_id}/claim",
        headers={"Authorization": "Bearer dev-vol-2"},
    )
    assert c1.status_code == 200
    assert c2.status_code == 409

    # 9. Duplicate late AI event cannot overwrite claimed report
    late_ai = processor.apply_result(
        {
            "report_id": report_id,
            "animal_type": "cat",
            "rekognition_labels": [],
            "weather": None,
            "vulnerability_score": 10,
            "risk_level": "low",
            "processing_status": "failed",
        }
    )
    assert late_ai.outcome == "skipped_already_processed"
    assert late_ai.report.status.value == "claimed"

    # 10. Assigned volunteer advances lifecycle to closed
    for next_status in ("in_progress", "rescued", "closed"):
        upd = client.patch(
            f"/api/v1/reports/{report_id}/status",
            headers={"Authorization": "Bearer dev-vol-1"},
            json={"status": next_status},
        )
        assert upd.status_code == 200
        assert upd.json()["status"] == next_status

    final = client.get(f"/api/v1/reports/{report_id}")
    assert final.status_code == 200
    assert final.json()["status"] == "closed"
    assert final.json()["assigned_volunteer_id"] == "vol-1"
