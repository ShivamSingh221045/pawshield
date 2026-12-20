"""Unit tests for feels_like scoring, TTL weather cache, Open-Meteo, fallback, and factory."""

from __future__ import annotations

import json
import unittest

from core.config import AIServiceConfig
from core.errors import (
    ConfigurationError,
    InvalidCoordinatesError,
    WeatherRateLimitError,
    WeatherTimeoutError,
)
from core.logging import StructuredLogger
from inference.label_normalizer import normalize_labels
from inference.rekognition_client import ImageAnalysisOutcome
from schemas.results import WeatherObservation
from vulnerability.scoring import calculate_vulnerability
from weather.cache import CachingWeatherProvider
from weather.evidence import build_evidence_bundle
from weather.factory import build_weather_provider
from weather.fallback import FallbackWeatherProvider
from weather.open_meteo import OpenMeteoAdapter
from weather.openweathermap import OpenWeatherMapAdapter
from weather.provider import MockWeatherProvider, WeatherFetchOutcome

SAMPLE_OPEN_METEO_PAYLOAD = {
    "current": {
        "time": "2026-12-20T00:30",
        "temperature_2m": 6.4,
        "apparent_temperature": 2.1,
        "precipitation": 1.2,
        "weather_code": 61,
        "wind_speed_10m": 22.5,
        "relative_humidity_2m": 85,
    },
    "daily": {
        "temperature_2m_min": [1.5],
    },
}


class CountingWeatherProvider:
    def __init__(self, outcome: WeatherFetchOutcome | None = None, error: Exception | None = None) -> None:
        self.calls = 0
        self._outcome = outcome
        self._error = error

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome:
        self.calls += 1
        if self._error is not None:
            raise self._error
        assert self._outcome is not None
        return self._outcome


class TestFeelsLikeScoring(unittest.TestCase):
    def test_openweathermap_parses_feels_like_without_contract_drift(self) -> None:
        payload = {
            "main": {"temp": 7.0, "feels_like": 2.5, "humidity": 80},
            "weather": [{"main": "Clear"}],
            "wind": {"speed": 6.0},
            "dt": 1766188800,
        }
        adapter = OpenWeatherMapAdapter(
            api_key="dummy-key",
            http_get=lambda u, t: (200, json.dumps(payload)),
            sleep_fn=lambda _: None,
        )
        outcome = adapter.get_current_weather(26.76, 83.37)
        assert outcome.observation is not None
        self.assertEqual(outcome.observation.temperature_c, 7.0)
        self.assertEqual(outcome.observation.feels_like_c, 2.5)
        self.assertEqual(
            set(outcome.observation.to_contract_dict().keys()),
            {"temperature_c", "condition", "precipitation"},
        )

    def test_scoring_prefers_feels_like_over_ambient_temperature(self) -> None:
        summary = normalize_labels([{"Name": "Dog", "Confidence": 95.0}])
        img_out = ImageAnalysisOutcome(available=True, summary=summary)

        ambient_only = WeatherObservation(temperature_c=7.0, condition="clear", precipitation=0.0, wind_speed_kmh=10.0)
        with_wind_chill = WeatherObservation(
            temperature_c=7.0,
            feels_like_c=2.0,
            condition="clear",
            precipitation=0.0,
            wind_speed_kmh=10.0,
        )
        score_ambient = calculate_vulnerability(
            build_evidence_bundle(report_id="r1", image_outcome=img_out, weather_outcome=WeatherFetchOutcome(True, ambient_only))
        )
        score_chill = calculate_vulnerability(
            build_evidence_bundle(report_id="r1", image_outcome=img_out, weather_outcome=WeatherFetchOutcome(True, with_wind_chill))
        )
        assert score_ambient.vulnerability_score is not None and score_chill.vulnerability_score is not None
        self.assertGreater(score_chill.vulnerability_score, score_ambient.vulnerability_score)
        temp_factor = next(f for f in score_chill.factors if f.factor == "temperature_exposure")
        self.assertEqual(temp_factor.source, "weather.feels_like_c")


class TestWeatherCache(unittest.TestCase):
    def test_cache_hits_same_grid_misses_distant_and_expires(self) -> None:
        now = {"t": 100.0}
        obs = WeatherObservation(temperature_c=4.0, condition="clear", precipitation=0.0)
        delegate = CountingWeatherProvider(outcome=WeatherFetchOutcome(available=True, observation=obs))
        cached = CachingWeatherProvider(
            delegate,
            ttl_seconds=60.0,
            grid_precision=2,
            max_entries=2,
            clock=lambda: now["t"],
        )

        # Same rounded grid cell (26.76, 83.37) -> cache hit
        cached.get_current_weather(26.761, 83.371)
        cached.get_current_weather(26.764, 83.374)
        self.assertEqual(delegate.calls, 1)

        # Different grid cell -> cache miss
        cached.get_current_weather(26.85, 83.45)
        self.assertEqual(delegate.calls, 2)

        # TTL expired -> re-fetches
        now["t"] = 200.0
        cached.get_current_weather(26.761, 83.371)
        self.assertEqual(delegate.calls, 3)

    def test_cache_never_stores_unavailable_or_errors(self) -> None:
        delegate = CountingWeatherProvider(
            outcome=WeatherFetchOutcome(available=False, observation=None, error_code="weather_unavailable")
        )
        cached = CachingWeatherProvider(delegate, ttl_seconds=600.0)
        cached.get_current_weather(26.76, 83.37)
        cached.get_current_weather(26.76, 83.37)
        self.assertEqual(delegate.calls, 2)
        self.assertEqual(len(cached), 0)

        err_delegate = CountingWeatherProvider(error=WeatherTimeoutError("timeout"))
        err_cached = CachingWeatherProvider(err_delegate, ttl_seconds=600.0)
        with self.assertRaises(WeatherTimeoutError):
            err_cached.get_current_weather(26.76, 83.37)
        self.assertEqual(len(err_cached), 0)

    def test_cache_evicts_oldest_when_full(self) -> None:
        obs = WeatherObservation(temperature_c=5.0, condition="clear", precipitation=0.0)
        delegate = CountingWeatherProvider(outcome=WeatherFetchOutcome(available=True, observation=obs))
        cached = CachingWeatherProvider(delegate, ttl_seconds=600.0, max_entries=2)
        cached.get_current_weather(26.10, 83.10)
        cached.get_current_weather(26.20, 83.20)
        cached.get_current_weather(26.30, 83.30)
        self.assertEqual(len(cached), 2)
        # Oldest (26.10, 83.10) evicted -> triggers new fetch
        cached.get_current_weather(26.10, 83.10)
        self.assertEqual(delegate.calls, 4)


