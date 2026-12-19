"""Typed output schemas aligned with Master Prompt Section 8 and Member 3 contract."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.enums import (
    AnimalType,
    ProcessingStatus,
    ReportStatus,
    RiskLevel,
    VolunteerAvailability,
)


class RekognitionLabel(BaseModel):
    """Single Rekognition DetectLabels observation with preserved confidence."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0.0, le=100.0)

    @field_validator("confidence")
    @classmethod
    def _validate_confidence(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("confidence must be finite.")
        return round(value, 2)


class WeatherObservation(BaseModel):
    """Normalized weather observation. No values are ever fabricated."""

    model_config = ConfigDict(extra="ignore")

    temperature_c: float
    condition: str = Field(min_length=1, max_length=64)
    precipitation: float = Field(ge=0.0)

    # Extended metadata (excluded from canonical contract dict)
    feels_like_c: float | None = None
    forecast_min_temp_c: float | None = None
    precipitation_reported: bool = True
    wind_speed_kmh: float | None = Field(default=None, ge=0.0)
    humidity_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    data_source_type: Literal["current", "forecast"] = "current"
    provider: str = "openweathermap"
    observed_at: str | None = None

    @field_validator("temperature_c", "precipitation")
    @classmethod
    def _validate_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("weather numeric fields must be finite.")
        return round(value, 2)

    @field_validator("feels_like_c", "forecast_min_temp_c")
    @classmethod
    def _validate_optional_temp(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value):
            raise ValueError("weather temperature metadata must be finite.")
        return round(value, 2)

    def to_contract_dict(self) -> dict[str, Any]:
        """Return only the canonical weather fields from Master Prompt Section 8."""
        return {
            "temperature_c": self.temperature_c,
            "condition": self.condition,
            "precipitation": self.precipitation,
        }


class LabelNormalizationSummary(BaseModel):
    """Conservative interpretation of Rekognition labels (never veterinary inference)."""

    model_config = ConfigDict(extra="forbid")

    animal_type: AnimalType
    labels: list[RekognitionLabel] = Field(default_factory=list)
    matched_animal_label: str | None = None
    matched_confidence: float | None = Field(default=None, ge=0.0, le=100.0)
    low_confidence: bool = False
    no_labels: bool = False
    ambiguous_species: bool = False
    needs_manual_review: bool = False
    caution_note: str = (
        "Visual labels are probabilistic evidence only and do not prove injury, illness, "
        "starvation, abandonment, age, or body temperature."
    )


class EvidenceBundle(BaseModel):
    """Pure combination of visual and weather evidence before scoring."""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    visual_available: bool
    weather_available: bool
    animal_type: AnimalType
    rekognition_labels: list[RekognitionLabel] = Field(default_factory=list)
    label_summary: LabelNormalizationSummary
    weather: WeatherObservation | None = None
    report_description: str = ""
    missing_signals: list[str] = Field(default_factory=list)
    uncertainty_flags: list[str] = Field(default_factory=list)
    provider_errors: dict[str, str] = Field(default_factory=dict)


class FactorContribution(BaseModel):
    """Single explainable factor within the deterministic heuristic score."""

    model_config = ConfigDict(extra="forbid")

    factor: str
    source: str
    raw_value: Any = None
    normalized_value: float | None = Field(default=None, ge=0.0, le=1.0)
    weight: float = Field(ge=0.0, le=100.0)
    weighted_points: float | None = Field(default=None, ge=0.0, le=100.0)
    available: bool
    explanation: str


class VulnerabilityAssessment(BaseModel):
    """Explainable heuristic triage/prioritization score (NOT a veterinary diagnosis)."""

    model_config = ConfigDict(extra="forbid")

    vulnerability_score: int | None = Field(default=None, ge=0, le=100)
    risk_level: RiskLevel | None = None
    scoring_version: str
    missing_data_policy: str
    uncertainty_level: Literal["low", "medium", "high"]
    missing_signals: list[str] = Field(default_factory=list)
    factors: list[FactorContribution] = Field(default_factory=list)
    explanation: str
    disclaimer: str = (
        "Heuristic triage and prioritization aid only — not a veterinary diagnosis "
        "or clinically validated medical risk score."
    )


class AIProcessingResult(BaseModel):
    """Canonical AI processing result aligned with Master Prompt Section 8."""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    animal_type: AnimalType
    rekognition_labels: list[RekognitionLabel] = Field(default_factory=list)
    weather: WeatherObservation | None = None
    vulnerability_score: int | None = Field(default=None, ge=0, le=100)
    risk_level: RiskLevel | None = None
    processing_status: ProcessingStatus

    # Extended metadata kept clearly separated from to_canonical_dict()
    scoring_assessment: VulnerabilityAssessment | None = None
    label_summary: LabelNormalizationSummary | None = None
    missing_signals: list[str] = Field(default_factory=list)
    uncertainty_flags: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    processed_at: str | None = None

    def to_canonical_dict(self) -> dict[str, Any]:
        """Emit the exact canonical baseline contract fields from Master Prompt Section 8."""
        return {
            "report_id": self.report_id,
            "animal_type": self.animal_type.value,
            "rekognition_labels": [label.model_dump() for label in self.rekognition_labels],
            "weather": self.weather.to_contract_dict() if self.weather is not None else None,
            "vulnerability_score": self.vulnerability_score,
            "risk_level": self.risk_level.value if self.risk_level is not None else None,
            "processing_status": self.processing_status.value,
        }


class CareGapHotspot(BaseModel):
    """Map-ready geographic hotspot summary (zero private volunteer data)."""

    model_config = ConfigDict(extra="forbid")

    hotspot_id: str
    center_latitude: float = Field(ge=-90.0, le=90.0)
    center_longitude: float = Field(ge=-180.0, le=180.0)
    radius_km: float = Field(gt=0.0)
    report_count: int = Field(ge=1)
    risk_distribution: dict[str, int]
    highest_risk_level: RiskLevel | None = None
    report_ids: list[str]
    earliest_report_at: str | None = None
    latest_report_at: str | None = None


class VolunteerMatch(BaseModel):
    """Privacy-safe advisory volunteer recommendation (never auto-claims)."""

    model_config = ConfigDict(extra="forbid")

    volunteer_id: str
    match_rank: int = Field(ge=1)
    distance_km: float = Field(ge=0.0)
    service_radius_km: float = Field(gt=0.0)
    availability: VolunteerAvailability
    display_name: str | None = None
    advisory_only: bool = True


class ProcessingOutcome(BaseModel):
    """Envelope returned by the orchestrator and Lambda handler."""

    model_config = ConfigDict(extra="forbid")

    report_id: str | None = None
    target_report_status: ReportStatus | None = None
    processing_status: ProcessingStatus
    idempotent_skip: bool = False
    skip_reason: str | None = None
    result: AIProcessingResult | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    correlation_id: str | None = None
