# PawShield – Phase 0 Open Decisions, Risks & Assumptions

Items requiring team sign-off before parallel implementation begins.

## 1. Unresolved Decisions

| ID | Decision | Options | Owner(s) | Status |
|---|---|---|---|---|
| D1 | **Authentication for volunteers/admin** | (a) AWS Cognito JWT, (b) Lightweight backend JWT, (c) Demo-only role header for hackathon (never expose admin actions without server-side auth check). | Member 2, Member 4 | Open |
| D2 | **Frontend hosting** | S3 + CloudFront vs Amplify vs Vercel/Netlify. Does not affect API contract. | Member 1, Member 4 | Open |
| D3 | **Weather provider & quota** | Confirm OpenWeatherMap API key ownership, free-tier rate limit handling, and short-term caching strategy. | Member 3, Member 4 | Open |
| D4 | **Vulnerability scoring formula** | Finalize deterministic weights, thresholds for `low/medium/high/critical`, and missing-weather fallback points. | Member 3 (+ team review) | Open |
| D5 | **Care-gap clustering definition** | Agree on grid cell / radius (e.g., 1–2 km) and how `intensity` (0–1) is normalized for `GET /api/v1/reports/heatmap`. | Member 1, Member 3 | Open |
| D6 | **Volunteer notifications** | SNS/SES email-SMS vs in-app dashboard polling only for MVP. | Member 3, Member 4 | Open |
| D7 | **Demo region & seed data** | Pick one initial demo region and safe synthetic reports/volunteers (do not hardcode demo coordinates in production logic). | All | Open |
| D8 | **AWS Region & Repository setup** | Initialize GitHub repo with `main` / `develop` / feature branches and confirm target AWS region (e.g. `ap-south-1`). | Member 4 + All | Open |

## 2. Explicit Assumptions (Phase 0)

- Public report submission is **anonymous** (no login required) to minimize friction; volunteer claim/status endpoints require authentication.
- Images are limited to `image/jpeg`, `image/png`, or `image/webp` and max **10 MB** (`10485760` bytes).
- S3 object keys follow `reports/<report_id>/<filename>`, allowing the processing Lambda to resolve `report_id` safely from the S3 key.
- DynamoDB uses On-Demand billing (`PAY_PER_REQUEST`) and string UUID primary keys.
- All timestamps are UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).
- `rekognition_labels` is treated as probabilistic; if no animal label passes confidence threshold, `animal_type` defaults to `unknown` without failing the report.

## 3. Key Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Weather API rate limit or outage | Incomplete scoring | Explicit adapter fallback (`weather.condition="unknown"`, `processing_status="partial"`), structured CloudWatch log, never fabricate weather data. |
| Rekognition mislabels or misses stray animal | Wrong `animal_type` | Preserve top labels + confidences, fallback to `unknown`, allow manual review/override. |
| Duplicate volunteer claims | Conflicting rescue dispatch | DynamoDB conditional write on `status = "open"` returning `409 Conflict`. |
| Missing AWS credentials during dev | Blocked local testing | `USE_MOCK_AWS=true` and `WEATHER_PROVIDER=mock` local test paths. |
| Contract drift across 4 parallel devs | Integration failure | Freeze `shared/contracts/` in Phase 0; require PR review from affected owners for any change. |
