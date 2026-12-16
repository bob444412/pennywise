# Pennywise

A spending analyzer MVP built with React, Python/FastAPI, and optional PostgreSQL persistence.

## What works in this first version

- Overview dashboard with sample transactions so the interface is explorable immediately.
- CSV upload with common bank-export column names (`Date`, `Description` or `Merchant`, and `Amount`).
- Rule-based transaction categories and repeated-merchant subscription estimates.
- Transaction, category, and subscription views.
- Local rule-based spending note, plus an optional **AI insight** (`POST /api/insights/llm`) powered by the Anthropic Claude API. Only aggregated category totals, counts, and subscription estimates are sent — never merchants, dates, or raw transactions (the request model rejects those fields). Without an API key, or on any provider error, it falls back to the local rule-based note, labeled `source: "rules"` vs `"llm"`.
- Optional PostgreSQL persistence when `DATABASE_URL` is configured.

## Run it locally

1. Install Node.js and Python 3.11+.
2. In the project root, run `npm install` and then `npm run dev`.
3. In another terminal, run `python -m venv .venv`, activate it, then `pip install -r backend/requirements.txt`.
4. Copy `backend/.env.example` to `backend/.env` and set any integrations you want to use. The React app works with demo data even when the API is off.
5. Start the API from the project root with `uvicorn backend.main:app --env-file backend/.env --reload --port 8000`.

For the first run, leave `DATABASE_URL` commented out; the app works without PostgreSQL. To add persistence later, create a database named `pennywise` and set `DATABASE_URL`. The local spending note needs no API key. To enable AI insights, set `ANTHROPIC_API_KEY` (and optionally `ANTHROPIC_MODEL`, default `claude-haiku-5-5`) in `backend/.env` locally or in the Render dashboard in production. Never commit the key. Note: Anthropic API billing is separate from a Claude chat subscription; set a spend limit in the Anthropic Console. The endpoint is rate-limited per IP, caches identical aggregates briefly, caps output tokens, and validates that numbers in the model output match the aggregates before returning it.

## CSV format

At minimum, include a header row and columns for a transaction date, merchant/description, and amount. Example:

```csv
Date,Description,Amount
2026-12-01,Example Streaming Service,12.99
2026-12-02,Neighborhood Grocery,-42.50
```

Income rows (payroll, direct deposit, refunds, and filled Credit-column rows in Debit/Credit exports) are skipped rather than counted as spending. Review imported data before relying on its totals. Subscription matches are estimates based on repeated merchant names.

## Current prototype limits

This is a single-user local prototype. It does not yet include sign-in, bank connections, transaction deduplication, budget management, or production data deletion controls. With a database enabled, uploaded rows are stored in the `transactions` table. Subscription matches and local observations are estimates; review them before acting.

## Docker (recommended)

```bash
docker compose up --build
# Frontend: http://localhost:8080   API: http://localhost:8000/health
```

Compose runs the React frontend (nginx), the FastAPI backend, and PostgreSQL
with healthchecks. The backend image runs as a non-root user and honors `$PORT`
for Render/Railway. To build images individually:

```bash
docker build -f backend/Dockerfile -t pennywise-backend .
docker build --build-arg VITE_API_URL=https://your-api.example.com -t pennywise-frontend .
```

## Tests & CI

```bash
pip install -r backend/requirements-dev.txt
python -m pytest backend/tests -q   # CSV parsing, categorization, dates, upload API
npm ci && npm run build             # frontend production build
```

GitHub Actions (`.github/workflows/ci.yml`) runs backend tests, the frontend
build, and both Docker builds on every push/PR to `main`.

## Deploy (free tier)

1. Push this repo to GitHub.
2. **Backend + database — Render:** New → Blueprint → connect the repo.
   `render.yaml` provisions the Docker web service and free Postgres and wires
   `DATABASE_URL` automatically. Note the API URL (e.g. `https://pennywise-api.onrender.com`).
3. **Frontend — Vercel:** Import the repo (`vercel.json` is preset for Vite).
   Set env var `VITE_API_URL` to the Render API URL, then deploy.
4. Back in Render, set `CORS_ORIGINS` to your Vercel URL and redeploy the API.
5. Verify `https://<api>/health` returns `{"status":"ok",...}` and upload
   `samples/sample-transactions.csv` (fake data) in the UI.

Architecture: React/Vite SPA → FastAPI REST API (`POST /api/analyze`,
`POST /api/insights/llm`, `GET /health`) → optional PostgreSQL persistence. Categorization is deterministic local rules. Insights are local rules by default, with an optional Anthropic LLM explanation of aggregated totals when `ANTHROPIC_API_KEY` is configured. Free tiers sleep when idle, so
the first request after a pause can take ~30–60s.
