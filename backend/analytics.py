import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone, date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from security import limit_user, mask_pii, csv_safe
from core import db, new_id, now, now_iso, today_str, require_staff, require_manager, current_member, is_manager, manager_user_ids

router = APIRouter(prefix="/api")
CLOSED = ["recovered", "closed"]
RANGES = {"7d": (7, "day"), "30d": (30, "day"), "90d": (91, "week"), "1y": (365, "month")}


async def agent_stats(since: str | None = None) -> dict:
    out = defaultdict(lambda: {"active_cases": 0, "outstanding": 0.0, "recovered": 0.0, "calls": 0, "visits": 0, "collection_rate": 0.0})
    async for r in db.recovery_cases.aggregate([{"$match": {"assigned_agent_id": {"$ne": None}, "status": {"$nin": CLOSED}}},
                                                {"$group": {"_id": "$assigned_agent_id", "n": {"$sum": 1}, "o": {"$sum": "$outstanding"}}}]):
        out[r["_id"]].update(active_cases=r["n"], outstanding=round(r["o"], 2))
    pm = {"status": "successful", "agent_id": {"$ne": None}}
    if since:
        pm["payment_date"] = {"$gte": since}
    async for r in db.payments.aggregate([{"$match": pm}, {"$group": {"_id": "$agent_id", "s": {"$sum": "$amount"}}}]):
        out[r["_id"]]["recovered"] = round(r["s"], 2)
    agents = await db.agents.find({}, {"_id": 0, "id": 1, "user_id": 1}).to_list(500)
    for a in agents:
        s = out[a["id"]]
        if a.get("user_id"):
            s["calls"] = await db.call_logs.count_documents({"agent_user_id": a["user_id"]})
            s["visits"] = await db.field_visits.count_documents({"agent_user_id": a["user_id"], "status": "completed"})
        denom = s["recovered"] + s["outstanding"]
        s["collection_rate"] = round(s["recovered"] / denom * 100, 1) if denom else 0.0
    return dict(out)


def _buckets(range_key: str):
    days, unit = RANGES.get(range_key, RANGES["30d"])
    end = now()
    start = end - timedelta(days=days)
    edges = []
    if unit == "day":
        for i in range(days):
            d = (start + timedelta(days=i + 1)).date()
            edges.append((datetime.combine(d, datetime.min.time(), timezone.utc), d.strftime("%d %b")))
    elif unit == "week":
        for i in range(13):
            s = start + timedelta(days=7 * i)
            edges.append((s, s.strftime("%d %b")))
    else:
        for i in range(12):
            m = (end.month - 11 + i - 1) % 12 + 1
            y = end.year + ((end.month - 11 + i - 1) // 12)
            edges.append((datetime(y, m, 1, tzinfo=timezone.utc), datetime(y, m, 1).strftime("%b %y")))
    return edges, edges[0][0].isoformat()


async def recovery_trend(range_key: str, case_filter: dict | None = None) -> list[dict]:
    edges, start_iso = _buckets(range_key)
    cases = await db.recovery_cases.find(case_filter or {}, {"_id": 0, "id": 1, "created_at": 1, "outstanding": 1}).to_list(20000)
    ids = {c["id"] for c in cases}
    pays = [p for p in await db.payments.find({"status": "successful"}, {"_id": 0, "case_id": 1, "amount": 1, "payment_date": 1}).to_list(50000) if p["case_id"] in ids]
    out = []
    for i, (s, label) in enumerate(edges):
        e = edges[i + 1][0] if i + 1 < len(edges) else now()
        si, ei = s.isoformat(), e.isoformat()
        rec = sum(p["amount"] for p in pays if si <= p["payment_date"] < ei)
        alive = {c["id"] for c in cases if c["created_at"] < ei}
        outstanding = sum(c["outstanding"] for c in cases if c["id"] in alive) + sum(p["amount"] for p in pays if p["case_id"] in alive and p["payment_date"] >= ei)
        out.append({"label": label, "recovered": round(rec, 2), "outstanding": round(outstanding, 2)})
    return out


async def portfolio_kpis(case_filter: dict | None = None) -> dict:
    f = case_filter or {}
    active = await db.recovery_cases.count_documents({**f, "status": {"$nin": CLOSED}})
    agg = await db.recovery_cases.aggregate([{"$match": {**f}}, {"$group": {"_id": None, "o": {"$sum": "$outstanding"}, "orig": {"$sum": "$original_outstanding"}}}]).to_list(1)
    outstanding = agg[0]["o"] if agg else 0
    ids = [c["id"] for c in await db.recovery_cases.find(f, {"_id": 0, "id": 1}).to_list(20000)]
    rec = await db.payments.aggregate([{"$match": {"status": "successful", "case_id": {"$in": ids}}}, {"$group": {"_id": None, "s": {"$sum": "$amount"}}}]).to_list(1)
    recovered = rec[0]["s"] if rec else 0
    denom = recovered + outstanding
    return {"active_cases": active, "outstanding": round(outstanding, 2), "recovered": round(recovered, 2),
            "collection_rate": round(recovered / denom * 100, 1) if denom else 0.0, "total_cases": len(ids)}


async def risk_distribution(f: dict) -> list[dict]:
    res = []
    for r in ("high", "medium", "low"):
        n = await db.recovery_cases.count_documents({**f, "status": {"$nin": CLOSED}, "risk_category": r})
        res.append({"name": r, "value": n})
    return res


async def period_recovered(start: str, end: str, extra: dict | None = None) -> float:
    r = await db.payments.aggregate([{"$match": {"status": "successful", "payment_date": {"$gte": start, "$lt": end}, **(extra or {})}},
                                     {"$group": {"_id": None, "s": {"$sum": "$amount"}}}]).to_list(1)
    return round(r[0]["s"], 2) if r else 0.0


async def _with_case_numbers(acts: list[dict]) -> list[dict]:
    ids = list({a["case_id"] for a in acts})
    m = {c["id"]: c["case_number"] for c in await db.recovery_cases.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "case_number": 1}).to_list(len(ids) or 1)}
    return [{**a, "case_number": m.get(a["case_id"], "")} for a in acts]


