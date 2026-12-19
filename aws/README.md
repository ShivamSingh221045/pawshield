# PawShield – AWS Infrastructure & Deployment (Member 4)

> **Status:** Phase 1 IaC scaffold prepared (`aws/`). **NOT deployed.** No AWS account, credentials, `aws` CLI, or `sam` CLI are configured in this workspace.
> See [ADR-001](ADR-001-aws-mvp-architecture.md), [S3_CONFIGURATION.md](S3_CONFIGURATION.md), [S3_LAMBDA_INTEGRATION.md](S3_LAMBDA_INTEGRATION.md), [IAM_AND_SECRETS.md](IAM_AND_SECRETS.md), [OBSERVABILITY_AND_RUNBOOK.md](OBSERVABILITY_AND_RUNBOOK.md), [DEV_AND_DEPLOY_WORKFLOW.md](DEV_AND_DEPLOY_WORKFLOW.md), and [INTEGRATION_CHECKLIST.md](INTEGRATION_CHECKLIST.md) for the formal audit, S3 upload contract, S3-to-Lambda trigger design, IAM/secret controls, operational runbook, repeatable workflow, and pre-provisioning approval gates.

## 0. IaC Tool Selection (Already Selected in Phase 0)

This repository already standardizes on **AWS SAM** (`docs/ARCHITECTURE.md`, `docs/INTEGRATION_GUIDE.md`, `aws/infrastructure/template.yaml`). Brief comparison for record:

| Tool | Fit for PawShield MVP | Reason |
|---|---|---|
| **AWS SAM (Selected)** | **Best** | Native Lambda + HTTP API + S3 `ObjectCreated` wiring, minimal YAML, zero bootstrap stack cost, already documented in repo |
| AWS CDK | Moderate | Strong typing, but adds Node/TS synth toolchain + CDK bootstrap bucket/roles overhead for a 4-person hackathon |
| Terraform | Moderate | Great multi-cloud state control, but requires remote state bucket + lock table setup and extra Lambda packaging boilerplate |

## 1. Frozen Integration Contracts (Before First Deploy)

| Area | Frozen Value / Convention | Notes |
|---|---|---|
| **AWS Region** | `ap-south-1` (CLI `--region`, `AWS::Region`) | Confirmed simple MVP default (`D8`) |
| **Environments** | `dev`, `prod` | Strictly separate stacks; **do not deploy `prod` in Phase 1** |
| **Resource Naming** | `${ResourcePrefix}-<resource>-<env>` (S3 adds `-${AWS::AccountId}-${AWS::Region}` or `ImagesBucketName` override) | Parameterized; zero hardcoded account IDs |
| **Resource Tags** | `Project`, `Environment`, `Owner`, `ManagedBy` (+ `Component` where supported) | Applied across Functions, S3, DynamoDB, SQS, IAM roles, optional SNS |
| **S3 Bucket & Key Format** | Private bucket; `reports/<report_id>/<filename>` | Matches Member 2 `S3ObjectStorageService` & Member 3 `parse_image_key` |
| **Presigned Upload** | `PUT`, TTL `300s` (range `60–900`), `Content-Type` header required | Never logged or persisted in DynamoDB |
| **Upload MIME & Size** | `image/jpeg`, `image/png`; max `10485760` bytes (10 MiB) | **Mismatch flagged (`R10`):** see Section 3 below |
| **S3 Event Trigger** | `s3:ObjectCreated:*`, prefix `reports/` | **No recursive trigger** (`ai-service` never writes to S3); no silent suffix drop |
| **Python Runtime** | `python3.11`, `x86_64`, `512 MB` ephemeral storage | Matches `ai-service/pyproject.toml` (`>=3.11`) |
| **Backend Lambda** | `app.main.handler` (`512 MB`, `15s` timeout) | FastAPI + Mangum behind API Gateway HTTP API (`$default`) |
| **Processing Lambda** | `processing_entrypoint.lambda_handler` (`512 MB`, `60s` timeout) | Thin wiring shim only → Member 3 `create_handler` + Member 2 repo/service |
| **Retry & DLQ** | `MaximumRetryAttempts=2`, `MaximumEventAgeInSeconds=300`, SQS DLQ (`14d`) | Idempotency enforced by conditional `#status = :processing` update |
| **CORS** | Explicit `AllowedCorsOrigins` list (no `*` in dev/prod; no `localhost` in prod) | S3 allows `PUT` + `Content-Type`; API allows `GET,POST,PATCH,OPTIONS` |

