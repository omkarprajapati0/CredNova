# CredNova – AI-Powered Debt Recovery & Collection Management

**One Case. One Trail. Full Visibility.**

## Stack (as built on the Emergent platform)
The original brief asked for Vite + TypeScript + Supabase. This platform runs **React (CRA/craco, JavaScript) + FastAPI (Python) + MongoDB**, so the same features are delivered on that stack:

| Brief (Supabase) | CredNova implementation |
|---|---|
| Supabase Auth | Emergent-managed Clerk (email + password, Google, password reset, sessions) |
| PostgreSQL tables + RLS | MongoDB collections; every route enforces role + ownership on the server (agents only ever query `assigned_agent_user_id = me`) |
| Edge Functions | FastAPI routes (`/api/*`) – secrets never reach the browser |
| Realtime | Redis-backed WebSockets broadcast refresh events across backend instances |
| Storage | Uploaded CSVs stored with their import batch (hash, rows, raw text) in MongoDB |

## Roles
- **Manager · Level 2** (admin): everything, plus users/roles, risk-engine settings, case deletion, refunds, sample-data removal. First L2 = emails in `ADMIN_EMAIL`.
- **Manager · Level 1**: dashboards, CSV import, manual entry/edit, allocation, agents, analytics, reports, audit logs.
- **Agent**: own assigned cases only; calls, notes, visits with GPS check-in/out, promises, payment links, limited status changes.
- **Pending**: default for new sign-ups – no access until approved.

## Risk engine (model `riq-det-1.0`, configurable in Settings)
`score = Σ weightᵢ × factorᵢ` (weights sum to 100; each factor 0–1):
dpd (35, ÷90) · amount (10, ÷₹2.5L) · missed EMIs (15, ÷4) · payment history (15, missed share or Good/Average/Poor) · broken promises (15, ÷2) · interactions (10, 0.6×negative-call ratio + 0.4×sentiment).
Low ≤ 30 < Medium ≤ 70 < High. Each assessment stores inputs, contributions, explanation, recommendation, timestamp and model version.
The LLM (Claude Opus 5.5 via Emergent LLM key) only produces sentiment, summary and wording of recommendations; if it fails a keyword fallback is used and labelled.

## Payments – SANDBOX SIMULATION
No real gateway credentials were provided, so payments run through a clearly labelled simulator: link → public `/pay/:token` page → HMAC-SHA256 signed webhook → server verifies signature, amount and idempotency (unique event id + conditional `pending→successful` update) → balance, case status, promise, receipt, audit log and notifications update. Razorpay/Stripe can replace the simulator by posting their verified events into the same `process_webhook` logic.

## Email and SMS
Emergent-managed email (Resend) sends staff alerts and customer reminders. Optional Twilio SMS reminders are sent only for customers with an explicit SMS opt-in recorded on their case. Demo domains are skipped for email.

## Maps and location
Customer records can include an address. When `MAPBOX_ACCESS_TOKEN` is configured, CredNova sends that address to Mapbox for geocoding and uses Mapbox driving distances and times for allocation recommendations; configure it only if your privacy terms permit that processing. Records without an address, or without a configured Mapbox token, clearly use PIN-code coordinates and straight-line distances instead. Agents share precise GPS only while on duty.

## Run locally
Requirements: Python 3.10+, Node.js, Yarn, MongoDB, Redis, and a Clerk development application.

1. Start MongoDB and Redis (for example, `docker run --name crednova-mongo -p 27017:27017 -d mongo:7` and `docker run --name crednova-redis -p 6379:6379 -d redis:7-alpine`). Copy `backend/.env.example` to `backend/.env`; set MongoDB and Clerk values and a reachable `REDIS_URL`. Set `MAPBOX_ACCESS_TOKEN` to enable address geocoding and road-route estimates. Configure all three Twilio values to enable SMS; SMS is opt-in only.
2. In PowerShell, from the repository root:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r backend\requirements.txt
   python -m uvicorn backend.server:app --reload --host 0.0.0.0 --port 8000
   ```

3. In a second PowerShell window:

   ```powershell
   Copy-Item frontend\.env.example frontend\.env.local
   cd frontend
   corepack enable
   yarn install
   yarn start
   ```

4. Open `http://localhost:3000`. Sign up with the email configured in `ADMIN_EMAIL` to get Level 2 manager access. The API health check and docs are at `http://localhost:8000/api/health` and `http://localhost:8000/docs`.

If `REDIS_URL` is empty, live refreshes fall back to polling; if it is configured but unreachable, startup reports the Redis error. Without Mapbox, location estimates remain PIN-based. Twilio SMS is skipped until configured and consented to. The platform-managed LLM integration is optional and is not installed from public PyPI; without it, the existing deterministic/keyword fallback is used. Sample data (48 cases, 5 agents) seeds automatically on an empty database; use the sample CSV at `frontend/public/sample_overdue_accounts.csv`.

## Deployment
Use Emergent "Deploy". Clerk is promoted to production automatically; set `ADMIN_EMAIL` for Live in Manage → Secrets.

## Limitations
- Payment behavior remains the existing sandbox simulation; this change does not alter it.
- Address precision and road routing require a Mapbox access token. Without it, the app visibly falls back to PIN-code estimates and straight-line distances.
- SMS delivery requires Twilio credentials and recorded customer consent.
