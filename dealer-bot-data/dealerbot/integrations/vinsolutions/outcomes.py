"""Outcome sync: sold / lost / appointment status from a CRM export (CSV upload) or an API adapter.

Rules that keep the numbers honest:
  * Outcomes exist ONLY if a dealer uploaded them or a credentialed adapter fetched them. Nothing is inferred or estimated.
  * Gross is stored only when the file has a gross value for that row. Blank is None, never 0.
  * Column mapping is shown to the dealer (preview) before import. The alias list below is a best-effort guess: VinSolutions
    does not publish its export column names, so the importer never claims to be "the" VinSolutions format.
  * Attribution is conservative and explicit (see RULES). We report "influenced", never "caused".
"""
import csv, io, re, hashlib, datetime
from . import adf, store

MAX_CSV = 2_000_000
MAX_ROWS = 20000

ALIASES = {
    "first": ["first name", "firstname", "first", "customer first name", "cust first name"],
    "last": ["last name", "lastname", "last", "customer last name", "cust last name"],
    "name": ["name", "customer", "customer name", "full name", "buyer", "buyer name"],
    "email": ["email", "e-mail", "email address", "customer email", "buyer email", "primary email"],
    "phone": ["phone", "cell phone", "cell", "mobile", "home phone", "primary phone", "phone number", "customer phone", "day phone"],
    "stock": ["stock", "stock #", "stock no", "stock number", "stocknumber", "stock num"],
    "vin": ["vin", "vin number"],
    "status": ["status", "deal status", "lead status", "outcome", "disposition", "result", "sale status"],
    "date": ["sold date", "delivery date", "delivered date", "date sold", "status date", "close date", "closed date", "date", "appointment date", "appt date", "deal date"],
    "gross": ["total gross", "front gross", "front end gross", "gross", "gross profit", "front-end gross", "frontgross"],
    "salesperson": ["salesperson", "sales person", "sales rep", "sales consultant", "rep", "assigned to"],
    "source": ["lead source", "source", "leadsource"],
    "lead_date": ["lead date", "lead created", "created date", "date created", "lead created date", "lead received"],
    "first_response": ["first response", "first response date", "first response time", "first contact", "first contact date", "first response at"],
}

STATUS_MAP = [
    ("sold", r"^(sold|delivered|sale|closed[ -]?won|won|deal delivered|sold[ -]?delivered|funded|contracted)\b"),
    ("lost", r"^(lost|dead|inactive|bad|no sale|closed[ -]?lost|unqualified|bought elsewhere|not interested|sold elsewhere|duplicate|do not contact)"),
    ("appointment_showed", r"(showed|shown|show|visited|showroom visit|appt kept|appointment kept)"),
    ("appointment_set", r"(appointment|appt|scheduled|test drive)"),
]

RULES = [
    "A sold row is only linked to a Dealer Bot lead when the email, phone, or name + stock/VIN match. Unmatched rows are counted as 'not matched', never attributed.",
    "'Influenced' requires a customer-facing Dealer Bot touch that was actually SENT (not merely approved or drafted), after the lead arrived and before the sold date, within {days} days of the sold date, and the lead arrived no more than 90 days before the sale.",
    "'Influenced by price-match' means a price-match alert was sent to that lead within {days} days before the sold date. Otherwise, a sent reply or follow-up in that window counts as 'influenced by response'.",
    "Influenced is not caused. There is no control group, so we cannot say the sale would not have happened anyway. Dollar figures are the dealer's own gross from the imported file, not a lift or ROI estimate.",
    "Sales without a qualifying touch are shown as 'sold, not attributed'.",
]


def _norm(h):
    return re.sub(r"[^a-z0-9# ]+", " ", (h or "").lower()).strip()


def map_columns(headers):
    normed = {_norm(h): h for h in headers}
    mapping = {}
    for key, al in ALIASES.items():
        for a in [_norm(x) for x in al]:
            if a in normed:
                mapping[key] = normed[a]; break
    return mapping


