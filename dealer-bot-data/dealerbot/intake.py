"""Lead intake parsers: ADF/XML, JSON webhooks, inbound email. Pure functions: bytes in, normalized dict out.
Nothing here touches the network or the database."""
import re, json, email, email.policy, email.utils, html
import xml.etree.ElementTree as ET
from .security import clean_text, clean_email, clean_phone, Invalid

MAX_COMMENTS = 4000
SOURCES = {"cargurus": "CarGurus", "autotrader": "Autotrader", "cars.com": "Cars.com", "carscom": "Cars.com", "truecar": "TrueCar",
           "facebook": "Facebook", "meta": "Facebook", "instagram": "Facebook", "kbb": "Kelley Blue Book", "kelley": "Kelley Blue Book",
           "edmunds": "Edmunds", "carfax": "CARFAX", "dealeron": "Website", "dealer.com": "Website", "website": "Website",
           "phone": "Phone", "google": "Google", "cargurus.com": "CarGurus", "autotrader.com": "Autotrader", "truecar.com": "TrueCar"}

def canon_source(s):
    s = (s or "").strip()
    low = s.lower()
    for k, v in SOURCES.items():
        if k in low:
            return v
    return clean_text(s, "source", 60) or "Other"

def _txt(el):
    return (el.text or "").strip() if el is not None else ""

# ---------------------------------------------------------------------------------------------------------
# ADF / XML
# ---------------------------------------------------------------------------------------------------------
def parse_adf(data):
    """Parse an ADF 1.0 lead. Rejects DTDs/entities outright (XXE / entity-expansion safe)."""
    if isinstance(data, str):
        data = data.encode("utf-8", "replace")
    if len(data) > 200_000:
        raise Invalid("ADF body too large")
    up = data.upper()
    if b"<!DOCTYPE" in up or b"<!ENTITY" in up:
        raise Invalid("ADF: DOCTYPE/ENTITY declarations are not allowed")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        # real-world ADF (including the ADF 1.0 spec's own sample) uses <?ADF VERSION "1.0"?> / <?XML VERSION "1.0"?> headers,
        # upper-case tags and bare attribute values: normalize like the CRM-side parser, then retry once (entities stay rejected)
        try:
            from .integrations.vinsolutions.adf import _prep
            root = ET.fromstring(_prep(data).encode("utf-8"))
        except Exception:
            raise Invalid(f"ADF: XML parse error: {str(e)[:80]}")
    if root.tag.lower() != "adf":
        raise Invalid("ADF: root element must be <adf>")
    p = root.find("prospect")
    if p is None:
        raise Invalid("ADF: missing <prospect>")
    cust = p.find("customer")
    if cust is None:
        raise Invalid("ADF: missing <customer>")
    contact = cust.find("contact")
    first = last = full = ""
    if contact is not None:
        for n in contact.findall("name"):
            part = (n.get("part") or "full").lower()
            if part == "first": first = _txt(n)
            elif part == "last": last = _txt(n)
            elif part == "full": full = _txt(n)
        if not (first or last) and full:
            bits = full.split()
            first, last = bits[0], " ".join(bits[1:])
    em = ""
    ph = ""
    if contact is not None:
        for e in contact.findall("email"):
            em = em or _txt(e)
        for t in contact.findall("phone"):
            ph = ph or _txt(t)
    veh = p.find("vehicle")
    vehicle = {}
    if veh is not None:
        for k in ("year", "make", "model", "trim", "vin", "stock"):
            v = _txt(veh.find(k))
            if v: vehicle[k] = v
        vehicle["interest"] = veh.get("interest") or ""
        vehicle["condition"] = veh.get("status") or ""
    comments = _txt(cust.find("comments"))
    tf = cust.find("timeframe")
    timeframe = _txt(tf.find("description")) if tf is not None and tf.find("description") is not None else (_txt(tf) if tf is not None else "")
    src = ""
    vendor = p.find("vendor")
    prov = p.find("provider")
    if prov is not None:
        src = _txt(prov.find("name")) or _txt(prov.find("service"))
    if not src and vendor is not None:
        src = _txt(vendor.find("vendorname"))
    trade = ""
    for tv in p.findall("vehicle"):
        if (tv.get("interest") or "").lower() == "trade-in":
            trade = " ".join(filter(None, [_txt(tv.find("year")), _txt(tv.find("make")), _txt(tv.find("model"))]))
    if veh is not None and (veh.get("interest") or "").lower() == "trade-in":
        # first vehicle is the trade; look for a buy vehicle
        buys = [v for v in p.findall("vehicle") if (v.get("interest") or "").lower() in ("buy", "lease", "")]
        if buys:
            vehicle = {k: _txt(buys[0].find(k)) for k in ("year", "make", "model", "trim", "vin", "stock") if _txt(buys[0].find(k))}
    lead = {"first": first, "last": last, "email": em, "phone": ph, "vehicle": vehicle, "comments": comments, "timeframe": timeframe,
            "source": src or "ADF lead", "trade": trade, "sms_consent": False, "sms_consent_text": ""}   # ADF has no consent field: unknown == no
    return normalize(lead)

