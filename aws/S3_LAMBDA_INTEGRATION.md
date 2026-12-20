# PawShield – S3 `ObjectCreated` → Lambda Integration Specification (Member 4 ↔ Member 3)

> **Status:** Configured in [template.yaml](infrastructure/template.yaml) and wired via [processing_entrypoint.py](lambda/processing_entrypoint.py). **NOT deployed.** Live AWS verification is pending.

## 1. Verified Member 3 Handler Contract (`origin/feature/ai-engine`)

| Item | Verified Value | Source |
|---|---|---|
| **Direct Member 3 callable** | `handlers.processing_handler.lambda_handler` | Uses `_UnconfiguredBoundary` by default (fails explicitly until wired) |
| **DI factory invoked by shim** | `handlers.processing_handler.create_handler(...)` | Receives `config`, `image_analyzer`, `weather_provider`, `report_lookup`, `persistence`, `raise_on_retryable=True` |
| **AWS Lambda entrypoint** | `processing_entrypoint.lambda_handler` | Thin Member 4 shim (`aws/lambda/processing_entrypoint.py`); zero business/scoring logic |
| **Python runtime** | `python3.11`, `x86_64` | Matches `ai-service/pyproject.toml` (`requires-python = ">=3.11"`) |
| **Minimal runtime deps** | `pydantic>=2.7,<3.0`, `pydantic-settings>=2.2.0`, runtime `boto3` | No ML frameworks (PyTorch/TensorFlow) |

## 2. S3 Trigger & Recursive-Invocation Prevention

- **Trigger:** `s3:ObjectCreated:*` on `ImagesBucket`
- **Prefix filter:** `reports/`
- **Suffix filter:** Intentionally omitted for MVP so unsupported extensions (e.g., `.webp`) still invoke processing and explicitly transition to `status="failed"` rather than hanging silently in `processing`.
- **Invoke permission:** `ProcessingInvokePermission` restricts `Principal: s3.amazonaws.com`, `SourceAccount: !Ref 'AWS::AccountId'`, and `SourceArn` strictly to `ImagesBucket`.
- **Read-only S3 IAM:** `ProcessingRole` grants `s3:GetObject` on `<ImagesBucket>/reports/*` **only** (no `PutObject`, `DeleteObject`, or `ListBucket`).
- **No recursive trigger:** `ai-service` writes analysis results solely to DynamoDB via Member 2's boundary — never back to S3. Future derived S3 artifacts must use a separate bucket or non-`reports/` prefix.

## 3. Compute Sizing, Environment & Secret Handling

| Setting | Conservative MVP Value | Parameterized In `template.yaml` | Rationale |
|---|---|---|---|
| **Memory** | `512 MB` | `ProcessingLambdaMemoryMb` | Covers Python + Pydantic + Boto3 + Rekognition response parsing |
| **Timeout** | `60 s` | `ProcessingLambdaTimeoutSeconds` | Covers Rekognition + bounded weather retries (`5s × 3`) + Open-Meteo fallback |
| **Ephemeral `/tmp`** | `512 MB` | `LambdaEphemeralStorageMb` | Images read via S3 reference in Rekognition (not downloaded to `/tmp`) |
| **Secrets** | SSM `SecureString` (`WEATHER_API_KEY_PARAMETER_NAME`) | `WeatherApiKeyParameterName` | Fetched lazily on cold start; never logged or committed |

Approved environment variables passed to `ProcessingFunction`:
- `APP_ENV`, `LOG_LEVEL`, `REPORTS_TABLE_NAME`, `REPORTS_STATUS_INDEX_NAME`
- `S3_IMAGES_BUCKET` + `UPLOAD_BUCKET` (transition alias `R1`), `UPLOAD_PREFIX=reports/`, `MAX_IMAGE_SIZE_BYTES=10485760`
- `REKOGNITION_MAX_LABELS=15`, `REKOGNITION_MIN_CONFIDENCE=50.0`, `ANIMAL_CONFIDENCE_THRESHOLD=70.0`
- `WEATHER_PROVIDER`, `WEATHER_FALLBACK_PROVIDER`, `WEATHER_API_KEY_PARAMETER_NAME`, `WEATHER_TIMEOUT_SECONDS`, `WEATHER_MAX_RETRIES`, `WEATHER_CACHE_TTL_SECONDS`
- `SCORING_MISSING_DATA_POLICY=require_weather_for_score`, `CARE_GAP_RADIUS_KM=2.0`, `CARE_GAP_MIN_CLUSTER_SIZE=1`

## 4. Duplicate Events, Idempotency, Retries & Failure Handling

- **Idempotency key:** `report_id` (UUID parsed from `reports/<report_id>/<filename>`) + DynamoDB conditional write (`#status = :processing`).
- **Duplicate S3 `ObjectCreated`:** Treated as safe no-op (`processing_skipped_already_processed` → `PersistResult(persisted=False, idempotent_skip=True)`); never overwrites `open`, `claimed`, `in_progress`, `rescued`, or `closed` reports.
- **Early S3 event / transient failure** (missing report metadata, Rekognition throttling/5xx, weather timeout/429/5xx): `raise_on_retryable=True` propagates error → Lambda async retry (`MaximumRetryAttempts=2`, `MaximumEventAgeInSeconds=300`) → SQS `ProcessingDLQ` (`14d`, SSE) + `ProcessingDLQAlarm`.
- **Permanent failure** (malformed event, invalid key, path traversal, unsupported format, missing S3 object): persisted explicitly as `status="failed"` with `processing_error`. If `outcome.report_id` is `None` (unparseable key), shim returns `PersistResult(persisted=False, reason="missing_report_id")` without crashing.

## 5. Verification Status & Deployment Evidence

| Check Type | Environment | Status | Evidence / Notes |
|---|---|---|---|
| **Static IAM/S3/Trigger Assertions** | Local workspace | **PASS** | `template.yaml` offline checks (see session log) |
| **Mocked Wiring Unit Tests** | Local workspace | **WRITTEN — NOT EXECUTED** | [test_processing_wiring.py](scripts/test_processing_wiring.py) (`python.exe`/`py.exe` blocked in sandbox; run locally when Python is accessible) |
| **SAM Template Lint (`sam validate --lint`)** | Local | **NOT EXECUTED** | `sam` CLI not installed in workspace |
| **Deployed Cloud Version / ARN** | AWS `dev` | **NONE (NOT DEPLOYED)** | No stack, Lambda version, or S3 bucket exists yet |
| **Authorized Cloud Smoke Test** | AWS `dev` | **PENDING** | Upload safe sample JPEG → verify `processing` → `open`, CloudWatch log, duplicate-event skip, DLQ depth `0` |
