# PawShield – Repeatable Development & Deployment Workflow (Member 4)

> **Status:** Ready for team use once feature branches are merged and CLIs are installed. **No GitHub Actions workflow has been created** (requires team approval first). **No AWS resources are deployed.**

## 1. Local Prerequisites & Environment Setup

| Tool | Required Version | Needed For |
|---|---|---|
| **Python** | `3.11+` | Matches Lambda `python3.11` runtime (`backend/`, `ai-service/`, Member 4 scripts) |
| **Node.js + npm** | `18+` | Frontend dev/build (`frontend/`) |
| **AWS CLI** | `v2.x` | SSO login, SSM secrets, live smoke/security verification (deploy only) |
| **AWS SAM CLI** | `1.100+` (recommended) | `sam validate --lint`, `sam build`, `sam deploy` |
| **cfn-lint** *(optional)* | Latest | Extra CloudFormation lint checks |
| **Docker** *(optional)* | Desktop / Engine | Linux `x86_64` Lambda builds (`sam build --use-container`) |

Verify installed versions locally:
```powershell
python --version
node --version
aws --version
sam --version
```

Environment setup (no secrets committed):
1. Copy `aws/.env.example` → `aws/.env` (gitignored) for local metadata placeholders only.
2. For offline local dev (default): `USE_MOCK_AWS=true` and `WEATHER_PROVIDER=mock`.
3. For authorized AWS access: use **AWS IAM Identity Center (SSO)** — see [IAM_AND_SECRETS.md](IAM_AND_SECRETS.md) §4.

## 2. Local Test Path (Sample S3 Event + Mocked Providers — Zero AWS Credentials)

Safe synthetic S3 event fixture: [aws/samples/sample_s3_event.json](samples/sample_s3_event.json) (uses UUID `550e8400-...`, placeholder bucket `pawshield-images-dev-example`, no real account/PII).

```powershell
# 1. Member 4 Lambda wiring unit tests (stdlib unittest + mocked M2/M3/boto3)
python -m unittest aws/scripts/test_processing_wiring.py -v

# 2. Member 4 preflight checks (read-only; works without AWS CLI)
powershell -ExecutionPolicy Bypass -File aws/scripts/package_check.ps1 -ParamFile aws/infrastructure/parameters/dev.json.example
powershell -ExecutionPolicy Bypass -File aws/scripts/package_check.ps1 -ParamFile aws/infrastructure/parameters/prod.json.example

# 3. After merging backend/ & ai-service/, run component offline test suites:
# Backend (Member 2) — offline mocked DynamoDB/S3
cd backend; pytest -v; cd ..

# AI Service (Member 3) — mocked Rekognition, Weather, InMemoryReportLookup & InMemoryPersistencePort
cd ai-service; pytest -v; cd ..
```

To exercise `aws/samples/sample_s3_event.json` with Member 3's mocked handler locally (no AWS needed):
```python
import json
from pathlib import Path
from core.config import AIServiceConfig
from handlers.ports import InMemoryPersistencePort, InMemoryReportLookup
from handlers.processing_handler import create_handler
# Inject fake ImageAnalyzer + fake WeatherProvider alongside InMemoryReportLookup/InMemoryPersistencePort
event = json.loads(Path("aws/samples/sample_s3_event.json").read_text())
```

## 3. Infrastructure Validation, Lint, Build & Diff Commands (AWS SAM)

```powershell
# Validate SAM syntax + cfn-lint rules (no AWS credentials needed)
sam validate --template-file aws/infrastructure/template.yaml --lint

# Optional standalone CloudFormation lint
cfn-lint aws/infrastructure/template.yaml

# Assemble ProcessingFunction bundle first (see aws/lambda/README.md), then build
sam build --template-file aws/infrastructure/template.yaml --use-container

# Inspect exact CloudFormation change set / diff BEFORE applying anything (requires SSO login)
sam deploy --config-env dev --no-execute-changeset
```

## 4. Separate `dev` vs `prod` Parameters & Pre-Deploy Checklist

