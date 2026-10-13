"""Inbound lead intake: RFC822 email -> normalized lead(s).

Order of attempts: (1) ADF/XML as an application/xml|text/xml attachment or as the whole/plain body,
(2) plain-text or HTML "Label: value" lead notification (best-effort, NEVER guessed: a lead needs a contact method).
Nothing here sends anything. The per-tenant address design:

    leads+<token>@<INBOUND_DOMAIN>     token = 'k' + 20 hex, secret, per tenant, rotatable
    POST /api/vin/inbound/<token>      body = raw RFC822 message (message/rfc822) or bare ADF XML (application/xml)

An email-to-webhook provider (Postmark/Mailgun/SES inbound, or our own SMTP listener) forwards raw mail to that URL.
Dealers add the address as an ADDITIONAL recipient at each lead provider; they keep their VinSolutions ADF address unchanged.
"""
import re, html, email, email.policy
from . import adf, store

INBOUND_DOMAIN = "leads.dealerbot.example"   # placeholder. Real domain + MX are a Ryder-owned setup item.
MAX_RAW = 1_000_000


def address_for(token, domain=None):
    return f"leads+{token}@{domain or INBOUND_DOMAIN}"


def _html_to_text(h):
    h = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", h)
    h = re.sub(r"(?i)</(tr|p|div|h\d|li)>|<br\s*/?>", "\n", h)
    h = re.sub(r"(?i)</t[dh]>", "\t", h)
    return html.unescape(re.sub(r"<[^>]+>", " ", h))


LABELS = {
    "first": [r"first\s*name"], "last": [r"last\s*name"], "name": [r"(?:customer\s*|full\s*)?name", r"customer"],
    "email": [r"e-?mail(?:\s*address)?"], "phone": [r"(?:cell\s*|home\s*|mobile\s*|day\s*|evening\s*)?phone(?:\s*number)?", r"cell", r"mobile"],
    "year": [r"(?:vehicle\s*)?year"], "make": [r"(?:vehicle\s*)?make"], "model": [r"(?:vehicle\s*)?model"], "trim": [r"(?:vehicle\s*)?trim"],
    "vehicle": [r"vehicle(?:\s*of\s*interest)?", r"vehicle\s*interest"], "stock": [r"stock\s*(?:#|number|no\.?)?"], "vin": [r"vin"],
    "price": [r"(?:listed|asking|certificate|offer|quoted)\s*price", r"price"], "comments": [r"(?:customer\s*)?comments?", r"message", r"notes?"],
    "type": [r"lead\s*type", r"inquiry\s*type", r"request\s*type"],
}


def _grab(text, key):
    if key == "comments":                                  # value may start on the next line(s) after "Customer Comments:"
        m = re.search(r"(?im)^[ \t>*-]*(?:(?:customer\s*)?comments?|message|notes?)[ \t]*:[ \t]*(.*)$", text)
        if m:
            rest = text[m.end():].split("\n\n")[0] if not m.group(1).strip() else ""
            return (m.group(1).strip() or rest.strip())
    for pat in LABELS[key]:
        m = re.search(rf"(?im)^[ \t>*-]*(?:{pat})[ \t]*[:\t][ \t]*(.+?)[ \t]*$", text)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return ""


