# Location-based allocation: agent duty/live location, nearest-first recommendations, case options, auto-allocate preview/apply, all-India PIN geo.
# Auth: mints short-lived Clerk session tokens via the Clerk Backend API (dev instance only) for the demo users.
import os, sys, uuid, time
import pytest, requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, "/app/backend")
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
from clerk_test_users import bapi  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/") + "/api"
USERS = {"agent": "user_3N6BFWIb8OPykcYActhy3w7lpt0",      # amit.verma (agent)
         "l2": "user_3N6D6Vzz9jj3VFAQsKvudWM538i",          # neha.admin
         "l1": "user_3N6BFRyJUAiTuO1RPkdMy16Zlqy"}          # amit.mehta
AMIT_VERMA = "04092414-d2cd-46f4-bdf0-910917f2546c"
REAL_AGENT = "9fd541c4-b375-4e58-8bd2-88871865892c"  # real person - never assign
BANDRA = {"lat": 19.0596, "lng": 72.8295, "accuracy": 15}
_sessions = {}


class Client:
    def __init__(self, who):
        self.who = who
        if who not in _sessions:
            _sessions[who] = bapi("POST", "/sessions", {"user_id": USERS[who]})["id"]

    def _h(self):
        return {"Authorization": "Bearer " + bapi("POST", f"/sessions/{_sessions[self.who]}/tokens", {})["jwt"]}

    def get(self, p, **kw):
        return requests.get(BASE_URL + p, headers=self._h(), timeout=60, **kw)

    def post(self, p, **kw):
        return requests.post(BASE_URL + p, headers=self._h(), timeout=60, **kw)

    def delete(self, p, **kw):
        return requests.delete(BASE_URL + p, headers=self._h(), timeout=60, **kw)


@pytest.fixture(scope="module")
def agent():
    return Client("agent")


@pytest.fixture(scope="module")
def l2():
    return Client("l2")


@pytest.fixture(scope="module")
def l1():
    return Client("l1")


@pytest.fixture(scope="module")
def cases(l2):
    """Two TEST_ cases: Bandra (400050) and New Delhi (110001)."""
    made = {}
    for pin in ("400050", "110001"):  # names: letters only (validator)
        tag = uuid.uuid4().hex[:6]
        r = l2.post("/cases", json={"customer_code": f"TEST_C{tag}", "customer_name": "TEST Cust " + ("Bandra" if pin == "400050" else "Delhi"), "loan_number": f"TEST-L{tag}",
                                     "outstanding": "50000", "emi_due_date": "2026-11-01", "dpd": "40", "phone": "9000000001",
                                     "email": f"test_{tag}@example.com", "pin_code": pin})
        assert r.status_code == 200, r.text
        made[pin] = r.json()
    yield made
    for c in made.values():
        print("cleanup", c.get("id"), l2.delete(f"/cases/{c['id']}").status_code)


def _agents(c):
    r = c.get("/agents")
    assert r.status_code == 200
    return {a["id"]: a for a in r.json()}


# ---- duty / location ----
class TestDuty:
    def test_location_off_duty_409(self, agent):
        assert agent.post("/agents/me/duty", json={"on_duty": False}).status_code == 200
        r = agent.post("/agents/me/location", json=BANDRA)
        assert r.status_code == 409

    def test_manager_duty_403(self, l2, l1):
        assert l2.post("/agents/me/duty", json={"on_duty": True}).status_code == 403
        assert l1.post("/agents/me/location", json=BANDRA).status_code == 403

    def test_location_validation(self, agent):
        assert agent.post("/agents/me/duty", json={"on_duty": True}).status_code == 200
        assert agent.post("/agents/me/location", json={"lat": 120, "lng": 72}).status_code == 422

    def test_duty_on_live_position(self, agent, l2):
        assert agent.post("/agents/me/duty", json={"on_duty": True}).json()["on_duty"] is True
        r = agent.post("/agents/me/location", json=BANDRA)
        assert r.status_code == 200 and r.json()["ok"]
        a = _agents(l2)[AMIT_VERMA]
        assert a["on_duty"] is True and a["position"]["basis"] == "live"
        assert a["position"]["lat"] == 19.0596 and a["last_seen_at"]


