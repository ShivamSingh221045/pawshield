# PawShield – Integration & Local Development Guide

> **Phase 0 Proposal** — Exact commands will be verified and updated as each member completes their Phase 1 setup.

## 1. Local Ports & Service URLs

| Component | Default Local URL | Notes |
|---|---|---|
| Frontend (`frontend/`) | `http://localhost:5173` | Vite dev server |
| Backend (`backend/`) | `http://localhost:8000` | FastAPI + Uvicorn (`/docs` for Swagger UI) |
| DynamoDB Local (optional) | `http://localhost:8001` | Optional container; unit tests use mocks |
| MinIO / LocalStack (optional) | `http://localhost:4566` | Optional S3/AWS mock for local upload flow |

## 2. Environment Variables (Names Only)

Never commit real values. Copy `.env.example` to `.env` for local runs.

| Variable | Used By | Description |
|---|---|---|
| `APP_ENV` | backend, ai-service | `local`, `dev`, or `prod` |
| `AWS_REGION` | backend, ai-service, aws | AWS region (e.g., `ap-south-1` or `us-east-1`) |
| `REPORTS_TABLE_NAME` | backend, ai-service | DynamoDB reports table name |
| `VOLUNTEERS_TABLE_NAME` | backend, ai-service | DynamoDB volunteers table name |
| `SHELTERS_TABLE_NAME` | backend, ai-service | Optional DynamoDB shelters table name |
| `S3_IMAGES_BUCKET` | backend, ai-service | Private S3 bucket for report images |
| `PRESIGNED_URL_TTL_SECONDS` | backend | Expiry for presigned PUT/GET URLs (default `300`) |
| `WEATHER_PROVIDER` | ai-service | `openweathermap` or `mock` |
| `OPENWEATHER_API_KEY` | ai-service | Stored in Secrets Manager/SSM in AWS |
| `USE_MOCK_AWS` | backend, ai-service | `true` for local mock mode without AWS creds |
| `CORS_ALLOW_ORIGINS` | backend | Comma-separated allowed frontend origins |
| `VITE_API_BASE_URL` | frontend | Backend API base URL (e.g. `http://localhost:8000`) |

## 3. Local Mock Strategy (No AWS Required)

- **Frontend (`Member 1`):** Develops against `VITE_API_BASE_URL` pointing to local FastAPI or MSW/mock JSON fixtures matching `shared/contracts/api-spec.yaml`.
- **Backend (`Member 2`):** Uses repository interfaces so `USE_MOCK_AWS=true` swaps DynamoDB/S3 for in-memory or `moto`-backed fakes during local dev and `pytest`.
- **AI Service (`Member 3`):** Uses adapter interfaces for Rekognition and Weather (`WEATHER_PROVIDER=mock`) so scoring, care-gap clustering, and haversine matching are fully unit-testable offline.
- **AWS / DevOps (`Member 4`):** Validates SAM/CloudFormation templates locally (`sam validate`) and runs smoke tests against a sandbox AWS account when credentials are available.

## 4. End-to-End Smoke Test Sequence

Once all components are wired to the agreed API contract:

1. **Create report:** `POST /api/v1/reports` with valid description, coordinates, `content_type`, and `file_size_bytes`. Verify `201 Created`, `report_id`, `image_key`, `upload_url`, and `status="processing"`.
2. **Upload image:** `PUT` sample JPEG bytes to `upload_url` with matching `Content-Type`. Verify `200 OK`.
3. **Confirm upload:** `POST /api/v1/reports/{id}/confirm-upload`. Verify `200 OK`.
4. **Verify processing:** Confirm Lambda triggers on S3 `ObjectCreated` (or run mock processor locally). Poll `GET /api/v1/reports/{id}` until `status="open"` (or `"failed"` with `processing_error` if simulating failure).
5. **Verify heatmap:** `GET /api/v1/reports/heatmap` returns aggregated point(s) including the new report.
6. **Register volunteer:** `POST /api/v1/volunteers` (with auth token) and verify `GET /api/v1/volunteers/me`.
7. **Atomic claim:** `POST /api/v1/reports/{id}/claim` returns `200 OK` (`status="claimed"`). Repeating the claim from a second volunteer must return `409 Conflict`.
8. **Status update:** `PATCH /api/v1/reports/{id}/status` with `in_progress` → `rescued` → `closed`. Invalid transitions return `409 Conflict`.

## 5. Integration Checkpoints

1. **Checkpoint 1:** Phase 0 docs and `shared/contracts/` approved by all 4 members.
2. **Checkpoint 2:** Backend serves contract-compliant stub/mock endpoints; Frontend connects for report form & map.
3. **Checkpoint 3:** AI service processing handler integrated with backend/Lambda and verified with sample images + mock/live weather.
4. **Checkpoint 4:** Deployed to AWS dev stack via SAM/CloudFormation and smoke-tested end-to-end.