# ---------------------------------------------------------------------------------------------------------
# JSON webhook
# ---------------------------------------------------------------------------------------------------------
def _pick(d, *keys):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return ""

def parse_json_lead(obj):
    if not isinstance(obj, dict):
        raise Invalid("JSON object expected")
    cust = obj.get("customer") if isinstance(obj.get("customer"), dict) else obj
    first = _pick(cust, "first_name", "firstName", "first", "fname")
    last = _pick(cust, "last_name", "lastName", "last", "lname")
    full = _pick(cust, "name", "full_name", "fullName")
    if not (first or last) and isinstance(full, str) and full.strip():
        bits = full.split()
        first, last = bits[0], " ".join(bits[1:])
    v = obj.get("vehicle") if isinstance(obj.get("vehicle"), dict) else {}
    vehicle = {}
    for k, alts in (("year", ("year",)), ("make", ("make",)), ("model", ("model",)), ("trim", ("trim",)),
                    ("vin", ("vin",)), ("stock", ("stock", "stock_number", "stockNumber"))):
        val = _pick(v, *alts) or _pick(obj, *("vehicle_" + a for a in alts))
        if val != "":
            vehicle[k] = str(val)
    consent = obj.get("sms_consent", obj.get("smsConsent", obj.get("consent_to_text", False)))
    lead = {"first": first, "last": last, "email": _pick(cust, "email", "email_address"), "phone": _pick(cust, "phone", "phone_number", "mobile"),
            "vehicle": vehicle, "comments": _pick(obj, "comments", "message", "notes", "comment"), "timeframe": _pick(obj, "timeframe"),
            "source": _pick(obj, "source", "provider", "lead_source") or "Webhook", "trade": _pick(obj, "trade", "trade_in"),
            "sms_consent": consent is True or (isinstance(consent, str) and consent.lower() in ("true", "yes", "1")),
            "sms_consent_text": _pick(obj, "sms_consent_text", "consent_text", "smsConsentText"),
            "external_id": _pick(obj, "id", "lead_id", "external_id")}
    return normalize(lead)

def normalize(l):
    """Validate + clamp a parsed lead. A lead needs a way to reach the shopper (email or phone) or at least a name+comments."""
    out = {}
    out["first"] = clean_text(l.get("first"), "first name", 60)
    out["last"] = clean_text(l.get("last"), "last name", 60)
    try:
        out["email"] = clean_email(l.get("email"), "email", required=False)
    except Invalid:
        out["email"] = ""; l["_bad_email"] = True
    try:
        out["phone"] = clean_phone(l.get("phone"))
    except Invalid:
        out["phone"] = ""
    v = l.get("vehicle") or {}
    out["vehicle"] = {k: clean_text(str(v.get(k, "")), k, 60) for k in ("year", "make", "model", "trim", "vin", "stock", "condition", "interest") if v.get(k)}
    out["comments"] = clean_text(html.unescape(str(l.get("comments") or "")), "comments", MAX_COMMENTS, multiline=True)
    out["timeframe"] = clean_text(str(l.get("timeframe") or ""), "timeframe", 80)
    out["trade"] = clean_text(str(l.get("trade") or ""), "trade", 120)
    out["source"] = canon_source(str(l.get("source") or ""))
    out["sms_consent"] = bool(l.get("sms_consent"))
    out["sms_consent_text"] = clean_text(str(l.get("sms_consent_text") or ""), "consent text", 500)
    out["external_id"] = clean_text(str(l.get("external_id") or ""), "external id", 80)
    out["lang"] = "es" if re.search(r"[¿¡]|\b(gracias|quisiera|tienen|hola|disponible|prueba de manejo|español)\b", out["comments"], re.I) else "en"
    if not out["email"] and not out["phone"]:
        raise Invalid("lead needs at least a valid email or a 10-digit phone number")
    if not (out["first"] or out["last"] or out["email"]):
        raise Invalid("lead needs a name or email")
    return out

# ---------------------------------------------------------------------------------------------------------
# Inbound email -> lead (stub that can be pointed at an inbox)
# ---------------------------------------------------------------------------------------------------------
AUTO_HDRS = ("auto-submitted", "x-autoreply", "x-autorespond", "precedence")

def _body_text(msg):
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    t = body.get_content()
    if body.get_content_type() == "text/html":
        t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t)
        t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return t

def _find_adf(msg, text):
    for part in msg.walk():
        ct = part.get_content_type()
        fn = (part.get_filename() or "").lower()
        if ct in ("text/xml", "application/xml") or fn.endswith(".xml"):
            try:
                return part.get_content()
            except Exception:
                continue
    m = re.search(r"(<\?xml.*?)?<adf>.*?</adf>", text or "", re.S | re.I)
    return m.group(0) if m else None

