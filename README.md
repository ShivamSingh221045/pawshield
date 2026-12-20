# PawShield

AI-powered winter protection network for stray and abandoned animals.

> **Status:** All four component branches (`feature/backend`, `feature/ai-engine`, `feature/aws-infrastructure`, and `frontend-development`) integrated onto `integration/merge-all` for review before merging into `develop`.

## Repository Layout & Ownership

| Directory | Owner | Responsibility |
|---|---|---|
| `frontend/` | Member 1 | React + Vite + Tailwind + Leaflet SPA |
| `backend/` | Member 2 | FastAPI, Pydantic, DynamoDB repositories, S3 presigned URLs |
| `shared/contracts/` | Member 2 (team review required) | Canonical OpenAPI spec & JSON schemas |
| `ai-service/` | Member 3 | Rekognition adapter, weather adapters, vulnerability scoring, care-gap & volunteer matching |
| `aws/` | Member 4 | SAM/CloudFormation, IAM, Lambda triggers, API Gateway, deployment scripts, integration tests |
| `docs/` | Shared | Architecture, database schema, AI rules, integration guide, open decisions |
| `.github/copilot-instructions.md` | Shared | Repository-wide AI assistant instructions |

## Key Documentation & Contracts

- [BACKEND_AGENT_GUIDE.md](docs/BACKEND_AGENT_GUIDE.md) — Backend integration guide for Members 1, 3 & 4
- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — Component boundaries, architecture diagram, data/event flow, trust boundaries
- [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — DynamoDB tables, GSIs, access patterns, conditional claim write
- [backend-data-design.md](docs/decisions/backend-data-design.md) — Table design choice, pagination, transition matrix, auth options
- [INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md) — Local ports, env vars, mock strategy, smoke test
- [AI_DEVELOPMENT_RULES.md](docs/AI_DEVELOPMENT_RULES.md) — Shared engineering & AI assistant rules
- [OPEN_DECISIONS.md](docs/OPEN_DECISIONS.md) — Unresolved decisions, cross-branch reconciliation items, assumptions, and risks
- [api-spec.yaml](shared/contracts/api-spec.yaml) — Canonical OpenAPI 3.1 contract
- [report-schema.json](shared/contracts/report-schema.json)
- [volunteer-schema.json](shared/contracts/volunteer-schema.json)
- [ai-result-schema.json](shared/contracts/ai-result-schema.json)
- [ai-processing-contract.md](shared/contracts/ai-processing-contract.md)

## Getting Started

See [docs/INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md) for local startup commands, required environment variables, mock modes, and smoke-test instructions.
