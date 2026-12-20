# ADR-001: PawShield AWS MVP Architecture, Minimal Services & Environment Strategy

- **Status:** Accepted for Simple MVP Design — **No Branches Merged / No AWS Resources Created / Not Deployed**
- **Owner:** Member 4 (AWS/DevOps)
- **Reviewers:** Member 1 (Frontend), Member 2 (Backend & Contracts), Member 3 (AI & Intelligence)
- **Date:** 2026-12-20
- **Scope:** AWS infrastructure, service selection, Member 2/3 integration contracts, S3 event safety, environment separation, and budget controls.

---

## 1. Context & Repository Audit Summary

- **Current branch:** `feature/aws-infrastructure` (branched from initial empty scaffold `2cf5188`).
- **Workspace inventory:** 29 non-runtime files total (Phase 0 docs + `shared/contracts/`, `aws/` Phase 1 scaffold, `.gitignore`, `.env.example`, `README.md`, and 5 empty 0-byte placeholders: `LICENSE`, `ai-service/main.py`, `ai-service/requirements.txt`, `backend/.env.example`, `frontend/.env.example`).
- **Unmerged remote branches:**
  - `origin/feature/backend` — FastAPI backend, DynamoDB repos, S3 presigning, `ProcessingResultService`, 83 unit/integration tests.
  - `origin/feature/ai-engine` — `ai-service/` modules, `create_handler(...)`, Rekognition/weather adapters, scoring, care-gap, matching, tests, and `HANDOFF.md`.
  - `origin/frontend-development` — React + Vite + Tailwind prototype using local demo data.
- **Local AWS tooling:** `aws` CLI, `sam` CLI, and `cfn-lint` are **not installed** in this workspace.
- **AWS account state (UNCONFIRMED):** Whether the team has a dedicated AWS account, IAM deployer permissions, billing/budget alerts, or an approved target region has **not** been confirmed. No assumptions are made.

---

## 2. Decision: Minimum Services Needed for the MVP

Only services required by the approved architecture are included. No services are added for appearance.

### Core Required Services
| Service | Purpose | Why Required |
|---|---|---|
| **Amazon S3 (Private)** | Store uploaded animal report photos (`reports/<report_id>/<filename>`); emit `ObjectCreated` events | Approved image storage & async processing trigger; Block Public Access enabled, SSE-S3 `AES256`, HTTPS-only |
| **Amazon DynamoDB** | `pawshield-reports-<env>` + `pawshield-volunteers-<env>` (`PAY_PER_REQUEST`, GSIs) | Approved canonical metadata store & atomic conditional claim/status updates |
| **AWS Lambda (×2)** | `BackendApiFunction` (FastAPI + Mangum) and `ProcessingFunction` (AI orchestrator + persistence shim) | Approved serverless API host & event-driven AI processor |
| **Amazon API Gateway (HTTP API)** | Public HTTPS endpoint fronting `BackendApiFunction` | Approved API hosting target (HTTPS only, throttling, JSON access logs) |
| **AWS IAM** | Separate least-privilege execution roles for Backend Lambda and Processing Lambda | Mandatory security boundary; zero long-lived keys in code |
| **Amazon Rekognition (`DetectLabels`)** | Probabilistic animal/scene labeling on S3 images (on-demand API call) | Approved AI vision service (no Face APIs) |
| **Amazon CloudWatch Logs** | Structured JSON logs for both Lambdas and API Gateway (`14d` dev / `30d` prod) | Mandatory operational debugging & error visibility |
| **AWS SSM Parameter Store (`SecureString`)** | Store `OPENWEATHER_API_KEY` (and `JWT_SECRET_KEY` if `AUTH_MODE=jwt_hs256`) | Mandatory secret hygiene without paying Secrets Manager per-secret monthly fee |

### Minimal Reliability Additions (Confirm Keep vs Defer)
| Service | Status in `template.yaml` | Recommendation |
|---|---|---|
| **Amazon SQS DLQ** (`ProcessingDLQ`) | Included (`14d`, SSE) | **Keep** — prevents silent loss of failed S3 `ObjectCreated` events; negligible cost at low volume |
| **CloudWatch Alarms** (4) | Included | **Keep** — alerts on Lambda errors, throttles, and DLQ depth |
| **Amazon SNS** (`AlertsTopic`) | Conditional (`EnableSnsAlerts=false` default) | **Optional / Defer** until post-MVP notifications (`D6`) |

### Explicitly Excluded for MVP (Do Not Provision)
VPC / NAT Gateway (unneeded cost), KMS Customer-Managed Keys (use AWS-managed/SSE-S3), AWS Secrets Manager (use SSM `SecureString`), Step Functions, EventBridge, ECS/EKS, RDS, WAF, Multi-Region replication, Amazon Cognito (unless `D1` explicitly selects Cognito over `jwt_hs256`). Frontend static hosting (S3 + CloudFront vs Vercel/Netlify) remains deferred pending `D2`.

---

## 3. Member 2 Contract Agreement (Upload & Persistence)

