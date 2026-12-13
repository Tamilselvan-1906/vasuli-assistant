"""WhatsApp sending for Vasuli Assistant.

Modes (pick via WHATSAPP_MODE env or Settings UI):
  mock    - default. Logs the message as "simulated sent". Perfect for demo/sales.
  wa_me   - returns a wa.me deep link; owner taps once from his own WhatsApp.
            Works today with ZERO API approval. This is how you onboard day 1.
  twilio  - real sends via Twilio WhatsApp API (needs account + approved sender).
  meta    - real sends via Meta Cloud API (free tier, needs template approval
            for business-initiated messages outside a 24h window).

Only the stdlib urllib is used, so there are no pip dependencies.
"""
import base64
import json
import os
import urllib.parse
import urllib.request
import urllib.error


def normalize_phone(phone: str) -> str:
    """Return digits only, with country code 91 for Indian numbers."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if digits.startswith("91") and len(digits) == 12:
        return digits
    if len(digits) == 10:
        return "91" + digits
    return digits


# ---------------------------------------------------------------- templates
# Tone escalates gently: the *system* asks, not the owner. That is the whole
# point of the product -- Indian MSME owners feel shy asking twice.

def build_message(lang: str, stage: str, ctx: dict) -> str:
    """ctx: business, client, invoice_no, amount (str), due_date, upi_link, days_overdue"""
    lang = (lang or "en").lower()
    if lang.startswith("ta"):
        T = {
            "pre": (
                "Vanakkam {client} 🙏\n{business} — {invoice} invoice (₹{amount}) udane due aagudhu "
                "({due}). UPI link: {upi}\nPayment mudicha udane confirm pannunga. Nandri!"
            ),
            "gentle": (
                "Vanakkam {client} 🙏\n{business} vazhiya oru chinna reminder: {invoice} invoice-ku "
                "₹{amount} payment pending irukku. UPI link: {upi}\nKonjam check panni pay panna veikumaa? "
                "Adhukulla paid-na indha message-a ignore pannunga. Nandri!"
            ),
            "friendly": (
                "Vanakkam {client},\n{business} system-la irundhu reminder: {invoice} (₹{amount}) "
                "innum varala. UPI link handy-a: {upi}\nInnaikku pay panna mudinja romba helpful-a irukkum — "
                "our working capital-ku romba mukkiyam. Nandri!"
            ),
            "firm": (
                "{client} avargale,\n{business}-oda {invoice} invoice (₹{amount}) {days} naal overdue. "
                "UPI link: {upi}\nIndha vaaram payment confirm panna veikumaa? Illa-na naanga accounts team-a "
                "theva pattu contact panna vendi varum. Oru update kudunga please."
            ),
            "final": (
                "{client} avargale,\n{business}-oda pending ₹{amount} ({invoice}) {days} naal overdue. "
                "Final reminder: {upi}\nPayment varra varaikkum adutha supply/order hold panna vendi varalam. "
                "Innaikku pesalama — enna problem-nu sollunga, solve panna try pandrom."
            ),
        }
    elif lang.startswith("hi"):
        T = {
            "pre": (
                "Namaste {client} 🙏\n{business} — {invoice} ka ₹{amount} kal due hai ({due}). "
                "UPI link: {upi}\nBhugtan hote hi confirm kar dijiega. Dhanyavaad!"
            ),
            "gentle": (
                "Namaste {client} 🙏\n{business} ki taraf se chhota sa reminder: {invoice} me ₹{amount} "
                "payment pending hai. UPI link: {upi}\nKripya dekh kar bhugtan kar dijiega. "
                "Agar pehle hi kar diya hai to is message ko ignore kar dijiega. Dhanyavaad!"
            ),
            "friendly": (
                "Namaste {client},\n{business} system se reminder: {invoice} (₹{amount}) abhi tak nahi mila. "
                "UPI link: {upi}\nAaj bhugtan ho jaye to bahut madad milegi. Dhanyavaad!"
            ),
            "firm": (
                "{client} ji,\n{business} ka {invoice} (₹{amount}) {days} din se overdue hai. UPI link: {upi}\n"
                "Kripya is hafte confirm kar dijiega, warna humein accounts team se sampark karna padega. "
                "Ek update de dijiega please."
            ),
            "final": (
                "{client} ji,\n{business} ka bakaya ₹{amount} ({invoice}) {days} din overdue hai. "
                "Aakhri reminder: {upi}\nBhugtan aane tak agla supply/order rokna pad sakta hai. "
                "Aaj baat kar lein — dikkat batayein, hal nikaalne ki koshish karenge."
            ),
        }
    else:  # English (default)
        T = {
            "pre": (
                "Namaste {client} 🙏\n{business} — Invoice {invoice} for ₹{amount} is due tomorrow ({due}). "
                "Pay here via UPI: {upi}\nPlease confirm once paid. Thank you!"
            ),
            "gentle": (
                "Namaste {client} 🙏\nA gentle reminder from {business}: Invoice {invoice} of ₹{amount} "
                "is pending. Pay via UPI: {upi}\nPlease check when you get a moment. "
                "If already paid, please ignore this message. Thank you!"
            ),
            "friendly": (
                "Namaste {client},\nReminder from {business}: Invoice {invoice} (₹{amount}) is still unpaid. "
                "UPI link: {upi}\nPaying today would really help our cash flow. Thank you!"
            ),
            "firm": (
                "Dear {client},\nInvoice {invoice} from {business} for ₹{amount} is now {days} days overdue. "
                "Pay via UPI: {upi}\nPlease confirm payment this week, or our accounts team will have to "
                "follow up directly. An update would be appreciated."
            ),
            "final": (
                "Dear {client},\nFinal reminder: ₹{amount} for Invoice {invoice} ({business}) is "
                "{days} days overdue. Pay here: {upi}\nWe may need to hold the next supply/order until this "
                "is cleared. Please talk to us today — tell us the problem, we will try to solve it together."
            ),
        }
    return T.get(stage, T["gentle"]).format(**ctx)


def wa_me_link(phone: str, message: str) -> str:
    return "https://wa.me/" + normalize_phone(phone) + "?text=" + urllib.parse.quote(message)


# ---------------------------------------------------------------- sending
def _post_json(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def _twilio_send(phone: str, message: str, cfg: dict) -> tuple:
    sid = cfg.get("twilio_sid") or os.environ.get("TWILIO_ACCOUNT_SID", "")
    token = cfg.get("twilio_token") or os.environ.get("TWILIO_AUTH_TOKEN", "")
    sender = cfg.get("twilio_from") or os.environ.get("TWILIO_WHATSAPP_FROM", "")
    if not (sid and token and sender):
        return False, "", "Twilio not configured (set TWILIO_* env or Settings)"
    data = urllib.parse.urlencode(
        {
            "From": sender if sender.startswith("whatsapp:") else f"whatsapp:{sender}",
            "To": "whatsapp:+" + normalize_phone(phone),
            "Body": message,
        }
    ).encode()
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data=data,
        headers={"Authorization": f"Basic {auth}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8") or "{}")
    return True, body.get("sid", ""), ""


def _meta_send(phone: str, message: str, cfg: dict) -> tuple:
    token = cfg.get("meta_token") or os.environ.get("META_WHATSAPP_TOKEN", "")
    phone_id = cfg.get("meta_phone_id") or os.environ.get("META_PHONE_ID", "")
    if not (token and phone_id):
        return False, "", "Meta Cloud API not configured (set META_* env or Settings)"
    body = _post_json(
        f"https://graph.facebook.com/v21.0/{phone_id}/messages",
        {
            "messaging_product": "whatsapp",
            "to": normalize_phone(phone),
            "type": "text",
            "text": {"body": message},
        },
        {"Authorization": f"Bearer {token}"},
    )
    msgs = body.get("messages") or []
    return True, (msgs[0].get("id", "") if msgs else ""), ""


def configured_mode(user_settings: dict) -> str:
    mode = (user_settings or {}).get("whatsapp_mode") or os.environ.get("WHATSAPP_MODE", "mock")
    mode = mode.lower().strip()
    return mode if mode in ("mock", "wa_me", "twilio", "meta") else "mock"


def send_message(phone: str, message: str, user_settings: dict = None) -> dict:
    """Returns {ok, channel, provider_id, error, wa_me_link, mode}."""
    cfg = user_settings or {}
    mode = configured_mode(cfg)
    out = {"ok": False, "channel": "", "provider_id": "", "error": "", "wa_me_link": wa_me_link(phone, message), "mode": mode}
    try:
        if mode == "mock":
            out.update(ok=True, channel="whatsapp_mock", provider_id="mock-" + normalize_phone(phone))
        elif mode == "wa_me":
            # Nothing is actually delivered until the owner taps the link and
            # presses Send in WhatsApp. We log it as queued_for_owner.
            out.update(ok=True, channel="wa_me", provider_id="")
        elif mode == "twilio":
            ok, pid, err = _twilio_send(phone, message, cfg)
            out.update(ok=ok, channel="whatsapp_twilio", provider_id=pid, error=err)
        elif mode == "meta":
            ok, pid, err = _meta_send(phone, message, cfg)
            out.update(ok=ok, channel="whatsapp_meta", provider_id=pid, error=err)
    except urllib.error.HTTPError as e:
        try:
            err = e.read().decode("utf-8")[:300]
        except Exception:
            err = str(e)
        out["error"] = f"HTTP {e.code}: {err}"
    except Exception as e:  # network etc.
        out["error"] = str(e)
    return out
