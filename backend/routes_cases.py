import csv
import io
import re
import hashlib
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks, Query
from pydantic import BaseModel, Field, EmailStr, field_validator

from security import limit_user, mask_pii, looks_like_formula
from clerk_auth import require_user
from core import (db, new_id, now_iso, ROLES, ROLE_LABELS, RANK, IN_ENV, effective_role, current_member, require_manager,
                  require_l2, require_staff, require_role, get_case_for, case_scope, audit, add_activity, is_manager, PIN_GEO, notify)
from pymongo import ReturnDocument
from case_service import create_case, assign_case, agent_workload
from ai_service import analyse_case
from mapbox_service import geocode_address
from risk_engine import get_config, DEFAULT_CONFIG
from analytics import agent_stats
from location_service import rank_option, sort_key, public_position, rank_agents_with_routes, plan_auto_with_routes
from realtime import publish_refresh

router = APIRouter(prefix="/api")

# ---------- profile & users ----------


@router.get("/me")
async def me(member: dict = Depends(current_member)):
    agent = await db.agents.find_one({"user_id": member["user_id"]}, {"_id": 0}) if member["role"] == "agent" else None
    return {**member, "role_label": ROLE_LABELS[member["role"]], "agent": agent}


class ProfileIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(default="", max_length=15)
    notify_email: bool = True
    notify_inapp: bool = True
    theme: str = Field(default="dark", pattern="^(dark|light)$")


@router.put("/me")
async def update_me(body: ProfileIn, member: dict = Depends(current_member)):
    if body.phone and not re.fullmatch(r"\+?\d{10,13}", body.phone):
        raise HTTPException(422, "Phone must be 10-13 digits")
    await db.users.update_one({"user_id": member["user_id"]}, {"$set": body.model_dump()})
    await db.agents.update_one({"user_id": member["user_id"]}, {"$set": {"name": body.name, "phone": body.phone}})
    await audit(member, "profile.update", "profile", member["user_id"])
    return {"ok": True}


class AuthEventIn(BaseModel):
    event: str = Field(pattern="^(login|logout)$")


@router.post("/auth/event")
async def auth_event(body: AuthEventIn, member: dict = Depends(current_member), _rl: dict = Depends(limit_user("auth_event", 20, 60)),
                     user: dict = Depends(require_user)):
    sid = user.get("session_id") or ""
    if body.event == "logout" and sid:
        await db.user_sessions.update_one({"sid": sid}, {"$set": {"ended": True, "ended_at": now_iso()}})
    await audit(member, f"auth.{body.event}", "session", sid or member["user_id"])
    return {"ok": True}


@router.get("/users")
async def list_users(admin: dict = Depends(require_l2)):
    people = await db.users.find(IN_ENV, {"_id": 0}).sort("created_at", -1).to_list(1000)
    return {"roles": [{"value": r, "label": ROLE_LABELS[r]} for r in ROLES if RANK[r] <= RANK[admin["role"]]],
            "users": [{**p, "role": effective_role(p.get("role"))} for p in people]}


class RoleIn(BaseModel):
    role: str


@router.patch("/users/{user_id}/role")
async def set_role(user_id: str, body: RoleIn, admin: dict = Depends(require_l2)):
    if body.role not in ROLES or RANK[body.role] > RANK[admin["role"]]:
        raise HTTPException(403, "Not allowed")
    target = await db.users.find_one({"user_id": user_id, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "Not found")
    if (effective_role(target.get("role")) == "manager_l2" and body.role != "manager_l2"
            and await db.users.count_documents({"role": "manager_l2", **IN_ENV}) <= 1):
        raise HTTPException(409, "Keep at least one Level 2 manager")
    await db.users.update_one({"user_id": user_id}, {"$set": {"role": body.role},
                                                     "$unset": {"rejected": "", "rejected_at": "", "rejected_by": "", "rejected_by_name": "", "reject_reason": ""}})
    if body.role == "agent":
        await ensure_agent_profile(target)
    if effective_role(target.get("role")) == "pending" and body.role != "pending":
        await notify([user_id], "account", "You're approved", f"{admin.get('name', 'A Level 2 manager')} gave you {ROLE_LABELS[body.role]} access. Sign in to start.",
                     "/", email=True)
    await audit(admin, "user.role_change", "profile", user_id, {"from": target.get("role"), "to": body.role})
    return {"user_id": user_id, "role": body.role}


@router.post("/users/{user_id}/restore")
async def restore_signup(user_id: str, admin: dict = Depends(require_l2)):
    """Puts a declined sign-up back on the waiting list."""
    res = await db.users.update_one({"user_id": user_id, "role": "pending", "rejected": True, **IN_ENV},
                                    {"$unset": {"rejected": "", "rejected_at": "", "rejected_by": "", "rejected_by_name": "", "reject_reason": ""}})
    if not res.modified_count:
        raise HTTPException(404, "No declined sign-up found")
    await audit(admin, "user.restore_signup", "profile", user_id)
    return {"user_id": user_id, "rejected": False}


class AgentIn(BaseModel):
    pin_codes: list[str] = []
    city: str = Field(default="", max_length=60)
    capacity: int = Field(default=25, ge=1, le=200)
    available: bool = True

    @field_validator("pin_codes")
    @classmethod
    def pins(cls, v):
        for p in v:
            if not re.fullmatch(r"\d{6}", p):
                raise ValueError(f"Invalid PIN code {p}")
        return list(dict.fromkeys(v))


class ApproveIn(AgentIn):
    pin_codes: list[str] = Field(min_length=1, max_length=50)


async def ensure_agent_profile(target: dict, area: dict | None = None):
    existing = await db.agents.find_one({"user_id": target["user_id"]}, {"_id": 0})
    if existing is None:
        existing = {"id": new_id(), "user_id": target["user_id"], "name": target.get("name", "Agent"), "email": target.get("email", ""),
                    "phone": target.get("phone", ""), "pin_codes": [], "city": "", "capacity": 25, "available": True,
                    "is_demo": False, "created_at": now_iso(), **(area or {})}
        await db.agents.insert_one(dict(existing))
    elif area:
        await db.agents.update_one({"id": existing["id"]}, {"$set": area})
    await db.recovery_cases.update_many({"assigned_agent_id": existing["id"]}, {"$set": {"assigned_agent_user_id": target["user_id"]}})


@router.get("/signups")
async def pending_signups(manager: dict = Depends(require_manager)):
    return await db.users.find({"role": "pending", "rejected": {"$ne": True}, **IN_ENV},
                               {"_id": 0, "user_id": 1, "name": 1, "email": 1, "created_at": 1, "requested_role": 1}).sort("created_at", -1).to_list(200)


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=300)


