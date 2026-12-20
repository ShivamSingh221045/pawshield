"""Weather provider protocol, coordinate validation, and local mock provider."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from core.errors import AIServiceError, InvalidCoordinatesError
from schemas.results import WeatherObservation


def validate_coordinates(latitude: float, longitude: float) -> tuple[float, float]:
    """Validate geographic coordinates strictly before calling external weather APIs."""
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        raise InvalidCoordinatesError("Latitude and longitude must be numbers.")
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise InvalidCoordinatesError("Latitude and longitude must be valid numbers.") from exc
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise InvalidCoordinatesError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise InvalidCoordinatesError("Latitude must be between -90 and 90.")
    if not (-180.0 <= lon <= 180.0):
        raise InvalidCoordinatesError("Longitude must be between -180 and 180.")
    return lat, lon


@dataclass(frozen=True)
class WeatherFetchOutcome:
    """Explicit available/unavailable weather retrieval outcome (never fabricated)."""

    available: bool
    observation: WeatherObservation | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False


class WeatherProvider(Protocol):
    """Protocol for replaceable weather provider adapters."""

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome: ...


class MockWeatherProvider:
    """Credential-free mock weather provider for local dev and unit tests."""

    def __init__(
        self,
        observation: WeatherObservation | None = None,
        *,
        raise_error: AIServiceError | None = None,
    ) -> None:
        self._observation = observation
        self._raise_error = raise_error

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome:
        validate_coordinates(latitude, longitude)
        if self._raise_error is not None:
            raise self._raise_error
        if self._observation is None:
            return WeatherFetchOutcome(
                available=False,
                observation=None,
                error_code="weather_unavailable",
                error_message="Mock weather provider configured as unavailable.",
                retryable=False,
            )
        return WeatherFetchOutcome(available=True, observation=self._observation)
