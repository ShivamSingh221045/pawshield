"""Advisory-only, privacy-safe volunteer ranking service.

Never auto-claims a report and never exposes email, phone, home address,
or exact volunteer home coordinates.
"""

from __future__ import annotations

from typing import Iterable

from matching.eligibility import deduplicate_volunteers, evaluate_eligibility
from schemas.inputs import VolunteerRecord
from schemas.results import VolunteerMatch
from weather.provider import validate_coordinates


def match_volunteers(
    target_latitude: float,
    target_longitude: float,
    volunteers: Iterable[VolunteerRecord],
    *,
    required_capabilities: Iterable[str] | None = None,
    max_results: int | None = None,
) -> list[VolunteerMatch]:
    """Return deterministically ranked, privacy-safe advisory volunteer matches.

    Tie-breaking order:
    1. distance_km ascending
    2. service_radius_km descending (wider coverage wins exact distance tie)
    3. volunteer_id ascending (deterministic final tie-breaker)
    """
    lat, lon = validate_coordinates(target_latitude, target_longitude)
    req_caps = frozenset(
        cap.strip().lower() for cap in (required_capabilities or ()) if cap and cap.strip()
    )

    eligible = []
    for record in deduplicate_volunteers(volunteers):
        candidate = evaluate_eligibility(
            record,
            target_latitude=lat,
            target_longitude=lon,
            required_capabilities=req_caps,
        )
        if candidate is not None:
            eligible.append(candidate)

    eligible.sort(
        key=lambda item: (
            round(item.distance_km, 4),
            -(item.volunteer.service_radius_km or 0.0),
            item.volunteer.volunteer_id,
        )
    )

    if max_results is not None and max_results >= 0:
        eligible = eligible[:max_results]

    return [
        VolunteerMatch(
            volunteer_id=item.volunteer.volunteer_id,
            match_rank=idx,
            distance_km=round(item.distance_km, 2),
            service_radius_km=round(item.volunteer.service_radius_km or 0.0, 2),
            availability=item.volunteer.availability,
            display_name=item.volunteer.display_name,
            advisory_only=True,
        )
        for idx, item in enumerate(eligible, start=1)
    ]
