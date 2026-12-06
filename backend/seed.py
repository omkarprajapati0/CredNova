"""Demo dataset (every record is flagged is_demo=True). Runs once on an empty database."""
import random
from datetime import datetime, timedelta, timezone

from core import db, new_id, now, LOCAL_PIN_GEO as PIN_GEO
from case_service import create_case
from ai_service import analyse_case

AGENTS = [
    ("Amit Verma", ["400601", "400602", "400607", "421201", "421301"], "Thane, MH", 30, "amit"),
    ("Rohan Sharma", ["400050", "400053", "400069", "400076", "400001"], "Mumbai West", 25, "rohan"),
    ("Priya Nair", ["400703", "400706", "410210", "400614"], "Navi Mumbai", 25, "priya"),
    ("Aman Tiwari", ["400080", "400097", "400101", "400610"], "Mumbai North", 20, "aman"),
    ("Sneha Kulkarni", ["411001", "411038"], "Pune", 15, "sneha"),
]
FIRST = ["Amit", "Neha", "Rahul", "Pooja", "Vikash", "Sanjay", "Kavita", "Arjun", "Meera", "Suresh", "Anjali", "Deepak", "Ritu",
         "Manoj", "Swati", "Karan", "Nisha", "Rajesh", "Sunita", "Vivek", "Asha", "Imran", "Farah", "Joseph", "Lakshmi"]
LAST = ["Verma", "Sharma", "Patil", "Singh", "Gupta", "Joshi", "Iyer", "Desai", "Khan", "Pawar", "Naik", "Shetty", "Mehta", "Rao", "Kulkarni"]
NOTES_POS = ["Customer agreed to pay after salary credit on the 5th.", "Cooperative, will pay partial amount this week.",
             "Customer ready to settle, asked for payment link."]
NOTES_NEG = ["Customer refused to discuss, says amount is disputed.", "Phone switched off for third time.",
             "Customer not interested in a plan right now, call back later."]
NOTES_NEU = ["Spoke to spouse, customer travelling; call back Monday.", "Customer asked for the loan statement by email."]


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


