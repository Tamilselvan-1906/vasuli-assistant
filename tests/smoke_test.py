#!/usr/bin/env python3
"""End-to-end smoke test: boots the server on a temp DB and exercises the flow.
Run: py tests/smoke_test.py  (from project root)"""
import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
tmp = tempfile.mkdtemp()
env = {**os.environ, "PORT": str(PORT), "HOST": "127.0.0.1", "VASULI_DB": os.path.join(tmp, "t.db")}
proc = subprocess.Popen([sys.executable, "app.py"], cwd=str(ROOT), env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
cookie = {"jar": None}

def req(method, path, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if cookie["jar"]:
        headers["Cookie"] = cookie["jar"]
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            if resp.headers.get("Set-Cookie"):
                cookie["jar"] = resp.headers["Set-Cookie"].split(";")[0]
            b = resp.read()
            return resp.status, (b.decode() if raw else json.loads(b or b"{}"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")

passed = failed = 0
def check(name, cond, extra=""):
    global passed, failed
    if cond: passed += 1; print(f"  PASS {name}")
    else: failed += 1; print(f"  FAIL {name} {extra}")

try:
    for _ in range(50):
        try:
            s, b = req("GET", "/api/health")
            if s == 200: break
        except Exception: pass
        time.sleep(0.2)
    check("health", s == 200 if 's' in dir() else False)

    s, b = req("POST", "/api/auth/login", {"email": "demo@vasuli.in", "password": "demo123"})
    check("demo login", s == 200 and b["user"]["business_name"] == "Sri Lakshmi Traders", str(b))

    s, b = req("GET", "/api/dashboard")
    check("dashboard seeded data", b.get("total_invoiced", 0) > 400000 and b.get("outstanding", 0) > 200000, str(b)[:200])
    check("aging buckets", set(b.get("aging", {})) == {"0-7 days", "8-30 days", "31-60 days", "60+ days"})

    s, b = req("POST", "/api/clients", {"name": "Test Traders", "phone": "9840000000", "business_type": "Wholesaler", "city": "Coimbatore", "lang": "ta"})
    check("create client", s == 201, str(b)); cid = b["client"]["id"]

    s, b = req("POST", "/api/invoices", {"client_id": cid, "invoice_no": "INV-T1", "amount": 25000, "due_date": "2026-12-01", "issue_date": "2026-11-15"})
    check("create invoice + UPI link", s == 201 and "upi://pay" in b["invoice"]["upi_link"] and "am=25000" in b["invoice"]["upi_link"], str(b)[:300])
    inv = b["invoice"]

    s, b = req("POST", "/api/reminders/run", {})
    check("run reminders sends Day1/3/7 stages", b.get("count", 0) >= 3, str(b)[:200])
    stages = {r["stage"] for r in b.get("sent", [])}
    check("stages present", "gentle" in stages and "firm" in stages)

    s, b = req("GET", "/api/reminders")
    check("reminder log", len(b["reminders"]) >= 3 and all("upi://pay" in r["message"] or "UPI" in r["message"] for r in b["reminders"][:3]), str(b["reminders"][:1])[:200])

    s, b = req("POST", f"/api/invoices/{inv['id']}/record-payment", {"amount": 25000, "method": "upi"})
    check("record payment -> paid", b["invoice"]["status"] == "paid", str(b))

    s, b = req("GET", "/api/reports")
    check("who paid includes test invoice", any(i["invoice_no"] == "INV-T1" for i in b["who_paid"]))

    s, b = req("GET", "/api/reports/export.csv", raw=True)
    check("csv export", s == 200 and "Outstanding" in b)

    s, b = req("GET", "/", raw=True)
    check("homepage served", s == 200 and "Vasuli Assistant" in b)
finally:
    proc.terminate()
    try: out, _ = proc.communicate(timeout=5)
    except Exception: proc.kill(); out = ""
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
