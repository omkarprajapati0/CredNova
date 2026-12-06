import sys
import asyncio
import logging
import time
from contextlib import suppress
from pathlib import Path

ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(ROOT_DIR / ".env")

import os  # noqa: E402
from fastapi import FastAPI, Depends, Request, HTTPException  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi import WebSocket, WebSocketDisconnect  # noqa: E402
from starlette.middleware.cors import CORSMiddleware  # noqa: E402
from pymongo import ASCENDING, DESCENDING, IndexModel  # noqa: E402

from clerk_auth import clerk_router  # noqa: E402
from core import db, client, require_l2, audit, RETIRED_ROLES, PIN_GEO  # noqa: E402
import routes_cases  # noqa: E402
import routes_ops  # noqa: E402
import analytics  # noqa: E402
import routes_security  # noqa: E402
from security import check_rate, client_ip  # noqa: E402
from seed import seed_demo  # noqa: E402
from clerk_auth import verify_session_token  # noqa: E402
import realtime  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def ix(*fields, unique=False, sparse=False, name=None):
    keys = [(f.lstrip("-"), DESCENDING if f.startswith("-") else ASCENDING) for f in fields]
    return IndexModel(keys, name=name or "_".join(f.strip("-") for f in fields), unique=unique, sparse=sparse)


INDEXES = {
    "users": [ix("user_id", unique=True), ix("role")],
    "customers": [ix("id", unique=True), ix("customer_code", unique=True)],
    "loans": [ix("id", unique=True), ix("loan_number", unique=True), ix("customer_id")],
    "recovery_cases": [ix("id", unique=True), ix("case_number", unique=True), ix("assigned_agent_user_id", "status"), ix("assigned_agent_id"),
                       ix("-priority"), ix("risk_category"), ix("status"), ix("-updated_at"), ix("pin_code")],
    "agents": [ix("id", unique=True), ix("user_id")],
    "case_assignments": [ix("case_id", "-created_at")],
    "recovery_activities": [ix("case_id", "-created_at"), ix("-created_at"), ix("client_id", unique=True, sparse=True)],
    "call_logs": [ix("case_id"), ix("agent_user_id", "-created_at")],
    "field_visits": [ix("id", unique=True), ix("agent_user_id", "status"), ix("case_id")],
    "promise_to_pay": [ix("id", unique=True), ix("case_id", "status"), ix("status", "promised_date")],
    "payments": [ix("id", unique=True), ix("transaction_id", unique=True), ix("link_token", unique=True), ix("case_id"), ix("status", "payment_date")],
    "payment_events": [ix("event_id", unique=True)],
    "notifications": [ix("user_id", "-created_at"), ix("dedupe_key", unique=True, sparse=True)],
    "risk_assessments": [ix("case_id", "-created_at")],
    "audit_logs": [ix("-created_at"), ix("action")],
    "import_batches": [ix("id", unique=True), ix("file_hash")],
    "settings": [ix("key", unique=True)],
    "cron_runs": [ix("run_id", unique=True)],
    "user_sessions": [ix("sid", unique=True), ix("user_id", "-last_seen_at"), ix("-last_seen_at")],
}


async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)


app = FastAPI(title="CredNova API")
app.include_router(clerk_router)
app.include_router(routes_cases.router)
app.include_router(routes_ops.router)
app.include_router(analytics.router)
app.include_router(routes_security.router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "app": "CredNova"}


@app.delete("/api/demo-data")
async def purge_demo(member: dict = Depends(require_l2)):
    ids = [c["id"] for c in await db.recovery_cases.find({"is_demo": True}, {"_id": 0, "id": 1}).to_list(20000)]
    for coll in ("recovery_activities", "call_logs", "field_visits", "promise_to_pay", "payments", "risk_assessments", "case_assignments"):
        await db[coll].delete_many({"case_id": {"$in": ids}})
    await db.recovery_cases.delete_many({"is_demo": True})
    await db.loans.delete_many({"is_demo": True})
    await db.customers.delete_many({"is_demo": True})
    await db.agents.delete_many({"is_demo": True, "user_id": None})
    await audit(member, "demo.purge", "settings", "demo_data", {"cases": len(ids)})
    return {"removed_cases": len(ids)}