- **Parameter templates:**
  - `aws/infrastructure/parameters/dev.json.example` (`AuthMode=disabled`, `EnableSnsAlerts=false`, `LOG_LEVEL=DEBUG`)
  - `aws/infrastructure/parameters/prod.json.example` (`AuthMode=jwt_hs256`, `EnableSnsAlerts=true`, `LOG_LEVEL=INFO`, `DeletionPolicy: Retain`, PITR enabled)
  - Copy `aws/infrastructure/samconfig.toml.example` → `samconfig.toml` (gitignored) and populate real non-secret HTTPS origins locally.

**Mandatory confirmation before EVERY `sam deploy`:**
- [ ] **Environment confirmed:** `dev` or `prod` (never run `prod` unintentionally).
- [ ] **AWS Account ID confirmed:** run `aws sts get-caller-identity` and verify target account.
- [ ] **Region confirmed:** `ap-south-1` (matches `samconfig.toml` and `D8`).
- [ ] **Change set diff reviewed:** output of `sam deploy --no-execute-changeset` reviewed for unexpected deletes/replacements (especially `ImagesBucket`, `ReportsTable`, `VolunteersTable`).
- [ ] **Secrets exist in SSM:** `/pawshield/<env>/openweather-api-key` (and `/pawshield/prod/jwt-secret-key` when `AuthMode=jwt_hs256`).
- [ ] **Budget alert active:** monthly AWS Budgets threshold configured on target account.

## 5. Optional GitHub Actions CI/CD Design *(NOT Created Yet — Awaiting Team Approval)*

When the team approves adding `.github/workflows/`:
- **Default CI (PRs / pushes):** Run **tests and IaC validation only** (`backend` `pytest`, `ai-service` `pytest`, `test_processing_wiring.py`, `sam validate --lint`, `cfn-lint`). **Never auto-deploy on PRs.**
- **Authentication (if deploy job is added later):** Use **GitHub Actions OIDC (`aws-actions/configure-aws-credentials`)** assuming a scoped IAM role restricted to the repo/branch/environment — **never store long-lived AWS access keys in GitHub Secrets**.
- **Prod protection:** Gate `prod` deploys behind a GitHub Environment with required reviewer approval and manual `workflow_dispatch`.

## 6. Rollback & Safe Teardown

- **Rollback a failed deployment:** CloudFormation automatically rolls back failed stack updates. To roll back a working Lambda version after a bad release, redeploy the previous known-good Git commit or revert the change set via `sam deploy --no-execute-changeset` → review → apply.
- **Production deletion protection:** `prod` sets `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` on `ImagesBucket`, `ReportsTable`, and `VolunteersTable` (plus PITR enabled on DynamoDB). Do **not** delete `prod` without explicit team-lead approval and verified backups.
- **Safe `dev` teardown:**
  1. Confirm `aws sts get-caller-identity` and stack name is `pawshield-dev` (not `prod`).
  2. Empty `dev` S3 bucket (`aws s3 rm s3://<ImagesBucketName> --recursive`).
  3. Delete stack (`sam delete --stack-name pawshield-dev --region ap-south-1`).
  4. Delete obsolete dev SSM parameter(s) if no longer needed.

## 7. Short Contributor Guide (Testing AWS Integration)

- **Member 1 (Frontend):** Point `VITE_API_BASE_URL` at local FastAPI (`http://localhost:8000`) or deployed `ApiEndpoint` (`dev`). Verify image uploads use `PUT` + exact `Content-Type` (`image/jpeg` or `image/png`) and never include AWS credentials or `VITE_` secrets.
- **Member 2 (Backend):** Develop offline with `USE_MOCK_AWS=true` and `pytest`. After `dev` deploy, verify `template.yaml` outputs (`ImagesBucketName`, `ReportsTableName`, `VolunteersTableName`, `ImagesKeyConvention`, `ImagesAllowedContentTypes`) match `backend/app/core/config.py`.
- **Member 3 (AI Service):** Develop offline with mocked Rekognition/Weather and `InMemoryReportLookup` / `InMemoryPersistencePort`. Test `aws/samples/sample_s3_event.json` through `handlers.processing_handler.create_handler(...)` and ensure `processing_entrypoint.py` stays aligned with `ReportContext` and `ProcessingOutcome`.
- **Member 4 (AWS/DevOps):** After `dev` deploy, run:
  ```powershell
  python aws/scripts/smoke_test.py --base-url <ApiEndpoint> --image <sample.jpg>
  python aws/scripts/verify_s3_security.py --bucket <ImagesBucketName> --region ap-south-1
  ```
