# PawShield Backend – Agent Integration Guide

> Give this file (plus `shared/contracts/api-spec.yaml`) to any AI coding agent working on **Frontend (Member 1)**, **AI Service (Member 3)**, or **AWS/DevOps (Member 4)** so it can connect directly to this backend without guessing routes, payloads, headers, or boundaries.

---

## 1. Quick Start (Run Backend Locally Without AWS)

```bash
cd backend
cp .env.example .env
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

- **Base URL:** `http://localhost:8000`
- **API Prefix:** `/api/v1`
- **Swagger / OpenAPI Docs:** `http://localhost:8000/docs` (disabled in `APP_ENV=prod`)
- **Health:** `GET /health` or `GET /api/v1/health`
- **Readiness:** `GET /ready` or `GET /api/v1/ready`
- **Canonical Spec:** `shared/contracts/api-spec.yaml`
- **Default local mode:** `USE_MOCK_AWS=true` (in-memory DynamoDB & S3 fakes; zero AWS credentials required).
- **To enable protected volunteer/claim endpoints locally:** set `APP_ENV=local` and `AUTH_MODE=local_dev` in `backend/.env`, then send header:
  - Volunteer: `Authorization: Bearer dev-<volunteer_id>`
  - Admin: `Authorization: Bearer dev-admin-<admin_id>`
  *(Note: `AUTH_MODE=local_dev` is hard-blocked outside `APP_ENV=local`.)*

---

## 2. Canonical Enums & Conventions

- All JSON keys use **`snake_case`**.
- All timestamps are **UTC ISO-8601** with trailing `Z` (e.g. `2026-12-19T18:00:00Z`).
- Exact allowed enum values:
  - `animal_type`: `dog` | `cat` | `other` | `unknown`
  - `risk_level`: `low` | `medium` | `high` | `critical`
  - `status`: `processing` | `open` | `claimed` | `in_progress` | `rescued` | `closed` | `failed`
  - `volunteer_availability`: `available` | `unavailable`
  - `processing_status`: `completed` | `partial` | `failed`
  - `content_type`: `image/jpeg` | `image/png`
- **Standard Error Envelope** (all `4xx`/`5xx` responses):
  ```json
  {
    "error": {
      "code": "conflict",
      "message": "Report is already claimed or not in open status",
      "details": null
    }
  }
  ```
- Every response includes header `X-Request-ID` (echoed if sent by the client, otherwise generated).

---

## 3. REST API Reference (For Member 1 – Frontend)

### Report Submission & Upload Flow (3 steps)
1. **Create report metadata** — `POST /api/v1/reports` (public, no auth)
   ```json
   {
     "description": "Stray dog shivering near station",
     "latitude": 26.7606,
     "longitude": 83.3732,
     "content_type": "image/jpeg",
     "file_size_bytes": 245760
   }
   ```
   > Do **not** send `risk_level`, `vulnerability_score`, `rekognition_labels`, `weather`, `assigned_volunteer_id`, `image_key`, or `status` — the backend rejects them with `422`.

   **Response (`201 Created`):**
   ```json
   {
     "report_id": "550e8400-e29b-41d4-a716-446655440000",
     "image_key": "reports/550e8400-e29b-41d4-a716-446655440000/<hex>.jpg",
     "upload_url": "<presigned-put-url>",
     "expires_in_seconds": 300,
     "status": "processing"
   }
   ```
2. **Upload image directly to private S3** — `PUT <upload_url>`
   - Set header `Content-Type: <content_type>` matching step 1 exactly.
   - Send raw image bytes as the request body (not `multipart/form-data`).
   - *(In `USE_MOCK_AWS=true` local mode, `upload_url` points to `https://mock-s3.local/...` — simulate completion via `storage.put_mock_object(...)` in tests.)*
3. **Confirm upload** — `POST /api/v1/reports/{id}/confirm-upload` (public, idempotent)
   - Response (`200 OK`): `{ "report_id": "...", "status": "processing" }` (or current status if S3 event already processed it).
   - Returns `409 Conflict` if the object is missing, wrong MIME type, or exceeds `MAX_IMAGE_SIZE_BYTES`.

### Report Read Endpoints (public)
| Method | Path | Query Params | Response |
|---|---|---|---|
| `GET` | `/api/v1/reports` | `status`, `risk_level`, `limit` (1–100, default 25), `next_token` | `{ "items": [Report], "next_token": "..." \| null }` |
| `GET` | `/api/v1/reports/{id}` | — | `Report` (`404` if missing) |
| `GET` | `/api/v1/reports/heatmap` | `status`, `risk_level` | `{ "points": [HeatmapPoint], "generated_at": "..." }` |

> Treat `status="processing"` as pending and `status="failed"` as an error (display `processing_error`). `next_token` is opaque — pass it back verbatim or get `400 Bad Request`.

