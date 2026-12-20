# PawShield – Phase 7 Structured Integration Session Report (M1 ↔ M2 ↔ M3 ↔ M4)

> **HONEST EXECUTION STATUS:** **BLOCKED / NOT EXECUTED LIVE.**
> Zero live AWS resources exist, zero live S3 uploads or Rekognition calls occurred, and **no mocked result is represented as live AWS inference**.

- **Branch:** `feature/aws-infrastructure` (`HEAD` at `497ab95`)
- **Snapshot Date:** 2026-12-20
- **Live AWS Deployment Status:** **NONE — NOT DEPLOYED**

---

## 1. Current Blockers Preventing Live Session

| Blocker | Observed State | Required Action |
|---|---|---|
| **Unmerged component branches** | `backend/app/main.py` = missing, `ai-service/handlers/processing_handler.py` = missing, `frontend/package.json` = missing on `feature/aws-infrastructure` | Merge approved PRs (`feature/backend`, `feature/ai-engine`, `frontend-development`) into `develop` (or an integration branch) |
| **Missing AWS/SAM CLIs** | `aws` CLI, `sam` CLI, `cfn-lint` not installed in workspace | Install `aws` CLI v2 + `sam` CLI on deployer machine |
| **No deployed AWS stack** | No `pawshield-dev` stack, S3 bucket, DynamoDB tables, Lambdas, or API Gateway URL | Confirm AWS account, IAM SSO permissions, budget alert, and deploy `dev` stack |
| **Sandbox Python restriction** | `python.exe` / `py.exe` inaccessible in this sandbox | Run `python -m unittest aws/scripts/test_processing_wiring.py -v` on local machine |
| **Open cross-branch items** | `R10` (WebP vs JPEG/PNG), `R11` (`5 MiB` vs `10 MiB`), `D1` (`AUTH_MODE`) | Confirm before live UI + cloud smoke run |

---

## 2. Live End-to-End Integration Matrix (Items 1–7)

Execute in order once `pawshield-dev` is deployed and branches are merged.

| # | Step | Owner(s) | Exact Verification Method | Expected Result | Status |
|---|---|---|---|---|---|
| 1 | Frontend uploads sample JPEG via presigned URL | M1, M2 | Open frontend → submit report → capture network status (`POST /api/v1/reports` → `PUT <upload_url>` → `confirm-upload`) | `201` (with `report_id`, `image_key`, `expires_in_seconds=300`), `PUT 200`, `confirm-upload 200` | **NOT RUN** |
| 2 | Confirm private bucket & prefix | M4, M2 | `aws s3 ls s3://<ImagesBucketName>/reports/<report_id>/` + `python aws/scripts/verify_s3_security.py --bucket <ImagesBucketName> --region ap-south-1` | Object present under `reports/{report_id}/{uuid4_hex}.jpg`; unauthenticated HTTPS GET → `403` | **NOT RUN** |
| 3 | Confirm intended S3 event invokes Lambda | M4 | CloudWatch log stream for `pawshield-processing-dev` | Single invocation triggered by `ObjectCreated:Put` on `reports/` (no recursive re-invoke) | **NOT RUN** |
| 4 | Confirm Lambda imports M3 handler & passes event | M4, M3 | Check structured log `processing_entrypoint_completed` + M3 `processing_started` | `processing_entrypoint.lambda_handler` passes unmodified S3 event to `create_handler(...)` | **NOT RUN** |
| 5 | Confirm M3 resolves report & persists schema-valid result | M3, M2 | `GET /api/v1/reports/<report_id>` + DynamoDB `get-item` | Valid `animal_type`, `rekognition_labels`, `weather`, `vulnerability_score`, `risk_level`, `updated_at` | **NOT RUN** |
| 6 | Confirm lifecycle & duplicate-event idempotency | M2, M3, M4 | Re-invoke `pawshield-processing-dev` with identical S3 event JSON after report is `open`/`claimed` | Log shows `processing_skipped_already_processed`; status does **not** regress | **NOT RUN** |
| 7 | Confirm API response & UI display | M2, M1 | Open report detail & map in frontend | UI accurately renders risk level, probabilistic label note, weather/fallback, and processing state | **NOT RUN** |

---

## 3. Required Failure-Case Test Matrix (Item 8)

