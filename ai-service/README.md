# PawShield — AI & Intelligence Service (`ai-service/`)

**Owner:** Member 3  
**Branch target:** `feature/ai-engine`  
**Role:** Reusable AI/intelligence modules, deterministic heuristic scoring, geographic care-gap aggregation, privacy-safe volunteer matching, and a thin AWS Lambda-compatible handler.

> **Important:** This package is **NOT** a second HTTP API server and does **NOT** own DynamoDB tables or AWS IaC.

---

## Module Layout

```text
ai-service/
├── core/                  # Env config, typed errors (retryable vs permanent), redacting JSON logger
├── schemas/               # Canonical enums & Pydantic input/output schemas
├── preprocessing/         # Safe S3 key decoding, report_id parsing, image format checks
├── inference/             # Rekognition DetectLabels adapter, mock analyzer, conservative label normalizer
├── weather/               # WeatherProvider, OpenWeatherMap, Open-Meteo, TTL cache, fallback, factory & evidence bundle
├── vulnerability/         # Deterministic heuristic scoring policy, factors & engine
├── care_gap/              # Anchor-radius clustering & map-ready hotspot aggregation
├── matching/              # Haversine distance, eligibility rules & privacy-safe advisory matcher
├── handlers/              # S3 event parser, injectable ports, orchestrator, Lambda handler
├── tests/
│   ├── fixtures/          # Sample S3 & OpenWeatherMap payloads (no secrets or PII)
│   ├── unit/              # Pure unit tests with mocks (weather, scoring, care-gap, matching, Rekognition)
│   ├── integration/       # Mocked S3 -> orchestrator -> handler tests
│   └── manual_smoke_test.py # Interactive local runner (--image, --description, --use-rekognition, --offline)
├── docs/
│   ├── AI_DESIGN.md       # Phase 0 design & contract gap analysis
│   └── HANDOFF.md         # Cross-team handoff summary for Members 1, 2 & 4
├── main.py                # Convenience import shim (NOT an HTTP server)
├── pyproject.toml
├── requirements.txt
└── .env.example           # Placeholder env vars only
```

---

## Dependencies (Minimal)

- `pydantic>=2.6,<3.0` — Contract-aligned schema validation.
- `boto3>=1.34,<2.0` — Amazon Rekognition `DetectLabels` SDK call (lazy-imported; preinstalled in AWS Lambda Python runtimes and optional for local mock tests).
- Weather HTTP calls use Python stdlib `urllib.request` by default (zero extra dependency) with an injectable `http_get` callable.
- **No ML frameworks** (no PyTorch / TensorFlow / custom vision training) per MVP recommendation.

---

## Local Setup & Tests (No AWS Credentials Required)

Run from `pawshield/ai-service/`:

```powershell
# Using standard library unittest (zero dev dependencies needed; runs 48 offline tests)
python -m unittest discover -s tests -t . -v

# Or with pytest if installed
pytest -v

# Manual smoke test (live weather + local image validation; optional live Rekognition)
python tests/manual_smoke_test.py --image "C:\path\to\dog.jpg" --description "Stray dog shivering"
python tests/manual_smoke_test.py --offline
```

---

## Lambda Entry Point (For Member 4)

- **Production Lambda handler (wired by Member 4):** `aws/lambda/processing_entrypoint.py` (`processing_entrypoint.lambda_handler`), which wraps Member 3's `handlers.processing_handler.create_handler(...)` with Member 2's `DynamoDBReportRepository` and `ProcessingResultService`.
- **Target AWS runtime (from `aws/infrastructure/template.yaml`):** `python3.11`, `x86_64`, `timeout=60s`, `memory=512 MB`, `MAX_IMAGE_SIZE_BYTES=10485760` (10 MiB), `image/jpeg` + `image/png` only, prefix `reports/`, fallback `open_meteo`.
- **Direct standalone handler:** `handlers.processing_handler.lambda_handler` (intentionally raises `report_lookup_not_configured` / `persistence_not_configured` until wired via `create_handler(...)`).
- **Minimum IAM actions required (least privilege):**
  - `rekognition:DetectLabels`
  - `s3:GetObject` scoped strictly to `<upload-bucket>/<upload-prefix>*`
  - CloudWatch Logs write permissions (`logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents`)

---

## Disclaimers & Limitations

- Rekognition labels are probabilistic visual evidence only — **never** veterinary diagnoses of injury, illness, starvation, abandonment, age, or body temperature.
- Vulnerability scoring (`mvp-heuristic-v1.0`) is a deterministic, explainable **heuristic triage aid**, not a clinically validated medical score.
- Weather values are **never** fabricated; provider outages withhold the score explicitly (`processing_status="partial"` or `"failed"`).
- Volunteer matching is strictly **advisory** and strips `email`, `phone`, `home_address`, and exact volunteer coordinates.
- Care-gap clustering (`O(n²)`) is suitable for MVP scale (~1,000 active reports); consider geohash/grid bucketing at larger scale.
