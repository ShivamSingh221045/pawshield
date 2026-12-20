"""Pure volunteer eligibility filtering and deduplication rules."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from core.errors import InvalidCoordinatesError
from matching.distance import haversine_km
from schemas.enums import VolunteerAvailability
from schemas.inputs import VolunteerRecord


@dataclass(frozen=True)
class EligibleVolunteer:
    volunteer: VolunteerRecord
    distance_km: float


def deduplicate_volunteers(volunteers: Iterable[VolunteerRecord]) -> list[VolunteerRecord]:
    """Deduplicate volunteer records deterministically by volunteer_id (keep latest updated_at)."""
    by_id: dict[str, VolunteerRecord] = {}
    for record in volunteers:
        existing = by_id.get(record.volunteer_id)
        if existing is None:
            by_id[record.volunteer_id] = record
            continue
        existing_ts = existing.updated_at or ""
        candidate_ts = record.updated_at or ""
        if candidate_ts > existing_ts:
            by_id[record.volunteer_id] = record
    return sorted(by_id.values(), key=lambda v: v.volunteer_id)


def evaluate_eligibility(
    volunteer: VolunteerRecord,
    *,
    target_latitude: float,
    target_longitude: float,
    required_capabilities: frozenset[str] = frozenset(),
) -> EligibleVolunteer | None:
    """Return EligibleVolunteer if volunteer satisfies all approved rules, else None."""
    if volunteer.availability != VolunteerAvailability.AVAILABLE:
        return None
    if volunteer.latitude is None or volunteer.longitude is None:
        return None
    if volunteer.service_radius_km is None or not math.isfinite(volunteer.service_radius_km):
        return None
    if volunteer.service_radius_km <= 0.0:
        return None

    if required_capabilities:
        vol_caps = {cap.strip().lower() for cap in volunteer.capabilities if cap.strip()}
        if not required_capabilities.issubset(vol_caps):
            return None

    try:
        distance_km = haversine_km(
            target_latitude,
            target_longitude,
            volunteer.latitude,
            volunteer.longitude,
        )
    except InvalidCoordinatesError:
        return None

    if distance_km > volunteer.service_radius_km:
        return None

    return EligibleVolunteer(volunteer=volunteer, distance_km=distance_km)
