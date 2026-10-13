"""Window stickers (Monroney labels) and the STRICT equipment match.

Source: only the window-sticker link the listing itself shows (DealerOn: the "Window Sticker" button -> the dealer site's own
/api/vhcliaa/inventory/<id>/window-sticker?... endpoint, which returns the GM label PDF). Fetched with the same robots.txt +
crawl-delay rules as inventory reads, cached per VIN. No other source is used and nothing is guessed.

Parsing (GM labels): pdftotext -bbox-layout gives word positions. The 'OPTIONS & PRICING' column ('OPTIONS INSTALLED BY THE
MANUFACTURER...') and its continuation above 'TOTAL OPTIONS' hold the option lines; prices sit right-aligned on the same line.
A sticker counts as PARSED only if the parsed option prices add up exactly to the label's own TOTAL OPTIONS and
STANDARD VEHICLE PRICE + TOTAL OPTIONS = TOTAL VEHICLE & OPTIONS. Anything else = 'No sticker — can't verify'.
GM labels print no RPO code next to each line; the label PDF embeds the vehicle's full RPO code list, which is kept and shown
as supplementary info (codes only on one car), never used to price anything.

Strict match: same model year, model and trim (label title), and exactly the same set of option lines (normalized
description; a paint line counts only when it carries a price). Only an exact match gets a TRUE price gap."""
import os, re, json, html, subprocess, tempfile, hashlib, datetime

DATA_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE = os.environ.get("DEALERBOT_STICKER_CACHE") or os.path.join(DATA_ROOT, "sticker_cache")
PARSER_VERSION = 14
NUM_RE = re.compile(r"^\(?-?\$?[\d,]+\.\d\d\)?$|^-?\$?[\d,]+\.\d\d$")
FREE_RE = re.compile(r"^(NO CHARGE|N/C|INCLUDED)$", re.I)
STOP_RE = re.compile(r"^(DEALER TO WHOM DELIVERED|DEALER NO\b|FINAL ASSEMBLY|SALES MODEL CODE|SALES CODE|ORDER NO\b|VIN [A-HJ-NPR-Z0-9]{17}|Better drives|Activate today|Learn more at|onstar\.com|REISSUE|PARTS CONTENT)", re.I)
TAIL_WORDS = {"WHEELS", "ALUMINUM WHEELS", "PACKAGE", "REQUIREMENT", "REQUIREMENTS", "SEATS", "PASSENGER SEATS", "OUTBOARD SEATS", "STEERING COLUMN", "MANAGEMENT", "INSTALLATION)"}
def _is_wrap(prev_text, t):
    u = t.upper().strip()
    if u.startswith(("WITH ", "W/", "AND ", "& ", "(", "OR ", "PACKAGE ")) or u in TAIL_WORDS: return True
    if u.count(")") > u.count("("): return True
    if prev_text.rstrip().upper().endswith((",", "&", "/", "-", " AND", " W/", " WITH", " FOR", " OF", " PAINTED", " ALUMINUM", " EMISSIONS", " SLIDING", " MACHINED", "(")): return True
    return False

def now_iso(): return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
def _num(s):
    s = s.strip(); neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    v = float(re.sub(r"[^\d.]", "", s)); return -v if neg else v
def norm(s): return re.sub(r"[^A-Z0-9]+", " ", (s or "").upper()).strip()

