"""Location-based allocation: where each agent is (live while on duty, else their coverage area) and nearest-first ranking."""
import math
from datetime import datetime, timezone

from core import PIN_GEO
from mapbox_service import driving_matrix

LIVE_MAX_AGE_MIN = 30  # a live position older than this falls back to the agent's coverage area


def km(a_lat, a_lng, b_lat, b_lng) -> float | None:
    if None in (a_lat, a_lng, b_lat, b_lng):
        return None
    p = math.pi / 180
    h = 0.5 - math.cos((b_lat - a_lat) * p) / 2 + math.cos(a_lat * p) * math.cos(b_lat * p) * (1 - math.cos((b_lng - a_lng) * p)) / 2
    return round(12742 * math.asin(math.sqrt(h)), 1)


def _age_min(iso: str) -> float | None:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 60
    except (TypeError, ValueError):
        return None


def agent_position(agent: dict) -> dict | None:
    """{lat, lng, basis: 'live'|'area', age_min, label}. Live only while on duty and recently updated."""
    loc = agent.get("location") or {}
    if agent.get("on_duty") and loc.get("lat") is not None:
        age = _age_min(loc.get("at"))
        if age is not None and age <= LIVE_MAX_AGE_MIN:
            return {"lat": loc["lat"], "lng": loc["lng"], "basis": "live", "age_min": round(age, 1), "label": "live location"}
    pts = [PIN_GEO[p] for p in agent.get("pin_codes", []) if p in PIN_GEO]
    if pts:
        return {"lat": round(sum(p[1] for p in pts) / len(pts), 5), "lng": round(sum(p[2] for p in pts) / len(pts), 5),
                "basis": "area", "age_min": None, "label": "coverage area"}
    return None


def _route_position(agent: dict, case: dict) -> dict | None:
    pos = agent_position(agent)
    if not pos or pos["basis"] != "area":
        return pos
    covered = [
        (km(PIN_GEO[pin][1], PIN_GEO[pin][2], case.get("lat"), case.get("lng")), PIN_GEO[pin])
        for pin in agent.get("pin_codes", [])
        if pin in PIN_GEO
    ]
    covered = [item for item in covered if item[0] is not None]
    if not covered:
        return pos
    _, nearest = min(covered, key=lambda item: item[0])
    return {**pos, "lat": nearest[1], "lng": nearest[2]}


def public_position(agent: dict) -> dict:
    """Fields safe to show managers: live position only while on duty."""
    pos = agent_position(agent)
    return {"on_duty": bool(agent.get("on_duty")), "position": pos,
            "last_seen_at": (agent.get("location") or {}).get("at") if agent.get("on_duty") else None}


def rank_option(agent: dict, case: dict, workload: int) -> dict:
    pos = agent_position(agent)
    if pos and pos["basis"] == "area":
        # Without a live fix, measure to the closest PIN the agent covers (not the middle of their whole area).
        ds = [d for d in (km(PIN_GEO[p][1], PIN_GEO[p][2], case.get("lat"), case.get("lng")) for p in agent.get("pin_codes", []) if p in PIN_GEO) if d is not None]
        dist = min(ds) if ds else None
    else:
        dist = km(pos["lat"], pos["lng"], case.get("lat"), case.get("lng")) if pos else None
    cap = max(agent.get("capacity", 25), 1)
    reasons = []
    if dist is not None:
        reasons.append(f"{dist} km from {pos['label']}")
    elif case.get("lat") is None:
        reasons.append("case PIN not mapped")
    else:
        reasons.append("agent location unknown")
    if case.get("pin_code") in agent.get("pin_codes", []):
        reasons.append("covers PIN " + case["pin_code"])
    reasons.append(f"workload {workload}/{cap}")
    return {"agent_id": agent["id"], "agent_name": agent["name"], "distance_km": dist, "basis": pos["basis"] if pos else None,
            "covers_pin": case.get("pin_code") in agent.get("pin_codes", []), "workload": workload, "capacity": cap, "reasons": reasons}


