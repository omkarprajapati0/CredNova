"""Session controls: see where people are signed in and sign sessions out."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from clerk_auth import require_user
from core import db, current_member, require_manager, audit, is_manager, IN_ENV
from security import limit_user, revoke_session

router = APIRouter(prefix="/api")
ACTIVE_DAYS = 7


def _since(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def _device(ua: str) -> str:
    u = (ua or "").lower()
    os_ = "Android" if "android" in u else "iPhone" if "iphone" in u else "iPad" if "ipad" in u else "Windows" if "windows" in u else \
        "Mac" if "mac os" in u else "Linux" if "linux" in u else "Unknown device"
    br = "Edge" if "edg/" in u else "Chrome" if "chrome" in u else "Firefox" if "firefox" in u else "Safari" if "safari" in u else "Browser"
    return f"{br} on {os_}"


def _view(s: dict, current_sid: str | None) -> dict:
    return {"sid": s["sid"], "user_id": s["user_id"], "name": s.get("name", ""), "email": s.get("email", ""), "device": _device(s.get("user_agent", "")),
            "ip": s.get("last_ip", ""), "first_seen_at": s.get("first_seen_at"), "last_seen_at": s.get("last_seen_at"),
            "revoked": bool(s.get("revoked")), "ended": bool(s.get("ended")), "revoked_by": s.get("revoked_by"), "revoked_at": s.get("revoked_at"), "current": s["sid"] == current_sid}


async def _can_manage(actor: dict, target_user_id: str) -> bool:
    if actor["user_id"] == target_user_id or actor["role"] == "manager_l2":
        return True
    if actor["role"] == "manager_l1":  # Level 1 managers may sign out agents only
        target = await db.users.find_one({"user_id": target_user_id}, {"_id": 0, "role": 1})
        return bool(target and target.get("role") in ("agent", "pending"))
    return False



@router.get("/me/sessions")
async def my_sessions(member: dict = Depends(current_member), user: dict = Depends(require_user)):
    rows = await db.user_sessions.find({"user_id": member["user_id"], "last_seen_at": {"$gte": _since(30)}, "revoked": False, "ended": {"$ne": True}},
                                       {"_id": 0}).sort("last_seen_at", -1).to_list(50)
    return [_view(s, user.get("session_id")) for s in rows]


@router.post("/me/sessions/revoke-others")
async def revoke_my_others(member: dict = Depends(limit_user("session_revoke", 20, 60)), user: dict = Depends(require_user)):
    rows = await db.user_sessions.find({"user_id": member["user_id"], "revoked": False, "ended": {"$ne": True}, "sid": {"$ne": user.get("session_id")}},
                                       {"_id": 0, "sid": 1}).to_list(100)
    for s in rows:
        await revoke_session(s["sid"], member, "signed out from another device")
    await audit(member, "auth.revoke_other_sessions", "session", user.get("session_id") or "", {"count": len(rows)})
    return {"revoked": len(rows)}


@router.get("/security/sessions")
async def all_sessions(member: dict = Depends(require_manager), user: dict = Depends(require_user), include_ended: bool = False):
    """Recent sign-in sessions. Level 2 sees everyone; Level 1 sees agents and themselves."""
    f = {"last_seen_at": {"$gte": _since(30 if include_ended else ACTIVE_DAYS)}}
    if not include_ended:
        f["revoked"] = False
        f["ended"] = {"$ne": True}
    if member["role"] != "manager_l2":
        ids = [u["user_id"] for u in await db.users.find({"role": {"$in": ["agent", "pending"]}, **IN_ENV}, {"_id": 0, "user_id": 1}).to_list(1000)]
        f["user_id"] = {"$in": ids + [member["user_id"]]}
    rows = await db.user_sessions.find(f, {"_id": 0}).sort("last_seen_at", -1).to_list(300)
    users = {u["user_id"]: u for u in await db.users.find({"user_id": {"$in": list({r["user_id"] for r in rows})}}, {"_id": 0, "user_id": 1, "role": 1}).to_list(500)}
    # Sessions of accounts that no longer exist are not shown.
    return [{**_view(s, user.get("session_id")), "role": users[s["user_id"]].get("role", "")} for s in rows if s["user_id"] in users]


class RevokeIn(BaseModel):
    reason: str = Field(default="", max_length=200)


@router.post("/security/sessions/{sid}/revoke")
async def revoke_one(sid: str, body: RevokeIn, member: dict = Depends(limit_user("session_revoke", 20, 60))):
    s = await db.user_sessions.find_one({"sid": sid}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Session not found")
    if not is_manager(member) and s["user_id"] != member["user_id"]:
        raise HTTPException(403, "Not allowed")
    if not await _can_manage(member, s["user_id"]):
        raise HTTPException(403, "Level 1 managers can only sign out agents")
    if s.get("revoked"):
        return {"sid": sid, "revoked": True, "changed": False}
    await revoke_session(sid, member, body.reason or "signed out by a manager")
    await audit(member, "auth.revoke_session", "session", sid, {"user_id": s["user_id"], "email": s.get("email"), "reason": body.reason})
    return {"sid": sid, "revoked": True, "changed": True}


@router.post("/security/users/{user_id}/revoke-all")
async def revoke_all(user_id: str, body: RevokeIn, member: dict = Depends(limit_user("session_revoke", 20, 60)), user: dict = Depends(require_user)):
    if not is_manager(member):
        raise HTTPException(403, "Not allowed for your role")
    if not await _can_manage(member, user_id):
        raise HTTPException(403, "Level 1 managers can only sign out agents")
    f = {"user_id": user_id, "revoked": False, "ended": {"$ne": True}}
    if user_id == member["user_id"]:
        f["sid"] = {"$ne": user.get("session_id")}  # never cut the branch you're sitting on
    rows = await db.user_sessions.find(f, {"_id": 0, "sid": 1}).to_list(200)
    for s in rows:
        await revoke_session(s["sid"], member, body.reason or "signed out everywhere by a manager")
    await audit(member, "auth.revoke_all_sessions", "profile", user_id, {"count": len(rows), "reason": body.reason})
    return {"revoked": len(rows)}
