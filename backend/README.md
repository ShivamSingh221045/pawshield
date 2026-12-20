# PawShield Backend (`backend/`)

Owner: **Member 2 – Backend & Database**  
Status: **Phase 1 Complete** (FastAPI foundation, canonical Pydantic schemas, structured logging, error envelope, dependency injection, and unit tests).

## Structure
```text
backend/
  app/
    api/
      dependencies.py     # Settings, auth context, and AWS client DI
      routes/
        health.py         # /health, /ready (and under /api/v1)
    core/
      config.py           # Typed Pydantic settings + env validation
      logging.py          # JSON logging + correlation IDs + redaction
      errors.py           # AppError hierarchy + canonical ErrorEnvelope handlers
    schemas/
      enums.py            # Canonical enums matching shared/contracts/
      common.py           # ErrorEnvelope, health/readiness, UTC helpers
      report.py           # Report request/response/heatmap schemas
      volunteer.py        # Volunteer & privacy-safe nearby match schemas
      ai_result.py        # AIProcessingResult schema
    repositories/dynamodb/# DynamoDB repositories (Phase 2+)
    services/             # Business orchestration (Phase 2+)
    integrations/s3/      # Private S3 presigned URLs (Phase 3)
    main.py               # FastAPI app factory + Mangum Lambda handler
  tests/unit/             # Offline unit tests (no AWS required)
```

## Local Setup (No AWS Credentials Required)
```bash
cd backend
cp .env.example .env
# Keep USE_MOCK_AWS=true for local development
pip install -r requirements-dev.txt
```

## Run Locally
```bash
uvicorn app.main:app --reload --port 8000
```
- Liveness: `http://localhost:8000/health` (and `/api/v1/health`)
- Readiness: `http://localhost:8000/ready` (and `/api/v1/ready`)
- Interactive OpenAPI docs (disabled in `prod`): `http://localhost:8000/docs`

## Run Unit Tests
```bash
pytest
```

## Dependency Notes
- `fastapi`, `pydantic`, `pydantic-settings`, `uvicorn`: Core API, validation, config, local server.
- `boto3`: DynamoDB and private S3 presigned URLs (injected; unused in `USE_MOCK_AWS=true`).
- `mangum`: Lambda/API Gateway adapter for deployment (optional during local tests).
- `pytest`, `httpx`: Local unit testing only.

## S3 Upload Lifecycle & Member 4 Requirements (Phase 3)
1. Client calls `POST /api/v1/reports` with `content_type` (`image/jpeg|image/png|image/webp`) and `file_size_bytes` (1–10 MB).
2. Backend generates a unique key `reports/<report_id>/<hex>.<ext>` and returns a short-lived presigned `PUT` URL (`PRESIGNED_URL_TTL_SECONDS`, default `300s`).
3. Client uploads bytes directly to private S3 via `PUT <upload_url>` with header `Content-Type: <content_type>` matching the request.
4. Client calls `POST /api/v1/reports/{id}/confirm-upload`. Backend verifies the object via `HeadObject` (existence, `ContentType`, `ContentLength`) idempotently — safe whether S3 `ObjectCreated` fires before or after confirmation.

> **Size enforcement note:** A presigned `PUT` URL binds `ContentType` and expiry, **not** byte size by itself. Size is enforced by API metadata validation at creation **and** re-verified via `HeadObject` at confirmation (and should also be checked in Member 3's processing Lambda).

**Required S3 Bucket Configuration (for Member 4):**
- Block Public Access: **ALL enabled** (no public ACLs or public bucket policies).
- Encryption: SSE-S3 (`AES256`) or SSE-KMS.
- Event notification: `s3:ObjectCreated:*` with prefix `reports/` → Processing Lambda.
- Browser CORS (allow only approved frontend origin(s), never `*` in prod):
  ```json
  [
    {
      "AllowedOrigins": ["http://localhost:5173"],
      "AllowedMethods": ["PUT"],
      "AllowedHeaders": ["Content-Type"],
      "MaxAgeSeconds": 300
    }
  ]
  ```
- Least-privilege IAM actions needed by Backend Lambda on `arn:aws:s3:::<bucket>/reports/*`:
  - `s3:PutObject` (for signing presigned `PUT` URLs)
  - `s3:GetObject` (for `HeadObject` verification and future presigned `GET` viewing)

## AI Processing Integration Note (Phase 5 — Members 3 & 4)
- **Entry point (no public HTTP callback):** `app.services.processing_service.ProcessingResultService.apply_result(raw_result)`
- **Schema:** Strictly validated against `AIProcessingResult` (`shared/contracts/ai-result-schema.json`).
- **State semantics:**
  - `completed` → `open` (`processing_error=None`)
  - `partial` → `open` (`processing_error` preserved; never fabricate weather values)
  - `failed` → `failed` (`processing_error` visible; never appears `open`/complete)
- **Idempotency & event ordering:** Uses DynamoDB conditional write `ConditionExpression="#status = :processing"`.
  - Duplicate S3 `ObjectCreated` deliveries safely return `outcome="skipped_already_processed"` without overwriting `open`/`claimed`/`closed` reports.
  - S3 event arriving **before** `confirm-upload` succeeds safely; subsequent `confirm-upload` returns the current persisted status (`open`/`failed`) without regressing it.
- **Structured log events:** `processing_started`, `processing_succeeded`, `processing_partial`, `processing_failed`, `processing_skipped_already_processed`, `duration_ms`.
- **Heatmap:** `GET /api/v1/reports/heatmap` delegates to `HeatmapProvider` (`app/services/heatmap_service.py`), currently returning an empty contract-valid placeholder until Member 3's care-gap aggregation output is wired.

## Next Phase
- **Phase 6:** Integration audit, OpenAPI drift check, hardening, and final backend handoff report.
