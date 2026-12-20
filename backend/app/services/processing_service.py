"""Validated, idempotent persistence boundary for Member 3's AI processing results.

Matches shared/contracts/ai-processing-contract.md and ai-result-schema.json.
Does NOT expose an unauthenticated public HTTP endpoint and does NOT duplicate
Rekognition, weather, vulnerability scoring, or care-gap clustering logic.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from app.core.errors import ConflictError, NotFoundError
from app.repositories.report_repository import ReportRepository
from app.schemas.ai_result import AIProcessingResult
from app.schemas.common import utc_now
from app.schemas.enums import ProcessingStatus, ReportStatus
from app.schemas.report import Report

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProcessingPersistOutcome:
    """Result of attempting to persist an AIProcessingResult."""

    report: Report
    outcome: str  # "applied" | "skipped_already_processed"


class ProcessingResultService:
    """Persists trusted AI processing outputs with conditional idempotency."""

    def __init__(self, *, repository: ReportRepository) -> None:
        self._repository = repository

    def apply_result(
        self, raw_result: AIProcessingResult | dict[str, Any]
    ) -> ProcessingPersistOutcome:
        """Validate and idempotently persist an AIProcessingResult for a report.

        - completed -> report status becomes 'open' (processing_error cleared)
        - partial   -> report status becomes 'open' (processing_error preserved)
        - failed    -> report status becomes 'failed' (processing_error preserved)
        - duplicate -> if report is no longer 'processing', safe no-op returning current state
        """
        start = time.perf_counter()
        result = (
            raw_result
            if isinstance(raw_result, AIProcessingResult)
            else AIProcessingResult.model_validate(raw_result)
        )

        logger.info(
            "processing_started",
            extra={
                "report_id": str(result.report_id),
                "processing_status": result.processing_status.value,
            },
        )

        existing = self._repository.get_report(result.report_id)
        if existing is None:
            logger.error(
                "processing_failed",
                extra={
                    "report_id": str(result.report_id),
                    "reason": "report_not_found",
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            raise NotFoundError(f"Report {result.report_id} not found for processing result")

        if existing.status != ReportStatus.PROCESSING:
            logger.info(
                "processing_skipped_already_processed",
                extra={
                    "report_id": str(result.report_id),
                    "current_status": existing.status.value,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            return ProcessingPersistOutcome(
                report=existing,
                outcome="skipped_already_processed",
            )

        if result.processing_status == ProcessingStatus.COMPLETED:
            target_status = ReportStatus.OPEN
            processing_error = None
            event_name = "processing_succeeded"
        elif result.processing_status == ProcessingStatus.PARTIAL:
            target_status = ReportStatus.OPEN
            processing_error = result.error_message or "Partial analysis result"
            event_name = "processing_partial"
        else:
            target_status = ReportStatus.FAILED
            processing_error = result.error_message or "AI processing failed"
            event_name = "processing_failed"

        try:
            updated = self._repository.apply_ai_result(
                report_id=result.report_id,
                animal_type=result.animal_type,
                rekognition_labels=result.rekognition_labels,
                weather=result.weather,
                vulnerability_score=result.vulnerability_score,
                risk_level=result.risk_level,
                new_status=target_status,
                processing_error=processing_error,
                updated_at=utc_now(),
            )
        except ConflictError:
            # Handle race condition where another duplicate event transitioned status first.
            latest = self._repository.get_report(result.report_id)
            if latest is None:
                raise NotFoundError(f"Report {result.report_id} not found")
            logger.info(
                "processing_skipped_already_processed",
                extra={
                    "report_id": str(result.report_id),
                    "current_status": latest.status.value,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            return ProcessingPersistOutcome(
                report=latest,
                outcome="skipped_already_processed",
            )

        logger.info(
            event_name,
            extra={
                "report_id": str(updated.report_id),
                "resulting_status": updated.status.value,
                "risk_level": updated.risk_level.value if updated.risk_level else None,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            },
        )
        return ProcessingPersistOutcome(report=updated, outcome="applied")
