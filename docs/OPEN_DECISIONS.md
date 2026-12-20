# PawShield – Phase 0 Open Decisions, Risks & Assumptions

> **Status:** Recommended hackathon-MVP defaults documented below for team sign-off. Changing any contract-level item requires a PR updating `shared/contracts/` with Member 2 review.

## 1. Decisions & Recommended Baseline Defaults

| ID | Decision | Recommended MVP Default | Owner(s) | Status |
|---|---|---|---|---|
| D1 | **Authentication for volunteers/admin** | `disabled` for initial `dev` smoke test; **Backend HS256 JWT (`AUTH_MODE=jwt_hs256`)** implemented using SSM `JWT_SECRET_PARAMETER_NAME` (`WithDecryption=True`). `local_dev` strictly locked to `APP_ENV=local`. No Cognito for MVP. | Member 2, Member 4 | Implemented (MVP) |
| D2 | **Frontend hosting** | Defer CloudFront complexity; use simplest approved static host (e.g., S3 or Vercel/Netlify) without changing API contract. | Member 1, Member 4 | Accepted (Deferred) |
| D3 | **Weather provider & quota** | **OpenWeatherMap** primary behind provider adapter + optional **Open-Meteo** fallback and in-memory grid TTL cache (`WEATHER_CACHE_TTL_SECONDS=600`). Never fabricate weather on failure. | Member 3, Member 4 | Accepted (Simple MVP) |
| D4 | **Vulnerability scoring formula** | Adopt deterministic `mvp-heuristic-v1.0` (temp 45, precip 25, wind 10, visual 10, context 10; `0–29` low, `30–54` medium, `55–74` high, `75–100` critical). Missing weather withholds score. Not a veterinary diagnosis. | Member 3 (+ team review) | Accepted (Simple MVP) |
| D5 | **Care-gap clustering definition** | `2.0 km` radius anchor clustering excluding `closed`/`rescued`/`failed`; thin adapter normalizes `intensity` (`0.0–1.0`) for `GET /api/v1/reports/heatmap`. | Member 1, Member 3 | Implemented (R4) |
| D6 | **Volunteer notifications** | **In-app dashboard polling** for MVP. SNS topic stays disabled (`EnableSnsAlerts=false`). | Member 3, Member 4 | Accepted (Simple MVP) |
| D7 | **Demo region & seed data** | One configurable demo region via env/seed script (no hardcoded coordinates in production logic); synthetic seed data clearly marked as demo. | All | Accepted (Simple MVP) |
| D8 | **AWS Region & branch convention** | Default region **`ap-south-1`**. Keep Member 1's existing `origin/frontend-development` branch name as-is. | Member 4 + All | Accepted (Simple MVP) |

## 2. Cross-Branch Reconciliation Plan (R1–R10)

| ID | Area | Backend Baseline (`feature/backend`) | AI / AWS / Frontend Branch | Resolution & Status |
|---|---|---|---|---|
| R1 | S3 bucket env var name | `S3_IMAGES_BUCKET` | `ai-service`: `UPLOAD_BUCKET` + `UPLOAD_PREFIX` | Canonicalized on `S3_IMAGES_BUCKET` + `UPLOAD_PREFIX=reports/` (temp alias in Processing Lambda). (Member 2, 3, 4) |
| R2 | Weather env vars & fallback | `OPENWEATHER_API_KEY`, `WEATHER_PROVIDER` | `ai-service`: `WEATHER_API_KEY`, `WEATHER_FALLBACK_PROVIDER`, `OPEN_METEO_BASE_URL`, `WEATHER_CACHE_TTL_SECONDS`, `SCORING_MISSING_DATA_POLICY` | Documented; key read from SSM (`WEATHER_API_KEY_PARAMETER_NAME`). (Member 2, 3, 4) |
| R3 | Weather object schema | `weather`: `{ temperature_c, condition, precipitation }` | `ai-service`: extra optional weather fields | Keep minimal canonical schema for MVP; optional fields require a contract PR. (Member 2, 3) |
| R4 | Heatmap response schema | `HeatmapPoint`: `{ latitude, longitude, intensity, report_count, max_risk_level }` | `ai-service`: `CareGapHotspot` | **Resolved:** `CareGapHeatmapProvider` wraps `care_gap.aggregation.aggregate_care_gaps(...)` and maps to `HeatmapPoint`. (Member 1, 2, 3) |
| R5 | Volunteer radius field name | `max_radius_km` | `ai-service/docs/HANDOFF.md`: `service_radius_km` | Canonicalized on `max_radius_km`. (Member 2, 3) |
| R6 | `processing_status` enum | `completed \| partial \| failed` | `ai-service`: mentions `needs_review` | Keep 3 canonical values; map `needs_review` → `partial` with explanatory `processing_error`. (Member 2, 3) |
| R7 | Processing Lambda persistence wiring | `ProcessingResultService.apply_result(...)` in `backend/` | `ai-service` defines abstract ports | Wired inside `aws/lambda/processing_entrypoint.py` using conditional `#status = :processing`. (Member 2, 3, 4) |
| R8 | Auth fail-closed status | Previously returned `503` for `jwt_hs256` | `template.yaml` passes `JWT_SECRET_PARAMETER_NAME` | **Resolved:** Stdlib HS256 JWT verification + SSM `get_parameter(WithDecryption=True)` implemented in `backend/`. (Member 2, 4) |
| R9 | `ARCHITECTURE.md` typo | Wrote `expires_in` | `api-spec.yaml` uses `expires_in_seconds` | **Resolved:** Fixed in `docs/ARCHITECTURE.md`. (Member 2) |
| R10 | Image MIME types | Previously included `image/webp` | Rekognition `DetectLabels` supports JPEG/PNG only | **Resolved:** Removed `image/webp` across `backend/`, `.env.example`, and `shared/contracts/api-spec.yaml`. (Member 1, 2, 4) |

## 3. Explicit Assumptions (Phase 0)

- Public report submission is **anonymous** (no login required) to minimize friction; volunteer claim/status endpoints require authentication.
- Images are limited to **`image/jpeg` or `image/png`** (Rekognition `DetectLabels` compatibility) and max **10 MB** (`10485760` bytes).
- S3 object keys follow `reports/<report_id>/<hex>.<ext>`, allowing the processing Lambda to resolve `report_id` safely from the S3 key.
- DynamoDB uses On-Demand billing (`PAY_PER_REQUEST`) and string UUID primary keys.
- All timestamps are UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).
- `rekognition_labels` is treated as probabilistic; if no animal label passes confidence threshold, `animal_type` defaults to `unknown` without failing the report.

## 4. Key Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Weather API rate limit or outage | Incomplete scoring | Explicit adapter fallback (`weather.condition="unknown"`, `processing_status="partial"`), optional Open-Meteo fallback, structured CloudWatch log, never fabricate weather data. |
| Rekognition mislabels or misses stray animal | Wrong `animal_type` | Preserve top labels + confidences, fallback to `unknown`, allow manual review/override. |
| Duplicate volunteer claims | Conflicting rescue dispatch | DynamoDB conditional write on `status = "open"` returning `409 Conflict`. |
| Missing AWS credentials during dev | Blocked local testing | `USE_MOCK_AWS=true` and `WEATHER_PROVIDER=mock` local test paths. |
| Contract drift across 4 parallel devs | Integration failure | Freeze `shared/contracts/` in Phase 0; require PR review from affected owners for any change. |
