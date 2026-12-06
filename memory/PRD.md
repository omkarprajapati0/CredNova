# CredNova – PRD

## Original problem statement
"MASTER DEVELOPMENT PROMPT – CredNova – AI-Powered Debt Recovery & Collection Management Platform. Tagline: One Case. One Trail. Full Visibility." Full 21-part spec (Manager & Agent dashboards per reference images, Supabase auth/RLS/realtime/storage/edge functions, CSV import with validation & duplicate detection, deterministic configurable AI risk engine + LLM sentiment/recommendations with fallback, allocation engine with history, agent recovery workflow incl. calls/notes/visits/GPS/PTP/payment links, offline queue, Promise-to-Pay with broken escalation, payment verification via signed webhooks & idempotency with sandbox mode, analytics/reports/CSV export/print, notifications, audit logs, security, GPS privacy, responsible recovery, testing, README/.env.example/demo credentials).
User choices: sign-in Email + Google; LLM Claude Opus 5.5; payments default (no keys → clearly labelled sandbox simulation); in-app + real email; L2 manager email skipped.

## Architecture
React (CRA/craco JS, Tailwind, shadcn, Recharts, react-leaflet + OSM) + FastAPI + MongoDB (platform stack replaces Supabase). Emergent-managed Clerk auth; server-side role & ownership checks replace RLS. Emergent LLM key (Claude Opus 5.5) via emergentintegrations; Emergent-managed email. Polling replaces realtime.
Backend modules: core.py (db, roles, scope, audit, notify), risk_engine.py, ai_service.py, case_service.py, routes_cases.py, routes_ops.py, analytics.py, email_service.py, seed.py, server.py.

## Personas
Manager L2 (admin), Manager L1, Field Agent (mobile), Customer (public sandbox pay page).

## Implemented (2026-12-06)
- Auth, roles (pending default), protected routes, login/logout audit, profile/prefs, users & roles admin (L2)
- Manager dashboard (KPIs, trend 7D/30D/90D/1Y, risk donut, agent performance, locations map, recent cases/activity, key insights, AI insights, quick actions incl. reminders, overdue table)
- Agent dashboard (KPIs, my cases filters, field map, quick actions, progress ring, today's activity, upcoming visits/promises), opt-in GPS
- CSV upload (preview, server validation, in-file/DB duplicates, re-import guard, summary, history), manual entry, edit, delete (L2)
- Risk engine riq-det-1.0 configurable; assessments stored; LLM sentiment/recommendations with fallback & retry
- Allocation recommendations, assign/reassign with reason, history, workload; agents management
- Case detail: calls, notes, visits with GPS check-in/out, PTP (validation, transitions, broken→flag+notify+AI), payment links, status, email reminder, timeline, receipts
- Sandbox payment gateway: HMAC webhook, idempotent events, atomic balance decrement, open-link cap, receipts, refunds (L2)
- Analytics, Reports (filters, CSV export, print), Audit logs, Notifications (bell, digest), offline activity queue
- Fixes after test iteration 1: payment over-balance protection + atomic balance, agent history scoped to current cases, query cache cleared on sign-out/user switch
- 2026-12-06: Daily promise check cron (.emergent/crons.yml, 9:00 IST → POST /api/cron/promise-check, bearer WEBHOOK_CRON_SECRET, idempotent run_id in cron_runs) marks overdue promises broken, flags cases, alerts managers/agents; light mode (topbar toggle + Settings, html.light overrides)
- 2026-12-06: Approval dialog requires PIN codes (+city, capacity) so new agents are allocatable at once; linking an agent login backfills assigned cases; agent dashboard/case lists refresh when a new notification (e.g. assignment) arrives and on window focus
- 2026-12-06: Agent sign-up approval: any manager (L1/L2) sees "Waiting for approval" on Agents page and can Approve as Agent (POST /api/signups/{id}/approve-agent, pending→agent only, creates agent profile, audits, notifies user in-app+email); managers get an in-app alert on each new sign-up; Settings theme select applies instantly and saves; sign-in page Manager / Field Agent portal tabs with a role-mismatch screen (roles still server-assigned)

- 2026-12-06 (restore): env files recreated after import, new Clerk app, demo users re-seeded (incl. demo L2 neha.admin+clerk_test).
- 2026-12-06: Manager sign-in fix: pending users record requested portal (POST /api/me/access-request); pending page shows Manager vs Field Agent request; L2 can Approve as Manager (POST /api/signups/{id}/approve-manager → manager_l1, confirm dialog); ADMIN_EMAIL pending users auto-promoted to L2 on next sign-in; portal tabs on /sign-up too.
- 2026-12-06: Location-based allocation: agents go On duty to share live location (throttled 1/min or 150 m + 60 s heartbeat; off duty clears it; idempotent /agents/me/duty, /agents/me/location); all-India PIN centres (India Post directory, data/in_pin_geo.json, startup re-geocode); nearest-first recommendations & manual picker (/allocation/case-options/{id}) with live/area basis; one-click Auto-allocate preview/apply (/allocation/auto/preview|apply, greedy nearest with capacity, source auto_location); allocation map with agent markers.
- 2026-12-06: Reject sign-ups: Reject button + optional reason on waiting list (POST /api/signups/{id}/reject, atomic; L1 only for agent requests, L2 for manager requests); declined users see "Access request declined" page + email; L2 can restore to waiting list (POST /api/users/{id}/restore) or give a role (notifies "You're approved").
- 2026-12-06: Login fix: approved users always land on their own dashboard (portal tab mismatch now just a toast, no blocking screen); profile-load failures show Try again / Sign out instead of endless loading; Clerk profile lookups off the event loop (503 on failure, admin check throttled).
- 2026-12-06: Risk model riq-det-2.0: 8 explained factors (RBI DPD buckets, recency-weighted misses, track record, smoothed promise reliability, reachability, willingness, repayment progress, log exposure), confidence level + per-factor reasons, recovered cases score 0, auto re-score on model upgrade.
- 2026-12-06: Security hardening: Clerk JWT (RS256/JWKS) + authorized-party (azp vs Origin/Referer) check, CSRF guard for cookie-auth writes, CORS without credentials; session tracking (db.user_sessions) + manager session controls (/api/security/sessions, revoke, revoke-all; L1 agents only) + "Where you're signed in" for everyone, revoked sessions blocked server-side; rate limits (per-user/per-IP sliding windows, global 600/min/IP, trusted-proxy XFF hops=2 via TRUSTED_PROXY_HOPS), 5 MB body cap; PII masking on all lists/dashboards (detail full + audit case.pii_view); CSV upload checks (name/type/binary/formula/ID/history) and export formula-injection guard; re-score after promise + payment.

- 2026-12-06: Layout fixes: Donut ring no longer squeezed (shrink-0, wrap, money format in legend); width-aware bar axis labels (angle when tight) + legend order; KPI sparkline no longer overlaps captions; Clerk OTP boxes visible; History rows wrap cleanly. Verified iterations 9-10.

## Backlog
- P0: (done) Shared demo logins (password CredNova@2026): admin+clerk_test@example.com (L2, ADMIN_EMAIL), manager+clerk_test@example.com (L1), agent+clerk_test@example.com (agent). it24.omkar.prajapati access removed (pending+declined).
- P1: scheduled sweep for broken promises (cron); retry queue on 5xx; manager portfolio scoping; block assigning to agents without login; session revocation check; sample-data purge safety for shared customers
- P2: real gateway (Razorpay), SMS, websockets realtime, street-level geocoding, road travel time instead of straight-line km
