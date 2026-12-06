import logging
import hmac
import json
import math
import os
import secrets
import hashlib
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, BackgroundTasks
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from security import limit_user, limit_ip
from core import (db, new_id, now_iso, today_str, require_staff, require_manager, require_l2, get_case_for, case_scope,
                  audit, add_activity, notify, manager_user_ids, is_manager)
from ai_service import analyse_case
from email_service import send_customer_reminder
from sms_service import send_customer_reminder as send_customer_sms

router = APIRouter(prefix="/api")
WEBHOOK_SECRET = os.environ["PAYMENT_WEBHOOK_SECRET"]
CALL_OUTCOMES = {"connected", "not_answered", "busy", "promise_to_pay", "refused", "wrong_number"}
CALL_LABELS = {"connected": "Connected", "not_answered": "Not answered", "busy": "Busy", "promise_to_pay": "Promise to pay",
               "refused": "Refused to pay", "wrong_number": "Wrong number"}


async def _dedupe(client_id: str | None):
    if client_id and await db.recovery_activities.find_one({"client_id": client_id}, {"_id": 1}):
        return True
    return False


def _owner_ok(member: dict, case: dict):
    if not is_manager(member) and case.get("assigned_agent_user_id") != member["user_id"]:
        raise HTTPException(403, "Only the assigned agent can record activity on this case")


async def _bump_contacted(case: dict):
    if case["status"] in ("new", "assigned"):
        await db.recovery_cases.update_one({"id": case["id"]}, {"$set": {"status": "contacted"}})

# ---------- calls & notes ----------


class CallIn(BaseModel):
    outcome: str
    notes: str = Field(default="", max_length=1000)
    duration_sec: int = Field(default=0, ge=0, le=7200)
    follow_up_date: str = ""
    client_id: str = Field(default="", max_length=64)


def _valid_future(d: str, max_days: int = 90) -> bool:
    try:
        x = date.fromisoformat(d)
    except ValueError:
        return False
    return date.today() <= x <= date.today() + timedelta(days=max_days)


@router.post("/cases/{case_id}/calls")
async def log_call(case_id: str, body: CallIn, bg: BackgroundTasks, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("calls", 60, 60))):
    case = await get_case_for(member, case_id)
    _owner_ok(member, case)
    if body.outcome not in CALL_OUTCOMES:
        raise HTTPException(422, "Unknown call outcome")
    if body.follow_up_date and not _valid_future(body.follow_up_date):
        raise HTTPException(422, "Follow-up date must be within the next 90 days")
    if await _dedupe(body.client_id):
        return {"duplicate": True}
    call = {"id": new_id(), "case_id": case_id, "case_number": case["case_number"], "customer_name": case["customer_name"],
            "customer_id": case["customer_id"], "agent_user_id": member["user_id"],
            "agent_name": member.get("name"), "outcome": body.outcome, "notes": body.notes, "duration_sec": body.duration_sec,
            "follow_up_date": body.follow_up_date, "created_at": now_iso()}
    try:
        await add_activity(case_id, "call", f"Call – {CALL_LABELS[body.outcome]}", member,
                           {"text": body.notes, "outcome": body.outcome, "follow_up_date": body.follow_up_date}, body.client_id or None)
    except DuplicateKeyError:
        return {"duplicate": True}
    await db.call_logs.insert_one(dict(call))
    upd = {"updated_at": now_iso(), "last_contact_at": now_iso()}
    if body.follow_up_date:
        upd.update({"follow_up_date": body.follow_up_date, "status": "follow_up" if case["status"] in ("new", "assigned", "contacted") else case["status"]})
    await db.recovery_cases.update_one({"id": case_id}, {"$set": upd})
    if not body.follow_up_date and body.outcome in ("connected", "promise_to_pay"):
        await _bump_contacted(case)
    await audit(member, "call.log", "recovery_case", case_id, {"outcome": body.outcome})
    bg.add_task(analyse_case, case_id, member, True)
    return call