def parse_text_lead(text, subject="", sender=""):
    text = text.replace("\r", "")
    first, last, name = _grab(text, "first"), _grab(text, "last"), _grab(text, "name")
    if not (first or last) and name:
        b = name.split(); first, last = (b[0], " ".join(b[1:])) if len(b) > 1 else (name, "")
    em = _grab(text, "email")
    m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", em) or re.search(r"(?im)^[^\n]*?e-?mail[^\n:]*[:\t]\s*([\w.+-]+@[\w-]+(?:\.[\w-]+)+)", text)
    email_addr = (m.group(1) if m and m.groups() else m.group(0) if m else "").lower()
    ph = adf.norm_phone(_grab(text, "phone"))
    if not (email_addr or ph):
        return None                                               # never invent a contact method
    year, make, model, trim = _grab(text, "year"), _grab(text, "make"), _grab(text, "model"), _grab(text, "trim")
    veh = _grab(text, "vehicle")
    if veh and not (year and make and model):
        m = re.match(r"(?i)^\s*(?:(new|used|certified)\s+)?((?:19|20)\d{2})\s+([A-Za-z-]+)\s+(.+?)\s*$", veh)
        if m:
            year, make, rest = m.group(2), m.group(3), m.group(4)
            model, trim = (rest.split(" ", 1) + [""])[:2] if not model else (model, trim)
    if not (first or last):
        return None
    price = re.sub(r"[^\d.]", "", _grab(text, "price"))
    src = re.sub(r"\s+", " ", (_grab(text, "type") or re.sub(r"(?i)^(new\s+)?lead\s*(from|:|-)?\s*", "", subject))).strip()
    return {"first": first[:80], "last": last[:80], "email": email_addr[:200], "phone": _grab(text, "phone")[:40], "phone10": ph, "phones": [],
            "vehicle": {"interest": "buy", "condition": "", "year": year, "make": make, "model": model, "trim": trim, "vin": _grab(text, "vin").upper(), "stock": _grab(text, "stock"),
                        "comments": "", "price": price, "price_type": ""},
            "vehicles": [], "comments": re.sub(r"\s+", " ", _grab(text, "comments"))[:4000], "timeframe": "", "request_date": "", "resend": False, "ids": [],
            "provider": re.sub(r"(?i)<.*?>|\"", "", sender.split("<")[0]).strip()[:80], "service": src[:80], "vendor": "", "format": "text"}


def parse_message(raw):
    """raw bytes/str RFC822 (or bare ADF) -> (leads, meta). Raises ValueError if nothing parseable."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "replace")
    if len(raw) > MAX_RAW:
        raise ValueError("message too large")
    head = raw[:4000].lstrip()
    if head.startswith(b"<") and adf.looks_like_adf(head.decode("utf-8", "replace")):     # bare ADF posted directly
        return adf.parse_adf(raw), {"message_id": None, "subject": "", "from": "", "format": "adf-bare"}
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    meta = {"message_id": (msg.get("Message-ID") or "").strip() or None, "subject": str(msg.get("Subject") or "")[:300], "from": str(msg.get("From") or "")[:300], "date": str(msg.get("Date") or "")}
    xml_parts, text_parts, html_parts = [], [], []
    for part in msg.walk():
        if part.is_multipart():
            continue
        ct = part.get_content_type(); fn = (part.get_filename() or "").lower()
        try:
            body = part.get_content()
        except Exception:
            continue
        if isinstance(body, bytes):
            body = body.decode("utf-8", "replace")
        if ct in ("application/xml", "text/xml") or fn.endswith(".xml") or (ct == "text/plain" and adf.looks_like_adf(body) and body.lstrip().startswith(("<?", "<adf", "<ADF"))):
            xml_parts.append(body)
        elif ct == "text/plain":
            text_parts.append(body)
        elif ct == "text/html":
            html_parts.append(body)
    for x in xml_parts + [t for t in text_parts + html_parts if adf.looks_like_adf(t)]:
        try:
            meta["format"] = "adf"
            return adf.parse_adf(x), meta
        except adf.ADFError:
            continue
    for t in text_parts + [_html_to_text(h) for h in html_parts]:
        lead = parse_text_lead(t, meta["subject"], meta["from"])
        if lead:
            meta["format"] = "text"
            return [lead], meta
    raise ValueError("no ADF and no recognizable lead fields (needs a name plus an email or phone)")


def source_label(lead, meta):
    return lead.get("provider") or re.sub(r"<.*?>|\"", "", (meta.get("from") or "").split("<")[0]).strip() or "Email"


def ingest(tid, raw, is_test=False):
    """Parse + store. Returns dict(created=[...], duplicates=n, format=...). Raises ValueError on unparseable input."""
    leads, meta = parse_message(raw)
    created, dup = [], 0
    for l in leads:
        l = dict(l); l["source"] = source_label(l, meta)
        rec, new = store.add_lead(tid, l, message_id=meta.get("message_id") if len(leads) == 1 else None, is_test=is_test)
        if new:
            created.append(rec)
            try:
                from . import platform_bridge
                pid = platform_bridge.mirror(tid, rec, is_test)
                if pid: store.update_lead(tid, rec["id"], platform_lead_id=pid)
            except Exception:
                pass
        dup += 0 if new else 1
    return {"created": created, "duplicates": dup, "format": meta.get("format"), "subject": meta.get("subject")}