@router.get("/dashboard/manager")
async def manager_dashboard(member: dict = Depends(require_manager), range: str = "30d"):
    from routes_ops import sweep_promises
    await sweep_promises()
    days = RANGES.get(range, RANGES["30d"])[0]
    end, start, prev = now(), now() - timedelta(days=days), now() - timedelta(days=2 * days)
    kpis = await portfolio_kpis()
    cur, before = await period_recovered(start.isoformat(), end.isoformat()), await period_recovered(prev.isoformat(), start.isoformat())
    kpis["recovered_in_period"] = cur
    kpis["recovered_change_pct"] = round((cur - before) / before * 100, 1) if before else None
    kpis["new_cases_in_period"] = await db.recovery_cases.count_documents({"created_at": {"$gte": start.isoformat()}})
    agents = await db.agents.find({}, {"_id": 0}).to_list(200)
    stats = await agent_stats()
    perf = sorted([{"id": a["id"], "name": a["name"], "available": a.get("available", True), **stats.get(a["id"], {})} for a in agents],
                  key=lambda x: x.get("collection_rate", 0), reverse=True)
    loc = await db.recovery_cases.aggregate([{"$match": {"status": {"$nin": CLOSED}, "lat": {"$ne": None}}},
                                             {"$group": {"_id": "$pin_code", "city": {"$first": "$city"}, "lat": {"$first": "$lat"}, "lng": {"$first": "$lng"},
                                                         "count": {"$sum": 1}, "outstanding": {"$sum": "$outstanding"}}},
                                             {"$sort": {"outstanding": -1}}, {"$limit": 12}]).to_list(12)
    high_attention = await db.recovery_cases.count_documents({"status": {"$nin": CLOSED}, "risk_category": "high", "$or": [{"assigned_agent_id": None}, {"flagged": True}]})
    digital = await db.payments.count_documents({"status": "successful", "channel": "digital", "payment_date": {"$gte": start.isoformat()}})
    broken = await db.promise_to_pay.count_documents({"status": "broken", "updated_at": {"$gte": start.isoformat()}})
    unassigned = await db.recovery_cases.count_documents({"status": {"$nin": CLOSED}, "assigned_agent_id": None})
    insights = []
    if kpis["recovered_change_pct"] is not None:
        insights.append({"tone": "good" if kpis["recovered_change_pct"] >= 0 else "bad",
                         "text": f"Recoveries {'up' if kpis['recovered_change_pct'] >= 0 else 'down'} {abs(kpis['recovered_change_pct'])}% vs previous {days} days"})
    insights += [{"tone": "bad" if high_attention else "good", "text": f"High-risk cases needing attention: {high_attention}"},
                 {"tone": "good", "text": f"{digital} payments via digital channels in this period"},
                 {"tone": "bad" if broken else "good", "text": f"{broken} broken promises in this period"},
                 {"tone": "bad" if unassigned else "good", "text": f"{unassigned} active cases awaiting allocation"}]
    top_high = [mask_pii(c) for c in await db.recovery_cases.find({"status": {"$nin": CLOSED}, "risk_category": "high"}, {"_id": 0}).sort("priority", -1).limit(4).to_list(4)]
    opps = [mask_pii(c) for c in await db.recovery_cases.find({"status": {"$nin": CLOSED}, "$or": [{"ai_opportunity": {"$nin": ["", None]}}, {"sentiment": "positive"}]}, {"_id": 0}).sort("outstanding", -1).limit(4).to_list(4)]
    sent = {s: await db.recovery_cases.count_documents({"status": {"$nin": CLOSED}, "sentiment": s}) for s in ("positive", "neutral", "negative")}
    recent_acts = await db.recovery_activities.find({}, {"_id": 0}).sort("created_at", -1).limit(8).to_list(8)
    return {
        "kpis": kpis, "trend": await recovery_trend(range), "risk": await risk_distribution({}), "agents": perf[:6],
        "locations": [{"pin_code": l["_id"], **{k: v for k, v in l.items() if k != "_id"}} for l in loc],
        "recent_cases": [mask_pii(c) for c in await db.recovery_cases.find({}, {"_id": 0}).sort("updated_at", -1).limit(6).to_list(6)],
        "recent_activity": await _with_case_numbers(recent_acts), "insights": insights,
        "ai": {"high_risk": top_high, "opportunities": opps, "sentiment": sent,
               "assessed": await db.recovery_cases.count_documents({"risk_score": {"$ne": None}}),
               "fallback": await db.recovery_cases.count_documents({"ai_status": "fallback"})},
    }


