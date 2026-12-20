"""Unit tests for canonical Pydantic schemas matching shared/contracts/."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import (
    AIProcessingResult,
    AnimalType,
    CreateReportRequest,
    NearbyVolunteerMatch,
    ProcessingStatus,
    Report,
    ReportStatus,
    RiskLevel,
    UpsertVolunteerRequest,
    VolunteerAvailability,
)


def test_canonical_enums_match_contract() -> None:
    assert [e.value for e in AnimalType] == ["dog", "cat", "other", "unknown"]
    assert [e.value for e in RiskLevel] == ["low", "medium", "high", "critical"]
    assert [e.value for e in ReportStatus] == [
        "processing",
        "open",
        "claimed",
        "in_progress",
        "rescued",
        "closed",
        "failed",
    ]
    assert [e.value for e in VolunteerAvailability] == ["available", "unavailable"]
    assert [e.value for e in ProcessingStatus] == ["completed", "partial", "failed"]


def test_create_report_request_valid() -> None:
    req = CreateReportRequest(
        description="Stray dog shivering",
        latitude=26.7606,
        longitude=83.3732,
        content_type="image/jpeg",
        file_size_bytes=204800,
    )
    assert req.latitude == 26.7606
    assert req.content_type.value == "image/jpeg"


@pytest.mark.parametrize(
    "extra_field,extra_value",
    [
        ("risk_level", "critical"),
        ("vulnerability_score", 99),
        ("rekognition_labels", [{"name": "Dog", "confidence": 99.0}]),
        ("weather", {"temperature_c": -5, "condition": "snow", "precipitation": 5}),
        ("assigned_volunteer_id", "vol-attacker"),
        ("status", "open"),
        ("image_key", "reports/custom/evil.jpg"),
    ],
)
def test_create_report_rejects_client_injected_privileged_fields(
    extra_field: str, extra_value: object
) -> None:
    payload = {
        "description": "Stray dog shivering",
        "latitude": 26.7606,
        "longitude": 83.3732,
        "content_type": "image/jpeg",
        "file_size_bytes": 1024,
        extra_field: extra_value,
    }
    with pytest.raises(ValidationError):
        CreateReportRequest.model_validate(payload)


def test_create_report_validates_bounds_and_mime_type() -> None:
    base = {
        "description": "Stray cat near gate",
        "latitude": 26.7606,
        "longitude": 83.3732,
        "content_type": "image/png",
        "file_size_bytes": 1024,
    }
    with pytest.raises(ValidationError):
        CreateReportRequest.model_validate({**base, "latitude": 91.0})
    with pytest.raises(ValidationError):
        CreateReportRequest.model_validate({**base, "longitude": -181.0})
    with pytest.raises(ValidationError):
        CreateReportRequest.model_validate({**base, "content_type": "application/pdf"})
    with pytest.raises(ValidationError):
        CreateReportRequest.model_validate({**base, "file_size_bytes": 0})


def test_report_serializes_utc_iso_timestamps() -> None:
    rid = uuid4()
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    report = Report(
        report_id=rid,
        description="Stray dog shivering",
        latitude=26.7606,
        longitude=83.3732,
        image_key=f"reports/{rid}/image.jpg",
        created_at=ts,
        updated_at=ts,
    )
    dumped = report.model_dump(mode="json")
    assert dumped["created_at"] == "2026-12-19T18:00:00Z"
    assert dumped["updated_at"] == "2026-12-19T18:00:00Z"
    assert dumped["status"] == "processing"
    assert dumped["assigned_volunteer_id"] is None


def test_volunteer_request_forbids_client_supplied_id() -> None:
    with pytest.raises(ValidationError):
        UpsertVolunteerRequest.model_validate(
            {
                "volunteer_id": "vol-spoofed",
                "name": "Asha",
                "latitude": 26.76,
                "longitude": 83.37,
                "max_radius_km": 10,
                "availability": "available",
            }
        )


def test_nearby_volunteer_match_excludes_private_fields() -> None:
    with pytest.raises(ValidationError):
        NearbyVolunteerMatch.model_validate(
            {
                "volunteer_id": "vol-1",
                "name": "Asha",
                "distance_km": 1.5,
                "availability": "available",
                "contact_info": "secret@example.org",
            }
        )


def test_ai_processing_result_matches_contract() -> None:
    rid = uuid4()
    result = AIProcessingResult(
        report_id=rid,
        animal_type=AnimalType.DOG,
        rekognition_labels=[{"name": "Dog", "confidence": 98.5}],
        weather={"temperature_c": 5, "condition": "cold", "precipitation": 0},
        vulnerability_score=85,
        risk_level=RiskLevel.CRITICAL,
        processing_status=ProcessingStatus.COMPLETED,
    )
    assert result.vulnerability_score == 85
    assert result.processing_status == ProcessingStatus.COMPLETED
