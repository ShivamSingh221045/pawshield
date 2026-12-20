"""Unit tests for geographic care-gap aggregation and privacy-safe volunteer matching."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from care_gap.aggregation import aggregate_care_gaps
from matching.distance import haversine_km
from matching.matcher import match_volunteers
from schemas.enums import ReportStatus, RiskLevel, VolunteerAvailability
from schemas.inputs import CareGapReportInput, VolunteerRecord


class TestCareGapAggregation(unittest.TestCase):
    def test_clusters_nearby_excludes_terminal_and_deduplicates(self) -> None:
        reports = [
            CareGapReportInput(
                report_id="r1",
                latitude=26.7606,
                longitude=83.3732,
                risk_level=RiskLevel.CRITICAL,
                status=ReportStatus.OPEN,
                created_at="2026-12-19T18:00:00Z",
            ),
            # ~0.4 km away -> same cluster
            CareGapReportInput(
                report_id="r2",
                latitude=26.7640,
                longitude=83.3732,
                risk_level=RiskLevel.MEDIUM,
                status=ReportStatus.OPEN,
                created_at="2026-12-19T18:10:00Z",
            ),
            # Duplicate report_id -> ignored
            CareGapReportInput(
                report_id="r2",
                latitude=26.7640,
                longitude=83.3732,
                risk_level=RiskLevel.LOW,
                status=ReportStatus.OPEN,
            ),
            # Closed report -> excluded
            CareGapReportInput(
                report_id="r3",
                latitude=26.7610,
                longitude=83.3735,
                risk_level=RiskLevel.HIGH,
                status=ReportStatus.CLOSED,
            ),
            # Distant outlier (~15 km away) -> separate cluster
            CareGapReportInput(
                report_id="r4",
                latitude=26.9000,
                longitude=83.3732,
                risk_level=RiskLevel.LOW,
                status=ReportStatus.OPEN,
                created_at="2026-12-19T18:20:00Z",
            ),
        ]
        # Reverse input order to verify determinism
        hs_a = aggregate_care_gaps(reports, radius_km=2.0)
        hs_b = aggregate_care_gaps(list(reversed(reports)), radius_km=2.0)
        self.assertEqual(hs_a, hs_b)
        self.assertEqual(len(hs_a), 2)
        self.assertEqual(hs_a[0].report_count, 2)
        self.assertEqual(hs_a[0].highest_risk_level, RiskLevel.CRITICAL)
        self.assertEqual(hs_a[0].risk_distribution["critical"], 1)
        self.assertEqual(hs_a[0].risk_distribution["medium"], 1)
        self.assertEqual(hs_a[1].report_ids, ["r4"])

    def test_empty_and_invalid_entries_handled(self) -> None:
        self.assertEqual(aggregate_care_gaps([]), [])
        bad = [{"report_id": "bad", "latitude": 999.0, "longitude": 0.0}]
        self.assertEqual(aggregate_care_gaps(bad), [])

    def test_time_window_filter(self) -> None:
        ref = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
        reports = [
            CareGapReportInput(
                report_id="fresh",
                latitude=26.76,
                longitude=83.37,
                risk_level=RiskLevel.HIGH,
                created_at="2026-12-19T23:00:00Z",
            ),
            CareGapReportInput(
                report_id="stale",
                latitude=26.76,
                longitude=83.37,
                risk_level=RiskLevel.CRITICAL,
                created_at="2026-12-17T00:00:00Z",
            ),
        ]
        hotspots = aggregate_care_gaps(reports, max_age_hours=24.0, reference_time=ref)
        self.assertEqual(len(hotspots), 1)
        self.assertEqual(hotspots[0].report_ids, ["fresh"])


class TestVolunteerMatching(unittest.TestCase):
    def test_haversine_zero_for_same_point(self) -> None:
        self.assertAlmostEqual(haversine_km(26.76, 83.37, 26.76, 83.37), 0.0, places=6)

    def test_eligibility_tiebreak_dedup_and_privacy(self) -> None:
        volunteers = [
            VolunteerRecord(
                volunteer_id="v-near",
                availability=VolunteerAvailability.AVAILABLE,
                latitude=26.7650,
                longitude=83.3732,
                service_radius_km=5.0,
                capabilities=["transport", "blanket"],
                display_name="Asha",
                email="asha@example.com",
                phone="+91-9999999999",
                home_address="Private Street 1",
                updated_at="2026-12-19T18:00:00Z",
            ),
            # Duplicate v-near marked unavailable later -> must exclude!
            VolunteerRecord(
                volunteer_id="v-near",
                availability=VolunteerAvailability.UNAVAILABLE,
                latitude=26.7650,
                longitude=83.3732,
                service_radius_km=5.0,
                updated_at="2026-12-19T19:00:00Z",
            ),
            VolunteerRecord(
                volunteer_id="v-tie-b",
                availability=VolunteerAvailability.AVAILABLE,
                latitude=26.7700,
                longitude=83.3732,
                service_radius_km=5.0,
                display_name="Rohan",
                email="rohan@example.com",
                phone="+91-8888888888",
            ),
            VolunteerRecord(
                volunteer_id="v-tie-a",
                availability=VolunteerAvailability.AVAILABLE,
                latitude=26.7700,
                longitude=83.3732,
                service_radius_km=10.0,
                display_name="Meera",
            ),
            VolunteerRecord(
                volunteer_id="v-out-of-range",
                availability=VolunteerAvailability.AVAILABLE,
                latitude=27.5000,
                longitude=83.3732,
                service_radius_km=2.0,
            ),
            VolunteerRecord(
                volunteer_id="v-no-coords",
                availability=VolunteerAvailability.AVAILABLE,
                latitude=None,
                longitude=None,
                service_radius_km=5.0,
            ),
        ]
        matches = match_volunteers(26.7606, 83.3732, volunteers)
        self.assertEqual([m.volunteer_id for m in matches], ["v-tie-a", "v-tie-b"])
        self.assertTrue(all(m.advisory_only for m in matches))

        dumped = matches[0].model_dump()
        for forbidden in ("email", "phone", "home_address", "latitude", "longitude"):
            self.assertNotIn(forbidden, dumped)

    def test_volunteer_record_accepts_backend_field_aliases(self) -> None:
        vol = VolunteerRecord.model_validate(
            {
                "volunteer_id": "v-backend",
                "name": "Priya",
                "contact_info": "private-contact",
                "availability": "available",
                "latitude": 26.765,
                "longitude": 83.3732,
                "max_radius_km": 6.0,
            }
        )
        self.assertEqual(vol.display_name, "Priya")
        self.assertEqual(vol.service_radius_km, 6.0)
        matches = match_volunteers(26.7606, 83.3732, [vol])
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].display_name, "Priya")
        self.assertNotIn("contact_info", matches[0].model_dump())


if __name__ == "__main__":
    unittest.main()
