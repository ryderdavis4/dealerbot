"""ADF (Auto-lead Data Format 1.0) parsing and building.

Spec: ADF 1.0 (5/3/2000), public PDF, see VINSOLUTIONS.md. The parser is deliberately tolerant because real senders
produce sloppy XML (the spec's own examples contain curly quotes, unquoted attributes and mismatched tags), but it is
strict about safety: size cap, no entity declarations (billion-laughs), no DTD processing, no external resources.
"""
import re, hashlib
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

MAX_ADF = 200_000


class ADFError(ValueError):
    pass


def _prep(xml):
    if isinstance(xml, bytes):
        xml = xml.decode("utf-8", "replace")
    if len(xml) > MAX_ADF:
        raise ADFError("ADF document too large")
    if re.search(r"<!ENTITY", xml, re.I):
        raise ADFError("entity declarations are not allowed")
    xml = re.sub(r"<!DOCTYPE[^>\[]*(\[.*?\])?\s*>", "", xml, flags=re.S | re.I)
    xml = re.sub(r"<\?.*?\?>", "", xml, flags=re.S)                       # <?ADF ...?> and (malformed) <?XML ...?>
    xml = xml.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    xml = re.sub(r"(</?)([A-Za-z_][\w.\-]*)", lambda m: m.group(1) + m.group(2).lower(), xml)  # tag names lower-case
    xml = re.sub(r"(\s[\w\-]+)=([^\s\"'<>/=]+)(?=[\s>/])", r'\1="\2"', xml)                    # quote bare attribute values
    return xml.strip()


def looks_like_adf(text):
    return bool(re.search(r"<\s*(adf|prospect)[\s>]", text or "", re.I))


def _txt(el, path):
    x = el.find(path) if el is not None else None
    return (x.text or "").strip() if x is not None and x.text else ""


def _clip(s, n):
    return re.sub(r"\s+", " ", s or "").strip()[:n]


def norm_phone(p):
    d = re.sub(r"\D", "", p or "")
    if len(d) == 11 and d[0] == "1":
        d = d[1:]
    return d if len(d) == 10 else ""


def _contact(c):
    """Return name parts, emails, phones from an ADF <contact> element."""
    first = last = full = ""
    for n in c.findall("name"):
        part = (n.get("part") or "full").lower(); v = (n.text or "").strip()
        if part == "first": first = v
        elif part == "last": last = v
        elif part == "full": full = v
    if not (first or last) and full:
        bits = full.split()
        first, last = (bits[0], " ".join(bits[1:])) if len(bits) > 1 else (full, "")
    emails = [(e.text or "").strip().lower() for e in c.findall("email") if (e.text or "").strip()]
    phones = []
    for p in c.findall("phone"):
        v = (p.text or "").strip()
        if v:
            phones.append({"type": (p.get("type") or "voice").lower(), "number": v, "time": (p.get("time") or "").lower(),
                           "preferred": p.get("preferredcontact") == "1" or p.get("besttime") == "1"})
    return first, last, emails, phones


def _iso(s):
    s = (s or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})([+-]\d{2})(\d{2})$", s)          # CCYYMMDDThhmmss+hhmm
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}T{m[4]}:{m[5]}:{m[6]}{m[7]}:{m[8]}"
    return s


def _vehicle(v):
    price = v.find("price")
    return {"interest": (v.get("interest") or "buy").lower(), "condition": (v.get("status") or "").lower(),
            "year": _txt(v, "year"), "make": _txt(v, "make"), "model": _txt(v, "model"), "trim": _txt(v, "trim"),
            "vin": _txt(v, "vin").upper(), "stock": _txt(v, "stock"), "comments": _clip(_txt(v, "comments"), 1000),
            "price": (price.text or "").strip() if price is not None and price.text else "",
            "price_type": (price.get("type") if price is not None else "") or ""}


def _from_prospect(p):
    cust = p.find("customer"); c = cust.find("contact") if cust is not None else None
    first, last, emails, phones = _contact(c) if c is not None else ("", "", [], [])
    vehicles = [_vehicle(v) for v in p.findall("vehicle")]
    prim = next((v for v in vehicles if v["interest"] in ("buy", "lease", "test-drive")), vehicles[0] if vehicles else {})
    prov = p.find("provider"); vend = p.find("vendor")
    pname = _txt(prov, "name") if prov is not None else ""
    service = _txt(prov, "service") if prov is not None else ""
    ids = [{"source": i.get("source") or "", "value": (i.text or "").strip()} for i in p.findall("id") if (i.text or "").strip()]
    pref = next((x for x in phones if x["preferred"]), phones[0] if phones else None)
    cust_comments = _txt(cust, "comments") if cust is not None else ""
    tf = _txt(cust.find("timeframe"), "description") if cust is not None and cust.find("timeframe") is not None else ""
    return {"first": _clip(first, 80), "last": _clip(last, 80), "email": _clip(emails[0], 200) if emails else "",
            "phone": _clip(pref["number"], 40) if pref else "", "phone10": norm_phone(pref["number"]) if pref else "",
            "phones": phones[:4], "vehicle": prim, "vehicles": vehicles[:5], "comments": _clip(cust_comments or prim.get("comments", ""), 4000),
            "timeframe": _clip(tf, 120), "request_date": _iso(_txt(p, "requestdate")), "resend": (p.get("status") or "new").lower() == "resend",
            "ids": ids[:5], "provider": _clip(pname, 80), "service": _clip(service, 80),
            "vendor": _clip(_txt(vend, "vendorname") or _txt(vend, "contact/name") if vend is not None else "", 120), "format": "adf"}