# ---- recommendations / options / PIN geo ----
class TestRecommendations:
    def test_pin_geo_all_india(self, l2, cases):
        c = l2.get(f"/cases/{cases['110001']['id']}").json()
        c = c.get("case", c)
        assert "Delhi" in (c.get("city") or "") and abs(c["lat"] - 28.64) < 0.2, c.get("city")

    def test_bandra_recommendation_live(self, agent, l2, cases):
        agent.post("/agents/me/duty", json={"on_duty": True}); agent.post("/agents/me/location", json=BANDRA)
        ids = ",".join(c["id"] for c in cases.values())
        r = l2.get("/allocation/recommendations", params={"case_ids": ids})
        assert r.status_code == 200
        by = {x["case"]["pin_code"]: x["options"] for x in r.json()}
        opts = by["400050"]
        print([(o["agent_name"], o["distance_km"], o["basis"]) for o in opts])
        names = [o["agent_name"] for o in opts]
        assert "Amit Verma" in names[:2]
        amit = next(o for o in opts if o["agent_name"] == "Amit Verma")
        assert amit["basis"] == "live" and amit["distance_km"] == 0.0
        d = [o["distance_km"] for o in opts]
        assert d == sorted(d)
        delhi = by["110001"]
        assert delhi and all(o["distance_km"] and o["distance_km"] > 1000 for o in delhi)

    def test_case_options_all_agents(self, l2, cases):
        r = l2.get(f"/allocation/case-options/{cases['400050']['id']}")
        assert r.status_code == 200
        opts = r.json()["options"]
        assert len(opts) >= 6
        blocked = {o["agent_name"]: o["blocked"] for o in opts}
        assert blocked.get("Sneha Kulkarni") == "unavailable"
        free = [o for o in opts if not o["blocked"]]
        assert [o["distance_km"] for o in free] == sorted(o["distance_km"] for o in free)
        assert opts.index(free[-1]) < len(free)  # blocked last


# ---- auto allocate ----
class TestAuto:
    def test_preview_and_apply(self, agent, l2, cases):
        agent.post("/agents/me/duty", json={"on_duty": True}); agent.post("/agents/me/location", json=BANDRA)
        ids = [cases["400050"]["id"], cases["110001"]["id"]]
        p = l2.post("/allocation/auto/preview", json={"case_ids": ids})
        assert p.status_code == 200, p.text
        d = p.json()
        assert len(d["items"]) == 2 and d["agents_live"] >= 1
        for it in d["items"]:
            assert it["agent_id"] and isinstance(it["alternatives"], list)
        # apply only Bandra case, explicitly to Amit Verma
        a = l2.post("/allocation/auto/apply", json={"items": [{"case_id": ids[0], "agent_id": AMIT_VERMA}]})
        assert a.status_code == 200 and len(a.json()["assigned"]) == 1, a.text
        h = l2.get("/allocation/history", params={"case_id": ids[0]}).json()
        assert h[0]["source"] == "auto_location" and h[0]["reason"].startswith("Auto-allocated by location: 0.0 km away (live location)"), h[0]
        # re-apply -> skipped
        a2 = l2.post("/allocation/auto/apply", json={"items": [{"case_id": ids[0], "agent_id": AMIT_VERMA}]}).json()
        assert a2["assigned"] == [] and a2["skipped"][0]["reason"] == "Already assigned or closed"
        # unticked Delhi case stays unassigned
        c = l2.get(f"/cases/{ids[1]}").json(); c = c.get("case", c)
        assert c.get("assigned_agent_id") is None

    def test_manual_assign_source(self, l2, cases):
        cid = cases["110001"]["id"]
        r = l2.post("/allocation/assign", json={"case_id": cid, "agent_id": AMIT_VERMA, "source": "manual"})
        assert r.status_code == 200, r.text
        assert r.json()["source"] == "manual"

    def test_apply_unknown_agent_skipped(self, l2, cases):
        r = l2.post("/allocation/auto/apply", json={"items": [{"case_id": cases["110001"]["id"], "agent_id": "nope"}]})
        assert r.status_code == 200 and r.json()["skipped"]

    def test_plan_auto_capacity(self):
        from location_service import plan_auto
        ag = [{"id": "a", "name": "A", "capacity": 2, "available": True, "pin_codes": ["400050"]},
              {"id": "b", "name": "B", "capacity": 5, "available": True, "pin_codes": ["421301"]}]
        cs = [{"id": f"c{i}", "case_number": f"c{i}", "customer_name": "x", "pin_code": "400050", "lat": 19.0596, "lng": 72.8295, "priority": i} for i in range(4)]
        items, unplaced = plan_auto(cs, ag, {"a": 1, "b": 4})
        assert [i["agent_id"] for i in items].count("a") == 1 and [i["agent_id"] for i in items].count("b") == 1
        assert len(unplaced) == 2


# ---- off duty clears ----
class TestOffDuty:
    def test_off_duty_clears_location(self, agent, l2):
        assert agent.post("/agents/me/duty", json={"on_duty": False}).status_code == 200
        a = _agents(l2)[AMIT_VERMA]
        assert a["on_duty"] is False and a["last_seen_at"] is None
        assert (a["position"] or {}).get("basis") != "live"
        assert "location" not in a
