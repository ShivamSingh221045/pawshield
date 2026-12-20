"""Volunteer repository interface and in-memory mock implementation."""

from __future__ import annotations

from typing import Any, Protocol

from app.schemas.enums import VolunteerAvailability
from app.schemas.volunteer import Volunteer


class VolunteerRepository(Protocol):
    """Persistence contract for PawShield volunteer profiles."""

    def upsert_volunteer(self, volunteer: Volunteer) -> Volunteer:
        """Create or update a volunteer profile."""
        ...

    def get_volunteer(self, volunteer_id: str) -> Volunteer | None:
        """Return a volunteer profile by ID, or None if not found."""
        ...

    def list_by_availability(
        self,
        availability: VolunteerAvailability,
    ) -> list[Volunteer]:
        """Return volunteers matching availability (MVP lookup for nearby matching)."""
        ...


class InMemoryVolunteerRepository:
    """Offline mock repository for local development and unit tests."""

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    def upsert_volunteer(self, volunteer: Volunteer) -> Volunteer:
        stored = volunteer.model_dump(mode="json")
        stored["_internal_pk"] = f"VOL#{volunteer.volunteer_id}"
        self._items[volunteer.volunteer_id] = stored
        return self._to_model(stored)

    def get_volunteer(self, volunteer_id: str) -> Volunteer | None:
        raw = self._items.get(volunteer_id)
        if raw is None:
            return None
        return self._to_model(raw)

    def list_by_availability(
        self,
        availability: VolunteerAvailability,
    ) -> list[Volunteer]:
        return [
            self._to_model(item)
            for item in self._items.values()
            if item.get("availability") == availability.value
        ]

    @staticmethod
    def _to_model(raw: dict[str, Any]) -> Volunteer:
        cleaned = {k: v for k, v in raw.items() if not k.startswith("_")}
        return Volunteer.model_validate(cleaned)
