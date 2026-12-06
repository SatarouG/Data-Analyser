"""End-to-end API tests (run against a live server): python3 tests/api_test.py [base_url]"""
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
S = Path(__file__).resolve().parent.parent / "samples"
H = {"X-Requested-With": "DataAnalyser"}
ok_count = 0


def check(cond, msg):
    global ok_count
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    ok_count += 1
    print("  ok -", msg)


c = httpx.Client(base_url=BASE, headers=H, timeout=180)
anon = httpx.Client(base_url=BASE, headers=H, timeout=30)

print("Test 11: anonymous access blocked")
check(anon.get("/api/auth/me").status_code == 401, "me requires auth")
check(anon.get("/api/datasets").status_code == 401, "datasets require auth")
check(httpx.post(BASE + "/api/datasets", files={"file": ("a.csv", b"a\n1")}).status_code == 403, "CSRF header required")

print("Test 12: account creation & login")
email = f"user{uuid.uuid4().hex[:8]}@example.com"
pw = "Str0ng!Passw0rd"
check(c.post("/api/auth/signup", json={"full_name": "Test User", "email": "bad", "password": pw}).status_code == 422, "invalid email rejected")
check(c.post("/api/auth/signup", json={"full_name": "Test User", "email": email, "password": "weak"}).status_code == 422, "weak password rejected")
check(c.post("/api/auth/signup", json={"full_name": "Test User", "email": email, "password": pw}).status_code == 201, "signup")
check(c.post("/api/auth/signup", json={"full_name": "X", "email": email.upper(), "password": pw}).status_code == 409, "duplicate email rejected")
check(c.post("/api/auth/login", json={"email": email, "password": "Wrong!Pass1"}).status_code == 401, "wrong password rejected")
check(c.post("/api/auth/login", json={"email": "nobody@example.com", "password": pw}).status_code == 401, "unknown email rejected")
r = c.post("/api/auth/login", json={"email": email, "password": pw, "remember": True})
check(r.status_code == 200 and "da_session" in c.cookies, "login sets session cookie")
check("httponly" in r.headers.get("set-cookie", "").lower(), "cookie is HttpOnly")
check(c.get("/api/auth/me").json()["user"]["email"] == email, "me returns user")

