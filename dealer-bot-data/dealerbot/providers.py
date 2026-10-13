"""Delivery provider interface. OFF by default. Real providers need credentials in env vars AND DEALERBOT_SENDING_ENABLED=1.
The 'fake' provider (and the test sink used for every test lead) only writes to the outbox table: nothing leaves the box."""
import json, smtplib, ssl, urllib.request, urllib.error, urllib.parse, base64, email.message
from . import config, db, security
from .logs import log

class ProviderError(Exception):
    pass

class Provider:
    name = "none"; channel = ""
    def configured(self): return False
    def missing(self): return []
    def send(self, msg): raise ProviderError("provider not configured")

def _need(*names):
    return [n for n in names if not config.env(n)]

class SMTPProvider(Provider):
    name, channel = "smtp", "email"
    def missing(self): return _need("DEALERBOT_SMTP_HOST", "DEALERBOT_SMTP_USER", "DEALERBOT_SMTP_PASSWORD", "DEALERBOT_EMAIL_FROM")
    def configured(self): return not self.missing()
    def send(self, m):
        e = email.message.EmailMessage()
        e["From"] = m["from"]; e["To"] = m["to"]; e["Subject"] = m["subject"]
        if m.get("reply_to"): e["Reply-To"] = m["reply_to"]
        e["List-Unsubscribe"] = "<mailto:%s?subject=unsubscribe>" % m["from"].split("<")[-1].strip(">")
        e.set_content(m["body"])
        port = int(config.env("DEALERBOT_SMTP_PORT", "587"))
        with smtplib.SMTP(config.env("DEALERBOT_SMTP_HOST"), port, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(config.env("DEALERBOT_SMTP_USER"), config.env("DEALERBOT_SMTP_PASSWORD"))
            s.send_message(e)
        return {"provider_id": e["Message-ID"] or ""}

def _post(url, headers, payload, timeout=20, form=False):
    data = urllib.parse.urlencode(payload).encode() if form else json.dumps(payload).encode()
    h = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"}
    h.update(headers)
    req = urllib.request.Request(url, data, h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}"), r.headers
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code}: {e.read().decode()[:200]}")
    except urllib.error.URLError as e:
        raise ProviderError(f"network: {e.reason}")

class ResendProvider(Provider):
    name, channel = "resend", "email"
    def missing(self): return _need("DEALERBOT_RESEND_API_KEY", "DEALERBOT_EMAIL_FROM")
    def configured(self): return not self.missing()
    def send(self, m):
        payload = {"from": m["from"], "to": [m["to"]], "subject": m["subject"], "text": m["body"]}
        if m.get("reply_to"): payload["reply_to"] = m["reply_to"]
        j, _ = _post("https://api.resend.com/emails", {"Authorization": "Bearer " + config.env("DEALERBOT_RESEND_API_KEY")}, payload)
        return {"provider_id": j.get("id", "")}

class SendGridProvider(Provider):
    name, channel = "sendgrid", "email"
    def missing(self): return _need("DEALERBOT_SENDGRID_API_KEY", "DEALERBOT_EMAIL_FROM")
    def configured(self): return not self.missing()
    def send(self, m):
        payload = {"personalizations": [{"to": [{"email": m["to"]}]}], "from": {"email": m["from"].split("<")[-1].strip(">")},
                   "subject": m["subject"], "content": [{"type": "text/plain", "value": m["body"]}]}
        if m.get("reply_to"): payload["reply_to"] = {"email": m["reply_to"]}
        _, h = _post("https://api.sendgrid.com/v3/mail/send", {"Authorization": "Bearer " + config.env("DEALERBOT_SENDGRID_API_KEY")}, payload)
        return {"provider_id": h.get("X-Message-Id", "")}

