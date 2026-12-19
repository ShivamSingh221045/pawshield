"""Pydantic models for AI processing results matching shared/contracts/ai-result-schema.json."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.enums import AnimalType, ProcessingStatus, RiskLevel
from app.schemas.report import RekognitionLabel, WeatherSnapshot


class ScoreFactor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor: str = Field(min_length=1)
    points: float
    reason: str = Field(min_length=1)


class AIProcessingResult(BaseModel):
    """Canonical result produced by ai-service and consumed by backend persistence."""

    model_config = ConfigDict(extra="forbid")

    report_id: UUID
    animal_type: AnimalType
    rekognition_labels: list[RekognitionLabel]
    weather: WeatherSnapshot | None
    vulnerability_score: int | None = Field(default=None, ge=0, le=100)
    risk_level: RiskLevel | None = None
    processing_status: ProcessingStatus
    score_factors: list[ScoreFactor] | None = None
    error_message: str | None = None
