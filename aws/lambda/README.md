# PawShield Lambda Packaging Guide (Member 4)

## Functions & Exact Import Paths

| Function | Runtime | Handler Import Path | `CodeUri` | Source Owner |
|---|---|---|---|---|
| `BackendApiFunction` | `python3.11` (`x86_64`) | `app.main.handler` | `../build/backend/` | Member 2 (`backend/app/`) + transitive `ai-service/` heatmap modules |
| `ProcessingFunction` | `python3.11` (`x86_64`) | `processing_entrypoint.lambda_handler` (delegates to Member 3's `handlers.processing_handler.create_handler` + Member 2's `DynamoDBReportRepository` & `ProcessingResultService`) | `../build/processing/` | Member 4 thin shim + Member 3 + Member 2 |

## Reproducible Bundle Assembly

Run before `sam build`:

```powershell
powershell -ExecutionPolicy Bypass -File aws/scripts/build_lambda_bundles.ps1
sam build --template-file aws/infrastructure/template.yaml --use-container
```

Both output folders under `aws/build/` are **gitignored**. The script never copies `frontend/`, `.git/`, tests, `__pycache__`, or `.env*` files.

### 1. `aws/build/backend/` (`BackendApiFunction`)
- `backend/app/` → `aws/build/backend/app/`
- `ai-service/{care_gap,matching,weather,core,schemas}/` → `aws/build/backend/`
  - *Why all 5?* Transitive import chain for `GET /api/v1/reports/heatmap`:
    `heatmap_service.py` → `care_gap.aggregation` → `care_gap.clustering` → `matching.distance` → `weather.provider` → `core.errors` (plus `schemas/`).
- `requirements.txt` copied from `backend/requirements.txt` with local-only `uvicorn[standard]` excluded.

### 2. `aws/build/processing/` (`ProcessingFunction`)
- `aws/lambda/processing_entrypoint.py` → `aws/build/processing/processing_entrypoint.py`
- `ai-service/{core,handlers,inference,preprocessing,schemas,vulnerability,weather,care_gap,matching}/` → `aws/build/processing/`
- `backend/app/` → `aws/build/processing/app/`
- Minimal `requirements.txt`: `pydantic>=2.7,<3.0`, `pydantic-settings>=2.2.0` (`boto3` is provided by the Lambda Python 3.11 runtime).

## Verification Note
- `processing_entrypoint.py` line 159 (`RekognitionAdapter(client=..., config=config)`) is verified compatible with `ai-service/inference/rekognition_client.py` on `integration/merge-all`.
- Run `sam build --use-container` on Linux/Docker to install Linux `x86_64` Python 3.11 wheels (do not ship Windows binary wheels to AWS Lambda).
