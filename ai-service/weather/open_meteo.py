"""Open-Meteo weather adapter (keyless fallback/alternate provider).

Uses Python stdlib urllib by default (zero extra dependency) and fetches:
- current temperature, apparent_temperature (feels-like), precipitation, wind speed,
  humidity, and WMO weather code
- optional daily minimum temperature (`forecast_min_temp_c`) for winter triage context

NEVER fabricates weather values on failure.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any, Callable, Mapping
from urllib.parse import urlencode

from core.errors import WeatherProviderError, WeatherRateLimitError, WeatherTimeoutError
from schemas.results import WeatherObservation
from weather.openweathermap import HttpGetCallable, _default_http_get
from weather.provider import WeatherFetchOutcome, validate_coordinates

# WMO weather interpretation codes mapped to conservative lowercase conditions.
_WMO_CODE_MAP: dict[int, str] = {
    0: "clear",
    1: "mainly_clear",
    2: "partly_cloudy",
    3: "cloudy",
    45: "fog",
    48: "freezing_fog",
    51: "drizzle",
    53: "drizzle",
    55: "drizzle",
    56: "freezing_drizzle",
    57: "freezing_drizzle",
    61: "rain",
    63: "rain",
    65: "heavy_rain",
    66: "freezing_rain",
    67: "freezing_rain",
    71: "snow",
    73: "snow",
    75: "heavy_snow",
    77: "snow",
    80: "rain",
    81: "rain",
    82: "heavy_rain",
    85: "snow",
    86: "heavy_snow",
    95: "thunderstorm",
    96: "thunderstorm",
    99: "thunderstorm",
}


def _opt_finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if math.isfinite(val) else None


def _normalize_open_meteo_payload(payload: Mapping[str, Any]) -> WeatherObservation:
    current = payload.get("current")
    if not isinstance(current, Mapping):
        raise WeatherProviderError("Open-Meteo response missing required 'current' block.")

    temp = _opt_finite_float(current.get("temperature_2m"))
    if temp is None:
        raise WeatherProviderError("Open-Meteo response missing valid 'current.temperature_2m'.")

    feels_like = _opt_finite_float(current.get("apparent_temperature"))

    precip_raw = _opt_finite_float(current.get("precipitation"))
    precip_reported = precip_raw is not None
    precipitation = max(precip_raw, 0.0) if precip_raw is not None else 0.0

    raw_code = current.get("weather_code")
    if isinstance(raw_code, int) and not isinstance(raw_code, bool):
        condition = _WMO_CODE_MAP.get(raw_code, "unknown")
    else:
        condition = "unknown"

    wind_speed = _opt_finite_float(current.get("wind_speed_10m"))
    wind_speed_kmh = round(max(wind_speed, 0.0), 2) if wind_speed is not None else None

    humidity_raw = _opt_finite_float(current.get("relative_humidity_2m"))
    humidity_pct = round(humidity_raw, 1) if (humidity_raw is not None and 0.0 <= humidity_raw <= 100.0) else None

    forecast_min_temp_c: float | None = None
    daily = payload.get("daily")
    if isinstance(daily, Mapping):
        mins = daily.get("temperature_2m_min")
        if isinstance(mins, list) and mins:
            parsed_min = _opt_finite_float(mins[0])
            if parsed_min is not None:
                forecast_min_temp_c = round(parsed_min, 2)

    observed_at: str | None = None
    raw_time = current.get("time")
    if isinstance(raw_time, str) and raw_time.strip():
        ts = raw_time.strip()
        observed_at = ts if ts.endswith("Z") else f"{ts}:00Z" if len(ts) == 16 else ts

    return WeatherObservation(
        temperature_c=round(temp, 2),
        condition=condition,
        precipitation=round(precipitation, 2),
        feels_like_c=round(feels_like, 2) if feels_like is not None else None,
        forecast_min_temp_c=forecast_min_temp_c,
        precipitation_reported=precip_reported,
        wind_speed_kmh=wind_speed_kmh,
        humidity_pct=humidity_pct,
        data_source_type="current",
        provider="open_meteo",
        observed_at=observed_at,
    )


class OpenMeteoAdapter:
    """Fetches current weather + optional daily min forecast from Open-Meteo (no API key)."""

    def __init__(
        self,
        *,
        base_url: str = "https://api.open-meteo.com/v1/forecast",
        timeout_seconds: float = 5.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.25,
        http_get: HttpGetCallable | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._base_url = base_url.rstrip("?")
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._http_get = http_get or _default_http_get
        self._sleep_fn = sleep_fn

    def _build_url(self, latitude: float, longitude: float) -> str:
        query = urlencode(
            {
                "latitude": f"{latitude:.6f}",
                "longitude": f"{longitude:.6f}",
                "current": (
                    "temperature_2m,apparent_temperature,precipitation,"
                    "weather_code,wind_speed_10m,relative_humidity_2m"
                ),
                "daily": "temperature_2m_min",
                "forecast_days": "1",
                "timezone": "UTC",
                "wind_speed_unit": "kmh",
            }
        )
        return f"{self._base_url}?{query}"

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome:
        lat, lon = validate_coordinates(latitude, longitude)
        url = self._build_url(lat, lon)
        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                status, body = self._http_get(url, self._timeout_seconds)
            except (WeatherTimeoutError, WeatherProviderError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    self._sleep_fn(self._backoff_seconds * (2**attempt))
                    continue
                raise

            if status == 200:
                try:
                    payload = json.loads(body)
                except json.JSONDecodeError as exc:
                    raise WeatherProviderError("Open-Meteo returned invalid JSON.") from exc
                if not isinstance(payload, Mapping):
                    raise WeatherProviderError("Open-Meteo returned unexpected payload shape.")
                return WeatherFetchOutcome(
                    available=True,
                    observation=_normalize_open_meteo_payload(payload),
                )

            if status == 429:
                last_error = WeatherRateLimitError("Open-Meteo rate limit exceeded (HTTP 429).")
                if attempt < self._max_retries:
                    self._sleep_fn(self._backoff_seconds * (2**attempt))
                    continue
                raise last_error

            if 500 <= status <= 599:
                last_error = WeatherProviderError(f"Open-Meteo server error (HTTP {status}).")
                if attempt < self._max_retries:
                    self._sleep_fn(self._backoff_seconds * (2**attempt))
                    continue
                raise last_error

            raise WeatherProviderError(
                f"Open-Meteo returned HTTP {status}.",
                retryable=False,
            )

        raise WeatherProviderError(f"Open-Meteo retrieval failed: {last_error}")
