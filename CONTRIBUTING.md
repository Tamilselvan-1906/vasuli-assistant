# Contributing to Vasuli Assistant 💰

Thanks for helping Indian MSMEs get paid on time! This project is built for
distributors, agencies, contractors, and wholesalers who send an invoice and
then wait 60 days — the owner feels shy to ask again, so the *system* asks
politely (Day 1 → 3 → 7 → 14), with a UPI link attached.

## Quick start (no installs beyond Python 3)

```powershell
py app.py            # Windows — opens http://127.0.0.1:5000
python3 app.py       # Mac/Linux
```

Login with the seeded demo account: `demo@vasuli.in` / `demo123`
(or click **View Demo**). A fresh `data.db` (SQLite) is created on first run.

Run the tests before/after your change:

```powershell
py tests/smoke_test.py
```

## Project rules (please keep them)

1. **Zero pip dependencies.** The whole app is Python stdlib (`http.server`,
   `sqlite3`, `urllib`). If you need a library, open an issue first.
2. **One-file backend** (`app.py`) + one sender module (`whatsapp.py`) +
   one-page UI (`static/index.html`). Keep changes small and focused.
3. **Never commit** `data.db`, `.env`, real phone numbers, real UPI IDs, API
   tokens, or customer data. Demo/seeded data only (see `.gitignore`).
4. **Templates matter:** WhatsApp reminder text exists in English, Hindi, and
   Tamil (`whatsapp.py > build_message`). If you change one language, update
   all three tones (gentle → friendly → firm → final).
5. Money is integer rupees in the UI; `amount_paid` can be partial. Status is
   derived (`paid / partial / overdue / pending`) — don't store a status flag
   without updating `invoice_view()`.

## Good first issues

See [docs/ROADMAP.md](docs/ROADMAP.md) — labelled starter tasks:
Postgres migration, Razorpay payment-link auto-creation, daily owner digest,
Delivered/Read webhook tracking, Excel client import, PDF invoices,
template translations review, mobile UI polish.

## Pull requests

1. Fork → branch `feat/<short-name>` or `fix/<short-name>`
2. Keep the diff focused; update `README.md` if behaviour/setup changes
3. `py tests/smoke_test.py` must pass (add a check if you add an endpoint)
4. Describe *how you tested it* (screenshots welcome)

## Reporting bugs / requesting features

Use the issue templates. Include: OS, Python version, steps to reproduce,
and (for UI) a screenshot. Redact phone numbers/UPI IDs.

## License

MIT (see `LICENSE`). By contributing you agree your contribution is
licensed under the same terms.