def sort_key(o: dict):
    # Nearest first; equal distances prefer an agent who is live on duty, then PIN coverage, then lighter workload.
    return (o["distance_km"] is None, o["distance_km"] or 0, o["basis"] != "live", not o["covers_pin"], o["workload"] / o["capacity"])


def rank_agents(case: dict, agents: list[dict], load: dict) -> list[dict]:
    opts = [rank_option(a, case, load[a["id"]]) for a in agents
            if a.get("available", True) and load[a["id"]] < a.get("capacity", 25) and a["id"] != case.get("assigned_agent_id")]
    return sorted(opts, key=sort_key)


async def rank_agents_with_routes(case: dict, agents: list[dict], load: dict) -> list[dict]:
    ranked = rank_agents(case, agents, load)
    positions = {a["id"]: _route_position(a, case) for a in agents}
    sources = [(o["agent_id"], positions[o["agent_id"]]) for o in ranked if positions.get(o["agent_id"])]
    routes = await driving_matrix(case, sources)
    if ranked and all(o["agent_id"] in routes for o in ranked):
        for option in ranked:
            route = routes[option["agent_id"]]
            option.update(route, distance_method="road")
            position = positions[option["agent_id"]]
            option["reasons"][0] = f"{route['distance_km']} km road route ({route['travel_minutes']} min) from {position['label']}"
        return sorted(ranked, key=sort_key)
    for option in ranked:
        option["distance_method"] = "straight-line"
    return ranked


async def plan_auto_with_routes(cases: list[dict], agents: list[dict], load: dict) -> tuple[list[dict], list[dict]]:
    planned = dict(load)
    items, unplaced = [], []
    for case in sorted(cases, key=lambda x: x.get("priority", 0), reverse=True):
        opts = await rank_agents_with_routes(case, agents, planned)
        if not opts:
            unplaced.append({"case_id": case["id"], "case_number": case["case_number"], "customer_name": case["customer_name"],
                             "reason": "No available agent with free capacity"})
            continue
        best = opts[0]
        planned[best["agent_id"]] += 1
        items.append({"case_id": case["id"], "case_number": case["case_number"], "customer_name": case["customer_name"],
                      "pin_code": case.get("pin_code"), "city": case.get("city"), "lat": case.get("lat"), "lng": case.get("lng"),
                      "risk_category": case.get("risk_category"), "risk_score": case.get("risk_score"),
                      "outstanding": case.get("outstanding"), "dpd": case.get("dpd"), "priority": case.get("priority"),
                      **{k: best[k] for k in ("agent_id", "agent_name", "distance_km", "basis", "reasons", "distance_method")},
                      "travel_minutes": best.get("travel_minutes"),
                      "alternatives": [{k: o[k] for k in ("agent_id", "agent_name", "distance_km", "basis", "distance_method")} for o in opts[1:4]]})
    return items, unplaced


def plan_auto(cases: list[dict], agents: list[dict], load: dict) -> tuple[list[dict], list[dict]]:
    """Greedy nearest-first plan, highest priority first, respecting remaining capacity including planned cases."""
    planned = dict(load)
    items, unplaced = [], []
    for c in sorted(cases, key=lambda x: x.get("priority", 0), reverse=True):
        opts = rank_agents(c, agents, planned)
        if not opts:
            unplaced.append({"case_id": c["id"], "case_number": c["case_number"], "customer_name": c["customer_name"],
                             "reason": "No available agent with free capacity"})
            continue
        best = opts[0]
        planned[best["agent_id"]] += 1
        items.append({"case_id": c["id"], "case_number": c["case_number"], "customer_name": c["customer_name"], "pin_code": c.get("pin_code"),
                      "city": c.get("city"), "lat": c.get("lat"), "lng": c.get("lng"), "risk_category": c.get("risk_category"),
                      "risk_score": c.get("risk_score"), "outstanding": c.get("outstanding"), "dpd": c.get("dpd"), "priority": c.get("priority"),
                      **{k: best[k] for k in ("agent_id", "agent_name", "distance_km", "basis", "reasons")},
                      "alternatives": [{k: o[k] for k in ("agent_id", "agent_name", "distance_km", "basis")} for o in opts[1:4]]})
    return items, unplaced
