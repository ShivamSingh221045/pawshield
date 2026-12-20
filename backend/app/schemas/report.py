"""Pydantic models for animal rescue reports matching shared/contracts/api-spec.yaml."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.schemas.common import format_utc_iso
from app.schemas.enums import (
    AnimalType,
    ImageContentType,
    ReportStatus,
    RiskLevel,
)


class RekognitionLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=100.0)


class WeatherSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature_c: float | None
    condition: str = Field(min_length=1)
    precipitation: float | None = Field(default=None, ge=0.0)


class CreateReportRequest(BaseModel):
    """Public request payload for POST /api/v1/reports.

    extra='forbid' prevents clients from injecting AI outputs, risk scores,
    assigned volunteer IDs, S3 keys, or privileged status values.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    description: str = Field(min_length=1, max_length=1000)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    content_type: ImageContentType
    # Upper size bound is enforced centrally via Settings.MAX_IMAGE_SIZE_BYTES
    # in ReportService (create_report + HeadObject verification in confirm_upload).
    file_size_bytes: int = Field(ge=1)


class CreateReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: UUID
    image_key: str
    upload_url: str
    expires_in_seconds: int = Field(ge=1)
    status: ReportStatus


class ConfirmUploadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: UUID
    status: ReportStatus


class Report(BaseModel):
    """Canonical public report representation matching report-schema.json."""

    model_config = ConfigDict(extra="forbid")

    report_id: UUID
    description: str
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    image_key: str = Field(pattern=r"^reports/[0-9a-fA-F-]+/.+$")
    image_url: str | None = None
    animal_type: AnimalType = AnimalType.UNKNOWN
    rekognition_labels: list[RekognitionLabel] = Field(default_factory=list)
    weather: WeatherSnapshot | None = None
    vulnerability_score: int | None = Field(default=None, ge=0, le=100)
    risk_level: RiskLevel | None = None
    status: ReportStatus = ReportStatus.PROCESSING
    assigned_volunteer_id: str | None = None
    processing_error: str | None = None
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_dt(self, value: datetime) -> str:
        return format_utc_iso(value)


class ReportListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[Report]
    next_token: str | None = None


class HeatmapPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    intensity: float = Field(ge=0.0, le=1.0)
    report_count: int = Field(ge=1)
    max_risk_level: RiskLevel


class HeatmapResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: list[HeatmapPoint]
    generated_at: datetime

    @field_serializer("generated_at")
    def serialize_dt(self, value: datetime) -> str:
        return format_utc_iso(value)


class UpdateStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: ReportStatus
    note: str | None = Field(default=None, max_length=500)
