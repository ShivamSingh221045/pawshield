"""OpenWeatherMap adapter (current weather) with timeout and bounded retry.

Uses Python stdlib urllib by default to keep Lambda deployment packages minimal.
NEVER logs API keys (`appid`) and NEVER fabricates weather values on failure.
"""

from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core.errors import (
    WeatherConfigurationError,
    WeatherProviderError,
    WeatherRateLimitError,
    WeatherTimeoutError,
)
from schemas.results import WeatherObservation
from weather.provider import WeatherFetchOutcome, validate_coordinates

HttpGetCallable = Callable[[str, float], tuple[int, str]]


def _default_http_get(url: str, timeout_seconds: float) -> tuple[int, str]:
    req = Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urlopen(req, timeout=timeout_seconds) as resp:
            status = int(getattr(resp, "status", 200))
            body = resp.read().decode("utf-8")
            return status, body
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return int(exc.code), body
    except TimeoutError as exc:
        raise WeatherTimeoutError("Weather provider request timed out.") from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise WeatherTimeoutError("Weather provider request timed out.") from exc
        raise WeatherProviderError(f"Weather provider network error ({type(exc.reason).__name__}).") from exc


def _extract_precipitation_mm(payload: Mapping[str, Any]) -> tuple[float, bool]:
    """Extract 1h rain + snow volume in mm/h; record whether payload reported keys."""
    reported = False
    total = 0.0
    for key in ("rain", "snow"):
        section = payload.get(key)
        if isinstance(section, Mapping):
            val = section.get("1h", section.get("3h"))
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                reported = True
                if key == "rain" and "1h" not in section and "3h" in section:
                    total += float(val) / 3.0
                elif key == "snow" and "1h" not in section and "3h" in section:
                    total += float(val) / 3.0
                else:
                    total += float(val)
    return round(max(total, 0.0), 2), reported


def _normalize_openweathermap_payload(payload: Mapping[str, Any]) -> WeatherObservation:
    main = payload.get("main")
    if not isinstance(main, Mapping) or "temp" not in main:
        raise WeatherProviderError("Weather response missing required 'main.temp' field.")
    temp = main.get("temp")
    if isinstance(temp, bool) or not isinstance(temp, (int, float)) or not math.isfinite(float(temp)):
        raise WeatherProviderError("Weather response contains invalid temperature value.")

    weather_list = payload.get("weather")
    condition = "unknown"
    if isinstance(weather_list, list) and weather_list and isinstance(weather_list[0], Mapping):
        raw_cond = weather_list[0].get("main") or weather_list[0].get("description")
        if isinstance(raw_cond, str) and raw_cond.strip():
            condition = raw_cond.strip().lower()

    precipitation, precip_reported = _extract_precipitation_mm(payload)

    wind_speed_kmh: float | None = None
    wind = payload.get("wind")
    if isinstance(wind, Mapping):
        speed_ms = wind.get("speed")
        if isinstance(speed_ms, (int, float)) and not isinstance(speed_ms, bool) and math.isfinite(float(speed_ms)):
            wind_speed_kmh = round(max(float(speed_ms), 0.0) * 3.6, 2)

    humidity_pct: float | None = None
    humidity = main.get("humidity")
    if isinstance(humidity, (int, float)) and not isinstance(humidity, bool) and math.isfinite(float(humidity)):
        if 0.0 <= float(humidity) <= 100.0:
            humidity_pct = round(float(humidity), 1)

    feels_like_c: float | None = None
    feels_like_raw = main.get("feels_like")
    if (
        isinstance(feels_like_raw, (int, float))
        and not isinstance(feels_like_raw, bool)
        and math.isfinite(float(feels_like_raw))
    ):
        feels_like_c = round(float(feels_like_raw), 2)

    observed_at: str | None = None
    dt_val = payload.get("dt")
    if isinstance(dt_val, (int, float)) and not isinstance(dt_val, bool) and math.isfinite(float(dt_val)):
        observed_at = datetime.fromtimestamp(float(dt_val), tz=timezone.utc).isoformat().replace("+00:00", "Z")

    return WeatherObservation(
        temperature_c=round(float(temp), 2),
        condition=condition,
        precipitation=precipitation,
        feels_like_c=feels_like_c,
        precipitation_reported=precip_reported,
        wind_speed_kmh=wind_speed_kmh,
        humidity_pct=humidity_pct,
        data_source_type="current",
        provider="openweathermap",
        observed_at=observed_at,
    )


class OpenWeatherMapAdapter:
    """Fetches current weather in metric (°C) from OpenWeatherMap behind WeatherProvider."""

    def __init__(
        self,
        api_key: str | None,
        *,
        base_url: str = "https://api.openweathermap.org/data/2.5/weather",
        timeout_seconds: float = 5.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.25,
        http_get: HttpGetCallable | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self._base_url = base_url.rstrip("?")
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._http_get = http_get or _default_http_get
        self._sleep_fn = sleep_fn

    def _build_url(self, latitude: float, longitude: float) -> str:
        query = urlencode(
            {
                "lat": f"{latitude:.6f}",
                "lon": f"{longitude:.6f}",
                "units": "metric",
                "appid": self._api_key or "",
            }
        )
        return f"{self._base_url}?{query}"

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome:
        lat, lon = validate_coordinates(latitude, longitude)
        if not self._api_key:
            raise WeatherConfigurationError("WEATHER_API_KEY is not configured.")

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
                    raise WeatherProviderError("Weather provider returned invalid JSON.") from exc
                if not isinstance(payload, Mapping):
                    raise WeatherProviderError("Weather provider returned unexpected payload shape.")
                observation = _normalize_openweathermap_payload(payload)
                return WeatherFetchOutcome(available=True, observation=observation)

            if status == 429:
                last_error = WeatherRateLimitError("Weather provider rate limit exceeded (HTTP 429).")
                if attempt < self._max_retries:
                    self._sleep_fn(self._backoff_seconds * (2**attempt))
                    continue
                raise last_error

            if 500 <= status <= 599:
                last_error = WeatherProviderError(f"Weather provider server error (HTTP {status}).")
                if attempt < self._max_retries:
                    self._sleep_fn(self._backoff_seconds * (2**attempt))
                    continue
                raise last_error

            if status in {401, 403}:
                raise WeatherConfigurationError(
                    f"Weather provider rejected credentials (HTTP {status})."
                )

            raise WeatherProviderError(
                f"Weather provider returned HTTP {status}.",
                retryable=False,
            )

        raise WeatherProviderError(f"Weather retrieval failed: {last_error}")