def parse_dt(s, default_tz=None):
    s = (s or "").strip()
    if not s:
        return None
    tz = default_tz or datetime.datetime.now().astimezone().tzinfo
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=tz)
    except ValueError:
        pass
    for f in ("%m/%d/%Y %I:%M %p", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y", "%m-%d-%Y"):
        try:
            return datetime.datetime.strptime(s, f).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def parse_money(s):
    s = (s or "").strip()
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    t = re.sub(r"[^\d.]", "", s)
    if not t or t == ".":
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def map_status(s):
    t = (s or "").strip().lower()
    if not t:
        return None
    for k, pat in STATUS_MAP:
        if re.search(pat, t):
            return k
    return "other"


def _row_key(r):
    basis = "|".join(str(r.get(k) or "") for k in ("email", "phone10", "vin", "stock", "status", "date", "last"))
    return hashlib.sha1(basis.lower().encode()).hexdigest()[:16]


def parse_csv(text, filename="upload.csv"):
    """-> dict(mapping, headers, rows(list of normalized), rejected(list of {line, reason}), stats). Pure function, no storage."""
    if isinstance(text, bytes):
        text = text.decode("utf-8-sig", "replace")
    if len(text) > MAX_CSV:
        raise ValueError("CSV too large (2 MB max)")
    text = text.lstrip("\ufeff")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rdr = csv.reader(io.StringIO(text), dialect)
    try:
        headers = next(rdr)
    except StopIteration:
        raise ValueError("empty file")
    headers = [h.strip() for h in headers]
    mapping = map_columns(headers)
    if "status" not in mapping:
        raise ValueError("no status column found (expected something like Status, Deal Status, Disposition)")
    if not any(k in mapping for k in ("email", "phone", "vin", "stock", "last", "name")):
        raise ValueError("no customer/vehicle identifier columns found (need email, phone, VIN, stock, or name)")
    idx = {k: headers.index(v) for k, v in mapping.items()}
    rows, rejected = [], []
    for n, cells in enumerate(rdr, start=2):
        if n > MAX_ROWS + 1:
            rejected.append({"line": n, "reason": "row limit reached"}); break
        if not any(c.strip() for c in cells):
            continue
        g = lambda k: (cells[idx[k]].strip() if k in idx and idx[k] < len(cells) else "")
        status = map_status(g("status"))
        first, last, name = g("first"), g("last"), g("name")
        if not (first or last) and name:
            b = re.split(r"\s*,\s*", name, maxsplit=1)
            if len(b) == 2:
                last, first = b[0], b[1].split()[0] if b[1].split() else ""
            else:
                bb = name.split(); first, last = (bb[0], " ".join(bb[1:])) if len(bb) > 1 else (name, "")
        em = (re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", g("email")) or [""])[0].lower()
        dt = parse_dt(g("date"))
        row = {"first": first[:80], "last": last[:80], "email": em, "phone10": adf.norm_phone(g("phone")), "stock": g("stock")[:40], "vin": g("vin").upper()[:20],
               "status": status, "status_raw": g("status")[:60], "date": dt.isoformat() if dt else "", "gross": parse_money(g("gross")), "salesperson": g("salesperson")[:80],
               "source": g("source")[:80], "lead_date": (parse_dt(g("lead_date")).isoformat() if parse_dt(g("lead_date")) else ""),
               "first_response_at": (parse_dt(g("first_response")).isoformat() if parse_dt(g("first_response")) else ""), "line": n}
        if status is None:
            rejected.append({"line": n, "reason": "blank status"}); continue
        if not (row["email"] or row["phone10"] or row["vin"] or row["stock"] or (row["first"] and row["last"])):
            rejected.append({"line": n, "reason": "no way to identify the customer or vehicle"}); continue
        if status in ("sold", "appointment_set", "appointment_showed", "lost") and not row["date"]:
            rejected.append({"line": n, "reason": f"{status.replace('_', ' ')} row has no usable date"}); continue
        row["key"] = _row_key(row)
        rows.append(row)
    st = {"total": len(rows) + len(rejected), "accepted": len(rows), "rejected": len(rejected),
          "sold": sum(1 for r in rows if r["status"] == "sold"), "lost": sum(1 for r in rows if r["status"] == "lost"),
          "appointments": sum(1 for r in rows if r["status"] in ("appointment_set", "appointment_showed")), "ignored_other": sum(1 for r in rows if r["status"] == "other"),
          "sold_with_gross": sum(1 for r in rows if r["status"] == "sold" and r["gross"] is not None)}
    return {"filename": filename, "headers": headers, "mapping": mapping, "unmapped": [h for h in headers if h not in mapping.values()], "rows": rows, "rejected": rejected[:50], "stats": st}


def import_csv(tid, text, filename="upload.csv", source="csv_upload"):
    p = parse_csv(text, filename)
    with store._lock:
        o = store.outcomes(tid)
        have = {r["key"] for r in o["rows"]}
        new = [r for r in p["rows"] if r["key"] not in have]
        imp_id = "I" + hashlib.sha1((filename + store.now_iso()).encode()).hexdigest()[:8]
        for r in new:
            r["import_id"] = imp_id
        o["rows"].extend(new)
        o["imports"].append({"id": imp_id, "filename": filename[:120], "at": store.now_iso(), "source": source, "rows_accepted": len(p["rows"]), "rows_new": len(new),
                             "rows_duplicate": len(p["rows"]) - len(new), "rows_rejected": p["stats"]["rejected"], "mapping": p["mapping"], "stats": p["stats"]})
        store.save_outcomes(tid, o)
        # first-response times exported by the CRM become 'imported' activities on matched real leads (no invention: only rows that carry the timestamp)
        real = [l for l in store.leads(tid) if not l.get("test")]
        have_fr = {a.get("lead_id") for a in store.activity(tid) if a["kind"] == "first_response_import"}
        fr_added = 0
        for r in new:
            if r.get("first_response_at"):
                lead, _ = match_lead({**r, "date": r.get("first_response_at")}, real)
                if lead and lead["id"] not in have_fr:
                    store.add_activity(tid, {"kind": "first_response_import", "lead_id": lead["id"], "at": r["first_response_at"], "delivery": "imported", "source": "csv:" + imp_id, "summary": "First response time from CRM export"})
                    have_fr.add(lead["id"]); fr_added += 1
    return {"import_id": imp_id, "first_responses_linked": fr_added, "new": len(new), "duplicates": len(p["rows"]) - len(new), "stats": p["stats"], "mapping": p["mapping"], "rejected": p["rejected"]}


# ---------------------------------------------------------------- matching + attribution
def match_lead(row, lead_list):
    """Return (lead, method) or (None, None). Deterministic, conservative."""
    d = parse_dt(row.get("date"))
    def ok(l):
        r = parse_dt(l.get("received_at"))
        return d is None or r is None or r <= d
    cands = []
    if row.get("email"):
        cands = [(l, "email") for l in lead_list if l.get("email") and l["email"] == row["email"] and not l.get("test") and ok(l)]
    if not cands and row.get("phone10"):
        cands = [(l, "phone") for l in lead_list if l.get("phone10") == row["phone10"] and not l.get("test") and ok(l)]
    if not cands and row.get("last") and (row.get("stock") or row.get("vin")):
        def nm(l):
            v = l.get("vehicle") or {}
            return (l.get("last", "").lower() == row["last"].lower() and l.get("first", "")[:1].lower() == row.get("first", "")[:1].lower()
                    and ((row.get("vin") and v.get("vin") == row["vin"]) or (row.get("stock") and v.get("stock") == row["stock"])))
        cands = [(l, "name+vehicle") for l in lead_list if not l.get("test") and nm(l) and ok(l)]
    if not cands:
        return None, None
    cands.sort(key=lambda c: c[0].get("received_at") or "")
    return cands[-1]


TOUCH_KINDS = ("reply_sent", "followup_sent", "price_match_alert_sent")


def attribute(row, lead, acts, days=14, max_lead_age_days=90):
    """-> (label, reason). Labels: influenced_price_match | influenced_response | not_attributed | unmatched."""
    if lead is None:
        return "unmatched", "no Dealer Bot lead matches this row"
    sold = parse_dt(row.get("date")); recv = parse_dt(lead.get("received_at"))
    if not sold or not recv:
        return "not_attributed", "missing dates"
    if recv > sold:
        return "not_attributed", "lead arrived after the sale date"
    if (sold - recv).days > max_lead_age_days:
        return "not_attributed", f"lead arrived more than {max_lead_age_days} days before the sale"
    win = datetime.timedelta(days=days)
    touches = []
    for a in acts:
        if a.get("lead_id") != lead["id"] or a.get("kind") not in TOUCH_KINDS or a.get("delivery") not in ("sent", "imported"):
            continue
        t = parse_dt(a.get("at"))
        if t and recv <= t <= sold and sold - t <= win:
            touches.append((t, a))
    if not touches:
        return "not_attributed", f"no sent Dealer Bot touch in the {days} days before the sale"
    if any(a["kind"] == "price_match_alert_sent" for _, a in touches):
        return "influenced_price_match", f"price-match alert sent within {days} days before the sale"
    return "influenced_response", f"reply/follow-up sent within {days} days before the sale"