@router.post("/signups/{user_id}/reject")
async def reject_signup(user_id: str, body: RejectIn, manager: dict = Depends(require_manager), _rl: dict = Depends(limit_user("signup_actions", 30, 60))):
    """Turns a pending sign-up away: they keep no access and leave the waiting list. A Level 2 manager can still give them a role later."""
    target = await db.users.find_one({"user_id": user_id, "role": "pending", "rejected": {"$ne": True}, **IN_ENV}, {"_id": 0})
    if target is None:
        raise HTTPException(404, "No pending sign-up found")
    if target.get("requested_role") == "manager" and manager["role"] != "manager_l2":
        raise HTTPException(403, "Only a Level 2 manager can decline a manager access request")
    reason = body.reason.strip()
    res = await db.users.update_one({"user_id": user_id, "role": "pending", "rejected": {"$ne": True}}, {"$set": {
        "rejected": True, "rejected_at": now_iso(), "rejected_by": manager["user_id"], "rejected_by_name": manager.get("name", ""), "reject_reason": reason}})
    if not res.modified_count:
        raise HTTPException(404, "No pending sign-up found")
    await audit(manager, "user.reject_signup", "profile", user_id, {"email": target.get("email"), "requested": target.get("requested_role"), "reason": reason})
    await notify([user_id], "account", "Access request declined",
                 "Your request for access to CredNova was declined." + (f" Reason: {reason}" if reason else "") +
                 " If you think this is a mistake, contact your manager.", "", email=True)
    return {"user_id": user_id, "rejected": True}


class AccessRequestIn(BaseModel):
    portal: str = Field(pattern="^(manager|agent)$")


@router.post("/me/access-request")
async def access_request(body: AccessRequestIn, member: dict = Depends(current_member), _rl: dict = Depends(limit_user("access_request", 10, 60))):
    """A pending user records which portal they signed in through, so approvers see what access they want."""
    if member["role"] != "pending" or member.get("rejected"):
        return {"requested_role": member.get("requested_role"), "role": member["role"]}
    prev = await db.users.find_one_and_update({"user_id": member["user_id"], "role": "pending"},
                                              {"$set": {"requested_role": body.portal}}, projection={"_id": 0, "requested_role": 1})
    if body.portal == "manager" and (prev or {}).get("requested_role") != "manager":
        l2 = await db.users.find({"role": "manager_l2", **IN_ENV}, {"_id": 0, "user_id": 1}).to_list(50)
        await notify([u["user_id"] for u in l2], "signup", "Manager access requested",
                     f"{member.get('name', '')} ({member.get('email', '')}) asked for manager access.", "/agents")
    return {"requested_role": body.portal}


