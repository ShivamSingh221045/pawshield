"""Heatmap provider boundary delegating care-gap aggregation to Member 3's module."""

from __future__ import annotations

from typing import Protocol

from app.schemas.common import utc_now
from app.schemas.enums import ReportStatus, RiskLevel
from app.schemas.report import HeatmapResponse


class HeatmapProvider(Protocol):
    """Contract for retrieving map-ready care-gap clusters.

    Member 3 owns the care-gap clustering algorithm; the backend exposes its output.
    """

    def get_heatmap(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
    ) -> HeatmapResponse:
        ...


class PlaceholderHeatmapProvider:
    """Phase 2 placeholder returning an empty contract-valid HeatmapResponse.

    Replaced in Phase 5 once Member 3's care-gap aggregation output is wired.
    """

    def get_heatmap(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
    ) -> HeatmapResponse:
        return HeatmapResponse(points=[], generated_at=utc_now())
