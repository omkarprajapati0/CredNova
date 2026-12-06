from fastapi import HTTPException
from pymongo import ReturnDocument

from core import db, new_id, now_iso, PIN_GEO, audit, add_activity, notify
from ai_service import analyse_case
from mapbox_service import geocode_address


async def next_case_number() -> str:
    doc = await db.counters.find_one_and_update({"_id": "case_number"}, {"$inc": {"seq": 1}}, upsert=True,
                                                return_document=ReturnDocument.AFTER)
    return f"C-{10000 + doc['seq']}"


async def create_case(rec: dict, actor: dict | None, batch_id: str = "", is_demo: bool = False, use_llm: bool = False) -> dict:
    """rec keys: customer_code, customer_name, loan_number, outstanding, emi_due_date, dpd, phone, email, pin_code, payment_history"""
    ts = now_iso()
    customer = await db.customers.find_one({"customer_code": rec["customer_code"]}, {"_id": 0})
    if not customer:
        customer = {"id": new_id(), "customer_code": rec["customer_code"], "name": rec["customer_name"], "phone": rec["phone"],
                    "email": rec["email"], "pin_code": rec["pin_code"], "address": rec.get("address", ""),
                    "sms_opt_in": rec.get("sms_opt_in", False),
                    "sms_opt_in_at": ts if rec.get("sms_opt_in") else None,
                    "sms_opt_in_source": ("csv" if batch_id else "manual") if rec.get("sms_opt_in") else "",
                    "sms_opt_in_by": actor.get("user_id") if actor and rec.get("sms_opt_in") else None,
                    "is_demo": is_demo, "created_at": ts, "updated_at": ts}
        await db.customers.insert_one(dict(customer))
    geo = PIN_GEO.get(rec["pin_code"])
    address_geo = await geocode_address(rec.get("address", ""))
    coordinates = address_geo.get("coordinates")
    loan = {"id": new_id(), "customer_id": customer["id"], "loan_number": rec["loan_number"], "principal_outstanding": rec["outstanding"],
            "outstanding": rec["outstanding"], "emi_due_date": rec["emi_due_date"], "dpd": rec["dpd"],
            "payment_history": rec.get("payment_history", ""), "is_demo": is_demo, "created_at": ts, "updated_at": ts}
    await db.loans.insert_one(dict(loan))
    case = {"id": new_id(), "case_number": await next_case_number(), "customer_id": customer["id"], "customer_code": rec["customer_code"],
            "customer_name": rec["customer_name"], "loan_id": loan["id"], "loan_number": rec["loan_number"], "phone": rec["phone"],
            "email": rec["email"], "pin_code": rec["pin_code"], "address": rec.get("address", ""),
            "sms_opt_in": rec.get("sms_opt_in", False),
            "sms_opt_in_at": ts if rec.get("sms_opt_in") else None,
            "sms_opt_in_source": ("csv" if batch_id else "manual") if rec.get("sms_opt_in") else "",
            "sms_opt_in_by": actor.get("user_id") if actor and rec.get("sms_opt_in") else None,
            "city": geo[0] if geo else "",
            "lat": coordinates["lat"] if coordinates else geo[1] if geo else None,
            "lng": coordinates["lng"] if coordinates else geo[2] if geo else None,
            "geo_source": address_geo["source"], "geo_reason": address_geo.get("reason", ""),
            "outstanding": rec["outstanding"], "original_outstanding": rec["outstanding"],
            "emi_due_date": rec["emi_due_date"], "dpd": rec["dpd"], "missed_emis": 0, "payment_history": rec.get("payment_history", ""),
            "status": "new", "risk_score": None, "risk_category": None, "priority": 0, "assigned_agent_id": None,
            "assigned_agent_user_id": None, "assigned_agent_name": None, "flagged": False, "broken_promises": 0, "sentiment": "",
            "ai_status": "pending", "import_batch_id": batch_id, "is_demo": is_demo, "created_at": rec.get("created_at", ts), "updated_at": ts}
    await db.recovery_cases.insert_one(dict(case))
    await add_activity(case["id"], "case_created", f"Case {case['case_number']} created", actor, {"source": "import" if batch_id else "manual"})
    if actor:
        await audit(actor, "case.create", "recovery_case", case["id"], {"case_number": case["case_number"], "loan_number": rec["loan_number"],
                                                                        "sms_opt_in": rec.get("sms_opt_in", False)})
    await analyse_case(case["id"], actor, use_llm=use_llm)
    return case