@router.post("/signups/{user_id}/approve-manager")
async def approve_manager(user_id: str, admin: dict = Depends(require_l2), _rl: dict = Depends(limit_user("signup_actions", 30, 60))):
    target = await db.users.find_one_and_update({"user_id": user_id, "role": "pending", "rejected": {"$ne": True}, **IN_ENV}, {"$set": {"role": "manager_l1"}},
                                                projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if target is None:
        raise HTTPException(404, "No pending sign-up found")
    await audit(admin, "user.approve_manager", "profile", user_id, {"from": "pending", "to": "manager_l1"})
    await notify([user_id], "account", "You're approved", f"{admin.get('name', 'A Level 2 manager')} approved you as a Manager (Level 1). Sign in to start.", "/manager", email=True)
    return {"user_id": user_id, "role": "manager_l1"}


@router.post("/signups/{user_id}/approve-agent")
async def approve_agent(user_id: str, body: ApproveIn, manager: dict = Depends(require_manager), _rl: dict = Depends(limit_user("signup_actions", 30, 60))):
    target = await db.users.find_one_and_update({"user_id": user_id, "role": "pending", "rejected": {"$ne": True}, **IN_ENV}, {"$set": {"role": "agent"}},
                                                projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if target is None:
        raise HTTPException(404, "No pending sign-up found")
    await ensure_agent_profile(target, body.model_dump())
    await audit(manager, "user.approve_agent", "profile", user_id, {"from": "pending", "to": "agent", **body.model_dump()})
    await notify([user_id], "account", "You're approved", f"{manager.get('name', 'A manager')} approved you as a Field Agent. Sign in to start.", "/agent", email=True)
    return {"user_id": user_id, "role": "agent"}

# ---------- agents ----------


@router.get("/agents")
async def list_agents(member: dict = Depends(require_manager)):
    agents = await db.agents.find({}, {"_id": 0}).sort("name", 1).to_list(500)
    stats = await agent_stats()
    return [{**a, **stats.get(a["id"], {}), **public_position(a)} for a in agents]


@router.put("/agents/{agent_id}")
async def update_agent(agent_id: str, body: AgentIn, member: dict = Depends(require_manager)):
    res = await db.agents.update_one({"id": agent_id}, {"$set": body.model_dump()})
    if not res.matched_count:
        raise HTTPException(404, "Agent not found")
    await audit(member, "agent.update", "agent", agent_id, body.model_dump())
    return {"ok": True}


class AvailabilityIn(BaseModel):
    available: bool


class DutyIn(BaseModel):
    on_duty: bool


@router.post("/agents/me/duty")
async def my_duty(body: DutyIn, member: dict = Depends(require_role("agent"))):
    """Going on duty starts live-location sharing; going off duty stops it and clears the stored position."""
    agent = await db.agents.find_one({"user_id": member["user_id"]}, {"_id": 0, "id": 1, "on_duty": 1})
    if not agent:
        raise HTTPException(404, "No agent profile linked to your account")
    if bool(agent.get("on_duty")) == body.on_duty:
        return {"on_duty": body.on_duty, "changed": False}  # idempotent: reloads don't reset duty_since or re-audit
    upd = {"$set": {"on_duty": True, "duty_since": now_iso()}} if body.on_duty else {"$set": {"on_duty": False}, "$unset": {"location": "", "duty_since": ""}}
    await db.agents.update_one({"id": agent["id"]}, upd)
    await audit(member, "agent.duty_on" if body.on_duty else "agent.duty_off", "agent", member["user_id"])
    return {"on_duty": body.on_duty, "changed": True}


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy: float = Field(default=0, ge=0, le=100000)


@router.post("/agents/me/location")
async def my_location(body: LocationIn, member: dict = Depends(require_role("agent")), _rl: dict = Depends(limit_user("location", 30, 60))):
    loc = {"lat": round(body.lat, 5), "lng": round(body.lng, 5), "accuracy": round(body.accuracy), "at": now_iso()}
    res = await db.agents.update_one({"user_id": member["user_id"], "on_duty": True}, {"$set": {"location": loc}})
    if not res.matched_count:
        raise HTTPException(409, "Go on duty to share your location")
    await publish_refresh()
    return {"ok": True, "at": loc["at"]}


@router.post("/agents/me/availability")
async def my_availability(body: AvailabilityIn, member: dict = Depends(require_staff)):
    await db.agents.update_one({"user_id": member["user_id"]}, {"$set": {"available": body.available}})
    await publish_refresh()
    return {"ok": True}

# ---------- cases ----------

SORTABLE = {"priority", "outstanding", "dpd", "risk_score", "created_at", "customer_name", "case_number", "updated_at"}
CASE_STATUSES = ["new", "assigned", "contacted", "follow_up", "promise_to_pay", "partially_paid", "escalated", "recovered", "closed"]
AGENT_STATUSES = {"contacted", "follow_up", "escalated"}


@router.get("/cases")
async def list_cases(member: dict = Depends(require_staff), q: str = "", risk: str = "", status: str = "", agent_id: str = "",
                     unassigned: bool = False, flagged: bool = False, sort: str = "priority", order: str = "desc",
                     page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=200)):
    f = dict(case_scope(member))
    if q:
        rx = {"$regex": re.escape(q), "$options": "i"}
        f["$or"] = [{"customer_name": rx}, {"loan_number": rx}, {"case_number": rx}, {"customer_code": rx}, {"pin_code": rx}, {"city": rx}]
    if risk:
        f["risk_category"] = risk
    if status == "active":
        f["status"] = {"$nin": ["recovered", "closed"]}
    elif status:
        f["status"] = status
    if agent_id and is_manager(member):
        f["assigned_agent_id"] = agent_id
    if unassigned:
        f["assigned_agent_id"] = None
    if flagged:
        f["flagged"] = True
    sort_key = sort if sort in SORTABLE else "priority"
    total = await db.recovery_cases.count_documents(f)
    items = await db.recovery_cases.find(f, {"_id": 0}).sort(sort_key, -1 if order == "desc" else 1).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    counts = {}
    base = {k: v for k, v in f.items() if k != "risk_category"}
    for r in ("high", "medium", "low"):
        counts[r] = await db.recovery_cases.count_documents({**base, "risk_category": r})
    return {"items": [mask_pii(c) for c in items], "total": total, "page": page, "page_size": page_size, "risk_counts": counts}


_pii_views: dict[tuple, float] = {}


async def audit_pii_view(member: dict, case: dict) -> None:
    """Opening a case shows the customer's phone and email; record who looked (once per user and case per hour)."""
    import time
    key = (member["user_id"], case["id"])
    if len(_pii_views) > 20000:
        _pii_views.clear()
    if time.monotonic() - _pii_views.get(key, -1e9) < 3600:
        return
    _pii_views[key] = time.monotonic()
    await audit(member, "case.pii_view", "case", case["id"], {"case_number": case["case_number"]})


@router.get("/cases/{case_id}")
async def case_detail(case_id: str, member: dict = Depends(require_staff)):
    case = await get_case_for(member, case_id)
    q = {"case_id": case_id}
    await audit_pii_view(member, case)
    return {
        "case": case,
        "customer": await db.customers.find_one({"id": case["customer_id"]}, {"_id": 0}),
        "loan": await db.loans.find_one({"id": case["loan_id"]}, {"_id": 0}),
        "assessment": await db.risk_assessments.find_one(q, {"_id": 0}, sort=[("created_at", -1)]),
        "timeline": await db.recovery_activities.find(q, {"_id": 0}).sort("created_at", -1).to_list(200),
        "calls": await db.call_logs.find(q, {"_id": 0}).sort("created_at", -1).to_list(100),
        "visits": await db.field_visits.find(q, {"_id": 0}).sort("scheduled_at", -1).to_list(100),
        "promises": await db.promise_to_pay.find(q, {"_id": 0}).sort("created_at", -1).to_list(100),
        "payments": await db.payments.find(q, {"_id": 0}).sort("created_at", -1).to_list(100),
        "assignments": await db.case_assignments.find(q, {"_id": 0}).sort("created_at", -1).to_list(50) if is_manager(member) else [],
    }


DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")


def parse_date(v: str) -> str | None:
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(v.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def validate_record(raw: dict) -> tuple[dict, list[str]]:
    errs, rec = [], {}
    g = lambda k: (raw.get(k) or "").strip()
    rec["customer_code"] = g("customer_code")
    if not rec["customer_code"]:
        errs.append("Customer ID is missing")
    elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_/-]{0,39}", rec["customer_code"]):
        errs.append("Customer ID may only contain letters, numbers, - _ / (max 40)")
    formula = [k for k, v in raw.items() if looks_like_formula(v or "") and k not in ("outstanding", "dpd")]
    if formula:
        errs.append("Value looks like a spreadsheet formula (starts with = + - @) in: " + ", ".join(sorted(formula)))
    rec["customer_name"] = g("customer_name")
    if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,99}", rec["customer_name"]):
        errs.append("Customer Name is missing or invalid")
    rec["loan_number"] = g("loan_number").upper()
    if not re.fullmatch(r"[A-Z0-9/-]{4,30}", rec["loan_number"]):
        errs.append("Loan Number is missing or invalid")
    try:
        rec["outstanding"] = round(float(g("outstanding").replace(",", "").replace("₹", "")), 2)
        if rec["outstanding"] <= 0 or rec["outstanding"] > 100000000:
            errs.append("Outstanding Amount must be between 1 and 10,00,00,000")
    except ValueError:
        errs.append("Outstanding Amount is missing or not a number")
    rec["emi_due_date"] = parse_date(g("emi_due_date")) or ""
    if not rec["emi_due_date"]:
        errs.append("EMI Due Date is missing or invalid (use YYYY-MM-DD or DD/MM/YYYY)")
    try:
        rec["dpd"] = int(g("dpd"))
        if not 0 <= rec["dpd"] <= 3650:
            errs.append("DPD must be between 0 and 3650")
    except ValueError:
        errs.append("DPD is missing or not a whole number")
    phone = re.sub(r"[\s-]", "", g("phone"))
    phone = phone[3:] if phone.startswith("+91") else phone
    rec["phone"] = phone
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        errs.append("Phone Number must be a valid 10-digit mobile number")
    rec["email"] = g("email").lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", rec["email"]):
        errs.append("Email is missing or invalid")
    rec["pin_code"] = g("pin_code")
    if not re.fullmatch(r"\d{6}", rec["pin_code"]):
        errs.append("PIN Code must be 6 digits")
    rec["payment_history"] = g("payment_history")[:120]
    if rec["payment_history"] and not re.fullmatch(r"[A-Za-z ,|]{1,120}", rec["payment_history"]):
        errs.append("Previous Payment History must be P/M tokens (e.g. P,M,P) or a word like Good/Average/Poor")
    rec["address"] = g("address")[:500]
    consent = g("sms_opt_in").lower()
    if consent not in ("", "true", "false", "yes", "no", "1", "0"):
        errs.append("SMS Opt-in must be yes/no or true/false")
    rec["sms_opt_in"] = consent in ("true", "yes", "1")
    return rec, errs


