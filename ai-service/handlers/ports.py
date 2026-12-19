"""Injectable boundaries representing Member 2's approved report lookup & persistence.

Member 3 does NOT directly query DynamoDB or invent a database schema.
In-memory fakes below are strictly for local development and unit tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from schemas.enums import PROTECTED_REPORT_STATUSES
from schemas.inputs import ReportContext
from schemas.results import ProcessingOutcome


@dataclass(frozen=True)
class PersistResult:
    """Result returned by Member 2's persistence boundary."""

    persisted: bool
    idempotent_skip: bool = False
    reason: str | None = None


class ReportLookupPort(Protocol):
    """Port for retrieving report metadata via Member 2's approved interface."""

    def get_report(self, report_id: str) -> ReportContext | None: ...


class PersistencePort(Protocol):
    """Port for persisting validated AI processing outcomes via Member 2's boundary."""

    def persist_result(self, outcome: ProcessingOutcome) -> PersistResult: ...


@dataclass
class InMemoryReportLookup:
    """Local mock implementation of ReportLookupPort (tests/dev only)."""

    reports: dict[str, ReportContext] = field(default_factory=dict)

    def get_report(self, report_id: str) -> ReportContext | None:
        return self.reports.get(report_id)


@dataclass
class InMemoryPersistencePort:
    """Local mock implementation of PersistencePort with non-regressing status guard."""

    records: dict[str, ProcessingOutcome] = field(default_factory=dict)
    history: list[ProcessingOutcome] = field(default_factory=list)
    report_lookup: InMemoryReportLookup | None = None

    def persist_result(self, outcome: ProcessingOutcome) -> PersistResult:
        if not outcome.report_id:
            return PersistResult(persisted=False, reason="missing_report_id")

        if self.report_lookup is not None:
            existing = self.report_lookup.get_report(outcome.report_id)
            if existing is not None and existing.status in PROTECTED_REPORT_STATUSES:
                return PersistResult(
                    persisted=False,
                    idempotent_skip=True,
                    reason=f"protected_status:{existing.status.value}",
                )

        self.records[outcome.report_id] = outcome
        self.history.append(outcome)

        if self.report_lookup is not None and outcome.target_report_status is not None:
            current = self.report_lookup.get_report(outcome.report_id)
            if current is not None and current.status not in PROTECTED_REPORT_STATUSES:
                updated = current.model_copy(
                    update={
                        "status": outcome.target_report_status,
                        "animal_type": outcome.result.animal_type if outcome.result else current.animal_type,
                    }
                )
                self.report_lookup.reports[outcome.report_id] = updated

        return PersistResult(persisted=True)