## 2. Architecture & Resource Inventory ([template.yaml](infrastructure/template.yaml))

- **S3:** `ImagesBucket` (Block Public Access ALL enabled, `BucketOwnerEnforced`, SSE-S3 `AES256`, HTTPS-only bucket policy, restrictive `PUT` CORS, abort incomplete multipart uploads after 1 day, `ObjectCreated:*` trigger on `reports/`).
- **DynamoDB (`PAY_PER_REQUEST`, SSE enabled, PITR enabled in `prod`):**
  - `ReportsTable`: PK `report_id` (S); GSI `gsi_status_created_at` (PK `status` S, SK `created_at` S, `ALL`).
  - `VolunteersTable`: PK `volunteer_id` (S); GSI `gsi_availability` (PK `availability` S, SK `updated_at` S, `ALL`).
- **API Gateway HTTP API:** `PawShieldHttpApi` (`$default` stage, throttling 25 RPS / 50 burst, structured JSON access logs, HTTPS only).
- **Compute:** `BackendApiFunction` and `ProcessingFunction` + `ProcessingDLQ` (SQS with SSE).
- **Observability:** Explicit CloudWatch Log Groups (`14d` dev / `30d` prod) + 4 CloudWatch Alarms (`BackendApiErrorsAlarm`, `ProcessingErrorsAlarm`, `ProcessingDLQAlarm`, `ProcessingThrottlesAlarm`).
- **Optional SNS (`EnableSnsAlerts=false` default):** `AlertsTopic` + optional email subscription (`D6`).

## 3. Contract Mismatches Discovered During Member 4 Inspection