| Failure Case | How to Trigger Safely | Expected Outcome | Status |
|---|---|---|---|
| **Invalid object key** | Invoke `ProcessingFunction` with `key: "reports/../../etc/passwd.jpg"` | Permanent failure; returns `missing_report_id` / `invalid_image_key`; no crash/retry loop | **NOT RUN** *(covered in unit test `test_persistence_missing_report_id_returns_no_op`)* |
| **Unsupported file (`.webp` / `.txt`)** | Upload `.webp` or invoke event with `test.webp` | S3 `reports/` triggers Lambda → `UnsupportedImageError` → report transitions visibly to `status="failed"` + `processing_error` (never stuck in `processing`) | **NOT RUN** |
| **Missing report metadata** | Invoke with valid key whose UUID is absent in DynamoDB | `RetryableProcessingError` (early S3 race) → async retry ×2 → `ProcessingDLQ` + `ProcessingDLQAlarm` | **NOT RUN** |
| **Rekognition denial / throttle** | Simulate `AccessDeniedException` or `ThrottlingException` (mock locally first, never loosen IAM in `prod`) | Throttle retries ×2 → DLQ; denial fails visibly with safe `error_code` (no leaked secrets) | **NOT RUN** |
| **Weather timeout** | Point `WEATHER_BASE_URL` at unreachable timeout endpoint in local/dev test | Bounded retries (`5s × 2`) → Open-Meteo fallback if enabled, else explicit `partial` (`weather.condition="unknown"`, score withheld — **never fabricated**) | **NOT RUN** |
| **Lambda timeout** | Simulate delay > `ProcessingLambdaTimeoutSeconds` in `dev` | `ProcessingDurationAlarm` / `ProcessingErrorsAlarm` triggers → async retry ×2 → `ProcessingDLQ` | **NOT RUN** |
| **Duplicate S3 event** | Invoke twice with `aws/samples/sample_s3_event.json` | Conditional write `#status = :processing` skips second delivery safely (`idempotent_skip=True`) | **NOT RUN** *(covered in unit test `test_duplicate_event_returns_idempotent_skip`)* |

---

## 4. Logs, Alarms & Safe Retry / Reprocess Verification (Item 9)

- [ ] Inspect CloudWatch log group `/aws/lambda/pawshield-processing-dev` — confirm JSON fields (`event`, `request_id`, `duration_ms`, `report_id`, `error_code`) and **zero** presigned URLs, secrets, contact info, or exact volunteer coordinates.
- [ ] Confirm all 7 CloudWatch alarms exist (`BackendApiErrorsAlarm`, `BackendApiThrottlesAlarm`, `ProcessingErrorsAlarm`, `ProcessingThrottlesAlarm`, `ProcessingDurationAlarm`, `ProcessingInvocationsSpikeAlarm`, `ProcessingDLQAlarm`).
- [ ] Demonstrate safe replay following [OBSERVABILITY_AND_RUNBOOK.md](OBSERVABILITY_AND_RUNBOOK.md) §5: peek DLQ → verify report is `processing` or admin-reset `failed → processing` → replay `requestPayload` → verify `open` → delete DLQ message only after verification.

---

## 5. Actual AWS Resources & Deployment Evidence (Item 10)

| Item | Recorded Value |
|---|---|
| AWS Account / Region | **NONE (Not deployed)** |
| Stack Name / Version | **NONE** |
| Deployment Timestamp (UTC) | **NONE** |
| `ApiEndpoint` | **NONE** |
| `ImagesBucketName` | **NONE** |
| `ReportsTableName` / `VolunteersTableName` | **NONE** |
| `BackendApiFunctionName` / Version | **NONE** |
| `ProcessingFunctionName` / Version | **NONE** |
| `ProcessingDLQUrl` | **NONE** |
| Local Verification Executed | `aws/scripts/package_check.ps1` (see chat output); offline `template.yaml` S3/IAM/DLQ/alarm assertions |

---

## 6. Fallback Mocked Demo Path *(Explicitly NOT Live AWS Inference)* (Items 11–12)

If AWS account permissions, billing approval, or quotas block the live flow during the hackathon demo, run the **clearly labeled MOCKED fallback path**:

1. **Backend (`backend/`):** Run locally with `USE_MOCK_AWS=true`, `APP_ENV=local`, `AUTH_MODE=local_dev` (`uvicorn app.main:app --port 8000`).
2. **AI Processing (`ai-service/`):** Run offline with mocked Rekognition + `WEATHER_PROVIDER=mock` (or real Open-Meteo if network allowed) using `aws/samples/sample_s3_event.json` and `InMemoryReportLookup` / `InMemoryPersistencePort`.
3. **Frontend (`frontend/`):** Set `VITE_USE_MOCK_API=true` (or point `VITE_API_BASE_URL` at local FastAPI) and **display a visible "DEMO / MOCKED DATA — NOT LIVE AWS INFERENCE" banner** during the presentation.

> **Disclosure Rule:** Never label mocked Rekognition labels, synthetic weather values, or in-memory persistence as live AWS inference or live DynamoDB/S3 integration.
