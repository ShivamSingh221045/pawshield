"""Business orchestration for report creation, upload confirmation, lookup, and listing."""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from app.core.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.integrations.s3 import ObjectStorageService
from app.repositories.report_repository import ReportRepository
from app.repositories.volunteer_repository import VolunteerRepository
from app.schemas.common import utc_now
from app.schemas.enums import (
    AnimalType,
    ImageContentType,
    ReportStatus,
    RiskLevel,
    VolunteerAvailability,
)
from app.schemas.report import (
    ConfirmUploadResponse,
    CreateReportRequest,
    CreateReportResponse,
    HeatmapResponse,
    Report,
    ReportListResponse,
    UpdateStatusRequest,
)
from app.services.heatmap_service import HeatmapProvider

logger = logging.getLogger(__name__)

_CONTENT_TYPE_EXTENSIONS: dict[ImageContentType, str] = {
    ImageContentType.JPEG: "jpg",
    ImageContentType.PNG: "png",
}
_EXTENSION_CONTENT_TYPES: dict[str, str] = {
    ext: mime.value for mime, ext in _CONTENT_TYPE_EXTENSIONS.items()
}

# Approved transition matrix for PATCH /api/v1/reports/{id}/status.
# Note: processing -> open|failed is reserved for the AI workflow (Phase 5).
# Note: open -> claimed must use POST /api/v1/reports/{id}/claim (atomic write).
_ALLOWED_STATUS_TRANSITIONS: dict[ReportStatus, set[ReportStatus]] = {
    ReportStatus.CLAIMED: {
        ReportStatus.IN_PROGRESS,
        ReportStatus.OPEN,
        ReportStatus.CLOSED,
    },
    ReportStatus.IN_PROGRESS: {
        ReportStatus.RESCUED,
        ReportStatus.CLOSED,
    },
    ReportStatus.RESCUED: {
        ReportStatus.CLOSED,
    },
    ReportStatus.FAILED: {
        ReportStatus.PROCESSING,
        ReportStatus.CLOSED,
    },
}