| Contract Item | Agreed / Proposed Value | Current Status / Gap |
|---|---|---|
| **Presigned upload generation** | Backend `S3ObjectStorageService.generate_upload_url` signs `PUT` (`Bucket`, `Key`, `ContentType`, `ExpiresIn`). Browser sends raw bytes with matching `Content-Type`. | Matches `template.yaml` CORS (`PUT`, `Content-Type` only) |
| **Bucket & key format** | Private bucket `pawshield-images-<env>-<account_id>-<region>`; key `reports/<report_id>/<hex>.<ext>` | Aligned (`S3_IMAGES_BUCKET` canonical; `UPLOAD_BUCKET` aliased for M3) |
| **`report_id` mapping** | Backend generates UUIDv4 on `POST /api/v1/reports`; key embeds `<report_id>`; AI processor parses `report_id` from key and looks up metadata in DynamoDB | Aligned |
| **Metadata storage** | `pawshield-reports-<env>` (PK `report_id`, GSI `gsi_status_created_at`); `pawshield-volunteers-<env>` (PK `volunteer_id`, GSI `gsi_availability`) | Aligned with `docs/DATABASE_SCHEMA.md` |
| **Upload expiry** | `300` seconds (5 min), configurable `60–900`s | Aligned (`PRESIGNED_URL_TTL_SECONDS`) |
| **Size & type constraints** | Max `10485760` bytes (10 MiB). **MIME types:** propose `image/jpeg`, `image/png` only | **Gap `R10`:** Backend/OpenAPI still accept `image/webp`; Rekognition supports JPEG/PNG only. **Gap `R11`:** AI defaults to 5 MiB. |
| **Upload completion confirmation** | Client calls `POST /api/v1/reports/{id}/confirm-upload` → Backend runs `s3:HeadObject` (verifies existence, `ContentType`, `ContentLength`) → idempotent `200 OK` (never regresses already-processed `open` report). S3 `ObjectCreated` independently drives AI processing. | Aligned |

---

## 4. Member 3 Contract Agreement (Processing Lambda)

| Contract Item | Agreed / Proposed Value | Notes |
|---|---|---|
| **Python runtime** | `python3.11`, `x86_64` | Matches `ai-service/pyproject.toml` (`>=3.11`) |
| **Handler import path** | AWS invokes `processing_entrypoint.lambda_handler` (Member 4 thin shim), which delegates directly to Member 3's `handlers.processing_handler.create_handler(...)` wired to Member 2's `DynamoDBReportRepository` + `ProcessingResultService` | Member 3's default `lambda_handler` raises `*_not_configured` intentionally |
| **Package dependencies** | Minimal only: `pydantic>=2.7,<3.0`, `pydantic-settings>=2.2.0` (`boto3` provided by Lambda runtime; pin only if needed). **No ML frameworks (PyTorch/TensorFlow).** | Keeps cold starts low & zip small |
| **Input event** | Native S3 `ObjectCreated:*` JSON event (`Records[].s3.bucket.name`, `object.key`, `object.size`) | Parsed by Member 3's `parse_s3_event_records` |
| **Environment variables** | `APP_ENV`, `LOG_LEVEL`, `REPORTS_TABLE_NAME`, `REPORTS_STATUS_INDEX_NAME`, `S3_IMAGES_BUCKET`, `UPLOAD_BUCKET` (alias), `UPLOAD_PREFIX=reports/`, `MAX_IMAGE_SIZE_BYTES=10485760`, `REKOGNITION_*`, `ANIMAL_CONFIDENCE_THRESHOLD`, `WEATHER_PROVIDER` (`openweathermap\|open_meteo`), `WEATHER_FALLBACK_PROVIDER`, `WEATHER_API_KEY_PARAMETER_NAME`, `WEATHER_TIMEOUT_SECONDS`, `WEATHER_MAX_RETRIES`, `WEATHER_CACHE_TTL_SECONDS`, `SCORING_MISSING_DATA_POLICY`, `CARE_GAP_*` | **Note:** `WEATHER_PROVIDER=mock` is invalid in `ai-service` |
| **Result contract** | `shared/contracts/ai-result-schema.json` (`processing_status`: `completed \| partial \| failed`; shim maps optional `needs_review` → `partial` and preserves `error_message`) | Confirm `R6` & `R3` with M2/M3 |
| **Timeout / Memory / Storage** | `60s` timeout, `512 MB` RAM, `512 MB` ephemeral storage | Covers Rekognition + bounded weather retries + fallback |
| **Failure & retry behavior** | Async `MaximumRetryAttempts=2`, `MaximumEventAgeInSeconds=300`, SQS `ProcessingDLQ` (`14d`). Permanent errors persist `status="failed"` with `processing_error`; retryable errors raise typed exception; duplicate events are safe no-ops via conditional `#status = :processing` | Confirm `raise_on_retryable=True` behavior |

---

## 5. S3 Event Filters & Recursive Invocation Prevention

