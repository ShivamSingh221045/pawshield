"""Unit tests for config, redacting logger, S3 key parsing, and image normalization."""

from __future__ import annotations

import unittest

from core.config import AIServiceConfig
from core.errors import (
    AccessDeniedError,
    ConfigurationError,
    InvalidImageKeyError,
    ObjectNotFoundError,
    RekognitionThrottlingError,
    UnsupportedImageError,
)
from core.logging import StructuredLogger, redact_value
from inference.label_normalizer import normalize_labels
from inference.rekognition_client import RekognitionAdapter
from preprocessing.image_metadata import decode_s3_object_key, parse_image_key


class FakeClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeRekognitionClient:
    def __init__(self, labels: list[dict] | None = None, error: Exception | None = None) -> None:
        self._labels = labels or []
        self._error = error
        self.calls: list[dict] = []

    def detect_labels(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return {"Labels": self._labels}


class TestConfigAndLogging(unittest.TestCase):
    def test_config_defaults_load_without_aws_credentials(self) -> None:
        cfg = AIServiceConfig.from_env({})
        self.assertEqual(cfg.app_env, "local")
        self.assertIsNone(cfg.aws_region)
        self.assertIsNone(cfg.weather_api_key)
        self.assertEqual(cfg.upload_prefix, "reports/")
        self.assertEqual(cfg.max_image_size_bytes, 10 * 1024 * 1024)
        self.assertEqual(cfg.weather_fallback_provider, "open_meteo")

    def test_config_accepts_s3_images_bucket_alias(self) -> None:
        cfg = AIServiceConfig.from_env({"S3_IMAGES_BUCKET": "pawshield-images-dev"})
        self.assertEqual(cfg.upload_bucket, "pawshield-images-dev")
        cfg_override = AIServiceConfig.from_env(
            {"UPLOAD_BUCKET": "explicit-bucket", "S3_IMAGES_BUCKET": "fallback-bucket"}
        )
        self.assertEqual(cfg_override.upload_bucket, "explicit-bucket")

    def test_config_rejects_invalid_policy(self) -> None:
        with self.assertRaises(ConfigurationError):
            AIServiceConfig(scoring_missing_data_policy="fabricate_zero")

    def test_config_rejects_out_of_range_confidence(self) -> None:
        with self.assertRaises(ConfigurationError):
            AIServiceConfig.from_env({"ANIMAL_CONFIDENCE_THRESHOLD": "150"})

    def test_structured_logger_redacts_secrets_and_signed_urls(self) -> None:
        redacted = redact_value(
            "weather_api_key",
            "secret-12345",
        )
        self.assertEqual(redacted, "[REDACTED]")
        url_redacted = redact_value(
            "url",
            "https://api.example.com/weather?lat=1&appid=MYSECRET&X-Amz-Signature=SIG999",
        )
        self.assertNotIn("MYSECRET", url_redacted)
        self.assertNotIn("SIG999", url_redacted)
        logger = StructuredLogger(name="test.redaction")
        payload = logger.info("test_event", report_id="r1", api_key="topsecret", email="a@b.com")
        self.assertEqual(payload["api_key"], "[REDACTED]")
        self.assertEqual(payload["email"], "[REDACTED]")


class TestImageMetadata(unittest.TestCase):
    def test_parse_valid_key_and_url_decode(self) -> None:
        parsed = parse_image_key(
            "pawshield-dev",
            "reports/rpt-123/my+dog%20photo.jpg",
            expected_bucket="pawshield-dev",
        )
        self.assertEqual(parsed.report_id, "rpt-123")
        self.assertEqual(parsed.object_key, "reports/rpt-123/my dog photo.jpg")
        self.assertEqual(parsed.extension, ".jpg")

    def test_rejects_path_traversal(self) -> None:
        with self.assertRaises(InvalidImageKeyError):
            decode_s3_object_key("reports/../secrets/key.jpg")

    def test_rejects_wrong_bucket(self) -> None:
        with self.assertRaises(InvalidImageKeyError):
            parse_image_key("wrong-bucket", "reports/rpt-1/a.png", expected_bucket="right-bucket")

    def test_rejects_unsupported_extension(self) -> None:
        with self.assertRaises(UnsupportedImageError):
            parse_image_key("b", "reports/rpt-1/a.webp")


class TestRekognitionAndNormalization(unittest.TestCase):
    def test_normalizer_maps_dog_above_threshold(self) -> None:
        summary = normalize_labels([{"Name": "Dog", "Confidence": 98.543}, {"Name": "Snow", "Confidence": 82.1}])
        self.assertEqual(summary.animal_type.value, "dog")
        self.assertEqual(summary.matched_confidence, 98.54)
        self.assertFalse(summary.needs_manual_review)
        self.assertEqual(len(summary.labels), 2)

    def test_normalizer_low_confidence_becomes_unknown_with_review(self) -> None:
        summary = normalize_labels([{"Name": "Cat", "Confidence": 58.0}], confidence_threshold=70.0)
        self.assertEqual(summary.animal_type.value, "unknown")
        self.assertTrue(summary.low_confidence)
        self.assertTrue(summary.needs_manual_review)

    def test_normalizer_no_labels_flagged(self) -> None:
        summary = normalize_labels([])
        self.assertEqual(summary.animal_type.value, "unknown")
        self.assertTrue(summary.no_labels)
        self.assertTrue(summary.needs_manual_review)

    def test_normalizer_conflicting_species_ambiguous(self) -> None:
        summary = normalize_labels(
            [{"Name": "Dog", "Confidence": 88.0}, {"Name": "Cat", "Confidence": 85.0}],
            confidence_threshold=70.0,
        )
        self.assertEqual(summary.animal_type.value, "unknown")
        self.assertTrue(summary.ambiguous_species)
        self.assertTrue(summary.needs_manual_review)

    def test_normalizer_other_species(self) -> None:
        summary = normalize_labels([{"Name": "Cow", "Confidence": 94.0}])
        self.assertEqual(summary.animal_type.value, "other")

    def test_rekognition_adapter_uses_s3_object_and_maps_errors(self) -> None:
        client = FakeRekognitionClient(labels=[{"Name": "Dog", "Confidence": 91.2}])
        adapter = RekognitionAdapter(client=client)
        outcome = adapter.analyze_s3_image("private-bkt", "reports/r1/a.jpg")
        self.assertTrue(outcome.available)
        self.assertEqual(
            client.calls[0]["Image"],
            {"S3Object": {"Bucket": "private-bkt", "Name": "reports/r1/a.jpg"}},
        )

        error_cases = [
            ("InvalidS3ObjectException", ObjectNotFoundError),
            ("AccessDeniedException", AccessDeniedError),
            ("ThrottlingException", RekognitionThrottlingError),
            ("InvalidImageFormatException", UnsupportedImageError),
        ]
        for aws_code, expected_exc in error_cases:
            bad = RekognitionAdapter(client=FakeRekognitionClient(error=FakeClientError(aws_code)))
            with self.assertRaises(expected_exc):
                bad.analyze_s3_image("private-bkt", "reports/r1/a.jpg")

    def test_rekognition_adapter_accepts_config_object(self) -> None:
        client = FakeRekognitionClient(labels=[{"Name": "Dog", "Confidence": 82.0}])
        cfg = AIServiceConfig(
            aws_region="ap-south-1",
            rekognition_max_labels=7,
            rekognition_min_confidence=60.0,
            animal_confidence_threshold=85.0,
        )
        adapter = RekognitionAdapter(client=client, config=cfg)
        outcome = adapter.analyze_s3_image("private-bkt", "reports/r1/a.jpg")
        self.assertEqual(client.calls[0]["MaxLabels"], 7)
        self.assertEqual(client.calls[0]["MinConfidence"], 60.0)
        # 82.0 < cfg.animal_confidence_threshold (85.0) -> conservative unknown + manual review
        self.assertEqual(outcome.summary.animal_type.value, "unknown")
        self.assertTrue(outcome.summary.needs_manual_review)


if __name__ == "__main__":
    unittest.main()
