"""Record real engine responses for the offline demo build.

Runs the bundled sample files through a live server (http://localhost:8000) and
saves every response the UI needs to frontend/src/demo/recorded.json.
Nothing is invented: the demo replays exactly what the Python engine returned.
"""
import json, pathlib, sys, time, uuid
import requests

BASE = "http://localhost:8000"
ROOT = pathlib.Path(__file__).resolve().parent.parent
SAMPLES = ["electrical_pdu.csv", "sales_orders.csv", "hr_employees.xlsx", "financial_statements.xlsx"]
RANGES = ["all", "7d", "30d", "90d", "365d"]
GENERIC_Q = ["Give me an executive summary", "Summarize this dataset", "What anomalies were found?",
             "What are the strongest correlations?", "What do you recommend?", "Explain the KPIs"]
H = {"X-Requested-With": "DataAnalyser"}

s = requests.Session(); s.headers.update(H)
email = f"demo-{uuid.uuid4().hex[:8]}@example.com"
pw = "Demo#Pass2026"
r = s.post(f"{BASE}/api/auth/signup", json={"full_name": "Demo User", "email": email, "password": pw})
r.raise_for_status()
s.post(f"{BASE}/api/auth/login", json={"email": email, "password": pw}).raise_for_status()

def wait(job):
    while job["status"] not in ("done", "error"):
        time.sleep(0.5); job = s.get(f"{BASE}/api/jobs/{job['id']}").json()
    return job

out = {"config": s.get(f"{BASE}/api/config").json(), "datasets": {}, "list": None}
for name in SAMPLES:
    with open(ROOT / "samples" / name, "rb") as f:
        ds = s.post(f"{BASE}/api/datasets", files={"file": (name, f)}).json()
    ds = ds.get("dataset", ds)
    did = ds["id"]
    rec = {"meta": ds, "analysis": {}, "preview": {}, "forecast": {}, "chat": {}, "ml": None}
    for sheet in ds["sheets"]:
        rec["analysis"][sheet] = {}
        for rng in RANGES:
            j = wait(s.post(f"{BASE}/api/datasets/{did}/analyze", json={"sheet": sheet, "date_range": rng}).json())
            if j["status"] != "done":
                continue
            a = s.get(f"{BASE}/api/datasets/{did}/analysis", params={"sheet": sheet, "date_range": rng}).json()
            rec["analysis"][sheet][rng] = a
            if not a["dataset"].get("time_column"):
                break  # date ranges only matter with a time axis
        a = rec["analysis"][sheet]["all"]
        # full data for the virtualised table
        p = s.get(f"{BASE}/api/datasets/{did}/preview", params={"sheet": sheet, "offset": 0, "limit": 500}).json()
        rows = p["rows"]
        while len(rows) < p["total"]:
            q = s.get(f"{BASE}/api/datasets/{did}/preview", params={"sheet": sheet, "offset": len(rows), "limit": 500}).json()
            if not q["rows"]: break
            rows += q["rows"]
        p["rows"] = rows
        rec["preview"][sheet] = p
        # forecasts for each measure (default horizon)
        if a["dataset"].get("time_column"):
            nums = a["dataset"]["measures"] or a["dataset"]["numeric_columns"]
            for m in nums[:8]:
                fr = s.post(f"{BASE}/api/datasets/{did}/forecast", json={"sheet": sheet, "date_range": "all", "metric": m, "horizon": None})
                if fr.ok: rec["forecast"][f"{sheet}|{m}"] = fr.json()
        # assistant answers: suggestions + common questions, for every recorded range
        for rng, an in rec["analysis"][sheet].items():
            qs = list(dict.fromkeys(an["assistant"]["suggestions"] + GENERIC_Q))
            for q in qs:
                cr = s.post(f"{BASE}/api/datasets/{did}/chat", json={"sheet": sheet, "date_range": rng, "message": q})
                if cr.ok: rec["chat"][f"{sheet}|{rng}|{q.strip().lower()}"] = cr.json()
    # ML (auto-started after analysis when a target exists)
    for _ in range(600):
        mj = s.get(f"{BASE}/api/datasets/{did}/ml", params={"sheet": ds["sheets"][0]}).json()
        if not mj.get("job") or mj["job"]["status"] in ("done", "error"): break
        time.sleep(1)
    rec["ml"] = mj
    out["datasets"][did] = rec
    print("recorded", name, file=sys.stderr)

out["list"] = s.get(f"{BASE}/api/datasets").json()
dest = ROOT / "frontend" / "src" / "demo" / "recorded.json"
dest.parent.mkdir(exist_ok=True)
dest.write_text(json.dumps(out, separators=(",", ":"), allow_nan=False))
print("wrote", dest, round(dest.stat().st_size / 1e6, 2), "MB", file=sys.stderr)