HEADER_MAP = {"customerid": "customer_code", "customername": "customer_name", "loannumber": "loan_number",
              "outstandingamount": "outstanding", "emiduedate": "emi_due_date", "dpd": "dpd", "phonenumber": "phone",
              "phone": "phone", "email": "email", "pincode": "pin_code", "previouspaymenthistory": "payment_history",
              "address": "address", "customeraddress": "address", "smsoptin": "sms_opt_in"}
REQUIRED = ["customer_code", "customer_name", "loan_number", "outstanding", "emi_due_date", "dpd", "phone", "email", "pin_code", "payment_history"]


@router.post("/imports/validate")
async def validate_import(file: UploadFile = File(...), member: dict = Depends(require_manager), _rl: dict = Depends(limit_user("imports", 10, 600))):
    name = (file.filename or "").strip()
    if not name.lower().endswith(".csv") or not re.fullmatch(r"[\w .()\[\]-]{1,120}\.csv", name, re.I):
        raise HTTPException(422, "Only .csv files with a plain file name are accepted")
    if (file.content_type or "").lower() not in ("text/csv", "application/vnd.ms-excel", "application/csv", "text/plain", "application/octet-stream", ""):
        raise HTTPException(415, "File type is not CSV")
    content = await file.read(2 * 1024 * 1024 + 1)
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(413, "File is larger than 2 MB")
    if b"\x00" in content or content[:4] in (b"PK\x03\x04", b"%PDF", b"\x7fELF", b"MZ\x90\x00"):
        raise HTTPException(415, "File is not a plain-text CSV (save the sheet as CSV UTF-8 first)")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "File must be UTF-8 encoded CSV")
    reader = csv.DictReader(io.StringIO(text))
    headers = {re.sub(r"[^a-z]", "", (h or "").lower()): h for h in (reader.fieldnames or [])}
    mapped = {HEADER_MAP[k]: v for k, v in headers.items() if k in HEADER_MAP}
    missing = [c for c in REQUIRED if c not in mapped]
    if missing:
        raise HTTPException(422, {"message": "Missing required columns", "missing_columns": missing})
    digest = hashlib.sha256(content).hexdigest()
    prior = await db.import_batches.find_one({"file_hash": digest, "status": "committed"}, {"_id": 0, "id": 1, "created_at": 1, "file_name": 1})
    rows, seen_loans = [], {}
    for i, raw in enumerate(reader, start=2):
        if i > 5001:
            raise HTTPException(422, "Maximum 5000 rows per file")
        rec, errs = validate_record({k: raw.get(v) for k, v in mapped.items()})
        dup = ""
        if rec.get("loan_number"):
            if rec["loan_number"] in seen_loans:
                dup = f"Duplicate of row {seen_loans[rec['loan_number']]} in this file"
            elif await db.loans.find_one({"loan_number": rec["loan_number"]}, {"_id": 1}):
                dup = "Loan number already exists in CredNova"
            else:
                seen_loans[rec["loan_number"]] = i
        existing = await db.customers.find_one({"customer_code": rec.get("customer_code")}, {"_id": 0, "name": 1}) if rec.get("customer_code") else None
        if existing and existing["name"].lower() != rec.get("customer_name", "").lower():
            errs.append(f"Customer ID belongs to '{existing['name']}' in CredNova")
        rows.append({"row": i, "record": rec, "errors": errs, "duplicate": dup,
                     "status": "error" if errs else "duplicate" if dup else "valid"})
    if not rows:
        raise HTTPException(422, "The CSV has no data rows")
    batch = {"id": new_id(), "file_name": file.filename, "file_hash": digest, "size": len(content), "raw_csv": text,
             "rows": rows, "status": "validated", "created_by": member["user_id"], "created_by_name": member.get("name"), "created_at": now_iso()}
    await db.import_batches.insert_one(dict(batch))
    await audit(member, "csv.upload", "import_batch", batch["id"], {"file": file.filename, "rows": len(rows)})
    summary = {s: sum(1 for r in rows if r["status"] == s) for s in ("valid", "duplicate", "error")}
    return {"batch_id": batch["id"], "file_name": file.filename, "total": len(rows), "summary": summary, "rows": rows,
            "previously_imported": prior}


