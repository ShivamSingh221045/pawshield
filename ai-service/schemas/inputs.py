"""Typed input schemas consumed from Member 2 boundaries and S3 events."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from schemas.enums import AnimalType, ReportStatus, RiskLevel, VolunteerAvailability


def _check_finite(value: float, field_name: str) -> float:
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite number.")
    return value


class ReportContext(BaseModel):
    """Report metadata retrieved via Member 2's approved lookup boundary."""

    model_config = ConfigDict(extra="ignore")

    report_id: str = Field(min_length=1, max_length=128)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    image_key: str = Field(min_length=1, max_length=1024)
    description: str = Field(default="", max_length=2000)
    animal_type: AnimalType = AnimalType.UNKNOWN
    status: ReportStatus = ReportStatus.PROCESSING
    created_at: str | None = None
    updated_at: str | None = None
    expected_content_type: str | None = None
    expected_size_bytes: int | None = Field(default=None, gt=0)

    @field_validator("latitude", "longitude")
    @classmethod
    def _validate_finite_coord(cls, value: float, info: Any) -> float:
        return _check_finite(value, info.field_name)


class CareGapReportInput(BaseModel):
    """Minimal report record accepted by care-gap aggregation."""

    model_config = ConfigDict(extra="ignore")

    report_id: str = Field(min_length=1, max_length=128)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    risk_level: RiskLevel | None = None
    status: ReportStatus = ReportStatus.OPEN
    animal_type: AnimalType = AnimalType.UNKNOWN
    created_at: str | None = None

    @field_validator("latitude", "longitude")
    @classmethod
    def _validate_finite_coord(cls, value: float, info: Any) -> float:
        return _check_finite(value, info.field_name)


class VolunteerRecord(BaseModel):
    """Volunteer record from Member 2 (private fields are stripped in matcher output)."""

    model_config = ConfigDict(extra="ignore")

    volunteer_id: str = Field(min_length=1, max_length=128)
    availability: VolunteerAvailability
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    service_radius_km: float | None = Field(default=None, gt=0.0, le=200.0)
    capabilities: list[str] = Field(default_factory=list)
    display_name: str | None = None
    updated_at: str | None = None

    # Private fields (explicitly excluded from VolunteerMatch output projections)
    email: str | None = None
    phone: str | None = None
    home_address: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _accept_backend_aliases(cls, data: Any) -> Any:
        """Accept canonical backend volunteer field names (`max_radius_km`, `name`) seamlessly."""
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if "service_radius_km" not in normalized and "max_radius_km" in normalized:
            normalized["service_radius_km"] = normalized["max_radius_km"]
        if "display_name" not in normalized and "name" in normalized:
            normalized["display_name"] = normalized["name"]
        return normalized

    @field_validator("latitude", "longitude", "service_radius_km")
    @classmethod
    def _validate_optional_finite(cls, value: float | None, info: Any) -> float | None:
        if value is None:
            return None
        return _check_finite(value, info.field_name)
