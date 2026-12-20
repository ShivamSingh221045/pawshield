"""Unit tests for Phase 5 idempotent AI processing result persistence."""

from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError
from pydantic import ValidationError

from app.core.errors import ConflictError, NotFoundError
from app.repositories.dynamodb.report_repository import (
    DynamoDBReportRepository,
    to_dynamodb_value,
)
from app.repositories.report_repository import InMemoryReportRepository
from app.schemas.enums import AnimalType, ReportStatus, RiskLevel
from app.schemas.report import Report
from app.services.processing_service import ProcessingResultService


def _seed_processing_report(repo: InMemoryReportRepository) -> Report:
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    return repo.create_report(
        Report(
            report_id=rid,
            description="Stray dog shivering",
            latitude=26.7606,
            longitude=83.3732,
            image_key=f"reports/{rid}/abc.jpg",
            status=ReportStatus.PROCESSING,
            created_at=ts,
            updated_at=ts,
        )
    )


def test_completed_result_transitions_report_to_open() -> None:
    repo = InMemoryReportRepository()
    report = _seed_processing_report(repo)
    service = ProcessingResultService(repository=repo)

    res = service.apply_result(
        {
            "report_id": str(report.report_id),
            "animal_type": "dog",
            "rekognition_labels": [{"name": "Dog", "confidence": 98.5}],
            "weather": {"temperature_c": 5, "condition": "cold", "precipitation": 0},
            "vulnerability_score": 85,
            "risk_level": "critical",
            "processing_status": "completed",
        }
    )

    assert res.outcome == "applied"
    assert res.report.status == ReportStatus.OPEN
    assert res.report.animal_type == AnimalType.DOG
    assert res.report.vulnerability_score == 85
    assert res.report.risk_level == RiskLevel.CRITICAL
    assert res.report.processing_error is None


def test_partial_result_preserves_unknown_weather_and_error() -> None:
    repo = InMemoryReportRepository()
    report = _seed_processing_report(repo)
    service = ProcessingResultService(repository=repo)

    res = service.apply_result(
        {
            "report_id": str(report.report_id),
            "animal_type": "cat",
            "rekognition_labels": [{"name": "Cat", "confidence": 94.0}],
            "weather": {"temperature_c": None, "condition": "unknown", "precipitation": None},
            "vulnerability_score": 50,
            "risk_level": "medium",
            "processing_status": "partial",
            "error_message": "OpenWeatherMap quota exceeded",
        }
    )

    assert res.outcome == "applied"
    assert res.report.status == ReportStatus.OPEN
    assert res.report.weather is not None
    assert res.report.weather.temperature_c is None
    assert res.report.weather.condition == "unknown"
    assert res.report.processing_error == "OpenWeatherMap quota exceeded"


def test_failed_result_marks_report_failed_not_open() -> None:
    repo = InMemoryReportRepository()
    report = _seed_processing_report(repo)
    service = ProcessingResultService(repository=repo)

    res = service.apply_result(
        {
            "report_id": str(report.report_id),
            "animal_type": "unknown",
            "rekognition_labels": [],
            "weather": None,
            "vulnerability_score": None,
            "risk_level": None,
            "processing_status": "failed",
            "error_message": "Corrupt image bytes",
        }
    )

    assert res.outcome == "applied"
    assert res.report.status == ReportStatus.FAILED
    assert res.report.processing_error == "Corrupt image bytes"


def test_duplicate_event_is_idempotent_noop() -> None:
    repo = InMemoryReportRepository()
    report = _seed_processing_report(repo)
    service = ProcessingResultService(repository=repo)

    first = service.apply_result(
        {
            "report_id": str(report.report_id),
            "animal_type": "dog",
            "rekognition_labels": [{"name": "Dog", "confidence": 97.0}],
            "weather": {"temperature_c": 4, "condition": "cold", "precipitation": 0},
            "vulnerability_score": 80,
            "risk_level": "high",
            "processing_status": "completed",
        }
    )
    assert first.outcome == "applied"

    # Volunteer claims it before duplicate S3 event arrives
    repo.claim_report(
        report_id=report.report_id,
        volunteer_id="vol-1",
        updated_at=datetime(2026, 12, 19, 18, 5, 0, tzinfo=timezone.utc),
    )

    duplicate = service.apply_result(
        {
            "report_id": str(report.report_id),
            "animal_type": "cat",
            "rekognition_labels": [],
            "weather": None,
            "vulnerability_score": 10,
            "risk_level": "low",
            "processing_status": "failed",
            "error_message": "late duplicate",
        }
    )
    assert duplicate.outcome == "skipped_already_processed"
    assert duplicate.report.status == ReportStatus.CLAIMED
    assert duplicate.report.assigned_volunteer_id == "vol-1"
    assert duplicate.report.animal_type == AnimalType.DOG


def test_missing_report_raises_not_found() -> None:
    repo = InMemoryReportRepository()
    service = ProcessingResultService(repository=repo)
    with pytest.raises(NotFoundError):
        service.apply_result(
            {
                "report_id": str(uuid4()),
                "animal_type": "unknown",
                "rekognition_labels": [],
                "weather": None,
                "vulnerability_score": None,
                "risk_level": None,
                "processing_status": "failed",
            }
        )


def test_invalid_score_or_extra_field_rejected() -> None:
    repo = InMemoryReportRepository()
    service = ProcessingResultService(repository=repo)
    with pytest.raises(ValidationError):
        service.apply_result(
            {
                "report_id": str(uuid4()),
                "animal_type": "dog",
                "rekognition_labels": [],
                "weather": None,
                "vulnerability_score": 150,
                "risk_level": "critical",
                "processing_status": "completed",
            }
        )


def test_dynamodb_apply_ai_result_checks_processing_condition() -> None:
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    updated = Report(
        report_id=rid,
        description="Dog",
        latitude=26.76,
        longitude=83.37,
        image_key=f"reports/{rid}/a.jpg",
        animal_type=AnimalType.DOG,
        vulnerability_score=85,
        risk_level=RiskLevel.CRITICAL,
        status=ReportStatus.OPEN,
        created_at=ts,
        updated_at=ts,
    )
    table = MagicMock()
    table.update_item.return_value = {
        "Attributes": to_dynamodb_value(updated.model_dump(mode="json"))
    }
    resource = MagicMock()
    resource.Table.return_value = table
    repo = DynamoDBReportRepository(
        dynamodb_resource=resource,
        table_name="pawshield-reports",
        status_index_name="gsi_status_created_at",
    )

    result = repo.apply_ai_result(
        report_id=rid,
        animal_type=AnimalType.DOG,
        rekognition_labels=[],
        weather=None,
        vulnerability_score=85,
        risk_level=RiskLevel.CRITICAL,
        new_status=ReportStatus.OPEN,
        processing_error=None,
        updated_at=ts,
    )
    assert result.status == ReportStatus.OPEN
    assert table.update_item.call_args.kwargs["ConditionExpression"] == "#status = :processing"

    table.update_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "already processed"}},
        "UpdateItem",
    )
    with pytest.raises(ConflictError):
        repo.apply_ai_result(
            report_id=rid,
            animal_type=AnimalType.DOG,
            rekognition_labels=[],
            weather=None,
            vulnerability_score=85,
            risk_level=RiskLevel.CRITICAL,
            new_status=ReportStatus.OPEN,
            processing_error=None,
            updated_at=ts,
        )