class CommitIn(BaseModel):
    confirm_reimport: bool = False


@router.post("/imports/{batch_id}/commit")
async def commit_import(batch_id: str, body: CommitIn, member: dict = Depends(require_manager), _rl: dict = Depends(limit_user("imports_commit", 10, 600))):
    batch = await db.import_batches.find_one_and_update({"id": batch_id, "status": "validated"}, {"$set": {"status": "committing"}}, projection={"_id": 0})
    if not batch:
        raise HTTPException(409, "This batch was already imported or does not exist")
    prior = await db.import_batches.find_one({"file_hash": batch["file_hash"], "status": "committed"}, {"_id": 1})
    if prior and not body.confirm_reimport:
        await db.import_batches.update_one({"id": batch_id}, {"$set": {"status": "validated"}})
        raise HTTPException(409, "This exact file was imported before. Confirm to import its new rows again.")
    imported, skipped, failed, cases = 0, 0, 0, []
    for r in batch["rows"]:
        if r["status"] == "error":
            failed += 1; continue
        if r["status"] == "duplicate" or await db.loans.find_one({"loan_number": r["record"]["loan_number"]}, {"_id": 1}):
            skipped += 1; continue
        case = await create_case(r["record"], member, batch_id=batch_id)
        imported += 1; cases.append(case["case_number"])
    summary = {"imported": imported, "skipped_duplicates": skipped, "failed": failed, "case_numbers": cases}
    await db.import_batches.update_one({"id": batch_id}, {"$set": {"status": "committed", "summary": summary, "committed_at": now_iso()}})
    await audit(member, "csv.import", "import_batch", batch_id, {k: v for k, v in summary.items() if k != "case_numbers"})
    return summary


@router.get("/imports")
async def list_imports(member: dict = Depends(require_manager)):
    return await db.import_batches.find({}, {"_id": 0, "rows": 0, "raw_csv": 0}).sort("created_at", -1).to_list(50)


class CaseIn(BaseModel):
    customer_code: str
    customer_name: str
    loan_number: str
    outstanding: str
    emi_due_date: str
    dpd: str
    phone: str
    email: str
    pin_code: str
    payment_history: str = ""
    address: str = Field(default="", max_length=500)
    sms_opt_in: bool = False


