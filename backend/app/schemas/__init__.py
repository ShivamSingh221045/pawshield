"""Canonical backend Pydantic schemas."""

from app.schemas.ai_result import AIProcessingResult, ScoreFactor
from app.schemas.common import (
    ErrorDetail,
    ErrorEnvelope,
    HealthResponse,
    ReadinessResponse,
)
from app.schemas.enums import (
    AnimalType,
    ImageContentType,
    ProcessingStatus,
    ReportStatus,
    RiskLevel,
    VolunteerAvailability,
)
from app.schemas.report import (
    ConfirmUploadResponse,
    CreateReportRequest,
    CreateReportResponse,
    HeatmapPoint,
    HeatmapResponse,
    RekognitionLabel,
    Report,
    ReportListResponse,
    UpdateStatusRequest,
    WeatherSnapshot,
)
from app.schemas.volunteer import (
    NearbyVolunteerMatch,
    NearbyVolunteersResponse,
    UpsertVolunteerRequest,
    Volunteer,
)

__all__ = [
    "AIProcessingResult",
    "AnimalType",
    "ConfirmUploadResponse",
    "CreateReportRequest",
    "CreateReportResponse",
    "ErrorDetail",
    "ErrorEnvelope",
    "HealthResponse",
    "HeatmapPoint",
    "HeatmapResponse",
    "ImageContentType",
    "NearbyVolunteerMatch",
    "NearbyVolunteersResponse",
    "ProcessingStatus",
    "ReadinessResponse",
    "RekognitionLabel",
    "Report",
    "ReportListResponse",
    "ReportStatus",
    "RiskLevel",
    "ScoreFactor",
    "UpdateStatusRequest",
    "UpsertVolunteerRequest",
    "Volunteer",
    "VolunteerAvailability",
    "WeatherSnapshot",
]
