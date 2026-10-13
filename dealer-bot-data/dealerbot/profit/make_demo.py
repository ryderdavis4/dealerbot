"""Builds the SIMULATED demo tenant 'example-motors' (fictional dealership, fictional rivals) in the SAME file format as a real
synced tenant, so the exact same analysis code runs on it. Nothing here is real. Regenerated at most once a day."""
import os, json, random, datetime, hashlib
from ..pricing.store import atomic_write, read_json
from .. import engine as E

DEMO_ID = "example-motors"
RIVALS = [("north", "Example North Auto (fictional)"), ("valley", "Example Valley Motors (fictional)"), ("harbor", "Example Harbor Auto (fictional)")]
SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_seed.json")

def _iso(d):
    return d.replace(microsecond=0).isoformat()

def _vin(prefix, i):
    return (prefix + hashlib.md5(f"{prefix}{i}".encode()).hexdigest().upper())[:17]

DEMO_VERSION = 2
MENU = [("CONVENIENCE PACKAGE", 595.0), ("TECHNOLOGY PACKAGE", 1195.0), ("SUNROOF, POWER", 1495.0), ("TRAILERING PACKAGE", 795.0),
        ("Z71 OFF-ROAD PACKAGE", 1295.0), ("HEATED SEATS & WHEEL", 695.0), ("20\" WHEEL PACKAGE", 1495.0), ("RED TINTCOAT PAINT", 495.0), ("ALL-WEATHER FLOOR LINERS (DEALER INSTALLED)", 225.0)]

def _sticker(u, lines, rnd_tag):
    """SIMULATED window sticker for the fictional demo store (marked DEMO everywhere). Lets the strict sticker match be demonstrated."""
    tot = round(sum(p for _, p in lines), 2)
    return {"ok": True, "demo": True, "title": f"{u['year']} {u['model'].upper()} {u['trim'].upper()}", "engine": "DEMO ENGINE", "transmission": "DEMO TRANSMISSION",
            "exterior": (u.get("exterior_color") or "").upper(), "base_msrp": (u.get("msrp") or u["advertised_price_with_fees"]) - tot, "total_options": tot, "rpo": [],
            "lines": [{"text": t, "price": p, "kind": "paint" if "PAINT" in t else ("dealer_installed" if "DEALER INSTALLED" in t else "option"), "includes": []} for t, p in lines],
            "note": "DEMO: simulated sticker lines for a fictional dealer. Not a real window sticker."}

