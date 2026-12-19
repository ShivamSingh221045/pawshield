"""Volunteer profile management and privacy-safe nearby lookup."""

from __future__ import annotations

import logging
import math

from app.core.errors import NotFoundError
from app.repositories.volunteer_repository import VolunteerRepository
from app.schemas.common import utc_now
from app.schemas.enums import VolunteerAvailability
from app.schemas.volunteer import (
    NearbyVolunteerMatch,
    NearbyVolunteersResponse,
    UpsertVolunteerRequest,
    Volunteer,
)

logger = logging.getLogger(__name__)

_EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS-84 coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return _EARTH_RADIUS_KM * c


class VolunteerService:
    """Coordinates volunteer profiles and MVP haversine nearby queries."""

    def __init__(self, *, repository: VolunteerRepository) -> None:
        self._repository = repository

    def upsert_profile(
        self,
        *,
        volunteer_id: str,
        payload: UpsertVolunteerRequest,
    ) -> Volunteer:
        """Create or update profile bound strictly to authenticated volunteer_id."""
        now = utc_now()
        existing = self._repository.get_volunteer(volunteer_id)
        created_at = existing.created_at if existing is not None else now

        volunteer = Volunteer(
            volunteer_id=volunteer_id,
            name=payload.name,
            contact_info=payload.contact_info,
            latitude=payload.latitude,
            longitude=payload.longitude,
            max_radius_km=payload.max_radius_km,
            availability=payload.availability,
            created_at=created_at,
            updated_at=now,
        )
        saved = self._repository.upsert_volunteer(volunteer)
        logger.info(
            "Volunteer profile saved",
            extra={
                "volunteer_id": saved.volunteer_id,
                "availability": saved.availability.value,
            },
        )
        return saved

    def get_my_profile(self, *, volunteer_id: str) -> Volunteer:
        profile = self._repository.get_volunteer(volunteer_id)
        if profile is None:
            raise NotFoundError("Volunteer profile not found")
        return profile

    def find_nearby(
        self,
        *,
        latitude: float,
        longitude: float,
        radius_km: float = 10.0,
    ) -> NearbyVolunteersResponse:
        """Find available volunteers within both query radius_km and their max_radius_km.

        Returns only privacy-safe NearbyVolunteerMatch objects (no contact_info or
        exact home coordinates).
        MVP limitation: queries gsi_availability and computes haversine distances
        in memory; not a scalable geo-index beyond ~10k active volunteers.
        """
        candidates = self._repository.list_by_availability(
            VolunteerAvailability.AVAILABLE
        )
        matches: list[NearbyVolunteerMatch] = []
        for vol in candidates:
            dist = haversine_km(latitude, longitude, vol.latitude, vol.longitude)
            if dist <= radius_km and dist <= vol.max_radius_km:
                matches.append(
                    NearbyVolunteerMatch(
                        volunteer_id=vol.volunteer_id,
                        name=vol.name,
                        distance_km=round(dist, 2),
                        availability=vol.availability,
                    )
                )
        matches.sort(key=lambda m: (m.distance_km, m.volunteer_id))
        return NearbyVolunteersResponse(items=matches)
