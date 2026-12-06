# Security hardening regression (iteration 8): PII masking, case-detail scoping + pii_view audit, CSRF cookie guard,
# session controls (list/revoke/revoke-all/revoke-others, role rules, 401 after revoke), rate limits (429 + Retry-After),
# upload/input checks on /imports/validate, masked-email edit guard, csv_safe, oversized body 413.
# Auth via Clerk Backend API sessions (dev instance). Run with: python -m pytest tests/test_security_hardening.py -n 0
import os, sys, uuid, re, asyncio, time
import pytest, requests
from urllib.parse import urlparse
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, "/app/backend")
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
from clerk_test_users import bapi  # noqa: E402

ROOT = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
BASE_URL = ROOT + "/api"
HOST = urlparse(ROOT).netloc
L2 = "user_3N6D6Vzz9jj3VFAQsKvudWM538i"
L1 = "user_3N6BFRyJUAiTuO1RPkdMy16Zlqy"
AGENT = "user_3N6BFWIb8OPykcYActhy3w7lpt0"
TAG = uuid.uuid4().hex[:6]
MASKED_PHONE = re.compile(r"^\d{2}X+\d{2}$")
MASKED_EMAIL = re.compile(r"^.\*{2,}@.+$")


class Client:
    def __init__(self, uid, sid=None):
        self.uid = uid
        self.sid = sid or bapi("POST", "/sessions", {"user_id": uid})["id"]

    def token(self):
        return bapi("POST", f"/sessions/{self.sid}/tokens", {})["jwt"]

    def req(self, m, p, headers=None, **kw):
        h = {"Authorization": "Bearer " + self.token(), **(headers or {})}
        return requests.request(m, BASE_URL + p, headers=h, timeout=120, **kw)


@pytest.fixture(scope="module")
def l2():
    return Client(L2)


@pytest.fixture(scope="module")
def l1():
    return Client(L1)


@pytest.fixture(scope="module")
def agent():
    return Client(AGENT)


@pytest.fixture(scope="module")
def test_case(l2):
    """One TEST case created via POST /cases and deleted afterwards."""
    body = {"customer_code": f"TST{TAG}", "customer_name": "TEST Security", "loan_number": f"TSTLN{TAG}".upper(), "outstanding": "50000",
            "emi_due_date": "2026-11-01", "dpd": "40", "phone": "9876543210", "email": f"test.sec{TAG}@example.com", "pin_code": "400050",
            "payment_history": "P,M,P"}
    r = l2.req("POST", "/cases", json=body)
    assert r.status_code == 200, r.text
    c = r.json()
    cid = c.get("id") or c.get("case", {}).get("id")
    yield {"id": cid, **body}
    l2.req("DELETE", f"/cases/{cid}")


