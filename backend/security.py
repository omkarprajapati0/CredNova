"""Security helpers: rate limiting, personal-data masking, CSV formula-injection guard, session tracking/revocation."""
import re
import time
import asyncio
from collections import defaultdict, deque

import requests
from fastapi import Depends, HTTPException, Request

from core import db, now_iso, current_member, logger

# ---------- rate limiting (in-process sliding window; one backend worker) ----------
_hits: dict[tuple, deque] = defaultdict(deque)


def client_ip(request: Request) -> str:
    from clerk_auth import _client_ip
    return _client_ip(request)


def check_rate(bucket: str, key: str, limit: int, window: int) -> None:
    now = time.monotonic()
    q = _hits[(bucket, key)]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        retry = max(1, int(window - (now - q[0])))
        raise HTTPException(429, f"Too many requests. Please wait {retry} s and try again.", headers={"Retry-After": str(retry)})
    q.append(now)
    if len(_hits) > 50000:  # keep memory bounded
        for k in [k for k, v in list(_hits.items()) if not v][:10000]:
            _hits.pop(k, None)


def limit_user(bucket: str, limit: int, window: int):
    """Dependency: per signed-in user limit (also returns the member)."""
    async def dep(member: dict = Depends(current_member)) -> dict:
        check_rate(bucket, member["user_id"], limit, window)
        return member
    return dep


def limit_ip(bucket: str, limit: int, window: int):
    """Dependency: per client IP limit for public (signed-out) endpoints."""
    async def dep(request: Request) -> None:
        check_rate(bucket, client_ip(request), limit, window)
    return dep


# ---------- personal data masking ----------
def mask_phone(p: str) -> str:
    d = re.sub(r"\D", "", p or "")
    return f"{d[:2]}{'X' * max(len(d) - 4, 0)}{d[-2:]}" if len(d) >= 6 else ("XXXX" if d else "")


def mask_email(e: str) -> str:
    if not e or "@" not in e:
        return ""
    user, dom = e.split("@", 1)
    return f"{user[:1]}{'*' * max(len(user) - 1, 2)}@{dom}"


def mask_pii(doc: dict | None) -> dict | None:
    """Return a copy of a case/customer document with phone and email masked (lists, dashboards, exports)."""
    if not doc:
        return doc
    out = dict(doc)
    if "phone" in out:
        out["phone"] = mask_phone(out["phone"])
    if "email" in out:
        out["email"] = mask_email(out["email"])
    out["pii_masked"] = True
    return out


# ---------- spreadsheet formula injection ----------
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(v):
    """Neutralise values a spreadsheet would run as a formula (CSV injection)."""
    if isinstance(v, str) and v.startswith(FORMULA_START) and not re.fullmatch(r"-?\d+(\.\d+)?", v):
        return "'" + v
    return v


def looks_like_formula(v: str) -> bool:
    return isinstance(v, str) and v.strip().startswith(("=", "+", "@")) or (isinstance(v, str) and v.strip().startswith("-") and not re.fullmatch(r"-?\d+(\.\d+)?", v.strip()))


# ---------- session tracking & revocation ----------
_seen: dict[str, float] = {}
_revoked_cache: dict[str, tuple[bool, float]] = {}


def _prune(d: dict, max_items: int = 20000) -> None:
    if len(d) > max_items:
        for k in list(d)[: len(d) - max_items // 2]:
            d.pop(k, None)


async def is_revoked(sid: str) -> bool:
    _prune(_revoked_cache)
    hit = _revoked_cache.get(sid)
    if hit and time.monotonic() - hit[1] < 15:
        return hit[0]
    doc = await db.user_sessions.find_one({"sid": sid}, {"_id": 0, "revoked": 1})
    val = bool(doc and doc.get("revoked"))
    _revoked_cache[sid] = (val, time.monotonic())
    return val


async def track_session(user: dict, member: dict) -> None:
    """Record each sign-in session (first and last seen, IP, device) at most once a minute per session."""
    sid = user.get("session_id")
    _prune(_seen)
    if not sid or time.monotonic() - _seen.get(sid, -1e9) < 60:
        return
    _seen[sid] = time.monotonic()
    now = now_iso()
    res = await db.user_sessions.update_one(
        {"sid": sid},
        {"$set": {"last_seen_at": now, "last_ip": user.get("ip", ""), "user_agent": user.get("user_agent", "")[:300], "ended": False},
         "$setOnInsert": {"sid": sid, "user_id": member["user_id"], "email": member.get("email", ""), "name": member.get("name", ""),
                          "first_seen_at": now, "first_ip": user.get("ip", ""), "revoked": False}},
        upsert=True)
    if res.upserted_id is not None:
        from core import audit
        await audit(member, "auth.sign_in", "session", sid, {"ip": user.get("ip", ""), "device": user.get("user_agent", "")[:120]})


def _clerk_revoke(sid: str) -> None:
    from clerk_auth import CLERK_BACKEND_API, _secret_key
    r = requests.post(f"{CLERK_BACKEND_API}/sessions/{sid}/revoke", headers={"Authorization": f"Bearer {_secret_key()}"}, timeout=10)
    if r.status_code not in (200, 400, 404, 422):  # already ended/unknown sessions are fine
        r.raise_for_status()


async def revoke_session(sid: str, by: dict, reason: str) -> None:
    await db.user_sessions.update_one({"sid": sid}, {"$set": {"revoked": True, "revoked_at": now_iso(), "revoked_by": by.get("name", ""),
                                                              "revoke_reason": reason}})
    _revoked_cache[sid] = (True, time.monotonic())
    try:
        await asyncio.to_thread(_clerk_revoke, sid)
    except requests.RequestException:
        logger.warning("Clerk revoke failed for %s; session is still blocked by CredNova", sid)
