"""Thin AWS Lambda-compatible entry point for Member 4.

Exact stable import path: `handlers.processing_handler.lambda_handler`
Member 4 should import and invoke this directly without copying business logic into aws/lambda/.

Note: No AWS clients or network connections are created at import time.
"""

from __future__ import annotations

import uuid
from typing import Any, Callable, Mapping

from core.config import AIServiceConfig
from core.errors import AIServiceError, InvalidEventError, PermanentProcessingError
from core.logging import StructuredLogger
from handlers.orchestrator import AIProcessingOrchestrator
from handlers.ports import PersistencePort, ReportLookupPort
from handlers.s3_event import parse_s3_event_records
from inference.rekognition_client import ImageAnalyzer, RekognitionAdapter
from schemas.enums import ProcessingStatus
from weather.factory import build_weather_provider
from weather.provider import WeatherProvider

LambdaHandlerFn = Callable[[Mapping[str, Any], Any], dict[str, Any]]


def create_handler(
    *,
    config: AIServiceConfig,
    image_analyzer: ImageAnalyzer,
    weather_provider: WeatherProvider,
    report_lookup: ReportLookupPort,
    persistence: PersistencePort,
    logger: StructuredLogger | None = None,
    raise_on_retryable: bool = True,
) -> LambdaHandlerFn:
    """Build a thin Lambda-compatible handler with explicitly injected dependencies."""
    structured_logger = logger or StructuredLogger(level=config.log_level)
    orchestrator = AIProcessingOrchestrator(
        config=config,
        image_analyzer=image_analyzer,
        weather_provider=weather_provider,
        report_lookup=report_lookup,
        persistence=persistence,
        logger=structured_logger,
    )

    def _handle(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
        request_id = getattr(context, "aws_request_id", None) or str(uuid.uuid4())
        try:
            s3_events = parse_s3_event_records(
                event,
                upload_prefix=config.upload_prefix,
                expected_bucket=config.upload_bucket,
                max_size_bytes=config.max_image_size_bytes,
            )
        except (InvalidEventError, PermanentProcessingError) as exc:
            structured_logger.error(
                "invalid_s3_event",
                correlation_id=request_id,
                error_code=exc.error_code,
                error_message=str(exc),
                retryable=False,
            )
            return {
                "correlation_id": request_id,
                "processed_count": 0,
                "outcomes": [
                    {
                        "report_id": None,
                        "processing_status": ProcessingStatus.FAILED.value,
                        "error_code": exc.error_code,
                        "error_message": str(exc),
                        "retryable": False,
                    }
                ],
            }

        outcomes: list[dict[str, Any]] = []
        for record in s3_events:
            outcome = orchestrator.process_s3_object(
                record,
                correlation_id=request_id,
                raise_on_retryable=raise_on_retryable,
            )
            entry: dict[str, Any] = {
                "report_id": outcome.report_id,
                "processing_status": outcome.processing_status.value,
                "idempotent_skip": outcome.idempotent_skip,
                "skip_reason": outcome.skip_reason,
                "error_code": outcome.error_code,
                "retryable": outcome.retryable,
                "result": outcome.result.to_canonical_dict() if outcome.result else None,
            }
            outcomes.append(entry)

        return {
            "correlation_id": request_id,
            "processed_count": len(outcomes),
            "outcomes": outcomes,
        }

    return _handle


class _UnconfiguredBoundary:
    """Fails explicitly until Member 4/Member 2 inject the approved persistence boundary."""

    def get_report(self, report_id: str) -> Any:
        raise AIServiceError(
            "ReportLookupPort is not wired. Inject Member 2's approved lookup boundary.",
            error_code="report_lookup_not_configured",
            retryable=False,
        )

    def persist_result(self, outcome: Any) -> Any:
        raise AIServiceError(
            "PersistencePort is not wired. Inject Member 2's approved persistence boundary.",
            error_code="persistence_not_configured",
            retryable=False,
        )


def lambda_handler(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    """Default AWS Lambda entry point (constructs adapters lazily from env vars).

    Member 4 wires Member 2's approved lookup/persistence implementations via
    `create_handler(...)` once the shared persistence adapter is finalized.
    """
    config = AIServiceConfig.from_env()
    logger = StructuredLogger(level=config.log_level)
    boundary = _UnconfiguredBoundary()
    handler = create_handler(
        config=config,
        image_analyzer=RekognitionAdapter(
            region_name=config.aws_region,
            max_labels=config.rekognition_max_labels,
            min_confidence=config.rekognition_min_confidence,
            animal_confidence_threshold=config.animal_confidence_threshold,
        ),
        weather_provider=build_weather_provider(config, logger=logger),
        report_lookup=boundary,
        persistence=boundary,
        logger=logger,
    )
    return handler(event, context)