print("Test 9/10: invalid & oversized files")
r = c.post("/api/datasets", files={"file": ("invalid.pdf", (S / "invalid.pdf").read_bytes())})
check(r.status_code == 415, f"unsupported type rejected: {r.json()['detail']}")
r = c.post("/api/datasets", files={"file": ("fake.xlsx", b"not really excel")})
check(r.status_code == 415, "mismatched content rejected")
big = S.parent / "tests" / "_big.csv"
with big.open("wb") as fh:
    fh.write(b"a,b\n" + b"1,2\n" * (101 * 1024 * 1024 // 4))
with big.open("rb") as fh:
    r = c.post("/api/datasets", files={"file": ("big.csv", fh)})
big.unlink()
check(r.status_code == 413, "file >100 MB rejected")


def run(fname):
    r = c.post("/api/datasets", files={"file": (fname, (S / fname).read_bytes())})
    check(r.status_code == 201, f"upload {fname}")
    ds = r.json()["dataset"]
    sheet = ds["sheets"][0]
    j = c.post(f"/api/datasets/{ds['id']}/analyze", json={"sheet": sheet}).json()
    while j["status"] not in ("done", "error"):
        time.sleep(0.5)
        j = c.get(f"/api/jobs/{j['id']}").json()
    check(j["status"] == "done", f"analysis {fname} ({j.get('error')})")
    a = c.get(f"/api/datasets/{ds['id']}/analysis", params={"sheet": sheet}).json()
    return ds, sheet, a


tests = [("Test 1 electrical", "electrical_pdu.csv"), ("Test 2 financial", "financial_statements.xlsx"), ("Test 3 HR", "hr_employees.xlsx"),
         ("Test 4 sales", "sales_orders.csv"), ("Test 5 numeric-only", "numeric_only.tsv"), ("Test 6 categorical-only", "categorical_only.json"),
         ("Single column", "single_column.csv")]
results = {}
for label, f in tests:
    print(label)
    ds, sheet, a = run(f)
    results[f] = (ds, sheet, a)
    print("     KPIs:", [f"{k['label']}={k['display']}" for k in a["kpis"]])

a = results["electrical_pdu.csv"][2]
check(any("Load" in k["label"] for k in a["kpis"]), "electrical KPIs include load")
check(a["trend"]["kind"] == "forecast" and a["trend"]["forecast"]["available"], "electrical forecast available")
a = results["financial_statements.xlsx"][2]
check(any("Margin" in k["label"] for k in a["kpis"]), "financial margin KPI derived")
check(len(results["financial_statements.xlsx"][0]["sheets"]) == 2, "multiple sheets detected")
a = results["hr_employees.xlsx"][2]
check(any("Attrition" in k["label"] for k in a["kpis"]) and any("Employees" in k["label"] for k in a["kpis"]), "HR KPIs")
check(a["trend"]["kind"] == "histogram", "Test 7: no time-series chart without dates")
a = results["sales_orders.csv"][2]
check(any("Sales" in k["label"] for k in a["kpis"]) and a["comparison"]["kind"] == "grouped", "sales KPIs + category comparison")
check(results["numeric_only.tsv"][2]["multi_trend"]["kind"] == "scatter", "numeric-only: scatter relationships")
check(results["categorical_only.json"][2]["trend"]["kind"] == "none" and results["categorical_only.json"][2]["distribution"]["kind"] == "donut", "categorical-only handled")

print("Test 14: AI assistant grounded answers")
ds, sheet, a = results["sales_orders.csv"]
r = c.post(f"/api/datasets/{ds['id']}/chat", json={"sheet": sheet, "message": "Which product generated the highest sales amount?"}).json()
print("     ", r["answer"][:160].replace("\n", " "))
check("Laptop" in r["answer"], "sales: top product answered from data")
ds, sheet, a = results["hr_employees.xlsx"]
r = c.post(f"/api/datasets/{ds['id']}/chat", json={"sheet": sheet, "message": "What is the average annual salary in Engineering?"}).json()
print("     ", r["answer"][:160])
check("Engineering" in r["answer"], "HR filtered stat")
r = c.post(f"/api/datasets/{ds['id']}/chat", json={"sheet": sheet, "message": "Is there a correlation between tenure and annual salary?"}).json()
print("     ", r["answer"][:160])
check("Pearson" in r["answer"], "correlation answered")
ds, sheet, a = results["electrical_pdu.csv"]
for q in ["Which PDU has the highest power?", "Forecast power", "What is the trend of temperature?", "Give me an executive summary", "Show anomalies"]:
    r = c.post(f"/api/datasets/{ds['id']}/chat", json={"sheet": sheet, "message": q}).json()
    print("     Q:", q, "->", r["answer"][:140].replace("\n", " "))
    check(len(r["answer"]) > 20, f"answered: {q}")

print("Date range filter")
j = c.post(f"/api/datasets/{ds['id']}/analyze", json={"sheet": sheet, "date_range": "30d"}).json()
while j["status"] not in ("done", "error"):
    time.sleep(0.5)
    j = c.get(f"/api/jobs/{j['id']}").json()
a30 = c.get(f"/api/datasets/{ds['id']}/analysis", params={"sheet": sheet, "date_range": "30d"}).json()
check(a30["dataset"]["rows"] < a["dataset"]["rows"] and a30["kpis"][0]["delta_label"] == "vs previous period", "30-day filter with previous-period deltas")

print("Exports")
for k in ["pdf", "xlsx", "csv", "anomalies", "statistics", "forecast"]:
    r = c.get(f"/api/datasets/{ds['id']}/export/{k}", params={"sheet": sheet})
    check(r.status_code == 200 and len(r.content) > 100, f"export {k} ({len(r.content):,} bytes)")

print("Forecast endpoint & ML & optimisation")
r = c.post(f"/api/datasets/{ds['id']}/forecast", json={"sheet": sheet, "metric": "Temperature (°C)", "horizon": 10}).json()
check(r["available"] and len(r["forecast"]) == 10, f"forecast temperature via {r.get('model')}")
ds, sheet, a = results["hr_employees.xlsx"]
j = c.post(f"/api/datasets/{ds['id']}/ml", json={"sheet": sheet, "target": "Attrition"}).json()
while j["status"] not in ("done", "error"):
    time.sleep(1)
    j = c.get(f"/api/jobs/{j['id']}").json()
check(j["status"] == "done" and j["result"]["available"], f"ML classification trained: {j['result'].get('model')} test={j['result'].get('test_metrics', {}).get('f1')}")
ds, sheet, a = results["financial_statements.xlsx"]
check(a["optimization"] and a["optimization"][0]["solution"]["status"] == "optimal", "optimisation suggestion solved")
r = c.post("/api/optimize", json={"sense": "max", "variables": [{"name": "x", "objective": 3, "upper": 4}, {"name": "y", "objective": 2, "integer": True}],
                                   "constraints": [{"name": "c1", "coeffs": [1, 1], "op": "<=", "rhs": 5}]}).json()
check(r["status"] == "optimal" and abs(r["objective_value"] - 14) < 1e-6, "custom MILP solved (obj=14)")

print("Isolation between users")
other = httpx.Client(base_url=BASE, headers=H, timeout=30)
e2 = f"other{uuid.uuid4().hex[:8]}@example.com"
other.post("/api/auth/signup", json={"full_name": "Other", "email": e2, "password": pw})
other.post("/api/auth/login", json={"email": e2, "password": pw})
check(other.get(f"/api/datasets/{ds['id']}/analysis", params={"sheet": sheet}).status_code == 404, "other user cannot read dataset")
check(other.get("/api/datasets").json()["datasets"] == [], "other user sees no datasets")

print("Password reset & Test 13 logout")
r = anon.post("/api/auth/forgot-password", json={"email": email}).json()
if "dev_reset_link" in r:
    tok = r["dev_reset_link"].split("token=")[1]
    check(anon.post("/api/auth/reset-password", json={"token": tok, "password": "N3w!Password"}).status_code == 200, "password reset")
    check(anon.post("/api/auth/reset-password", json={"token": tok, "password": "N3w!Password2"}).status_code == 400, "reset token single-use")
    check(c.get("/api/auth/me").status_code == 401, "old sessions revoked after reset")
    c.post("/api/auth/login", json={"email": email, "password": "N3w!Password"})
c.post("/api/auth/logout")
check(c.get("/api/auth/me").status_code == 401 and c.get("/api/datasets").status_code == 401, "logout blocks access")
print(f"\nALL {ok_count} CHECKS PASSED")