@router.post("/cases")
async def manual_case(body: CaseIn, member: dict = Depends(require_manager), _rl: dict = Depends(limit_user("manual_case", 30, 60))):
    rec, errs = validate_record({k: str(v) for k, v in body.model_dump().items()})
    if errs:
        raise HTTPException(422, "; ".join(errs))
    if await db.loans.find_one({"loan_number": rec["loan_number"]}, {"_id": 1}):
        raise HTTPException(409, "Loan number already exists")
    existing = await db.customers.find_one({"customer_code": rec["customer_code"]}, {"_id": 0, "name": 1})
    if existing and existing["name"].lower() != rec["customer_name"].lower():
        raise HTTPException(409, f"Customer ID belongs to '{existing['name']}'")
    return await create_case(rec, member)


class CaseEditIn(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    phone: str
    email: EmailStr
    pin_code: str
    dpd: int = Field(ge=0, le=3650)
    emi_due_date: str
    address: str = Field(default="", max_length=500)
    sms_opt_in: bool = False


@router.put("/cases/{case_id}")
async def edit_case(case_id: str, body: CaseEditIn, member: dict = Depends(require_manager), _rl: dict = Depends(limit_user("edit_case", 30, 60))):
    case = await get_case_for(member, case_id)
    if not re.fullmatch(r"[6-9]\d{9}", body.phone) or not re.fullmatch(r"\d{6}", body.pin_code) or not parse_date(body.emi_due_date):
        raise HTTPException(422, "Invalid phone, PIN code or date")
    if "*" in str(body.email) or not re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,99}", body.customer_name.strip()):
        raise HTTPException(422, "Invalid customer name or email (masked values can't be saved)")
    geo = PIN_GEO.get(body.pin_code)
    address_geo = await geocode_address(body.address)
    coordinates = address_geo.get("coordinates")
    upd = {**body.model_dump(), "email": str(body.email).lower(), "emi_due_date": parse_date(body.emi_due_date),
           "city": geo[0] if geo else "", "lat": coordinates["lat"] if coordinates else geo[1] if geo else None,
           "lng": coordinates["lng"] if coordinates else geo[2] if geo else None,
           "geo_source": address_geo["source"], "geo_reason": address_geo.get("reason", ""), "updated_at": now_iso()}
    unset = {}
    if body.sms_opt_in and not case.get("sms_opt_in"):
        upd.update({"sms_opt_in_at": now_iso(), "sms_opt_in_source": "manual", "sms_opt_in_by": member["user_id"]})
    elif not body.sms_opt_in:
        unset = {"sms_opt_in_at": "", "sms_opt_in_source": "", "sms_opt_in_by": ""}
    await db.recovery_cases.update_one({"id": case_id}, {"$set": upd, **({"$unset": unset} if unset else {})})
    await db.customers.update_one({"id": case["customer_id"]}, {"$set": {"name": body.customer_name, "phone": body.phone, "email": upd["email"], "pin_code": body.pin_code,
                                                                          "address": body.address, "sms_opt_in": body.sms_opt_in,
                                                                          "sms_opt_in_at": upd.get("sms_opt_in_at"),
                                                                          "sms_opt_in_source": upd.get("sms_opt_in_source", ""),
                                                                          "sms_opt_in_by": upd.get("sms_opt_in_by")}})
    if unset:
        await db.customers.update_one({"id": case["customer_id"]}, {"$unset": unset})
    await db.loans.update_one({"id": case["loan_id"]}, {"$set": {"dpd": body.dpd, "emi_due_date": upd["emi_due_date"]}})
    await add_activity(case_id, "case_update", "Customer details updated", member)
    await audit(member, "case.update", "recovery_case", case_id, {"fields": list(body.model_dump().keys())})
    await analyse_case(case_id, member, use_llm=False)
    return {"ok": True}


@router.delete("/cases/{case_id}")
async def delete_case(case_id: str, member: dict = Depends(require_l2), _rl: dict = Depends(limit_user("delete_case", 10, 60))):
    case = await get_case_for(member, case_id)
    if await db.payments.count_documents({"case_id": case_id, "status": "successful"}):
        raise HTTPException(409, "Cases with verified payments cannot be deleted; close the case instead")
    for coll in ("recovery_activities", "call_logs", "field_visits", "promise_to_pay", "payments", "risk_assessments", "case_assignments"):
        await db[coll].delete_many({"case_id": case_id})
    await db.recovery_cases.delete_one({"id": case_id})
    await db.loans.delete_one({"id": case["loan_id"]})
    if not await db.recovery_cases.count_documents({"customer_id": case["customer_id"]}):
        await db.customers.delete_one({"id": case["customer_id"]})
    await audit(member, "case.delete", "recovery_case", case_id, {"case_number": case["case_number"]})
    return {"ok": True}


class StatusIn(BaseModel):
    status: str
    note: str = Field(default="", max_length=500)


