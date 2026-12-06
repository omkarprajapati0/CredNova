# Helper for UI retest: `setup` makes a declined TEST user; `clean <uid>` removes it.
import os, sys, uuid
sys.path.insert(0, os.path.dirname(__file__))
from test_reject_signups import Client, mongo, STAFF, bapi  # noqa: E402

if sys.argv[1] == "setup":
    email = f"test_rstui{uuid.uuid4().hex[:5]}+clerk_test@example.com"
    u = bapi("POST", "/users", {"email_address": [email], "password": "RecoverIQ-Demo-2026!", "first_name": "TEST_rstui",
                                 "last_name": "User", "skip_password_checks": True})
    c = Client(u["id"]); c.get("/me"); c.post("/me/access-request", json={"portal": "agent"})
    print(Client(STAFF["l1"]).post(f"/signups/{u['id']}/reject", json={"reason": "TEST_ui"}).status_code)
    print(u["id"], email)
else:
    uid = sys.argv[2]
    async def clean(db):
        u = await db.users.find_one({"user_id": uid}, {"_id": 0, "email": 1})
        await db.users.delete_one({"user_id": uid}); await db.agents.delete_many({"user_id": uid})
        await db.notifications.delete_many({"user_id": uid})
        if u:
            await db.notifications.delete_many({"message": {"$regex": u["email"].replace("+", "\\+")}})
    mongo(clean); bapi("DELETE", f"/users/{uid}"); print("cleaned")
