"""Canonical enums matching shared/contracts/ exactly."""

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
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ImageContentType(str, Enum):
    JPEG = "image/jpeg"
    PNG = "image/png"
    WEBP = "image/webp"
