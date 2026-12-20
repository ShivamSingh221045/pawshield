"""FastAPI dependency injection providers for settings, auth, AWS clients, and services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, Request

from app.core.auth import verify_hs256_jwt
from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError, UnauthorizedError
from app.integrations.s3 import (
    InMemoryObjectStorageService,
    ObjectStorageService,
    S3ObjectStorageService,
)
from app.repositories.auth_repository import (
    AuthRepository,
    DynamoDBAuthRepository,
    InMemoryAuthRepository,
)
from app.repositories.dynamodb.report_repository import DynamoDBReportRepository
from app.repositories.dynamodb.volunteer_repository import DynamoDBVolunteerRepository
from app.repositories.report_repository import InMemoryReportRepository, ReportRepository
from app.repositories.volunteer_repository import (
    InMemoryVolunteerRepository,
    VolunteerRepository,
)
from app.services.heatmap_service import CareGapHeatmapProvider, HeatmapProvider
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
    """Return a cached regional Boto3 S3 client when USE_MOCK_AWS=false; None in mock mode.

    Forces the regional SigV4 virtual-hosted endpoint (s3.<region>.amazonaws.com)
    so presigned PUT URLs in non-us-east-1 regions (e.g. ap-south-1) never hit a
    307 TemporaryRedirect that breaks browser CORS uploads.
    """
    if settings.USE_MOCK_AWS:
        return None
    client = getattr(request.app.state, "s3_client", None)
    if client is None:
        import boto3
        from botocore.config import Config

        endpoint_url = (
            f"https://s3.{settings.AWS_REGION}.amazonaws.com"
            if settings.AWS_REGION
            else None
        )
        client = boto3.client(
            "s3",
            region_name=settings.AWS_REGION,
            endpoint_url=endpoint_url,
            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
        )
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


def get_heatmap_provider(
    repository: ReportRepository = Depends(get_report_repository),
) -> HeatmapProvider:
    """Return care-gap heatmap adapter bridging reports to ai-service clustering (R4)."""
    return CareGapHeatmapProvider(repository=repository)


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


def get_auth_repository(
    request: Request,
    settings: Settings = Depends(get_settings),
    dynamodb_resource: Any = Depends(get_dynamodb_resource),
) -> AuthRepository:
    """Inject in-memory mock auth repo locally or DynamoDB repo in AWS mode."""
    if settings.USE_MOCK_AWS:
        repo = getattr(request.app.state, "mock_auth_repository", None)
        if repo is None:
            repo = InMemoryAuthRepository()
            request.app.state.mock_auth_repository = repo
        return repo

    assert settings.VOLUNTEERS_TABLE_NAME is not None
    return DynamoDBAuthRepository(
        dynamodb_resource=dynamodb_resource,
        table_name=settings.VOLUNTEERS_TABLE_NAME,
    )


def get_cached_jwt_secret(request: Request, settings: Settings) -> str:
    """Resolve and cache JWT signing secret from env or SSM SecureString (never logged)."""
    cached = getattr(request.app.state, "resolved_jwt_secret", None)
    if isinstance(cached, str) and cached:
        return cached
    secret = settings.resolve_jwt_secret()
    if not secret:
        raise ServiceUnavailableError("JWT signing secret is not configured.")
    request.app.state.resolved_jwt_secret = secret
    return secret


def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthUser:
    """Resolve authenticated caller identity according to approved AUTH_MODE.

    - disabled: fails closed (401)
    - local_dev: accepted ONLY when APP_ENV='local' (guarded by Settings)
    - jwt_hs256: real HMAC-SHA256 JWT verification using env or SSM SecureString secret
    - cognito: deferred for MVP (fails closed with 503 per decision D1)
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

    if settings.AUTH_MODE == "jwt_hs256":
        if not authorization or not authorization.startswith("Bearer "):
            raise UnauthorizedError("Bearer authentication token required.")
        token = authorization.removeprefix("Bearer ").strip()
        secret = get_cached_jwt_secret(request, settings)
        claims = verify_hs256_jwt(token, secret)
        role_claim = claims.get("role", "volunteer")
        role = role_claim if role_claim in {"volunteer", "admin"} else "volunteer"
        return AuthUser(user_id=claims["sub"].strip(), role=role)

    # Cognito intentionally deferred for MVP per decision D1.
    raise ServiceUnavailableError(
        f"AUTH_MODE '{settings.AUTH_MODE}' verification is deferred for MVP (see D1)."
    )
