# Helper: create/delete TEST_ Clerk users (dev instance only) for sign-up / approval flow tests.
# Usage: python clerk_test_users.py create <email> [<email>...] | delete <user_id> [...] | cleanup_db <user_id> [...]
import os, sys, json, asyncio, urllib.request
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
SK = os.environ["CLERK_SECRET_KEY"]
assert SK.startswith("sk_test_"), "dev instance only"


def bapi(method, path, body=None):
    req = urllib.request.Request("https://api.clerk.com/v1" + path, data=json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": "Bearer " + SK, "Content-Type": "application/json", "User-Agent": "emergent-test"})
    return json.load(urllib.request.urlopen(req))


async def cleanup_db(uids):
    from motor.motor_asyncio import AsyncIOMotorClient
    db = AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    for uid in uids:
        print(uid, (await db.users.delete_one({"user_id": uid})).deleted_count, (await db.agents.delete_many({"user_id": uid})).deleted_count,
              (await db.notifications.delete_many({"user_id": uid})).deleted_count)


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "create":
        for e in args:
            u = bapi("POST", "/users", {"email_address": [e], "password": "RecoverIQ-Demo-2026!", "first_name": "TEST_" + e.split("+")[0],
                                         "last_name": "User", "skip_password_checks": True})
            print(e, u["id"])
    elif cmd == "delete":
        for uid in args:
            print(bapi("DELETE", f"/users/{uid}"))
    elif cmd == "cleanup_db":
        asyncio.run(cleanup_db(args))
