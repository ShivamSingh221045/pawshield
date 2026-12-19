# PawShield AI & Intelligence Service — Phase 0 Design & Contract Audit

> **Status:** Draft for Team Review (Phase 0 baseline implemented locally inside `ai-service/` only)  
> **Owner:** Member 3 (`ai-service/`)  
> **Branch target:** `feature/ai-engine`  
> **Scope:** No second API server, no DynamoDB table ownership, no AWS IaC, no edits to `backend/`, `frontend/`, `aws/`, or `shared/contracts/`.

---

## 1. Repository Audit Summary

Inspected repository root `pawshield/` on `main` (commit `2cf5188`):
- Existing top-level directories: `ai-service/`, `backend/`, `frontend/`
- Existing files in `ai-service/`: empty `main.py` (0 bytes) and empty `requirements.txt` (0 bytes)
- Missing Phase 0 artifacts across repo: `shared/contracts/api-spec.yaml`, `shared/contracts/ai-processing-contract.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `.github/copilot-instructions.md`
- Baseline contracts taken from `PawShield_Master_Project_Prompt` (Sections 6–8), `PawShield_Member_2_Backend_Database_Prompts` (Sections 5, 11), `PawShield_Member_3_AI_Intelligence_Prompts`, and `PawShield_Member_4_AWS_DevOps_Prompts`.

---

## 2. Canonical Enums & Processing Contract Alignment

### Approved enums (authoritative once `shared/contracts/` freezes)
| Field | Allowed values |
|---|---|
| `animal_type` | `dog`, `cat`, `other`, `unknown` |
| `risk_level` | `low`, `medium`, `high`, `critical` |
| `status` (report) | `processing`, `open`, `claimed`, `in_progress`, `rescued`, `closed`, `failed` |
| `volunteer_availability` | `available`, `unavailable` |

### Canonical AI Processing Result Baseline (Master Prompt Section 8)
```json
{
  "report_id": "uuid",
  "animal_type": "dog",
  "rekognition_labels": [
    {"name": "Dog", "confidence": 98.5}
  ],
  "weather": {
    "temperature_c": 5,
    "condition": "cold",
    "precipitation": 0
  },
  "vulnerability_score": 85,
  "risk_level": "critical",
  "processing_status": "completed"
}
```

### Schema Gap List for Member 2 Review
The baseline JSON does not yet formalize:
1. Allowed `processing_status` enum values. **Proposal:** `completed | partial | failed | needs_review`.
2. Nullable `vulnerability_score` and `risk_level` when weather retrieval fails or visual evidence is missing.
3. Optional metadata fields kept outside the canonical minimal dict (`to_canonical_dict()`): `scoring_version`, `uncertainty_level`, `missing_signals`, `factors`, `explanation`, `error_code`, `error_message`, `retryable`, `processed_at`.
4. Exact `weather` fields: canonical dict keeps `temperature_c`, `condition`, `precipitation`; internal `WeatherObservation` also tracks `wind_speed_kmh`, `humidity_pct`, `data_source_type` (`current` vs `forecast`), `provider`, and `observed_at`.
5. Exact `report_id` ↔ S3 object key convention: Master Prompt shows `reports/{report_id}/image.jpg`; Member 4 example shows `uploads/reports/{report_id}/...`. Parser supports a configurable `UPLOAD_PREFIX` (default `reports/`) and safely handles `uploads/reports/{report_id}/...` once configured.

> **No schema drift:** `AIProcessingResult.to_canonical_dict()` emits only the exact baseline keys from Master Prompt Section 8.

---

## 3. Proposed Processing Interface (No HTTP Server)

Member 4 imports one stable Lambda entry point without copying business logic into `aws/lambda/`:

- **Import path:** `handlers.processing_handler.lambda_handler` (with `ai-service/` as package root)
- **Factory for DI / tests:** `handlers.processing_handler.create_handler(...)`
- **Member 2 boundaries (injectable Protocols in `handlers/ports.py`):**
  - `ReportLookupPort.get_report(report_id) -> ReportContext | None`
  - `PersistencePort.persist_result(outcome) -> PersistResult`
  - `ai-service/` **does not** import DynamoDB or write to tables directly.

### Event Ordering, Idempotency & Retry Semantics
- S3 `ObjectCreated` notifications are at-least-once and may arrive before or after `POST /api/v1/reports/{id}/confirm-upload`, or be duplicated.
- **Terminal / progressed states (`claimed`, `in_progress`, `rescued`, `closed`):** skipped immediately (`idempotent_skip=True`); AI processing **never** regresses a report's later status.
- **Retryable errors** (Rekognition throttling / 5xx, weather timeout / 429 / 5xx, transient persistence error): raise `RetryableProcessingError` (or return `retryable=True` when configured) so Lambda/caller can retry within bounded limits.
- **Permanent errors** (malformed event, wrong bucket, invalid key/path traversal, unsupported image format, missing S3 object, access denied, invalid coordinates): recorded as explicit `processing_status="failed"` with typed `error_code`, never silently reported complete.

---

## 4. What AI Can and Cannot Reliably Infer

| Signal | Permitted | Explicitly Prohibited |
|---|---|---|
| Rekognition `DetectLabels` | Probabilistic labels + confidence scores; conservative mapping to `dog`, `cat`, `other`, `unknown` | Claiming injury, disease, starvation, abandonment, age, body temperature, or veterinary diagnosis |
| Weather Provider (OpenWeatherMap) | Real ambient temperature (°C), weather condition, precipitation (mm/h), wind speed (km/h), marked as `current` | Fabricating fallback weather values on timeout/outage |
| Reporter description | Explicitly tagged as *unverified reporter-stated text* | Treating free-text keywords as AI-confirmed visual facts |
| Vulnerability score | Transparent, deterministic heuristic triage/prioritization aid (0–100) | Clinical measurement, validated medical risk score, or veterinary assessment |

---

## 5. Deterministic MVP Vulnerability Scoring Design (Version `mvp-heuristic-v1.0`)

> **Disclaimer:** Heuristic triage/prioritization aid only — **NOT** a veterinary diagnosis or clinically validated medical risk score. All weights and thresholds below are proposed MVP defaults awaiting formal team approval.

### Factors & Weights (Total = 100 points)

| Factor | Weight | Source | Normalization Rule |
|---|---:|---|---|
| `temperature_exposure` | 45 | Weather `temperature_c` (real) | `<= 0°C`: 1.0 · `(0, 5]`: 0.85 · `(5, 10]`: 0.65 · `(10, 15]`: 0.40 · `(15, 20]`: 0.15 · `> 20°C`: 0.0 |
| `precipitation_exposure` | 25 | Weather `precipitation` + `condition` | `>= 5.0 mm/h`: 1.0 · `[2.0, 5.0)`: 0.75 · `[0.5, 2.0)`: 0.50 · `(0, 0.5)`: 0.25 · `0`: 0.0 (floor `0.50` for `snow`/`sleet`/`freezing`/`blizzard`/`storm`) |
| `wind_exposure` | 10 | Weather `wind_speed_kmh` (optional) | `>= 35 km/h`: 1.0 · `[20, 35)`: 0.65 · `[10, 20)`: 0.30 · `< 10`: 0.0 |
| `visual_confidence_context` | 10 | Rekognition normalized labels | Confirmed `dog`/`cat`/`other` ≥ threshold: 1.0 · generic animal / low confidence: 0.5 · no animal labels: 0.0 (indicates visual confirmation clarity only, **not** health/injury) |
| `report_context_urgency` | 10 | Reporter description (unverified text) | High-urgency terms (`shivering`, `trembling`, `freezing`, `wet`, `soaked`, `puppy`, `kitten`, `trapped`, `bleeding`, `injured`, `immobile`): 1.0 · moderate (`cold`, `hungry`, `weak`, `stray`, `outside`, `hypothermia`): 0.5 · none: 0.0 |

### Risk-Level Thresholds
| Score Range | `risk_level` |
|---|---|
| `0 – 29` | `low` |
| `30 – 54` | `medium` |
| `55 – 74` | `high` |
| `75 – 100` | `critical` |

### Missing-Data Policy (Default: `require_weather_for_score`)
- **Weather unavailable (`temperature_c` missing or provider failed):** Do **not** fabricate weather or substitute neutral/severe points. Output `vulnerability_score = null`, `risk_level = null`, `processing_status = "partial"` (if image analysis succeeded) or `"failed"` (if both failed), `missing_signals = ["weather"]`, `uncertainty_level = "high"`.
- **Optional `wind_speed_kmh` absent (temp + condition present):** Exclude only `wind_exposure` weight and renormalize across present weights; record `missing_signals = ["wind_speed_kmh"]` and bump uncertainty.
- **No animal detected or low-confidence visual labels:** Still score weather exposure when weather is real, set `animal_type = "unknown"`, set `uncertainty_level = "medium"`/`"high"`, and flag `needs_manual_review = true`.
- **Opt-in alternate mode (`renormalize_available`):** Available only via explicit config if the team approves partial renormalized scoring.

### Limitations
- Does not account for breed coat thickness, shelter access, microclimate/indoor status, actual animal health, or exact duration of exposure.
- Weights are hand-tuned heuristic defaults for hackathon MVP triage prioritization, not fitted to labeled rescue outcome data.

---

## 6. Geographic Care-Gap Aggregation Design

- **Inputs:** Report summaries supplied via Member 2 (`report_id`, `latitude`, `longitude`, `risk_level`, `status`, `animal_type`, `created_at`).
- **Default eligibility:** Excludes `closed`, `rescued`, and `failed` reports, invalid/NaN/out-of-range coordinates, duplicate `report_id` entries, and optionally reports older than `max_age_hours`.
- **Distance:** Haversine great-circle distance in kilometers (`R = 6371.0088 km`).
- **Algorithm comparison:**
  - *Single-linkage connected components:* Can chain across long corridors (e.g., 20 km line of points 1.5 km apart).
  - *Deterministic anchor-radius clustering (chosen for MVP):* Sort eligible reports by `(risk_severity desc, created_at asc, report_id asc)`. Each unassigned highest-priority report becomes an anchor; all unassigned reports within `radius_km` (default `2.0 km`) join that cluster. Every member is guaranteed within `radius_km` of the anchor, and output is 100% deterministic.
- **Output shape:** `hotspot_id`, `center_latitude`, `center_longitude`, `radius_km`, `report_count`, `risk_distribution` (`low`/`medium`/`high`/`critical`/`unscored`), `highest_risk_level`, `report_ids`, `earliest_report_at`, `latest_report_at`.
- **No invented metric:** Does not emit an arbitrary "care-gap index".
- **Privacy:** Zero volunteer coordinates, names, emails, or phone numbers in hotspot output.
- **Scale note:** `O(n²)` pairwise Haversine check is fast for hackathon MVP scale (~1,000 active reports); for >10,000 active reports, move to geohash/grid bucketing or spatial index.

---

## 7. Volunteer Matching Design (Advisory Only)

- **Inputs:** Target report coordinates + volunteer list from Member 2.
- **Eligibility rules:**
  1. `availability == "available"`
  2. Valid report & volunteer coordinates (`-90..90`, `-180..180`)
  3. Positive finite `service_radius_km`
  4. Haversine `distance_km <= service_radius_km`
  5. Optional `required_capabilities` is a subset of volunteer `capabilities`
  6. Deduplicated by `volunteer_id` (keeps most recently updated record deterministically).
- **Ranking & deterministic tie-breaking:** `(distance_km asc, service_radius_km desc, volunteer_id asc)`.
- **Privacy filtering:** Returns only `volunteer_id`, `distance_km`, `service_radius_km`, `availability`, `match_rank`, `advisory_only: true`, and optional non-sensitive `display_name`. Explicitly strips `email`, `phone`, `home_address`, and exact volunteer `latitude`/`longitude`.
- **Authority:** Strictly advisory — **never** auto-claims or modifies a report. Member 2's conditional DynamoDB update remains authoritative for claims.

---

## 8. Open Decisions Requiring Team Sign-Off

| # | Decision | Impacted Owners | Proposed Default |
|---|---|---|---|
| 1 | Exact `processing_status` enum in `shared/contracts/` | Members 2, 3, 4 | `completed`, `partial`, `failed`, `needs_review` |
| 2 | Exact S3 upload key prefix & `report_id` pattern | Members 2, 3, 4 | `reports/{report_id}/image.<ext>` (configurable via `UPLOAD_PREFIX`) |
| 3 | Vulnerability scoring weights, thresholds & missing-weather policy | All | `mvp-heuristic-v1.0`, `require_weather_for_score` |
| 4 | Care-gap clustering radius, time window & heatmap API response shape | Members 1, 2, 3 | `2.0 km`, anchor-radius, exclude `closed`/`rescued`/`failed` |
| 5 | Python runtime & Lambda packaging method (zip vs container) | Members 3, 4 | Python 3.12, zip with stdlib HTTP + `pydantic` (+ `boto3` provided by Lambda runtime) |
| 6 | Weather API secret storage (`WEATHER_API_KEY` injection via Secrets Manager/SSM) | Members 3, 4 | Env var injected at runtime from Secrets Manager; placeholder only in `.env.example` |
| 7 | Rekognition `animal_type` confidence threshold & WebP handling | Members 2, 3 | Threshold `70.0%`; restrict uploads to JPEG/PNG for Rekognition compatibility |
