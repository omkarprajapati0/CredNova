# CredNova (formerly RecoverIQ) – AI-Powered Debt Recovery & Collection Management

**One Case. One Trail. Full Visibility.**

## Stack (as built on the Emergent platform)
The original brief asked for Vite + TypeScript + Supabase. This platform runs **React (CRA/craco, JavaScript) + FastAPI (Python) + MongoDB**, so the same features are delivered on that stack:

| Brief (Supabase) | RecoverIQ implementation |
|---|---|
| Supabase Auth | Emergent-managed Clerk (email + password, Google, password reset, sessions) |
| PostgreSQL tables + RLS | MongoDB collections; every route enforces role + ownership on the server (agents only ever query `assigned_agent_user_id = me`) |
| Edge Functions | FastAPI routes (`/api/*`) – secrets never reach the browser |
| Realtime | 20–30 s polling of dashboards, case pages and notifications (cleans up on unmount) |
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

## Email
Emergent-managed email (Resend) sends assignment, payment and broken-promise alerts to staff and respectful reminders to customers. Addresses on `example.com` / `demo.recoveriq.in` are skipped and logged (sample data).

## Setup
Backend env (`backend/.env`): `MONGO_URL, DB_NAME, CORS_ORIGINS, CLERK_PUBLISHABLE_KEY, CLERK_SECRET_KEY, EMERGENT_LLM_KEY, EMERGENT_EMAIL_KEY, EMAIL_FROM_NAME, PAYMENT_WEBHOOK_SECRET, LLM_PROVIDER, LLM_MODEL, ADMIN_EMAIL`. Frontend: `REACT_APP_BACKEND_URL`. See `.env.example`.
Sample data (48 cases, 5 agents, flagged "Sample") seeds automatically on an empty database. Sample CSV: `frontend/public/sample_overdue_accounts.csv` (includes a duplicate and an invalid row on purpose).
Demo logins: see `memory/test_credentials.md`.

## Deployment
Use Emergent "Deploy". Clerk is promoted to production automatically; set `ADMIN_EMAIL` for Live in Manage → Secrets.

## Known limitations
- Realtime is polling, not websockets. Maps use PIN-code centroids (20 Mumbai/Thane/Navi Mumbai/Pune PINs); other PINs show as "unmapped".
- Payments are simulated (no real money). SMS is not integrated.
