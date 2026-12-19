"""Unit tests for weather provider adapter, evidence bundle, and vulnerability scoring."""

from __future__ import annotations

import json
import unittest

from core.errors import (
    InvalidCoordinatesError,
    WeatherConfigurationError,
    WeatherRateLimitError,
    WeatherTimeoutError,
)
from inference.label_normalizer import normalize_labels
from inference.rekognition_client import ImageAnalysisOutcome
from schemas.enums import RiskLevel
from schemas.results import WeatherObservation
from tests.fixtures.sample_events import (
    SAMPLE_OWM_CLEAR_WARM_PAYLOAD,
    SAMPLE_OWM_COLD_RAIN_PAYLOAD,
)
from vulnerability.scoring import calculate_vulnerability
from vulnerability.thresholds import DEFAULT_SCORING_POLICY, ScoringPolicy
from weather.evidence import build_evidence_bundle
from weather.openweathermap import OpenWeatherMapAdapter
from weather.provider import WeatherFetchOutcome, validate_coordinates


class TestWeatherAdapter(unittest.TestCase):
    def test_validate_coordinates_bounds(self) -> None:
        self.assertEqual(validate_coordinates(26.76, 83.37), (26.76, 83.37))
        for bad in [(91.0, 0.0), (-91.0, 0.0), (0.0, 181.0), (float("nan"), 0.0), (float("inf"), 0.0)]:
            with self.assertRaises(InvalidCoordinatesError):
                validate_coordinates(*bad)

    def test_missing_api_key_raises_configuration_error(self) -> None:
        adapter = OpenWeatherMapAdapter(api_key=None)
        with self.assertRaises(WeatherConfigurationError):
            adapter.get_current_weather(26.76, 83.37)

    def test_parses_cold_rain_response(self) -> None:
        def fake_get(url: str, timeout: float) -> tuple[int, str]:
            self.assertIn("units=metric", url)
            return 200, json.dumps(SAMPLE_OWM_COLD_RAIN_PAYLOAD)

        adapter = OpenWeatherMapAdapter(api_key="dummy-key", http_get=fake_get, sleep_fn=lambda _: None)
        outcome = adapter.get_current_weather(26.76, 83.37)
        self.assertTrue(outcome.available)
        assert outcome.observation is not None
        self.assertEqual(outcome.observation.temperature_c, 3.2)
        self.assertEqual(outcome.observation.condition, "rain")
        self.assertEqual(outcome.observation.precipitation, 2.4)
        self.assertEqual(outcome.observation.wind_speed_kmh, 23.4)
        self.assertEqual(outcome.observation.data_source_type, "current")
        self.assertEqual(
            set(outcome.observation.to_contract_dict().keys()),
            {"temperature_c", "condition", "precipitation"},
        )

    def test_retries_transient_500_then_succeeds(self) -> None:
        attempts = {"count": 0}

        def flaky_get(url: str, timeout: float) -> tuple[int, str]:
            attempts["count"] += 1
            if attempts["count"] == 1:
                return 503, "{}"
            return 200, json.dumps(SAMPLE_OWM_CLEAR_WARM_PAYLOAD)

        adapter = OpenWeatherMapAdapter(
            api_key="dummy-key",
            max_retries=2,
            http_get=flaky_get,
            sleep_fn=lambda _: None,
        )
        outcome = adapter.get_current_weather(26.76, 83.37)
        self.assertTrue(outcome.available)
        self.assertEqual(attempts["count"], 2)

    def test_rate_limit_exhausted_raises_retryable_error(self) -> None:
        adapter = OpenWeatherMapAdapter(
            api_key="dummy-key",
            max_retries=1,
            http_get=lambda u, t: (429, "{}"),
            sleep_fn=lambda _: None,
        )
        with self.assertRaises(WeatherRateLimitError):
            adapter.get_current_weather(26.76, 83.37)

    def test_timeout_propagates_after_retries(self) -> None:
        def timeout_get(url: str, timeout: float) -> tuple[int, str]:
            raise WeatherTimeoutError("timeout")

        adapter = OpenWeatherMapAdapter(
            api_key="dummy-key",
            max_retries=1,
            http_get=timeout_get,
            sleep_fn=lambda _: None,
        )
        with self.assertRaises(WeatherTimeoutError):
            adapter.get_current_weather(26.76, 83.37)


