"""Typed error hierarchy separating permanent vs retryable failures."""

from __future__ import annotations


class AIServiceError(Exception):
    """Base error for all ai-service exceptions."""

    error_code: str = "ai_service_error"
    retryable: bool = False

    def __init__(self, message: str, *, error_code: str | None = None, retryable: bool | None = None) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code
        if retryable is not None:
            self.retryable = retryable


class ConfigurationError(AIServiceError):
    """Invalid or missing required runtime configuration."""

    error_code = "configuration_error"
    retryable = False


class PermanentProcessingError(AIServiceError):
    """Non-retryable input, object, permission, or validation failure."""

    error_code = "permanent_processing_error"
    retryable = False


class RetryableProcessingError(AIServiceError):
    """Transient dependency failure suitable for bounded retry."""

    error_code = "retryable_processing_error"
    retryable = True


class InvalidEventError(PermanentProcessingError):
    error_code = "invalid_event"


class InvalidImageKeyError(PermanentProcessingError):
    error_code = "invalid_image_key"


class InvalidCoordinatesError(PermanentProcessingError):
    error_code = "invalid_coordinates"


class UnsupportedImageError(PermanentProcessingError):
    error_code = "unsupported_image"


class ObjectNotFoundError(PermanentProcessingError):
    error_code = "object_not_found"


class AccessDeniedError(PermanentProcessingError):
    error_code = "access_denied"


class SchemaValidationError(PermanentProcessingError):
    error_code = "schema_validation_error"


class ReportNotFoundError(RetryableProcessingError):
    """Report metadata may arrive slightly after an early S3 ObjectCreated event."""

    error_code = "report_not_found"


class RekognitionThrottlingError(RetryableProcessingError):
    error_code = "rekognition_throttled"


class RekognitionServiceError(RetryableProcessingError):
    error_code = "rekognition_service_error"


class WeatherTimeoutError(RetryableProcessingError):
    error_code = "weather_timeout"


class WeatherRateLimitError(RetryableProcessingError):
    error_code = "weather_rate_limited"


class WeatherProviderError(RetryableProcessingError):
    error_code = "weather_provider_error"


class WeatherConfigurationError(PermanentProcessingError):
    error_code = "weather_not_configured"


class PersistenceTransientError(RetryableProcessingError):
    error_code = "persistence_transient_error"
