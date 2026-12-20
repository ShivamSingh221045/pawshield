# PawShield – Member 4 Pre-Provisioning & Integration Checklist

> **Gate Policy:** Do **NOT** create AWS resources or run `sam deploy` until every **Gate 0–4** item below is checked or explicitly waived by the team.

---

## Gate 0: AWS Account, Permissions, Billing & Region *(UNCONFIRMED)*
- [ ] Confirm which AWS account will host PawShield (`dev`/`test`/`prod` — same account with isolated stacks vs separate accounts). *(Owner: Team Lead / Member 4)*
- [ ] Confirm deployer IAM identity has least-privilege permissions needed for SAM/CloudFormation, S3, DynamoDB, Lambda, API Gateway, IAM (`CAPABILITY_NAMED_IAM`), SQS, CloudWatch, and SSM (do **not** use root user daily). *(Owner: Member 4)*
- [ ] Confirm **AWS Budgets** monthly cost alert (50% / 80% / 100% actual + 100% forecasted) and billing alert email are active **before** deploying. *(Owner: Team Lead / Member 4)*
- [ ] Confirm target AWS region (`D8`, recommended default: `ap-south-1`) and verify **Amazon Rekognition `DetectLabels`** is available in that region. *(Owner: Member 4)*
- [ ] Install `aws` CLI v2 and `sam` CLI (and optionally `cfn-lint`) on deployer machine. *(Owner: Member 4)*

## Gate 1: Repository & Branch Readiness
- [ ] Commit and review Phase 0 docs, `shared/contracts/`, and `.gitignore` onto `develop`. *(All)*
- [ ] Merge Member 2's `origin/feature/backend` into `develop`. *(Member 2)*
- [ ] Merge Member 3's `origin/feature/ai-engine` into `develop`. *(Member 3)*
- [ ] Merge Member 1's `origin/frontend-development` into `develop` (confirm alias/branch naming per `D8`). *(Member 1)*
- [ ] Confirm no `.env`, AWS keys, API keys, `samconfig.toml`, or `aws/build/` are tracked in Git. *(Member 4)*

## Gate 2: Member 2 ↔ Member 4 Upload & Persistence Agreement
- [ ] Agree `S3_IMAGES_BUCKET` naming (`pawshield-images-<env>-<account_id>-<region>`) and key format (`reports/<report_id>/<hex>.<ext>`). *(M2, M4)*
- [ ] Agree presigned `PUT` expiry (`300s`, range `60–900s`) and required `Content-Type` header. *(M1, M2, M4)*
- [ ] Resolve **`R10` (WebP mismatch):** Backend/OpenAPI/Frontend restrict uploads to `image/jpeg` and `image/png` (matching Rekognition & `ai-service`). *(M1, M2, M3)*
- [ ] Resolve **`R11` (Size limit):** Confirm `MAX_IMAGE_SIZE_BYTES=10485760` (10 MiB) everywhere. *(M1, M2, M3, M4)*
- [ ] Confirm `POST /api/v1/reports/{id}/confirm-upload` uses `HeadObject` and is idempotent when S3 event finishes first. *(M2, M4)*
- [ ] Resolve **`D1` (Auth mode):** Select `jwt_hs256` (with SSM read / dynamic ref) vs `cognito` for `test`/`prod`; confirm `local_dev` is blocked in AWS. *(M2, M4)*
- [ ] Confirm DynamoDB tables & GSIs (`gsi_status_created_at`, `gsi_availability`) and whether `dynamodb:Scan` on `ReportsTable` can be removed. *(M2, M4)*

## Gate 3: Member 3 ↔ Member 4 Processing Lambda Agreement
- [ ] Confirm Python runtime (`python3.11`, `x86_64`) and minimal dependency list (`pydantic`, `pydantic-settings`, runtime `boto3`). *(M3, M4)*
- [ ] Confirm `aws/lambda/processing_entrypoint.py` adapter matches `ReportContext` fields and Member 2's `DynamoDBReportRepository` + `ProcessingResultService`. *(M2, M3, M4)*
- [ ] Resolve **`R1`** (`S3_IMAGES_BUCKET` vs `UPLOAD_BUCKET`) and **`R2`** (`OPENWEATHER_API_KEY` vs `WEATHER_API_KEY`, `WEATHER_PROVIDER=openweathermap|open_meteo`). *(M2, M3, M4)*
- [ ] Resolve **`R6`** (`needs_review` → `partial` mapping vs contract enum update). *(M2, M3)*
- [ ] Confirm Lambda timeout (`60s`), memory (`512 MB`), ephemeral storage (`512 MB`), retry count (`2`), DLQ (`ProcessingDLQ`), and `raise_on_retryable=True`. *(M3, M4)*
- [ ] Confirm S3 trigger prefix `reports/`, **no suffix drop**, and **no writes back to S3** (no recursive invocation). *(M3, M4)*
- [ ] Confirm weather API key exists in SSM Parameter Store (`/pawshield/<env>/openweather-api-key`) once account is ready — never in Git or plaintext env. *(M3, M4)*

## Gate 4: Environment Separation & Pre-Provisioning Validation
- [x] Keep simple 2-environment setup (`dev` | `prod` — matches `template.yaml`, no separate `test` stack for MVP). *(Confirmed)*
- [ ] Confirm exact `AllowedCorsOrigins` per environment (HTTPS only; no `*`; no `localhost` in `prod`). *(M1, M4)*
- [ ] Run `powershell -ExecutionPolicy Bypass -File aws/scripts/package_check.ps1` (all files & branches green). *(M4)*
- [ ] Run `py -m py_compile aws/lambda/processing_entrypoint.py aws/scripts/smoke_test.py`. *(M4)*
- [ ] Assemble `aws/build/processing/` per `aws/lambda/README.md` (no `frontend/`, tests, or `.env`). *(M4)*
- [ ] Run `sam validate --template-file aws/infrastructure/template.yaml --lint`. *(M4)*
- [ ] Review `sam deploy --no-execute-changeset` diff with team before executing first `dev` deploy. *(M4 + Team Lead)*

## Gate 5: Post-Provisioning Smoke Test & Verification *(After Deploy Only)*
- [ ] Run `python aws/scripts/smoke_test.py --base-url <ApiEndpoint> --image <sample.jpg>` (confirm `201` → `PUT 200` → `confirm-upload 200` → `open` → `heatmap 200`). *(M4)*
- [ ] Test duplicate S3 event safety (confirm idempotent skip; no regression of `claimed`/`open` state). *(M2, M3, M4)*
- [ ] Test unsupported upload (e.g., `.webp` or invalid file) transitions visibly to `failed` with `processing_error` (not stuck in `processing`). *(M3, M4)*
- [ ] Confirm CloudWatch Logs contain structured JSON with `report_id` and **zero** presigned URLs, query strings, or secrets. *(M4)*
- [ ] Confirm `ProcessingDLQ` depth is `0` and all 4 CloudWatch alarms are `OK`. *(M4)*
- [ ] Share `ApiEndpoint` with Member 1 (`VITE_API_BASE_URL`) and confirm live frontend CORS + upload flow. *(M1, M4)*

---

## Approval Sign-Off (Before Provisioning `dev`)

| Role | Owner | Status | Date |
|---|---|---|---|
| Frontend | Member 1 | Pending | — |
| Backend & Contracts | Member 2 | Pending | — |
| AI & Intelligence | Member 3 | Pending | — |
| AWS / DevOps | Member 4 | Pending | — |
| Budget / Account Owner | Team Lead | Pending | — |
