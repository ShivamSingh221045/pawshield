"""Heatmap provider adapter bridging backend reports to ai-service care-gap clustering."""

from __future__ import annotations

import logging
from typing import Any, Callable, Protocol

from app.repositories.report_repository import ReportRepository
from app.schemas.common import utc_now
from app.schemas.enums import ReportStatus, RiskLevel
from app.schemas.report import HeatmapPoint, HeatmapResponse

logger = logging.getLogger(__name__)

_RISK_WEIGHT: dict[RiskLevel, float] = {
    RiskLevel.LOW: 0.25,
    RiskLevel.MEDIUM: 0.5,
    RiskLevel.HIGH: 0.75,
    RiskLevel.CRITICAL: 1.0,
}

# Statuses excluded by default when aggregating active care gaps (aligned with ai-service).
_DEFAULT_EXCLUDED_STATUSES: frozenset[ReportStatus] = frozenset(
    {ReportStatus.CLOSED, ReportStatus.RESCUED, ReportStatus.FAILED}
)


class HeatmapProvider(Protocol):
    """Contract for retrieving map-ready care-gap clusters.

    Member 3 owns the care-gap clustering algorithm; the backend adapts its output
    to the canonical HeatmapResponse schema (reconciliation item R4).
    """

    def get_heatmap(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
    ) -> HeatmapResponse:
        ...


def _load_aggregate_care_gaps() -> Callable[..., list[Any]] | None:
    """Dynamically import Member 3's aggregate_care_gaps when ai-service is on sys.path."""
    try:
        from care_gap.aggregation import aggregate_care_gaps  # type: ignore[import-not-found]

        return aggregate_care_gaps
    except ImportError:
        return None


def _hotspot_to_point(hotspot: Any, *, max_report_count: int) -> HeatmapPoint:
    """Map Member 3's CareGapHotspot onto canonical HeatmapPoint."""
    raw_risk = getattr(hotspot, "highest_risk_level", None)
    if isinstance(raw_risk, RiskLevel):
        max_risk = raw_risk
    elif raw_risk is not None:
        raw_val = raw_risk.value if hasattr(raw_risk, "value") else str(raw_risk)
        try:
            max_risk = RiskLevel(raw_val)
        except ValueError:
            max_risk = RiskLevel.LOW
    else:
        max_risk = RiskLevel.LOW

    report_count = int(getattr(hotspot, "report_count", 1))
    size_factor = min(1.0, report_count / max(1, max_report_count))
    risk_factor = _RISK_WEIGHT[max_risk]
    # Deterministic intensity normalized to [0.0, 1.0]: combines severity and cluster density.
    intensity = round(min(1.0, max(0.0, 0.6 * risk_factor + 0.4 * size_factor)), 3)

    return HeatmapPoint(
        latitude=float(getattr(hotspot, "center_latitude")),
        longitude=float(getattr(hotspot, "center_longitude")),
        intensity=intensity,
        report_count=report_count,
        max_risk_level=max_risk,
    )


class CareGapHeatmapProvider:
    """Adapter calling ai-service care_gap.aggregation.aggregate_care_gaps (R4).

    Never duplicates clustering logic. If ai-service is not importable in a standalone
    backend-only run, logs a warning and returns an empty contract-valid HeatmapResponse.
    """

    def __init__(
        self,
        *,
        repository: ReportRepository,
        aggregator: Callable[..., list[Any]] | None = None,
        radius_km: float = 2.0,
        max_reports: int = 100,
    ) -> None:
        self._repository = repository
        self._aggregator = aggregator
        self._radius_km = radius_km
        self._max_reports = max_reports

    def get_heatmap(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
    ) -> HeatmapResponse:
        now = utc_now()
        aggregate_fn = self._aggregator or _load_aggregate_care_gaps()
        if aggregate_fn is None:
            logger.warning(
                "ai-service care_gap.aggregation not available on path; returning empty heatmap"
            )
            return HeatmapResponse(points=[], generated_at=now)

        reports, _ = self._repository.list_reports(
            status=status,
            risk_level=risk_level,
            limit=self._max_reports,
        )
        if status is None:
            reports = [r for r in reports if r.status not in _DEFAULT_EXCLUDED_STATUSES]

        if not reports:
            return HeatmapResponse(points=[], generated_at=now)

        # Pass minimal dict payloads matching ai-service's CareGapReportInput (no private PII).
        care_gap_inputs = [
            {
                "report_id": str(r.report_id),
                "latitude": r.latitude,
                "longitude": r.longitude,
                "status": r.status.value,
                "risk_level": r.risk_level.value if r.risk_level is not None else None,
                "created_at": r.created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            for r in reports
        ]

        hotspots = aggregate_fn(care_gap_inputs, radius_km=self._radius_km)
        if not hotspots:
            return HeatmapResponse(points=[], generated_at=now)

        max_count = max(int(getattr(hs, "report_count", 1)) for hs in hotspots)
        points = [_hotspot_to_point(hs, max_report_count=max_count) for hs in hotspots]
        return HeatmapResponse(points=points, generated_at=now)
