# PawShield

AI-powered winter protection network for stray and abandoned animals.

> **Status:** Phase 0 foundation prepared (architecture, contracts, database schema, AI rules, and integration guide). Awaiting team review before parallel implementation begins.

## Repository Layout & Ownership

| Directory | Owner | Responsibility |
|---|---|---|
| `frontend/` | Member 1 | React + Vite, Tailwind CSS, Leaflet/OpenStreetMap UI |
| `backend/` | Member 2 | FastAPI, Pydantic, DynamoDB repositories, S3 presigned URLs |
| `shared/contracts/` | Member 2 (team review required) | Canonical OpenAPI spec & JSON schemas |
| `ai-service/` | Member 3 | Rekognition adapter, weather adapter, vulnerability scoring, care-gap & volunteer matching |
| `aws/` | Member 4 | SAM/CloudFormation, IAM, Lambda triggers, API Gateway, deployment scripts |
| `docs/` | Shared | Architecture, database schema, AI rules, integration guide, open decisions |
| `.github/copilot-instructions.md` | Shared | Repository-wide AI assistant instructions |

## Key Phase 0 Documents

- [BACKEND_AGENT_GUIDE.md](docs/BACKEND_AGENT_GUIDE.md) — Agent-ready integration guide for Members 1, 3 & 4 to connect directly to this backend
- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — Component boundaries, data flow, event flow, trust boundaries
- [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — DynamoDB tables, GSIs, conditional claim write
- [INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md) — Local ports, env vars, mock strategy, smoke test
- [AI_DEVELOPMENT_RULES.md](docs/AI_DEVELOPMENT_RULES.md) — Shared engineering & AI tool rules
- [OPEN_DECISIONS.md](docs/OPEN_DECISIONS.md) — Unresolved decisions, assumptions, and risks
- [api-spec.yaml](shared/contracts/api-spec.yaml) — Canonical OpenAPI 3.1 contract proposal
- [report-schema.json](shared/contracts/report-schema.json)
- [volunteer-schema.json](shared/contracts/volunteer-schema.json)
- [ai-result-schema.json](shared/contracts/ai-result-schema.json)

## Getting Started (After Phase 0 Approval)

Copy `.env.example` to `.env` for local development. Never commit real credentials or `.env`.
See [docs/INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md) for local run strategy and integration checkpoints.