- **Event type:** `s3:ObjectCreated:*`
- **Prefix filter:** `reports/`
- **Suffix filter:** **Intentionally omitted** (for MVP) so unsupported extensions (e.g., `.webp` if uploaded before `R10` is fixed) still trigger processing and explicitly transition to `status="failed"` instead of hanging indefinitely in `processing`.
  - *Alternative (post-`R10`):* Once backend & frontend strictly block non-JPEG/PNG uploads, add non-overlapping suffix notifications if desired.
- **Recursive invocation prevention:**
  1. `ProcessingFunction` is strictly **read-only on S3** (`s3:GetObject` on `reports/*` ONLY; IAM denies `s3:PutObject`).
  2. `ai-service` writes analysis results exclusively to DynamoDB via Member 2's boundary — **never** back to S3.
  3. If future phases ever write thumbnails or JSON artifacts to S3, they **must** use a **separate output bucket** or non-`reports/` prefix (e.g., `derived/`), never `reports/`.

---

## 6. Environment Separation (`dev` / `prod`) & Naming Convention

- **Simple MVP 2-environment strategy:** Keep **`dev`** (integration & smoke testing) and **`prod`** (live hackathon demo) only — no extra `test` stack needed for MVP.
  - Matches `aws/infrastructure/template.yaml` (`AllowedValues: [dev, prod]`) and `aws/infrastructure/parameters/{dev,prod}.json.example` directly with zero extra maintenance.
- **Naming convention:**
  - CloudFormation stack: `pawshield-<env>`
  - S3 bucket: `pawshield-images-<env>-<account_id>-<region>`
  - DynamoDB tables: `pawshield-reports-<env>`, `pawshield-volunteers-<env>`
  - Lambdas: `pawshield-backend-api-<env>`, `pawshield-processing-<env>`
  - HTTP API: `pawshield-http-api-<env>`
  - SQS DLQ: `pawshield-processing-dlq-<env>`
  - IAM roles: `pawshield-backend-api-role-<env>`, `pawshield-processing-role-<env>`
  - Log groups: `/aws/lambda/pawshield-<fn>-<env>`, `/aws/apigateway/pawshield-http-api-<env>`
  - SSM parameters: `/pawshield/<env>/<secret-name>`
- **Isolation rules:** Separate buckets/tables/roles/secrets per env. `prod` enforces `DeletionPolicy: Retain`, PITR enabled, `30d` log retention, no `localhost` CORS, and real auth (`AUTH_MODE=jwt_hs256` or `cognito`).

---

## 7. Cost Drivers & Budget Alert Recommendation

> **Important:** Do **not** assume or promise zero-cost / free usage. AWS Free Tier eligibility depends on account age, region, and prior usage across the account.

### Likely Cost Drivers (Ordered by Risk)
1. **Amazon Rekognition `DetectLabels`** — Billed per image analyzed (primary variable cost; watch loops/duplicate uploads/smoke tests).
2. **CloudWatch Logs & Alarms** — Ingestion/storage charges if `DEBUG` logging is left verbose or traffic spikes (set `INFO` in `test`/`prod`, explicit retention `14d`/`30d`).
3. **AWS Lambda & API Gateway HTTP API** — Duration × memory and request count (watch misconfigured retry loops or unthrottled polling).
4. **Amazon DynamoDB (`PAY_PER_REQUEST`)** — Read/write units + storage + PITR backup in `prod` (avoid frequent full-table `Scan`s from heatmap polling).
5. **Amazon S3 & Data Transfer** — Image storage, PUT/GET requests, and egress from presigned GET viewing (enforce 10 MiB upload limit and lifecycle cleanup for incomplete multipart uploads).
6. **External: OpenWeatherMap API** — Rate limits / paid tiers if request volume exceeds free plan (mitigated by `600s` grid cache + optional Open-Meteo fallback).

### Budget Alert Recommendation (Configure in AWS Budgets Before Deploying)
- Create a monthly **Cost Budget** on the target AWS account (for hackathon dev/demo, e.g., **\$10–\$25 USD/month** ceiling agreed by team lead):
  - **50% actual** → warning email
  - **80% actual** → urgent email (pause non-essential tests)
  - **100% forecasted** → immediate review
  - **100% actual** → freeze further Rekognition/load tests
- Also enable **AWS Cost Anomaly Detection** (email alert on unexpected daily spend spike) and confirm an IAM budget/billing alert contact **before** provisioning any resource.

---

## 8. Consequences & Risks

- **Positive:** Minimal serverless footprint, strict least privilege, clear Member 2/3/4 separation, zero hardcoded secrets, repeatable SAM deployment.
- **Trade-offs / Risks:**
  - `rekognition:DetectLabels` requires `Resource: '*'` (AWS IAM limitation).
  - `BackendApiRole` temporarily grants `dynamodb:Scan` on `ReportsTable` until unfiltered listing uses a GSI.
  - Cold starts for Python FastAPI + Pydantic Lambdas (~0.5–1.5s typical, acceptable for hackathon MVP).
  - Local `sam validate` / `sam build` / `py_compile` are blocked until CLIs are installed and branches are merged.
