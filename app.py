#!/usr/bin/env python3
"""Vasuli Assistant - Payment recovery for MSMEs.

Invoice -> Auto WhatsApp reminder (Day 1, 3, 7, 14) -> UPI link -> Report who paid.

Run:  py app.py          (Windows)   |   python3 app.py   (Mac/Linux)
Port: PORT env (default 5000). Zero pip dependencies - stdlib only.
"""
import csv
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import threading
import time
import urllib.parse
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from whatsapp import build_message, send_message, wa_me_link, configured_mode

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("VASULI_DB", str(BASE / "data.db")))
STATIC = BASE / "static"
PORT = int(os.environ.get("PORT", "5000"))
HOST = os.environ.get("HOST", "127.0.0.1")
WEBHOOK_SECRET = os.environ.get("UPI_WEBHOOK_SECRET", "")

# (days after due date, stage key, label)
STAGES = [(1, "gentle", "Day 1 · Gentle"), (3, "friendly", "Day 3 · Friendly"),
          (7, "firm", "Day 7 · Firm"), (14, "final", "Day 14 · Final")]

# --------------------------------------------------------------------- db
_db_lock = threading.Lock()


def db():
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          business_name TEXT NOT NULL, owner_name TEXT DEFAULT '',
          email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
          phone TEXT DEFAULT '', upi_id TEXT DEFAULT '', upi_name TEXT DEFAULT '',
          whatsapp_mode TEXT DEFAULT 'mock', auto_reminders INTEGER DEFAULT 1,
          pre_due_reminder INTEGER DEFAULT 1, plan TEXT DEFAULT 'pro',
          twilio_sid TEXT DEFAULT '', twilio_token TEXT DEFAULT '', twilio_from TEXT DEFAULT '',
          meta_token TEXT DEFAULT '', meta_phone_id TEXT DEFAULT '',
          created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS clients (
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
          name TEXT NOT NULL, phone TEXT DEFAULT '', email TEXT DEFAULT '',
          business_type TEXT DEFAULT 'Distributor', city TEXT DEFAULT '',
          lang TEXT DEFAULT 'en', address TEXT DEFAULT '',
          created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS invoices (
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
          client_id INTEGER NOT NULL REFERENCES clients(id),
          invoice_no TEXT NOT NULL, amount REAL NOT NULL, amount_paid REAL DEFAULT 0,
          issue_date TEXT DEFAULT '', due_date TEXT NOT NULL, notes TEXT DEFAULT '',
          razorpay_link TEXT DEFAULT '', created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS payments (
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
          invoice_id INTEGER NOT NULL REFERENCES invoices(id),
          amount REAL NOT NULL, method TEXT DEFAULT 'manual', txn_ref TEXT DEFAULT '',
          note TEXT DEFAULT '', paid_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS reminders (
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
          invoice_id INTEGER NOT NULL, client_id INTEGER NOT NULL,
          stage TEXT NOT NULL, stage_label TEXT DEFAULT '', channel TEXT DEFAULT '',
          phone TEXT DEFAULT '', message TEXT DEFAULT '', status TEXT DEFAULT '',
          provider_id TEXT DEFAULT '', error TEXT DEFAULT '', wa_me_link TEXT DEFAULT '',
          sent_at TEXT DEFAULT (datetime('now'))
        );
        """)


# ------------------------------------------------------------------ helpers
def hash_pw(pw: str, salt: str = None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 100_000).hex()
    return f"{salt}${h}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        salt, h = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_pw(pw, salt).split("$", 1)[1], h)


def inr(n) -> float:
    return round(float(n or 0), 2)


def fmt_inr(n) -> str:
    return "₹" + f"{inr(n):,.0f}"


def upi_link(user_row, invoice_no: str, amount: float) -> str:
    upi_id = (user_row["upi_id"] or "").strip()
    if not upi_id:
        return ""
    name = (user_row["upi_name"] or user_row["business_name"] or "").strip()
    qs = urllib.parse.urlencode(
        {"pa": upi_id, "pn": name, "am": f"{inr(amount):.2f}", "cu": "INR", "tn": f"Invoice {invoice_no}"}
    )
    return "upi://pay?" + qs


def parse_date(s: str):
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def invoice_view(row, user_row, client_row=None):
    due = parse_date(row["due_date"])
    today = date.today()
    amount, paid = inr(row["amount"]), inr(row["amount_paid"])
    remaining = inr(amount - paid)
    if remaining <= 0.005:
        status = "paid"
    elif paid > 0:
        status = "partial"
    elif due and due < today:
        status = "overdue"
    else:
        status = "pending"
    days_overdue = max(0, (today - due).days) if due and due < today else 0
    return {
        "id": row["id"], "client_id": row["client_id"],
        "client_name": (client_row["name"] if client_row else row["client_name"] if "client_name" in row.keys() else ""),
        "client_phone": (client_row["phone"] if client_row else row["client_phone"] if "client_phone" in row.keys() else ""),
        "client_city": (client_row["city"] if client_row else ""),
        "invoice_no": row["invoice_no"], "amount": amount, "amount_paid": paid,
        "amount_remaining": remaining, "issue_date": row["issue_date"] or "",
        "due_date": row["due_date"], "notes": row["notes"] or "",
        "razorpay_link": row["razorpay_link"] or "",
        "upi_link": upi_link(user_row, row["invoice_no"], remaining) if remaining > 0 else "",
        "status": status, "days_overdue": days_overdue,
    }


def fetch_invoices(user_id, status_filter=None):
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    rows = conn.execute(
        """SELECT i.*, c.name AS client_name, c.phone AS client_phone, c.lang AS client_lang
           FROM invoices i JOIN clients c ON c.id=i.client_id WHERE i.user_id=? ORDER BY i.due_date""",
        (user_id,),
    ).fetchall()
    out = []
    for r in rows:
        v = invoice_view(r, user)
        v["client_lang"] = r["client_lang"] if "client_lang" in r.keys() else "en"
        if status_filter and status_filter != "all" and v["status"] != status_filter:
            continue
        out.append(v)
    conn.close()
    return out, user


def send_stage_reminder(conn, user, inv, stage_key, stage_label):
    """Build message, try to send, log it. Return reminder row dict."""
    client = conn.execute("SELECT * FROM clients WHERE id=?", (inv["client_id"],)).fetchone()
    if not client:
        return None
    remaining = inr(inv["amount"] - inv["amount_paid"])
    if remaining <= 0.005:
        return None
    link = upi_link(user, inv["invoice_no"], remaining) or inv["razorpay_link"] or "(UPI link missing — set your UPI ID in Settings)"
    days_ov = inv["days_overdue"]
    ctx = {
        "client": client["name"], "business": user["business_name"],
        "invoice": inv["invoice_no"], "amount": f"{remaining:,.0f}",
        "due": inv["due_date"], "upi": link, "days": days_ov,
    }
    message = build_message(client["lang"] or "en", stage_key, ctx)
    res = send_message(client["phone"], message, dict(user))
    status = "failed" if not res["ok"] else ("queued_for_owner" if res["channel"] == "wa_me" else "sent")
    cur = conn.execute(
        """INSERT INTO reminders (user_id, invoice_id, client_id, stage, stage_label, channel, phone, message, status, provider_id, error, wa_me_link)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (user["id"], inv["id"], client["id"], stage_key, stage_label, res["channel"],
         client["phone"], message, status, res["provider_id"], res["error"], res["wa_me_link"]),
    )
    conn.commit()
    return {"id": cur.lastrowid, "invoice_id": inv["id"], "client_name": client["name"],
            "invoice_no": inv["invoice_no"], "stage": stage_key, "stage_label": stage_label,
            "status": status, "channel": res["channel"], "wa_me_link": res["wa_me_link"], "error": res["error"]}


def run_reminders_for_user(user_id: int, force_stage=None) -> list:
    """Scheduler tick: send every due stage that has not been sent yet."""
    sent = []
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        conn.close(); return sent
    invoices, _ = fetch_invoices(user_id)
    today = date.today()
    for inv in invoices:
        if inv["status"] == "paid":
            continue
        due = parse_date(inv["due_date"])
        if not due:
            continue
        schedule = list(STAGES)
        if user["pre_due_reminder"]:
            schedule = [(-1, "pre", "Pre-due · Day -1")] + schedule
        for offset, key, label in schedule:
            already = conn.execute(
                "SELECT COUNT(*) n FROM reminders WHERE invoice_id=? AND stage=? AND status IN ('sent','queued_for_owner')",
                (inv["id"], key),
            ).fetchone()["n"]
            if already:
                continue
            eligible = (today >= due + timedelta(days=offset)) if key != "pre" else (due - today == timedelta(days=1) or (0 <= (due - today).days <= 1))
            if force_stage and key != force_stage:
                eligible = False
            if eligible:
                r = send_stage_reminder(conn, user, inv, key, label)
                if r:
                    sent.append(r)
    conn.close()
    return sent


def scheduler_loop():
    while True:
        time.sleep(60)
        try:
            conn = db()
            users = conn.execute("SELECT id FROM users WHERE auto_reminders=1").fetchall()
            conn.close()
            for u in users:
                run_reminders_for_user(u["id"])
        except Exception as e:
            print("scheduler error:", e)


# --------------------------------------------------------------------- seed
def seed_demo():
    conn = db()
    if conn.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]:
        conn.close(); return
    user_id = conn.execute(
        "INSERT INTO users (business_name, owner_name, email, password_hash, phone, upi_id, upi_name, whatsapp_mode, plan) VALUES (?,?,?,?,?,?,?,?,?)",
        ("Sri Lakshmi Traders", "Ramesh Kumar", "demo@vasuli.in", hash_pw("demo123"),
         "9843012345", "srilakshmi.traders@okhdfcbank", "Sri Lakshmi Traders", "mock", "pro"),
    ).lastrowid
    today = date.today()
    clients = [
        ("Kumar Distributors", "9842711122", "Distributor", "Coimbatore", "ta"),
        ("Anbu Agencies", "9442012345", "Agency", "Madurai", "ta"),
        ("Sharma Wholesale Mart", "9811056789", "Wholesaler", "Delhi", "hi"),
        ("Priya Interiors", "9941012345", "Contractor", "Chennai", "en"),
        ("Velavan Hardware", "9840012345", "Distributor", "Salem", "ta"),
        ("New Star Press", "9894012345", "Agency", "Coimbatore", "en"),
        ("Murugan Cottons", "9443012345", "Wholesaler", "Erode", "ta"),
        ("City Civil Works", "9715012345", "Contractor", "Trichy", "en"),
    ]
    cids = {}
    for name, phone, btype, city, lang in clients:
        cids[name] = conn.execute(
            "INSERT INTO clients (user_id,name,phone,business_type,city,lang) VALUES (?,?,?,?,?,?)",
            (user_id, name, phone, btype, city, lang),
        ).lastrowid
    inv_data = [
        # (client, no, amount, paid, due_offset_days)
        ("Kumar Distributors", "INV-1042", 85000, 85000, -12),
        ("Anbu Agencies", "INV-1043", 42000, 0, -62),
        ("Sharma Wholesale Mart", "INV-1044", 125000, 25000, -58),
        ("Priya Interiors", "INV-1045", 68000, 0, -9),
        ("Velavan Hardware", "INV-1046", 35000, 0, -4),
        ("New Star Press", "INV-1047", 28000, 28000, -20),
        ("Murugan Cottons", "INV-1048", 54000, 0, -35),
        ("City Civil Works", "INV-1049", 96000, 0, 5),
        ("Kumar Distributors", "INV-1050", 61000, 0, 2),
        ("Anbu Agencies", "INV-1051", 18500, 18500, -3),
    ]
    for cname, no, amt, paid, off in inv_data:
        due = today + timedelta(days=off)
        issue = due - timedelta(days=15)
        inv_id = conn.execute(
            "INSERT INTO invoices (user_id,client_id,invoice_no,amount,amount_paid,issue_date,due_date,notes) VALUES (?,?,?,?,?,?,?,?)",
            (user_id, cids[cname], no, amt, paid, issue.isoformat(), due.isoformat(), "Goods supplied"),
        ).lastrowid
        if paid:
            conn.execute(
                "INSERT INTO payments (user_id,invoice_id,amount,method,txn_ref,note) VALUES (?,?,?,?,?,?)",
                (user_id, inv_id, paid, "upi", "UTR-DEMO-" + no, "Paid via UPI"),
            )
    conn.commit(); conn.close()
    print("Seeded demo account - demo@vasuli.in / demo123")


# ------------------------------------------------------------------ http app
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # -- plumbing
    def send_json(self, obj, code=200, extra_headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, ctype: str):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode() or "{}")
        except Exception:
            return {}

    def cookies(self):
        out = {}
        for part in (self.headers.get("Cookie", "") or "").split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                out[k] = v
        return out

    def current_user(self):
        token = self.cookies().get("vasuli_session", "")
        if not token:
            return None
        conn = db()
        row = conn.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (token,)).fetchone()
        conn.close()
        return row

    def require_user(self):
        u = self.current_user()
        if not u:
            self.send_json({"error": "Not logged in"}, 401)
        return u

    def set_session_cookie(self, token):
        return {"Set-Cookie": f"vasuli_session={token}; HttpOnly; Path=/; SameSite=Lax; Max-Age=2592000"}

    # -- routing
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self.send_file(STATIC / "index.html", "text/html; charset=utf-8")
        if path.startswith("/static/"):
            f = (STATIC / path[len("/static/"):]).resolve()
            if STATIC in f.parents and f.exists():
                return self.send_file(f, "text/html; charset=utf-8" if f.suffix == ".html" else "application/octet-stream")
            return self.send_json({"error": "not found"}, 404)
        if path == "/api/health":
            return self.send_json({"ok": True, "whatsapp_mode": os.environ.get("WHATSAPP_MODE", "mock")})
        if path == "/api/auth/me":
            u = self.require_user()
            if not u: return
            return self.send_json({"user": public_user(u), "whatsapp_mode_resolved": configured_mode(dict(u))})
        if path == "/api/dashboard":
            u = self.require_user()
            if not u: return
            return self.send_json(dashboard(u["id"]))
        if path == "/api/clients":
            u = self.require_user()
            if not u: return
            return self.send_json({"clients": clients_with_balance(u["id"])})
        if path == "/api/invoices":
            u = self.require_user()
            if not u: return
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            invs, _ = fetch_invoices(u["id"], (qs.get("status") or ["all"])[0])
            return self.send_json({"invoices": invs})
        if path == "/api/invoices/export.csv" or path == "/api/reports/export.csv":
            u = self.require_user()
            if not u: return
            return self.export_csv(u["id"], path)
        if path == "/api/reminders":
            u = self.require_user()
            if not u: return
            conn = db()
            rows = conn.execute(
                """SELECT r.*, c.name AS client_name, i.invoice_no FROM reminders r
                   JOIN clients c ON c.id=r.client_id JOIN invoices i ON i.id=r.invoice_id
                   WHERE r.user_id=? ORDER BY r.id DESC LIMIT 200""", (u["id"],)).fetchall()
            conn.close()
            return self.send_json({"reminders": [dict(r) for r in rows]})
        if path == "/api/reports":
            u = self.require_user()
            if not u: return
            return self.send_json(reports(u["id"]))
        if path == "/api/settings":
            u = self.require_user()
            if not u: return
            return self.send_json({"settings": public_user(u)})
        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/clients/import":
            # This route receives the CSV file directly, not a JSON object.
            self.close_connection = True
            u = self.require_user()
            if u:
                return self.import_clients(u["id"])
            return
        body = self.read_body()
        if path == "/api/auth/register":
            return self.auth_register(body)
        if path == "/api/auth/login":
            return self.auth_login(body)
        if path == "/api/auth/logout":
            conn = db()
            conn.execute("DELETE FROM sessions WHERE token=?", (self.cookies().get("vasuli_session", ""),))
            conn.commit(); conn.close()
            return self.send_json({"ok": True}, extra_headers={"Set-Cookie": "vasuli_session=; HttpOnly; Path=/; Max-Age=0"})
        if path == "/api/webhook/upi":
            return self.upi_webhook(body)
        # everything below needs login
        u = self.require_user()
        if not u: return
        uid = u["id"]
        if path == "/api/clients":
            return self.create_client(uid, body)
        if path == "/api/invoices":
            return self.create_invoice(uid, body)
        if path == "/api/reminders/run":
            sent = run_reminders_for_user(uid)
            return self.send_json({"ok": True, "sent": sent, "count": len(sent)})
        if path == "/api/settings":
            return self.update_settings(uid, body)
        m = path.split("/")
        # /api/invoices/{id}/record-payment | /remind | /pay-link
        if len(m) >= 4 and m[2] == "invoices" and m[3].isdigit():
            inv_id = int(m[3])
            action = m[4] if len(m) > 4 else ""
            if action == "record-payment":
                return self.record_payment(uid, inv_id, body)
            if action == "remind":
                return self.manual_remind(uid, inv_id, body)
        if len(m) >= 4 and m[2] == "clients" and m[3].isdigit() and len(m) > 4 and m[4] == "delete":
            return self.delete("clients", int(m[3]), uid)
        return self.send_json({"error": "not found"}, 404)

    def do_PUT(self):
        path = urllib.parse.urlparse(self.path).path
        body = self.read_body()
        u = self.require_user()
        if not u: return
        m = path.split("/")
        if path == "/api/settings":
            return self.update_settings(u["id"], body)
        if len(m) >= 4 and m[2] == "clients" and m[3].isdigit():
            conn = db()
            conn.execute(
                "UPDATE clients SET name=?,phone=?,email=?,business_type=?,city=?,lang=?,address=? WHERE id=? AND user_id=?",
                (body.get("name", ""), body.get("phone", ""), body.get("email", ""), body.get("business_type", "Distributor"),
                 body.get("city", ""), body.get("lang", "en"), body.get("address", ""), int(m[3]), u["id"]))
            conn.commit(); conn.close()
            return self.send_json({"ok": True})
        if len(m) >= 4 and m[2] == "invoices" and m[3].isdigit():
            conn = db()
            conn.execute(
                "UPDATE invoices SET client_id=?,invoice_no=?,amount=?,issue_date=?,due_date=?,notes=?,razorpay_link=? WHERE id=? AND user_id=?",
                (body.get("client_id"), body.get("invoice_no", ""), inr(body.get("amount", 0)),
                 body.get("issue_date", ""), body.get("due_date", ""), body.get("notes", ""),
                 body.get("razorpay_link", ""), int(m[3]), u["id"]))
            conn.commit(); conn.close()
            invs, _ = fetch_invoices(u["id"])
            return self.send_json({"ok": True, "invoice": next((i for i in invs if i["id"] == int(m[3])), None)})
        return self.send_json({"error": "not found"}, 404)

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path
        u = self.require_user()
        if not u: return
        m = path.split("/")
        if len(m) >= 4 and m[3].isdigit() and m[2] in ("clients", "invoices"):
            return self.delete(m[2], int(m[3]), u["id"])
        return self.send_json({"error": "not found"}, 404)

    # -- actions
    def delete(self, table, row_id, uid):
        conn = db()
        if table == "clients":
            n = conn.execute("SELECT COUNT(*) n FROM invoices WHERE client_id=?", (row_id,)).fetchone()["n"]
            if n:
                conn.close()
                return self.send_json({"error": "Client has invoices - delete those first"}, 400)
        conn.execute(f"DELETE FROM {table} WHERE id=? AND user_id=?", (row_id, uid))
        conn.commit(); conn.close()
        return self.send_json({"ok": True})

    def auth_register(self, b):
        email = (b.get("email") or "").strip().lower()
        if not email or not b.get("password") or len(b["password"]) < 4:
            return self.send_json({"error": "Email and password (min 4 chars) required"}, 400)
        conn = db()
        if conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            conn.close(); return self.send_json({"error": "Account already exists - please login"}, 400)
        uid = conn.execute(
            "INSERT INTO users (business_name,owner_name,email,password_hash,phone,upi_id,upi_name) VALUES (?,?,?,?,?,?,?)",
            (b.get("business_name") or "My Business", b.get("owner_name", ""), email,
             hash_pw(b["password"]), b.get("phone", ""), b.get("upi_id", ""), b.get("upi_name") or b.get("business_name", "")),
        ).lastrowid
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO sessions VALUES (?,?,datetime('now'))", (token, uid))
        conn.commit()
        user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        conn.close()
        return self.send_json({"user": public_user(user)}, extra_headers=self.set_session_cookie(token))

    def auth_login(self, b):
        email = (b.get("email") or "").strip().lower()
        conn = db()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not user or not check_pw(b.get("password", ""), user["password_hash"]):
            conn.close(); return self.send_json({"error": "Wrong email or password"}, 401)
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO sessions VALUES (?,?,datetime('now'))", (token, user["id"]))
        conn.commit(); conn.close()
        return self.send_json({"user": public_user(user)}, extra_headers=self.set_session_cookie(token))

    def upi_webhook(self, b):
        """Payment gateways (Razorpay etc.) POST here after a successful payment.
        Body: {invoice_no, amount, txn_ref, secret?}"""
        if WEBHOOK_SECRET and b.get("secret") != WEBHOOK_SECRET:
            return self.send_json({"error": "bad secret"}, 401)
        inv_no = b.get("invoice_no") or b.get("order_id", "")
        amt = inr(b.get("amount", 0))
        conn = db()
        inv = conn.execute("SELECT * FROM invoices WHERE invoice_no=?", (inv_no,)).fetchone()
        if not inv:
            conn.close(); return self.send_json({"error": "invoice not found"}, 404)
        new_paid = inr(inv["amount_paid"] + amt)
        conn.execute("UPDATE invoices SET amount_paid=? WHERE id=?", (new_paid, inv["id"]))
        conn.execute("INSERT INTO payments (user_id,invoice_id,amount,method,txn_ref,note) VALUES (?,?,?,?,?,?)",
                     (inv["user_id"], inv["id"], amt, "upi_webhook", b.get("txn_ref", ""), "Via payment webhook"))
        conn.commit(); conn.close()
        return self.send_json({"ok": True, "invoice_no": inv_no, "amount_paid": new_paid})

    def import_clients(self, uid):
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return self.send_json({"error": "Invalid CSV upload size."}, 400)
        if not 0 < size <= 2 * 1024 * 1024:
            return self.send_json({"error": "Choose a non-empty CSV file up to 2 MB."}, 400)
        try:
            text = self.rfile.read(size).decode("utf-8-sig")
        except UnicodeDecodeError:
            return self.send_json({"error": "Save the spreadsheet as CSV UTF-8."}, 400)

        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        aliases = {"whatsapp number": "phone", "whatsapp": "phone", "language": "lang"}
        pending, skipped = [], []
        conn = db()
        try:
            header = [s.strip().lower() for s in next(reader, [])]
            header = [aliases.get(s, s) for s in header]
            if not {"name", "phone", "lang"} <= set(header) or len(set(header)) != len(header):
                return self.send_json({"error": "Use unique headers: name, phone, city (optional), lang."}, 400)
            # Keep the duplicate check and bulk insert in the same transaction.
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                phones = {r["phone"] for r in conn.execute("SELECT phone FROM clients WHERE user_id=?", (uid,))}
                for row in reader:
                    if not any(s.strip() for s in row):
                        continue
                    fields = dict(zip(header, (s.strip() for s in row)))
                    name, phone = fields.get("name", ""), fields.get("phone", "")
                    lang = fields.get("lang", "").lower()
                    if len(row) != len(header):
                        reason = "Column count differs from the header"
                    elif not name:
                        reason = "Name required"
                    elif not (len(phone) == 10 and phone.isascii() and phone.isdigit()):
                        reason = "WhatsApp number must have 10 digits"
                    elif lang not in ("en", "hi", "ta"):
                        reason = "Language must be en, hi or ta"
                    elif phone in phones:
                        reason = "Duplicate WhatsApp number"
                    else:
                        phones.add(phone)
                        pending.append((uid, name, phone, fields.get("city", ""), lang))
                        continue
                    skipped.append({"row": reader.line_num, "reason": reason})
                conn.executemany("INSERT INTO clients (user_id,name,phone,city,lang) VALUES (?,?,?,?,?)", pending)
        except csv.Error:
            return self.send_json({"error": f"Invalid CSV near line {reader.line_num}. No clients imported."}, 400)
        finally:
            conn.close()
        return self.send_json({"imported": len(pending), "skipped": skipped})

    def create_client(self, uid, b):
        if not (b.get("name") or "").strip():
            return self.send_json({"error": "Client name required"}, 400)
        conn = db()
        cid = conn.execute(
            "INSERT INTO clients (user_id,name,phone,email,business_type,city,lang,address) VALUES (?,?,?,?,?,?,?,?)",
            (uid, b["name"].strip(), b.get("phone", ""), b.get("email", ""), b.get("business_type", "Distributor"),
             b.get("city", ""), b.get("lang", "en"), b.get("address", "")),
        ).lastrowid
        conn.commit()
        row = conn.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone(); conn.close()
        return self.send_json({"client": dict(row)}, 201)

    def create_invoice(self, uid, b):
        try:
            amt = inr(b.get("amount")); cid = int(b.get("client_id"))
        except Exception:
            return self.send_json({"error": "Client and amount required"}, 400)
        if amt <= 0 or not b.get("due_date"):
            return self.send_json({"error": "Amount > 0 and due date required"}, 400)
        conn = db()
        if not conn.execute("SELECT id FROM clients WHERE id=? AND user_id=?", (cid, uid)).fetchone():
            conn.close(); return self.send_json({"error": "Client not found"}, 400)
        inv_id = conn.execute(
            "INSERT INTO invoices (user_id,client_id,invoice_no,amount,issue_date,due_date,notes,razorpay_link) VALUES (?,?,?,?,?,?,?,?)",
            (uid, cid, b.get("invoice_no", "").strip() or f"INV-{int(time.time()) % 100000}",
             amt, b.get("issue_date", ""), b["due_date"], b.get("notes", ""), b.get("razorpay_link", "")),
        ).lastrowid
        conn.commit(); conn.close()
        invs, _ = fetch_invoices(uid)
        inv = next((i for i in invs if i["id"] == inv_id), None)
        # Auto-send the Day-1 gentle reminder immediately if due date is past/today
        # is handled by the scheduler; here we just return the invoice.
        return self.send_json({"invoice": inv}, 201)

    def record_payment(self, uid, inv_id, b):
        amt = inr(b.get("amount", 0))
        conn = db()
        inv = conn.execute("SELECT * FROM invoices WHERE id=? AND user_id=?", (inv_id, uid)).fetchone()
        if not inv:
            conn.close(); return self.send_json({"error": "Invoice not found"}, 404)
        if amt <= 0:
            amt = inr(inv["amount"] - inv["amount_paid"])  # full payment if amount omitted
        conn.execute("UPDATE invoices SET amount_paid=? WHERE id=?", (inr(inv["amount_paid"] + amt), inv_id))
        conn.execute("INSERT INTO payments (user_id,invoice_id,amount,method,txn_ref,note) VALUES (?,?,?,?,?,?)",
                     (uid, inv_id, amt, b.get("method", "manual"), b.get("txn_ref", ""), b.get("note", "")))
        conn.commit(); conn.close()
        invs, _ = fetch_invoices(uid)
        return self.send_json({"ok": True, "invoice": next((i for i in invs if i["id"] == inv_id), None)})

    def manual_remind(self, uid, inv_id, b):
        stage = b.get("stage", "gentle")
        label = b.get("stage_label") or {"pre": "Pre-due", "gentle": "Day 1 · Gentle", "friendly": "Day 3 · Friendly",
                                         "firm": "Day 7 · Firm", "final": "Day 14 · Final"}.get(stage, stage)
        invs, user = fetch_invoices(uid)
        inv = next((i for i in invs if i["id"] == inv_id), None)
        if not inv:
            return self.send_json({"error": "Invoice not found"}, 404)
        conn = db()
        r = send_stage_reminder(conn, dict(user) and conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone(), inv, stage, label)
        conn.close()
        if not r:
            return self.send_json({"error": "Invoice already fully paid"}, 400)
        return self.send_json({"ok": True, "reminder": r})

    def update_settings(self, uid, b):
        allowed = ["business_name", "owner_name", "phone", "upi_id", "upi_name", "whatsapp_mode",
                   "auto_reminders", "pre_due_reminder", "plan", "twilio_sid", "twilio_token",
                   "twilio_from", "meta_token", "meta_phone_id"]
        sets, vals = [], []
        for k in allowed:
            if k in b:
                sets.append(f"{k}=?"); vals.append(b[k])
        if sets:
            conn = db()
            conn.execute(f"UPDATE users SET {','.join(sets)} WHERE id=?", (*vals, uid))
            conn.commit()
            user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone(); conn.close()
            return self.send_json({"settings": public_user(user)})
        return self.send_json({"ok": True})

    def export_csv(self, uid, path):
        invs, user = fetch_invoices(uid)
        buf = io.StringIO()
        w = csv.writer(buf)
        if "invoices" in path:
            w.writerow(["Invoice", "Client", "Phone", "Amount", "Paid", "Remaining", "Due Date", "Status", "Days Overdue", "UPI Link"])
            for i in invs:
                w.writerow([i["invoice_no"], i["client_name"], i["client_phone"], i["amount"], i["amount_paid"],
                            i["amount_remaining"], i["due_date"], i["status"], i["days_overdue"], i["upi_link"]])
            fname = "vasuli-invoices.csv"
        else:
            rep = reports(uid)
            w.writerow(["Client", "Phone", "City", "Total Invoiced", "Collected", "Outstanding", "Overdue Invoices"])
            for c in rep["client_balances"]:
                w.writerow([c["name"], c["phone"], c["city"], c["total"], c["collected"], c["outstanding"], c["overdue_count"]])
            fname = "vasuli-report.csv"
        body = buf.getvalue().encode("utf-8-sig")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def public_user(u):
    d = dict(u)
    d.pop("password_hash", None)
    # Don't leak tokens to the browser in full - show masked
    for k in ("twilio_token", "meta_token"):
        if d.get(k):
            d[k] = d[k][:4] + "••••••••"
    return d


