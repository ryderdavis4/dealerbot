"""Communication provider adapters: Twilio SMS, Twilio Voice, SendGrid Email. BUILT BUT DISABLED.
There are no provider accounts yet, so every adapter reports "Not connected" and send() refuses before any network call.
Enabling needs ALL of: credentials in the server environment (never in the database or the browser), DEALERBOT_COMMS_<NAME>=1,
DEALERBOT_SENDING_ENABLED=1, a passed end-to-end test recorded by an admin, and the per-category permission tier.
HTTP is injectable (transport) so the sandbox tests exercise the exact request each adapter would make, with no network."""
import base64, hashlib, hmac, json, urllib.parse, urllib.request
from .. import config

class NotConnected(Exception):
    pass

def _urllib_transport(method, url, headers, body, timeout=20):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, dict(r.headers), r.read()

class Adapter:
    name = channel = ""
    env = ()
    docs = ""
    def __init__(self, transport=None, environ=None):
        self.transport = transport or _urllib_transport
        self.environ = environ if environ is not None else None
    def _e(self, k):
        return (self.environ or {}).get(k, "") if self.environ is not None else config.env(k)
    def missing(self):
        return [k for k in self.env if not self._e(k)]
    def switched_on(self):
        return self._e("DEALERBOT_COMMS_" + self.name.upper()) in ("1", "true", "yes") and self._e("DEALERBOT_SENDING_ENABLED") in ("1", "true", "yes")
    def status(self):
        miss = self.missing()
        if miss:
            return {"state": "not_connected", "label": "Not connected", "provider": self.name, "channel": self.channel, "missing": miss, "docs": self.docs}
        if not self.switched_on():
            return {"state": "not_connected", "label": "Not connected", "provider": self.name, "channel": self.channel, "missing": [],
                    "detail": "Credentials present but sending is switched off", "docs": self.docs}
        return {"state": "connected", "label": "Connected (sandbox-tested only until an end-to-end test passes)", "provider": self.name, "channel": self.channel, "docs": self.docs}
    def _guard(self, sandbox):
        if sandbox:
            return
        if self.missing() or not self.switched_on():
            raise NotConnected(f"{self.name} is not connected: nothing was sent")

class TwilioSMS(Adapter):
    name, channel = "twilio_sms", "sms"
    env = ("DEALERBOT_TWILIO_ACCOUNT_SID", "DEALERBOT_TWILIO_AUTH_TOKEN", "DEALERBOT_TWILIO_MESSAGING_SERVICE_SID")
    docs = "https://www.twilio.com/docs/messaging/api/message-resource"
    def build(self, to, body, status_callback=None):
        sid = self._e("DEALERBOT_TWILIO_ACCOUNT_SID") or "AC_SANDBOX"
        tok = self._e("DEALERBOT_TWILIO_AUTH_TOKEN") or "sandbox"
        form = {"To": to, "Body": body, "MessagingServiceSid": self._e("DEALERBOT_TWILIO_MESSAGING_SERVICE_SID") or "MG_SANDBOX"}
        if status_callback: form["StatusCallback"] = status_callback
        auth = base64.b64encode(f"{sid}:{tok}".encode()).decode()
        return ("POST", f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                {"Authorization": "Basic " + auth, "Content-Type": "application/x-www-form-urlencoded"}, urllib.parse.urlencode(form).encode())
    def send(self, to, body, sandbox=False, **kw):
        self._guard(sandbox)
        code, hdrs, raw = self.transport(*self.build(to, body, kw.get("status_callback")))
        if code >= 300: raise RuntimeError(f"Twilio HTTP {code}")
        return {"provider_id": json.loads(raw or b"{}").get("sid", ""), "status": json.loads(raw or b"{}").get("status")}

