# PawShield – Phase 0 Open Decisions, Risks & Assumptions

> **Status:** Recommended hackathon-MVP defaults documented below for team sign-off. Changing any contract-level item requires a PR updating `shared/contracts/` with Member 2 review.

## 1. Decisions & Recommended Baseline Defaults

| ID | Decision | Recommended MVP Default | Owner(s) | Status |
|---|---|---|---|---|
| D1 | **Authentication for volunteers/admin** | `disabled` for initial `dev` smoke test; **Backend HS256 JWT (`AUTH_MODE=jwt_hs256`)** before public volunteer/claim routes (secret in SSM; `local_dev` strictly locked to `APP_ENV=local`). No Cognito for MVP. | Member 2, Member 4 | Accepted (Simple MVP) |
| D2 | **Frontend hosting** | Defer CloudFront complexity; use simplest approved static host (e.g., S3 or Vercel/Netlify) without changing API contract. | Member 1, Member 4 | Accepted (Deferred) |
| D3 | **Weather provider & quota** | **OpenWeatherMap** primary behind provider adapter + optional **Open-Meteo** fallback and in-memory grid TTL cache (`WEATHER_CACHE_TTL_SECONDS=600`). Never fabricate weather on failure. | Member 3, Member 4 | Accepted (Simple MVP) |
| D4 | **Vulnerability scoring formula** | Adopt deterministic `mvp-heuristic-v1.0` (temp 45, precip 25, wind 10, visual 10, context 10; `0–29` low, `30–54` medium, `55–74` high, `75–100` critical). Missing weather withholds score. Not a veterinary diagnosis. | Member 3 (+ team review) | Accepted (Simple MVP) |
| D5 | **Care-gap clustering definition** | `2.0 km` radius anchor clustering excluding `closed`/`rescued`/`failed`; thin adapter normalizes `intensity` (`0.0–1.0`) for `GET /api/v1/reports/heatmap`. | Member 1, Member 3 | Accepted (Simple MVP) |
| D6 | **Volunteer notifications** | **In-app dashboard polling** for MVP. SNS topic stays disabled (`EnableSnsAlerts=false`). | Member 3, Member 4 | Accepted (Simple MVP) |
| D7 | **Demo region & seed data** | One configurable demo region via env/seed script (no hardcoded coordinates in production logic); synthetic seed data clearly marked as demo. | All | Accepted (Simple MVP) |
| D8 | **AWS Region & branch convention** | Default region **`ap-south-1`**. Keep Member 1's existing `origin/frontend-development` branch name as-is (do not rename or merge yet). | Member 4 + All | Accepted (Simple MVP) |

## 2. Cross-Branch Reconciliation Plan (Observed on Unmerged Branches)

Unmerged remote branches already exist ahead of Phase 0 merge (`origin/feature/backend`, `origin/feature/ai-engine`, `origin/frontend-development`). Resolution plan to merge cleanly without breaking `shared/contracts/`:

| ID | Area | Backend Baseline (`origin/feature/backend`) | AI / Frontend Branch | Recommended Resolution & Owner(s) |
|---|---|---|---|---|
| R1 | S3 bucket env var name | `S3_IMAGES_BUCKET` | `ai-service`: `UPLOAD_BUCKET` + `UPLOAD_PREFIX` | Canonicalize on `S3_IMAGES_BUCKET` + `UPLOAD_PREFIX=reports/`. Pass temporary `UPLOAD_BUCKET` alias in Processing Lambda until Member 3 renames. (Member 2, 3, 4) |
| R2 | Weather env vars & fallback | `OPENWEATHER_API_KEY`, `WEATHER_PROVIDER` (`openweathermap \| mock`) | `ai-service`: `WEATHER_API_KEY`, `WEATHER_FALLBACK_PROVIDER`, `OPEN_METEO_BASE_URL`, `WEATHER_CACHE_TTL_SECONDS`, `SCORING_MISSING_DATA_POLICY` | Document optional AI env vars in `INTEGRATION_GUIDE.md`; read API key from SSM/Secrets Manager and supply `WEATHER_API_KEY` alias in Processing Lambda until unified. (Member 2, 3, 4) |
| R3 | Weather object schema | `weather`: `{ temperature_c, condition, precipitation }` (`additionalProperties: false`) | `ai-service`: also outputs `feels_like_c`, `precipitation_reported`, `wind_speed_kmh`, `humidity_pct`, `observed_at`, `data_source_type` | Keep minimal canonical schema for Phase 0; propose backward-compatible optional fields in a follow-up Member 2 contract PR if UI needs them. (Member 2, 3) |
| R4 | Heatmap response schema | `HeatmapPoint`: `{ latitude, longitude, intensity, report_count, max_risk_level }` | `ai-service`: `{ hotspot_id, center_latitude, center_longitude, radius_km, report_count, risk_distribution, highest_risk_level, report_ids, earliest_report_at, latest_report_at }` | Keep `api-spec.yaml` shape; wrap `ai-service` clustering inside a `HeatmapProvider` adapter in `backend/`. (Member 1, 2, 3) |
| R5 | Volunteer radius field name | `max_radius_km` | `ai-service/docs/HANDOFF.md`: `service_radius_km` | Canonicalize on `max_radius_km`; map in adapter until `ai-service/` renames. (Member 2, 3) |
| R6 | `processing_status` enum | `completed \| partial \| failed` | `ai-service`: requests confirming `needs_review` | Keep 3 canonical values for MVP; map `needs_review` → `partial` with explanatory `processing_error`. (Member 2, 3) |
| R7 | Processing Lambda persistence wiring | `ProcessingResultService.apply_result(...)` in `backend/` | `ai-service` defines abstract `ReportLookupPort` & `PersistencePort` | Wire concrete DynamoDB adapters (enforcing conditional `#status = :processing`) inside Processing Lambda bootstrap. (Member 2, 3, 4) |
| R8 | Auth fail-closed status | `AUTH_MODE=cognito` / `jwt_hs256` fail closed (`503`) pending D1 | `frontend-development` uses local demo data (`VITE_USE_MOCK_API=true`) | Implement `jwt_hs256` (per D1) before live volunteer/claim integration tests. (Member 1, 2, 4) |
| R9 | Minor doc typo fixed | `ARCHITECTURE.md` diagram wrote `expires_in` | `api-spec.yaml` uses `expires_in_seconds` | Fixed in `docs/ARCHITECTURE.md`; sync back when merging `origin/feature/backend`. (Member 2) |

## 3. Explicit Assumptions (Phase 0)

- Public report submission is **anonymous** (no login required) to minimize friction; volunteer claim/status endpoints require authentication.
- Images are limited to `image/jpeg`, `image/png`, or `image/webp` and max **10 MB** (`10485760` bytes).
- S3 object keys follow `reports/<report_id>/<filename>`, allowing the processing Lambda to resolve `report_id` safely from the S3 key.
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
| Unmerged feature branches diverging | Merge conflicts | Reconcile `R1`–`R9` before merging `feature/backend`, `feature/ai-engine`, and `frontend-development` into `develop`. |