def clients_with_balance(uid):
    conn = db()
    rows = conn.execute("SELECT * FROM clients WHERE user_id=? ORDER BY name", (uid,)).fetchall()
    out = []
    for c in rows:
        invs = conn.execute("SELECT SUM(amount) t, SUM(amount_paid) p FROM invoices WHERE client_id=?", (c["id"],)).fetchone()
        total, paid = inr(invs["t"]), inr(invs["p"])
        out.append({**dict(c), "total_invoiced": total, "collected": paid, "outstanding": inr(total - paid)})
    conn.close()
    return out


def dashboard(uid):
    invs, user = fetch_invoices(uid)
    total = sum(i["amount"] for i in invs)
    collected = sum(i["amount_paid"] for i in invs)
    outstanding = inr(total - collected)
    overdue = [i for i in invs if i["status"] in ("overdue", "partial") and i["days_overdue"] > 0]
    due_soon = [i for i in invs if i["status"] == "pending" and i["amount_remaining"] > 0]
    aging = {"0-7 days": 0, "8-30 days": 0, "31-60 days": 0, "60+ days": 0}
    for i in invs:
        if i["amount_remaining"] <= 0: continue
        d = i["days_overdue"]
        if i["status"] not in ("overdue", "partial", "pending"): continue
        if d == 0: aging["0-7 days"] = inr(aging["0-7 days"] + i["amount_remaining"])  # not yet due counts in first bucket
        elif d <= 7: aging["0-7 days"] = inr(aging["0-7 days"] + i["amount_remaining"])
        elif d <= 30: aging["8-30 days"] = inr(aging["8-30 days"] + i["amount_remaining"])
        elif d <= 60: aging["31-60 days"] = inr(aging["31-60 days"] + i["amount_remaining"])
        else: aging["60+ days"] = inr(aging["60+ days"] + i["amount_remaining"])
    conn = db()
    recent = conn.execute(
        """SELECT r.*, c.name AS client_name, i.invoice_no FROM reminders r JOIN clients c ON c.id=r.client_id
           JOIN invoices i ON i.id=r.invoice_id WHERE r.user_id=? ORDER BY r.id DESC LIMIT 8""", (uid,)).fetchall()
    paid_recent = conn.execute(
        """SELECT p.amount, p.method, p.paid_at, i.invoice_no, c.name AS client_name FROM payments p
           JOIN invoices i ON i.id=p.invoice_id JOIN clients c ON c.id=i.client_id WHERE p.user_id=? ORDER BY p.id DESC LIMIT 8""",
        (uid,)).fetchall()
    conn.close()
    return {
        "total_invoiced": inr(total), "collected": inr(collected), "outstanding": outstanding,
        "recovery_pct": round(100 * collected / total, 1) if total else 0,
        "overdue_count": len([i for i in invs if i["status"] == "overdue"]),
        "overdue_amount": inr(sum(i["amount_remaining"] for i in overdue)),
        "pending_count": len(due_soon),
        "aging": aging,
        "top_overdue": sorted(overdue, key=lambda x: -x["amount_remaining"])[:5],
        "recent_reminders": [dict(r) for r in recent],
        "recent_payments": [dict(p) for p in paid_recent],
        "whatsapp_mode": configured_mode(dict(user)) if user else "mock",
    }