_LEN = lambda s: s or ""


def _lenient(xml):
    """Regex fallback for XML that ElementTree rejects. Extracts only the fields we use."""
    out = []
    for blk in re.findall(r"<prospect\b.*?(?:</prospect>|$)", xml, re.S | re.I):
        g = lambda tag, src=blk: (re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", src, re.S | re.I) or [None, ""])[1].strip()
        cust = (re.search(r"<customer\b.*?(?:</customer>|$)", blk, re.S | re.I) or [""])[0]
        veh = (re.search(r"<vehicle\b.*?(?:</vehicle>|$)", blk, re.S | re.I) or [""])[0]
        nf = re.search(r'<name[^>]*part="?first"?[^>]*>(.*?)</name>', cust, re.S | re.I); nl = re.search(r'<name[^>]*part="?last"?[^>]*>(.*?)</name>', cust, re.S | re.I)
        nfull = re.search(r'<name[^>]*>(.*?)</name>', cust, re.S | re.I)
        first, last = (nf[1].strip() if nf else ""), (nl[1].strip() if nl else "")
        if not (first or last) and nfull:
            b = nfull[1].strip().split(); first, last = (b[0], " ".join(b[1:])) if b else ("", "")
        ph = g("phone", cust)
        out.append({"first": _clip(first, 80), "last": _clip(last, 80), "email": _clip(g("email", cust).lower(), 200), "phone": _clip(ph, 40), "phone10": norm_phone(ph),
                    "phones": [], "vehicle": {"interest": "buy", "condition": "", "year": g("year", veh), "make": g("make", veh), "model": g("model", veh), "trim": g("trim", veh),
                                              "vin": g("vin", veh).upper(), "stock": g("stock", veh), "comments": "", "price": g("price", veh), "price_type": ""},
                    "vehicles": [], "comments": _clip(g("comments", cust), 4000), "timeframe": "", "request_date": _iso(g("requestdate", blk)),
                    "resend": bool(re.search(r'<prospect[^>]*status="?resend', blk, re.I)), "ids": [], "provider": _clip(g("name", (re.search(r"<provider\b.*?</provider>", blk, re.S | re.I) or [""])[0]), 80),
                    "service": _clip(g("service", blk), 80), "vendor": _clip(g("vendorname", blk), 120), "format": "adf-lenient"})
    return out


def parse_adf(xml):
    """Parse an ADF document -> list of normalized lead dicts (one per <prospect>). Raises ADFError if nothing usable."""
    x = _prep(xml)
    if not looks_like_adf(x):
        raise ADFError("not an ADF document (no <adf>/<prospect>)")
    leads = []
    try:
        root = ET.fromstring(x)
        prospects = [root] if root.tag == "prospect" else root.findall("prospect")
        if not prospects:
            raise ET.ParseError("no prospect")
        leads = [_from_prospect(p) for p in prospects[:20]]
    except ET.ParseError:
        leads = _lenient(x)[:20]
    leads = [l for l in leads if (l["email"] or l["phone10"] or l["first"] or l["last"])]
    if not leads:
        raise ADFError("no usable prospect found")
    return leads


# ---------------------------------------------------------------- building (outbound fallback: ADF note/update to a CRM intake address)
def build_adf(lead, vendor_name, note, provider_name="Dealer Bot", request_iso=None, source_id=None):
    """Build an ADF 1.0 prospect that carries `note` in <comments>. DRY-RUN ONLY in this codebase: nothing is emailed."""
    v = lead.get("vehicle") or {}
    e = lambda s: escape(str(s or ""))
    sid = source_id or hashlib.sha1((lead.get("id", "") + note).encode()).hexdigest()[:12]
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<?adf version "1.0"?>
<adf>
  <prospect status="resend">
    <id sequence="1" source="{e(provider_name)}">{e(sid)}</id>
    <requestdate>{e(request_iso or lead.get("request_date") or "")}</requestdate>
    <vehicle interest="buy" status="{e(v.get("condition") or "new")}">
      <year>{e(v.get("year"))}</year><make>{e(v.get("make"))}</make><model>{e(v.get("model"))}</model>
      <vin>{e(v.get("vin"))}</vin><stock>{e(v.get("stock"))}</stock><trim>{e(v.get("trim"))}</trim>
    </vehicle>
    <customer><contact>
      <name part="first">{e(lead.get("first"))}</name><name part="last">{e(lead.get("last"))}</name>
      <email>{e(lead.get("email"))}</email><phone>{e(lead.get("phone"))}</phone>
    </contact><comments>{e(note)[:3800]}</comments></customer>
    <vendor><vendorname>{e(vendor_name)}</vendorname><contact><name part="full">{e(vendor_name)}</name></contact></vendor>
    <provider><name part="full">{e(provider_name)}</name><service>Dealer Bot activity note</service></provider>
  </prospect>
</adf>
'''