class NoteIn(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    client_id: str = Field(default="", max_length=64)


@router.post("/cases/{case_id}/notes")
async def add_note(case_id: str, body: NoteIn, bg: BackgroundTasks, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("notes", 60, 60))):
    case = await get_case_for(member, case_id)
    _owner_ok(member, case)
    if await _dedupe(body.client_id):
        return {"duplicate": True}
    try:
        act = await add_activity(case_id, "note", "Note added", member, {"text": body.text}, body.client_id or None)
    except DuplicateKeyError:
        return {"duplicate": True}
    await audit(member, "note.add", "recovery_case", case_id)
    bg.add_task(analyse_case, case_id, member, True)
    return act

# ---------- field visits ----------


class VisitIn(BaseModel):
    scheduled_at: str
    address: str = Field(default="", max_length=300)
    purpose: str = Field(default="", max_length=300)
    client_id: str = Field(default="", max_length=64)


@router.post("/cases/{case_id}/visits")
async def schedule_visit(case_id: str, body: VisitIn, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("visits", 30, 60))):
    case = await get_case_for(member, case_id)
    _owner_ok(member, case)
    try:
        when = datetime.fromisoformat(body.scheduled_at)
    except ValueError:
        raise HTTPException(422, "Invalid visit date/time")
    if when.date() < date.today() or when.date() > date.today() + timedelta(days=60):
        raise HTTPException(422, "Visit must be scheduled within the next 60 days")
    if await _dedupe(body.client_id):
        return {"duplicate": True}
    visit = {"id": new_id(), "case_id": case_id, "case_number": case["case_number"], "customer_name": case["customer_name"],
             "agent_user_id": case.get("assigned_agent_user_id") or member["user_id"], "agent_name": case.get("assigned_agent_name") or member.get("name"),
             "scheduled_at": body.scheduled_at, "address": body.address or case.get("city", ""), "purpose": body.purpose,
             "status": "scheduled", "lat": case.get("lat"), "lng": case.get("lng"), "created_at": now_iso()}
    await db.field_visits.insert_one(dict(visit))
    await add_activity(case_id, "visit", f"Field visit scheduled for {body.scheduled_at.replace('T', ' ')}", member,
                       {"text": body.purpose}, body.client_id or None)
    await audit(member, "visit.schedule", "field_visit", visit["id"], {"case": case["case_number"]})
    await notify([visit["agent_user_id"]], "visit", "Visit scheduled", f"{case['customer_name']} on {body.scheduled_at.replace('T', ' ')}", f"/cases/{case_id}")
    return visit


class GeoIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy: float = Field(default=0, ge=0)
    notes: str = Field(default="", max_length=1000)
    outcome: str = Field(default="", max_length=60)


def _km(a_lat, a_lng, b_lat, b_lng) -> float | None:
    if None in (a_lat, a_lng, b_lat, b_lng):
        return None
    p = math.pi / 180
    h = 0.5 - math.cos((b_lat - a_lat) * p) / 2 + math.cos(a_lat * p) * math.cos(b_lat * p) * (1 - math.cos((b_lng - a_lng) * p)) / 2
    return round(12742 * math.asin(math.sqrt(h)), 2)


async def _visit_for(member: dict, visit_id: str) -> tuple[dict, dict]:
    visit = await db.field_visits.find_one({"id": visit_id}, {"_id": 0})
    if not visit:
        raise HTTPException(404, "Visit not found")
    case = await get_case_for(member, visit["case_id"])
    _owner_ok(member, case)
    return visit, case


@router.post("/visits/{visit_id}/checkin")
async def checkin(visit_id: str, body: GeoIn, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("visit_geo", 30, 60))):
    visit, case = await _visit_for(member, visit_id)
    if visit["status"] != "scheduled":
        raise HTTPException(409, f"Visit is already {visit['status']}")
    dist = _km(body.lat, body.lng, case.get("lat"), case.get("lng"))
    upd = {"status": "in_progress", "checkin_at": now_iso(), "checkin_lat": round(body.lat, 5), "checkin_lng": round(body.lng, 5),
           "checkin_accuracy": body.accuracy, "distance_km": dist}
    await db.field_visits.update_one({"id": visit_id, "status": "scheduled"}, {"$set": upd})
    await add_activity(case["id"], "visit", "GPS check-in at customer location" + (f" ({dist} km from PIN centroid)" if dist is not None else ""), member)
    await audit(member, "visit.gps_checkin", "field_visit", visit_id, {"distance_km": dist})
    return {**visit, **upd}


