# Retest of iteration-3 fixes: idempotent duty POST, live-over-area tie-break, India Post PIN geo for new cases.
import os, sys, uuid
import pytest
from pymongo import MongoClient

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, "/app/backend")
from test_location_allocation import Client, AMIT_VERMA, BANDRA  # noqa: E402
from location_service import sort_key, rank_agents  # noqa: E402

mdb = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]


@pytest.fixture(scope="module")
def agent():
    return Client("agent")


@pytest.fixture(scope="module")
def l2():
    return Client("l2")


def _audits():
    return mdb.audit_logs.count_documents({"action": "agent.duty_on"})


# Duty endpoint idempotency + first location succeeds
class TestDutyIdempotent:
    def test_on_twice_off(self, agent, l2):
        agent.post("/agents/me/duty", json={"on_duty": False})
        before = _audits()
        r1 = agent.post("/agents/me/duty", json={"on_duty": True})
        assert r1.status_code == 200 and r1.json() == {"on_duty": True, "changed": True}
        r = agent.post("/agents/me/location", json=BANDRA)
        assert r.status_code == 200, r.text
        since1 = mdb.agents.find_one({"id": AMIT_VERMA})["duty_since"]
        r2 = agent.post("/agents/me/duty", json={"on_duty": True})
        assert r2.json() == {"on_duty": True, "changed": False}
        doc = mdb.agents.find_one({"id": AMIT_VERMA})
        assert doc["duty_since"] == since1
        assert doc["location"]["lat"] == BANDRA["lat"]  # resume keeps location
        assert _audits() == before + 1
        a = {x["id"]: x for x in l2.get("/agents").json()}[AMIT_VERMA]
        assert a["on_duty"] is True and a["position"]["basis"] == "live"
        r3 = agent.post("/agents/me/duty", json={"on_duty": False})
        assert r3.json() == {"on_duty": False, "changed": True}
        r4 = agent.post("/agents/me/duty", json={"on_duty": False})
        assert r4.json() == {"on_duty": False, "changed": False}
        doc = mdb.agents.find_one({"id": AMIT_VERMA})
        assert "location" not in doc and "duty_since" not in doc and not doc["on_duty"]
        assert agent.post("/agents/me/location", json=BANDRA).status_code == 409


# Tie-break: live beats area at equal distance
class TestTieBreak:
    def test_sort_key_live_first(self):
        area = {"distance_km": 0.0, "basis": "area", "covers_pin": True, "workload": 0, "capacity": 25}
        live = {"distance_km": 0.0, "basis": "live", "covers_pin": False, "workload": 20, "capacity": 25}
        assert sorted([area, live], key=sort_key)[0] is live
        assert sorted([{**live, "distance_km": 0.1}, area], key=sort_key)[0] is area  # distance still wins

    def test_rank_agents_live_vs_area(self):
        from datetime import datetime, timezone
        case = {"pin_code": "400050", "lat": 19.0596, "lng": 72.8295}
        ag = [{"id": "a", "name": "Area", "pin_codes": ["400050"], "capacity": 25},
              {"id": "b", "name": "Live", "pin_codes": [], "capacity": 25, "on_duty": True,
               "location": {"lat": 19.0596, "lng": 72.8295, "at": datetime.now(timezone.utc).isoformat()}}]
        r = rank_agents(case, ag, {"a": 0, "b": 10})
        assert [o["agent_id"] for o in r] == ["b", "a"] and r[0]["basis"] == "live"


# New cases get India Post coordinates
class TestPinGeo:
    @pytest.mark.parametrize("pin,lat,lng,city", [("560001", 12.99, 77.59, "Bengaluru"), ("400042", 19.14, 72.94, "Bhandup")])
    def test_case_geo(self, l2, pin, lat, lng, city):
        tag = uuid.uuid4().hex[:6]
        r = l2.post("/cases", json={"customer_code": f"TEST_C{tag}", "customer_name": "TEST Geo Cust", "loan_number": f"TEST-L{tag}",
                                     "outstanding": "50000", "emi_due_date": "2026-11-01", "dpd": "40", "phone": "9000000001",
                                     "email": f"test_{tag}@example.com", "pin_code": pin})
        assert r.status_code == 200, r.text
        c = r.json()
        try:
            got = l2.get(f"/cases/{c['id']}").json()
            got = got.get("case", got)
            assert abs(got["lat"] - lat) < 0.02 and abs(got["lng"] - lng) < 0.02, got
            assert city in got["city"]
            recs = l2.get(f"/allocation/case-options/{c['id']}")
            print(pin, recs.status_code)
        finally:
            assert l2.delete(f"/cases/{c['id']}").status_code in (200, 204)
