# Risk model riq-det-2.0: compute_factors unit tests (recency weighting, buckets, get_config upgrade),
# case assessment API (factor_details/confidence), behaviour on calls/promises, settings/risk validation, /me.
# Auth via Clerk Backend API sessions (dev instance). Run with -n 0.
import os, sys, uuid, asyncio, time
from datetime import date, timedelta
import pytest, requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, "/app/backend")
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
from clerk_test_users import bapi  # noqa: E402
import risk_engine as RE  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/") + "/api"
L2 = "user_3N6D6Vzz9jj3VFAQsKvudWM538i"
TAG = uuid.uuid4().hex[:6].upper()
KEYS = {"dpd", "recent_misses", "payment_history", "promise_reliability", "contactability", "willingness", "repayment_progress", "exposure"}
_sess = {}


class Client:
    def __init__(self, uid):
        self.uid = uid
        if uid not in _sess:
            _sess[uid] = bapi("POST", "/sessions", {"user_id": uid})["id"]

    def _h(self):
        return {"Authorization": "Bearer " + bapi("POST", f"/sessions/{_sess[self.uid]}/tokens", {})["jwt"]}

    def req(self, m, p, **kw):
        return requests.request(m, BASE_URL + p, headers=self._h(), timeout=120, **kw)


@pytest.fixture(scope="module")
def l2():
    return Client(L2)


CFG = RE.DEFAULT_CONFIG


def base_case(**kw):
    c = {"dpd": 45, "outstanding": 100000, "original_outstanding": 100000, "payment_history": "P,P,P,P,P,P", "created_at": "2026-01-01T00:00:00+00:00"}
    c.update(kw)
    return c


# ---------- unit: pure engine ----------
class TestEngineUnit:
    def test_weights_sum_100_and_8_factors(self):
        assert set(CFG["weights"]) == KEYS and sum(CFG["weights"].values()) == 100

    def test_recent_misses_weights_latest_more(self):
        f_recent, _, _ = RE.compute_factors(base_case(payment_history="P,P,P,M,M,M"), [], [], CFG)
        f_old, _, _ = RE.compute_factors(base_case(payment_history="M,M,M,P,P,P"), [], [], CFG)
        assert f_recent["recent_misses"] > f_old["recent_misses"]
        assert f_recent["payment_history"] == f_old["payment_history"] == 0.5

    def test_dpd_buckets_monotonic(self):
        vals = [RE.dpd_curve(d, 180) for d in (0, 30, 60, 90, 180, 400)]
        assert vals == sorted(vals) and vals[0] == 0 and vals[-1] == 1.0
        assert RE.dpd_bucket(45) == "SMA-1" and RE.dpd_bucket(200) == "NPA 180+"

    def test_unanswered_calls_raise_contactability(self):
        calls = [{"outcome": "not_answered", "created_at": f"2026-12-0{i}T10:00:00+00:00"} for i in (1, 2, 3)]
        f0, _, _ = RE.compute_factors(base_case(), [], [], CFG)
        f1, why, _ = RE.compute_factors(base_case(), calls, [], CFG)
        assert f1["contactability"] > f0["contactability"]
        assert "reached on 0 of the last 3 calls" in why["contactability"]

    def test_broken_promise_raises_reliability(self):
        f0, _, _ = RE.compute_factors(base_case(), [], [], CFG)
        f1, _, _ = RE.compute_factors(base_case(), [], [{"status": "broken", "promised_date": "2026-11-01"}], CFG)
        assert f1["promise_reliability"] > f0["promise_reliability"]

    def test_get_config_upgrades_v1_keys(self, monkeypatch):
        class Coll:
            async def find_one(self, *a, **k):
                return {"value": {"weights": {"dpd": 40, "amount": 20, "history": 20, "broken": 20},
                                  "thresholds": {"low_max": 30, "medium_max": 60},
                                  "normalisation": {"dpd_cap": 180, "amount_cap": 500000},
                                  "llm": {"enabled": False}}}

        class FakeDb:
            settings = Coll()
        monkeypatch.setattr(RE, "db", FakeDb())
        cfg = asyncio.run(RE.get_config())
        assert cfg["weights"] == CFG["weights"]
        assert set(cfg["normalisation"]) == set(CFG["normalisation"])
        assert cfg["llm"]["enabled"] is False  # AI settings kept


