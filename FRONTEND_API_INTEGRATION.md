# PawShield frontend API integration

## Local development
Copy `frontend/.env.example` to `frontend/.env`. The example uses the local API and mock report fixtures.

## AWS build
After deploying the infrastructure stack, copy `frontend/.env.production.example` to `frontend/.env.production` and replace `VITE_API_BASE_URL` with the exact CloudFormation output named `ApiEndpoint` (remove any trailing slash). Keep `VITE_USE_MOCK_API=false`.

The uploaded infrastructure template defines the output as:
`https://${PawShieldHttpApi}.execute-api.${AWS::Region}.amazonaws.com`
The actual API ID and region are resolved by CloudFormation at deployment time; they are not present in the source archive.

## Report upload
The report page follows the backend's three-step flow:
1. `POST /api/v1/reports` with description, latitude, longitude, content type, and file size.
2. `PUT` to the returned S3 `upload_url`, sending only the `Content-Type` header.
3. `POST /api/v1/reports/{report_id}/confirm-upload`.

Only `image/jpeg` and `image/png` are accepted, with a 10 MiB (10,485,760 byte) limit.

## Protected routes
The API client exposes volunteer registration/profile/nearby lookup, report claiming, and status update calls. Each requires an explicit bearer token argument. The UI does not invent a login flow or store fabricated tokens; protected actions remain disabled/gated until the Member 2 D1 authentication integration supplies a token.

## Public Vite configuration
Anything prefixed with `VITE_` is bundled into client-side code. Do not add AWS access keys, secret keys, session tokens, or `WEATHER_API_KEY` to frontend environment files. Weather credentials belong in the backend/processing environment as configured by infrastructure.

## Git merge note
The supplied source archive excludes `.git`, so it cannot include or modify the live merge index/state. The root `.gitignore` in this updated source is a clean combined version with dependencies, build artifacts, environment secrets, and logs ignored while example env files remain trackable. If Git still reports an unmerged `.gitignore` in your working tree, resolve the index conflict locally by staging this merged file (`git add .gitignore`) after copying it into the repo.
