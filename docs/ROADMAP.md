# Roadmap — contributor tasks

Legend: 🟢 good first issue · 🟡 medium · 🔴 needs discussion first.
Pricing target: ₹999/mo Starter · ₹1,499/mo Pro for MSMEs (distributors,
agencies, contractors, wholesalers).

## Core product

- 🟢 **Daily 9 AM owner digest** — one WhatsApp/email summary: "3 payments received, 2 pending, 1 at Day-7 stage".
- 🟢 **Excel/CSV import clients** — bulk-add clients from a spreadsheet (name, WhatsApp number, city, language).
- 🟢 **PDF invoice** — print/download a GST-ready invoice from the invoice view.
- 🟡 **Razorpay Payment Links API** — auto-create a payment link at invoice creation (today: manual paste or UPI link).
- 🟡 **Delivered/Read tracking** — webhook endpoints for Twilio/Meta delivery + read receipts → reminder log status.
- 🟡 **Meta utility-template mode** — send Day-1/3/7/14 as approved utility templates (payment reminders) instead of free-form text.
- 🟡 **Snooze / promise-to-pay** — client replies "paying Friday" → pause reminders until that date.
- 🔴 **Postgres migration** — replace SQLite for multi-business hosting; keep a one-command local dev path.
- 🔴 **Team roles** — owner / accountant / staff permissions.

## Templates & languages

- 🟢 Native-speaker review of Hindi (Devanagari) and Tamil reminder templates.
- 🟢 Add Telugu toggle? (same 4 tones: pre / gentle / friendly / firm / final)
- 🟢 Template preview screen in Settings — pick client, see all 5 messages before sending.

## Ops / production

- 🟢 One-command deploy script (VPS + Caddy/Nginx + HTTPS) + backup of `data.db`.
- 🟡 Dockerfile (stdlib app — keep image tiny).
- 🟡 Subscription billing (Razorpay subscriptions / UPI autopay) enforcing plan limits: Starter 100 invoices/mo.
- 🔴 Multi-tenant hardening: rate limits, session expiry, audit log.

## Release checklist for a new deployment

- [ ] Change demo credentials / create your real account
- [ ] Set your real UPI ID in Settings
- [ ] Pick WhatsApp mode: `mock` → `wa_me` (works today) → `twilio`/`meta` (needs API keys)
- [ ] `py tests/smoke_test.py` passes
