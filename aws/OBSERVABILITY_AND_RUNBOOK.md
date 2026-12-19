# PawShield – Observability, Failure Controls & Operational Runbook (Member 4)

> **Status:** Configured in [template.yaml](infrastructure/template.yaml) and [processing_entrypoint.py](lambda/processing_entrypoint.py). **NOT deployed.**

## 1. Structured Logging & Redaction Policy

- **Log groups & retention:**
  - `/aws/lambda/${ResourcePrefix}-backend-api-${Environment}` (`14d` dev / `30d` prod)
  - `/aws/lambda/${ResourcePrefix}-processing-${Environment}` (`14d` dev / `30d` prod)
  - `/aws/apigateway/${ResourcePrefix}-http-api-${Environment}` (`14d` dev / `30d` prod)
- **Verbosity:** `LOG_LEVEL=INFO` in `prod` (`DEBUG` allowed only in `dev`). API Gateway access logs emit compact JSON (`requestId`, `ip`, `method`, `path`, `status`, `latencyMs`) — no request/response bodies or headers.
- **Standard JSON fields:** `event`, `request_id`, `correlation_id`, `report_id`, `duration_ms`, `processed_count`, `error_code`.
- **STRICTLY EXCLUDED from all logs:** image bytes, presigned URLs/query strings, AWS credentials, `Authorization` headers, API keys/SSM secret values, volunteer contact details (`email`/`phone`), and exact volunteer home coordinates.

## 2. Async Retry, DLQ & Concurrency Design (S3 Event Source)

S3 `ObjectCreated:*` triggers Lambda **asynchronously** (not via an SQS/Kinesis event-source mapping). Therefore:
- **Configured mechanism:** `EventInvokeConfig` (`MaximumRetryAttempts: 2`, `MaximumEventAgeInSeconds: 300`, `DestinationConfig.OnFailure` → `ProcessingDLQ`).
- **No duplicate legacy `DeadLetterQueue`:** Removed intentionally so AWS sends **one** rich failure record (including request ID and error context) to `ProcessingDLQ` instead of duplicating messages across both `DeadLetterConfig` and `OnFailure`.
- **Idempotency:** Duplicate S3 deliveries are safe no-ops via DynamoDB conditional write (`#status = :processing`).
- **Concurrency cap:** Parameter `ProcessingReservedConcurrency` (default `0` = unset for low-quota accounts; recommend `5` in `prod` to cap Rekognition spend and protect OpenWeatherMap free-tier rate limits).

### Retryable vs Permanent Errors (M2 ↔ M3 ↔ M4 Agreement)
| Classification | Examples | Behavior |
|---|---|---|
| **Retryable** | Early S3 event before DynamoDB write, Rekognition throttling/5xx, weather timeout/429/5xx | Raises typed `RetryableProcessingError` → Lambda retries up to 2× → `ProcessingDLQ` if exhausted |
| **Permanent** | Malformed event, invalid S3 key, unsupported format (e.g., `.webp`), missing object, access denied | Persists explicit `status="failed"` + safe `processing_error` (no retry storm). Unparseable `report_id` returns safe no-op (`missing_report_id`) |

## 3. CloudWatch Alarms (7 Standard Alarms)

| Alarm | Metric | Threshold | Purpose |
|---|---|---|---|
| `BackendApiErrorsAlarm` | Lambda `Errors` (Sum) | `>= 1` / 5m | Detect API exceptions |
| `BackendApiThrottlesAlarm` | Lambda `Throttles` (Sum) | `>= 1` / 5m | Detect API throttling |
| `ProcessingErrorsAlarm` | Lambda `Errors` (Sum) | `>= 1` / 5m | Detect unhandled AI/shim errors |
| `ProcessingThrottlesAlarm` | Lambda `Throttles` (Sum) | `>= 1` / 5m | Detect concurrency/quota throttling |
| `ProcessingDurationAlarm` | Lambda `Duration` (Avg) | `>= 45000 ms` / 2×5m | Early warning before `60s` timeout |
| `ProcessingInvocationsSpikeAlarm` | Lambda `Invocations` (Sum) | `>= ProcessingInvocationSpikeThreshold` (`200`) / 5m | Runaway loop / cost-spike guardrail |
| `ProcessingDLQAlarm` | SQS `ApproximateNumberOfMessagesVisible` (Max) | `>= 1` / 1m | Catch any exhausted async failure |

*(SNS email notifications stay disabled unless `EnableSnsAlerts=true` per `D6`.)*

## 4. Inspecting Failed Invocations

### CloudWatch Logs Insights Query (Trace One Report)
```text
fields @timestamp, @message
| filter @message like "<REPORT_ID>"
| sort @timestamp desc
| limit 50
```

### CloudWatch Logs Insights Query (Recent Errors Only)
```text
fields @timestamp, @message
| filter @message like "ERROR" or @message like "failed"
| sort @timestamp desc
| limit 50
```

### Peek Dead-Letter Queue (Without Deleting)
```powershell
aws sqs receive-message --queue-url <ProcessingDLQUrl> --max-number-of-messages 5 --visibility-timeout 30 --region ap-south-1
```

## 5. Safely Replaying / Reprocessing a Report

1. Confirm root cause is fixed (e.g., weather outage resolved, IAM/SSM key corrected).
2. Check current DynamoDB status for `<REPORT_ID>`.
   - **Never** replay over `claimed`, `in_progress`, `rescued`, or `closed` reports (conditional write blocks overwriting anyway).
   - If status is `failed`, an admin transitions it back to `processing` via `PATCH /api/v1/reports/{id}/status` (or approved admin recovery step).
3. Replay the exact S3 event payload from the DLQ message (`requestPayload`):
   ```powershell
   aws lambda invoke --function-name pawshield-processing-dev --cli-binary-format raw-in-base64-out --payload file://dlq-event.json out.json --region ap-south-1
   ```
4. Verify report transitioned to `open` (or explicit `partial`), inspect CloudWatch log (`duration_ms`, zero secrets), and only **then** delete the resolved message from `ProcessingDLQ`.

## 6. Common Failure Causes & Recovery

| Symptom / Alarm | Likely Cause | Recovery |
|---|---|---|
| Report stuck in `processing` | Browser presigned `PUT` failed, wrong `Content-Type`, or S3 notification misconfigured | Check `confirm-upload` status & S3 object existence; verify `reports/` prefix trigger |
| Report immediately `failed` (`UnsupportedImageError`) | User uploaded `.webp` or invalid extension (`R10`) | Confirm `ALLOWED_IMAGE_CONTENT_TYPES=image/jpeg,image/png` in backend & UI |
| `ProcessingDLQAlarm` firing (`report_not_found`) | Early S3 event raced ahead of DynamoDB write or orphan upload | Confirm DynamoDB item exists; replay event if item is `processing` |
| `weather_provider_fallback` / `partial` results | OpenWeatherMap 429/timeout or invalid SSM key | Verify `/pawshield/<env>/openweather-api-key`, check Open-Meteo fallback, rotate key if invalid |
| `ProcessingErrorsAlarm` (`AccessDenied`) | Wrong `ResourcePrefix`, missing SSM param, or IAM mismatch | Check `template.yaml` LogGroup/SSM ARN matches exact parameter name & prefix |
| `ProcessingDurationAlarm` | Slow external weather timeouts or cold-start spike | Check `WEATHER_TIMEOUT_SECONDS` (5s), memory (`512 MB`), and weather cache hit rate |
| `ProcessingInvocationsSpikeAlarm` | Accidental upload loop or abusive traffic | Lower `ProcessingReservedConcurrency` temporarily and inspect API Gateway access logs |
