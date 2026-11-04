"""Inventory feed import (read-only copy). A dealer uploads a CSV or gives a feed URL (CSV or XML); Dealer Bot suggests a column
mapping, the manager confirms it, rows are validated (VIN length / characters / check digit, duplicates, year, numbers) and the
valid rows are stored for THIS tenant only (<tenant dir>/inventory_import.json). Labeled ACTUAL (read from the dealer's own file
or feed) or DEMO (the fictional demo store, never saved).
Read-only: Dealer Bot never writes prices, or anything else, back to the website, the feed, the DMS or any inventory tool."""
import csv, io, re, datetime, xml.etree.ElementTree as ET
from . import safefetch, store

MAX_ROWS, MAX_COLS, MAX_CELL, MAX_FEED = 5000, 200, 500, 8_000_000
FIELDS = [("vin", "VIN", True), ("stock", "Stock #", False), ("year", "Year", True), ("make", "Make", True), ("model", "Model", True),
          ("trim", "Trim", False), ("price", "Price", False), ("miles", "Miles", False), ("status", "Status", False)]
REQUIRED = [k for k, _, r in FIELDS if r]
SYN = {
    "vin": ["vin", "vinnumber", "vehiclevin", "vinno", "vin17", "vehicleidentificationnumber"],
    "stock": ["stock", "stocknumber", "stockno", "stocknum", "stk", "stockid", "dealerstock", "stockcode"],
    "year": ["year", "modelyear", "yr", "vehicleyear", "my"],
    "make": ["make", "makename", "manufacturer", "vehiclemake", "brand", "division"],
    "model": ["model", "modelname", "vehiclemodel", "carline"],
    "trim": ["trim", "trimlevel", "trimname", "series", "style", "modeltrim", "package"],
    "price": ["price", "internetprice", "sellingprice", "saleprice", "webprice", "askingprice", "ourprice", "specialprice",
              "listprice", "retailprice", "advertisedprice", "displayprice", "finalprice", "msrp"],
    "miles": ["miles", "mileage", "odometer", "odometerreading", "odo", "milesodometer"],
    "status": ["status", "newused", "type", "condition", "stocktype", "vehiclestatus", "inventorystatus", "vehicletype", "usednew", "neworused"],
}
READ_ONLY_NOTE = ("Read-only copy. Dealer Bot never changes live prices and never writes anything back to your website, feed, DMS "
                  "or inventory tools. Re-import any time to refresh it.")