async def agent_workload(agent_id: str) -> int:
    return await db.recovery_cases.count_documents({"assigned_agent_id": agent_id, "status": {"$nin": ["recovered", "closed"]}})


async def assign_case(case: dict, agent: dict, actor: dict, reason: str = "", source: str = "manual") -> dict:
    if not agent.get("available", True):
        raise HTTPException(status_code=409, detail=f"{agent['name']} is marked unavailable")
    if case.get("assigned_agent_id") == agent["id"]:
        raise HTTPException(status_code=409, detail="Case is already assigned to this agent")
    prev_id, prev_name, prev_user = case.get("assigned_agent_id"), case.get("assigned_agent_name"), case.get("assigned_agent_user_id")
    if prev_id and not reason.strip():
        raise HTTPException(status_code=422, detail="A reason is required for reassignment")
    new_status = "assigned" if case["status"] in ("new", "assigned") else case["status"]
    await db.recovery_cases.update_one({"id": case["id"]}, {"$set": {
        "assigned_agent_id": agent["id"], "assigned_agent_user_id": agent.get("user_id"), "assigned_agent_name": agent["name"],
        "status": new_status, "assigned_at": now_iso(), "updated_at": now_iso()}})
    rec = {"id": new_id(), "case_id": case["id"], "case_number": case["case_number"], "previous_agent_id": prev_id,
           "previous_agent_name": prev_name, "new_agent_id": agent["id"], "new_agent_name": agent["name"], "assigned_by": actor["user_id"],
           "assigned_by_name": actor.get("name"), "reason": reason, "source": source, "created_at": now_iso()}
    await db.case_assignments.insert_one(dict(rec))
    kind = "reassigned" if prev_id else "assigned"
    await add_activity(case["id"], "assignment", f"Case {kind} to {agent['name']}", actor, {"reason": reason, "previous": prev_name})
    await audit(actor, f"case.{'reassign' if prev_id else 'assign'}", "recovery_case", case["id"],
                {"case_number": case["case_number"], "from": prev_name, "to": agent["name"], "reason": reason, "source": source})
    await notify([agent.get("user_id")], "assignment", f"New case {case['case_number']}",
                 f"{case['customer_name']} · ₹{case['outstanding']:,.0f} · {case['dpd']} DPD assigned to you.", f"/cases/{case['id']}", email=True)
    if prev_user:
        await notify([prev_user], "reassignment", f"Case {case['case_number']} reassigned",
                     f"This case was reassigned to {agent['name']}.", "")
    return rec


def score_agent(agent: dict, case: dict, workload: int, perf: float) -> tuple[float, list[str]]:
    reasons, score = [], 0.0
    pins = agent.get("pin_codes", [])
    if case["pin_code"] in pins:
        score += 50; reasons.append("covers PIN " + case["pin_code"])
    elif any(p[:3] == case["pin_code"][:3] for p in pins):
        score += 30; reasons.append("nearby area")
    cap = max(agent.get("capacity", 25), 1)
    free = max(0.0, 1 - workload / cap)
    score += free * 30; reasons.append(f"workload {workload}/{cap}")
    if case.get("risk_category") == "high" or case.get("dpd", 0) > 60:
        score += perf * 20; reasons.append(f"performance {round(perf * 100)}% for high-risk/DPD")
    else:
        score += 10
    return round(score, 1), reasons
