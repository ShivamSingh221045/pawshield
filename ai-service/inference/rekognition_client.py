"""Injectable Amazon Rekognition DetectLabels adapter and local mock analyzer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from core.config import AIServiceConfig
from core.errors import (
    AccessDeniedError,
    AIServiceError,
    ObjectNotFoundError,
    RekognitionServiceError,
    RekognitionThrottlingError,
    UnsupportedImageError,
)
from inference.label_normalizer import normalize_labels
from schemas.results import LabelNormalizationSummary


@dataclass(frozen=True)
class ImageAnalysisOutcome:
    """Typed outcome returned by an ImageAnalyzer implementation."""

    available: bool
    summary: LabelNormalizationSummary
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False


class ImageAnalyzer(Protocol):
    """Protocol for injectable image analysis providers."""

    def analyze_s3_image(self, bucket: str, object_key: str) -> ImageAnalysisOutcome: ...


def _extract_aws_error_code(exc: Exception) -> str | None:
    response = getattr(exc, "response", None)
    if isinstance(response, Mapping):
        error = response.get("Error")
        if isinstance(error, Mapping):
            code = error.get("Code")
            if isinstance(code, str):
                return code
    return None


def _map_rekognition_exception(exc: Exception) -> AIServiceError:
    code = _extract_aws_error_code(exc)
    if code in {"InvalidImageFormatException", "ImageTooLargeException", "InvalidParameterException"}:
        return UnsupportedImageError(f"Rekognition rejected image ({code}).")
    if code in {"InvalidS3ObjectException"}:
        return ObjectNotFoundError("Rekognition could not read S3 object (missing or invalid key).")
    if code in {"AccessDeniedException", "AccessDenied", "UnauthorizedOperation"}:
        return AccessDeniedError("Rekognition access denied for the requested S3 object.")
    if code in {"ThrottlingException", "ProvisionedThroughputExceededException", "LimitExceededException"}:
        return RekognitionThrottlingError(f"Rekognition throttled request ({code}).")
    if code in {"InternalServerError", "ServiceUnavailableException", "VideoTooLargeException"}:
        return RekognitionServiceError(f"Rekognition transient service error ({code}).")
    return RekognitionServiceError(f"Rekognition call failed ({code or type(exc).__name__}).")


class RekognitionAdapter:
    """Calls Amazon Rekognition DetectLabels against a private S3 bucket/key via IAM.

    Does NOT accept public URLs and NEVER logs image bytes, credentials, or signed URLs.
    """

    def __init__(
        self,
        client: Any | None = None,
        *,
        config: AIServiceConfig | None = None,
        region_name: str | None = None,
        max_labels: int | None = None,
        min_confidence: float | None = None,
        animal_confidence_threshold: float | None = None,
    ) -> None:
        self._client = client
        self._region_name = (
            region_name if region_name is not None else (config.aws_region if config else None)
        )
        self._max_labels = (
            max_labels if max_labels is not None else (config.rekognition_max_labels if config else 15)
        )
        self._min_confidence = (
            min_confidence
            if min_confidence is not None
            else (config.rekognition_min_confidence if config else 50.0)
        )
        self._animal_confidence_threshold = (
            animal_confidence_threshold
            if animal_confidence_threshold is not None
            else (config.animal_confidence_threshold if config else 70.0)
        )

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3  # Lazy import so local mock tests work without boto3 installed.

            kwargs: dict[str, Any] = {}
            if self._region_name:
                kwargs["region_name"] = self._region_name
            self._client = boto3.client("rekognition", **kwargs)
        return self._client

    def analyze_s3_image(self, bucket: str, object_key: str) -> ImageAnalysisOutcome:
        if not bucket or not object_key:
            raise ObjectNotFoundError("Both S3 bucket and object_key are required.")
        try:
            client = self._get_client()
            response = client.detect_labels(
                Image={"S3Object": {"Bucket": bucket, "Name": object_key}},
                MaxLabels=self._max_labels,
                MinConfidence=self._min_confidence,
            )
        except AIServiceError:
            raise
        except Exception as exc:  # Mapped explicitly into permanent vs retryable typed errors.
            raise _map_rekognition_exception(exc) from exc

        raw_labels = response.get("Labels", []) if isinstance(response, Mapping) else []
        summary = normalize_labels(
            raw_labels,
            confidence_threshold=self._animal_confidence_threshold,
        )
        return ImageAnalysisOutcome(available=True, summary=summary)


class MockImageAnalyzer:
    """Credential-free fake analyzer for local development and unit tests."""

    def __init__(
        self,
        raw_labels: list[Mapping[str, Any]] | None = None,
        *,
        animal_confidence_threshold: float = 70.0,
        raise_error: AIServiceError | None = None,
    ) -> None:
        self._raw_labels = raw_labels if raw_labels is not None else [
            {"Name": "Dog", "Confidence": 98.5},
            {"Name": "Animal", "Confidence": 99.1},
        ]
        self._animal_confidence_threshold = animal_confidence_threshold
        self._raise_error = raise_error

    def analyze_s3_image(self, bucket: str, object_key: str) -> ImageAnalysisOutcome:
        if self._raise_error is not None:
            raise self._raise_error
        summary = normalize_labels(
            self._raw_labels,
            confidence_threshold=self._animal_confidence_threshold,
        )
        return ImageAnalysisOutcome(available=True, summary=summary)
