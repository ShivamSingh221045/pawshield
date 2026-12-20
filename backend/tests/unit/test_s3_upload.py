"""Unit tests for Phase 3 private S3 presigned upload & confirm-upload workflow."""

from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from app.api.dependencies import get_object_storage_service, get_report_repository
from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.integrations.s3 import InMemoryObjectStorageService, S3ObjectStorageService
from app.main import create_app
from app.repositories.report_repository import InMemoryReportRepository
from app.schemas.enums import ImageContentType, ReportStatus
from app.schemas.report import Report


def _make_client() -> tuple[TestClient, InMemoryReportRepository, InMemoryObjectStorageService]:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, PRESIGNED_URL_TTL_SECONDS=300)
    app = create_app(settings)
    repo = InMemoryReportRepository()
    storage = InMemoryObjectStorageService(presigned_url_ttl_seconds=300)
    app.dependency_overrides[get_report_repository] = lambda: repo
    app.dependency_overrides[get_object_storage_service] = lambda: storage
    return TestClient(app), repo, storage


def _create_sample_report(client: TestClient, content_type: str = "image/jpeg") -> dict:
    resp = client.post(
        "/api/v1/reports",
        json={
            "description": "Stray dog shivering",
            "latitude": 26.7606,
            "longitude": 83.3732,
            "content_type": content_type,
            "file_size_bytes": 102400,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_s3_presigned_put_binds_bucket_key_content_type_and_no_acl() -> None:
    s3_mock = MagicMock()
    s3_mock.generate_presigned_url.return_value = (
        "https://pawshield-images.s3.amazonaws.com/reports/1/abc.jpg?X-Amz-Signature=sig"
    )
    svc = S3ObjectStorageService(
        s3_client=s3_mock,
        bucket_name="pawshield-images",
        presigned_url_ttl_seconds=180,
    )

    url, ttl = svc.generate_upload_url(
        image_key="reports/1/abc.jpg",
        content_type=ImageContentType.JPEG,
        file_size_bytes=5000,
    )
    assert ttl == 180
    assert url.startswith("https://pawshield-images.s3.amazonaws.com/")
    kwargs = s3_mock.generate_presigned_url.call_args.kwargs
    assert kwargs["ClientMethod"] == "put_object"
    assert kwargs["HttpMethod"] == "PUT"
    assert kwargs["ExpiresIn"] == 180
    assert kwargs["Params"] == {
        "Bucket": "pawshield-images",
        "Key": "reports/1/abc.jpg",
        "ContentType": "image/jpeg",
    }
    assert "ACL" not in kwargs["Params"]


def test_s3_head_object_handles_404_and_errors() -> None:
    s3_mock = MagicMock()
    s3_mock.head_object.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
        "HeadObject",
    )
    svc = S3ObjectStorageService(s3_client=s3_mock, bucket_name="b")
    assert svc.head_object(image_key="reports/1/missing.jpg") is None

    s3_mock.head_object.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "Denied"}, "ResponseMetadata": {"HTTPStatusCode": 403}},
        "HeadObject",
    )
    with pytest.raises(ServiceUnavailableError):
        svc.head_object(image_key="reports/1/denied.jpg")


def test_s3_presign_error_raises_service_unavailable() -> None:
    s3_mock = MagicMock()
    s3_mock.generate_presigned_url.side_effect = ClientError(
        {"Error": {"Code": "InternalError", "Message": "boom"}},
        "PutObject",
    )
    svc = S3ObjectStorageService(s3_client=s3_mock, bucket_name="b")
    with pytest.raises(ServiceUnavailableError):
        svc.generate_upload_url(
            image_key="reports/1/a.jpg",
            content_type=ImageContentType.JPEG,
            file_size_bytes=100,
        )


def test_confirm_upload_succeeds_and_is_idempotent_without_completing_ai() -> None:
    client, _, storage = _make_client()
    created = _create_sample_report(client, "image/jpeg")
    storage.put_mock_object(
        image_key=created["image_key"],
        content_type="image/jpeg",
        content_length=102400,
    )

    first = client.post(f"/api/v1/reports/{created['report_id']}/confirm-upload")
    assert first.status_code == 200
    assert first.json() == {
        "report_id": created["report_id"],
        "status": "processing",
    }

    second = client.post(f"/api/v1/reports/{created['report_id']}/confirm-upload")
    assert second.status_code == 200
    assert second.json()["status"] == "processing"


def test_confirm_upload_rejects_missing_object() -> None:
    client, _, _ = _make_client()
    created = _create_sample_report(client)
    resp = client.post(f"/api/v1/reports/{created['report_id']}/confirm-upload")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"


def test_confirm_upload_rejects_mismatched_content_type_and_oversized_object() -> None:
    client, _, storage = _make_client()
    created = _create_sample_report(client, "image/jpeg")

    storage.put_mock_object(
        image_key=created["image_key"],
        content_type="image/png",
        content_length=1024,
    )
    bad_type = client.post(f"/api/v1/reports/{created['report_id']}/confirm-upload")
    assert bad_type.status_code == 409

    storage.put_mock_object(
        image_key=created["image_key"],
        content_type="image/jpeg",
        content_length=10_485_761,
    )
    too_big = client.post(f"/api/v1/reports/{created['report_id']}/confirm-upload")
    assert too_big.status_code == 409


def test_confirm_upload_does_not_regress_already_processed_report() -> None:
    client, repo, _ = _make_client()
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    repo.create_report(
        Report(
            report_id=rid,
            description="Already processed by S3 event",
            latitude=26.76,
            longitude=83.37,
            image_key=f"reports/{rid}/abc123.jpg",
            status=ReportStatus.OPEN,
            created_at=ts,
            updated_at=ts,
        )
    )

    resp = client.post(f"/api/v1/reports/{rid}/confirm-upload")
    assert resp.status_code == 200
    assert resp.json()["status"] == "open"


def test_confirm_upload_missing_report_returns_404() -> None:
    client, _, _ = _make_client()
    resp = client.post(f"/api/v1/reports/{uuid4()}/confirm-upload")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_presigned_download_url_populated_on_read_without_acl() -> None:
    s3_mock = MagicMock()
    s3_mock.generate_presigned_url.return_value = (
        "https://pawshield-images.s3.ap-south-1.amazonaws.com/reports/1/abc.jpg?X-Amz-Signature=sig"
    )
    svc = S3ObjectStorageService(
        s3_client=s3_mock,
        bucket_name="pawshield-images",
        presigned_url_ttl_seconds=180,
    )
    dl_url = svc.generate_download_url(image_key="reports/1/abc.jpg")
    assert dl_url is not None
    kwargs = s3_mock.generate_presigned_url.call_args.kwargs
    assert kwargs["ClientMethod"] == "get_object"
    assert kwargs["HttpMethod"] == "GET"
    assert kwargs["ExpiresIn"] == 180
    assert kwargs["Params"] == {"Bucket": "pawshield-images", "Key": "reports/1/abc.jpg"}

    client, _, storage = _make_client()
    created = _create_sample_report(client, "image/jpeg")
    storage.put_mock_object(
        image_key=created["image_key"],
        content_type="image/jpeg",
        content_length=102400,
    )
    detail = client.get(f"/api/v1/reports/{created['report_id']}").json()
    assert detail["image_url"] == f"https://mock-s3.local/{created['image_key']}"
    listed = client.get("/api/v1/reports").json()["items"]
    assert listed[0]["image_url"] == f"https://mock-s3.local/{created['image_key']}"
