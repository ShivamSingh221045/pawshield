# PawShield – DynamoDB Database Schema

> **Phase 0 Proposal** — Owned by Member 2 (`backend/`) with infrastructure provisioned by Member 4 (`aws/`). Requires team review before implementation.

## 1. Billing & Encryption
- Billing mode: **On-Demand (`PAY_PER_REQUEST`)** (stays within free tier for hackathon traffic and requires no capacity guessing).
- Encryption at rest: AWS-managed KMS encryption (DynamoDB default).
- Point-in-time recovery (PITR): Optional for hackathon MVP.

## 2. Tables

### 2.1 `pawshield-reports`
Stores animal rescue reports, analysis outputs, and workflow status.

- **Partition Key (PK):** `report_id` (String, UUID)
- **Attributes:**
  - `report_id` (S)
  - `description` (S)
  - `latitude` (N)
  - `longitude` (N)
  - `image_key` (S) — private S3 key (`reports/<report_id>/<filename>`)
  - `animal_type` (S) — `dog | cat | other | unknown`
  - `rekognition_labels` (L of M: `{ name: S, confidence: N }`)
  - `weather` (M or NULL: `{ temperature_c: N|NULL, condition: S, precipitation: N|NULL }`)
  - `vulnerability_score` (N or NULL, 0–100)
  - `risk_level` (S or NULL) — `low | medium | high | critical`
  - `status` (S) — `processing | open | claimed | in_progress | rescued | closed | failed`
  - `assigned_volunteer_id` (S or NULL)
  - `processing_error` (S or NULL)
  - `status_history` (L of M, optional internal audit trail)
  - `created_at` (S, UTC ISO-8601)
  - `updated_at` (S, UTC ISO-8601)

- **Global Secondary Indexes (GSIs):**
  - `gsi_status_created_at`: PK `status` (S), SK `created_at` (S), Projection `ALL`
    - Supports listing reports by `status` ordered newest-first (`GET /api/v1/reports?status=open`).
  - `gsi_risk_created_at` (optional, if risk filtering dominates): PK `risk_level` (S), SK `created_at` (S), Projection `ALL`
    - Supports querying high/critical priority cases directly without full scans.

- **Access Patterns:**
  1. Create report (`PutItem` with `status = "processing"`).
  2. Get report by ID (`GetItem` on `report_id`).
  3. Update analysis result from processing Lambda (`UpdateItem` on `report_id` with `ConditionExpression: #status = :processing`).
  4. List reports by status (`Query` on `gsi_status_created_at`, paginated with `ExclusiveStartKey` encoded as `next_token`).
  5. Heatmap aggregation (`Query` open/claimed/in_progress reports via `gsi_status_created_at` and aggregate in backend/AI service).
  6. Atomic volunteer claim (`UpdateItem` with condition below).
  7. Status transition update (`UpdateItem` with conditional check on current `status` and `assigned_volunteer_id`).

- **Conditional Write for Atomic Claiming:**
  ```text
  UpdateExpression:
    SET #status = :claimed,
        assigned_volunteer_id = :volunteer_id,
        updated_at = :now
  ConditionExpression:
    #status = :open AND (attribute_not_exists(assigned_volunteer_id) OR assigned_volunteer_id = :null)
  ```
  If `ConditionalCheckFailedException` is raised, the backend returns HTTP `409 Conflict`.

### 2.2 `pawshield-volunteers`
Stores volunteer profiles and availability.

- **Partition Key (PK):** `volunteer_id` (String)
- **Attributes:**
  - `volunteer_id` (S)
  - `name` (S)
  - `contact_info` (S or NULL — private; never returned by public endpoints)
  - `latitude` (N)
  - `longitude` (N)
  - `max_radius_km` (N)
  - `availability` (S) — `available | unavailable`
  - `created_at` (S, UTC ISO-8601)
  - `updated_at` (S, UTC ISO-8601)

- **Global Secondary Indexes (GSIs):**
  - `gsi_availability`: PK `availability` (S), SK `updated_at` (S), Projection `ALL`
    - Supports fetching eligible `available` volunteers for haversine distance matching (hackathon scale).

### 2.3 `pawshield-shelters` *(Optional / Stretch)*
Optional reference table for nearby shelters or feeding points used by vulnerability scoring.

- **Partition Key (PK):** `shelter_id` (String)
- **Attributes:** `name` (S), `type` (S), `latitude` (N), `longitude` (N), `capacity` (N, optional)

## 3. Data Lifecycle & TTL
- No automatic TTL is enabled on `pawshield-reports` for the MVP so demo history stays intact.
- If a TTL attribute (`expires_at`) is added later for temporary/test reports, document it here first.
- All DynamoDB table names must be injected via environment variables (`REPORTS_TABLE_NAME`, `VOLUNTEERS_TABLE_NAME`, `SHELTERS_TABLE_NAME`) and never hardcoded.
