"""Report repository interface and in-memory mock implementation."""

from __future__ import annotations

from datetime import datetime
from threading import Lock
from typing import Any, Protocol
from uuid import UUID

from app.core.errors import ConflictError
from app.repositories.pagination import decode_next_token, encode_next_token
from app.schemas.common import format_utc_iso
from app.schemas.enums import AnimalType, ReportStatus, RiskLevel
from app.schemas.report import RekognitionLabel, Report, WeatherSnapshot


class ReportRepository(Protocol):
    """Persistence contract for PawShield animal rescue reports."""

    def create_report(self, report: Report) -> Report:
        """Persist a new report. Raises ConflictError if report_id already exists."""
        ...

    def get_report(self, report_id: UUID) -> Report | None:
        """Return a report by ID, or None if not found."""
        ...

    def list_reports(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
        limit: int = 25,
        next_token: str | None = None,
    ) -> tuple[list[Report], str | None]:
        """Return (reports, next_token) ordered newest-first."""
        ...

    def claim_report(
        self,
        *,
        report_id: UUID,
        volunteer_id: str,
        updated_at: datetime,
    ) -> Report:
        """Atomically claim an open unassigned report. Raises ConflictError on race/invalid state."""
        ...

    def transition_status(
        self,
        *,
        report_id: UUID,
        expected_status: ReportStatus,
        new_status: ReportStatus,
        updated_at: datetime,
        clear_volunteer: bool = False,
        required_volunteer_id: str | None = None,
    ) -> Report:
        """Conditionally transition report status. Raises ConflictError if state changed."""
        ...

    def apply_ai_result(
        self,
        *,
        report_id: UUID,
        animal_type: AnimalType,
        rekognition_labels: list[RekognitionLabel],
        weather: WeatherSnapshot | None,
        vulnerability_score: int | None,
        risk_level: RiskLevel | None,
        new_status: ReportStatus,
        processing_error: str | None,
        updated_at: datetime,
    ) -> Report:
        """Conditionally persist AI output only when status is 'processing'.

        Raises ConflictError if the report is no longer in 'processing' status.
        """
        ...


class InMemoryReportRepository:
    """Thread-safe local mock repository for offline dev and unit tests.

    Mirrors DynamoDB conditional-write conflict semantics and opaque pagination.
    """

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._lock = Lock()

    def create_report(self, report: Report) -> Report:
        key = str(report.report_id)
        if key in self._items:
            raise ConflictError(f"Report {key} already exists")
        stored = report.model_dump(mode="json")
        # Simulate internal persistence attribute that must never leak publicly.
        stored["_internal_pk"] = f"REPORT#{key}"
        self._items[key] = stored
        return self._to_public_report(stored)

    def get_report(self, report_id: UUID) -> Report | None:
        stored = self._items.get(str(report_id))
        if stored is None:
            return None
        return self._to_public_report(stored)

    def list_reports(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
        limit: int = 25,
        next_token: str | None = None,
    ) -> tuple[list[Report], str | None]:
        cursor = decode_next_token(next_token)
        offset = 0
        if cursor is not None:
            raw_offset = cursor.get("offset")
            if not isinstance(raw_offset, int) or raw_offset < 0:
                from app.core.errors import BadRequestError

                raise BadRequestError("Invalid pagination token")
            offset = raw_offset

        records = list(self._items.values())
        if status is not None:
            records = [item for item in records if item.get("status") == status.value]
        if risk_level is not None:
            records = [
                item for item in records if item.get("risk_level") == risk_level.value
            ]

        # Order newest-first by (created_at, report_id) for deterministic paging.
        records.sort(
            key=lambda item: (item["created_at"], item["report_id"]),
            reverse=True,
        )

        page = records[offset : offset + limit]
        next_offset = offset + limit
        new_token = (
            encode_next_token({"offset": next_offset})
            if next_offset < len(records)
            else None
        )
        return [self._to_public_report(item) for item in page], new_token

    def claim_report(
        self,
        *,
        report_id: UUID,
        volunteer_id: str,
        updated_at: datetime,
    ) -> Report:
        key = str(report_id)
        with self._lock:
            stored = self._items.get(key)
            if stored is None:
                raise ConflictError("Report is not available to claim")
            if (
                stored.get("status") != ReportStatus.OPEN.value
                or stored.get("assigned_volunteer_id") is not None
            ):
                raise ConflictError("Report is already claimed or not in open status")
            stored["status"] = ReportStatus.CLAIMED.value
            stored["assigned_volunteer_id"] = volunteer_id
            stored["updated_at"] = format_utc_iso(updated_at)
            return self._to_public_report(stored)

    def transition_status(
        self,
        *,
        report_id: UUID,
        expected_status: ReportStatus,
        new_status: ReportStatus,
        updated_at: datetime,
        clear_volunteer: bool = False,
        required_volunteer_id: str | None = None,
    ) -> Report:
        key = str(report_id)
        with self._lock:
            stored = self._items.get(key)
            if stored is None:
                raise ConflictError("Report state changed during update")
            if stored.get("status") != expected_status.value:
                raise ConflictError("Report status changed concurrently; please retry")
            if (
                required_volunteer_id is not None
                and stored.get("assigned_volunteer_id") != required_volunteer_id
            ):
                raise ConflictError("Report assignee changed concurrently; please retry")
            stored["status"] = new_status.value
            if clear_volunteer:
                stored["assigned_volunteer_id"] = None
            stored["updated_at"] = format_utc_iso(updated_at)
            return self._to_public_report(stored)

    def apply_ai_result(
        self,
        *,
        report_id: UUID,
        animal_type: AnimalType,
        rekognition_labels: list[RekognitionLabel],
        weather: WeatherSnapshot | None,
        vulnerability_score: int | None,
        risk_level: RiskLevel | None,
        new_status: ReportStatus,
        processing_error: str | None,
        updated_at: datetime,
    ) -> Report:
        key = str(report_id)
        with self._lock:
            stored = self._items.get(key)
            if stored is None or stored.get("status") != ReportStatus.PROCESSING.value:
                raise ConflictError("Report is no longer in processing status")
            stored["animal_type"] = animal_type.value
            stored["rekognition_labels"] = [
                lbl.model_dump(mode="json") for lbl in rekognition_labels
            ]
            stored["weather"] = (
                weather.model_dump(mode="json") if weather is not None else None
            )
            stored["vulnerability_score"] = vulnerability_score
            stored["risk_level"] = risk_level.value if risk_level is not None else None
            stored["status"] = new_status.value
            stored["processing_error"] = processing_error
            stored["updated_at"] = format_utc_iso(updated_at)
            return self._to_public_report(stored)

    @staticmethod
    def _to_public_report(raw: dict[str, Any]) -> Report:
        """Strip internal persistence attributes before constructing public Report."""
        cleaned = {k: v for k, v in raw.items() if not k.startswith("_")}
        return Report.model_validate(cleaned)
