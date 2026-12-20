# Member 3 — AI & Intelligence Handoff Report

> **Verification Scope:** All tests executed locally with mocked AWS Rekognition, weather, and persistence boundaries. **Zero** live AWS deployments, live Rekognition calls, live OpenWeatherMap calls, or DynamoDB writes have been performed.

---

## 1. Exact Modules Implemented (All Under `ai-service/`)
- `core/`: `config.py`, `errors.py`, `logging.py`
- `schemas/`: `enums.py`, `inputs.py`, `results.py`
- `preprocessing/`: `image_metadata.py`
- `inference/`: `label_normalizer.py`, `rekognition_client.py`
- `weather/`: `provider.py`, `openweathermap.py`, `open_meteo.py`, `cache.py`, `fallback.py`, `factory.py`, `evidence.py`
- `vulnerability/`: `thresholds.py`, `factors.py`, `scoring.py`
- `care_gap/`: `clustering.py`, `aggregation.py`
- `matching/`: `distance.py`, `eligibility.py`, `matcher.py`
- `handlers/`: `ports.py`, `s3_event.py`, `orchestrator.py`, `processing_handler.py`
- `main.py` (thin import shim — **not** an HTTP server)
- `docs/`: `AI_DESIGN.md`, `HANDOFF.md`
- `tests/`: fixtures, unit tests, mocked integration tests, `manual_smoke_test.py` (48 automated tests total)
- Config files: `requirements.txt`, `pyproject.toml`, `.env.example`, `README.md`

---

## 2. Rekognition & Label Normalization
- Calls `detect_labels` using private `{"S3Object": {"Bucket": bucket, "Name": key}}` via IAM-authorized `boto3` client (lazy-imported).
- Preserves original label names and confidence scores (0–100, rounded to 2 decimals).
- Maps `animal_type` conservatively at `ANIMAL_CONFIDENCE_THRESHOLD` (default `70.0%`); low-confidence, empty, or conflicting species labels map to `unknown` with `needs_manual_review=True`.
- Supports JPEG and PNG only (matches Rekognition `DetectLabels` native support; WebP rejected explicitly).

## 3. Weather Provider Adapters, Cache & Fallback
- **Primary:** OpenWeatherMap current weather (`/data/2.5/weather`, `units=metric`).
- **Optional keyless fallback/alternate:** Open-Meteo (`open_meteo.py`, `/v1/forecast`, no API key required), enabled by default via `WEATHER_FALLBACK_PROVIDER=open_meteo` (matches `aws/infrastructure/template.yaml`; set `none` to disable).
- **Extended fields (kept outside canonical `to_contract_dict()`):** `feels_like_c` (`main.feels_like` / `apparent_temperature`) and `forecast_min_temp_c` (`daily.temperature_2m_min` from Open-Meteo).
- Normalizes `temperature_c`, `condition` (lowercase), `precipitation` (1h rain+snow mm/h, with `precipitation_reported` flag), `wind_speed_kmh`, `humidity_pct`, `observed_at`, and `data_source_type="current"`.
- **Grid TTL cache (`cache.py`):** Thread-safe in-memory cache (`WEATHER_CACHE_TTL_SECONDS=600`, `0` disables) keyed by rounded lat/lon (~1.1 km grid cell). Caches successful observations only — never errors or unavailable states.
- **Fallback (`fallback.py`) & factory (`factory.py`):** Tries configured real providers in order, logs structured `weather_provider_fallback` warnings, fast-fails invalid coordinates, and still raises real errors if all providers fail.
- Timeout + bounded exponential retry for timeouts, HTTP 429, and HTTP 5xx only.
- Never logs `appid` / API keys; never fabricates fallback weather values.

## 4. Vulnerability Scoring (`mvp-heuristic-v1.0`)
- Weights (sum = 100): `temperature_exposure` (45 — prefers `feels_like_c` when present, falls back to `temperature_c`), `precipitation_exposure` (25), `wind_exposure` (10), `visual_confidence_context` (10), `report_context_urgency` (10 — explicitly tagged as unverified reporter text).
- Thresholds: `0–29` `low`, `30–54` `medium`, `55–74` `high`, `75–100` `critical`.
- Default missing-data policy (`require_weather_for_score`): missing weather withholds `vulnerability_score` and `risk_level` as `None`. Missing optional `wind_speed_kmh` renormalizes over remaining available weight and sets `uncertainty_level="medium"`.
- Includes explicit disclaimer: heuristic triage aid only, **not** a veterinary diagnosis.