@router.patch("/cases/{case_id}/status")
async def update_status(case_id: str, body: StatusIn, member: dict = Depends(require_staff)):
    case = await get_case_for(member, case_id)
    if body.status not in CASE_STATUSES:
        raise HTTPException(422, "Unknown status")
    if not is_manager(member) and body.status not in AGENT_STATUSES:
        raise HTTPException(403, "Agents can set Contacted, Follow-up or Escalated only")
    if body.status in ("recovered", "closed") and body.status == "recovered" and case["outstanding"] > 0:
        raise HTTPException(409, "A case is marked Recovered automatically once verified payments clear the balance")
    upd = {"status": body.status, "updated_at": now_iso()}
    if body.status == "closed":
        upd["closed_at"] = now_iso()
    await db.recovery_cases.update_one({"id": case_id}, {"$set": upd})
    await add_activity(case_id, "status", f"Status changed {case['status']} → {body.status}", member, {"text": body.note})
    await audit(member, "case.close" if body.status == "closed" else "case.status", "recovery_case", case_id,
                {"from": case["status"], "to": body.status})
    return {"ok": True}


@router.post("/cases/{case_id}/analyse")
async def reanalyse(case_id: str, member: dict = Depends(require_staff), _rl: dict = Depends(limit_user("ai_rerun", 6, 60))):
    await get_case_for(member, case_id)
    a = await analyse_case(case_id, member, use_llm=True)
    await audit(member, "ai.risk_analysis", "recovery_case", case_id, {"score": a["risk_score"], "ai_status": a["ai_status"]})
    return a


@router.get("/cases/{case_id}/assessments")
async def assessments(case_id: str, member: dict = Depends(require_staff)):
    await get_case_for(member, case_id)
    return await db.risk_assessments.find({"case_id": case_id}, {"_id": 0}).sort("created_at", -1).to_list(30)

# ---------- allocation ----------


async def _allocation_pool():
    agents = await db.agents.find({"available": True}, {"_id": 0}).to_list(500)
    load = {a["id"]: await agent_workload(a["id"]) for a in agents}
    return agents, load


@router.get("/allocation/recommendations")
async def recommendations(member: dict = Depends(require_manager), case_ids: str = "", limit: int = Query(20, le=100)):
    """Nearest available agent first (live location while on duty, else coverage area), then PIN coverage and workload."""
    f = {"id": {"$in": case_ids.split(",")}} if case_ids else {"assigned_agent_id": None, "status": {"$nin": ["recovered", "closed"]}}
    cases = await db.recovery_cases.find(f, {"_id": 0}).sort("priority", -1).limit(limit).to_list(limit)
    agents, load = await _allocation_pool()
    return [{"case": mask_pii(c), "options": (await rank_agents_with_routes(c, agents, load))[:3]} for c in cases]


@router.get("/allocation/case-options/{case_id}")
async def case_options(case_id: str, member: dict = Depends(require_manager)):
    """Every agent for one case, nearest first, for the manual assign picker (full/unavailable agents flagged, not hidden)."""
    case = await get_case_for(member, case_id)
    agents = await db.agents.find({}, {"_id": 0}).to_list(500)
    load = {a["id"]: await agent_workload(a["id"]) for a in agents}
    eligible = {o["agent_id"]: o for o in await rank_agents_with_routes(case, agents, load)}
    out = []
    for a in agents:
        if a["id"] == case.get("assigned_agent_id"):
            continue
        o = eligible.get(a["id"]) or rank_option(a, case, load[a["id"]])
        o["blocked"] = None if a["id"] in eligible else ("unavailable" if not a.get("available", True) else "full")
        out.append(o)
    out.sort(key=lambda o: (o["blocked"] is not None, *sort_key(o)))
    return {"case": mask_pii(case), "options": out}


class AutoPreviewIn(BaseModel):
    case_ids: list[str] = Field(default=[], max_length=500)
    limit: int = Field(default=100, ge=1, le=500)


@router.post("/allocation/auto/preview")
async def auto_preview(body: AutoPreviewIn, member: dict = Depends(require_manager)):
    f = {"assigned_agent_id": None, "status": {"$nin": ["recovered", "closed"]}}
    if body.case_ids:
        f["id"] = {"$in": body.case_ids}
    cases = await db.recovery_cases.find(f, {"_id": 0}).sort("priority", -1).limit(body.limit).to_list(body.limit)
    agents, load = await _allocation_pool()
    items, unplaced = await plan_auto_with_routes(cases, agents, load)
    live = sum(1 for a in agents if (public_position(a)["position"] or {}).get("basis") == "live")
    return {"items": items, "unplaced": unplaced, "agents_available": len(agents), "agents_live": live,
            "agents": [{"id": a["id"], "name": a["name"], "workload": load[a["id"]], "capacity": a.get("capacity", 25), **public_position(a)} for a in agents]}


class AutoItem(BaseModel):
    case_id: str
    agent_id: str


class AutoApplyIn(BaseModel):
    items: list[AutoItem] = Field(min_length=1, max_length=500)


