"""Shared API schemas and timestamp helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def format_utc_iso(value: datetime) -> str:
    """Format a datetime as UTC ISO-8601 string with trailing Z."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class UTCModel(BaseModel):
    """Base Pydantic model with strict UTC ISO-8601 datetime serialization."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        ser_json_timedelta="iso8601",
    )


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorEnvelope(BaseModel):
    """Canonical error response envelope defined in shared/contracts/api-spec.yaml."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class HealthResponse(BaseModel):
    status: str = Field(default="ok")
    environment: str
    timestamp: str


class ReadinessResponse(BaseModel):
    status: str
    mode: str
    checks: dict[str, str]
