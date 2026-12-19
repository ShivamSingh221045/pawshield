"""Report REST API routes matching shared/contracts/api-spec.yaml."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import AuthUser, get_current_user, get_report_service
from app.schemas.enums import ReportStatus, RiskLevel
from app.schemas.report import (
    ConfirmUploadResponse,
    CreateReportRequest,
    CreateReportResponse,
    HeatmapResponse,
    Report,
    ReportListResponse,
    UpdateStatusRequest,
)
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post(
    "",
    response_model=CreateReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create report metadata and return upload details",
)
def create_report(
    payload: CreateReportRequest,
    service: ReportService = Depends(get_report_service),
) -> CreateReportResponse:
    return service.create_report(payload)


# Must be registered before '/{id}' so 'heatmap' is not parsed as a UUID.
@router.get(
    "/heatmap",
    response_model=HeatmapResponse,
    summary="Return map-ready hotspot/cluster data for care-gap visualization",
)
def get_reports_heatmap(
    risk_level: RiskLevel | None = Query(default=None),
    status_filter: ReportStatus | None = Query(default=None, alias="status"),
    service: ReportService = Depends(get_report_service),
) -> HeatmapResponse:
    return service.get_heatmap(status=status_filter, risk_level=risk_level)


@router.get(
    "",
    response_model=ReportListResponse,
    summary="List reports with optional filters and pagination",
)
def list_reports(
    status_filter: ReportStatus | None = Query(default=None, alias="status"),
    risk_level: RiskLevel | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    next_token: str | None = Query(default=None),
    service: ReportService = Depends(get_report_service),
) -> ReportListResponse:
    return service.list_reports(
        status=status_filter,
        risk_level=risk_level,
        limit=limit,
        next_token=next_token,
    )


@router.get(
    "/{id}",
    response_model=Report,
    summary="Get details of a single report including analysis",
)
def get_report(
    id: UUID,
    service: ReportService = Depends(get_report_service),
) -> Report:
    return service.get_report(id)


@router.post(
    "/{id}/confirm-upload",
    response_model=ConfirmUploadResponse,
    summary="Confirm S3 image upload completed and verify object metadata",
)
def confirm_upload(
    id: UUID,
    service: ReportService = Depends(get_report_service),
) -> ConfirmUploadResponse:
    return service.confirm_upload(id)


@router.post(
    "/{id}/claim",
    response_model=Report,
    summary="Atomically claim an open report (requires authenticated volunteer)",
)
def claim_report(
    id: UUID,
    user: AuthUser = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> Report:
    return service.claim_report(report_id=id, volunteer_id=user.user_id)


@router.patch(
    "/{id}/status",
    response_model=Report,
    summary="Update report status subject to transition matrix and authorization",
)
def update_report_status(
    id: UUID,
    payload: UpdateStatusRequest,
    user: AuthUser = Depends(get_current_user),
    service: ReportService = Depends(get_report_service),
) -> Report:
    return service.update_report_status(
        report_id=id,
        actor_id=user.user_id,
        actor_role=user.role,
        payload=payload,
    )
