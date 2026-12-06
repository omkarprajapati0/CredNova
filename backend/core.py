import os
import time
import uuid
import asyncio
import logging
from datetime import datetime, timezone, date

import requests
from fastapi import Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument

try:
    from backend.clerk_auth import require_user
except ModuleNotFoundError:
    from clerk_auth import require_user

logger = logging.getLogger("crednova")
client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]

# Role list is code. Highest first. manager_l2 is the admin role.
ROLES = ["manager_l2", "manager_l1", "agent", "pending"]
ROLE_LABELS = {"manager_l2": "Manager · Level 2", "manager_l1": "Manager · Level 1", "agent": "Field Agent", "pending": "Pending approval"}
DEFAULT_ROLE = "pending"
RETIRED_ROLES: dict = {}
RANK = {r: len(ROLES) - i for i, r in enumerate(ROLES)}
MANAGER_ROLES = ("manager_l2", "manager_l1")
ENV = "live" if os.environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_") else "preview"
IN_ENV = {"env": {"$in": [ENV, None]}}

# Hand-checked PIN code centroids (Mumbai metropolitan region + Pune); used for sample data and override the India dataset.
LOCAL_PIN_GEO = {
    "400001": ("Fort, Mumbai", 18.9345, 72.8355), "400050": ("Bandra West, Mumbai", 19.0596, 72.8295),
    "400053": ("Andheri West, Mumbai", 19.1364, 72.8296), "400069": ("Andheri East, Mumbai", 19.1155, 72.8722),
    "400076": ("Powai, Mumbai", 19.1176, 72.9060), "400080": ("Mulund West, Mumbai", 19.1726, 72.9425),
    "400097": ("Malad East, Mumbai", 19.1860, 72.8580), "400101": ("Kandivali East, Mumbai", 19.2050, 72.8710),
    "400601": ("Thane West, MH", 19.1960, 72.9630), "400602": ("Naupada, Thane", 19.1890, 72.9750),
    "400607": ("Majiwada, Thane", 19.2240, 72.9780), "400610": ("Wagle Estate, Thane", 19.2100, 72.9500),
    "421201": ("Dombivli, MH", 19.2183, 73.0868), "421301": ("Kalyan, MH", 19.2437, 73.1355),
    "400703": ("Vashi, Navi Mumbai", 19.0771, 72.9986), "400706": ("Nerul, Navi Mumbai", 19.0330, 73.0297),
    "410210": ("Kharghar, Navi Mumbai", 19.0473, 73.0699), "400614": ("CBD Belapur, Navi Mumbai", 19.0230, 73.0400),
    "411001": ("Pune Camp, Pune", 18.5167, 73.8786), "411038": ("Kothrud, Pune", 18.5074, 73.8077),
}


