# PawShield – Least-Privilege IAM & Secret Management (Member 4)

> **Status:** Defined in [template.yaml](infrastructure/template.yaml). **NOT deployed.** No IAM users, access keys, or secrets exist in this repository.

## 1. Dedicated Execution Roles (No Admin Reuse / No Long-Lived App Keys)

- **`BackendApiRole`** (`${ResourcePrefix}-backend-api-role-${Environment}`) — Dedicated role for `BackendApiFunction` only.
- **`ProcessingRole`** (`${ResourcePrefix}-processing-role-${Environment}`) — Dedicated role for `ProcessingFunction` only.
- **Zero `AWS::IAM::User` or `AWS::IAM::AccessKey`** resources are provisioned. Lambdas receive short-lived STS credentials automatically from their execution roles.
- **No broad service wildcards:** zero `s3:*`, `rekognition:*`, `dynamodb:*`, `ssm:*`, `iam:*`, or `AdministratorAccess`.

## 2. Wildcard Action & Resource Review

Every `*` appearing inside IAM policy statements in [template.yaml](infrastructure/template.yaml) is audited below:

| Role / Statement | Field | Exact Value | Justified? | Mitigation |
|---|---|---|---|---|
| `BackendApiRole` / `CloudWatchLogs` | `Resource` | `${BackendApiLogGroup.Arn}:*` | **Yes** | Required to create/write dynamic log streams inside this single log group only |
| `ProcessingRole` / `CloudWatchLogs` | `Resource` | `${ProcessingLogGroup.Arn}:*` | **Yes** | Scoped strictly to `ProcessingLogGroup` only |
| `BackendApiRole` / `PrivateImagesPresignAndHead` | `Resource` | `arn:aws:s3:::<bucket>/reports/*` | **Yes** | Objects are created dynamically under `reports/{report_id}/...` |
| `ProcessingRole` / `ReadUploadedReportImagesOnly` | `Resource` | `arn:aws:s3:::<bucket>/reports/*` | **Yes** | Read-only `s3:GetObject` under `reports/` only (no `PutObject`, `DeleteObject`, `ListBucket`) |
| `ProcessingRole` / `RekognitionDetectLabelsOnly` | `Resource` | `*` | **Yes (AWS limitation)** | `rekognition:DetectLabels` does not support resource-level ARNs in IAM; constrained by **`Condition: StringEquals aws:RequestedRegion = !Ref AWS::Region`** |
| `BackendApiInvokePermission` | `SourceArn` | `...:${PawShieldHttpApi}/*/*` | **Yes** | Allows any stage/route of **this** single HTTP API only (not other APIs or accounts) |
| `ImagesBucketPolicy` / `EnforceHttpsOnly` | `Principal` / `Action` | `*` / `s3:*` (Effect: `Deny`) | **Yes (Explicit Deny)** | Security guardrail denying **all** non-TLS (`aws:SecureTransport=false`) calls |

### Actions Explicitly Verified as Exact / Narrow
- **Rekognition (Member 3 confirmed):** `rekognition:DetectLabels` only (no Face APIs, no `rekognition:*`).
- **S3 Processing:** `s3:GetObject` only on `<ImagesBucket>/reports/*`.
- **DynamoDB Processing:** `dynamodb:GetItem`, `dynamodb:UpdateItem` on `ReportsTable` only (no `PutItem`, `DeleteItem`, `Scan`, or access to `VolunteersTable`).
- **SSM Secrets (conditional):** `ssm:GetParameter` scoped to exact parameter ARN `arn:aws:ssm:${AWS::Region}:${AWS::AccountId}:parameter${ParamName}` (parameter path **must** start with `/`).
  - *Note on KMS:* Default AWS-managed `alias/aws/ssm` requires no extra IAM KMS statement. If migrating to a customer-managed KMS key (CMK) later, add `kms:Decrypt` scoped to that exact CMK ARN with `kms:ViaService = ssm.<region>.amazonaws.com`.
