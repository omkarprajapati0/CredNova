"""Dev helper: create demo Clerk users (preview/dev instance only) and give them roles. Usage: python scripts_demo_users.py"""
import os
import json
import asyncio
import urllib.request
import urllib.error
from dotenv import load_dotenv

load_dotenv("/app/backend/.env")
from core import db, now_iso  # noqa: E402
from seed import link_demo_agent  # noqa: E402

SK = os.environ["CLERK_SECRET_KEY"]
DEMO = [("admin+clerk_test@example.com", "CredNova", "Admin", "manager_l2", None),
        ("manager+clerk_test@example.com", "CredNova", "Manager", "manager_l1", None),
        ("agent+clerk_test@example.com", "Amit", "Verma", "agent", "amit")]
PASSWORD = "CredNova@2026"


def bapi(method, path, body=None):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


async def main():
    if not SK.startswith("sk_test_"):
        raise SystemExit("Demo users are only created on the development instance")
    for email, first, last, role, key in DEMO:
        found = bapi("GET", f"/users?email_address={urllib.request.quote(email)}")
        user = found[0] if found else bapi("POST", "/users", {"email_address": [email], "password": PASSWORD, "first_name": first,
                                                              "last_name": last, "skip_password_checks": True})
        if found:  # keep the shared password in sync for existing accounts
            bapi("PATCH", f"/users/{user['id']}", {"password": PASSWORD, "skip_password_checks": True})
        await db.users.update_one({"user_id": user["id"]}, {"$set": {"role": role, "env": "preview", "email": email, "name": f"{first} {last}"},
                                                            "$setOnInsert": {"notify_email": True, "notify_inapp": True, "phone": "", "created_at": now_iso()}}, upsert=True)
        if key:
            await link_demo_agent(user["id"], key)
        print(email, role, user["id"])


asyncio.run(main())
