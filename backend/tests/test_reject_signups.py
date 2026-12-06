# Reject sign-ups: POST /signups/{id}/reject, permissions (L1 vs L2), declined state on /me, access-request no re-notify,
# approve-* 404 on declined, /signups exclusion, set_role clears declined, approve-agent/manager regression.
# Auth: creates TEST_ Clerk users (dev instance) + mints session tokens via the Clerk Backend API. Run with -n 0.
import os, sys, uuid, asyncio
import pytest, requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
load_dotenv("/app/frontend/.env")
load_dotenv("/app/backend/.env")
from clerk_test_users import bapi  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/") + "/api"
STAFF = {"l2": "user_3N6D6Vzz9jj3VFAQsKvudWM538i", "l1": "user_3N6BFRyJUAiTuO1RPkdMy16Zlqy"}
TAG = uuid.uuid4().hex[:6]
_sessions = {}


def mongo(coro_fn):
    async def run():
        cli = AsyncIOMotorClient(os.environ["MONGO_URL"])
        try:
            return await coro_fn(cli[os.environ["DB_NAME"]])
        finally:
            cli.close()
    return asyncio.run(run())


class Client:
    def __init__(self, uid):
        self.uid = uid
        if uid not in _sessions:
            _sessions[uid] = bapi("POST", "/sessions", {"user_id": uid})["id"]

    def _h(self):
        return {"Authorization": "Bearer " + bapi("POST", f"/sessions/{_sessions[self.uid]}/tokens", {})["jwt"]}

    def get(self, p, **kw):
        return requests.get(BASE_URL + p, headers=self._h(), timeout=60, **kw)

    def post(self, p, **kw):
        return requests.post(BASE_URL + p, headers=self._h(), timeout=60, **kw)

    def patch(self, p, **kw):
        return requests.patch(BASE_URL + p, headers=self._h(), timeout=60, **kw)


@pytest.fixture(scope="module")
def l2():
    return Client(STAFF["l2"])


@pytest.fixture(scope="module")
def l1():
    return Client(STAFF["l1"])


@pytest.fixture(scope="module")
def testers():
    """5 TEST Clerk users: a/c/e want agent, b/d want manager. Signed in once so they become pending."""
    want = {"a": "agent", "b": "manager", "c": "agent", "d": "manager", "e": "agent"}
    made = {}
    for k, portal in want.items():
        email = f"test_rej{k}{TAG}+clerk_test@example.com"
        u = bapi("POST", "/users", {"email_address": [email], "password": "RecoverIQ-Demo-2026!", "first_name": "TEST_rej" + k,
                                     "last_name": "User", "skip_password_checks": True})
        c = Client(u["id"])
        me = c.get("/me")
        assert me.status_code == 200, me.text
        assert me.json()["role"] == "pending"
        r = c.post("/me/access-request", json={"portal": portal})
        assert r.status_code == 200 and r.json()["requested_role"] == portal
        made[k] = {"uid": u["id"], "email": email, "client": c}
    yield made
    uids = [v["uid"] for v in made.values()]
    emails = [v["email"] for v in made.values()]

    async def clean(db):
        for uid in uids:
            await db.users.delete_one({"user_id": uid})
            await db.agents.delete_many({"user_id": uid})
            await db.notifications.delete_many({"user_id": uid})
        for e in emails:
            await db.notifications.delete_many({"message": {"$regex": e.replace("+", "\\+")}})
    mongo(clean)
    for uid in uids:
        try:
            bapi("DELETE", f"/users/{uid}")
        except Exception as ex:  # noqa: BLE001
            print("clerk delete failed", uid, ex)


def _signup_ids(c):
    r = c.get("/signups")
    assert r.status_code == 200
    return {u["user_id"] for u in r.json()}


