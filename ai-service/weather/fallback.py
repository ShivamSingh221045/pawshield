"""Composite fallback weather provider. Never fabricates weather values."""

from __future__ import annotations

from typing import Sequence

from core.errors import AIServiceError, InvalidCoordinatesError
from core.logging import StructuredLogger
from weather.provider import WeatherFetchOutcome, WeatherProvider


class FallbackWeatherProvider:
    """Tries configured real weather providers in order until one succeeds.

    If all providers fail, re-raises the last error explicitly (never fabricates data).
    Invalid coordinates fail fast without calling fallback providers.
    """

    def __init__(
        self,
        providers: Sequence[WeatherProvider],
        *,
        logger: StructuredLogger | None = None,
    ) -> None:
        if not providers:
            raise ValueError("FallbackWeatherProvider requires at least one provider.")
        self._providers = tuple(providers)
        self._logger = logger

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome:
        last_error: AIServiceError | None = None
        last_outcome: WeatherFetchOutcome | None = None

        for idx, provider in enumerate(self._providers):
            try:
                outcome = provider.get_current_weather(latitude, longitude)
            except InvalidCoordinatesError:
                raise
            except AIServiceError as exc:
                last_error = exc
                if self._logger is not None and idx < len(self._providers) - 1:
                    self._logger.warning(
                        "weather_provider_fallback",
                        provider=type(provider).__name__,
                        error_code=exc.error_code,
                        retryable=exc.retryable,
                    )
                continue

            if outcome.available and outcome.observation is not None:
                return outcome
            last_outcome = outcome
            if self._logger is not None and idx < len(self._providers) - 1:
                self._logger.warning(
                    "weather_provider_fallback",
                    provider=type(provider).__name__,
                    error_code=outcome.error_code or "weather_unavailable",
                )

        if last_error is not None:
            raise last_error
        return last_outcome or WeatherFetchOutcome(
            available=False,
            observation=None,
            error_code="all_weather_providers_unavailable",
            error_message="All configured weather providers returned unavailable.",
            retryable=False,
        )
