"""Conservative normalization of Amazon Rekognition DetectLabels responses.

NEVER infers injury, disease, starvation, abandonment, age, body temperature,
or any veterinary diagnosis from generic visual labels.
"""

from __future__ import annotations

import math
from typing import Iterable, Mapping, Any

from schemas.enums import AnimalType
from schemas.results import LabelNormalizationSummary, RekognitionLabel

# Conservative species keyword sets (lowercase exact matches).
_DOG_LABELS = frozenset({"dog", "puppy", "canine", "hound", "terrier", "retriever", "shepherd"})
_CAT_LABELS = frozenset({"cat", "kitten", "feline", "tabby", "siamese", "persian"})
_OTHER_ANIMAL_LABELS = frozenset(
    {
        "cow",
        "cattle",
        "bull",
        "calf",
        "goat",
        "sheep",
        "lamb",
        "horse",
        "pony",
        "donkey",
        "mule",
        "pig",
        "bird",
        "pigeon",
        "crow",
        "sparrow",
        "monkey",
        "primate",
        "rabbit",
        "hare",
        "deer",
        "squirrel",
        "wildlife",
        "buffalo",
    }
)
_GENERIC_ANIMAL_LABELS = frozenset({"animal", "mammal", "pet", "vertebrate", "livestock"})


def parse_rekognition_labels(raw_labels: Iterable[Mapping[str, Any]]) -> list[RekognitionLabel]:
    """Validate and preserve raw label names and confidence values in [0, 100]."""
    validated: list[RekognitionLabel] = []
    for entry in raw_labels:
        name = entry.get("Name") if "Name" in entry else entry.get("name")
        confidence = entry.get("Confidence") if "Confidence" in entry else entry.get("confidence")
        if not isinstance(name, str) or not name.strip():
            continue
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            continue
        conf_float = float(confidence)
        if not math.isfinite(conf_float) or not (0.0 <= conf_float <= 100.0):
            continue
        validated.append(RekognitionLabel(name=name.strip(), confidence=round(conf_float, 2)))
    # Deterministic sort: highest confidence first, then alphabetical name.
    validated.sort(key=lambda lbl: (-lbl.confidence, lbl.name.lower()))
    return validated


def _classify_label_name(label_name: str) -> AnimalType | None:
    lowered = label_name.strip().lower()
    if lowered in _DOG_LABELS:
        return AnimalType.DOG
    if lowered in _CAT_LABELS:
        return AnimalType.CAT
    if lowered in _OTHER_ANIMAL_LABELS:
        return AnimalType.OTHER
    return None


def normalize_labels(
    raw_labels: Iterable[Mapping[str, Any]],
    *,
    confidence_threshold: float = 70.0,
) -> LabelNormalizationSummary:
    """Map Rekognition labels conservatively to canonical animal_type values.

    Preserves all original labels and confidence scores. Marks low-confidence,
    empty, or ambiguous detections explicitly for manual review.
    """
    labels = parse_rekognition_labels(raw_labels)
    if not labels:
        return LabelNormalizationSummary(
            animal_type=AnimalType.UNKNOWN,
            labels=[],
            no_labels=True,
            low_confidence=True,
            needs_manual_review=True,
        )

    strong_species: dict[AnimalType, RekognitionLabel] = {}
    weak_species_best: RekognitionLabel | None = None
    generic_animal_best: RekognitionLabel | None = None

    for label in labels:
        species = _classify_label_name(label.name)
        if species is not None:
            if label.confidence >= confidence_threshold:
                if species not in strong_species or label.confidence > strong_species[species].confidence:
                    strong_species[species] = label
            elif weak_species_best is None or label.confidence > weak_species_best.confidence:
                weak_species_best = label
        elif label.name.strip().lower() in _GENERIC_ANIMAL_LABELS:
            if generic_animal_best is None or label.confidence > generic_animal_best.confidence:
                generic_animal_best = label

    # Conflicting high-confidence species (e.g., both Dog and Cat >= threshold) -> unknown + manual review
    if len(strong_species) > 1:
        top = max(strong_species.values(), key=lambda lbl: (lbl.confidence, lbl.name))
        return LabelNormalizationSummary(
            animal_type=AnimalType.UNKNOWN,
            labels=labels,
            matched_animal_label=top.name,
            matched_confidence=top.confidence,
            ambiguous_species=True,
            low_confidence=False,
            no_labels=False,
            needs_manual_review=True,
        )

    if len(strong_species) == 1:
        animal_type, matched = next(iter(strong_species.items()))
        return LabelNormalizationSummary(
            animal_type=animal_type,
            labels=labels,
            matched_animal_label=matched.name,
            matched_confidence=matched.confidence,
            ambiguous_species=False,
            low_confidence=False,
            no_labels=False,
            needs_manual_review=False,
        )

    # Below threshold or only generic "Animal"/"Mammal" label -> unknown + caution flags
    fallback = weak_species_best or generic_animal_best
    return LabelNormalizationSummary(
        animal_type=AnimalType.UNKNOWN,
        labels=labels,
        matched_animal_label=fallback.name if fallback else None,
        matched_confidence=fallback.confidence if fallback else None,
        ambiguous_species=False,
        low_confidence=True,
        no_labels=False,
        needs_manual_review=True,
    )