def _load_india_pins() -> dict:
    """All-India PIN code area centres from the India Post pincode directory (GODL-India; GeoNames fills gaps): {pin: [label, lat, lng]}."""
    import json
    from pathlib import Path
    path = Path(__file__).parent / "data" / "in_pin_geo.json"
    try:
        return {k: tuple(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        logger.warning("India PIN dataset missing; only local PIN codes are mapped")
        return {}


PIN_GEO = {**_load_india_pins(), **LOCAL_PIN_GEO}


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().isoformat()


def today_str() -> str:
    return date.today().isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def is_manager(member: dict) -> bool:
    return member["role"] in MANAGER_ROLES


def effective_role(role) -> str:
    role = RETIRED_ROLES.get(role, role)
    return role if role in ROLES else DEFAULT_ROLE


def _clerk_user(user_id: str) -> dict:
    r = requests.get(f"https://api.clerk.com/v1/users/{user_id}", timeout=10,
                     headers={"Authorization": f"Bearer {os.environ['CLERK_SECRET_KEY']}", "User-Agent": "emergent-app"})
    r.raise_for_status()
    return r.json()


_ADMIN_CHECKED: dict[str, float] = {}


def _prune_admin_checks() -> None:
    if len(_ADMIN_CHECKED) > 20000:
        oldest = sorted(_ADMIN_CHECKED, key=_ADMIN_CHECKED.get)[:10000]
        for uid in oldest:
            _ADMIN_CHECKED.pop(uid, None)


async def _clerk_profile(user_id: str) -> dict:
    """Fetch the Clerk profile off the event loop so a slow Clerk call never freezes other requests."""
    return _profile_from_clerk(await asyncio.to_thread(_clerk_user, user_id))


def _profile_from_clerk(cu: dict) -> dict:
    admins = {e.strip().lower() for e in os.environ.get("ADMIN_EMAIL", "").split(",") if e.strip()}
    emails = cu.get("email_addresses") or []
    primary = next((e for e in emails if e["id"] == cu.get("primary_email_address_id")), emails[0] if emails else None)
    is_admin = any(e["email_address"].lower() in admins and (e.get("verification") or {}).get("status") == "verified" for e in emails)
    name = " ".join(x for x in [cu.get("first_name"), cu.get("last_name")] if x) or (primary["email_address"].split("@")[0] if primary else "User")
    return {"email": primary["email_address"].lower() if primary else "", "name": name, "is_admin": is_admin}


async def current_member(user: dict = Depends(require_user)) -> dict:
    member = await _resolve_member(user)
    from security import is_revoked, track_session
    sid = user.get("session_id")
    if sid and await is_revoked(sid):
        raise HTTPException(401, "This session was signed out. Please sign in again.")
    await track_session(user, member)
    return member


async def _resolve_member(user: dict) -> dict:
    uid = user["user_id"]
    member = await db.users.find_one({"user_id": uid}, {"_id": 0})
    if member is None or not member.get("role"):
        try:
            prof = await _clerk_profile(uid)
        except requests.RequestException:
            logger.exception("Clerk profile lookup failed for %s", uid)
            raise HTTPException(503, "Sign-in service is busy, please try again in a moment")
        role = "manager_l2" if prof["is_admin"] else DEFAULT_ROLE
        await db.users.update_one({"user_id": uid, "role": {"$in": [None, ""]}}, {"$set": {"role": role}})
        member = await db.users.find_one_and_update(
            {"user_id": uid},
            {"$setOnInsert": {"user_id": uid, "role": role, "email": prof["email"], "name": prof["name"], "phone": "",
                              "notify_email": True, "notify_inapp": True, "created_at": now_iso()}},
            upsert=True, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if member.get("env") != ENV:
        await db.users.update_one({"user_id": uid}, {"$set": {"env": ENV}})
    if effective_role(member["role"]) == "pending":
        # An ADMIN_EMAIL user who first signed in before being listed (or before verifying) is promoted here.
        # Checked at most every 20 s per user, so the waiting page's polling doesn't hammer Clerk.
        prof = {"is_admin": False}
        _prune_admin_checks()
        if time.monotonic() - _ADMIN_CHECKED.get(uid, -1e9) > 20:
            _ADMIN_CHECKED[uid] = time.monotonic()
            try:
                prof = await _clerk_profile(uid)
            except requests.RequestException:
                pass
        if prof["is_admin"]:
            member = await db.users.find_one_and_update({"user_id": uid}, {"$set": {"role": "manager_l2"}},
                                                        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
            await audit(None, "user.admin_promote", "profile", uid, {"from": "pending", "to": "manager_l2"})
            return {**member, "env": ENV, "role": "manager_l2"}
    if effective_role(member["role"]) == "pending":
        first = await db.users.update_one({"user_id": uid, "signup_notified": {"$ne": True}}, {"$set": {"signup_notified": True}})
        if first.modified_count:
            await notify(await manager_user_ids(), "signup", "New sign-up waiting",
                         f"{member.get('name', '')} ({member.get('email', '')}) is waiting for approval.", "/agents")
    return {**member, "env": ENV, "role": effective_role(member["role"])}


def require_role(*roles: str):
    async def check(member: dict = Depends(current_member)) -> dict:
        if member["role"] not in roles:
            raise HTTPException(status_code=403, detail="Not allowed for your role")
        return member
    return check


require_manager = require_role(*MANAGER_ROLES)
require_l2 = require_role("manager_l2")
require_staff = require_role("manager_l2", "manager_l1", "agent")


def case_scope(member: dict) -> dict:
    return {} if is_manager(member) else {"assigned_agent_user_id": member["user_id"]}


async def get_case_for(member: dict, case_id: str) -> dict:
    case = await db.recovery_cases.find_one({"id": case_id, **case_scope(member)}, {"_id": 0})
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


async def audit(actor: dict | None, action: str, entity_type: str, entity_id: str = "", details: dict | None = None):
    await db.audit_logs.insert_one({
        "id": new_id(), "action": action, "entity_type": entity_type, "entity_id": entity_id,
        "actor_id": actor.get("user_id") if actor else "system", "actor_name": actor.get("name") if actor else "System",
        "actor_role": actor.get("role") if actor else "system", "details": details or {}, "created_at": now_iso(),
    })
    from realtime import publish_refresh
    await publish_refresh()


async def add_activity(case_id: str, type_: str, title: str, actor: dict | None, details: dict | None = None, client_id: str | None = None):
    doc = {"id": new_id(), "case_id": case_id, "type": type_, "title": title, "details": details or {},
           "actor_id": actor.get("user_id") if actor else "system", "actor_name": actor.get("name") if actor else "System",
           "created_at": now_iso()}
    if client_id:
        doc["client_id"] = client_id
    await db.recovery_activities.insert_one(doc)
    doc.pop("_id", None)
    return doc


async def manager_user_ids() -> list[str]:
    users = await db.users.find({"role": {"$in": list(MANAGER_ROLES)}, **IN_ENV}, {"_id": 0, "user_id": 1}).to_list(500)
    return [u["user_id"] for u in users]


async def notify(user_ids: list[str], type_: str, title: str, message: str, link: str = "", email: bool = False):
    from realtime import publish_refresh
    from email_service import send_staff_email
    for uid in {u for u in user_ids if u}:
        await db.notifications.insert_one({"id": new_id(), "user_id": uid, "type": type_, "title": title, "message": message,
                                           "link": link, "read": False, "created_at": now_iso()})
        await publish_refresh()
        if email:
            user = await db.users.find_one({"user_id": uid}, {"_id": 0})
            if user and user.get("notify_email", True) and user.get("email"):
                await send_staff_email(user["email"], user.get("name", ""), title, message)
