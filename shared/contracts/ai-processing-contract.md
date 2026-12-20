# PawShield – AI Processing Contract (Member 2 ↔ Member 3 ↔ Member 4)

> **Phase 0 Proposal** — Governs the handoff between private S3 uploads, AWS Lambda processing (Member 4), AI inference/scoring (Member 3), and report state persistence (Member 2). Requires sign-off from Members 2, 3, and 4 before Phase 5 integration.

## 1. Processing Trigger & Input Context
When the browser finishes uploading an image to the private S3 bucket, S3 emits an `ObjectCreated` event matching prefix `reports/`.

The Lambda entry point receives (or resolves from the S3 event record):
```json
{
  "report_id": "550e8400-e29b-41d4-a716-446655440000",
  "bucket": "pawshield-images-dev",
  "image_key": "reports/550e8400-e29b-41d4-a716-446655440000/image.jpg",
  "latitude": 26.7606,
  "longitude": 83.3732,
  "description": "Stray dog shivering"
}
```
- `report_id` is safely parsed from the S3 key pattern `reports/<report_id>/<filename>`.
- `latitude`, `longitude`, and `description` are read from DynamoDB (`pawshield-reports`) using `report_id` (not trusted from S3 metadata alone).
- Images must be read using IAM-authorized S3/Rekognition APIs—never assume public S3 URLs.

## 2. Expected Output Schema
Conforms strictly to [ai-result-schema.json](ai-result-schema.json):
```json
{
  "report_id": "550e8400-e29b-41d4-a716-446655440000",
  "animal_type": "dog",
  "rekognition_labels": [
    { "name": "Dog", "confidence": 98.5 }
  ],
  "weather": {
    "temperature_c": 5,
    "condition": "cold",
    "precipitation": 0
  },
  "vulnerability_score": 85,
  "risk_level": "critical",
  "processing_status": "completed",
  "score_factors": [
    { "factor": "temperature", "points": 40, "reason": "5°C outdoor exposure" }
  ],
  "error_message": null
}
```

## 3. Semantics: Success, Partial & Failure
| `processing_status` | Meaning | Resulting Report `status` | Required Behavior |
|---|---|---|---|
| `completed` | Rekognition & weather succeeded; score computed | `open` | Persist all analysis fields, clear `processing_error`, set `updated_at` (UTC ISO-8601). |
| `partial` | e.g., Weather API unavailable/rate-limited or no animal label met threshold | `open` *(team to confirm vs manual review)* | Never fabricate weather (`temperature_c: null`, `condition: "unknown"`). Persist `processing_error` explaining what degraded. |
| `failed` | Unrecoverable error (corrupt image, Rekognition failure, missing report) | `failed` | Persist `processing_error` and structured CloudWatch log. Report must NOT appear `open` or complete. |

## 4. State Persistence & Conditional Writes
Only reports currently in `status = "processing"` may be updated by the AI processing result:
```text
ConditionExpression: #status = :processing
```
- If the report is already `open`, `claimed`, `in_progress`, `rescued`, or `closed`, the update is treated as a safe **no-op** (idempotent skip) and logged as `processing_skipped_already_processed`.
- If the report does not exist yet in DynamoDB, log an error and route to DLQ/retry rather than creating a partial orphan record.

## 5. Out-of-Order & Duplicate S3 Events
- **Duplicate S3 `ObjectCreated`:** S3 notifications are at-least-once. Conditional write (`#status = :processing`) guarantees the second delivery cannot overwrite a claimed/completed report.
- **S3 event arrives BEFORE `POST /api/v1/reports/{id}/confirm-upload`:** Acceptable. The report record already exists with `status = "processing"` (created by `POST /api/v1/reports`). If processing finishes first and transitions the report to `open`, `confirm-upload` must be **idempotent** and return `200 OK` with the current persisted `status` instead of regressing it back to `processing`.
- **`confirm-upload` arrives BEFORE S3 event:** `confirm-upload` verifies the object via `HeadObject` and returns `200 OK` with `status = "processing"`. It does not fabricate analysis results.

## 6. Retries & Error Classification
- **Transient errors** (throttling, temporary network timeout): retry with backoff inside Lambda / SQS redrive.
- **Permanent errors** (invalid image format, invalid `report_id`, oversized object): do not retry indefinitely; mark `status = "failed"` with a sanitized `processing_error`.

## 7. Required Logging Events
Emit structured JSON logs with `report_id` and correlation ID (never log image bytes, presigned URLs, or secrets):
- `processing_started`
- `processing_succeeded`
- `processing_partial`
- `processing_failed`
- `processing_skipped_already_processed`
- `duration_ms`
