"""Pydantic models for volunteer profiles matching shared/contracts/volunteer-schema.json."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.schemas.common import format_utc_iso
from app.schemas.enums import VolunteerAvailability


class UpsertVolunteerRequest(BaseModel):
    """Request payload for POST /api/v1/volunteers.

    Note: volunteer_id is bound to authenticated identity server-side,
    never accepted from the client request body.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    contact_info: str | None = Field(default=None, max_length=200)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    max_radius_km: float = Field(gt=0.0, le=100.0)
    availability: VolunteerAvailability


class Volunteer(BaseModel):
    """Authenticated volunteer's own profile (includes private contact_info)."""

    model_config = ConfigDict(extra="forbid")

    volunteer_id: str
    name: str
    contact_info: str | None = None
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    max_radius_km: float = Field(gt=0.0, le=100.0)
    availability: VolunteerAvailability
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_dt(self, value: datetime) -> str:
        return format_utc_iso(value)


class NearbyVolunteerMatch(BaseModel):
    """Restricted nearby match payload — excludes contact_info and exact coordinates."""

    model_config = ConfigDict(extra="forbid")

    volunteer_id: str
    name: str
    distance_km: float = Field(ge=0.0)
    availability: VolunteerAvailability


class NearbyVolunteersResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[NearbyVolunteerMatch]
