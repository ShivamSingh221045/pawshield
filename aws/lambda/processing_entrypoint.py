"""Thin AWS Lambda wiring entrypoint for PawShield AI Processing (Member 4).

This file contains ZERO business, scoring, Rekognition, weather, or persistence logic.
It strictly wires:
  - Member 3's `handlers.processing_handler.create_handler` (processing orchestration)
  - Member 2's `app.repositories.dynamodb.report_repository.DynamoDBReportRepository`
    and `app.services.processing_service.ProcessingResultService` (approved boundary)

Required package layout in the Lambda zip / build directory:
  - processing_entrypoint.py          (this file)
  - core/, handlers/, inference/, preprocessing/, schemas/, vulnerability/, weather/, care_gap/, matching/
                                      (copied from ai-service/)
  - app/                              (copied from backend/app/)

Note: Member 3's default `handlers.processing_handler.lambda_handler` intentionally
raises `report_lookup_not_configured` / `persistence_not_configured` until wired
through `create_handler(...)` with Member 2's approved boundary.
"""

from __future__ import annotations

import json
import logging
import os
import time
from functools import lru_cache
from typing import Any, Mapping
from uuid import UUID

import boto3

# Member 3 imports (ai-service root)
from core.config import AIServiceConfig
from handlers.ports import PersistResult
from handlers.processing_handler import create_handler
from inference.rekognition_client import RekognitionAdapter
from schemas.inputs import ReportContext
from schemas.results import ProcessingOutcome
from weather.factory import build_weather_provider

# Member 2 imports (backend root)
from app.repositories.dynamodb.report_repository import DynamoDBReportRepository
from app.services.processing_service import ProcessingResultService

logger = logging.getLogger(__name__)


def _resolve_ssm_secret_if_configured(env: Mapping[str, str], param_env_key: str) -> str | None:
    """Fetch a SecureString secret from SSM Parameter Store without logging its value."""
    param_name = env.get(param_env_key, "").strip()
    if not param_name:
        return None
    region = env.get("AWS_REGION") or None
    ssm = boto3.client("ssm", region_name=region)
    resp = ssm.get_parameter(Name=param_name, WithDecryption=True)
    return resp.get("Parameter", {}).get("Value")


class _BackendReportLookupAdapter:
    """Adapts Member 2's DynamoDBReportRepository to Member 3's ReportLookupPort."""

    def __init__(self, repository: DynamoDBReportRepository) -> None:
        self._repository = repository

    def get_report(self, report_id: str) -> ReportContext | None:
        report = self._repository.get_report(UUID(report_id))
        if report is None:
            return None
        return ReportContext(
            report_id=str(report.report_id),
            image_key=report.image_key,
            latitude=report.latitude,
            longitude=report.longitude,
            description=report.description,
            status=report.status.value,
            animal_type=report.animal_type.value,
        )


class _BackendPersistenceAdapter:
    """Adapts Member 2's ProcessingResultService to Member 3's PersistencePort."""

    def __init__(self, service: ProcessingResultService) -> None:
        self._service = service

    def persist_result(self, outcome: ProcessingOutcome) -> PersistResult:
        if not outcome.report_id:
            return PersistResult(persisted=False, reason="missing_report_id")

        if outcome.result is None:
            # Synthesize explicit failed contract payload for permanent pre-analysis errors.
            payload: dict[str, Any] = {
                "report_id": outcome.report_id,
                "animal_type": "unknown",
                "rekognition_labels": [],
                "weather": None,
                "vulnerability_score": None,
                "risk_level": None,
                "processing_status": outcome.processing_status.value,
                "error_message": outcome.error_message or outcome.error_code or "Processing failed",
            }
        else:
            payload = outcome.result.to_canonical_dict()
            # Preserve error_message (excluded from to_canonical_dict) for partial/failed states.
            err_msg = outcome.error_message or outcome.result.error_message
            if err_msg:
                payload["error_message"] = err_msg

        # Reconciliation R6: map optional 'needs_review' -> canonical 'partial' for Member 2 contract.
        if payload.get("processing_status") == "needs_review":
            payload["processing_status"] = "partial"
            payload.setdefault("error_message", "Uncertain AI result flagged for manual review")

        persist_outcome = self._service.apply_result(payload)
        if persist_outcome.outcome == "skipped_already_processed":
            return PersistResult(
                persisted=False,
                idempotent_skip=True,
                reason="already_processed",
            )
        return PersistResult(persisted=True)


@lru_cache(maxsize=1)
def _build_wired_handler() -> Any:
    """Construct Lambda handler lazily on cold start (never during import)."""
    env = dict(os.environ)

    # Transition alias: support canonical S3_IMAGES_BUCKET even before Member 3 rename (R1).
    if not env.get("UPLOAD_BUCKET") and env.get("S3_IMAGES_BUCKET"):
        env["UPLOAD_BUCKET"] = env["S3_IMAGES_BUCKET"]

    # Resolve weather API key securely from SSM Parameter Store if configured (never logged).
    if not env.get("WEATHER_API_KEY"):
        ssm_key = _resolve_ssm_secret_if_configured(env, "WEATHER_API_KEY_PARAMETER_NAME")
        if ssm_key:
            env["WEATHER_API_KEY"] = ssm_key

    config = AIServiceConfig.from_env(env)
    region = config.aws_region or env.get("AWS_REGION")

    reports_table = env.get("REPORTS_TABLE_NAME", "").strip()
    if not reports_table:
        raise RuntimeError("REPORTS_TABLE_NAME must be set for AI Processing Lambda.")
    status_index = env.get("REPORTS_STATUS_INDEX_NAME", "gsi_status_created_at").strip()

    rekognition_client = boto3.client("rekognition", region_name=region)
    dynamodb_resource = boto3.resource("dynamodb", region_name=region)

    repository = DynamoDBReportRepository(
        dynamodb_resource=dynamodb_resource,
        table_name=reports_table,
        status_index_name=status_index,
    )
    processing_service = ProcessingResultService(repository=repository)

    return create_handler(
        config=config,
        image_analyzer=RekognitionAdapter(client=rekognition_client, config=config),
        weather_provider=build_weather_provider(config),
        report_lookup=_BackendReportLookupAdapter(repository),
        persistence=_BackendPersistenceAdapter(processing_service),
        raise_on_retryable=True,
    )


def _emit_structured_log(level: int, event_name: str, **fields: Any) -> None:
    """Emit a single-line JSON log with non-sensitive operational fields only.

    Never pass image bytes, presigned URLs, query strings, secrets, API keys,
    personal contact details, or exact volunteer coordinates.
    """
    payload = {"event": event_name, **fields}
    logger.log(level, json.dumps(payload, separators=(",", ":"), default=str))


def lambda_handler(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint configured in aws/infrastructure/template.yaml."""
    request_id = getattr(context, "aws_request_id", None) or "unknown"
    start = time.perf_counter()
    try:
        handler = _build_wired_handler()
        response = handler(event, context)
    except Exception as exc:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        _emit_structured_log(
            logging.ERROR,
            "processing_entrypoint_failed",
            request_id=request_id,
            duration_ms=duration_ms,
            error_code=type(exc).__name__,
        )
        raise

    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    processed_count = response.get("processed_count") if isinstance(response, Mapping) else None
    _emit_structured_log(
        logging.INFO,
        "processing_entrypoint_completed",
        request_id=request_id,
        duration_ms=duration_ms,
        processed_count=processed_count,
    )
    return response