@router.post("/visits/{visit_id}/checkout")
async def checkout(visit_id: str, body: GeoIn, bg: BackgroundTasks, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("visit_geo", 30, 60))):
    visit, case = await _visit_for(member, visit_id)
    if visit["status"] != "in_progress":
        raise HTTPException(409, "Check in before checking out")
    upd = {"status": "completed", "checkout_at": now_iso(), "checkout_lat": round(body.lat, 5), "checkout_lng": round(body.lng, 5),
           "outcome": body.outcome, "notes": body.notes}
    await db.field_visits.update_one({"id": visit_id, "status": "in_progress"}, {"$set": upd})
    await add_activity(case["id"], "visit", f"Field visit completed – {body.outcome or 'visited'}", member, {"text": body.notes})
    await _bump_contacted(case)
    await audit(member, "visit.complete", "field_visit", visit_id, {"outcome": body.outcome})
    if body.notes:
        bg.add_task(analyse_case, case["id"], member, True)
    return {**visit, **upd}


class VisitCancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/visits/{visit_id}/cancel")
async def cancel_visit(visit_id: str, body: VisitCancelIn, member: dict = Depends(require_staff)):
    visit, case = await _visit_for(member, visit_id)
    if visit["status"] != "scheduled":
        raise HTTPException(409, "Only scheduled visits can be cancelled")
    await db.field_visits.update_one({"id": visit_id}, {"$set": {"status": "cancelled", "notes": body.reason}})
    await add_activity(case["id"], "visit", "Field visit cancelled", member, {"text": body.reason})
    return {"ok": True}

# ---------- promise to pay ----------


class PtpIn(BaseModel):
    amount: float = Field(gt=0)
    promised_date: str
    follow_up_date: str = ""
    notes: str = Field(default="", max_length=500)
    client_id: str = Field(default="", max_length=64)


@router.post("/cases/{case_id}/promises")
async def create_promise(case_id: str, body: PtpIn, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("promises", 30, 60))):
    case = await get_case_for(member, case_id)
    _owner_ok(member, case)
    if not _valid_future(body.promised_date, 60):
        raise HTTPException(422, "Promised date must be today or within the next 60 days")
    if body.follow_up_date and (not _valid_future(body.follow_up_date, 60) or body.follow_up_date > body.promised_date):
        raise HTTPException(422, "Follow-up date must be between today and the promised date")
    if body.amount > case["outstanding"]:
        raise HTTPException(422, "Promised amount cannot exceed the outstanding balance")
    if await db.promise_to_pay.find_one({"case_id": case_id, "status": "pending"}, {"_id": 1}):
        raise HTTPException(409, "This case already has a pending promise. Resolve it first.")
    if await _dedupe(body.client_id):
        return {"duplicate": True}
    ptp = {"id": new_id(), "case_id": case_id, "case_number": case["case_number"], "customer_id": case["customer_id"],
           "customer_name": case["customer_name"], "amount": round(body.amount, 2), "promised_date": body.promised_date,
           "follow_up_date": body.follow_up_date or body.promised_date, "status": "pending", "notes": body.notes,
           "agent_user_id": case.get("assigned_agent_user_id"), "created_by": member["user_id"], "created_by_name": member.get("name"),
           "history": [{"status": "pending", "by": member.get("name"), "at": now_iso()}], "created_at": now_iso(), "updated_at": now_iso()}
    await db.promise_to_pay.insert_one(dict(ptp))
    await db.recovery_cases.update_one({"id": case_id}, {"$set": {"status": "promise_to_pay", "follow_up_date": ptp["follow_up_date"], "updated_at": now_iso()}})
    await add_activity(case_id, "promise", f"Promise-to-Pay ₹{body.amount:,.0f} by {body.promised_date}", member, {"text": body.notes}, body.client_id or None)
    await audit(member, "ptp.create", "promise_to_pay", ptp["id"], {"amount": body.amount, "date": body.promised_date})
    await analyse_case(case_id, member, use_llm=False)  # promise reliability changes the score
    ptp.pop("_id", None)
    return ptp


