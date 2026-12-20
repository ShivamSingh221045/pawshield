"""Map-ready care-gap hotspot aggregation (no private volunteer data, no invented index)."""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from pydantic import ValidationError

from care_gap.clustering import cluster_reports_by_radius
from schemas.enums import RISK_SEVERITY_RANK, ReportStatus, RiskLevel
from schemas.inputs import CareGapReportInput
from schemas.results import CareGapHotspot

DEFAULT_EXCLUDED_STATUSES: frozenset[ReportStatus] = frozenset(
    {ReportStatus.CLOSED, ReportStatus.RESCUED, ReportStatus.FAILED}
)


def _parse_iso_timestamp(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hotspot_id(report_ids: list[str], radius_km: float) -> str:
    payload = f"{radius_km:.3f}|" + ",".join(sorted(report_ids))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return f"hs-{digest}"


def _dedup_rank(report: CareGapReportInput) -> tuple[str, int]:
    severity = RISK_SEVERITY_RANK.get(report.risk_level, 0) if report.risk_level is not None else 0
    return (report.created_at or "", severity)


def _filter_valid_reports(
    reports: Iterable[CareGapReportInput | Mapping[str, Any]],
    *,
    excluded_statuses: frozenset[ReportStatus],
    max_age_hours: float | None,
    reference_time: datetime | None,
) -> list[CareGapReportInput]:
    ref_dt = reference_time or datetime.now(timezone.utc)
    by_id: dict[str, CareGapReportInput] = {}

    for item in reports:
        try:
            report = item if isinstance(item, CareGapReportInput) else CareGapReportInput.model_validate(item)
        except ValidationError:
            continue

        if not (math.isfinite(report.latitude) and math.isfinite(report.longitude)):
            continue
        if report.status in excluded_statuses:
            continue
        if max_age_hours is not None:
            created_dt = _parse_iso_timestamp(report.created_at)
            if created_dt is None:
                continue
            age_hours = (ref_dt - created_dt).total_seconds() / 3600.0
            if age_hours > max_age_hours:
                continue

        existing = by_id.get(report.report_id)
        if existing is None or _dedup_rank(report) > _dedup_rank(existing):
            by_id[report.report_id] = report

    return list(by_id.values())


def aggregate_care_gaps(
    reports: Iterable[CareGapReportInput | Mapping[str, Any]],
    *,
    radius_km: float = 2.0,
    min_cluster_size: int = 1,
    excluded_statuses: frozenset[ReportStatus] = DEFAULT_EXCLUDED_STATUSES,
    max_age_hours: float | None = None,
    reference_time: datetime | None = None,
) -> list[CareGapHotspot]:
    """Aggregate active reports into deterministic, map-ready care-gap hotspots."""
    if radius_km <= 0.0:
        raise ValueError("radius_km must be positive.")
    if min_cluster_size < 1:
        raise ValueError("min_cluster_size must be at least 1.")

    valid = _filter_valid_reports(
        reports,
        excluded_statuses=excluded_statuses,
        max_age_hours=max_age_hours,
        reference_time=reference_time,
    )
    if not valid:
        return []

    clusters = cluster_reports_by_radius(valid, radius_km=radius_km)
    hotspots: list[CareGapHotspot] = []

    for cluster in clusters:
        members = cluster.members
        if len(members) < min_cluster_size:
            continue

        center_lat = round(sum(m.latitude for m in members) / len(members), 6)
        center_lon = round(sum(m.longitude for m in members) / len(members), 6)

        distribution: dict[str, int] = {
            RiskLevel.LOW.value: 0,
            RiskLevel.MEDIUM.value: 0,
            RiskLevel.HIGH.value: 0,
            RiskLevel.CRITICAL.value: 0,
            "unscored": 0,
        }
        highest_risk: RiskLevel | None = None
        highest_rank = 0
        timestamps: list[str] = []

        for member in members:
            if member.risk_level is None:
                distribution["unscored"] += 1
            else:
                distribution[member.risk_level.value] += 1
                rank = RISK_SEVERITY_RANK[member.risk_level]
                if rank > highest_rank:
                    highest_rank = rank
                    highest_risk = member.risk_level
            if member.created_at:
                timestamps.append(member.created_at)

        sorted_ids = sorted(m.report_id for m in members)
        hotspots.append(
            CareGapHotspot(
                hotspot_id=_hotspot_id(sorted_ids, radius_km),
                center_latitude=center_lat,
                center_longitude=center_lon,
                radius_km=round(radius_km, 2),
                report_count=len(members),
                risk_distribution=distribution,
                highest_risk_level=highest_risk,
                report_ids=sorted_ids,
                earliest_report_at=min(timestamps) if timestamps else None,
                latest_report_at=max(timestamps) if timestamps else None,
            )
        )

    hotspots.sort(
        key=lambda hs: (
            -(RISK_SEVERITY_RANK.get(hs.highest_risk_level, 0) if hs.highest_risk_level else 0),
            -hs.report_count,
            hs.hotspot_id,
        )
    )
    return hotspots