# ---------- PII masking ----------
class TestPiiMasking:
    def test_cases_list_masked(self, l2):
        r = l2.req("GET", "/cases?page_size=20")
        assert r.status_code == 200
        items = r.json()["items"]
        assert items
        for c in items:
            assert c["pii_masked"] is True
            assert MASKED_PHONE.match(c["phone"]), c["phone"]
            assert MASKED_EMAIL.match(c["email"]), c["email"]

    def test_manager_dashboard_masked(self, l2):
        d = l2.req("GET", "/dashboard/manager").json()
        rows = [c for k in ("recent_cases",) for c in d.get(k, [])]
        for k, v in d.items():
            if isinstance(v, dict):
                for kk in ("top_high", "opportunities", "top_high_risk"):
                    rows += v.get(kk, []) if isinstance(v.get(kk), list) else []
        assert rows
        for c in rows:
            if "phone" in c:
                assert MASKED_PHONE.match(c["phone"]) and c["pii_masked"]

    def test_agent_dashboard_masked(self, agent):
        d = agent.req("GET", "/dashboard/agent").json()
        for c in d["cases"]:
            assert MASKED_PHONE.match(c["phone"]) and MASKED_EMAIL.match(c["email"])

    def test_recommendations_and_case_options_masked(self, l2, test_case):
        recs = l2.req("GET", "/allocation/recommendations").json()
        for r in recs:
            assert r["case"]["pii_masked"] and MASKED_PHONE.match(r["case"]["phone"])
        o = l2.req("GET", f"/allocation/case-options/{test_case['id']}").json()
        assert o["case"]["phone"] == "98XXXXXX10" and o["case"]["email"].startswith("t****")

    def test_case_detail_full_for_manager_and_audit(self, l2, test_case):
        r = l2.req("GET", f"/cases/{test_case['id']}")
        assert r.status_code == 200
        c = r.json()["case"]
        assert c["phone"] == "9876543210" and c["email"] == test_case["email"]
        assert "pii_masked" not in c
        logs = l2.req("GET", "/audit-logs?action=case.pii_view").json()
        items = logs.get("items", logs) if isinstance(logs, dict) else logs
        assert any(x.get("entity_id") == test_case["id"] and x["action"] == "case.pii_view" for x in items)

    def test_agent_other_case_404_and_own_full(self, agent, test_case):
        assert agent.req("GET", f"/cases/{test_case['id']}").status_code == 404
        own = agent.req("GET", "/cases?page_size=1").json()["items"]
        if own:
            d = agent.req("GET", f"/cases/{own[0]['id']}").json()["case"]
            assert "X" not in d["phone"] and "*" not in d["email"]

    def test_edit_masked_email_rejected_and_full_edit_ok(self, l2, test_case):
        base = {"customer_name": "TEST Security", "phone": "9876543210", "pin_code": "400050", "dpd": 41, "emi_due_date": "2026-11-01"}
        r = l2.req("PUT", f"/cases/{test_case['id']}", json={**base, "email": "t****@example.com"})
        assert r.status_code == 422
        r = l2.req("PUT", f"/cases/{test_case['id']}", json={**base, "email": test_case["email"]})
        assert r.status_code == 200, r.text
        assert l2.req("GET", f"/cases/{test_case['id']}").json()["case"]["dpd"] == 41