- **Open follow-up:** `BackendApiRole` temporarily includes `dynamodb:Scan` on `ReportsTable` for unfiltered `GET /api/v1/reports`; remove once replaced by a GSI query.

## 3. Secret Storage & Zero-Leak Rules

- **Service selected:** AWS Systems Manager **Parameter Store (`SecureString`)** (keeps MVP cost minimal vs Secrets Manager monthly per-secret charges).
  - `/pawshield/<env>/openweather-api-key` — Weather API key (fetched lazily on cold start in `processing_entrypoint.py`).
  - `/pawshield/<env>/jwt-secret-key` — Backend JWT signing secret (when `AUTH_MODE=jwt_hs256`).
- **Create secrets directly in AWS (never commit or paste in chat):**
  ```powershell
  aws ssm put-parameter --name /pawshield/dev/openweather-api-key --type SecureString --value "<REPLACE_LOCALLY>" --region ap-south-1
  ```
  *(Note: avoid passing real secrets in shared shell histories; prefer reading from prompt/file or AWS Console Parameter Store UI.)*
- **Never log or print secret values:** `processing_entrypoint.py` and `smoke_test.py` never log SSM values, presigned URLs, query strings, or `Authorization` headers.

## 4. Local Developer Authentication (No Long-Lived IAM Keys)

Use **AWS IAM Identity Center (SSO)** or short-lived assumed role profiles — **never** root credentials or committed keys:

```powershell
# Preferred: AWS IAM Identity Center (SSO)
aws configure sso --profile pawshield-dev
aws sso login --profile pawshield-dev
$env:AWS_PROFILE = "pawshield-dev"
aws sts get-caller-identity
```

- For routine offline development (no AWS needed): set `USE_MOCK_AWS=true` and `WEATHER_PROVIDER=mock` in local `.env` (gitignored).
- Never store AWS credentials inside repo files, frontend `VITE_*` variables, or Docker images.

## 5. Security Checklist: Rotation, Access Review & Incident Response

### Rotation
- [ ] **Weather API key (`OPENWEATHER_API_KEY`):** Rotate every **90 days** or immediately upon suspicion/member departure: generate new key → update `/pawshield/<env>/openweather-api-key` (`--overwrite`) → force Lambda cold start (or redeploy/update config) → revoke old key.
- [ ] **JWT secret (`JWT_SECRET_KEY`, when enabled):** Rotate every **90 days** (or after team exit) and invalidate active tokens during planned window.
- [ ] **IAM Identity Center / deployer sessions:** Enforce MFA and short session duration (e.g., 4–8 hours max).

### Access Review (Pre-Demo & Quarterly)
- [ ] Confirm zero IAM users have active long-lived access keys for PawShield application workloads.
- [ ] Review CloudFormation `BackendApiRole` and `ProcessingRole` policy diffs on every PR touching `aws/infrastructure/template.yaml`.
- [ ] Confirm `ImagesBucket` Block Public Access flags stay all `true` (`verify_s3_security.py`).
- [ ] Remove access immediately for any departing teammate in IAM Identity Center / GitHub repo.

### Incident Response (Suspected Secret Leak or Unauthorized Access)
1. **Contain immediately:** Revoke/rotate the leaked key (OpenWeatherMap dashboard / SSM `/pawshield/<env>/*` / GitHub secret scanning alert). If an IAM credential leaked, disable/revoke the session or key in IAM immediately.
2. **Purge from Git history if committed:** Remove secret from repo and rewrite history if needed (treat any pushed secret as **permanently compromised** — always rotate even after deleting!).
3. **Investigate scope:** Check CloudWatch Logs (`/aws/lambda/*`, `/aws/apigateway/*`), AWS CloudTrail (unauthorized `GetObject`, `GetParameter`, `DetectLabels`, or IAM changes), and Billing/AWS Budgets spikes.
4. **Harden & verify:** Confirm `ProcessingDLQ` is clean, update SSM secret, redeploy affected Lambda if cached in memory, re-run `verify_s3_security.py`, and document root cause + preventive action.
