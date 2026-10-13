"""SIMULATED example tenant data. Everything here is invented for demonstration (fictional people, @example.com, 555-01xx).
It is generated on request, never written to any real tenant, and every API/UI surface that shows it labels it SIMULATED."""
import datetime, random

EXAMPLE_ID = "example-motors"
FIRST = ["Jordan", "Lucía", "Maya", "Marcus", "Taylor", "Chris", "Dana", "Sam", "Riley", "Avery", "Priya", "Ben", "Noah", "Elena", "Owen", "Grace", "Diego", "Hannah", "Kim", "Lee"]
LAST = ["Sample", "Hernández", "Torres", "Reed", "Nguyen", "Patel", "Brooks", "Okafor", "Chen", "Johnson", "Shah", "Carter", "Kim", "Ruiz", "Price", "Liu", "Morales", "Wells", "Ortiz", "Grant"]
UNITS = [("2026", "Chevrolet", "Silverado 1500", "LT", "EX1234"), ("2026", "Chevrolet", "Equinox", "LT", "EX2107"), ("2026", "Chevrolet", "Trax", "LS", "EX3022"),
         ("2026", "Chevrolet", "Traverse", "LT", "EX3208"), ("2026", "Chevrolet", "Tahoe", "LT", "EX5010"), ("2026", "Chevrolet", "Blazer EV", "RS", "EX4120")]
SOURCES = ["CarGurus", "Cars.com", "Autotrader", "TrueCar", "Website", "Facebook"]


def build(now=None):
    now = now or datetime.datetime.now().astimezone()
    rnd = random.Random(20260929)
    leads, acts, rows = [], [], []
    for i in range(34):
        recv = now - datetime.timedelta(minutes=rnd.randint(20, 60 * 24 * 26))
        y, mk, md, tr, stock = UNITS[i % len(UNITS)]
        f, l = FIRST[i % len(FIRST)], LAST[(i * 7 + 3) % len(LAST)]
        lid = f"S{i:03d}"
        lead = {"id": lid, "first": f, "last": l, "email": f"{f.lower().replace('í','i')}.{i}@example.com", "phone": f"415-555-01{i:02d}", "phone10": f"41555501{i:02d}",
                "vehicle": {"year": y, "make": mk, "model": md, "trim": tr, "stock": stock, "vin": "", "condition": "new", "interest": "buy", "price": "", "price_type": "", "comments": ""},
                "source": SOURCES[i % len(SOURCES)], "received_at": recv.replace(microsecond=0).isoformat(), "test": False, "status": "new", "comments": "Simulated example lead.", "simulated": True}
        leads.append(lead)
        roll = rnd.random()
        age_min = (now - recv).total_seconds() / 60
        if age_min > 45 and roll < .16:
            continue                                             # missed
        if age_min <= 45 and roll < .5:
            continue                                             # still waiting
        resp = rnd.choice([90, 240, 420, 900, 1500, 3600 * 3]) if roll < .8 else rnd.randint(4000, 30000)
        t = recv + datetime.timedelta(seconds=resp)
        if t > now:
            t = now - datetime.timedelta(minutes=1)
        acts.append({"id": f"SA{i}a", "kind": "reply_sent", "lead_id": lid, "at": t.replace(microsecond=0).isoformat(), "delivery": "sent", "summary": "Simulated reply", "source": "simulated"})
        if rnd.random() < .5:
            acts.append({"id": f"SA{i}b", "kind": "followup_sent", "lead_id": lid, "at": (t + datetime.timedelta(days=1)).replace(microsecond=0).isoformat() if t + datetime.timedelta(days=1) < now else t.isoformat(), "delivery": "sent", "summary": "Simulated follow-up", "source": "simulated"})
        if rnd.random() < .3:
            acts.append({"id": f"SA{i}c", "kind": "appointment_set", "lead_id": lid, "at": (t + datetime.timedelta(hours=5)).replace(microsecond=0).isoformat(), "delivery": "sent", "source": "simulated"})
    # price-match action with alerts to two waiting shoppers
    pm_time = now - datetime.timedelta(days=9)
    acts.append({"id": "SPM1", "kind": "price_match_approved", "action_id": "PM1", "at": pm_time.isoformat(), "delivery": "sent", "unit": "2026 Equinox LT (EX2107)", "from_price": 31740, "to_price": 30990, "competitor": "Example Valley Motors (fictional)", "basis": "fictional rival price"})
    eq = [l for l in leads if l["vehicle"]["model"] == "Equinox"][:4]
    for k, l in enumerate(eq):
        acts.append({"id": f"SPMA{k}", "kind": "price_match_alert_sent", "action_id": "PM1", "lead_id": l["id"], "at": (pm_time + datetime.timedelta(minutes=30 + k)).isoformat(), "delivery": "sent", "source": "simulated"})
    # outcomes: simulated CRM export rows
    def row(l, status, days_ago, gross=None):
        d = now - datetime.timedelta(days=days_ago)
        return {"first": l["first"], "last": l["last"], "email": l["email"], "phone10": l["phone10"], "stock": l["vehicle"]["stock"], "vin": "", "status": status, "status_raw": status,
                "date": d.replace(microsecond=0).isoformat(), "gross": gross, "salesperson": "Simulated Rep", "source": l["source"], "key": f"{l['id']}-{status}", "simulated": True}
    if eq:
        rows.append(row(eq[0], "sold", 3, 2450)); rows.append(row(eq[1], "lost", 4)); 
    others = [l for l in leads if l not in eq and any(a.get("lead_id") == l["id"] for a in acts)]
    rows.append(row(others[0], "sold", 5, 1875)); rows.append(row(others[1], "sold", 2, None)); rows.append(row(others[2], "lost", 6))
    rows.append({"first": "Walk", "last": "In-Sample", "email": "walkin@example.com", "phone10": "", "stock": "EX9999", "vin": "", "status": "sold", "status_raw": "Sold", "date": (now - datetime.timedelta(days=1)).isoformat(), "gross": 3100, "salesperson": "Simulated Rep", "source": "Walk-in", "key": "walk1", "simulated": True})
    return {"cfg": {"missed_after_minutes": 30, "influence_days": 14, "manager_email": "manager@example-motors.example"}, "leads": leads, "activity": acts,
            "outcomes": {"rows": rows, "imports": [{"id": "SIM", "filename": "simulated-sold-log.csv", "at": now.isoformat(), "source": "simulated", "rows_accepted": len(rows), "rows_new": len(rows), "rows_rejected": 0}]}}