# ---------- API ----------
@pytest.fixture(scope="module")
def test_case(l2):
    body = {"customer_code": f"TESTC{TAG}", "customer_name": "TEST Riskcase", "loan_number": f"TESTLN{TAG}",
            "outstanding": "120000", "emi_due_date": "2026-11-15", "dpd": "45", "phone": "9876500011",
            "email": f"test.risk.{TAG.lower()}@example.com", "pin_code": "400050", "payment_history": "P,P,P,M,M,M"}
    r = l2.req("POST", "/cases", json=body)
    assert r.status_code == 200, r.text
    case = r.json()
    cid = case.get("id") or case.get("case", {}).get("id")
    assert cid
    yield cid
    d = l2.req("DELETE", f"/cases/{cid}")
    print("cleanup case", cid, d.status_code)


def latest(l2, cid):
    r = l2.req("GET", f"/cases/{cid}")
    assert r.status_code == 200
    return r.json()["assessment"]


class TestRiskApi:
    def test_me_l2(self, l2):
        r = l2.req("GET", "/me")
        assert r.status_code == 200 and r.json()["role"] == "manager_l2"

    def test_assessment_shape(self, l2, test_case):
        a = latest(l2, test_case)
        assert a and a["model_version"] == "riq-det-2.0"
        assert set(a["factor_details"]) == KEYS
        for k, d in a["factor_details"].items():
            assert {"label", "value", "weight", "points", "reason"} <= set(d) and d["reason"]
        assert a["confidence"] in ("high", "medium", "low")
        assert "evidence" in a and "limitations" in a

    def test_calls_increase_contactability(self, l2, test_case):
        before = latest(l2, test_case)["factor_details"]["contactability"]["points"]
        for _ in range(3):
            r = l2.req("POST", f"/cases/{test_case}/calls", json={"outcome": "not_answered", "notes": ""})
            assert r.status_code == 200, r.text
        a = l2.req("POST", f"/cases/{test_case}/analyse").json()
        cd = a["factor_details"]["contactability"]
        assert cd["points"] > before
        assert "reached on 0 of the last 3 calls" in cd["reason"]

    @pytest.mark.skipif(os.environ.get("RUN_EMAIL_SIDE_EFFECTS") != "1",
                        reason="marking a promise broken emails ALL real managers; opt in with RUN_EMAIL_SIDE_EFFECTS=1")
    def test_broken_promise_increases_reliability(self, l2, test_case):
        before = latest(l2, test_case)["factor_details"]["promise_reliability"]["points"]
        pd = (date.today() + timedelta(days=5)).isoformat()
        r = l2.req("POST", f"/cases/{test_case}/promises", json={"amount": 5000, "promised_date": pd})
        assert r.status_code == 200, r.text
        r = l2.req("PATCH", f"/promises/{r.json()['id']}", json={"status": "broken", "reason": "TEST"})
        assert r.status_code == 200, r.text
        after = latest(l2, test_case)["factor_details"]["promise_reliability"]
        assert after["points"] > before and "1 broken" in after["reason"]

    def test_recovered_cases_score_zero(self, l2):
        r = l2.req("GET", "/cases", params={"status": "recovered", "page_size": 5})
        items = r.json()["items"]
        if not items:
            pytest.skip("no recovered cases")
        for c in items[:3]:
            if float(c.get("outstanding") or 0) > 0:
                continue
            a = latest(l2, c["id"])
            assert a["risk_score"] == 0 and a["risk_category"] == "low"
            assert "Dues are fully recovered" in a["explanation"]


class TestRiskSettings:
    def test_validation_and_valid_save(self, l2):
        cur = l2.req("GET", "/settings/risk").json()
        cfg = cur["config"]
        try:
            bad = {**cfg, "weights": {**cfg["weights"], "dpd": cfg["weights"]["dpd"] + 5}}
            assert l2.req("PUT", "/settings/risk", json=bad).status_code == 422
            bad2 = {**cfg, "normalisation": {**cfg["normalisation"], "recency_decay": 1.5}}
            r = l2.req("PUT", "/settings/risk", json=bad2)
            assert r.status_code == 422 and "decay" in r.text.lower()
            ok = {**cfg, "weights": {**cfg["weights"], "dpd": cfg["weights"]["dpd"] - 5, "exposure": cfg["weights"]["exposure"] + 5}}
            assert l2.req("PUT", "/settings/risk", json=ok).status_code == 200
            assert l2.req("GET", "/settings/risk").json()["config"]["weights"]["exposure"] == cfg["weights"]["exposure"] + 5
        finally:
            d = cur["defaults"]
            r = l2.req("PUT", "/settings/risk", json={k: d[k] for k in ("weights", "thresholds", "normalisation", "llm")})
            assert r.status_code == 200