@router.post("/allocation/auto/apply")
async def auto_apply(body: AutoApplyIn, member: dict = Depends(require_manager), _rl: dict = Depends(limit_user("auto_apply", 10, 60))):
    """Applies a reviewed plan. Each item is re-checked: case still unassigned, agent available with free capacity."""
    assigned, skipped = [], []
    agents = {a["id"]: a for a in await db.agents.find({"id": {"$in": list({i.agent_id for i in body.items})}}, {"_id": 0}).to_list(500)}
    for it in body.items:
        case = await db.recovery_cases.find_one({"id": it.case_id}, {"_id": 0})
        agent = agents.get(it.agent_id)
        if not case or not agent:
            skipped.append({"case_id": it.case_id, "reason": "Case or agent not found"}); continue
        if case.get("assigned_agent_id") or case["status"] in ("recovered", "closed"):
            skipped.append({"case_id": it.case_id, "case_number": case["case_number"], "reason": "Already assigned or closed"}); continue
        load = await agent_workload(agent["id"])
        if not agent.get("available", True) or load >= agent.get("capacity", 25):
            skipped.append({"case_id": it.case_id, "case_number": case["case_number"], "reason": f"{agent['name']} is unavailable or full"}); continue
        o = rank_option(agent, case, load)
        why = "Auto-allocated by location: " + (f"{o['distance_km']} km away ({'live location' if o['basis'] == 'live' else 'coverage area'})"
                                                if o["distance_km"] is not None else "nearest match unavailable, PIN/workload used")
        rec = await assign_case(case, agent, member, why, "auto_location")
        assigned.append({"case_id": case["id"], "case_number": case["case_number"], "agent_name": agent["name"], "assignment_id": rec["id"]})
    await audit(member, "allocation.auto_apply", "allocation", "", {"assigned": len(assigned), "skipped": len(skipped)})
    return {"assigned": assigned, "skipped": skipped}


class AssignIn(BaseModel):
    case_id: str
    agent_id: str
    reason: str = Field(default="", max_length=300)
    source: str = Field(default="manual", pattern="^(manual|recommended|nearest)$")


@router.post("/allocation/assign")
async def assign(body: AssignIn, member: dict = Depends(require_manager), _rl: dict = Depends(limit_user("assign", 60, 60))):
    case = await get_case_for(member, body.case_id)
    agent = await db.agents.find_one({"id": body.agent_id}, {"_id": 0})
    if not agent:
        raise HTTPException(404, "Agent not found")
    if await agent_workload(agent["id"]) >= agent.get("capacity", 25):
        raise HTTPException(409, f"{agent['name']} is at full capacity")
    return await assign_case(case, agent, member, body.reason, body.source)


@router.get("/allocation/history")
async def assignment_history(member: dict = Depends(require_manager), case_id: str = "", agent_id: str = ""):
    f = {}
    if case_id:
        f["case_id"] = case_id
    if agent_id:
        f["$or"] = [{"new_agent_id": agent_id}, {"previous_agent_id": agent_id}]
    return await db.case_assignments.find(f, {"_id": 0}).sort("created_at", -1).to_list(200)

# ---------- settings ----------


@router.get("/settings/risk")
async def get_risk(member: dict = Depends(require_staff)):
    return {"config": await get_config(), "defaults": DEFAULT_CONFIG}


class RiskConfigIn(BaseModel):
    weights: dict[str, float]
    thresholds: dict[str, int]
    normalisation: dict[str, float]
    llm: dict


@router.put("/settings/risk")
async def put_risk(body: RiskConfigIn, bg: BackgroundTasks, member: dict = Depends(require_l2)):
    if set(body.weights) != set(DEFAULT_CONFIG["weights"]) or abs(sum(body.weights.values()) - 100) > 0.01 or min(body.weights.values()) < 0:
        raise HTTPException(422, "Weights must cover every factor, be non-negative and sum to 100")
    t = body.thresholds
    if not (0 < t.get("low_max", 0) < t.get("medium_max", 0) < 100):
        raise HTTPException(422, "Thresholds must satisfy 0 < low_max < medium_max < 100")
    if set(body.normalisation) != set(DEFAULT_CONFIG["normalisation"]) or min(body.normalisation.values()) <= 0:
        raise HTTPException(422, "Normalisation caps must be positive")
    if "recency_decay" in body.normalisation and not 0.05 <= body.normalisation["recency_decay"] <= 1:
        raise HTTPException(422, "Recency decay must be between 0.05 and 1")
    llm = {k: body.llm.get(k, DEFAULT_CONFIG["llm"][k]) for k in DEFAULT_CONFIG["llm"]}
    if llm["provider"] not in ("anthropic", "openai", "gemini") or len(str(llm["prompt_template"])) > 3000:
        raise HTTPException(422, "Invalid AI provider or prompt too long")
    value = {"weights": body.weights, "thresholds": t, "normalisation": body.normalisation, "llm": llm}
    await db.settings.update_one({"key": "risk_config"}, {"$set": {"value": value, "updated_at": now_iso(), "updated_by": member["user_id"]}}, upsert=True)
    await audit(member, "settings.risk_config", "settings", "risk_config", {"weights": body.weights, "thresholds": t})
    ids = [c["id"] for c in await db.recovery_cases.find({"status": {"$nin": ["closed"]}}, {"_id": 0, "id": 1}).to_list(10000)]
    async def run():
        for cid in ids:
            await analyse_case(cid, member, use_llm=False)
    bg.add_task(run)
    return {"ok": True, "queued": len(ids)}


@router.post("/settings/risk/rescore")
async def rescore_all(bg: BackgroundTasks, member: dict = Depends(require_l2), _rl: dict = Depends(limit_user("rescore", 3, 600))):
    ids = [c["id"] for c in await db.recovery_cases.find({"status": {"$nin": ["closed"]}}, {"_id": 0, "id": 1}).to_list(10000)]

    async def run():
        for cid in ids:
            await analyse_case(cid, member, use_llm=False)
    bg.add_task(run)
    await audit(member, "ai.rescore_all", "settings", "risk_config", {"cases": len(ids)})
    return {"queued": len(ids)}
