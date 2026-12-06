# UI helper (iteration 8): python sec_ui_setup.py setup | clean <case_id>  -- creates/deletes one TEST case via the API as L2.
import os, sys, uuid
sys.path.insert(0, os.path.dirname(__file__))
from test_security_hardening import Client, L2  # noqa: E402

c = Client(L2)
if sys.argv[1] == "setup":
    t = uuid.uuid4().hex[:6]
    r = c.req("POST", "/cases", json={"customer_code": f"TSTUI{t}", "customer_name": "TEST Uisec", "loan_number": f"TSTUI{t}".upper(), "outstanding": "40000",
                                      "emi_due_date": "2026-11-01", "dpd": "35", "phone": "9123456789", "email": f"test.ui{t}@example.com",
                                      "pin_code": "400050", "payment_history": "P,M,P"})
    d = r.json()
    print(r.status_code, d.get("id"), d.get("case_number"))
elif sys.argv[1] == "revoke":  # L2 signs one session out (only use on sessions the test itself created)
    print(c.req("POST", f"/security/sessions/{sys.argv[2]}/revoke", json={"reason": "TEST ui revoke"}).text)
elif sys.argv[1] == "refund":  # refund every successful payment of the TEST case so it can be deleted
    d = c.req("GET", f"/cases/{sys.argv[2]}").json()
    for p in d["payments"]:
        if p["status"] == "successful":
            print(c.req("POST", f"/payments/{p['id']}/refund", json={"reason": "TEST cleanup"}).status_code)
else:
    print(c.req("DELETE", f"/cases/{sys.argv[2]}").status_code)
