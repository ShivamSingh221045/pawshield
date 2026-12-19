"""FastAPI dependency injection providers for settings, auth, AWS clients, and services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, Request

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError, UnauthorizedError
from app.integrations.s3 import (
    InMemoryObjectStorageService,
    ObjectStorageService,
    S3ObjectStorageService,
)
from app.repositories.dynamodb.report_repository import DynamoDBReportRepository
from app.repositories.dynamodb.volunteer_repository import DynamoDBVolunteerRepository
from app.repositories.report_repository import InMemoryReportRepository, ReportRepository
from app.repositories.volunteer_repository import (
    InMemoryVolunteerRepository,
    VolunteerRepository,
)
from app.services.heatmap_service import HeatmapProvider, PlaceholderHeatmapProvider
from app.services.report_service import ReportService
from app.services.volunteer_service import VolunteerService


@dataclass(frozen=True)
class AuthUser:
    """Authenticated caller identity injected into protected endpoints."""

    user_id: str
    role: str = "volunteer"


def get_dynamodb_resource(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Any:
    """Return a cached Boto3 DynamoDB resource when USE_MOCK_AWS=false; None in mock mode."""
    if settings.USE_MOCK_AWS:
        return None
    resource = getattr(request.app.state, "dynamodb_resource", None)
    if resource is None:
        import boto3

        resource = boto3.resource("dynamodb", region_name=settings.AWS_REGION)
        request.app.state.dynamodb_resource = resource
    return resource


def get_s3_client(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Any:
    """Return a cached Boto3 S3 client when USE_MOCK_AWS=false; None in mock mode."""
    if settings.USE_MOCK_AWS:
        return None
    client = getattr(request.app.state, "s3_client", None)
    if client is None:
        import boto3

        client = boto3.client("s3", region_name=settings.AWS_REGION)
        request.app.state.s3_client = client
    return client


def get_report_repository(
    request: Request,
    settings: Settings = Depends(get_settings),
    dynamodb_resource: Any = Depends(get_dynamodb_resource),
) -> ReportRepository:
    """Inject in-memory mock repository locally or DynamoDB repository in AWS mode."""
    if settings.USE_MOCK_AWS:
        repo = getattr(request.app.state, "mock_report_repository", None)
        if repo is None:
            repo = InMemoryReportRepository()
            request.app.state.mock_report_repository = repo
        return repo

    assert settings.REPORTS_TABLE_NAME is not None
    return DynamoDBReportRepository(
        dynamodb_resource=dynamodb_resource,
        table_name=settings.REPORTS_TABLE_NAME,
        status_index_name=settings.REPORTS_STATUS_INDEX_NAME,
    )


def get_object_storage_service(
    request: Request,
    settings: Settings = Depends(get_settings),
    s3_client: Any = Depends(get_s3_client),
) -> ObjectStorageService:
    """Return in-memory mock storage locally or real S3 storage service in AWS mode."""
    if settings.USE_MOCK_AWS:
        storage = getattr(request.app.state, "mock_object_storage", None)
        if storage is None:
            storage = InMemoryObjectStorageService(
                presigned_url_ttl_seconds=settings.PRESIGNED_URL_TTL_SECONDS
            )
            request.app.state.mock_object_storage = storage
        return storage

    assert settings.S3_IMAGES_BUCKET is not None
    return S3ObjectStorageService(
        s3_client=s3_client,
        bucket_name=settings.S3_IMAGES_BUCKET,
        presigned_url_ttl_seconds=settings.PRESIGNED_URL_TTL_SECONDS,
    )


def get_volunteer_repository(
    request: Request,
    settings: Settings = Depends(get_settings),
    dynamodb_resource: Any = Depends(get_dynamodb_resource),
) -> VolunteerRepository:
    """Inject in-memory mock volunteer repo locally or DynamoDB repo in AWS mode."""
    if settings.USE_MOCK_AWS:
        repo = getattr(request.app.state, "mock_volunteer_repository", None)
        if repo is None:
            repo = InMemoryVolunteerRepository()
            request.app.state.mock_volunteer_repository = repo
        return repo

    assert settings.VOLUNTEERS_TABLE_NAME is not None
    return DynamoDBVolunteerRepository(
        dynamodb_resource=dynamodb_resource,
        table_name=settings.VOLUNTEERS_TABLE_NAME,
        availability_index_name=settings.VOLUNTEERS_AVAILABILITY_INDEX_NAME,
    )


def get_volunteer_service(
    repository: VolunteerRepository = Depends(get_volunteer_repository),
) -> VolunteerService:
    """Assemble VolunteerService using injected repository."""
    return VolunteerService(repository=repository)


def get_heatmap_provider() -> HeatmapProvider:
    """Return care-gap heatmap provider (placeholder until Member 3 integration in Phase 5)."""
    return PlaceholderHeatmapProvider()


def get_report_service(
    settings: Settings = Depends(get_settings),
    repository: ReportRepository = Depends(get_report_repository),
    volunteer_repository: VolunteerRepository = Depends(get_volunteer_repository),
    storage_service: ObjectStorageService = Depends(get_object_storage_service),
    heatmap_provider: HeatmapProvider = Depends(get_heatmap_provider),
) -> ReportService:
    """Assemble ReportService using injected dependencies."""
    return ReportService(
        repository=repository,
        volunteer_repository=volunteer_repository,
        storage_service=storage_service,
        heatmap_provider=heatmap_provider,
        allowed_content_types=settings.ALLOWED_IMAGE_CONTENT_TYPES,
        max_image_size_bytes=settings.MAX_IMAGE_SIZE_BYTES,
    )


def get_current_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthUser:
    """Resolve authenticated caller identity according to approved AUTH_MODE.

    Decision D1 is pending team sign-off, so deployed auth modes intentionally
    fail closed instead of trusting arbitrary browser-supplied user IDs.
    """
    if settings.AUTH_MODE == "disabled":
        raise UnauthorizedError(
            "Authentication is not configured yet (Phase 0 decision D1 pending)."
        )

    if settings.AUTH_MODE == "local_dev":
        # Strictly guarded by Settings validator (only permitted when APP_ENV='local').
        if not authorization or not authorization.startswith("Bearer dev-"):
            raise UnauthorizedError("Valid local_dev bearer token required (Bearer dev-<id>).")
        subject = authorization.removeprefix("Bearer dev-").strip()
        if not subject:
            raise UnauthorizedError("Invalid local_dev bearer token.")
        if subject.startswith("admin-"):
            return AuthUser(user_id=subject, role="admin")
        return AuthUser(user_id=subject, role="volunteer")

    # Placeholder fail-closed path until Phase 0 decision D1 (JWT vs Cognito) is approved.
    raise ServiceUnavailableError(
        f"AUTH_MODE '{settings.AUTH_MODE}' verification is awaiting Phase 0 decision D1 approval."
    )