async def seed_demo():
    if await db.settings.find_one({"key": "demo_seeded"}) or await db.recovery_cases.count_documents({}):
        return
    rnd = random.Random(42)
    agents = []
    for name, pins, city, cap, key in AGENTS:
        a = {"id": new_id(), "user_id": None, "demo_key": key, "name": name, "email": f"{key}@demo.recoveriq.in", "phone": "",
             "pin_codes": pins, "city": city, "capacity": cap, "available": key != "sneha", "is_demo": True, "created_at": iso(now())}
        await db.agents.insert_one(dict(a)); agents.append(a)
    pins = list(PIN_GEO.keys())
    t0 = now()
    for i in range(48):
        name = f"{FIRST[i % len(FIRST)]} {LAST[(i * 7) % len(LAST)]}"
        dpd = rnd.choice([5, 12, 20, 28, 38, 45, 52, 64, 72, 90, 105, 130, 160, 210])
        created = t0 - timedelta(days=rnd.randint(3, 170))
        hist = ",".join(rnd.choice("PPPM" if dpd < 45 else "PMM") for _ in range(6))
        rec = {"customer_code": f"CUST-{5000 + i}", "customer_name": name, "loan_number": f"LN{2024000 + i * 13}",
               "outstanding": float(rnd.choice([18000, 32000, 42000, 60000, 75000, 95000, 120000, 160000, 240000])),
               "emi_due_date": (t0 - timedelta(days=dpd)).date().isoformat(), "dpd": dpd, "phone": f"9{rnd.randint(100000000, 999999999)}",
               "email": f"{name.split()[0].lower()}.{i}@example.com", "pin_code": pins[i % len(pins)], "payment_history": hist, "created_at": iso(created)}
        case = await create_case(rec, None, is_demo=True)
        await db.recovery_activities.update_many({"case_id": case["id"], "type": "case_created"}, {"$set": {"created_at": rec["created_at"]}})
        agent = next((a for a in agents if rec["pin_code"] in a["pin_codes"]), None)
        if not agent or i % 9 == 0:
            continue
        assigned_at = created + timedelta(days=1)
        await db.recovery_cases.update_one({"id": case["id"]}, {"$set": {"assigned_agent_id": agent["id"], "assigned_agent_name": agent["name"],
                                                                        "status": "assigned", "assigned_at": iso(assigned_at)}})
        await db.case_assignments.insert_one({"id": new_id(), "case_id": case["id"], "case_number": case["case_number"], "previous_agent_id": None,
                                              "previous_agent_name": None, "new_agent_id": agent["id"], "new_agent_name": agent["name"],
                                              "assigned_by": "system", "assigned_by_name": "Demo seed", "reason": "Initial demo allocation",
                                              "source": "recommended", "created_at": iso(assigned_at)})
        status, outstanding = "contacted", rec["outstanding"]
        for k in range(rnd.randint(1, 3)):
            when = assigned_at + timedelta(days=2 + k * 3, hours=rnd.randint(1, 8))
            if when > t0:
                break
            mood = rnd.random()
            outcome, note = (("promise_to_pay", rnd.choice(NOTES_POS)) if mood < 0.4 else ("refused", rnd.choice(NOTES_NEG)) if mood < 0.65
                             else ("not_answered", "No answer.") if mood < 0.8 else ("connected", rnd.choice(NOTES_NEU)))
            await db.call_logs.insert_one({"id": new_id(), "case_id": case["id"], "case_number": case["case_number"], "customer_name": name,
                                           "customer_id": case["customer_id"], "agent_user_id": None, "agent_name": agent["name"], "outcome": outcome,
                                           "notes": note, "duration_sec": rnd.randint(20, 400), "follow_up_date": "", "created_at": iso(when)})
            await db.recovery_activities.insert_one({"id": new_id(), "case_id": case["id"], "type": "call", "title": f"Call – {outcome.replace('_', ' ')}",
                                                     "details": {"text": note, "outcome": outcome}, "actor_id": "demo", "actor_name": agent["name"], "created_at": iso(when)})
        if rnd.random() < 0.55:
            amt = round(outstanding * rnd.choice([0.25, 0.4, 0.5, 1.0]))
            pdt = min(assigned_at + timedelta(days=rnd.randint(5, 40)), t0 - timedelta(hours=2))
            await db.payments.insert_one({"id": new_id(), "transaction_id": f"TXN-DEMO{i:03d}", "case_id": case["id"], "case_number": case["case_number"],
                                          "customer_id": case["customer_id"], "customer_name": name, "loan_number": rec["loan_number"], "amount": float(amt),
                                          "currency": "INR", "status": "successful", "channel": rnd.choice(["digital", "digital", "field"]), "mode": "demo_seed",
                                          "gateway": "Demo seed data", "link_token": new_id(), "agent_id": agent["id"], "agent_user_id": None,
                                          "agent_name": agent["name"], "created_by": "system", "created_at": iso(pdt), "payment_date": iso(pdt),
                                          "verified_at": iso(pdt), "transaction_reference": f"DEMOREF{i:04d}", "receipt_number": f"RIQ-DEMO-{i:04d}"})
            await db.recovery_activities.insert_one({"id": new_id(), "case_id": case["id"], "type": "payment", "title": f"Payment ₹{amt:,.0f} verified (demo data)",
                                                     "details": {}, "actor_id": "system", "actor_name": "System", "created_at": iso(pdt)})
            outstanding -= amt
            status = "recovered" if outstanding <= 0 else "partially_paid"
        elif rnd.random() < 0.5:
            broken = rnd.random() < 0.4
            pdate = (t0 - timedelta(days=rnd.randint(2, 10))) if broken else (t0 + timedelta(days=rnd.randint(1, 12)))
            await db.promise_to_pay.insert_one({"id": new_id(), "case_id": case["id"], "case_number": case["case_number"], "customer_id": case["customer_id"],
                                                "customer_name": name, "amount": round(outstanding * 0.5), "promised_date": pdate.date().isoformat(),
                                                "follow_up_date": pdate.date().isoformat(), "status": "broken" if broken else "pending", "notes": "",
                                                "agent_user_id": None, "created_by": "demo", "created_by_name": agent["name"],
                                                "history": [{"status": "pending", "by": agent["name"], "at": iso(pdate - timedelta(days=5))}],
                                                "created_at": iso(pdate - timedelta(days=5)), "updated_at": iso(t0)})
            status = "follow_up" if broken else "promise_to_pay"
            if broken:
                await db.recovery_cases.update_one({"id": case["id"]}, {"$set": {"flagged": True}, "$inc": {"broken_promises": 1}})
        if agent["demo_key"] == "amit" and status not in ("recovered",) and rnd.random() < 0.6:
            vt = (t0 + timedelta(days=rnd.randint(0, 3))).replace(hour=rnd.choice([10, 11, 14, 16]), minute=30, second=0, microsecond=0)
            await db.field_visits.insert_one({"id": new_id(), "case_id": case["id"], "case_number": case["case_number"], "customer_name": name,
                                              "agent_user_id": None, "agent_name": agent["name"], "scheduled_at": vt.strftime("%Y-%m-%dT%H:%M"),
                                              "address": case["city"], "purpose": "Discuss repayment plan", "status": "scheduled",
                                              "lat": case["lat"], "lng": case["lng"], "created_at": iso(t0)})
        upd = {"status": status, "outstanding": max(outstanding, 0), "updated_at": iso(t0 - timedelta(hours=rnd.randint(1, 72)))}
        await db.recovery_cases.update_one({"id": case["id"]}, {"$set": upd})
        await db.loans.update_one({"id": case["loan_id"]}, {"$set": {"outstanding": max(outstanding, 0)}})
        await analyse_case(case["id"], None, use_llm=False)
    await db.settings.insert_one({"key": "demo_seeded", "value": True, "created_at": iso(now())})


async def link_demo_agent(user_id: str, demo_key: str):
    """Attach a signed-up user to a demo agent profile so it owns that agent's demo cases."""
    agent = await db.agents.find_one({"demo_key": demo_key}, {"_id": 0})
    if not agent:
        return
    await db.agents.update_one({"id": agent["id"]}, {"$set": {"user_id": user_id}})
    await db.recovery_cases.update_many({"assigned_agent_id": agent["id"]}, {"$set": {"assigned_agent_user_id": user_id}})
    for coll in ("call_logs", "field_visits", "promise_to_pay"):
        await db[coll].update_many({"agent_name": agent["name"]} if coll != "promise_to_pay" else {"created_by_name": agent["name"]}, {"$set": {"agent_user_id": user_id}})
    await db.payments.update_many({"agent_id": agent["id"]}, {"$set": {"agent_user_id": user_id}})
