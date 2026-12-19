# PawShield – Architecture Overview

> **Phase 0 Proposal** — Requires team review and approval before parallel implementation.

## 1. High-Level Architecture

```mermaid
flowchart LR
    User["Public User / Volunteer / Admin"] --> SPA["React + Vite SPA\n(frontend/)\nLeaflet + OSM"]
    SPA -->|"HTTPS / JSON"| APIGW["API Gateway"]
    APIGW --> Backend["FastAPI + Mangum Lambda\n(backend/)"]
    Backend -->|"Presigned PUT/GET URL"| S3["Private S3 Bucket\n(Block Public Access)"]
    SPA -->|"Direct Image PUT\n(short-lived presigned URL)"| S3
    Backend -->|"Read/Write Metadata\nConditional Claim"| DDB["Amazon DynamoDB\n(Reports, Volunteers, Shelters)"]
    S3 -->|"ObjectCreated Event"| ProcLambda["Processing Lambda\n(aws/lambda -> ai-service/)"]
    ProcLambda -->|"Read Object (IAM)"| S3
    ProcLambda -->|"DetectLabels"| Rek["Amazon Rekognition"]
    ProcLambda -->|"Current Weather"| Weather["OpenWeatherMap API\n(via adapter)"]
    ProcLambda -->|"Write Analysis & Status"| DDB
    ProcLambda -.->|"Optional Alert"| SNS["Amazon SNS\n(Optional for MVP)"]
    Backend --> Logs["CloudWatch Logs"]
    ProcLambda --> Logs
```

## 2. Component Boundaries

| Component | Owner | Responsibility | Does NOT Own |
|---|---|---|---|
| `frontend/` | Member 1 | Public report submission, interactive Leaflet map, heatmap overlay, volunteer dashboard, admin overview. | Direct DynamoDB access, presigned URL signing, authoritative scoring or claim locking. |
| `backend/` & `shared/contracts/` | Member 2 | FastAPI REST API, request validation, DynamoDB repositories, S3 presigned URL generation, atomic claim/status transitions, API OpenAPI contract. | Image analysis ML, weather calls inside request cycle, AWS IaC templates. |
| `ai-service/` | Member 3 | Rekognition `DetectLabels` adapter, OpenWeatherMap adapter, deterministic vulnerability scoring, care-gap aggregation logic, volunteer haversine matching, Lambda processing handler core. | Second HTTP API server, frontend UI, AWS deployment templates. |
| `aws/` | Member 4 | SAM/CloudFormation templates, S3 bucket & notifications, DynamoDB tables & GSIs, IAM least-privilege roles, API Gateway, Lambda wiring, CloudWatch alarms, smoke tests. | Duplicating backend or AI business logic. |

## 3. End-to-End Report & Event Flow

```mermaid
sequenceDiagram
    actor User
    participant FE as React SPA
    participant BE as FastAPI Backend
    participant DDB as DynamoDB
    participant S3 as Private S3
    participant L as Processing Lambda (ai-service)
    participant Rek as Rekognition
    participant WX as Weather API

    User->>FE: Fill report form + select photo + pick location
    FE->>BE: POST /api/v1/reports
    BE->>DDB: PutItem (status="processing", report_id, image_key)
    BE-->>FE: 201 Created { report_id, image_key, upload_url, expires_in_seconds, status }
    FE->>S3: PUT upload_url (image bytes)
    FE->>BE: POST /api/v1/reports/{id}/confirm-upload
    BE->>S3: HeadObject (verify object exists)
    BE-->>FE: 200 OK { report_id, status: "processing" }

    S3-->>L: S3 ObjectCreated event (bucket, image_key)
    L->>Rek: DetectLabels(S3Object)
    L->>WX: GetCurrentWeather(lat, lon)
    L->>L: Compute vulnerability_score & risk_level
    alt Processing succeeds (or partial weather fallback)
        L->>DDB: UpdateItem (labels, weather, score, risk_level, status="open")
    else Unrecoverable failure
        L->>DDB: UpdateItem (status="failed", processing_error)
    end

    FE->>BE: GET /api/v1/reports & GET /api/v1/reports/heatmap
    BE->>DDB: Query open/filtered reports
    BE-->>FE: Report list + hotspot clusters
```

## 4. Volunteer Claim & Status Flow

Allowed state transitions (enforced server-side via DynamoDB conditional updates):

- `processing` → `open` (processing succeeded) or `failed` (processing error)
- `open` → `claimed` (atomic conditional write: `status = "open"` AND `attribute_not_exists(assigned_volunteer_id)`)
- `claimed` → `in_progress` | `open` (release) | `closed`
- `in_progress` → `rescued` | `closed`
- `rescued` → `closed`
- `failed` → `processing` (manual/admin retry) or `closed`

## 5. Trust Boundaries & Security

- **Public Internet → API Gateway:** HTTPS only; input validation in Pydantic; CORS restricted to approved frontend origin(s).
- **Browser → S3:** Only via short-lived presigned `PUT` URLs scoped to `reports/{report_id}/{filename}` and expected `Content-Type`/size limits. S3 bucket has Block Public Access enabled.
- **Image Viewing:** Backend generates short-lived presigned `GET` URLs on demand for report details; no public bucket URLs.
- **AWS Service-to-Service:** Least-privilege IAM execution roles; no long-lived AWS keys in source code or frontend bundles.
- **Secrets:** Weather API key and any auth secrets stored in AWS Secrets Manager or SSM Parameter Store (`.env` locally only, gitignored).
- **Privacy:** No human face recognition/identification (Rekognition `DetectLabels` only, not Face APIs). Volunteer contact details are not exposed publicly.

## 6. Deployment Target

- **Frontend:** Static build (`vite build`) deployed to S3 (+ CloudFront or approved static host).
- **Backend:** FastAPI wrapped with Mangum on AWS Lambda behind API Gateway HTTP API.
- **Processing:** Dedicated AWS Lambda triggered by S3 `ObjectCreated` on prefix `reports/`.
- **Observability:** Structured JSON logs to Amazon CloudWatch.
