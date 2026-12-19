# PawShield – Private S3 Bucket Configuration & Upload Contract (Member 4 ↔ Member 2)

> **Status:** Defined in [template.yaml](infrastructure/template.yaml). **NOT deployed.** Live public-access denial checks are **pending** until the `dev` stack is provisioned.

## 1. Security Configuration (`ImagesBucket` & `ImagesBucketPolicy`)

| Control | Setting | Notes |
|---|---|---|
| **Public Access** | `BlockPublicAcls: true`, `BlockPublicPolicy: true`, `IgnorePublicAcls: true`, `RestrictPublicBuckets: true` | All 4 Block Public Access settings enabled |
| **Object Ownership** | `BucketOwnerEnforced` | ACLs disabled; bucket owner owns all objects |
| **Encryption at Rest** | SSE-S3 (`AES256`) default bucket encryption | Automatic; **no** `Deny` policy on missing `x-amz-server-side-encryption` header so browser presigned PUTs without that header continue to work |
| **Encryption in Transit** | Bucket policy `Deny` on `s3:*` when `aws:SecureTransport == "false"` | HTTPS-only for all requests |
| **Credentials in Frontend** | **Forbidden** | Browser uploads strictly via short-lived backend-signed presigned `PUT` URLs |
| **Tags** | `Project`, `Environment`, `Owner`, `ManagedBy=sam`, `Component=image-storage` | Cost & ownership tracking |
| **Deletion Safety** | `prod`: `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain` | `dev` allows stack cleanup once emptied |

## 2. Lifecycle & Retention Policy

- **Configured now:** `AbortIncompleteMultipartUploads` after `1 day` (prevents orphaned partial-upload storage charges; never deletes completed report photos).
- **Object expiration / retention:** **NOT configured yet** (intentionally deferred until the team decides how long rescue report images must be retained).

## 3. Approved Object Key Convention & `report_id` Resolution

Verified directly against Member 2 (`origin/feature/backend:backend/app/services/report_service.py`) and [report-schema.json](../shared/contracts/report-schema.json):

- **Pattern:** `reports/{report_id}/{uuid4_hex}.{ext}`
  - Example: `reports/550e8400-e29b-41d4-a716-446655440000/9f8e7d6c5b4a3210fedcba9876543210.jpg`
  - Matches `report-schema.json` regex: `^reports/[0-9a-fA-F-]+/.+$`
  - Generated **exclusively by Member 2's backend** (never client-supplied) — prevents overwrite collisions, guessable keys, path traversal, and PII leakage in object keys.
- **How `report_id` is resolved:**
  1. S3 `ObjectCreated:*` notification triggers `ProcessingFunction` on prefix `reports/`.
  2. Member 3's `parse_image_key` URL-decodes the S3 key once, rejects `..` / absolute paths, verifies prefix `reports/`, and extracts `{report_id}` (the second path segment).
  3. Processing fetches authoritative report metadata (`latitude`, `longitude`, `description`, `status`, expected `image_key`) from DynamoDB using `report_id` — never trusting S3 metadata alone.

## 4. Upload Constraints, Headers & Object Metadata

| Property | Value | Source / Note |
|---|---|---|
| **HTTP Method** | `PUT` (raw binary body, not `multipart/form-data`) | Presigned by `S3ObjectStorageService.generate_upload_url` |
| **Presigned URL TTL** | `300` seconds (5 min; parameter range `60–900`) | Never logged or persisted in DynamoDB |
| **Allowed Content Types (AWS)** | `image/jpeg`, `image/png` | `ALLOWED_IMAGE_CONTENT_TYPES` override in SAM for Rekognition `DetectLabels` compatibility (`R10`: align backend/OpenAPI/UI to drop `image/webp`) |
| **Max File Size** | `10485760` bytes (`10 MiB`) | Validated at `POST /api/v1/reports`, re-verified via `HeadObject` in `confirm-upload`, and enforced by AI event parser (`R11`) |
| **Required Header** | `Content-Type` (exact match with `POST /api/v1/reports`) | Bound into presigned `PUT` signature |
| **Custom Object Metadata / Tags** | None required from browser | Avoid sending unvalidated client metadata or PII; authoritative fields live in DynamoDB |
| **Upload Completion Check** | `POST /api/v1/reports/{id}/confirm-upload` | Calls `s3:HeadObject` to verify existence, `ContentType`, and `ContentLength`; idempotent if S3 event processed first |

## 5. Restrictive CORS Configuration

Configured on `ImagesBucket` in [template.yaml](infrastructure/template.yaml):
- `AllowedOrigins`: `!Ref AllowedCorsOrigins` (explicit HTTPS frontend origin(s); **no `*`** in `dev` or `prod`; **no `localhost`** in `prod`)
- `AllowedMethods`: `["PUT"]` *(Note: standard `<img src="<presigned-get-url>">` works without S3 `GET` CORS; add `GET` only if the frontend explicitly performs `fetch()`/`canvas` reads on presigned GET URLs)*
- `AllowedHeaders`: `["Content-Type"]`
- `MaxAge`: `300`

## 6. Member 2 Handoff Outputs (from CloudFormation Stack)

| CloudFormation Output | Backend Env Var / Contract Use |
|---|---|
| `ImagesBucketName` | `S3_IMAGES_BUCKET` |
| `AwsRegion` | `AWS_REGION` |
| `ImagesKeyConvention` | `reports/{report_id}/{uuid4_hex}.{ext}` |
| `ImagesAllowedContentTypes` | `ALLOWED_IMAGE_CONTENT_TYPES` (`image/jpeg,image/png`) |
| `ImagesCorsAllowedMethods` | `PUT` |
| `ImagesCorsAllowedHeaders` | `Content-Type` |
| `PresignedUrlTtlSeconds` | `PRESIGNED_URL_TTL_SECONDS` (`300`) |
| `MaxImageSizeBytes` | `MAX_IMAGE_SIZE_BYTES` (`10485760`) |

## 7. Live Verification (Run After `dev` Stack Deployment)

Once `pawshield-dev` is deployed, verify public access is blocked and unauthenticated requests are denied:

```powershell
python aws/scripts/verify_s3_security.py --bucket <ImagesBucketName> --region ap-south-1
```

Expected:
- All 4 Block Public Access settings = `True`
- Default encryption = `AES256`
- Unauthenticated HTTPS request to `https://<bucket>.s3.<region>.amazonaws.com/reports/nonexistent-test/probe.jpg` → **HTTP `403`** (never `200`)
- Unauthenticated HTTP (non-TLS) request → **HTTP `403`** (or refused)