@router.get("/dashboard/agent")
async def agent_dashboard(member: dict = Depends(require_staff)):
    from routes_ops import sweep_promises
    await sweep_promises()
    uid = member["user_id"]
    f = {"assigned_agent_user_id": uid}
    agent = await db.agents.find_one({"user_id": uid}, {"_id": 0})
    active = await db.recovery_cases.find({**f, "status": {"$nin": CLOSED}}, {"_id": 0}).sort("priority", -1).to_list(1000)
    sod = datetime.combine(date.today(), datetime.min.time()).astimezone(timezone.utc).isoformat()
    today_pay = await db.payments.find({"agent_user_id": uid, "status": "successful", "payment_date": {"$gte": sod}}, {"_id": 0}).to_list(200)
    stats = (await agent_stats()).get(agent["id"], {}) if agent else {}
    my_ids = [c["id"] for c in await db.recovery_cases.find(f, {"_id": 0, "id": 1}).to_list(5000)]
    acts = await db.recovery_activities.find({"case_id": {"$in": my_ids}, "created_at": {"$gte": sod}}, {"_id": 0}).sort("created_at", -1).limit(15).to_list(15)
    visits = await db.field_visits.find({"agent_user_id": uid, "status": {"$in": ["scheduled", "in_progress"]}}, {"_id": 0}).sort("scheduled_at", 1).limit(8).to_list(8)
    promises = await db.promise_to_pay.find({"agent_user_id": uid, "status": "pending"}, {"_id": 0}).sort("promised_date", 1).limit(6).to_list(6)
    checkins = await db.field_visits.find({"agent_user_id": uid, "checkin_lat": {"$ne": None}}, {"_id": 0}).sort("checkin_at", -1).limit(20).to_list(20)
    high_out = sum(c["outstanding"] for c in active if c.get("risk_category") == "high")
    total_out = sum(c["outstanding"] for c in active)
    return {
        "agent": agent,
        "kpis": {"assigned": len(active), "outstanding": round(total_out, 2), "recovered_today": round(sum(p["amount"] for p in today_pay), 2),
                 "recovered_today_count": len(today_pay), "performance": stats.get("collection_rate", 0)},
        "cases": [mask_pii(c) for c in active],
        "progress": {"recovered": stats.get("recovered", 0), "pending": round(total_out - high_out, 2), "at_risk": round(high_out, 2),
                     "collection_rate": stats.get("collection_rate", 0)},
        "today": await _with_case_numbers(acts), "visits": visits, "promises": promises,
        "checkins": [{"lat": v["checkin_lat"], "lng": v["checkin_lng"], "customer_name": v["customer_name"], "at": v.get("checkin_at")} for v in checkins],
    }


