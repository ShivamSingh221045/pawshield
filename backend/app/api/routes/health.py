"""Health and readiness probe endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.common import HealthResponse, ReadinessResponse, format_utc_iso, utc_now

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Basic liveness probe requiring no external dependencies."""
    return HealthResponse(
        status="ok",
        environment=settings.APP_ENV,
        timestamp=format_utc_iso(utc_now()),
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Readiness check")
def readiness_check(settings: Settings = Depends(get_settings)) -> ReadinessResponse:
    """Readiness probe reporting configured mode without exposing secrets."""
    mode = "mock" if settings.USE_MOCK_AWS else "aws"
    return ReadinessResponse(
        status="ready",
        mode=mode,
        checks={
            "config": "ok",
            "aws_mode": mode,
            "auth_mode": settings.AUTH_MODE,
        },
    )