LABELS = {"first": r"first\s*name", "last": r"last\s*name", "name": r"(?:customer\s*|full\s*)?name", "email": r"e-?mail(?:\s*address)?",
          "phone": r"(?:phone|mobile|cell)(?:\s*(?:number|no\.?))?", "vehicle": r"(?:vehicle|interested in|vehicle of interest)",
          "stock": r"stock\s*(?:#|number|no\.?)?", "vin": r"vin", "comments": r"(?:comments?|message|notes?|customer comments?)"}

def parse_email(raw):
    """raw: bytes of an RFC-822 message. Returns dict(kind='lead'|'reply'|'ignore', ...)."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "replace")
    if len(raw) > 1_000_000:
        raise Invalid("email too large")
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    for h in AUTO_HDRS:
        v = str(msg.get(h, "")).lower()
        if v and v not in ("no", "bulk-not") and (h != "precedence" or v in ("bulk", "auto_reply", "junk", "list")):
            return {"kind": "ignore", "reason": f"auto-generated message ({h})"}
    frm_name, frm_addr = email.utils.parseaddr(str(msg.get("From", "")))
    frm_addr = frm_addr.lower()
    if re.match(r"^(mailer-daemon|postmaster|no-?reply|donotreply)@", frm_addr):
        if b"adf" not in raw[:200000].lower():
            return {"kind": "ignore", "reason": "system sender"}
    subject = str(msg.get("Subject", ""))
    text = _body_text(msg)
    adf = _find_adf(msg, text)
    provider = ""
    hay = (frm_addr + " " + subject + " " + frm_name).lower()
    for k in ("cargurus", "autotrader", "cars.com", "truecar", "facebook", "kbb", "kelley", "edmunds", "carfax"):
        if k in hay:
            provider = SOURCES[k]; break
    if adf:
        lead = parse_adf(adf)
        if lead["source"] in ("ADF lead", "Other") and provider:
            lead["source"] = provider
        return {"kind": "lead", "lead": lead, "message_id": str(msg.get("Message-ID", ""))[:200], "from": frm_addr, "subject": subject[:200]}
    fields = {}
    for key, pat in LABELS.items():
        m = re.search(r"(?im)^[ \t>*-]*" + pat + r"\s*[:\-]\s*(.+)$", text)
        if m:
            fields[key] = m.group(1).strip()
    looks_like_lead = bool(provider or ("lead" in subject.lower() and fields.get("email") or fields.get("phone")) or (fields.get("email") and (fields.get("name") or fields.get("first"))))
    is_reply = bool(msg.get("In-Reply-To") or re.match(r"(?i)^re:", subject))
    if is_reply and not provider:
        body = re.split(r"(?im)^(on .{5,80} wrote:|-{2,}\s*original message|from:\s)", text)[0].strip()
        return {"kind": "reply", "from": frm_addr, "text": clean_text(body, "reply", 4000, multiline=True), "subject": subject[:200],
                "message_id": str(msg.get("Message-ID", ""))[:200]}
    if not looks_like_lead:
        return {"kind": "ignore", "reason": "no lead fields found"}
    veh = {}
    vs = fields.get("vehicle", "")
    m = re.search(r"\b(19|20)\d{2}\b", vs)
    if m:
        veh["year"] = m.group(0)
        rest = vs.replace(m.group(0), "").split()
        if rest: veh["make"] = rest[0]
        if len(rest) > 1: veh["model"] = rest[1]
        if len(rest) > 2: veh["trim"] = " ".join(rest[2:])
    if fields.get("stock"): veh["stock"] = fields["stock"]
    if fields.get("vin"): veh["vin"] = fields["vin"]
    first, last = fields.get("first", ""), fields.get("last", "")
    if not (first or last) and fields.get("name"):
        bits = fields["name"].split(); first, last = bits[0], " ".join(bits[1:])
    if not (first or last) and not provider and frm_name:
        bits = frm_name.split(); first, last = bits[0], " ".join(bits[1:])
    lead = normalize({"first": first, "last": last, "email": fields.get("email") or (frm_addr if not provider else ""),
                      "phone": fields.get("phone", ""), "vehicle": veh, "comments": fields.get("comments") or text[:1500],
                      "source": provider or "Email", "sms_consent": False})
    return {"kind": "lead", "lead": lead, "message_id": str(msg.get("Message-ID", ""))[:200], "from": frm_addr, "subject": subject[:200]}

STOP_RE = re.compile(r"^\s*(stop|stopall|unsubscribe|cancel|end|quit|opt[- ]?out|remove me|do not (contact|text|email)|no more (texts|emails|messages)|cancelar|parar)\b[\s.!]*$", re.I)

def is_stop(text):
    t = (text or "").strip()
    return bool(STOP_RE.match(t)) or bool(re.search(r"(?i)\b(unsubscribe|stop (texting|emailing|contacting) me|remove me from|take me off)\b", t))
