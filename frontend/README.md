# PawShield frontend

A React + Vite + Tailwind prototype for the PawShield winter animal-protection platform.

## Requirements
- Node.js 18+
- npm

## Run locally
```bash
npm install
cp .env.example .env
npm run dev
```
Open the local URL printed by Vite (normally http://localhost:5173).

## Build
```bash
npm run build
npm run preview
```

## Demo mode and API integration
This starter is a **frontend demo**. Its sample reports and volunteer actions are local demo data; they are not sent to the backend and must not be treated as real rescue reports. `VITE_USE_MOCK_API=true` is included as the explicit starting configuration. The current UI does not yet consume backend endpoints.

Before connecting FastAPI, inspect the team's `shared/contracts/api-spec.yaml` and schemas. Implement service methods using only the approved request/response shapes. Never put secrets in `VITE_` variables. Do not calculate vulnerability scores, eligibility, or care-gap clusters in the browser.