class TestVulnerabilityScoring(unittest.TestCase):
    def _make_evidence(
        self,
        *,
        labels: list[dict] | None = None,
        weather: WeatherObservation | None = None,
        description: str = "",
        visual_available: bool = True,
        weather_available: bool = True,
    ):
        summary = normalize_labels(labels if labels is not None else [{"Name": "Dog", "Confidence": 98.5}])
        img_out = ImageAnalysisOutcome(available=visual_available, summary=summary)
        wx_out = WeatherFetchOutcome(available=weather_available and weather is not None, observation=weather)
        return build_evidence_bundle(
            report_id="rpt-test",
            image_outcome=img_out,
            weather_outcome=wx_out,
            report_description=description,
        )

    def test_deterministic_critical_score(self) -> None:
        wx = WeatherObservation(
            temperature_c=-1.0,
            condition="snow",
            precipitation=6.0,
            wind_speed_kmh=40.0,
        )
        ev = self._make_evidence(weather=wx, description="Puppy shivering outside in snow")
        a1 = calculate_vulnerability(ev)
        a2 = calculate_vulnerability(ev)
        self.assertEqual(a1, a2)
        self.assertEqual(a1.vulnerability_score, 100)
        self.assertEqual(a1.risk_level, RiskLevel.CRITICAL)
        self.assertEqual(a1.uncertainty_level, "low")
        self.assertIn("not a veterinary diagnosis", a1.disclaimer.lower())

    def test_low_score_warm_clear_weather(self) -> None:
        wx = WeatherObservation(
            temperature_c=26.0,
            condition="clear",
            precipitation=0.0,
            wind_speed_kmh=5.0,
        )
        ev = self._make_evidence(weather=wx, description="Calm dog sitting in park")
        result = calculate_vulnerability(ev)
        self.assertEqual(result.vulnerability_score, 10)
        self.assertEqual(result.risk_level, RiskLevel.LOW)

    def test_missing_weather_withholds_score_by_default(self) -> None:
        ev = self._make_evidence(weather=None, weather_available=False, description="Stray dog shivering")
        result = calculate_vulnerability(ev)
        self.assertIsNone(result.vulnerability_score)
        self.assertIsNone(result.risk_level)
        self.assertEqual(result.uncertainty_level, "high")
        self.assertIn("weather", result.missing_signals)

    def test_missing_wind_renormalizes_cleanly_and_marks_medium_uncertainty(self) -> None:
        wx = WeatherObservation(temperature_c=5.0, condition="cold", precipitation=0.0, wind_speed_kmh=None)
        ev = self._make_evidence(weather=wx, description="Stray dog shivering")
        result = calculate_vulnerability(ev)
        self.assertIsNotNone(result.vulnerability_score)
        self.assertIn("wind_speed_kmh", result.missing_signals)
        self.assertEqual(result.uncertainty_level, "medium")

    def test_threshold_boundaries(self) -> None:
        policy: ScoringPolicy = DEFAULT_SCORING_POLICY
        self.assertEqual(policy.map_risk_level(0), RiskLevel.LOW)
        self.assertEqual(policy.map_risk_level(29), RiskLevel.LOW)
        self.assertEqual(policy.map_risk_level(30), RiskLevel.MEDIUM)
        self.assertEqual(policy.map_risk_level(54), RiskLevel.MEDIUM)
        self.assertEqual(policy.map_risk_level(55), RiskLevel.HIGH)
        self.assertEqual(policy.map_risk_level(74), RiskLevel.HIGH)
        self.assertEqual(policy.map_risk_level(75), RiskLevel.CRITICAL)
        self.assertEqual(policy.map_risk_level(100), RiskLevel.CRITICAL)


if __name__ == "__main__":
    unittest.main()
