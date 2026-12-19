"""Deterministic anchor-radius geographic clustering (prevents single-linkage chaining).

MVP complexity: O(n^2) pairwise Haversine distances. For >10,000 active reports,
consider geohash or spatial grid bucketing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from matching.distance import haversine_km
from schemas.enums import RISK_SEVERITY_RANK
from schemas.inputs import CareGapReportInput


@dataclass(frozen=True)
class ReportCluster:
    anchor: CareGapReportInput
    members: list[CareGapReportInput]


def _sort_key(report: CareGapReportInput) -> tuple[int, str, str]:
    severity = RISK_SEVERITY_RANK.get(report.risk_level, 0) if report.risk_level is not None else 0
    return (-severity, report.created_at or "", report.report_id)


def cluster_reports_by_radius(
    reports: Sequence[CareGapReportInput],
    *,
    radius_km: float = 2.0,
) -> list[ReportCluster]:
    """Group reports deterministically so every member lies within radius_km of its anchor."""
    if radius_km <= 0.0:
        raise ValueError("radius_km must be positive.")

    ordered = sorted(reports, key=_sort_key)
    assigned: set[str] = set()
    clusters: list[ReportCluster] = []

    for candidate in ordered:
        if candidate.report_id in assigned:
            continue
        assigned.add(candidate.report_id)
        members = [candidate]
        for other in ordered:
            if other.report_id in assigned:
                continue
            dist = haversine_km(
                candidate.latitude,
                candidate.longitude,
                other.latitude,
                other.longitude,
            )
            if dist <= radius_km:
                assigned.add(other.report_id)
                members.append(other)
        clusters.append(ReportCluster(anchor=candidate, members=members))

    return clusters