def ensure(force=False):
    d = E.tenant_dir(DEMO_ID)
    cfgp = os.path.join(d, "config.json")
    stamp = read_json(os.path.join(d, "demo_stamp.json"), {}) or {}
    today = datetime.date.today().isoformat()
    if not force and stamp.get("day") == today and stamp.get("v") == DEMO_VERSION and os.path.exists(os.path.join(d, "inventory.json")):
        return
    now = datetime.datetime.now().astimezone()
    seed = json.load(open(SEED))["inventory"]
    rnd = random.Random(20260929)
    cfg = {"id": DEMO_ID, "store_name": "Example Motors", "website_url": "https://www.example.com/", "brands": ["Chevrolet"], "platform": None,
           "competitors": [{"id": c, "name": n, "website_url": f"https://www.example-{c}.com/", "brands": ["Chevrolet"]} for c, n in RIVALS],
           "created_at": _iso(now), "public": False, "demo": True, "refresh_hours": 6,
           "note": "SIMULATED demo dealership. Fictional names, fictional prices. Never synced from any real site."}
    os.makedirs(os.path.join(d, "competitors"), exist_ok=True)
    atomic_write(cfgp, cfg)
    own, comps = [], {c: [] for c, _ in RIVALS}
    n = 64
    for i in range(n):
        s = seed[i % len(seed)]
        used = s["cond"] == "Used" or (i >= 40 and i % 3 == 0)
        year = s["year"] if not used else rnd.choice([2022, 2023, 2024, 2025])
        miles = (s.get("miles") or 0) if s["cond"] == "Used" else (rnd.choice([9000, 14000, 22000, 31000, 44000]) if used else rnd.choice([5, 9, 12, 18]))
        msrp = None if used else round(s["price"] * rnd.uniform(1.03, 1.08) / 5) * 5
        price = round(s["price"] * (1 + ((i * 7) % 9 - 4) / 100) / 5) * 5 - (i // len(seed)) * 0 + (i // len(seed)) * 35
        if used:
            price = round(price * 0.78 / 5) * 5
        # days in stock: skewed, deterministic
        days = [6, 12, 19, 27, 34, 41, 48, 57, 63, 71, 79, 86, 94, 108, 121, 140, 168, 197][(i * 5 + (i // 7)) % 18] + (i % 4)
        inv_date = (now.date() - datetime.timedelta(days=days))
        vin = _vin("EXMP", i)
        trim = s["trim"] if not used else rnd.choice([s["trim"], s["trim"], "Premier", "LT"])
        u = {"vin": vin, "stock_number": f"{'U' if used else 'EX'}{7000 + i}", "condition": "used" if used else "new", "certified": bool(used and i % 6 == 0), "year": year, "make": "Chevrolet",
             "model": s["model"], "trim": trim, "name": f"{year} Chevrolet {s['model']} {trim}", "body": None, "exterior_color": s["color"], "engine": None, "mileage": miles, "msrp": msrp,
             "dealer_price": price, "advertised_price_with_fees": price, "advertised_headline_price": price, "rebates_included": [], "conditional_offers": [], "conditional_total": 0,
             "call_for_price": False, "status": "In Stock", "in_transit": False, "inventory_date": inv_date.strftime("%Y/%m/%d"), "detail_url": None, "photo_url": None,
             "captured_at": _iso(now), "first_seen_at": _iso(now - datetime.timedelta(days=1)), "last_changed_at": _iso(now - datetime.timedelta(days=1)), "price_history": []}
        k = 1 + (i % 3)
        my_lines = [MENU[(i + j * 3) % len(MENU)] for j in range(k)]
        if i % 11 != 7: u["sticker"] = _sticker(u, my_lines, i)          # a few demo units have no sticker -> "No sticker — can't verify"
        own.append(u)
        for c, _ in RIVALS:
            r = rnd.random()
            if r < 0.28:
                continue
            delta = round(rnd.uniform(-0.045, 0.04) * price / 5) * 5
            cp = price + delta
            cu = dict(u, vin=_vin("RIV" + c[:2].upper(), i), stock_number=f"{c[:2].upper()}{i}", advertised_price_with_fees=cp, advertised_headline_price=cp, dealer_price=cp,
                      inventory_date=(now.date() - datetime.timedelta(days=rnd.randint(4, 120))).strftime("%Y/%m/%d"), price_history=[],
                      mileage=(miles + rnd.randint(-2500, 2500)) if used else miles, first_seen_at=_iso(now - datetime.timedelta(days=30)))
            cu["mileage"] = max(0, cu["mileage"])
            rs = rnd.random()
            if rs < 0.58: cu["sticker"] = _sticker(cu, my_lines, i)                                   # exact sticker match
            elif rs < 0.80: cu["sticker"] = _sticker(cu, my_lines[:-1] if len(my_lines) > 1 else my_lines + [MENU[(i + 5) % len(MENU)]], i)   # one line differs
            elif rs < 0.92: cu["sticker"] = _sticker(cu, my_lines + [MENU[(i + 4) % len(MENU)], MENU[(i + 7) % len(MENU)]], i)                # extra packages
            else: cu.pop("sticker", None)                                                              # rival sticker missing
            if used:   # keep the same mileage band so the (looser) used match applies
                cu["mileage"] = miles
            # some rivals dropped recently (this is what the Rival moves feed shows)
            if i % 5 == 1 and r > 0.4 and c in ("valley", "north"):
                drop = round(rnd.choice([450, 700, 950, 1300, 1800]) / 5) * 5
                cu["price_history"] = [{"at": _iso(now - datetime.timedelta(days=7)), "advertised_price_with_fees": cp + drop, "status": "In Stock"}]
                cu["last_changed_at"] = _iso(now - datetime.timedelta(hours=rnd.choice([3, 9, 20, 30, 52])))
                cu["dealer_price"] = cp
                if delta > -drop:   # make sure our unit really is above the new rival price
                    cp2 = price - drop // 2
                    cu["advertised_price_with_fees"] = cu["advertised_headline_price"] = cp2
                    cu["price_history"][0]["advertised_price_with_fees"] = cp2 + drop
            comps[c].append(cu)
    doc = {"store": {"name": cfg["store_name"], "website_url": cfg["website_url"], "platform": "simulated"}, "captured_at": _iso(now), "status": "ok",
           "counts": {"total": len(own), "new": sum(1 for u in own if u["condition"] == "new"), "used": sum(1 for u in own if u["condition"] == "used"), "with_price": len(own)},
           "errors": [], "stale": False, "units": own, "simulated": True}
    atomic_write(os.path.join(d, "inventory.json"), doc)
    for c, nm in RIVALS:
        atomic_write(os.path.join(d, "competitors", c + ".json"), {"store": {"name": nm, "website_url": f"https://www.example-{c}.com/", "platform": "simulated"}, "captured_at": _iso(now),
                     "status": "ok", "counts": {"total": len(comps[c])}, "errors": [], "stale": False, "units": comps[c], "simulated": True})
    atomic_write(os.path.join(d, "status.json"), {"tenant": DEMO_ID, "status": "ok", "last_run_finished": _iso(now), "simulated": True, "stores": {}})
    atomic_write(os.path.join(d, "demo_stamp.json"), {"day": today, "at": _iso(now), "v": DEMO_VERSION})
    try:
        from ..pricing import events as EV
        p = os.path.join(EV.STATE_ROOT, DEMO_ID)
        for f in ("events.jsonl", "snapshot.json"):
            try: os.remove(os.path.join(p, f))
            except OSError: pass
        EV.ingest(DEMO_ID)
    except Exception:
        pass