class IErr(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def key(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())

# ---------------- VIN ----------------
_TR = {**{str(d): d for d in range(10)}, **dict(zip("ABCDEFGH", range(1, 9))), **dict(zip("JKLMN", range(1, 6))), "P": 7, "R": 9,
       **dict(zip("STUVWXYZ", range(2, 10)))}
_W = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
def vin_check_digit(v):
    r = sum(_TR[c] * w for c, w in zip(v, _W)) % 11
    return "X" if r == 10 else str(r)
def vin_problem(v):
    if not v: return "VIN is missing"
    if len(v) != 17: return f"VIN must be 17 characters (has {len(v)})"
    if re.search(r"[IOQ]", v): return "VIN cannot contain the letters I, O or Q"
    if not VIN_RE.match(v): return "VIN has characters other than letters and digits"
    if v[8] != vin_check_digit(v): return f"VIN check digit (9th character) is {v[8]}, expected {vin_check_digit(v)}: likely a typo"
    return None

# ---------------- parsing ----------------
def _clean(s): return str(s if s is not None else "").replace("\x00", "").strip()[:MAX_CELL]

def parse_csv(text):
    text = text.lstrip("\ufeff")
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = max([",", "\t", "|", ";"], key=lambda d: first.count(d))
    rows = csv.reader(io.StringIO(text), delimiter=delim)
    header, out = None, []
    for r in rows:
        if not any(c.strip() for c in r): continue
        if header is None:
            header = []
            for i, h in enumerate(r[:MAX_COLS]):
                h = _clean(h) or f"Column {i + 1}"
                while h in header: h += " (2)"
                header.append(h)
            continue
        if len(out) >= MAX_ROWS: raise IErr(413, f"More than {MAX_ROWS} rows. Split the file and import it in parts.")
        out.append({h: _clean(r[i]) if i < len(r) else "" for i, h in enumerate(header)})
    if not header: raise IErr(400, "The file is empty.")
    return {"format": "csv" + ("" if delim == "," else {"\t": " (tab-separated)", "|": " (pipe-separated)", ";": " (semicolon-separated)"}[delim]),
            "columns": header, "rows": out}

def _local(tag): return tag.rsplit("}", 1)[-1].split(":")[-1]

def parse_xml(text):
    head = text[:4096].lower()
    if "<!doctype" in head or "<!entity" in text.lower(): raise IErr(400, "XML with DOCTYPE / ENTITY declarations is not accepted.")
    try: root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as e: raise IErr(400, f"The XML could not be read ({e}).")
    counts = {}
    for el in root.iter():
        kids = list(el)
        if len(kids) >= 2 and sum(1 for k in kids if len(k) == 0) >= 2: counts[_local(el.tag)] = counts.get(_local(el.tag), 0) + 1
    if not counts: raise IErr(400, "No repeating vehicle records found in the XML.")
    rec = max(counts, key=lambda t: (counts[t], t))
    cols, out = [], []
    for el in root.iter():
        if _local(el.tag) != rec: continue
        row = {}
        for a, v in el.attrib.items(): row[_local(a)] = _clean(v)
        for k in el:
            name = _local(k.tag)
            if len(k) == 0:
                if name not in row: row[name] = _clean(k.text)
                for a, v in k.attrib.items(): row.setdefault(f"{name}@{_local(a)}", _clean(v))
            else:
                for g in k:
                    if len(g) == 0: row.setdefault(f"{name}/{_local(g.tag)}", _clean(g.text))
        for c in row:
            if c not in cols and len(cols) < MAX_COLS: cols.append(c)
        if len(out) >= MAX_ROWS: raise IErr(413, f"More than {MAX_ROWS} vehicles. Import the feed in parts.")
        out.append(row)
    return {"format": f"xml (<{rec}> records)", "columns": cols, "rows": [{c: r.get(c, "") for c in cols} for r in out]}

def parse(text):
    if not isinstance(text, str) or not text.strip(): raise IErr(400, "The file is empty.")
    t = text.lstrip("\ufeff").lstrip()
    if t[:15].lower().startswith(("<!doctype html", "<html")): raise IErr(400, "That is a web page, not a CSV or XML inventory feed.")
    return parse_xml(t) if t.startswith("<") else parse_csv(text)

def suggest(columns):
    used, out = set(), {}
    kc = [(c, key(c)) for c in columns]
    for f, _, _ in FIELDS:
        best = None
        for rank, syn in enumerate(SYN[f]):
            for c, k in kc:
                if c in used: continue
                if k == syn or (len(syn) > 3 and k.endswith(syn) and f != "price") or (f == "vin" and k.startswith("vin") and len(k) <= 9):
                    best = c; break
            if best: break
        out[f] = best
        if best: used.add(best)
    return out

# ---------------- validation ----------------
def _num(s):
    s = re.sub(r"[,$\s]|usd|mi(les)?$|km$", "", (s or "").lower())
    if not s: return None, None
    try: return float(s), None
    except ValueError: return None, "not a number"

def normalize_status(s):
    k = key(s)
    cond = "certified" if k in ("cpo", "certified", "certifiedpreowned") or "certif" in k else "new" if k in ("n", "new") or k.startswith("new") \
        else "used" if k in ("u", "used", "preowned", "usedvehicle") or "used" in k or "preowned" in k else None
    avail = "sold" if "sold" in k else "in transit" if "transit" in k else "pending" if "pending" in k else "in stock" if "stock" in k or k == "available" else None
    return cond, avail

def validate(rows, mapping):
    missing = [f for f in REQUIRED if not mapping.get(f)]
    if missing: return None, None, missing
    thisyear = datetime.date.today().year
    units, errors, warnings, seen = [], [], [], {}
    for i, r in enumerate(rows, start=2):           # row 1 is the header
        g = lambda f: _clean(r.get(mapping[f], "")) if mapping.get(f) else ""
        errs, warns = [], []
        vin = re.sub(r"[\s-]", "", g("vin")).upper()
        p = vin_problem(vin)
        if p: errs.append(("vin", p))
        elif vin in seen: errs.append(("vin", f"duplicate VIN (also on row {seen[vin]})"))
        else: seen[vin] = i
        y, _ = _num(g("year"))
        if y is None or y != int(y) or not (1981 <= y <= thisyear + 2): errs.append(("year", f"year '{g('year')[:12]}' is not a model year 1981–{thisyear + 2}")); y = None
        make, model = g("make"), g("model")
        if not make: errs.append(("make", "make is missing"))
        if not model: errs.append(("model", "model is missing"))
        price, pe = _num(g("price")) if mapping.get("price") else (None, None)
        if pe: warns.append(("price", f"price '{g('price')[:20]}' is not a number: left blank")); price = None
        elif price is not None and (price < 0 or price > 2_000_000): errs.append(("price", f"price {g('price')[:20]} is out of range")); price = None
        elif price == 0: warns.append(("price", "price is 0: left blank")); price = None
        miles, me = _num(g("miles")) if mapping.get("miles") else (None, None)
        if me: warns.append(("miles", f"miles '{g('miles')[:20]}' is not a number: left blank")); miles = None
        elif miles is not None and (miles < 0 or miles > 1_500_000): errs.append(("miles", f"miles {g('miles')[:20]} is out of range")); miles = None
        stock = g("stock")[:30]
        if mapping.get("stock") and not stock: warns.append(("stock", "no stock number"))
        cond, avail = normalize_status(g("status"))
        if errs:
            errors.append({"row": i, "vin": vin[:20] or None, "problems": [{"field": f, "message": m} for f, m in errs],
                           "values": {f: g(f)[:40] for f, _, _ in FIELDS if mapping.get(f)}})
            continue
        if warns: warnings.append({"row": i, "vin": vin, "problems": [{"field": f, "message": m} for f, m in warns]})
        units.append({"row": i, "vin": vin, "stock_number": stock or None, "year": int(y), "make": make[:60], "model": model[:80],
                      "trim": g("trim")[:80] or None, "price": round(price, 2) if price is not None else None,
                      "miles": int(miles) if miles is not None else None, "status": g("status")[:40] or None,
                      "condition": cond, "availability": avail})
    return units, {"errors": errors, "warnings": warnings}, []

# ---------------- API helpers ----------------
def clean_mapping(m, columns):
    if m is None: return None
    if not isinstance(m, dict): raise IErr(400, "mapping must be an object")
    out = {}
    for f, _, _ in FIELDS:
        c = m.get(f)
        if c in (None, ""): out[f] = None; continue
        if c not in columns: raise IErr(400, f"mapping for {f}: column '{str(c)[:60]}' is not in the file")
        out[f] = c
    taken = [c for c in out.values() if c]
    if len(taken) != len(set(taken)): raise IErr(400, "Each column can be mapped to one field only.")
    return out

def read_source(body, allow_url=True, fetch=None):
    """body: {text, file_name} or {feed_url}. Returns (parsed, source dict)."""
    if body.get("feed_url"):
        if not allow_url: raise IErr(403, "The DEMO store cannot read feed URLs. Use the DEMO sample file, or create your store.")
        url = str(body["feed_url"]).strip()[:2048]
        from .. import netguard
        try: netguard.validate_url(url)                     # refuse private / odd addresses up front (safefetch re-checks every hop)
        except netguard.Blocked as e: raise IErr(400, f"That feed address is not allowed: {e}.")
        try: final, ctype, data = (fetch or safefetch.fetch)(url, max_bytes=MAX_FEED, accept="text/csv,application/xml,text/xml,text/plain,*/*;q=0.2", timeout=10, deadline=25)
        except safefetch.Blocked as e: raise IErr(400, f"That feed address is not allowed: {e}.")
        except safefetch.FetchError as e: raise IErr(502, f"Could not read the feed: {e}.")
        try: text = data.decode("utf-8-sig")
        except UnicodeDecodeError: text = data.decode("latin-1")
        return parse(text), {"kind": "feed_url", "url": final[:300], "content_type": ctype.split(";")[0][:60]}
    text = body.get("text")
    if not isinstance(text, str): raise IErr(400, "Upload a CSV or XML file, or give a feed URL.")
    name = re.sub(r"[^\w .()-]", "", str(body.get("file_name") or "upload"))[:80] or "upload"
    return parse(text), {"kind": "file", "name": name}

def preview(parsed, mapping, label):
    cols = parsed["columns"]
    sug = suggest(cols)
    use = mapping if mapping is not None else sug
    units, probs, missing = validate(parsed["rows"], use)
    out = {"format": parsed["format"], "columns": cols, "sample": parsed["rows"][:5], "suggested": sug, "mapping": use,
           "fields": [{"key": k, "label": l, "required": r} for k, l, r in FIELDS], "total_rows": len(parsed["rows"]),
           "missing_required": missing, "label": label, "read_only_note": READ_ONLY_NOTE}
    if missing:
        out.update(valid_rows=0, error_rows=None, warning_rows=None, preview=[], errors=[], warnings=[]); return out, [], None
    out.update(valid_rows=len(units), error_rows=len(probs["errors"]), warning_rows=len(probs["warnings"]), preview=units[:25],
               errors=probs["errors"][:200], warnings=probs["warnings"][:100])
    return out, units, probs

def save(tid, parsed, mapping, source, actor):
    units, probs, missing = validate(parsed["rows"], mapping)
    if missing: raise IErr(400, "Map these required fields first: " + ", ".join(missing))
    if not units: raise IErr(400, "No valid rows to import. Fix the error rows and try again.")
    doc = {"label": "ACTUAL", "source": source, "imported_at": store.now_iso(), "imported_by": actor, "format": parsed["format"],
           "mapping": mapping, "columns": parsed["columns"], "read_only": True, "note": READ_ONLY_NOTE,
           "counts": {"rows": len(parsed["rows"]), "imported": len(units), "errors": len(probs["errors"]), "warnings": len(probs["warnings"])},
           "errors": probs["errors"][:500], "warnings": probs["warnings"][:500], "units": units}
    with store.lock(tid):
        store.write(tid, "inventory_import.json", doc)
        t = store.tenant(tid)
        t["inventory_import"] = {k: doc[k] for k in ("label", "source", "imported_at", "imported_by", "counts", "format")}
        t["feed_status"] = "imported_read_only"
        if source.get("kind") == "feed_url": t["inventory_feed_url"] = source["url"]
        store.write(tid, "tenant.json", t)
    return summary(tid)

def summary(tid, rows=25):
    d = store.read(tid, "inventory_import.json")
    if not d: return None
    return {**{k: d.get(k) for k in ("label", "source", "imported_at", "imported_by", "format", "mapping", "counts", "read_only", "note")},
            "units": d["units"][:rows], "errors": d["errors"][:100]}