## 5. Care-Gap Aggregation & Volunteer Matching
- **Care-gap (`care_gap.aggregation.aggregate_care_gaps`):** Deterministic anchor-radius clustering (default `2.0 km`), excludes `closed`/`rescued`/`failed`, deduplicates `report_id`, validates coordinates, supports optional `max_age_hours`. Output contains no invented care-gap index and zero volunteer PII.
- **Volunteer matching (`matching.matcher.match_volunteers`):** Pure advisory ranking (`advisory_only=True`). Filters `availability == available`, valid coordinates, `distance_km <= service_radius_km`, optional capabilities; deduplicates by `volunteer_id` keeping latest `updated_at`; tie-breaks `(distance_km asc, service_radius_km desc, volunteer_id asc)`. Strips `email`, `phone`, `home_address`, and exact volunteer coordinates.

## 6. Lambda Handler, Idempotency & Failure Semantics (For Member 4)
- **Production entrypoint:** `processing_entrypoint.lambda_handler` (in `aws/lambda/processing_entrypoint.py`), wrapping `handlers.processing_handler.create_handler(...)` with Member 2's DynamoDB lookup/persistence adapters.
- **Target AWS settings:** `python3.11`, `x86_64`, `timeout=60s`, `memory=512 MB`, `MAX_IMAGE_SIZE_BYTES=10485760` (10 MiB), `image/jpeg` + `image/png` only, prefix `reports/`.
- **Idempotency:** Reports already in `claimed`, `in_progress`, `rescued`, or `closed` return `idempotent_skip=True` and never regress.
- **Partial results (e.g., weather outage while image analysis succeeded):** Emit `processing_status="partial"`, withhold `vulnerability_score`/`risk_level` as `None`, and target `ReportStatus.OPEN` (matches backend `ProcessingResultService` so valid animal reports stay visible to volunteers instead of getting hidden in `failed`).
- **Retryable errors** (missing report metadata from early S3 event, Rekognition throttling/5xx, weather timeout/429/5xx) raise typed `RetryableProcessingError` subclasses when `raise_on_retryable=True`.
- **Permanent errors** (malformed event, wrong bucket, invalid key/path traversal, mismatched `image_key`, unsupported format, missing S3 object, access denied, or total provider failure) persist explicit `processing_status="failed"` with typed `error_code` and `ReportStatus.FAILED`.
- **Required env var names (no values):** `APP_ENV`, `LOG_LEVEL`, `AWS_REGION`, `S3_IMAGES_BUCKET` (preferred; `UPLOAD_BUCKET` also accepted), `UPLOAD_PREFIX`, `REKOGNITION_MAX_LABELS`, `REKOGNITION_MIN_CONFIDENCE`, `ANIMAL_CONFIDENCE_THRESHOLD`, `MAX_IMAGE_SIZE_BYTES`, `WEATHER_PROVIDER`, `WEATHER_FALLBACK_PROVIDER`, `WEATHER_API_KEY`, `WEATHER_BASE_URL`, `OPEN_METEO_BASE_URL`, `WEATHER_TIMEOUT_SECONDS`, `WEATHER_MAX_RETRIES`, `WEATHER_CACHE_TTL_SECONDS`, `SCORING_MISSING_DATA_POLICY`, `CARE_GAP_RADIUS_KM`, `CARE_GAP_MIN_CLUSTER_SIZE`.
- **Required least-privilege IAM actions:** `rekognition:DetectLabels`, `s3:GetObject` on `<bucket>/<prefix>*`, CloudWatch Logs write permissions.

## 7. Interfaces Needed From Members 2 & 1
- **Member 2:**
  - Formalize `shared/contracts/ai-processing-contract.md` and confirm `processing_status` enum (`completed | partial | failed | needs_review`).
  - Confirm S3 upload key prefix (`reports/{report_id}/...` vs `uploads/reports/{report_id}/...`).
  - Implement concrete `ReportLookupPort` and `PersistencePort` wrappers around DynamoDB repositories and wire via `create_handler(...)`.
- **Member 1:**
  - Confirm hotspot fields (`hotspot_id`, `center_latitude`, `center_longitude`, `radius_km`, `report_count`, `risk_distribution`, `highest_risk_level`, `report_ids`, `earliest_report_at`, `latest_report_at`) and display disclaimers for heuristic scores and probabilistic labels.

## 8. Unverified Items / Blockers
- Live AWS Rekognition `DetectLabels`, S3 `ObjectCreated` trigger, IAM policy, and CloudWatch log delivery have **not** been tested yet (no AWS account/credentials configured in this workspace).
- Live OpenWeatherMap API calls have **not** been executed (no API key in workspace).
- Shared contracts (`shared/contracts/`) are not yet created by Member 2.
- Scoring weights and clustering radius await team sign-off.