def _lines(pdf_path):
    out = subprocess.run(["pdftotext", "-bbox-layout", pdf_path, "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    L = []
    for pg_i, pg in enumerate(re.findall(r"<page[^>]*>(.*?)</page>", out, re.S)):
        for m in re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>', pg, re.S):
            words = re.findall(r">([^<]*)</word>", m.group(5))
            t = html.unescape(" ".join(words)).strip()
            if t: L.append({"pg": pg_i, "x": float(m.group(1)), "y": float(m.group(2)), "x2": float(m.group(3)), "t": t})
    return L

def _embedded(pdf_path):
    raw = subprocess.run(["pdftotext", pdf_path, "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    i = raw.find("{"); j = raw.find("]}", i)
    if i < 0 or j < 0: return {}
    try: return json.loads(raw[i:j + 2].replace("\n", " "))
    except ValueError: return {}

def _find(L, pat):
    r = re.compile(pat)
    return next((l for l in L if r.search(l["t"])), None)

def _value_right_of(L, a, xmax_extra=260):
    if not a: return None
    c = [l for l in L if l["pg"] == a["pg"] and abs(l["y"] - a["y"]) < 3 and l["x"] > a["x2"] - 1 and l["x"] < a["x2"] + xmax_extra and NUM_RE.match(l["t"].replace(" ", ""))]
    return _num(min(c, key=lambda l: l["x"])["t"]) if c else None

def parse_pdf(pdf_path):
    """Returns a dict: ok (bool), why (if not ok), title, year, base_msrp, total_options, destination, total_price, exterior, interior,
    lines[{text, price, price_shown, includes[], kind}], rpo[], check{...}."""
    L = _lines(pdf_path)
    if not L: return {"ok": False, "why": "PDF has no readable text"}
    emb = _embedded(pdf_path)
    allf = lambda pat: [l for l in L if re.search(pat, l["t"])]
    As, Bs = allf(r"^OPTIONS INSTALLED BY THE MANUFACTURER"), allf(r"^TOTAL OPTIONS$")
    if not (As and Bs and _find(L, r"^STANDARD VEHICLE PRICE$")): return {"ok": False, "why": "not a GM label layout this parser knows (anchors missing)"}
    # some label PDFs carry the text twice (an overlapping copy); try every header / TOTAL OPTIONS pairing and keep the cleanest one that adds up
    best = None
    for a in As:
        for b in Bs:
            if b["pg"] != a["pg"] or b["x"] < a["x"] - 12 or (abs(b["x"] - a["x"]) < 12 and b["y"] < a["y"]): continue
            r = _parse_with(L, emb, a, b)
            score = (0 if r["ok"] else 1, sum(1 for i in r.get("lines", []) if i["price"] is None), -len(r.get("lines", [])))
            if best is None or score < best[0]: best = (score, r)
    return best[1] if best else {"ok": False, "why": "not a GM label layout this parser knows (header and totals not aligned)"}

def _near(L, a, pat):
    c = [l for l in L if l["pg"] == a["pg"] and re.search(pat, l["t"])]
    return min(c, key=lambda l: abs(l["x"] - a["x"]) + abs(l["y"] - a["y"]) / 4) if c else None

def _parse_with(L, emb, a, b):
    sv = _near(L, b, r"^STANDARD VEHICLE PRICE$"); tvo = _near(L, b, r"^TOTAL VEHICLE & OPTIONS$")
    dest = _near(L, b, r"^DESTINATION CHARGE$"); tvp = _near(L, b, r"^TOTAL VEHICLE PRICE\*?$")
    base, tot_opt, tot_vo = _value_right_of(L, sv), _value_right_of(L, b), _value_right_of(L, tvo)
    raw = []
    def col(lines_, x0, price_lo, price_hi):
        texts = [l for l in lines_ if abs(l["x"] - x0) < 12 and not NUM_RE.match(l["t"].replace(" ", "")) and not re.search(r"(?i)^visit us|www\.", l["t"])]
        prices = [l for l in lines_ if price_lo < l["x"] < price_hi and (NUM_RE.match(l["t"].replace(" ", "")) or FREE_RE.match(l["t"]))]
        out = []
        for t in texts:
            p = next((q for q in prices if abs(q["y"] - t["y"]) < 3), None)
            m = re.match(r"^(.*\S)\s+(-?\$?[\d,]+\.\d\d)$", t["t"]) if not p else None
            if m:   # long description: pdftotext merged the price into the same text line
                out.append({"t": m.group(1), "y": t["y"], "ind": t["x"] - x0, "price": _num(m.group(2)), "free_word": False}); continue
            out.append({"t": t["t"], "y": t["y"], "ind": t["x"] - x0, "price": (0.0 if FREE_RE.match(p["t"]) else _num(p["t"])) if p else None, "free_word": bool(p and FREE_RE.match(p["t"]))})
        return out
    pg = [l for l in L if l["pg"] == a["pg"]]
    bots = [l["y"] for l in pg if re.match(r"^(Fuel Economy and Environment|GOVERNMENT 5-STAR SAFETY RATINGS|PARTS CONTENT INFORMATION)", l["t"])]
    if bots: pg = [l for l in pg if l["y"] < min(bots) - 2]
    A_lines = sorted([l for l in pg if l["y"] > a["y"] + 3], key=lambda l: l["y"])
    colA = col(A_lines, a["x"], a["x"] + 80, a["x"] + 220)
    colA = [c for c in colA if "STANDARD EQUIPMENT SHOWN" not in c["t"]]
    # contiguous block only (stop at a vertical gap)
    blk, prev = [], None
    for c in colA:
        if (prev is not None and c["y"] - prev > 22) or re.match(r"^(TOTAL |DESTINATION CHARGE)", c["t"]) or STOP_RE.match(c["t"]): break
        blk.append(c); prev = c["y"]
    # continuation column: lines just above TOTAL OPTIONS, same x, contiguous upward
    B_lines = [l for l in pg if l["y"] < b["y"] - 2]
    colB = sorted(col(B_lines, b["x"], b["x"] + 80, b["x"] + 230), key=lambda c: -c["y"])
    blkB, prev = [], b["y"]
    same_col = abs(a["x"] - b["x"]) < 12 and a["y"] < b["y"]
    for c in ([] if same_col else colB):
        if prev - c["y"] > 30 or "WWW." in c["t"].upper() or c["t"].upper().startswith("VISIT US") or STOP_RE.match(c["t"]): break
        blkB.append(c); prev = c["y"]
    # columns strictly between the header's column and the TOTAL OPTIONS column are entirely option lines (the label text flows column to column)
    mids = []
    if not same_col and b["x"] - a["x"] > 150:
        import collections
        xs = collections.Counter(round(l["x"]) for l in pg if a["x"] + 100 < l["x"] < b["x"] - 100 and l["y"] > 100 and not NUM_RE.match(l["t"].replace(" ", "")))
        cols = sorted(x for x, n in xs.items() if n >= 3)
        merged = []
        for x in cols:
            if not merged or x - merged[-1] > 12: merged.append(x)
        for cx in merged:
            cl = sorted(col([l for l in pg if l["y"] > 100], cx, cx + 80, cx + 230), key=lambda c: c["y"])
            blkM, prev = [], None
            for c in cl:
                if (prev is not None and c["y"] - prev > 22) or re.match(r"^(TOTAL |DESTINATION CHARGE|OPTIONS INSTALLED|STANDARD EQUIPMENT)", c["t"]) or STOP_RE.match(c["t"]): break
                blkM.append(c); prev = c["y"]
            if blkM: blkM[0]["colstart"] = True
            mids += blkM
    for blk_ in (blk, mids, blkB):
        pass
    for c in (blk[:1] + list(reversed(blkB))[:1]): c["colstart"] = True
    raw = blk + mids + list(reversed(blkB))
    items, last_bullet = [], False
    for r in raw:
        t = r["t"]
        if t.startswith(("•", "·", "*")):
            if items: items[-1]["includes"].append(t.lstrip("•·* ").strip()); last_bullet = True
            continue
        if last_bullet and r["price"] is None and items and items[-1]["includes"] and (items[-1]["includes"][-1].endswith("-") or r.get("colstart")):
            items[-1]["includes"][-1] += ("" if items[-1]["includes"][-1].endswith("-") else " ") + t      # bullet text wrapped (hyphen, or into the next column)
            continue
        if r["ind"] > 2.5 and r["price"] is None and items:     # indented = wrapped text of the line above
            if last_bullet and items[-1]["includes"]: items[-1]["includes"][-1] += " " + t
            else: items[-1]["text"] += " " + t
            continue
        last_bullet = False
        if items and r["price"] is None and items[-1]["text"].rstrip().endswith(":") and not t.upper().startswith(("PACKAGE",)):
            items[-1]["includes"].append(t); last_bullet = True      # 'PACKAGE NAME:' followed by its contents without bullets
            continue
        if items and r["price"] is None and _is_wrap(items[-1]["text"], t):
            items[-1]["text"] += " " + t
            continue
        items.append({"text": t, "price": r["price"], "price_shown": r["price"] is not None, "includes": [], "amb": r["price"] is None})
    ext = _find(L, r"^EXTERIOR:"); intr = _find(L, r"^INTERIOR:")
    exterior = ext["t"].split(":", 1)[1].strip() if ext else None
    interior = intr["t"].split(":", 1)[1].strip() if intr else None
    def _right(anchor):
        if not anchor: return None
        c = [l for l in pg if abs(l["y"] - anchor["y"]) < 3 and l["x"] > anchor["x2"] + 5]
        return min(c, key=lambda l: l["x"])["t"] if c else None
    engine, transmission = _right(ext), _right(intr)
    title = None
    for l in sorted(pg, key=lambda l: l["y"]):
        m = re.match(r"^(20\d\d)\s+([A-Z0-9].+)$", l["t"])
        if m and len(l["t"]) < 60 and not NUM_RE.match(l["t"]): title = l["t"]; break
    s = round(sum(i["price"] or 0 for i in items), 2)
    check = {"sum_option_prices": s, "total_options": tot_opt, "base": base, "total_vehicle_and_options": tot_vo}
    ok = tot_opt is not None and abs(s - tot_opt) < 0.51 and base is not None and (tot_vo is None or abs(base + tot_opt - tot_vo) < 0.51)
    for i in items:
        n = norm(i["text"])
        i["kind"] = ("paint" if exterior and norm(exterior) == n else "engine" if n.startswith(("ENGINE", "PROPULSION")) else
                     "transmission" if n.startswith("TRANSMISSION") else "dealer_installed" if "DEALER INSTALLED" in n else "option")
    return {"ok": bool(ok and title), "why": None if ok and title else ("label title not found" if ok else f"option prices add up to {s:,.2f} but the label says TOTAL OPTIONS {tot_opt}"),
            "title": title, "year": int(title[:4]) if title else None, "base_msrp": base, "total_options": tot_opt, "destination": _value_right_of(L, dest),
            "total_price": _value_right_of(L, tvp, 200), "exterior": exterior, "interior": interior, "engine": engine, "transmission": transmission, "lines": items,
            "rpo": [c for c in (emb.get("Options") or []) if c], "vin": emb.get("vin"), "model_code": (emb.get("mmc_code") or "").strip() or None, "check": check, "parser": PARSER_VERSION}

# ------------------------------------------------------------------ fetch + cache (per VIN)
def _cp(vin, ext): os.makedirs(CACHE, exist_ok=True); return os.path.join(CACHE, f"{vin}.{ext}")
def cached(vin):
    """Cached record for a VIN (re-parsed from the cached PDF when the parser changed). None = never fetched."""
    try:
        d = json.load(open(_cp(vin, "json")))
    except (OSError, ValueError): return None
    if d.get("pdf") and os.path.exists(d["pdf"]) and (d.get("parsed") or {}).get("parser") != PARSER_VERSION:
        d["parsed"] = parse_pdf(d["pdf"])
        try: json.dump(d, open(_cp(vin, "json"), "w"))
        except OSError: pass
    return d

def get(vin, url, fetch, listing_host=None, refetch=False):
    """Fetch (or reuse the cached) sticker for one VIN. Only the listing's own sticker link is used."""
    import urllib.parse
    vin = (vin or "").upper()
    if not re.match(r"^[A-HJ-NPR-Z0-9]{17}$", vin): return {"vin": vin, "status": "bad_vin"}
    c = cached(vin)
    if c and not refetch: return c
    rec = {"vin": vin, "url": url, "fetched_at": now_iso(), "source": "listing's window-sticker link"}
    if not url:
        rec.update(status="no_link"); json.dump(rec, open(_cp(vin, "json"), "w")); return rec
    if listing_host and urllib.parse.urlsplit(url).hostname != listing_host:
        rec.update(status="link_off_site"); return rec
    try:
        final, ctype, body = fetch.get(url, "application/pdf")
    except Exception as e:
        rec.update(status="fetch_failed", why=str(e)[:200]); json.dump(rec, open(_cp(vin, "json"), "w")); return rec
    if not body.startswith(b"%PDF"):
        rec.update(status="not_pdf", content_type=ctype); json.dump(rec, open(_cp(vin, "json"), "w")); return rec
    p = _cp(vin, "pdf"); open(p, "wb").write(body)
    rec.update(status="ok", pdf=p, sha1=hashlib.sha1(body).hexdigest(), parsed=parse_pdf(p))
    if rec["parsed"].get("vin") and rec["parsed"]["vin"] != vin: rec.update(status="vin_mismatch")
    json.dump(rec, open(_cp(vin, "json"), "w"))
    return rec

def usable(rec): return bool(rec and rec.get("status") == "ok" and (rec.get("parsed") or {}).get("ok"))

# ------------------------------------------------------------------ strict comparison
def _cmp_lines(st):
    out = {}
    for i in st["lines"]:
        if i["kind"] == "paint" and not i.get("price"): continue     # an unpriced (no-charge) paint line is not an option line for the match
        out.setdefault(norm(i["text"]), i)
    return out

def _pt(v, kind):
    n = norm(v)
    n = re.sub(r"^(ENG|ENGINE|TRANSMISSION|TRANS)\s+", "", n).strip()
    if not n or n == "NONE": return None
    pat = r"\b(ENG|ENGINE|MOTOR|ELECTRIC|V8|V6|I4|TURBO|DIESEL|HYBRID|DURAMAX|ECOTEC|TURBOMAX|\d L)\b" if kind == "e" else r"\b(SPEED|CVT|AUTO|AUTOMATIC|MANUAL|VARIABLE|DRIVE UNIT)\b"
    return n if re.search(pat, n) or re.search(r"\d\s?L\b", n) else None
def _pt_differs(a, b, kind):
    x, y = _pt(a, kind), _pt(b, kind)
    return bool(x and y and x != y)     # compared only when both labels print it

def compare(own, rival):
    """own/rival: parsed sticker dicts (ok=True). Returns status exact | differ | trim_differs, the line diff and $ per line as printed."""
    if norm(own["title"]) != norm(rival["title"]):
        st = "trim_differs"
    elif own.get("model_code") and rival.get("model_code") and own["model_code"] != rival["model_code"]:
        st = "model_code_differs"
    elif _pt_differs(own.get("engine"), rival.get("engine"), "e") or _pt_differs(own.get("transmission"), rival.get("transmission"), "t"):
        st = "powertrain_differs"
    else:
        st = None
    A, B = _cmp_lines(own), _cmp_lines(rival)
    only_y = [A[k] for k in A if k not in B]; only_r = [B[k] for k in B if k not in A]
    both = [{"text": A[k]["text"], "yours": A[k].get("price"), "rival": B[k].get("price")} for k in A if k in B]
    price_diff_same_line = [x for x in both if (x["yours"] or 0) != (x["rival"] or 0)]
    n = len(only_y) + len(only_r)
    status = st or ("exact" if n == 0 else "differ")
    v = lambda i: {"text": i["text"], "price": i.get("price"), "kind": i["kind"], "includes": i.get("includes", [])}
    return {"status": status, "differing_lines": n, "only_yours": [v(i) for i in only_y], "only_rival": [v(i) for i in only_r], "on_both": both,
            "same_line_price_differs": price_diff_same_line,
            "only_yours_priced": round(sum(i.get("price") or 0 for i in only_y), 2), "only_rival_priced": round(sum(i.get("price") or 0 for i in only_r), 2),
            "rpo_only_yours": sorted(set(own.get("rpo", [])) - set(rival.get("rpo", []))), "rpo_only_rival": sorted(set(rival.get("rpo", [])) - set(own.get("rpo", []))),
            "label": {"exact": "Exact sticker match", "differ": f"Not a match — {n} option line{'s' if n != 1 else ''} differ", "trim_differs": "Not a match — label trim differs", "powertrain_differs": "Not a match — engine or transmission differs",
                      "model_code_differs": f"Not a match — GM model code differs ({own.get('model_code')} vs {rival.get('model_code')}: cab, bed, drivetrain or body)"}[status],
            "model_code": {"yours": own.get("model_code"), "rival": rival.get("model_code")},
            "powertrain": {"yours": [own.get("engine"), own.get("transmission")], "rival": [rival.get("engine"), rival.get("transmission")]}}

def match_label(rec_own, rec_rival, cmp=None):
    if not usable(rec_own) or not usable(rec_rival): return "No sticker — can't verify"
    return (cmp or compare(rec_own["parsed"], rec_rival["parsed"]))["label"]

# ------------------------------------------------------------------ wrapped top-level lines
def learn_joins(parsed_list, min_seen=2):
    """A top-level unpriced line L printed right under item P is a wrapped part of P (e.g. 'CALIFORNIA EMISSIONS' + 'REQUIREMENT')
    when, across all labels read, L only ever appears right after P and P is always followed by L (seen at least min_seen times)."""
    import collections
    after, seen_l, seen_p, follow = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    for p in parsed_list:
        ls = p.get("lines") or []
        for i, it in enumerate(ls):
            n = norm(it["text"]); seen_p[n] += 1
            if it.get("amb"): seen_l[n] += 1
            if i + 1 < len(ls) and ls[i + 1].get("amb"):
                after[(n, norm(ls[i + 1]["text"]))] += 1
    joins = set()
    for (pn, ln), c in after.items():
        if c >= min_seen and c == seen_l[ln] and c == seen_p[pn]: joins.add((pn, ln))
    return joins

def apply_joins(parsed, joins):
    if not joins or not parsed.get("lines"): return parsed
    out = []
    for it in parsed["lines"]:
        if out and it.get("amb") and (norm(out[-1]["text"]), norm(it["text"])) in joins and not out[-1].get("_joined"):
            out[-1] = {**out[-1], "text": out[-1]["text"] + " " + it["text"], "includes": out[-1]["includes"] + it["includes"], "_joined": True}
        else: out.append(dict(it))
    return {**parsed, "lines": out}

# ------------------------------------------------------------------ fetch during the regular inventory read
def sync_for_tenant(own_units, comp_unit_lists, budget=None, log=None):
    """Fetch (politely, cached per VIN) the window stickers the listings link to, only for cars that have a same year/make/model/trim
    counterpart on the other side (those are the only ones a strict match can use). Returns counts for the status file."""
    import threading, urllib.parse, collections
    from ..netguard import Fetcher
    budget = int(os.environ.get("DEALERBOT_STICKER_BUDGET") or budget or 120)
    def key(u):
        try: return (u.get("condition") == "new", int(u.get("year")), norm(u.get("make")), norm(u.get("model")), norm(u.get("trim")))
        except (TypeError, ValueError): return None
    own_keys = {key(u) for u in own_units if key(u)}
    riv_keys = set()
    for us in comp_unit_lists: riv_keys |= {key(u) for u in us if key(u)}
    both = own_keys & riv_keys
    need = [u for u in list(own_units) + [x for us in comp_unit_lists for x in us] if key(u) in both and u.get("vin")]
    counts = collections.Counter()
    todo = collections.defaultdict(list)
    for u in need:
        c = cached(u["vin"])
        if c: counts["cached_ok" if usable(c) else "cached_unusable"] += 1; continue
        if not u.get("window_sticker_url"): counts["no_link"] += 1; continue
        todo[urllib.parse.urlsplit(u["window_sticker_url"]).hostname].append(u)
    def run(host, us):
        f = Fetcher(max_requests=budget + 5, log=log)
        for u in us[:budget]:
            r = get(u["vin"], u["window_sticker_url"], f, listing_host=urllib.parse.urlsplit(u.get("detail_url") or u["window_sticker_url"]).hostname)
            counts["fetched_ok" if usable(r) else "fetched_" + str(r.get("status"))] += 1
        counts["deferred_to_next_read"] += max(0, len(us) - budget)
    T = [threading.Thread(target=run, args=(h, us), daemon=True) for h, us in todo.items()]
    [t.start() for t in T]; [t.join() for t in T]
    return {"candidates": len(need), **counts, "at": now_iso()}