# ---------- CSRF cookie guard + CORS ----------
class TestCsrf:
    def test_cookie_post_without_origin_blocked(self, l2):
        r = requests.post(BASE_URL + "/notifications/read", cookies={"__session": l2.token()}, json={}, timeout=30)
        assert r.status_code == 403 and "Cross-site" in r.json()["detail"]

    def test_cookie_post_evil_origin_blocked(self, l2):
        r = requests.post(BASE_URL + "/notifications/read", cookies={"__session": l2.token()}, json={},
                          headers={"Origin": "https://evil.example.com"}, timeout=30)
        assert r.status_code == 403

    def test_cookie_post_same_origin_ok_and_get_ok(self, l2):
        r = requests.post(BASE_URL + "/notifications/read", cookies={"__session": l2.token()}, json={}, headers={"Origin": ROOT}, timeout=30)
        assert r.status_code == 200, r.text
        assert requests.get(BASE_URL + "/me", cookies={"__session": l2.token()}, timeout=30).status_code == 200

    def test_cors_no_credentials(self):
        r = requests.options(BASE_URL + "/me", headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"}, timeout=30)
        assert r.headers.get("access-control-allow-credentials") != "true"


# ---------- sessions ----------
@pytest.fixture(scope="module")
def test_user():
    email = f"test.sess{TAG}+clerk_test@example.com"
    uid = bapi("POST", "/users", {"email_address": [email], "password": "RecoverIQ-Demo-2026!", "first_name": "TEST", "last_name": "Sess",
                                  "skip_password_checks": True})["id"]
    yield uid
    try:
        bapi("DELETE", f"/users/{uid}")
    except Exception:
        pass
    from motor.motor_asyncio import AsyncIOMotorClient

    async def clean():
        db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
        await db.users.delete_one({"user_id": uid})
        await db.agents.delete_many({"user_id": uid})
        await db.notifications.delete_many({"$or": [{"user_id": uid}, {"message": {"$regex": re.escape(email)}}]})
        await db.user_sessions.delete_many({"user_id": uid})
    asyncio.run(clean())


class TestSessions:
    def test_agent_cannot_list_all_sessions(self, agent):
        assert agent.req("GET", "/security/sessions").status_code == 403
        mine = agent.req("GET", "/me/sessions")
        assert mine.status_code == 200 and any(s["current"] and s["sid"] == agent.sid for s in mine.json())

    def test_agent_cannot_revoke_others(self, agent, l2):
        l2.req("GET", "/me")
        assert agent.req("POST", f"/security/sessions/{l2.sid}/revoke", json={}).status_code == 403

    def test_l1_cannot_revoke_manager_session(self, l1, l2):
        r = l1.req("POST", f"/security/sessions/{l2.sid}/revoke", json={})
        assert r.status_code == 403

    def test_full_revoke_flow(self, test_user, l1, l2):
        a, b, c = Client(test_user), Client(test_user), Client(test_user)
        for x in (a, b, c):
            assert x.req("GET", "/me").status_code == 200
        sessions = l1.req("GET", "/security/sessions").json()
        assert {a.sid, b.sid, c.sid} <= {s["sid"] for s in sessions}
        # L1 may revoke a pending user's session; that browser's next call is 401
        tok_a = a.token()
        r = l1.req("POST", f"/security/sessions/{a.sid}/revoke", json={"reason": "TEST"})
        assert r.status_code == 200 and r.json()["changed"] is True
        r = requests.get(BASE_URL + "/me", headers={"Authorization": "Bearer " + tok_a}, timeout=30)
        assert r.status_code == 401 and "signed out" in r.json()["detail"]
        # revoke-others from b -> c revoked, b still OK
        tok_c = c.token()
        r = b.req("POST", "/me/sessions/revoke-others", json={})
        assert r.status_code == 200 and r.json()["revoked"] >= 1
        r = requests.get(BASE_URL + "/me", headers={"Authorization": "Bearer " + tok_c}, timeout=30)
        assert r.status_code == 401 and "signed out" in r.json()["detail"]
        assert b.req("GET", "/me").status_code == 200
        ended = l1.req("GET", "/security/sessions?include_ended=true").json()
        assert any(s["sid"] == a.sid and s["revoked"] for s in ended)

    def test_revoke_all_excludes_current_for_self(self, test_user, l2):
        assert l2.req("POST", f"/signups/{test_user}/approve-manager").status_code == 200
        me, other = Client(test_user), Client(test_user)
        me.req("GET", "/me"); other.req("GET", "/me")
        tok_other = other.token()
        r = me.req("POST", f"/security/users/{test_user}/revoke-all", json={"reason": "TEST"})
        assert r.status_code == 200 and r.json()["revoked"] >= 1
        assert me.req("GET", "/me").status_code == 200
        assert requests.get(BASE_URL + "/me", headers={"Authorization": "Bearer " + tok_other}, timeout=30).status_code == 401

    def test_l1_cannot_revoke_all_for_manager(self, l1):
        assert l1.req("POST", f"/security/users/{L2}/revoke-all", json={}).status_code == 403


# ---------- uploads ----------
HDR = "Customer ID,Customer Name,Loan Number,Outstanding Amount,EMI Due Date,DPD,Phone Number,Email,PIN Code,Previous Payment History\n"


def up(cl, name, content, ctype="text/csv"):
    return cl.req("POST", "/imports/validate", files={"file": (name, content, ctype)})


class TestUploads:
    def test_bad_names_and_types(self, l1):
        assert up(l1, "cases.xlsx", HDR.encode()).status_code == 422
        assert up(l1, "../../etc.csv", HDR.encode()).status_code == 422
        assert up(l1, "cases.csv", HDR.encode(), "image/png").status_code == 415
        assert up(l1, "cases.csv", b"PK\x03\x04" + HDR.encode()).status_code == 415
        assert up(l1, "cases.csv", HDR.encode() + b"\x00\x01").status_code == 415

    def test_too_large(self, l1):
        assert up(l1, "big.csv", HDR.encode() + b"a" * (2 * 1024 * 1024 + 10)).status_code == 413

    def test_row_checks(self, l1):
        rows = (f'TF1{TAG},TEST Formula,TSTF1{TAG},1000,2026-11-01,10,9876543210,a@b.com,400050,"=HYPERLINK(""x"")"\n'
                f"TF2{TAG},+cmd,TSTF2{TAG},1000,2026-11-01,10,9876543210,a@b.com,400050,P\n"
                f"TF3{TAG},TEST At,TSTF3{TAG},1000,2026-11-01,10,9876543210,@SUM(1),400050,P\n"
                f"bad id!{TAG},TEST Badid,TSTF4{TAG},1000,2026-11-01,10,9876543210,a@b.com,400050,P\n"
                f"TF5{TAG},TEST Hist,TSTF5{TAG},1000,2026-11-01,10,9876543210,a@b.com,400050,P;1;2\n"
                f"TF6{TAG},TEST Valid,TSTF6{TAG},1000,2026-11-01,10,9876543210,a@b.com,400050,P,M,P\n")
        r = up(l1, "TEST checks.csv", (HDR + rows).encode())
        assert r.status_code == 200, r.text
        res = r.json()["rows"]
        for i in range(3):
            assert res[i]["status"] == "error" and any("spreadsheet formula" in e for e in res[i]["errors"]), res[i]
        assert any("Customer ID may only" in e for e in res[3]["errors"])
        assert any("Payment History" in e for e in res[4]["errors"])
        assert res[5]["status"] == "valid", res[5]


# ---------- body size / csv_safe ----------
class TestMisc:
    def test_oversized_body_413(self, l2):
        r = requests.post(BASE_URL + "/notifications/read", data=b"x" * (5 * 1024 * 1024 + 100),
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + l2.token()}, timeout=60)
        assert r.status_code == 413

    def test_csv_safe_unit(self):
        from security import csv_safe, mask_phone, mask_email
        assert csv_safe("=1+1") == "'=1+1" and csv_safe("+cmd") == "'+cmd" and csv_safe("@SUM") == "'@SUM" and csv_safe("-x") == "'-x"
        assert csv_safe("-12.5") == "-12.5" and csv_safe("ok") == "ok" and csv_safe(5) == 5
        assert mask_phone("9812345621") == "98XXXXXX21" and mask_email("abc@x.com") == "a**@x.com"

    def test_export_csv_ok(self, l2):
        r = l2.req("GET", "/reports/cases.csv")
        assert r.status_code == 200 and r.text.startswith("case_number")
        for line in r.text.splitlines()[1:]:
            for cell in line.split(","):
                assert not cell[:1] in ("=", "+", "@")


# ---------- rate limits (run last) ----------
class TestZRateLimits:
    def test_ai_rerun_7th_is_429(self, l2, test_case):
        codes = [l2.req("POST", f"/cases/{test_case['id']}/analyse").status_code for _ in range(7)]
        assert codes[:6] == [200] * 6, codes
        r = l2.req("POST", f"/cases/{test_case['id']}/analyse")
        assert codes[6] == 429 and r.status_code == 429 and int(r.headers["Retry-After"]) > 0
        assert "Too many requests" in r.json()["detail"]

    def test_public_pay_ip_limit(self):
        codes = [requests.get(BASE_URL + f"/public/pay/nonexistent{TAG}", timeout=30).status_code for _ in range(31)]
        assert codes[-1] == 429 and set(codes[:30]) == {404}, codes