class TwilioProvider(Provider):
    name, channel = "twilio", "sms"
    def missing(self): return _need("DEALERBOT_TWILIO_ACCOUNT_SID", "DEALERBOT_TWILIO_AUTH_TOKEN") + (
        [] if (config.env("DEALERBOT_TWILIO_FROM") or config.env("DEALERBOT_TWILIO_MESSAGING_SERVICE_SID")) else ["DEALERBOT_TWILIO_FROM or DEALERBOT_TWILIO_MESSAGING_SERVICE_SID"])
    def configured(self): return not self.missing()
    def send(self, m):
        sid, tok = config.env("DEALERBOT_TWILIO_ACCOUNT_SID"), config.env("DEALERBOT_TWILIO_AUTH_TOKEN")
        payload = {"To": m["to"], "Body": m["body"]}
        if config.env("DEALERBOT_TWILIO_MESSAGING_SERVICE_SID"): payload["MessagingServiceSid"] = config.env("DEALERBOT_TWILIO_MESSAGING_SERVICE_SID")
        else: payload["From"] = config.env("DEALERBOT_TWILIO_FROM")
        auth = base64.b64encode(f"{sid}:{tok}".encode()).decode()
        j, _ = _post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", {"Authorization": "Basic " + auth}, payload, form=True)
        return {"provider_id": j.get("sid", "")}

class FakeSink(Provider):
    """Writes to the outbox table. Used for test leads always, and for everything when the fake provider is selected."""
    name = "test-outbox"
    def __init__(self, channel): self.channel = channel
    def configured(self): return True
    def send(self, m):
        oid = security.new_id("o_")
        db.run("INSERT INTO outbox(id,tenant_id,lead_id,draft_id,channel,to_addr,subject,body,at,sink) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (oid, m["tenant_id"], m.get("lead_id"), m.get("draft_id"), self.channel, m["to"], m.get("subject", ""), m["body"], config.now(), "test-outbox"))
        return {"provider_id": oid}

EMAIL = {"smtp": SMTPProvider, "resend": ResendProvider, "sendgrid": SendGridProvider}
SMS = {"twilio": TwilioProvider}

def resolve(channel, is_test):
    """Return (provider|None, reason). Real deliveries need provider creds + DEALERBOT_SENDING_ENABLED. Test leads never leave the box."""
    if is_test:
        return FakeSink(channel), "test lead: goes to the test outbox only"
    sel = config.email_provider() if channel == "email" else config.sms_provider()
    if sel == "fake":
        return FakeSink(channel), "test outbox provider selected"
    if not sel:
        return None, f"no {channel} provider configured"
    cls = (EMAIL if channel == "email" else SMS).get(sel)
    if not cls:
        return None, f"unknown {channel} provider '{sel}'"
    p = cls()
    if not p.configured():
        return None, "missing credentials: " + ", ".join(p.missing())
    if not config.sending_enabled():
        return None, "real sending is switched off (DEALERBOT_SENDING_ENABLED is not set)"
    return p, "ok"

def status():
    out = {}
    for ch in ("email", "sms"):
        sel = config.email_provider() if ch == "email" else config.sms_provider()
        if not sel:
            out[ch] = {"state": "requires_setup", "provider": None, "detail": f"No {ch} provider configured"}
        elif sel == "fake":
            out[ch] = {"state": "test_outbox", "provider": "test-outbox", "detail": "Messages go to a test outbox. Nothing is delivered to shoppers."}
        else:
            cls = (EMAIL if ch == "email" else SMS).get(sel)
            if not cls:
                out[ch] = {"state": "requires_setup", "provider": sel, "detail": f"Unknown provider '{sel}'"}; continue
            p = cls()
            if p.missing():
                out[ch] = {"state": "requires_setup", "provider": sel, "detail": "Missing credentials: " + ", ".join(p.missing())}
            elif not config.sending_enabled():
                out[ch] = {"state": "requires_setup", "provider": sel, "detail": "Credentials present but real sending is switched off"}
            else:
                out[ch] = {"state": "connected", "provider": sel, "detail": "Live delivery on (manager approval still required for every message)"}
    return out
