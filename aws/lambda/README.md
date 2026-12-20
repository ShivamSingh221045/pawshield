# PawShield Lambda Packaging Guide (Member 4)

## Functions & Exact Import Paths

| Function | Runtime | Handler Import Path | Source Owner |
|---|---|---|---|
| `BackendApiFunction` | `python3.11` (`x86_64`) | `app.main.handler` | Member 2 (`backend/`) |
| `ProcessingFunction` | `python3.11` (`x86_64`) | `processing_entrypoint.lambda_handler` (delegates to Member 3's `handlers.processing_handler.create_handler` + Member 2's `DynamoDBReportRepository` & `ProcessingResultService`) | Member 4 thin shim + Member 3 + Member 2 |

## Processing Lambda Bundle Assembly (`aws/build/processing/`)

Do **not** bundle `frontend/`, `.git/`, tests, or `.env` files. After merging `origin/feature/backend` and `origin/feature/ai-engine` into `develop`, assemble `aws/build/processing/` with:

1. `aws/lambda/processing_entrypoint.py` → `aws/build/processing/processing_entrypoint.py`
2. `ai-service/{core,handlers,inference,preprocessing,schemas,vulnerability,weather,care_gap,matching}/` → `aws/build/processing/`
3. `backend/app/` → `aws/build/processing/app/`
4. Runtime dependencies installed for Linux `x86_64` Python 3.11 (`pydantic>=2.7,<3.0`, `pydantic-settings>=2.2.0`; `boto3` is provided by the Lambda Python 3.11 runtime, or pin if a newer botocore feature is needed).

> **Important (Pending Branch Merge):** `backend/` and `ai-service/` are not yet merged onto `feature/aws-infrastructure`, so `aws/build/processing/` is intentionally not committed or built yet.

## Contract Alignment Note Before First Deploy

Confirm two items between Member 2 and Member 3 before assembling `processing_entrypoint.py`:
1. `ReportContext` fields in `ai-service/schemas/inputs.py` match `_BackendReportLookupAdapter.get_report(...)` (`report_id`, `image_key`, `latitude`, `longitude`, `description`, `status`, `animal_type`).
2. `processing_status="needs_review"` (if ever emitted by Member 3) is mapped to `"partial"` per `docs/OPEN_DECISIONS.md` (`R6`) so Member 2's `AIProcessingResult` validation succeeds.
3. `ALLOWED_IMAGE_CONTENT_TYPES` in AWS is overridden to `image/jpeg,image/png` until WebP handling is aligned (`R10`).
