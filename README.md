# PawShield

AI-powered winter protection network for stray and abandoned animals.

> **Status:** Phase 0 common foundation prepared on `feature/aws-infrastructure` (adopting the canonical Phase 0 docs and `shared/contracts/` drafted on `origin/feature/backend`). Awaiting team review and cross-branch reconciliation before merging into `develop`.

## Repository Layout & Ownership

| Directory | Owner | Responsibility |
|---|---|---|
| `frontend/` | Member 1 | React + Vite, Tailwind CSS, Leaflet/OpenStreetMap UI |
| `backend/` | Member 2 | FastAPI, Pydantic, DynamoDB repositories, S3 presigned URLs |
| `shared/contracts/` | Member 2 (team review required) | Canonical OpenAPI spec & JSON schemas |
| `ai-service/` | Member 3 | Rekognition adapter, weather adapter, vulnerability scoring, care-gap & volunteer matching |
| `aws/` | Member 4 | SAM/CloudFormation, IAM, Lambda triggers, API Gateway, deployment scripts, integration tests |
| `docs/` | Shared | Architecture, database schema, AI rules, integration guide, open decisions |
| `.github/copilot-instructions.md` | Shared | Repository-wide AI assistant instructions |

## Key Phase 0 Documents

- [BACKEND_AGENT_GUIDE.md](docs/BACKEND_AGENT_GUIDE.md) — Backend integration guide for Members 1, 3 & 4 (from `feature/backend`)
- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — Component boundaries, architecture diagram, data/event flow, trust boundaries
- [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — DynamoDB tables, GSIs, access patterns, conditional claim write
- [backend-data-design.md](docs/decisions/backend-data-design.md) — Table design choice, pagination, transition matrix, auth options
- [INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md) — Local ports, env vars, mock strategy, smoke test
- [AI_DEVELOPMENT_RULES.md](docs/AI_DEVELOPMENT_RULES.md) — Shared engineering & AI assistant rules
- [OPEN_DECISIONS.md](docs/OPEN_DECISIONS.md) — Unresolved decisions, cross-branch reconciliation items, assumptions, and risks
- [api-spec.yaml](shared/contracts/api-spec.yaml) — Canonical OpenAPI 3.1 contract proposal
- [report-schema.json](shared/contracts/report-schema.json)
- [volunteer-schema.json](shared/contracts/volunteer-schema.json)
- [ai-result-schema.json](shared/contracts/ai-result-schema.json)
- [ai-processing-contract.md](shared/contracts/ai-processing-contract.md)

## Active Remote Branches (Snapshot at Phase 0 Inspection)

- `main`, `develop`, `feature/aws-infrastructure` — at initial scaffold `2cf5188` (Phase 0 docs added in working tree on `feature/aws-infrastructure`).
- `origin/feature/backend` — FastAPI backend, contracts, docs, and tests (unmerged).
- `origin/feature/ai-engine` — AI processing service, weather/scoring modules, tests, and handoff docs (unmerged).
- `origin/frontend-development` — React + Vite frontend prototype using local demo data (unmerged; note branch name differs from `feature/frontend`).

## Getting Started (After Phase 0 Approval)

Copy `.env.example` to `.env` for local development. Never commit real credentials or `.env`.
See [docs/INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md) for local run strategy and integration checkpoints.
