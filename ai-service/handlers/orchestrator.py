"""End-to-end AI processing orchestrator with explicit failure & idempotency handling."""

from __future__ import annotations

import time
import uuid

from core.config import AIServiceConfig
from core.errors import AIServiceError, InvalidImageKeyError, ReportNotFoundError
from core.logging import StructuredLogger, utc_now_iso
from handlers.ports import PersistencePort, ReportLookupPort
from handlers.s3_event import S3ObjectEvent
from inference.label_normalizer import normalize_labels
from inference.rekognition_client import ImageAnalysisOutcome, ImageAnalyzer
from schemas.enums import (
    PROTECTED_REPORT_STATUSES,
    AnimalType,
    ProcessingStatus,
    ReportStatus,
)
from schemas.results import AIProcessingResult, ProcessingOutcome
from vulnerability.scoring import calculate_vulnerability
from vulnerability.thresholds import ScoringPolicy
from weather.evidence import build_evidence_bundle
from weather.provider import WeatherFetchOutcome, WeatherProvider


class AIProcessingOrchestrator:
    """Coordinates image evidence -> weather -> deterministic scoring -> persistence."""

    def __init__(
        self,
        *,
        config: AIServiceConfig,
        image_analyzer: ImageAnalyzer,
        weather_provider: WeatherProvider,
        report_lookup: ReportLookupPort,
        persistence: PersistencePort,
        logger: StructuredLogger | None = None,
        scoring_policy: ScoringPolicy | None = None,
    ) -> None:
        self._config = config
        self._image_analyzer = image_analyzer
        self._weather_provider = weather_provider
        self._report_lookup = report_lookup
        self._persistence = persistence
        self._logger = logger or StructuredLogger(level=config.log_level)
        self._scoring_policy = scoring_policy or ScoringPolicy(
            missing_data_policy=config.scoring_missing_data_policy
        )

    def _build_failed_outcome(
        self,
        *,
        report_id: str,
        correlation_id: str,
        error_code: str,
        error_message: str,
        retryable: bool,
        animal_type: AnimalType = AnimalType.UNKNOWN,
    ) -> ProcessingOutcome:
        result = AIProcessingResult(
            report_id=report_id,
            animal_type=animal_type,
            rekognition_labels=[],
            weather=None,
            vulnerability_score=None,
            risk_level=None,
            processing_status=ProcessingStatus.FAILED,
            error_code=error_code,
            error_message=error_message,
            retryable=retryable,
            processed_at=utc_now_iso(),
        )
        return ProcessingOutcome(
            report_id=report_id,
            target_report_status=ReportStatus.FAILED,
            processing_status=ProcessingStatus.FAILED,
            result=result,
            error_code=error_code,
            error_message=error_message,
            retryable=retryable,
            correlation_id=correlation_id,
        )

    def process_s3_object(
        self,
        s3_event: S3ObjectEvent,
        *,
        correlation_id: str | None = None,
        raise_on_retryable: bool = True,
    ) -> ProcessingOutcome:
        """Process a single validated S3 ObjectCreated event safely and idempotently."""
        corr_id = correlation_id or str(uuid.uuid4())
        started = time.perf_counter()
        report_id = s3_event.report_id

        self._logger.info(
            "processing_started",
            report_id=report_id,
            correlation_id=corr_id,
            event_name=s3_event.event_name,
        )

        # 1. Look up report metadata through Member 2's boundary.
        report = self._report_lookup.get_report(report_id)
        if report is None:
            err = ReportNotFoundError(
                f"Report metadata not found for report_id '{report_id}'."
            )
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            self._logger.warning(
                "processing_report_missing",
                report_id=report_id,
                correlation_id=corr_id,
                error_code=err.error_code,
                retryable=err.retryable,
                duration_ms=duration_ms,
            )
            if raise_on_retryable:
                raise err
            return ProcessingOutcome(
                report_id=report_id,
                target_report_status=None,
                processing_status=ProcessingStatus.FAILED,
                error_code=err.error_code,
                error_message=str(err),
                retryable=True,
                correlation_id=corr_id,
            )

        # 2. Idempotency / non-regression guard for claimed, in-progress, rescued, or closed reports.
        if report.status in PROTECTED_REPORT_STATUSES:
            outcome = ProcessingOutcome(
                report_id=report_id,
                target_report_status=None,
                processing_status=ProcessingStatus.COMPLETED,
                idempotent_skip=True,
                skip_reason=f"protected_status:{report.status.value}",
                correlation_id=corr_id,
            )
            self._logger.info(
                "processing_skipped_idempotent",
                report_id=report_id,
                correlation_id=corr_id,
                skip_reason=outcome.skip_reason,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            return outcome

        # 3. Verify uploaded S3 key matches the report's contracted image_key.
        if report.image_key.lstrip("/") != s3_event.object_key.lstrip("/"):
            err = InvalidImageKeyError(
                "Uploaded S3 object key does not match report's registered image_key."
            )
            outcome = self._build_failed_outcome(
                report_id=report_id,
                correlation_id=corr_id,
                error_code=err.error_code,
                error_message=str(err),
                retryable=False,
                animal_type=report.animal_type,
            )
            self._persistence.persist_result(outcome)
            self._logger.error(
                "processing_failed",
                report_id=report_id,
                correlation_id=corr_id,
                error_code=err.error_code,
                retryable=False,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            return outcome

        # 4. Run image analysis (Rekognition adapter).
        image_outcome: ImageAnalysisOutcome
        try:
            image_outcome = self._image_analyzer.analyze_s3_image(
                s3_event.bucket,
                s3_event.object_key,
            )
        except AIServiceError as exc:
            if exc.retryable and raise_on_retryable:
                self._logger.warning(
                    "processing_retryable_image_error",
                    report_id=report_id,
                    correlation_id=corr_id,
                    error_code=exc.error_code,
                    retryable=True,
                    duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
                )
                raise
            empty_summary = normalize_labels([], confidence_threshold=self._config.animal_confidence_threshold)
            image_outcome = ImageAnalysisOutcome(
                available=False,
                summary=empty_summary,
                error_code=exc.error_code,
                error_message=str(exc),
                retryable=exc.retryable,
            )

        # 5. Retrieve current weather for validated report coordinates.
        weather_outcome: WeatherFetchOutcome
        try:
            weather_outcome = self._weather_provider.get_current_weather(
                report.latitude,
                report.longitude,
            )
        except AIServiceError as exc:
            if exc.retryable and raise_on_retryable:
                self._logger.warning(
                    "processing_retryable_weather_error",
                    report_id=report_id,
                    correlation_id=corr_id,
                    error_code=exc.error_code,
                    retryable=True,
                    duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
                )
                raise
            weather_outcome = WeatherFetchOutcome(
                available=False,
                observation=None,
                error_code=exc.error_code,
                error_message=str(exc),
                retryable=exc.retryable,
            )

        # 6. Build pure evidence bundle (preserves uncertainty & missing signals).
        evidence = build_evidence_bundle(
            report_id=report_id,
            image_outcome=image_outcome,
            weather_outcome=weather_outcome,
            report_description=report.description,
        )

        # 7. Compute deterministic explainable vulnerability score.
        assessment = calculate_vulnerability(evidence, policy=self._scoring_policy)

        # 8. Determine explicit processing_status and target report status.
        if not evidence.visual_available and not evidence.weather_available:
            processing_status = ProcessingStatus.FAILED
            target_status = ReportStatus.FAILED
            err_code = image_outcome.error_code or weather_outcome.error_code or "all_providers_failed"
            err_msg = "; ".join(
                msg for msg in (image_outcome.error_message, weather_outcome.error_message) if msg
            ) or "Both image analysis and weather retrieval failed."
            retryable = image_outcome.retryable or weather_outcome.retryable
        elif not evidence.visual_available or not evidence.weather_available:
            processing_status = ProcessingStatus.PARTIAL
            # Keep partial reports visible to volunteers (matches backend ProcessingResultService);
            # weather/score remain null so the UI can flag them as degraded/unscored.
            target_status = ReportStatus.OPEN
            err_code = image_outcome.error_code or weather_outcome.error_code
            err_msg = image_outcome.error_message or weather_outcome.error_message
            retryable = image_outcome.retryable or weather_outcome.retryable
        elif evidence.label_summary.needs_manual_review:
            processing_status = ProcessingStatus.NEEDS_REVIEW
            target_status = ReportStatus.OPEN
            err_code = None
            err_msg = None
            retryable = False
        else:
            processing_status = ProcessingStatus.COMPLETED
            target_status = ReportStatus.OPEN
            err_code = None
            err_msg = None
            retryable = False

        # Preserve reporter-supplied animal_type only? No: canonical AI result reports AI evidence conservatively.
        result = AIProcessingResult(
            report_id=report_id,
            animal_type=evidence.animal_type,
            rekognition_labels=evidence.rekognition_labels,
            weather=evidence.weather,
            vulnerability_score=assessment.vulnerability_score,
            risk_level=assessment.risk_level,
            processing_status=processing_status,
            scoring_assessment=assessment,
            label_summary=evidence.label_summary,
            missing_signals=evidence.missing_signals,
            uncertainty_flags=evidence.uncertainty_flags,
            error_code=err_code,
            error_message=err_msg,
            retryable=retryable,
            processed_at=utc_now_iso(),
        )

        outcome = ProcessingOutcome(
            report_id=report_id,
            target_report_status=target_status,
            processing_status=processing_status,
            result=result,
            error_code=err_code,
            error_message=err_msg,
            retryable=retryable,
            correlation_id=corr_id,
        )

        # 9. Persist through Member 2's approved boundary (never regress later statuses).
        persist_result = self._persistence.persist_result(outcome)
        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)

        if persist_result.idempotent_skip:
            outcome = ProcessingOutcome(
                report_id=report_id,
                target_report_status=None,
                processing_status=processing_status,
                idempotent_skip=True,
                skip_reason=persist_result.reason,
                result=result,
                correlation_id=corr_id,
            )
            self._logger.info(
                "processing_skipped_idempotent",
                report_id=report_id,
                correlation_id=corr_id,
                skip_reason=persist_result.reason,
                duration_ms=duration_ms,
            )
            return outcome

        log_event = {
            ProcessingStatus.COMPLETED: "processing_completed",
            ProcessingStatus.NEEDS_REVIEW: "processing_needs_review",
            ProcessingStatus.PARTIAL: "processing_partial",
            ProcessingStatus.FAILED: "processing_failed",
        }[processing_status]
        log_fn = self._logger.error if processing_status == ProcessingStatus.FAILED else self._logger.info
        log_fn(
            log_event,
            report_id=report_id,
            correlation_id=corr_id,
            processing_status=processing_status.value,
            animal_type=result.animal_type.value,
            risk_level=result.risk_level.value if result.risk_level else None,
            vulnerability_score=result.vulnerability_score,
            error_code=err_code,
            retryable=retryable,
            duration_ms=duration_ms,
        )
        return outcome