def _case_filter(agent_id: str, risk: str, status: str) -> dict:
    f = {}
    if agent_id:
        f["assigned_agent_id"] = agent_id
    if risk:
        f["risk_category"] = risk
    if status == "active":
        f["status"] = {"$nin": CLOSED}
    elif status:
        f["status"] = status
    return f


@router.get("/analytics")
async def analytics(member: dict = Depends(require_manager), range: str = "90d", agent_id: str = "", risk: str = "", status: str = ""):
    f = _case_filter(agent_id, risk, status)
    days = RANGES.get(range, RANGES["90d"])[0]
    start = (now() - timedelta(days=days)).isoformat()
    cases = await db.recovery_cases.find(f, {"_id": 0}).to_list(20000)
    ids = [c["id"] for c in cases]
    pays = await db.payments.find({"case_id": {"$in": ids}, "created_at": {"$gte": start}}, {"_id": 0}).to_list(50000)
    ageing_def = [("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("91-180", 91, 180), ("180+", 181, 10 ** 6)]
    active = [c for c in cases if c["status"] not in CLOSED]
    ageing = [{"bucket": b, "cases": sum(1 for c in active if lo <= c["dpd"] <= hi), "outstanding": round(sum(c["outstanding"] for c in active if lo <= c["dpd"] <= hi), 2)} for b, lo, hi in ageing_def]
    succ = [p for p in pays if p["status"] == "successful"]
    failed = [p for p in pays if p["status"] == "failed"]
    channel = [{"name": ch, "amount": round(sum(p["amount"] for p in succ if p["channel"] == ch), 2), "count": sum(1 for p in succ if p["channel"] == ch)} for ch in ("digital", "field")]
    ptps = await db.promise_to_pay.find({"case_id": {"$in": ids}, "created_at": {"$gte": start}}, {"_id": 0, "status": 1}).to_list(20000)
    ful, brk = sum(1 for p in ptps if p["status"] == "fulfilled"), sum(1 for p in ptps if p["status"] == "broken")
    stats = await agent_stats(start)
    agents = await db.agents.find({"id": agent_id} if agent_id else {}, {"_id": 0}).to_list(200)
    statuses = defaultdict(int)
    for c in cases:
        statuses[c["status"]] += 1
    return {
        "kpis": await portfolio_kpis(f), "trend": await recovery_trend(range, f), "ageing": ageing, "risk": await risk_distribution(f),
        "agents": [{"name": a["name"], **stats.get(a["id"], {})} for a in agents], "channels": channel,
        "payment_success_rate": round(len(succ) / (len(succ) + len(failed)) * 100, 1) if (succ or failed) else None,
        "payments_summary": {"successful": len(succ), "failed": len(failed), "pending": sum(1 for p in pays if p["status"] == "pending"), "refunded": sum(1 for p in pays if p["status"] == "refunded")},
        "ptp_success_rate": round(ful / (ful + brk) * 100, 1) if (ful + brk) else None, "ptp_summary": {"fulfilled": ful, "broken": brk, "total": len(ptps)},
        "sentiment": [{"name": s, "value": sum(1 for c in active if c.get("sentiment") == s)} for s in ("positive", "neutral", "negative")],
        "statuses": [{"name": k, "value": v} for k, v in statuses.items()], "period_recovered": round(sum(p["amount"] for p in succ), 2),
    }


@router.get("/reports/cases.csv")
async def export_cases(member: dict = Depends(require_manager), agent_id: str = "", risk: str = "", status: str = "", _rl: dict = Depends(limit_user("export", 10, 600))):
    from core import audit
    cases = await db.recovery_cases.find(_case_filter(agent_id, risk, status), {"_id": 0}).sort("priority", -1).to_list(20000)
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["case_number", "customer_code", "customer_name", "loan_number", "outstanding", "original_outstanding", "dpd", "risk_score",
            "risk_category", "status", "assigned_agent_name", "pin_code", "city", "sentiment", "recommended_action", "is_demo"]
    w.writerow(cols)
    for c in cases:
        w.writerow([csv_safe(c.get(k, "")) for k in cols])
    await audit(member, "report.export_csv", "report", "cases", {"rows": len(cases), "agent_id": agent_id, "risk": risk, "status": status})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=crednova-cases-{today_str()}.csv"})


@router.get("/audit-logs")
async def audit_logs(member: dict = Depends(require_manager), q: str = "", action: str = "", page: int = Query(1, ge=1), page_size: int = Query(25, le=100)):
    import re
    f = {}
    if action:
        f["action"] = {"$regex": "^" + re.escape(action)}
    if q:
        rx = {"$regex": re.escape(q), "$options": "i"}
        f["$or"] = [{"actor_name": rx}, {"action": rx}, {"entity_id": rx}]
    total = await db.audit_logs.count_documents(f)
    items = await db.audit_logs.find(f, {"_id": 0}).sort("created_at", -1).skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return {"items": items, "total": total, "page": page, "page_size": page_size}

# ---------- notifications ----------


async def _daily_digest(member: dict):
    key = f"digest-{today_str()}-{member['user_id']}"
    if await db.notifications.find_one({"dedupe_key": key}, {"_id": 1}):
        return
    if is_manager(member):
        n = await db.recovery_cases.count_documents({"status": {"$nin": CLOSED}, "risk_category": "high", "assigned_agent_id": None})
        title, msg = "High-risk alert", f"{n} high-risk case(s) are not allocated yet."
        if not n:
            return
    else:
        v = await db.field_visits.count_documents({"agent_user_id": member["user_id"], "status": "scheduled", "scheduled_at": {"$regex": f"^{today_str()}"}})
        fu = await db.recovery_cases.count_documents({"assigned_agent_user_id": member["user_id"], "follow_up_date": today_str()})
        if not (v or fu):
            return
        title, msg = "Today's plan", f"{v} scheduled visit(s) and {fu} follow-up(s) due today."
    try:
        await db.notifications.insert_one({"id": new_id(), "user_id": member["user_id"], "type": "digest", "title": title, "message": msg,
                                           "link": "", "read": False, "dedupe_key": key, "created_at": now_iso()})
    except DuplicateKeyError:
        pass


@router.get("/notifications")
async def notifications(member: dict = Depends(current_member)):
    if member["role"] != "pending":
        await _daily_digest(member)
    items = await db.notifications.find({"user_id": member["user_id"]}, {"_id": 0}).sort("created_at", -1).limit(40).to_list(40)
    unread = await db.notifications.count_documents({"user_id": member["user_id"], "read": False})
    return {"items": items, "unread": unread}


class ReadIn(BaseModel):
    ids: list[str] = []


@router.post("/notifications/read")
async def mark_read(body: ReadIn, member: dict = Depends(current_member)):
    f = {"user_id": member["user_id"]}
    if body.ids:
        f["id"] = {"$in": body.ids}
    await db.notifications.update_many(f, {"$set": {"read": True}})
    return {"ok": True}


@router.get("/search")
async def global_search(q: str = Query(min_length=2), member: dict = Depends(require_staff)):
    import re
    from core import case_scope
    rx = {"$regex": re.escape(q), "$options": "i"}
    f = {**case_scope(member), "$or": [{"customer_name": rx}, {"loan_number": rx}, {"case_number": rx}, {"customer_code": rx}]}
    return await db.recovery_cases.find(f, {"_id": 0, "id": 1, "case_number": 1, "customer_name": 1, "loan_number": 1, "risk_category": 1}).limit(8).to_list(8)
