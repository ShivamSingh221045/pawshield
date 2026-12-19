# Backend Data Design & Phase 0 Decisions (Member 2)

> **Phase 0 Decision Record** — Status: **Proposed (Awaiting Team Approval)**

## 1. Access Patterns → Table Design Choice

### Required Queries
1. Get report by `report_id` (detail page, confirm-upload, AI update).
2. List recent reports paginated, optionally filtered by `status` and/or `risk_level`.
3. Fetch active reports for heatmap aggregation (`GET /api/v1/reports/heatmap`).
4. Get/upsert volunteer profile by authenticated subject (`volunteer_id`).
5. Find eligible `available` volunteers within radius (`GET /api/v1/volunteers/nearby`).
6. Atomically claim an `open` report so two volunteers cannot succeed concurrently.
7. Update report status with server-side transition & ownership checks.

### Separate Tables vs Single-Table Design
| Criterion | Separate Tables *(Recommended for MVP)* | Single-Table Design |
|---|---|---|
| Simplicity & onboarding | Very high — 2 small tables (`pawshield-reports`, `pawshield-volunteers`) + optional `pawshield-shelters` | Lower — complex PK/SK overloading |
| IAM least privilege | Easy per-table permissions for Lambda/backend | Requires condition keys |
| Hackathon speed | Fast to build, inspect, and debug | Higher risk of schema bugs |
| Scale for MVP | Easily handles thousands of reports/volunteers on On-Demand | Needed only for very high-scale joins |

**Recommendation:** Use **separate DynamoDB tables** (`pawshield-reports`, `pawshield-volunteers`, optional `pawshield-shelters`) with On-Demand (`PAY_PER_REQUEST`) billing. Full attribute/GSI specs live in [DATABASE_SCHEMA.md](../DATABASE_SCHEMA.md).

## 2. Pagination Token Strategy
- API exposes opaque `next_token` string (nullable).
- Backend encodes DynamoDB `LastEvaluatedKey` as URL-safe base64 JSON internally (optionally HMAC-signed if tamper-resistance is required) so raw DynamoDB key structures are not treated as public API fields.
- Malformed or invalid `next_token` returns `400 Bad Request` using the standard error envelope.

## 3. Atomic Claim & Status Transition Matrix
Conditional DynamoDB write prevents race conditions on `POST /api/v1/reports/{id}/claim`:
```text
ConditionExpression:
  #status = :open AND (attribute_not_exists(assigned_volunteer_id) OR assigned_volunteer_id = :null)
```
Allowed transitions for `PATCH /api/v1/reports/{id}/status`:
| From | Allowed To | Who |
|---|---|---|
| `processing` | `open`, `failed` | Processing workflow only |
| `open` | `claimed` | Authenticated available volunteer (via `/claim`) |
| `claimed` | `in_progress`, `open` (release), `closed` | Assigned volunteer or admin |
| `in_progress` | `rescued`, `closed` | Assigned volunteer or admin |
| `rescued` | `closed` | Assigned volunteer or admin |
| `failed` | `processing` (retry), `closed` | Admin only |

Invalid transitions or non-owner updates return `409 Conflict` / `403 Forbidden`.

## 4. Authentication Options (Decision D1 — Team Approval Required)
Do **not** accept a browser-supplied `user_id` as proof of identity.

| Option | Pros | Cons | Recommendation |
|---|---|---|---|
| **A. AWS Cognito User Pool (JWT)** | Production-grade, standard bearer token, integrates cleanly with API Gateway | Extra AWS setup time for Member 4 | Best if Member 4 has bandwidth |
| **B. Lightweight Backend JWT (HS256)** | Fast to implement & test locally with FastAPI | Requires password/signup or seeded demo users; secret management | Good hackathon fallback |
| **C. Dev-only Auth Stub behind `AUTH_MODE=local_dev`** | Zero blocker for local tests | Must NOT be enabled in deployed/public environments | Local unit/integration tests only |

**Recommendation:** Use **Option A (Cognito)** if deployed publicly, or **Option B (Backend JWT)** for fastest hackathon MVP, with **Option C** strictly restricted to `APP_ENV=local` tests.

## 5. Upload Constraints & Privacy Boundaries
- Allowed MIME types: `image/jpeg`, `image/png`, `image/webp`.
- Max size: `10 MB` (`10485760` bytes), validated at `POST /api/v1/reports` and re-verified via `HeadObject` in `confirm-upload`.
- Presigned `PUT` URL TTL: `300` seconds (5 minutes); never stored in DynamoDB or logged.
- Volunteer `contact_info` and exact coordinates are **excluded** from all public report/map endpoints.
- Nearby volunteer lookup at MVP scale queries `gsi_availability` (`available`) and filters via haversine distance in memory; documented limitation: not a scalable geo-index beyond ~10k active volunteers.

## 6. Team Review Checklist (Before Phase 1)
- [ ] Member 1 approves `shared/contracts/api-spec.yaml` request/response shapes and upload headers.
- [ ] Member 2 & 3 approve `shared/contracts/ai-processing-contract.md` and `partial` → `open` behavior.
- [ ] Member 4 approves table names, GSIs, IAM boundaries, and S3 CORS rules.
- [ ] Team selects Authentication option (D1: Cognito vs Backend JWT).
