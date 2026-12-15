# 💰 Vasuli Assistant — Payment Recovery for MSMEs

**Work done, bill sent, client doesn't pay for 60 days. Owner feels shy to ask again. System asks — politely, then firmly.**

```
Invoice → Auto WhatsApp reminder (Day 1 · 3 · 7 · 14) → UPI link → Report: who paid
```

Built for: **distributors, agencies, contractors, wholesalers** (any MSME that bills on credit).
Price: **₹999/month Starter · ₹1,499/month Pro**

## Run it (30 seconds, no installs)

Windows:
```bat
run.bat
```
or
```powershell
py app.py
```

Mac/Linux: `./run.sh` or `python3 app.py`

Open http://127.0.0.1:5000 → click **View Demo** (`demo@vasuli.in` / `demo123`)
— seeded with a trading business, 8 clients, invoices stuck up to 62 days.

> Zero pip dependencies — Python 3 stdlib + SQLite only. `data.db` is created on first run.

## How it works

![Vasuli Assistant dashboard - top overdue invoices](docs/dashboard-demo.jpg)

| Step | What happens |
|---|---|
| 1. Invoice | Add client + amount + due date. UPI link (`upi://pay?pa=...&am=...`) and QR are generated automatically from your UPI ID (GPay/PhonePe/Paytm). Or paste a Razorpay payment link. |
| 2. Reminders | Scheduler (every 60s) sends: **Due−1** (pre-due) → **Day 1** gentle → **Day 3** friendly → **Day 7** firm → **Day 14** final ("next supply may be held"). No manual chasing, no awkwardness — the *system* is asking. |
| 3. Languages | Per-client: English / हिंदी / தமிழ் templates. The client never feels the owner is begging. |
| 4. Payment | Client taps UPI link → pays → you tap **✓ Paid** (or Razorpay webhook auto-marks it, see below). |
| 5. Report | Dashboard KPIs + aging buckets (0–7 / 8–30 / 31–60 / 60+ days), **Who paid / Who didn't**, client-wise outstanding, CSV export. |

## Import clients from a spreadsheet

Save the sheet as a comma-separated **CSV UTF-8** file (up to 2 MB), then open
**Clients**, select the file and choose **Import CSV**. This example uses fictional data.

```csv
name,phone,city,lang
"Demo, North",0000000001,Delhi,hi
Demo South,0000000002,Chennai,ta
```

Columns can appear in any order. Use a non-empty name, a ten-digit WhatsApp
number without a country code and a language code (`en`, `hi` or `ta`). City is
optional. The headings `WhatsApp number` and `Language` also work. Format phone
numbers as text in your spreadsheet to preserve leading zeros.

The result shows the imported count and a reason for each skipped row. The first
valid row for a phone number wins. Numbers already in your account are skipped.
If the CSV cannot be parsed, no clients are added.

## WhatsApp modes (Settings → WhatsApp)

