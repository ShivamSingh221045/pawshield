"""Canonical enums aligned with PawShield Master Project Prompt."""

from __future__ import annotations

from enum import Enum


class AnimalType(str, Enum):
    DOG = "dog"
    CAT = "cat"
    OTHER = "other"
    UNKNOWN = "unknown"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ReportStatus(str, Enum):
    PROCESSING = "processing"
    OPEN = "open"
    CLAIMED = "claimed"
    IN_PROGRESS = "in_progress"
    RESCUED = "rescued"
    CLOSED = "closed"
    FAILED = "failed"


class VolunteerAvailability(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class ProcessingStatus(str, Enum):
    """Proposed processing_status enum (pending formal shared/contracts freeze)."""

    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


RISK_SEVERITY_RANK: dict[RiskLevel, int] = {
    RiskLevel.LOW: 1,
    RiskLevel.MEDIUM: 2,
    RiskLevel.HIGH: 3,
    RiskLevel.CRITICAL: 4,
}

# Report states that AI processing MUST NEVER regress or overwrite.
PROTECTED_REPORT_STATUSES: frozenset[ReportStatus] = frozenset(
    {
        ReportStatus.CLAIMED,
        ReportStatus.IN_PROGRESS,
        ReportStatus.RESCUED,
        ReportStatus.CLOSED,
    }
)