class TestOpenMeteoAndFallback(unittest.TestCase):
    def test_open_meteo_normalizes_current_and_daily_min(self) -> None:
        adapter = OpenMeteoAdapter(
            http_get=lambda u, t: (200, json.dumps(SAMPLE_OPEN_METEO_PAYLOAD)),
            sleep_fn=lambda _: None,
        )
        outcome = adapter.get_current_weather(26.76, 83.37)
        self.assertTrue(outcome.available)
        assert outcome.observation is not None
        self.assertEqual(outcome.observation.provider, "open_meteo")
        self.assertEqual(outcome.observation.temperature_c, 6.4)
        self.assertEqual(outcome.observation.feels_like_c, 2.1)
        self.assertEqual(outcome.observation.forecast_min_temp_c, 1.5)
        self.assertEqual(outcome.observation.condition, "rain")
        self.assertEqual(outcome.observation.precipitation, 1.2)
        self.assertEqual(outcome.observation.wind_speed_kmh, 22.5)
        self.assertEqual(outcome.observation.humidity_pct, 85.0)
        self.assertEqual(outcome.observation.observed_at, "2026-12-20T00:30:00Z")

    def test_open_meteo_retries_429_then_raises(self) -> None:
        adapter = OpenMeteoAdapter(
            max_retries=1,
            http_get=lambda u, t: (429, "{}"),
            sleep_fn=lambda _: None,
        )
        with self.assertRaises(WeatherRateLimitError):
            adapter.get_current_weather(26.76, 83.37)

    def test_fallback_uses_secondary_only_when_primary_fails(self) -> None:
        obs_primary = WeatherObservation(temperature_c=5.0, condition="clear", precipitation=0.0, provider="openweathermap")
        obs_backup = WeatherObservation(temperature_c=4.8, condition="clear", precipitation=0.0, provider="open_meteo")

        p1 = CountingWeatherProvider(outcome=WeatherFetchOutcome(available=True, observation=obs_primary))
        p2 = CountingWeatherProvider(outcome=WeatherFetchOutcome(available=True, observation=obs_backup))
        fb = FallbackWeatherProvider([p1, p2], logger=StructuredLogger(name="test.fallback"))
        out = fb.get_current_weather(26.76, 83.37)
        self.assertEqual(out.observation.provider, "openweathermap")
        self.assertEqual(p2.calls, 0)

        failing = MockWeatherProvider(raise_error=WeatherTimeoutError("timeout"))
        fb2 = FallbackWeatherProvider([failing, p2], logger=StructuredLogger(name="test.fallback"))
        out2 = fb2.get_current_weather(26.76, 83.37)
        self.assertEqual(out2.observation.provider, "open_meteo")

    def test_fallback_raises_when_all_fail_and_fast_fails_bad_coords(self) -> None:
        fb = FallbackWeatherProvider(
            [
                MockWeatherProvider(raise_error=WeatherTimeoutError("t1")),
                MockWeatherProvider(raise_error=WeatherRateLimitError("t2")),
            ]
        )
        with self.assertRaises(WeatherRateLimitError):
            fb.get_current_weather(26.76, 83.37)

        backup = CountingWeatherProvider(
            outcome=WeatherFetchOutcome(True, WeatherObservation(temperature_c=5.0, condition="clear", precipitation=0.0))
        )
        fb_bad = FallbackWeatherProvider([MockWeatherProvider(), backup])
        with self.assertRaises(InvalidCoordinatesError):
            fb_bad.get_current_weather(999.0, 0.0)
        self.assertEqual(backup.calls, 0)

    def test_build_weather_provider_factory(self) -> None:
        cfg = AIServiceConfig.from_env(
            {
                "WEATHER_PROVIDER": "openweathermap",
                "WEATHER_FALLBACK_PROVIDER": "open_meteo",
                "WEATHER_CACHE_TTL_SECONDS": "300",
            }
        )
        provider = build_weather_provider(cfg)
        self.assertIsInstance(provider, CachingWeatherProvider)

        cfg_no_cache = AIServiceConfig.from_env(
            {
                "WEATHER_PROVIDER": "open_meteo",
                "WEATHER_CACHE_TTL_SECONDS": "0",
            }
        )
        self.assertIsInstance(build_weather_provider(cfg_no_cache), OpenMeteoAdapter)

        with self.assertRaises(ConfigurationError):
            AIServiceConfig.from_env({"WEATHER_PROVIDER": "nonexistent"})


if __name__ == "__main__":
    unittest.main()
