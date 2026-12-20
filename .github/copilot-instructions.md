# PawShield – Repository-wide AI Instructions

## Project
PawShield is a hackathon MVP for reporting stray animals in winter, analyzing reports with Amazon Rekognition and weather data, calculating vulnerability, visualizing care gaps, and connecting nearby volunteers.

## Architecture
- React + Vite frontend; FastAPI backend; DynamoDB metadata; private S3 image storage.
- Browser uploads images to S3 using backend-generated presigned URLs.
- S3 `ObjectCreated` invokes Lambda processing.
- AI processing uses Rekognition `DetectLabels` + weather provider adapter + deterministic vulnerability scoring.
- Frontend accesses data only through documented FastAPI endpoints.
- API Gateway + Lambda/Mangum is the MVP backend deployment target.

## Ownership
- Member 1: `frontend/`
- Member 2: `backend/` and shared contract stewardship (`shared/contracts/`)
- Member 3: `ai-service/`
- Member 4: `aws/` and infrastructure/deployment configuration

Do not modify another owner's area or shared contracts without team approval.

## Contracts
- Read `shared/contracts/api-spec.yaml` and the JSON schemas in `shared/contracts/` before implementing integration.
- Use `snake_case` JSON keys and UTC ISO-8601 timestamps.
- Use only approved enum values:
  - `animal_type`: `dog`, `cat`, `other`, `unknown`
  - `risk_level`: `low`, `medium`, `high`, `critical`
  - `status`: `processing`, `open`, `claimed`, `in_progress`, `rescued`, `closed`, `failed`
  - `volunteer_availability`: `available`, `unavailable`
- Never invent or independently rename API fields, routes, or response structures.

## Security and reliability
- Never commit secrets, access keys, tokens, or real `.env` files.
- Keep S3 private (Block Public Access enabled) and use short-lived presigned URLs.
- Use least-privilege IAM and server-side authorization.
- Validate inputs, image type/size, and coordinate ranges.
- Use conditional writes for claims and valid status transitions.
- Treat AI results as probabilistic; preserve uncertainty and manual review paths.
- Never fabricate weather or claim a cloud operation succeeded without verification.

## Code quality
- Inspect before editing; preserve existing work.
- Make small, scoped changes; avoid unrelated refactors.
- Keep dependencies minimal and explain new dependencies.
- Add tests and mock external services for local runs.
- Use structured logs and predictable error handling.
- Document environment variables and setup commands in the relevant README/docs.

## AI workflow
- Follow the current task and phase only.
- State assumptions and blockers instead of silently guessing.
- Do not generate unrelated components.
- Before finishing, list exact files changed, tests/commands run, and remaining work.