class TestReject:
    def test_pending_listed(self, l2, testers):
        ids = _signup_ids(l2)
        for v in testers.values():
            assert v["uid"] in ids

    def test_l1_cannot_reject_manager_request(self, l1, testers):
        r = l1.post(f"/signups/{testers['b']['uid']}/reject", json={"reason": "x"})
        assert r.status_code == 403, r.text
        doc = mongo(lambda db: db.users.find_one({"user_id": testers["b"]["uid"]}, {"_id": 0}))
        assert not doc.get("rejected")

    def test_l1_rejects_agent_request(self, l1, testers):
        uid = testers["a"]["uid"]
        r = l1.post(f"/signups/{uid}/reject", json={"reason": "  TEST_ Not part of our team  "})
        assert r.status_code == 200, r.text
        assert r.json() == {"user_id": uid, "rejected": True}
        doc = mongo(lambda db: db.users.find_one({"user_id": uid}, {"_id": 0}))
        assert doc["rejected"] is True and doc["reject_reason"] == "TEST_ Not part of our team"
        assert doc["role"] == "pending" and doc["rejected_by"] == STAFF["l1"] and doc.get("rejected_at")
        aud = mongo(lambda db: db.audit_logs.find_one({"action": "user.reject_signup", "entity_id": uid}, {"_id": 0}))
        assert aud is not None and aud["details"]["reason"] == "TEST_ Not part of our team"
        n = mongo(lambda db: db.notifications.find_one({"user_id": uid, "title": "Access request declined"}, {"_id": 0}))
        assert n is not None and "Not part of our team" in n["message"]

    def test_declined_excluded_and_second_reject_404(self, l1, l2, testers):
        uid = testers["a"]["uid"]
        assert uid not in _signup_ids(l2)
        assert l1.post(f"/signups/{uid}/reject", json={}).status_code == 404
        assert l2.post(f"/signups/{uid}/reject", json={}).status_code == 404

    def test_approve_on_declined_404(self, l2, testers):
        uid = testers["a"]["uid"]
        assert l2.post(f"/signups/{uid}/approve-agent", json={"pin_codes": ["400050"], "city": "Mumbai"}).status_code == 404
        assert l2.post(f"/signups/{uid}/approve-manager").status_code == 404
        doc = mongo(lambda db: db.users.find_one({"user_id": uid}, {"_id": 0}))
        assert doc["role"] == "pending" and doc["rejected"] is True

    def test_declined_me_and_no_app_access(self, testers):
        c = testers["a"]["client"]
        me = c.get("/me").json()
        assert me["role"] == "pending" and me["rejected"] is True and me["reject_reason"] == "TEST_ Not part of our team"
        assert c.get("/cases").status_code == 403
        assert c.get("/signups").status_code == 403

    def test_access_request_no_renotify(self, testers):
        c = testers["a"]["client"]
        before = mongo(lambda db: db.notifications.count_documents({"message": {"$regex": testers["a"]["email"].replace("+", "\\+")}}))
        r = c.post("/me/access-request", json={"portal": "manager"})
        assert r.status_code == 200
        doc = mongo(lambda db: db.users.find_one({"user_id": testers["a"]["uid"]}, {"_id": 0}))
        assert doc["requested_role"] == "agent"
        after = mongo(lambda db: db.notifications.count_documents({"message": {"$regex": testers["a"]["email"].replace("+", "\\+")}}))
        assert after == before

    def test_l2_rejects_manager_request_no_reason(self, l2, testers):
        uid = testers["b"]["uid"]
        r = l2.post(f"/signups/{uid}/reject", json={})
        assert r.status_code == 200
        doc = mongo(lambda db: db.users.find_one({"user_id": uid}, {"_id": 0}))
        assert doc["rejected"] is True and doc["reject_reason"] == ""
        assert uid not in _signup_ids(l2)

    def test_reason_too_long_422(self, l2, testers):
        r = l2.post(f"/signups/{testers['e']['uid']}/reject", json={"reason": "x" * 301})
        assert r.status_code == 422

    def test_agent_cannot_reject(self, testers):
        r = testers["e"]["client"].post(f"/signups/{testers['c']['uid']}/reject", json={})
        assert r.status_code == 403

    def test_set_role_clears_declined(self, l2, testers):
        uid = testers["a"]["uid"]
        users = l2.get("/users").json()["users"]
        row = next(u for u in users if u["user_id"] == uid)
        assert row.get("rejected") is True
        r = l2.patch(f"/users/{uid}/role", json={"role": "agent"})
        assert r.status_code == 200
        doc = mongo(lambda db: db.users.find_one({"user_id": uid}, {"_id": 0}))
        assert doc["role"] == "agent" and "rejected" not in doc and "reject_reason" not in doc
        me = testers["a"]["client"].get("/me").json()
        assert me["role"] == "agent" and not me.get("rejected")
        assert testers["a"]["client"].get("/cases").status_code == 200


class TestApproveRegression:
    def test_approve_agent(self, l1, testers):
        uid = testers["c"]["uid"]
        r = l1.post(f"/signups/{uid}/approve-agent", json={"pin_codes": ["400050"], "city": "TEST_Mumbai", "capacity": 10})
        assert r.status_code == 200 and r.json()["role"] == "agent"
        ag = mongo(lambda db: db.agents.find_one({"user_id": uid}, {"_id": 0}))
        assert ag and ag["pin_codes"] == ["400050"]
        assert l1.post(f"/signups/{uid}/reject", json={}).status_code == 404

    def test_l1_cannot_approve_manager(self, l1, testers):
        assert l1.post(f"/signups/{testers['d']['uid']}/approve-manager").status_code == 403

    def test_approve_manager(self, l2, testers):
        uid = testers["d"]["uid"]
        r = l2.post(f"/signups/{uid}/approve-manager")
        assert r.status_code == 200 and r.json()["role"] == "manager_l1"
        assert testers["d"]["client"].get("/me").json()["role"] == "manager_l1"
