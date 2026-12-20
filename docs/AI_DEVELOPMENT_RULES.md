# PawShield – AI Development Rules

Shared development rules for all four team members using Google Antigravity and GitHub Copilot.

## 1. Repository & Scoping
- Inspect the existing repository before creating, moving, or deleting files. Do not assume the repository is empty.
- Do not generate the entire project in one pass. Work only on the assigned component and the explicitly approved phase.
- Never modify another member's owned directory unless the owner and team have approved the change.
- Prefer small, reviewable changes. Do not reformat or rewrite unrelated files.

## 2. Ownership Boundaries
| Owner | Directory | Boundary |
|---|---|---|
| Member 1 – Frontend | `frontend/` | React + Vite, Tailwind CSS, Leaflet, UI flows. Consumes backend APIs only; no backend business logic or direct DynamoDB access. |
| Member 2 – Backend | `backend/`, `shared/contracts/` | FastAPI, Pydantic, DynamoDB repositories, S3 presigned uploads, report/volunteer lifecycle. Contract steward (changes require team review). |
| Member 3 – AI & Intelligence | `ai-service/` | Rekognition adapter, weather adapter, vulnerability scoring, care-gap aggregation, volunteer matching, processing handler. No second API server. |
| Member 4 – AWS & DevOps | `aws/` | S3, DynamoDB, IAM, Lambda triggers, API Gateway, CloudWatch, SAM/CloudFormation, deployment scripts, integration tests. Deploys app code; does not duplicate business logic. |

## 3. Shared Contracts
- Do not modify `shared/contracts/` unilaterally. Propose changes, explain compatibility impact, and wait for team approval.
- Use exact API paths, `snake_case` JSON field names, enum values, and UTC ISO-8601 timestamps from the contracts.
- Never invent API responses, database fields, AWS resource names, or environment variable names.

## 4. Security & Privacy
- Keep AWS credentials, weather API keys, tokens, and secrets out of source code, Git-committed prompts, logs, and frontend bundles.
- Use environment variables or AWS Secrets Manager / SSM Parameter Store. Commit only `.env.example` with placeholders.
- Keep S3 private with Block Public Access enabled; serve/upload images via short-lived presigned URLs only.
- Use least-privilege IAM roles.
- Do not use Rekognition Face APIs or store identifiable human facial attributes.
- Validate all external inputs (image MIME type/size, coordinate bounds, enum values). Never trust client-provided risk scores or volunteer assignments.

## 5. Reliability & AI Ethics
- Use structured logging and predictable error responses. Do not swallow exceptions or report fake success.
- Treat AI labels as probabilistic signals, not guaranteed truth; support fallback/manual review.
- Weather or Rekognition failures must result in explicit partial or `failed` states—never fabricate weather values or silently mark reports complete.
- Vulnerability scoring must be deterministic, explainable, documented, and testable. It is not a veterinary diagnosis.
- Use conditional DynamoDB writes to prevent duplicate volunteer claims and invalid status transitions.

## 6. Dependencies, Testing & Verification
- Do not add dependencies without explaining why they are needed. Keep dependencies minimal.
- Add unit tests for created code. Mock AWS and external APIs in routine local tests.
- Before finishing a phase, run relevant tests and lint/type checks (if configured) and report exact commands and results.
- Never claim AWS deployment, API calls, or integration tests succeeded unless actually executed and verified.
- If blocked by missing AWS credentials/services, provide a local mock/test path and clearly document what remains unverified.

## 7. Git Workflow
```text
main
└── develop
    ├── feature/frontend
    ├── feature/backend
    ├── feature/ai-engine
    └── feature/aws-infrastructure
```
- Commit only your owned component plus approved contract changes.
- Open PRs into `develop` with summary, files changed, tests run, and known limitations.
- Merge `develop` into `main` only after team validation of the integrated app.