TRANSITIONS = {"pending": {"fulfilled", "broken", "cancelled"}}


async def mark_broken(ptp: dict, actor: dict | None, reason: str):
    res = await db.promise_to_pay.update_one({"id": ptp["id"], "status": "pending"}, {
        "$set": {"status": "broken", "updated_at": now_iso()}, "$push": {"history": {"status": "broken", "by": actor.get("name") if actor else "System", "at": now_iso(), "reason": reason}}})
    if not res.modified_count:
        return False
    await db.recovery_cases.update_one({"id": ptp["case_id"]}, {"$set": {"flagged": True, "status": "follow_up", "updated_at": now_iso()}, "$inc": {"broken_promises": 1}})
    await add_activity(ptp["case_id"], "promise", f"Promise of ₹{ptp['amount']:,.0f} broken – case flagged", actor, {"text": reason})
    await audit(actor, "ptp.broken", "promise_to_pay", ptp["id"], {"reason": reason})
    a = await analyse_case(ptp["case_id"], actor, use_llm=True)
    await notify(await manager_user_ids() + [ptp.get("agent_user_id")], "broken_promise", f"Broken promise on {ptp['case_number']}",
                 f"{ptp['customer_name']} missed ₹{ptp['amount']:,.0f} due {ptp['promised_date']}. Suggested: {a.get('next_best_action', '')}",
                 f"/cases/{ptp['case_id']}", email=True)
    return True


async def sweep_promises() -> int:
    overdue = await db.promise_to_pay.find({"status": "pending", "promised_date": {"$lt": today_str()}}, {"_id": 0}).to_list(500)
    broken = 0
    for p in overdue:
        broken += bool(await mark_broken(p, None, "Promised date passed without a verified payment"))
    return broken


async def daily_promise_check(run_id: str):
    try:
        broken = await sweep_promises()
        due = await db.promise_to_pay.find({"status": "pending", "promised_date": today_str()}, {"_id": 0}).to_list(500)
        by_agent = {}
        for p in due:
            by_agent.setdefault(p.get("agent_user_id"), []).append(p)
        for uid, items in by_agent.items():
            await notify([uid], "follow_up", "Promises due today", ", ".join(f"{p['customer_name']} ₹{p['amount']:,.0f}" for p in items[:5]), "")
        summary = f"{broken} promise(s) marked broken (cases flagged), {len(due)} due today."
        await notify(await manager_user_ids(), "digest", "Daily promise check", summary, "/cases", email=broken > 0)
        await audit(None, "cron.promise_check", "promise_to_pay", run_id, {"broken": broken, "due_today": len(due)})
        await db.cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "done", "broken": broken, "due_today": len(due), "finished_at": now_iso()}})
    except Exception as e:
        await db.cron_runs.update_one({"run_id": run_id}, {"$set": {"status": "failed", "error": str(e)[:300]}})


@router.post("/cron/promise-check")
async def cron_promise_check(request: Request, bg: BackgroundTasks):
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else ""
    if not token or not hmac.compare_digest(token, os.environ["WEBHOOK_CRON_SECRET"]):
        raise HTTPException(401, "Unauthorized")
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        raise HTTPException(400, "Invalid body")
    run_id = request.headers.get("x-webhook-id") or (body or {}).get("run_id") or f"manual-{today_str()}"
    try:
        await db.cron_runs.insert_one({"run_id": run_id, "job": "promise-check", "status": "queued", "created_at": now_iso()})
    except DuplicateKeyError:
        return {"accepted": True, "duplicate": True}
    bg.add_task(daily_promise_check, run_id)
    return {"accepted": True}


class PtpStatusIn(BaseModel):
    status: str
    reason: str = Field(default="", max_length=300)