class ReportService:
    """Coordinates report metadata lifecycle and private S3 upload verification."""

    def __init__(
        self,
        *,
        repository: ReportRepository,
        storage_service: ObjectStorageService,
        heatmap_provider: HeatmapProvider,
        allowed_content_types: list[str],
        max_image_size_bytes: int,
        volunteer_repository: VolunteerRepository | None = None,
    ) -> None:
        self._repository = repository
        self._storage = storage_service
        self._heatmap_provider = heatmap_provider
        self._allowed_content_types = set(allowed_content_types)
        self._max_image_size_bytes = max_image_size_bytes
        self._volunteers = volunteer_repository

    def create_report(self, payload: CreateReportRequest) -> CreateReportResponse:
        if payload.content_type.value not in self._allowed_content_types:
            raise BadRequestError(
                f"Unsupported image content_type '{payload.content_type.value}'"
            )
        if payload.file_size_bytes > self._max_image_size_bytes:
            raise BadRequestError(
                f"Image exceeds maximum allowed size of {self._max_image_size_bytes} bytes"
            )

        report_id = uuid4()
        ext = _CONTENT_TYPE_EXTENSIONS[payload.content_type]
        # Unique, non-guessable S3 key scoped to report_id (never client-supplied).
        image_key = f"reports/{report_id}/{uuid4().hex}.{ext}"
        now = utc_now()

        # Server initializes authoritative fields; client cannot inject AI/risk/assignee.
        new_report = Report(
            report_id=report_id,
            description=payload.description,
            latitude=payload.latitude,
            longitude=payload.longitude,
            image_key=image_key,
            image_url=None,
            animal_type=AnimalType.UNKNOWN,
            rekognition_labels=[],
            weather=None,
            vulnerability_score=None,
            risk_level=None,
            status=ReportStatus.PROCESSING,
            assigned_volunteer_id=None,
            processing_error=None,
            created_at=now,
            updated_at=now,
        )

        # Generate presigned PUT URL before persisting so failed presigning leaves no orphan record.
        upload_url, expires_in_seconds = self._storage.generate_upload_url(
            image_key=image_key,
            content_type=payload.content_type,
            file_size_bytes=payload.file_size_bytes,
        )

        created = self._repository.create_report(new_report)
        # Never log or persist upload_url (presigned query strings are sensitive).
        logger.info(
            "Report created",
            extra={
                "report_id": str(created.report_id),
                "status": created.status.value,
                "content_type": payload.content_type.value,
                "file_size_bytes": payload.file_size_bytes,
            },
        )
        return CreateReportResponse(
            report_id=created.report_id,
            image_key=created.image_key,
            upload_url=upload_url,
            expires_in_seconds=expires_in_seconds,
            status=created.status,
        )

    def confirm_upload(self, report_id: UUID) -> ConfirmUploadResponse:
        """Verify direct-to-S3 upload via HeadObject without advancing AI analysis.

        Idempotent and safe when S3 ObjectCreated fires before or after confirmation:
        if the report already progressed beyond 'processing', return the persisted status.
        """
        report = self._repository.get_report(report_id)
        if report is None:
            raise NotFoundError(f"Report {report_id} not found")

        if report.status != ReportStatus.PROCESSING:
            logger.info(
                "Upload confirmation skipped (already progressed)",
                extra={
                    "report_id": str(report.report_id),
                    "status": report.status.value,
                },
            )
            return ConfirmUploadResponse(
                report_id=report.report_id,
                status=report.status,
            )

        meta = self._storage.head_object(image_key=report.image_key)
        if meta is None:
            raise ConflictError("Uploaded image was not found in storage")

        expected_ext = report.image_key.rsplit(".", 1)[-1].lower()
        expected_mime = _EXTENSION_CONTENT_TYPES.get(expected_ext)
        actual_mime = (meta.content_type or "").split(";", 1)[0].strip().lower()
        if (
            not actual_mime
            or actual_mime not in self._allowed_content_types
            or (expected_mime is not None and actual_mime != expected_mime)
        ):
            logger.warning(
                "Upload confirmation rejected: invalid content type",
                extra={
                    "report_id": str(report.report_id),
                    "actual_content_type": actual_mime or "missing",
                },
            )
            raise ConflictError("Uploaded image content type does not match report metadata")

        if meta.content_length < 1 or meta.content_length > self._max_image_size_bytes:
            logger.warning(
                "Upload confirmation rejected: invalid content length",
                extra={
                    "report_id": str(report.report_id),
                    "content_length": meta.content_length,
                },
            )
            raise ConflictError(
                f"Uploaded image size must be between 1 and {self._max_image_size_bytes} bytes"
            )

        logger.info(
            "Upload confirmed",
            extra={
                "report_id": str(report.report_id),
                "status": report.status.value,
                "content_length": meta.content_length,
            },
        )
        # Never mark AI analysis complete merely because the S3 object exists.
        return ConfirmUploadResponse(
            report_id=report.report_id,
            status=report.status,
        )

    def _attach_image_url(self, report: Report) -> Report:
        """Populate a short-lived presigned GET URL on read (never stored in DynamoDB)."""
        if not report.image_key:
            return report
        url = self._storage.generate_download_url(image_key=report.image_key)
        if url is None:
            return report
        return report.model_copy(update={"image_url": url})

    def get_report(self, report_id: UUID) -> Report:
        report = self._repository.get_report(report_id)
        if report is None:
            raise NotFoundError(f"Report {report_id} not found")
        return self._attach_image_url(report)

    def list_reports(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
        limit: int = 25,
        next_token: str | None = None,
    ) -> ReportListResponse:
        if limit < 1 or limit > 100:
            raise BadRequestError("limit must be between 1 and 100")
        items, cursor = self._repository.list_reports(
            status=status,
            risk_level=risk_level,
            limit=limit,
            next_token=next_token,
        )
        return ReportListResponse(
            items=[self._attach_image_url(item) for item in items],
            next_token=cursor,
        )

    def get_heatmap(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
    ) -> HeatmapResponse:
        return self._heatmap_provider.get_heatmap(
            status=status,
            risk_level=risk_level,
        )

    def claim_report(
        self,
        *,
        report_id: UUID,
        volunteer_id: str,
    ) -> Report:
        """Atomically claim an open report for an eligible available volunteer."""
        report = self._repository.get_report(report_id)
        if report is None:
            raise NotFoundError(f"Report {report_id} not found")

        if self._volunteers is not None:
            volunteer = self._volunteers.get_volunteer(volunteer_id)
            if volunteer is None:
                raise ForbiddenError("Register a volunteer profile before claiming reports")
            if volunteer.availability != VolunteerAvailability.AVAILABLE:
                raise ConflictError("Volunteer must be marked 'available' to claim reports")

        claimed = self._repository.claim_report(
            report_id=report_id,
            volunteer_id=volunteer_id,
            updated_at=utc_now(),
        )
        logger.info(
            "Report claimed",
            extra={
                "report_id": str(claimed.report_id),
                "volunteer_id": volunteer_id,
            },
        )
        return claimed

    def update_report_status(
        self,
        *,
        report_id: UUID,
        actor_id: str,
        actor_role: str,
        payload: UpdateStatusRequest,
    ) -> Report:
        """Enforce transition matrix and owner/admin authorization on status updates."""
        report = self._repository.get_report(report_id)
        if report is None:
            raise NotFoundError(f"Report {report_id} not found")

        is_admin = actor_role == "admin"
        current_status = report.status
        target_status = payload.status

        if current_status == ReportStatus.FAILED and not is_admin:
            raise ForbiddenError("Only admins can transition failed reports")

        if (
            current_status in {ReportStatus.CLAIMED, ReportStatus.IN_PROGRESS, ReportStatus.RESCUED}
            and not is_admin
            and report.assigned_volunteer_id != actor_id
        ):
            raise ForbiddenError("Only the assigned volunteer or an admin can update this report")

        allowed_targets = _ALLOWED_STATUS_TRANSITIONS.get(current_status, set())
        if target_status not in allowed_targets:
            raise ConflictError(
                f"Transition from '{current_status.value}' to '{target_status.value}' is not allowed"
            )

        clear_volunteer = (
            current_status == ReportStatus.CLAIMED and target_status == ReportStatus.OPEN
        )
        required_owner = None if is_admin else report.assigned_volunteer_id

        updated = self._repository.transition_status(
            report_id=report_id,
            expected_status=current_status,
            new_status=target_status,
            updated_at=utc_now(),
            clear_volunteer=clear_volunteer,
            required_volunteer_id=required_owner,
        )
        logger.info(
            "Report status updated",
            extra={
                "report_id": str(updated.report_id),
                "from_status": current_status.value,
                "to_status": target_status.value,
                "actor_id": actor_id,
            },
        )
        return updated