| ID | Issue | Impact | Mitigation / Action Required |
|---|---|---|---|
| **R10 (NEW)** | Backend/OpenAPI accept `image/webp`, while `ai-service` & Rekognition `DetectLabels` support **JPEG and PNG only** | WebP uploads pass `confirm-upload` then fail in Lambda | SAM overrides `ALLOWED_IMAGE_CONTENT_TYPES=image/jpeg,image/png`; **do not** exclude suffixes in S3 notification so WebP fails visibly instead of hanging in `processing`. Member 2/1 to align contract & UI picker. |
| **R11 (NEW)** | `ai-service` defaults `MAX_IMAGE_SIZE_BYTES=5 MiB`; Backend/OpenAPI allow `10 MiB` | 6–10 MiB images rejected by AI event parser | SAM injects `MAX_IMAGE_SIZE_BYTES=10485760` into both Lambdas (within Rekognition S3's 15 MiB limit). |
| **R1** | Backend uses `S3_IMAGES_BUCKET`; `ai-service` uses `UPLOAD_BUCKET` | Processing Lambda fails config validation if missing | SAM sets both + shim aliases `S3_IMAGES_BUCKET` → `UPLOAD_BUCKET`. |
| **R2** | `ai-service` rejects `WEATHER_PROVIDER=mock` in `core/config.py` and reads `WEATHER_API_KEY` | Invalid enum crash if `mock` passed to AWS | SAM allows only `openweathermap \| open_meteo`, defaults fallback to `open_meteo`, and shim reads SSM SecureString via `WEATHER_API_KEY_PARAMETER_NAME`. |
| **R7** | Member 3 `handlers.processing_handler.lambda_handler` uses `_UnconfiguredBoundary` by default | Fails immediately if invoked directly | Wired through `aws/lambda/processing_entrypoint.py` delegating to Member 3 `create_handler(...)` + Member 2 `DynamoDBReportRepository` & `ProcessingResultService`. |

## 4. Least-Privilege IAM Matrix

| Role | Service / Resource | Allowed Actions | Rationale |
|---|---|---|---|
| `BackendApiRole` | CloudWatch Logs (own log group) | `logs:CreateLogStream`, `logs:PutLogEvents` | Structured logging |
| `BackendApiRole` | `ReportsTable` + `gsi_status_created_at` | `GetItem`, `PutItem`, `UpdateItem`, `Query`, `Scan` | Metadata CRUD, conditional claim, list (`Scan` noted for unfiltered list) |
| `BackendApiRole` | `VolunteersTable` + `gsi_availability` | `GetItem`, `PutItem`, `Query` | Profile upsert & nearby matching |
| `BackendApiRole` | `ImagesBucket/reports/*` | `s3:PutObject`, `s3:GetObject` | Presigned PUT signing, `HeadObject` verification, optional presigned GET |
| `BackendApiRole` | SSM JWT param *(conditional)* | `ssm:GetParameter` | Only when `JwtSecretParameterName` is set |
| `ProcessingRole` | CloudWatch Logs (own log group) | `logs:CreateLogStream`, `logs:PutLogEvents` | Structured logging |
| `ProcessingRole` | `ImagesBucket/reports/*` | `s3:GetObject` | Read image bytes for analysis (no write/delete/list) |
| `ProcessingRole` | Rekognition (`*`) | `rekognition:DetectLabels` | `DetectLabels` does not support resource-level ARNs in IAM |
| `ProcessingRole` | `ReportsTable` (table only) | `dynamodb:GetItem`, `dynamodb:UpdateItem` | Lookup + conditional `#status = :processing` write (no `PutItem`/`DeleteItem`/`Scan`) |
| `ProcessingRole` | `ProcessingDLQ` | `sqs:SendMessage` | Async failure destination |
| `ProcessingRole` | SSM Weather key param *(conditional)* | `ssm:GetParameter` | Only when `WeatherApiKeyParameterName` is set |

## 5. Security Checklist
- [x] Zero hardcoded credentials, secrets, API keys, account IDs, or real ARNs
- [x] Private S3 bucket; Block Public Access enabled; `BucketOwnerEnforced`
- [x] HTTPS-only S3 bucket policy + API Gateway HTTPS endpoint
- [x] SSE encryption on S3 (`AES256`), DynamoDB, SQS DLQ, and SNS (when enabled)
- [x] Restrictive CORS (explicit origin list; `PUT` + `Content-Type` only on S3)
- [x] Least-privilege IAM roles per Lambda; no `local_dev` auth mode in AWS
- [x] Smoke test and shim never log presigned URLs, query strings, or secrets

## 6. Estimated Hackathon Costs & Risks
- **Expected dev/demo cost:** Low (mostly within AWS Free Tier for small demo traffic):
  - DynamoDB `PAY_PER_REQUEST`, API Gateway HTTP API, Lambda, S3, SQS, CloudWatch Logs (`14d` retention): pennies/\$0 under free tier.
  - **Main variable cost:** Amazon Rekognition `DetectLabels` (first 1,000 images/mo free tier for 12 months on eligible accounts; ~\$0.001/image afterward).
  - **External cost:** OpenWeatherMap API free tier (rate-limited; mitigated by `600s` cache + `open_meteo` fallback).
- **Risks:**
  - **No `sam validate` / `sam build` executed yet** (AWS & SAM CLIs missing in this workspace).
  - **Unmerged branches:** `backend/` and `ai-service/` must be merged before assembling Lambda bundles.
  - **SSM/Auth:** `JWT_SECRET_PARAMETER_NAME` needs backend cold-start SSM read or CloudFormation dynamic reference once `D1` is implemented (`AUTH_MODE=jwt_hs256`).
  - **Cold start / package size:** Keep dependencies minimal (no PyTorch/TensorFlow) so Lambda stays fast and small.

## 7. CloudFormation Outputs (Member 2 & Member 3 Handoff)

| Consumer | Output Key | Purpose |
|---|---|---|
| Frontend / Shared | `ApiEndpoint`, `AwsRegion` | `VITE_API_BASE_URL` and deployed region |
| Member 2 (`backend/`) | `ImagesBucketName`, `ReportsTableName`, `VolunteersTableName`, `ReportsStatusIndexName`, `VolunteersAvailabilityIndexName`, `PresignedUrlTtlSeconds`, `MaxImageSizeBytes`, `BackendApiFunctionName` | Runtime env vars and upload constraints |
| Member 3 (`ai-service/`) | `ProcessingFunctionName`, `ProcessingRuntime`, `ProcessingHandler`, `ProcessingUploadPrefix`, `ProcessingTimeoutSeconds`, `ProcessingMemoryMb`, `ProcessingDLQUrl` | Lambda runtime/handler/config alignment |

## 8. Bootstrap / Setup Runbook (Do NOT Run Until Approved)

1. Merge approved feature PRs into `develop` (not merged yet).
2. Confirm AWS account, IAM deployer role permissions, and monthly **AWS Budgets** alert (no free-usage assumption).
3. Install `aws` CLI v2 + `sam` CLI (and optionally `cfn-lint`).
4. Copy `aws/.env.example` → `aws/.env` (gitignored) only if using local metadata placeholders; store real secrets exclusively in SSM `SecureString`:
   - `aws ssm put-parameter --name /pawshield/dev/openweather-api-key --type SecureString --value "<KEY>" --region ap-south-1`
5. Run read-only preflight check:
   - `powershell -ExecutionPolicy Bypass -File aws/scripts/package_check.ps1 -ParamFile aws/infrastructure/parameters/dev.json.example`
6. Assemble `aws/build/processing/` per [aws/lambda/README.md](lambda/README.md).
7. Validate template: `sam validate --template-file aws/infrastructure/template.yaml --lint`.
8. Build & deploy **`dev` only** (review changeset before applying):
   - `sam build --template-file aws/infrastructure/template.yaml`
   - Copy `aws/infrastructure/samconfig.toml.example` → `samconfig.toml` (gitignored), replace `AllowedCorsOrigins` with real HTTPS dev origin(s), run `sam deploy --config-env dev --no-execute-changeset`, review diff, then apply.
9. Run smoke test: `python aws/scripts/smoke_test.py --base-url <ApiEndpoint> --image <sample.jpg>`.
10. Verify CloudWatch Logs (zero presigned URLs/secrets), DynamoDB report transition (`processing` → `open`), and zero messages in `ProcessingDLQ`.

## 9. Safe Teardown / Destroy Procedure & Safeguards

- **Production safeguard:** `prod` sets `DeletionPolicy: Retain` on `ImagesBucket`, `ReportsTable`, and `VolunteersTable` (plus `UpdateReplacePolicy: Retain` and PITR). **Never** delete `prod` during dev testing or without written team-lead approval and verified backups.
- **Safe `dev` teardown steps:**
  1. Double-check target identity and region first: `aws sts get-caller-identity` and confirm stack name is `pawshield-dev` (**not** `pawshield-prod`).
  2. Export/confirm no needed demo data remains in `pawshield-reports-dev` / `pawshield-volunteers-dev`.
  3. Empty the `dev` S3 bucket (CloudFormation cannot delete a non-empty bucket):
     - `aws s3 rm s3://<ImagesBucketName> --recursive` *(verify `<ImagesBucketName>` ends with `-dev-...`!)*
  4. Delete stack:
     - `sam delete --stack-name pawshield-dev --region ap-south-1`
  5. Remove SSM test secrets if no longer needed:
     - `aws ssm delete-parameter --name /pawshield/dev/openweather-api-key --region ap-south-1`
  6. Verify in AWS Console / CLI that stack, bucket, tables, log groups, and DLQ are deleted and no stray Rekognition/Lambda invocations continue.