@router.patch("/promises/{ptp_id}")
async def update_promise(ptp_id: str, body: PtpStatusIn, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("promises", 30, 60))):
    ptp = await db.promise_to_pay.find_one({"id": ptp_id}, {"_id": 0})
    if not ptp:
        raise HTTPException(404, "Promise not found")
    case = await get_case_for(member, ptp["case_id"])
    _owner_ok(member, case)
    if body.status not in TRANSITIONS.get(ptp["status"], set()):
        raise HTTPException(409, f"Cannot change a {ptp['status']} promise to {body.status}")
    if body.status == "fulfilled":
        paid = await db.payments.find({"case_id": ptp["case_id"], "status": "successful", "verified_at": {"$gte": ptp["created_at"]}}, {"_id": 0, "amount": 1}).to_list(100)
        if sum(p["amount"] for p in paid) < ptp["amount"]:
            raise HTTPException(409, "A promise is fulfilled only after verified payments cover the promised amount")
    if body.status == "broken":
        await mark_broken(ptp, member, body.reason or "Marked broken by user")
        return {"ok": True}
    await db.promise_to_pay.update_one({"id": ptp_id, "status": "pending"}, {"$set": {"status": body.status, "updated_at": now_iso()},
                                       "$push": {"history": {"status": body.status, "by": member.get("name"), "at": now_iso(), "reason": body.reason}}})
    await add_activity(ptp["case_id"], "promise", f"Promise {body.status}", member, {"text": body.reason})
    await audit(member, f"ptp.{body.status}", "promise_to_pay", ptp_id)
    return {"ok": True}


@router.get("/promises")
async def list_promises(member: dict = Depends(require_staff), status: str = ""):
    await sweep_promises()
    f = {} if is_manager(member) else {"agent_user_id": member["user_id"]}
    if status == "upcoming":
        f.update({"status": "pending", "promised_date": {"$gte": today_str()}})
    elif status:
        f["status"] = status
    return await db.promise_to_pay.find(f, {"_id": 0}).sort("promised_date", 1).to_list(300)

# ---------- payments (sandbox simulation gateway) ----------


class PaymentIn(BaseModel):
    amount: float = Field(gt=0)
    channel: str = Field(default="digital", pattern="^(digital|field)$")


@router.post("/cases/{case_id}/payments")
async def create_payment(case_id: str, body: PaymentIn, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("payment_links", 10, 60))):
    case = await get_case_for(member, case_id)
    _owner_ok(member, case)
    pending = await db.payments.find({"case_id": case_id, "status": {"$in": ["pending", "processing"]}}, {"_id": 0, "amount": 1}).to_list(100)
    if body.amount + sum(x["amount"] for x in pending) > case["outstanding"] + 0.001:
        raise HTTPException(422, "Amount plus open payment links exceeds the outstanding balance")
    if case["status"] in ("recovered", "closed"):
        raise HTTPException(409, "Case is already closed")
    token = secrets.token_urlsafe(18)
    pay = {"id": new_id(), "transaction_id": f"TXN-{secrets.token_hex(5).upper()}", "case_id": case_id, "case_number": case["case_number"],
           "customer_id": case["customer_id"], "customer_name": case["customer_name"], "loan_number": case["loan_number"],
           "amount": round(body.amount, 2), "currency": "INR", "status": "pending", "channel": body.channel, "mode": "simulation",
           "gateway": "CredNova Sandbox Simulator", "link_token": token, "agent_id": case.get("assigned_agent_id"),
           "agent_user_id": case.get("assigned_agent_user_id"), "agent_name": case.get("assigned_agent_name"),
           "created_by": member["user_id"], "created_at": now_iso(), "payment_date": None, "transaction_reference": None}
    await db.payments.insert_one(dict(pay))
    await add_activity(case_id, "payment", f"Payment link shared for ₹{body.amount:,.0f} (sandbox)", member, {"transaction_id": pay["transaction_id"]})
    await audit(member, "payment.link_created", "payment", pay["id"], {"amount": body.amount, "mode": "simulation"})
    pay.pop("_id", None)
    return {**pay, "pay_path": f"/pay/{token}"}