# Bearer tokens (not cookies) authenticate API calls, so cross-site requests never carry credentials.
app.add_middleware(CORSMiddleware, allow_credentials=False, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type", "X-Riq-Signature"])

MAX_BODY = 5 * 1024 * 1024  # largest legitimate request is a 2 MB CSV upload


@app.middleware("http")
async def guard_requests(request: Request, call_next):
    """Reject oversized bodies and floods from a single address before any work is done."""
    if request.url.path.startswith("/api/"):
        try:
            if int(request.headers.get("content-length") or 0) > MAX_BODY:
                return JSONResponse({"detail": "Request is too large"}, status_code=413)
        except ValueError:
            return JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)
        if not request.url.path.startswith("/api/__clerk"):
            try:
                check_rate("ip_global", client_ip(request), 600, 60)
            except HTTPException as e:
                return JSONResponse({"detail": e.detail}, status_code=429, headers=e.headers)
    return await call_next(request)


async def rescore_on_model_upgrade():
    """When the risk model version changes, re-score every open case once (deterministic part only, no AI calls)."""
    from risk_engine import MODEL_VERSION
    from ai_service import analyse_case
    doc = await db.settings.find_one({"key": "risk_model_version"}, {"_id": 0})
    if doc and doc.get("value") == MODEL_VERSION:
        return
    ids = [c["id"] for c in await db.recovery_cases.find({"status": {"$nin": ["closed"]}}, {"_id": 0, "id": 1}).to_list(20000)]
    for cid in ids:
        try:
            await analyse_case(cid, None, use_llm=False)
        except Exception:  # one bad record must not stop the upgrade
            logging.getLogger(__name__).exception("Re-score failed for case %s", cid)
    await db.settings.update_one({"key": "risk_model_version"}, {"$set": {"value": MODEL_VERSION}}, upsert=True)
    logging.getLogger(__name__).info("Re-scored %d cases with risk model %s", len(ids), MODEL_VERSION)


async def backfill_case_geo():
    """Keep legacy or unmapped cases at their PIN area centre without overwriting precise geocodes."""
    async for c in db.recovery_cases.find({}, {"_id": 0, "id": 1, "pin_code": 1, "city": 1, "lat": 1, "lng": 1, "geo_source": 1}):
        geo = PIN_GEO.get(c.get("pin_code") or "")
        if geo and c.get("geo_source") != "mapbox" and (c.get("city"), c.get("lat"), c.get("lng"), c.get("geo_source")) != (geo[0], geo[1], geo[2], "pincode"):
            await db.recovery_cases.update_one({"id": c["id"]}, {"$set": {"city": geo[0], "lat": geo[1], "lng": geo[2], "geo_source": "pincode"}})


@app.on_event("startup")
async def startup():
    for old, new in RETIRED_ROLES.items():
        await db.users.update_many({"role": old}, {"$set": {"role": new}})
    await ensure_indexes()
    await backfill_case_geo()
    app.state.redis = await realtime.configure_redis()
    asyncio.create_task(rescore_on_model_upgrade())
    app.state.seed_task = asyncio.create_task(seed_demo())


@app.on_event("shutdown")
async def shutdown_db_client():
    app.state.seed_task.cancel()
    with suppress(asyncio.CancelledError, Exception):
        await app.state.seed_task
    if app.state.redis:
        await app.state.redis.aclose()
    client.close()


@app.websocket("/api/ws/updates")
async def live_updates(websocket: WebSocket):
    await websocket.accept()
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        if not isinstance(auth, dict):
            raise HTTPException(401, "Authentication required")
        verify_session_token(auth.get("token", ""))
    except (asyncio.TimeoutError, WebSocketDisconnect, HTTPException):
        await websocket.close(code=4401, reason="Authentication required")
        return
    if app.state.redis is None or realtime.redis_client is None:
        await websocket.close(code=1013, reason="Live updates are not configured")
        return
    async with realtime.redis_client.pubsub() as pubsub:
        await pubsub.subscribe(realtime.CHANNEL)
        await websocket.send_json({"type": "ready"})
        heartbeat = time.monotonic()
        try:
            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
                if message:
                    await websocket.send_json({"type": "refresh"})
                    heartbeat = time.monotonic()
                elif time.monotonic() - heartbeat >= 25:
                    await websocket.send_json({"type": "ping"})
                    heartbeat = time.monotonic()
        except (WebSocketDisconnect, RuntimeError):
            return