1. **Demo/Mock** (default) — simulated sends, full log. For sales demos.
2. **wa.me** ⭐ *start here* — free, no approval. App prepares the exact message, opens WhatsApp on the owner's phone, owner presses Send once. Zero API account needed.
3. **Twilio** — fully automatic. Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM=whatsapp:+1...` (env or Settings UI). Needs sandbox opt-in or approved sender + template for business-initiated messages.
4. **Meta Cloud API** — fully automatic, generous free tier. Set `META_WHATSAPP_TOKEN`, `META_PHONE_ID`. Business-initiated messages outside 24h need an approved utility template in Meta Business Manager — for MVP field demos, wa.me mode is honestly enough.

## Payment webhook (Razorpay etc.)

After a successful payment your gateway/our UPI collector POSTs:

```http
POST /api/webhook/upi
{"invoice_no":"INV-1048","amount":54000,"txn_ref":"pay_ABC123","secret":"<UPI_WEBHOOK_SECRET>"}
```

→ invoice auto-marked paid, payment logged. Set env `UPI_WEBHOOK_SECRET` to require the secret.

## Pricing & the sales pitch (use this verbatim)

> "Sir, aapka ₹50,000 wala bill 60 din se atka hai. Paisa aaya to saal bhar ka Vasuli subscription free. Ek bill recover = 4 saal ki fees vasool. Owner ko sharmane ki zaroorat nahi — system Day 1, 3, 7 pe polite reminder bhejega, UPI link ke saath."

- **Starter ₹999/mo** — 100 invoices/mo, auto reminders, UPI links, who-paid report
- **Pro ₹1,499/mo** — unlimited, Hindi/Tamil, Razorpay + webhook, aging report, CSV export

Target first 10 customers: your existing network — 2 distributors, 2 contractors, 2 wholesalers, 2 agencies, 2 local traders. Demo on their phone in 5 minutes: add their stuck invoice → "Run Today's Reminders" → show the gentle Tamil/Hindi message. Close on the spot.

## Config (env)

| Var | Default | Purpose |
|---|---|---|
| `PORT` | `5000` | Server port |
| `HOST` | `127.0.0.1` | Bind address (set `0.0.0.0` on a VPS) |
| `VASULI_DB` | `./data.db` | SQLite path |
| `WHATSAPP_MODE` | `mock` | mock / wa_me / twilio / meta (Settings UI overrides per business) |
| `TWILIO_*`, `META_*` | — | API credentials |
| `UPI_WEBHOOK_SECRET` | — | Shared secret for `/api/webhook/upi` |

See `.env.example`.

## Tests

```powershell
py tests/smoke_test.py
```
Starts the server on a temp DB, then verifies: health, demo login, dashboard, create client/invoice, UPI link generation, Day-1/3/7 reminder run + log, record payment, reports, CSV export.

## ☁️ Deploy online (permanent URL, free)

One-click via Render (connects to this GitHub repo, uses `render.yaml`):

**https://render.com/deploy?repo=https://github.com/Tamilselvan-1906/vasuli-assistant**

Steps: sign up at render.com with GitHub → open the link above → service name
`vasuli-assistant` → **Create Web Service**. You get a permanent
`https://vasuli-assistant-xxxx.onrender.com` URL.

- Free tier spins down when idle (first hit wakes it in ~30–60s) and the
  SQLite file is ephemeral — demo data re-seeds, real signups don't persist
  across redeploys. For production: upgrade the Render plan ($7/mo) and/or
  move to Postgres/Turso, set `WHATSAPP_MODE`, and add your custom domain.
- Any Docker/VPS host works too: `python app.py` with `PORT` + `HOST=0.0.0.0`.

## 🤝 Contributing

Contributors welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for setup (zero
pip installs — Python 3 stdlib only), project rules, and the PR process.
Starter tasks live in [docs/ROADMAP.md](docs/ROADMAP.md): owner daily digest,
Excel client import, PDF invoices, Razorpay auto payment links, Delivered/Read
tracking, Postgres migration, and Hindi/Tamil template reviews.

## Project layout

```
app.py             server: API, SQLite, scheduler (Day-1/3/7/14 engine), reports, webhook
whatsapp.py        templates EN/HI/TA + senders (mock / wa.me / Twilio / Meta)
static/index.html  SPA: Dashboard · Invoices · Clients · Reminders · Reports · Settings & Pricing
tests/smoke_test.py
```

## Roadmap to charging ₹1,499/mo for real

1. **wa.me mode for first paying customers** (this week, no approvals) → collect ₹999/mo via UPI auto-debit mandate.
2. Apply for Meta Cloud API + template approval per customer number, or one shared number with per-customer templates.
3. Razorpay Payment Links API: create link at invoice creation automatically instead of manual paste.
4. Daily 9 AM WhatsApp digest to owner: "Aaj 3 payments aaye, 2 pending hain."
5. Hosting: single ₹500/mo VPS (this app is one file + SQLite) — Phase 2: Postgres + per-tenant DB.

## Honest limitations (demo it right)

- Mock/wa.me modes don't auto-read Delivered/Read ticks — Twilio/Meta mode does delivery webhooks later.
- Single-owner login per business (no team roles yet).
- UPI link is generated, not verified — payment confirmation is manual tap or webhook.