@router.get("/public/pay/{token}")
async def public_payment(token: str, _rl: None = Depends(limit_ip("public_pay", 30, 60))):
    p = await db.payments.find_one({"link_token": token}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Payment link not found")
    name = p["customer_name"].split(" ")[0]
    return {"customer_first_name": name, "loan_number": "XXXX" + p["loan_number"][-4:], "amount": p["amount"], "status": p["status"],
            "transaction_id": p["transaction_id"], "mode": p["mode"], "receipt_number": p.get("receipt_number"), "paid_at": p.get("payment_date")}


class SimIn(BaseModel):
    outcome: str = Field(pattern="^(success|failure|pending)$")


def sign(payload: bytes) -> str:
    return hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha256).hexdigest()


@router.post("/public/pay/{token}/simulate")
async def simulate_payment(token: str, body: SimIn, _rl: None = Depends(limit_ip("public_pay_sim", 10, 60))):
    p = await db.payments.find_one({"link_token": token}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Payment link not found")
    if p["status"] != "pending":
        raise HTTPException(409, f"Payment is already {p['status']}")
    if body.outcome == "pending":
        return {"status": "pending", "message": "Gateway still processing; payment stays pending until verified."}
    event = {"event_id": f"evt_{secrets.token_hex(8)}", "type": "payment.captured" if body.outcome == "success" else "payment.failed",
             "transaction_id": p["transaction_id"], "amount": p["amount"], "gateway_reference": f"SIMREF{secrets.token_hex(6).upper()}",
             "created_at": now_iso()}
    raw = json.dumps(event, separators=(",", ":")).encode()
    return await process_webhook(raw, sign(raw))


async def process_webhook(raw: bytes, signature: str) -> dict:
    if not hmac.compare_digest(sign(raw), signature or ""):
        raise HTTPException(401, "Invalid webhook signature")
    ev = json.loads(raw)
    try:
        await db.payment_events.insert_one({"event_id": ev["event_id"], "transaction_id": ev["transaction_id"], "type": ev["type"], "received_at": now_iso()})
    except DuplicateKeyError:
        return {"duplicate": True, "message": "Event already processed"}
    p = await db.payments.find_one({"transaction_id": ev["transaction_id"]}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Unknown transaction")
    if abs(float(ev["amount"]) - p["amount"]) > 0.001:
        await audit(None, "payment.amount_mismatch", "payment", p["id"], {"expected": p["amount"], "got": ev["amount"]})
        raise HTTPException(422, "Amount mismatch – payment left pending")
    if ev["type"] == "payment.failed":
        await db.payments.update_one({"id": p["id"], "status": "pending"}, {"$set": {"status": "failed", "transaction_reference": ev["gateway_reference"], "updated_at": now_iso()}})
        await add_activity(p["case_id"], "payment", f"Payment of ₹{p['amount']:,.0f} failed (sandbox)", None)
        await audit(None, "payment.failed", "payment", p["id"])
        await notify([p.get("agent_user_id")], "payment", "Payment failed", f"{p['customer_name']} · ₹{p['amount']:,.0f}", f"/cases/{p['case_id']}")
        return {"status": "failed"}
    receipt = f"CN-SIM-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    claimed = await db.payments.update_one({"id": p["id"], "status": "pending"}, {"$set": {"status": "processing", "updated_at": now_iso()}})
    if not claimed.modified_count:
        return {"duplicate": True, "message": "Payment already finalised"}
    # Atomic balance decrement: only applies while the remaining balance still covers this payment.
    case = await db.recovery_cases.find_one_and_update({"id": p["case_id"], "outstanding": {"$gte": p["amount"] - 0.001}},
                                                       {"$inc": {"outstanding": -p["amount"]}}, projection={"_id": 0}, return_document=True)
    if not case:
        await db.payments.update_one({"id": p["id"]}, {"$set": {"status": "failed", "failure_reason": "Amount exceeds remaining balance", "updated_at": now_iso()}})
        await audit(None, "payment.rejected_over_balance", "payment", p["id"], {"amount": p["amount"]})
        raise HTTPException(409, "Payment exceeds the remaining balance and was not applied")
    new_bal = round(max(case["outstanding"], 0), 2)
    status = "recovered" if new_bal <= 0.001 else "partially_paid"
    await db.recovery_cases.update_one({"id": case["id"]}, {"$set": {"outstanding": new_bal, "status": status, "updated_at": now_iso(),
                                                                     **({"closed_at": now_iso(), "flagged": False} if status == "recovered" else {})}})
    await db.loans.update_one({"id": case["loan_id"]}, {"$set": {"outstanding": new_bal, "updated_at": now_iso()}})
    await db.payments.update_one({"id": p["id"]}, {"$set": {
        "status": "successful", "transaction_reference": ev["gateway_reference"], "payment_date": now_iso(), "verified_at": now_iso(),
        "receipt_number": receipt, "verification": "hmac_sha256_webhook", "updated_at": now_iso()}})
    await add_activity(case["id"], "payment", f"Payment ₹{p['amount']:,.0f} verified (sandbox) – balance ₹{new_bal:,.0f}", None,
                       {"receipt": receipt, "transaction_id": p["transaction_id"]})
    await audit(None, "payment.verified", "payment", p["id"], {"amount": p["amount"], "receipt": receipt, "mode": "simulation", "new_balance": new_bal})
    pend = await db.promise_to_pay.find_one({"case_id": case["id"], "status": "pending"}, {"_id": 0})
    if pend:
        paid = await db.payments.find({"case_id": case["id"], "status": "successful", "verified_at": {"$gte": pend["created_at"]}}, {"_id": 0, "amount": 1}).to_list(100)
        if sum(x["amount"] for x in paid) >= pend["amount"]:
            await db.promise_to_pay.update_one({"id": pend["id"], "status": "pending"}, {"$set": {"status": "fulfilled", "updated_at": now_iso()},
                                               "$push": {"history": {"status": "fulfilled", "by": "System", "at": now_iso()}}})
            await add_activity(case["id"], "promise", "Promise fulfilled by verified payment", None)
    try:
        await analyse_case(case["id"], None, use_llm=False)  # balance and repayment progress changed
    except Exception:
        logging.getLogger(__name__).exception("Re-score after payment failed for %s", case["id"])
    await notify(await manager_user_ids() + [p.get("agent_user_id")], "payment", f"Payment received – ₹{p['amount']:,.0f}",
                 f"{p['customer_name']} ({p['case_number']}) · sandbox simulation · receipt {receipt}", f"/cases/{case['id']}", email=True)
    return {"status": "successful", "receipt_number": receipt, "new_balance": new_bal}


@router.post("/payments/webhook")
async def payment_webhook(request: Request, _rl: None = Depends(limit_ip("webhook", 120, 60))):
    return await process_webhook(await request.body(), request.headers.get("x-riq-signature", ""))


async def _own_case_ids(member: dict) -> list[str]:
    return [c["id"] for c in await db.recovery_cases.find({"assigned_agent_user_id": member["user_id"]}, {"_id": 0, "id": 1}).to_list(5000)]


async def _history_scope(member: dict) -> dict:
    # Agents see history only for cases currently assigned to them.
    return {} if is_manager(member) else {"case_id": {"$in": await _own_case_ids(member)}}


@router.get("/payments")
async def list_payments(member: dict = Depends(require_staff), status: str = "", case_id: str = ""):
    f = await _history_scope(member)
    if status:
        f["status"] = status
    if case_id:
        f["case_id"] = case_id if is_manager(member) or case_id in f["case_id"]["$in"] else "__none__"
    return await db.payments.find(f, {"_id": 0, "link_token": 0}).sort("created_at", -1).to_list(500)


@router.get("/payments/{payment_id}/receipt")
async def receipt(payment_id: str, member: dict = Depends(require_staff)):
    p = await db.payments.find_one({"id": payment_id, **(await _history_scope(member))}, {"_id": 0, "link_token": 0})
    if not p or p["status"] not in ("successful", "refunded"):
        raise HTTPException(404, "Receipt available only for verified payments")
    return p


class RefundIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/payments/{payment_id}/refund")
async def refund(payment_id: str, body: RefundIn, member: dict = Depends(require_l2), _rl: dict = Depends(limit_user("refunds", 5, 60))):
    p = await db.payments.find_one_and_update({"id": payment_id, "status": "successful"}, {"$set": {"status": "refunded", "refunded_at": now_iso(), "refund_reason": body.reason}}, projection={"_id": 0})
    if not p:
        raise HTTPException(409, "Only successful payments can be refunded")
    case = await db.recovery_cases.find_one({"id": p["case_id"]}, {"_id": 0})
    bal = round(case["outstanding"] + p["amount"], 2)
    await db.recovery_cases.update_one({"id": case["id"]}, {"$set": {"outstanding": bal, "status": "partially_paid" if bal < case["original_outstanding"] else "follow_up"}})
    await db.loans.update_one({"id": case["loan_id"]}, {"$set": {"outstanding": bal}})
    await add_activity(case["id"], "payment", f"Payment ₹{p['amount']:,.0f} refunded", member, {"text": body.reason})
    await audit(member, "payment.refund", "payment", payment_id, {"amount": p["amount"], "reason": body.reason})
    try:
        await analyse_case(case["id"], member, use_llm=False)
    except Exception:
        logging.getLogger(__name__).exception("Re-score after refund failed for %s", case["id"])
    return {"ok": True, "new_balance": bal}

# ---------- reminders & histories ----------


@router.post("/cases/{case_id}/reminder")
async def send_reminder(case_id: str, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("reminders", 10, 60))):
    case = await get_case_for(member, case_id)
    _owner_ok(member, case)
    last = await db.recovery_activities.find_one({"case_id": case_id, "type": "reminder"}, {"_id": 0}, sort=[("created_at", -1)])
    if last and last["created_at"] > (datetime.now().astimezone() - timedelta(hours=24)).isoformat():
        raise HTTPException(429, "A reminder was already sent in the last 24 hours")
    ptp = await db.promise_to_pay.find_one({"case_id": case_id, "status": "pending"}, {"_id": 0})
    due = f"is due as promised on {ptp['promised_date']}" if ptp else f"is overdue since {case['emi_due_date']}"
    amount = ptp["amount"] if ptp else case["outstanding"]
    email_result = await send_customer_reminder(case["email"], case["customer_name"], case["loan_number"], amount, due)
    sms_result = await send_customer_sms(to=case["phone"], name=case["customer_name"], loan_number=case["loan_number"],
                                         amount=amount, due_text=due, opted_in=case.get("sms_opt_in", False))
    email_label = {"sent": "Email sent", "skipped_demo": "Email skipped for demo address", "failed": "Email failed"}[email_result["status"]]
    sms_label = {"sent": "SMS sent", "skipped_no_consent": "SMS not sent (no consent)",
                 "skipped_not_configured": "SMS not sent (Twilio not configured)", "failed": "SMS failed"}[sms_result["status"]]
    label = f"Reminder: {email_label}; {sms_label}"
    await add_activity(case_id, "reminder", label, member)
    await audit(member, "reminder.send", "recovery_case", case_id,
                {"email_result": email_result["status"], "sms_result": sms_result["status"]})
    return {"result": email_result["status"], "sms_result": sms_result["status"], "message": label}


@router.post("/reminders/due")
async def remind_due(member: dict = Depends(require_manager)):
    soon = (date.today() + timedelta(days=2)).isoformat()
    ptps = await db.promise_to_pay.find({"status": "pending", "promised_date": {"$gte": today_str(), "$lte": soon}}, {"_id": 0}).to_list(25)
    out = {"sent": 0, "skipped_demo": 0, "failed": 0, "already": 0}
    for p in ptps:
        try:
            r = await send_reminder(p["case_id"], member)
            out[r["result"]] += 1
        except HTTPException:
            out["already"] += 1
    return {"promises": len(ptps), **out}


@router.get("/my/calls")
async def my_calls(member: dict = Depends(require_staff)):
    f = await _history_scope(member)
    return await db.call_logs.find(f, {"_id": 0}).sort("created_at", -1).to_list(300)


@router.get("/my/visits")
async def my_visits(member: dict = Depends(require_staff), status: str = ""):
    f = await _history_scope(member)
    if status:
        f["status"] = status
    return await db.field_visits.find(f, {"_id": 0}).sort("scheduled_at", -1).to_list(300)