def reports(uid):
    invs, _ = fetch_invoices(uid)
    paid = [i for i in invs if i["status"] == "paid"]
    unpaid = [i for i in invs if i["status"] != "paid"]
    bal = {}
    for i in invs:
        b = bal.setdefault(i["client_id"], {"client_id": i["client_id"], "name": i["client_name"],
                                            "phone": i["client_phone"], "city": i["client_city"],
                                            "total": 0, "collected": 0, "outstanding": 0, "overdue_count": 0})
        b["total"] = inr(b["total"] + i["amount"]); b["collected"] = inr(b["collected"] + i["amount_paid"])
        b["outstanding"] = inr(b["total"] - b["collected"])
        if i["status"] == "overdue": b["overdue_count"] += 1
    conn = db()
    month_paid = conn.execute(
        "SELECT COALESCE(SUM(amount),0) s FROM payments WHERE user_id=? AND date(paid_at) >= date('now','start of month')", (uid,)).fetchone()["s"]
    conn.close()
    return {
        "who_paid": paid, "who_didnt_pay": sorted(unpaid, key=lambda x: -x["days_overdue"]),
        "client_balances": sorted(bal.values(), key=lambda x: -x["outstanding"]),
        "collected_this_month": inr(month_paid),
        "total_collected": inr(sum(i["amount_paid"] for i in invs)),
        "total_outstanding": inr(sum(i["amount_remaining"] for i in invs)),
    }


def main():
    init_db()
    seed_demo()
    threading.Thread(target=scheduler_loop, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Vasuli Assistant running at http://{HOST}:{PORT}  (login: demo@vasuli.in / demo123)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()
