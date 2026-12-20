"""Pure evidence-bundle builder combining visual and weather evidence (no scoring)."""

from __future__ import annotations

from inference.rekognition_client import ImageAnalysisOutcome
from schemas.enums import AnimalType
from schemas.results import EvidenceBundle, LabelNormalizationSummary
from weather.provider import WeatherFetchOutcome


def build_evidence_bundle(
    *,
    report_id: str,
    image_outcome: ImageAnalysisOutcome,
    weather_outcome: WeatherFetchOutcome,
    report_description: str = "",
) -> EvidenceBundle:
    """Combine visual and weather evidence while preserving uncertainty and errors.

    This function does NOT compute the vulnerability score.
    """
    missing_signals: list[str] = []
    uncertainty_flags: list[str] = []
    provider_errors: dict[str, str] = {}

    summary: LabelNormalizationSummary = image_outcome.summary
    if not image_outcome.available:
        missing_signals.append("image_analysis")
        uncertainty_flags.append("visual_evidence_unavailable")
        if image_outcome.error_code:
            provider_errors["rekognition"] = image_outcome.error_code
    else:
        if summary.no_labels:
            missing_signals.append("visual_labels")
            uncertainty_flags.append("no_visual_labels")
        if summary.low_confidence:
            uncertainty_flags.append("low_visual_confidence")
        if summary.ambiguous_species:
            uncertainty_flags.append("ambiguous_species")
        if summary.animal_type == AnimalType.UNKNOWN:
            uncertainty_flags.append("unknown_animal_type")

    if not weather_outcome.available or weather_outcome.observation is None:
        missing_signals.append("weather")
        uncertainty_flags.append("weather_unavailable")
        if weather_outcome.error_code:
            provider_errors["weather"] = weather_outcome.error_code
    else:
        if weather_outcome.observation.wind_speed_kmh is None:
            missing_signals.append("wind_speed_kmh")
        if not weather_outcome.observation.precipitation_reported:
            uncertainty_flags.append("precipitation_key_absent_in_response")

    return EvidenceBundle(
        report_id=report_id,
        visual_available=image_outcome.available,
        weather_available=weather_outcome.available and weather_outcome.observation is not None,
        animal_type=summary.animal_type if image_outcome.available else AnimalType.UNKNOWN,
        rekognition_labels=list(summary.labels) if image_outcome.available else [],
        label_summary=summary,
        weather=weather_outcome.observation if weather_outcome.available else None,
        report_description=report_description.strip(),
        missing_signals=missing_signals,
        uncertainty_flags=uncertainty_flags,
        provider_errors=provider_errors,
    )