### Volunteer & Lifecycle Endpoints (Bearer auth required)
| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/v1/volunteers` | Body: `{ name, contact_info?, latitude, longitude, max_radius_km, availability }`. Do **not** send `volunteer_id` (derived from auth token). |
| `GET` | `/api/v1/volunteers/me` | Returns authenticated volunteer's full profile. |
| `GET` | `/api/v1/volunteers/nearby` | Query: `latitude`, `longitude`, `radius_km` (default 10). Returns **privacy-safe** matches only (`volunteer_id`, `name`, `distance_km`, `availability` — no `contact_info` or exact coords). |
| `POST` | `/api/v1/reports/{id}/claim` | Atomically claims an `open` report. Caller must be registered and `available`. Returns `409 Conflict` if already claimed or not `open`. |
| `PATCH` | `/api/v1/reports/{id}/status` | Body: `{ status, note? }`. Enforces transition matrix below and owner/admin check (`403` / `409`). |

**Allowed `PATCH /status` transitions:**
- `claimed` → `in_progress` | `open` (releases report, clears assignee) | `closed` *(assigned volunteer or admin)*
- `in_progress` → `rescued` | `closed` *(assigned volunteer or admin)*
- `rescued` → `closed` *(assigned volunteer or admin)*
- `failed` → `processing` | `closed` *(admin only)*

---

## 4. Connecting AI Service (For Member 3)

Do **not** call an unauthenticated HTTP endpoint or write a second API server. Persist results through the backend's Python service boundary:

- **Entry point:** `app.services.processing_service.ProcessingResultService(repository=report_repo).apply_result(raw_result)`
- **Schema:** `shared/contracts/ai-result-schema.json` (`app.schemas.ai_result.AIProcessingResult`)
  - Required fields: `report_id`, `animal_type`, `rekognition_labels`, `weather`, `vulnerability_score`, `risk_level`, `processing_status`
  - Optional fields: `score_factors`, `error_message`
- **State mapping:**
  - `completed` → `open` (`processing_error=None`)
  - `partial` → `open` (`processing_error` preserved; never fabricate weather values — use `temperature_c: null, condition: "unknown"`)
  - `failed` → `failed` (`processing_error` preserved)
- **Idempotency:** Conditional write asserts `status == "processing"`. Duplicate/late S3 events safely return `outcome="skipped_already_processed"` without overwriting claimed/completed reports.
- **Care-gap heatmap plug-in:** `CareGapHeatmapProvider` (`backend/app/services/heatmap_service.py`) dynamically calls `care_gap.aggregation.aggregate_care_gaps(...)` when `ai-service` is on `sys.path` and maps `CareGapHotspot` → `HeatmapPoint` (returning an empty `HeatmapResponse` with a warning when running backend-only without `ai-service`).

---

## 5. Deploying on AWS (For Member 4)

- **Lambda Handler (FastAPI via Mangum):** `app.main.handler` (root directory `backend/`).
- **Required Env Vars when `USE_MOCK_AWS=false` (startup fails fast if missing):**
  - `APP_ENV` (`dev` or `prod`)
  - `USE_MOCK_AWS=false`
  - `AWS_REGION`
  - `REPORTS_TABLE_NAME`
  - `VOLUNTEERS_TABLE_NAME`
  - `REPORTS_STATUS_INDEX_NAME` (default `gsi_status_created_at`)
  - `VOLUNTEERS_AVAILABILITY_INDEX_NAME` (default `gsi_availability`)
  - `S3_IMAGES_BUCKET`
  - `CORS_ALLOW_ORIGINS` (comma-separated; `*` blocked in `dev`/`prod`; `localhost`/`127.0.0.1` blocked in `prod`)
  - `PRESIGNED_URL_TTL_SECONDS` (default `300`, range `60–900`)
  - `MAX_IMAGE_SIZE_BYTES` (default `10485760`)
  - Auth: `AUTH_MODE=jwt_hs256` (recommended MVP) with `JWT_SECRET_PARAMETER_NAME` (SSM SecureString path read via `WithDecryption=True`, as passed by `template.yaml`) or `JWT_SECRET_KEY` locally. `cognito` remains deferred (`503`).
- **DynamoDB Tables (On-Demand / `PAY_PER_REQUEST`):**
  - Reports table: PK `report_id` (S); GSI `gsi_status_created_at` (PK `status` S, SK `created_at` S)
  - Volunteers table: PK `volunteer_id` (S); GSI `gsi_availability` (PK `availability` S, SK `updated_at` S)
- **Private S3 Bucket:** Block Public Access **ALL enabled**, SSE encryption, `s3:ObjectCreated:*` prefix `reports/` → Processing Lambda, browser CORS allowing `PUT` + `Content-Type` from approved frontend origin(s).
- **Least-Privilege IAM for Backend Lambda:**
  - DynamoDB: `GetItem`, `PutItem`, `UpdateItem`, `Query`, `Scan` on reports table (+ index); `GetItem`, `PutItem`, `Query` on volunteers table (+ index).
  - S3: `s3:PutObject`, `s3:GetObject` on `arn:aws:s3:::<bucket>/reports/*`.
  - CloudWatch Logs: standard Lambda log permissions.

---

## 6. Agent Rules When Integrating
- Do **not** modify `backend/` or `shared/contracts/` without coordinating with Member 2.
- If a contract field or route is missing, propose the change in `shared/contracts/api-spec.yaml` first.
- Never hardcode backend URLs, secrets, AWS keys, or table/bucket names in client code.
- Remember `AUTH_MODE=jwt_hs256` is live (using `JWT_SECRET_KEY` or SSM `JWT_SECRET_PARAMETER_NAME`); `AUTH_MODE=cognito` remains deferred (`503`) per D1.
- Verify backend health locally with `cd backend && pytest -v` (83 offline tests passing).