class TwilioVoice(Adapter):
    name, channel = "twilio_voice", "voice"
    env = ("DEALERBOT_TWILIO_ACCOUNT_SID", "DEALERBOT_TWILIO_AUTH_TOKEN", "DEALERBOT_TWILIO_VOICE_FROM")
    docs = "https://www.twilio.com/docs/voice/api/call-resource"
    def build(self, to, twiml_url):
        sid = self._e("DEALERBOT_TWILIO_ACCOUNT_SID") or "AC_SANDBOX"
        tok = self._e("DEALERBOT_TWILIO_AUTH_TOKEN") or "sandbox"
        form = {"To": to, "From": self._e("DEALERBOT_TWILIO_VOICE_FROM") or "+15005550006", "Url": twiml_url}
        auth = base64.b64encode(f"{sid}:{tok}".encode()).decode()
        return ("POST", f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
                {"Authorization": "Basic " + auth, "Content-Type": "application/x-www-form-urlencoded"}, urllib.parse.urlencode(form).encode())
    def call(self, to, twiml_url, sandbox=False):
        self._guard(sandbox)
        code, hdrs, raw = self.transport(*self.build(to, twiml_url))
        if code >= 300: raise RuntimeError(f"Twilio HTTP {code}")
        return {"provider_id": json.loads(raw or b"{}").get("sid", "")}

class SendGridEmail(Adapter):
    name, channel = "sendgrid", "email"
    env = ("DEALERBOT_SENDGRID_API_KEY", "DEALERBOT_EMAIL_FROM")
    docs = "https://www.twilio.com/docs/sendgrid/api-reference/mail-send/mail-send"
    def build(self, to, subject, body, reply_to=None, idem=None):
        payload = {"personalizations": [{"to": [{"email": to}]}], "from": {"email": (self._e("DEALERBOT_EMAIL_FROM") or "sandbox@example.invalid").split("<")[-1].strip(">")},
                   "subject": subject, "content": [{"type": "text/plain", "value": body}]}
        if reply_to: payload["reply_to"] = {"email": reply_to}
        if idem: payload["custom_args"] = {"dealerbot_idem": idem}
        return ("POST", "https://api.sendgrid.com/v3/mail/send",
                {"Authorization": "Bearer " + (self._e("DEALERBOT_SENDGRID_API_KEY") or "SG.sandbox"), "Content-Type": "application/json"}, json.dumps(payload).encode())
    def send(self, to, subject, body, sandbox=False, **kw):
        self._guard(sandbox)
        code, hdrs, raw = self.transport(*self.build(to, subject, body, kw.get("reply_to"), kw.get("idem")))
        if code != 202: raise RuntimeError(f"SendGrid HTTP {code}")
        return {"provider_id": hdrs.get("X-Message-Id", "")}

def twilio_signature_ok(auth_token, url, params, signature):
    """Verify X-Twilio-Signature on inbound webhooks (HMAC-SHA1 over URL + sorted POST params, base64)."""
    data = url + "".join(k + v for k, v in sorted(params.items()))
    want = base64.b64encode(hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(want, signature or "")

def sendgrid_event_signature_ok(public_key_b64, signature_b64, timestamp, payload_bytes):
    """Verify SendGrid Signed Event Webhook (ECDSA P-256 / SHA-256 over timestamp + raw body)."""
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        key = serialization.load_der_public_key(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(signature_b64), timestamp.encode() + payload_bytes, ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:
        return False

ADAPTERS = (TwilioSMS, TwilioVoice, SendGridEmail)

def status():
    return {a.name: a().status() for a in ADAPTERS}

PREREQS = {
    "twilio_sms": ["Twilio account (upgraded, not trial) and its Account SID + Auth Token (or an API key SID/secret)",
                   "A Messaging Service SID with a US number",
                   "US A2P 10DLC brand and campaign registration approved for the dealership's use case (or toll-free verification)",
                   "Opt-out handling (STOP/HELP) confirmed and documented text consent on each lead"],
    "twilio_voice": ["Twilio account + a voice-capable number",
                     "A TwiML endpoint and call-recording / disclosure policy reviewed for each state (two-party consent states)",
                     "Written decision on whether AI voice is allowed at all (TCPA rules on artificial voices)"],
    "sendgrid": ["SendGrid API key with Mail Send permission only",
                 "Domain authentication (SPF/DKIM) for the dealership's sending domain, and a verified sender",
                 "A physical postal address and unsubscribe in every marketing email (CAN-SPAM)",
                 "Signed Event Webhook public key, to verify delivery/bounce/unsubscribe events"],
}
