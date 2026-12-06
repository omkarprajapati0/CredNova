# Retest of review fixes: atomic reject (concurrent rejects -> 1 audit/notify), POST /users/{id}/restore (L2 only),
# PATCH /users/{id}/role from pending/declined sends "You're approved". Run with -n 0.
import os, sys, uuid
from concurrent.futures import ThreadPoolExecutor
import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_reject_signups import Client, mongo, STAFF, bapi, _signup_ids  # noqa: E402

TAG = uuid.uuid4().hex[:6]


@pytest.fixture(scope="module")
def l2():
    return Client(STAFF["l2"])


@pytest.fixture(scope="module")
def l1():
    return Client(STAFF["l1"])


@pytest.fixture(scope="module")
def tu():
    want = {"a": "agent", "b": "agent", "c": "manager", "d": "agent"}
    made = {}
    for k, portal in want.items():
        email = f"test_rst{k}{TAG}+clerk_test@example.com"
        u = bapi("POST", "/users", {"email_address": [email], "password": "RecoverIQ-Demo-2026!", "first_name": "TEST_rst" + k,
                                     "last_name": "User", "skip_password_checks": True})
        c = Client(u["id"])
        assert c.get("/me").json()["role"] == "pending"
        assert c.post("/me/access-request", json={"portal": portal}).status_code == 200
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


def _count(coll, q):
    return mongo(lambda db: db[coll].count_documents(q))


class TestAtomicReject:
    def test_concurrent_rejects_single_effect(self, l1, l2, tu):
        uid = tu["a"]["uid"]
        clients = [l1, l2, l1, l2, l1, l2]
        with ThreadPoolExecutor(6) as ex:
            codes = list(ex.map(lambda c: c.post(f"/signups/{uid}/reject", json={"reason": "TEST_race"}).status_code, clients))
        print("codes", codes)
        assert codes.count(200) == 1 and codes.count(404) == 5, codes
        assert _count("audit_logs", {"action": "user.reject_signup", "entity_id": uid}) == 1
        assert _count("notifications", {"user_id": uid, "title": "Access request declined"}) == 1

    def test_reject_after_approve_404_no_side_effects(self, l2, tu):
        uid = tu["d"]["uid"]
        assert l2.patch(f"/users/{uid}/role", json={"role": "agent"}).status_code == 200
        r = l2.post(f"/signups/{uid}/reject", json={"reason": "x"})
        assert r.status_code == 404
        assert _count("audit_logs", {"action": "user.reject_signup", "entity_id": uid}) == 0
        assert _count("notifications", {"user_id": uid, "title": "Access request declined"}) == 0
        doc = mongo(lambda db: db.users.find_one({"user_id": uid}, {"_id": 0}))
        assert doc["role"] == "agent" and "rejected" not in doc

    def test_reject_unknown_404(self, l2):
        assert l2.post("/signups/user_doesnotexist/reject", json={}).status_code == 404


class TestRestore:
    def test_l1_forbidden(self, l1, tu):
        r = l1.post(f"/users/{tu['a']['uid']}/restore")
        assert r.status_code == 403
        doc = mongo(lambda db: db.users.find_one({"user_id": tu["a"]["uid"]}, {"_id": 0}))
        assert doc["rejected"] is True

    def test_restore_not_declined_404(self, l2, tu):
        assert l2.post(f"/users/{tu['b']['uid']}/restore").status_code == 404  # pending, not declined
        assert l2.post(f"/users/{tu['d']['uid']}/restore").status_code == 404  # agent
        assert l2.post("/users/user_doesnotexist/restore").status_code == 404

    def test_l2_restore(self, l2, tu):
        uid = tu["a"]["uid"]
        assert uid not in _signup_ids(l2)
        r = l2.post(f"/users/{uid}/restore")
        assert r.status_code == 200 and r.json() == {"user_id": uid, "rejected": False}
        doc = mongo(lambda db: db.users.find_one({"user_id": uid}, {"_id": 0}))
        for f in ("rejected", "rejected_at", "rejected_by", "rejected_by_name", "reject_reason"):
            assert f not in doc, f
        assert doc["role"] == "pending" and doc["requested_role"] == "agent"
        assert uid in _signup_ids(l2)
        assert _count("audit_logs", {"action": "user.restore_signup", "entity_id": uid}) == 1
        me = tu["a"]["client"].get("/me").json()
        assert me["role"] == "pending" and not me.get("rejected")
        row = next(u for u in l2.get("/users").json()["users"] if u["user_id"] == uid)
        assert not row.get("rejected")

    def test_restore_twice_404(self, l2, tu):
        assert l2.post(f"/users/{tu['a']['uid']}/restore").status_code == 404

    def test_restored_can_be_rejected_again(self, l1, tu):
        assert l1.post(f"/signups/{tu['a']['uid']}/reject", json={"reason": "again"}).status_code == 200


class TestSetRoleNotify:
    def test_pending_to_agent_notifies(self, tu):
        uid = tu["d"]["uid"]  # promoted pending->agent in TestAtomicReject
        n = mongo(lambda db: db.notifications.find_one({"user_id": uid, "title": "You're approved"}, {"_id": 0}))
        assert n is not None and "Field Agent" in n["message"]

    def test_declined_to_manager_notifies(self, l2, tu):
        uid = tu["a"]["uid"]  # declined again above
        before = _count("notifications", {"user_id": uid, "title": "You're approved"})
        assert l2.patch(f"/users/{uid}/role", json={"role": "manager_l1"}).status_code == 200
        assert _count("notifications", {"user_id": uid, "title": "You're approved"}) == before + 1
        n = mongo(lambda db: db.notifications.find_one({"user_id": uid, "title": "You're approved"}, {"_id": 0}))
        assert "Manager · Level 1" in n["message"]

    def test_real_role_change_no_notify(self, l2, tu):
        uid = tu["d"]["uid"]
        before = _count("notifications", {"user_id": uid, "title": "You're approved"})
        assert l2.patch(f"/users/{uid}/role", json={"role": "manager_l1"}).status_code == 200
        assert _count("notifications", {"user_id": uid, "title": "You're approved"}) == before

    def test_pending_to_pending_no_notify(self, l2, tu):
        uid = tu["b"]["uid"]
        assert l2.patch(f"/users/{uid}/role", json={"role": "pending"}).status_code == 200
        assert _count("notifications", {"user_id": uid, "title": "You're approved"}) == 0

    def test_l1_cannot_set_role(self, l1, tu):
        assert l1.patch(f"/users/{tu['b']['uid']}/role", json={"role": "agent"}).status_code == 403
