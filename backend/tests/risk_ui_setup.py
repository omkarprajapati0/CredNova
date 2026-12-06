# Helper for UI tests: `setup` creates a TEST case (L2) and prints id; `calls <id> N` logs N not_answered calls; `clean <id>` deletes it.
import sys, uuid
from test_risk_model_v2 import Client, L2

c = Client(L2)
cmd = sys.argv[1]
if cmd == "setup":
    tag = uuid.uuid4().hex[:6].upper()
    r = c.req("POST", "/cases", json={"customer_code": f"TESTC{tag}", "customer_name": "TEST Riskui", "loan_number": f"TESTLN{tag}",
                                     "outstanding": "90000", "emi_due_date": "2026-11-15", "dpd": "70", "phone": "9876500012",
                                     "email": f"test.riskui.{tag.lower()}@example.com", "pin_code": "400050", "payment_history": "P,P,M,M,M,M"})
    print(r.status_code, r.json().get("id"), r.json().get("case_number"))
elif cmd == "calls":
    for _ in range(int(sys.argv[3])):
        print(c.req("POST", f"/cases/{sys.argv[2]}/calls", json={"outcome": "not_answered"}).status_code)
elif cmd == "clean":
    print(c.req("DELETE", f"/cases/{sys.argv[2]}").status_code)
