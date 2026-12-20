"""End-to-end mocked integration tests for the S3 -> orchestrator -> Lambda handler flow."""

from __future__ import annotations

import unittest

from core.config import AIServiceConfig
from core.errors import (
    RekognitionThrottlingError,
    ReportNotFoundError,
    WeatherTimeoutError,
)
from handlers.ports import InMemoryPersistencePort, InMemoryReportLookup
from handlers.processing_handler import create_handler
from inference.rekognition_client import MockImageAnalyzer
from schemas.enums import ProcessingStatus, ReportStatus, RiskLevel
from schemas.inputs import ReportContext
from schemas.results import WeatherObservation
from tests.fixtures.sample_events import make_s3_event
from weather.provider import MockWeatherProvider


class FakeContext:
    aws_request_id = "req-test-123"


class TestEndToEndProcessingHandler(unittest.TestCase):
    def _setup_world(self, *, status: ReportStatus = ReportStatus.PROCESSING):
        config = AIServiceConfig(
            upload_bucket="pawshield-dev-uploads",
            upload_prefix="reports/",
        )
        lookup = InMemoryReportLookup(
            reports={
                "rpt-001": ReportContext(
                    report_id="rpt-001",
                    latitude=26.7606,
                    longitude=83.3732,
                    image_key="reports/rpt-001/image.jpg",
                    description="Stray dog shivering near gate",
                    status=status,
                )
            }
        )
        persistence = InMemoryPersistencePort(report_lookup=lookup)
        return config, lookup, persistence

    def test_happy_path_matches_canonical_baseline_schema(self) -> None:
        config, lookup, persistence = self._setup_world()
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer([{"Name": "Dog", "Confidence": 98.5}]),
            weather_provider=MockWeatherProvider(
                WeatherObservation(temperature_c=5.0, condition="cold", precipitation=0.0, wind_speed_kmh=18.0)
            ),
            report_lookup=lookup,
            persistence=persistence,
        )
        resp = handler(make_s3_event(), FakeContext())
        self.assertEqual(resp["processed_count"], 1)
        item = resp["outcomes"][0]
        self.assertEqual(item["processing_status"], ProcessingStatus.COMPLETED.value)
        result = item["result"]
        self.assertEqual(
            set(result.keys()),
            {
                "report_id",
                "animal_type",
                "rekognition_labels",
                "weather",
                "vulnerability_score",
                "risk_level",
                "processing_status",
            },
        )
        self.assertEqual(result["animal_type"], "dog")
        self.assertEqual(result["risk_level"], RiskLevel.HIGH.value)
        self.assertEqual(lookup.get_report("rpt-001").status, ReportStatus.OPEN)

    def test_protected_status_never_regresses_on_duplicate_event(self) -> None:
        config, lookup, persistence = self._setup_world(status=ReportStatus.CLAIMED)
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer(),
            weather_provider=MockWeatherProvider(
                WeatherObservation(temperature_c=2.0, condition="cold", precipitation=0.0)
            ),
            report_lookup=lookup,
            persistence=persistence,
        )
        resp = handler(make_s3_event(), FakeContext())
        self.assertTrue(resp["outcomes"][0]["idempotent_skip"])
        self.assertEqual(lookup.get_report("rpt-001").status, ReportStatus.CLAIMED)
        self.assertEqual(len(persistence.history), 0)

    def test_weather_failure_returns_partial_never_fabricates(self) -> None:
        config, lookup, persistence = self._setup_world()
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer([{"Name": "Dog", "Confidence": 96.0}]),
            weather_provider=MockWeatherProvider(raise_error=WeatherTimeoutError("timeout")),
            report_lookup=lookup,
            persistence=persistence,
            raise_on_retryable=False,
        )
        resp = handler(make_s3_event(), FakeContext())
        item = resp["outcomes"][0]
        self.assertEqual(item["processing_status"], ProcessingStatus.PARTIAL.value)
        self.assertTrue(item["retryable"])
        self.assertIsNone(item["result"]["weather"])
        self.assertIsNone(item["result"]["vulnerability_score"])
        self.assertIsNone(item["result"]["risk_level"])
        # Partial results stay OPEN (visible to volunteers) matching backend ProcessingResultService.
        self.assertEqual(lookup.get_report("rpt-001").status, ReportStatus.OPEN)

    def test_retryable_errors_raise_for_lambda_retry_when_enabled(self) -> None:
        config, lookup, persistence = self._setup_world()
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer(raise_error=RekognitionThrottlingError("throttled")),
            weather_provider=MockWeatherProvider(
                WeatherObservation(temperature_c=5.0, condition="cold", precipitation=0.0)
            ),
            report_lookup=lookup,
            persistence=persistence,
            raise_on_retryable=True,
        )
        with self.assertRaises(RekognitionThrottlingError):
            handler(make_s3_event(), FakeContext())

    def test_early_s3_event_before_report_record_raises_retryable_not_found(self) -> None:
        config = AIServiceConfig(upload_bucket="pawshield-dev-uploads", upload_prefix="reports/")
        lookup = InMemoryReportLookup(reports={})
        persistence = InMemoryPersistencePort(report_lookup=lookup)
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer(),
            weather_provider=MockWeatherProvider(),
            report_lookup=lookup,
            persistence=persistence,
            raise_on_retryable=True,
        )
        with self.assertRaises(ReportNotFoundError):
            handler(make_s3_event(), FakeContext())

    def test_malformed_event_and_wrong_bucket_return_explicit_failure(self) -> None:
        config, lookup, persistence = self._setup_world()
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer(),
            weather_provider=MockWeatherProvider(),
            report_lookup=lookup,
            persistence=persistence,
        )
        bad_resp = handler({"Records": []}, FakeContext())
        self.assertEqual(bad_resp["outcomes"][0]["processing_status"], "failed")
        self.assertEqual(bad_resp["outcomes"][0]["error_code"], "invalid_event")

        wrong_bkt = handler(make_s3_event(bucket="evil-bucket"), FakeContext())
        self.assertEqual(wrong_bkt["outcomes"][0]["error_code"], "invalid_image_key")

    def test_mismatched_key_marks_report_failed(self) -> None:
        config, lookup, persistence = self._setup_world()
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer(),
            weather_provider=MockWeatherProvider(),
            report_lookup=lookup,
            persistence=persistence,
        )
        resp = handler(make_s3_event(key="reports/rpt-001/other.jpg"), FakeContext())
        self.assertEqual(resp["outcomes"][0]["processing_status"], "failed")
        self.assertEqual(lookup.get_report("rpt-001").status, ReportStatus.FAILED)

    def test_non_object_created_events_are_skipped(self) -> None:
        config, lookup, persistence = self._setup_world()
        handler = create_handler(
            config=config,
            image_analyzer=MockImageAnalyzer(),
            weather_provider=MockWeatherProvider(),
            report_lookup=lookup,
            persistence=persistence,
        )
        resp = handler(make_s3_event(event_name="ObjectRemoved:Delete"), FakeContext())
        self.assertEqual(resp["processed_count"], 0)


if __name__ == "__main__":
    unittest.main()
