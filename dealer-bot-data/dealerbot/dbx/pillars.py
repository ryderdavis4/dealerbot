"""The three product pillars that need their own state:
  price prefs  - the dealer's 'shopper drive-over gap' (USER INPUT, default $1,000 = Ryder's rule of thumb, not a statistic).
  CRM schedule - book an appointment / schedule a follow-up on a lead; stored per store (per browser sandbox on the DEMO store);
                 sent to the dealer's own CRM as ADF/XML when outbound webhook delivery is configured (never to a customer).
  posts        - inventory posts drafted from real units, a posting cadence, a content calendar, manager approval.
                 Publishing to social accounts is NOT connected: approved posts wait in 'ready' (Ready to publish) for export.
Nothing here sends anything to a shopper. Email and SMS stay OFF."""
import os, re, json, time, datetime, secrets, zoneinfo
from ..pricing.store import read_json, atomic_write, now_iso, lock

class PillarErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

MANAGERS = ("gm", "gsm", "sales_mgr", "used_mgr", "internet_mgr")
LEAD_ACTORS = ("gm", "gsm", "sales_mgr", "internet_mgr")
DEFAULT_DRIVE_GAP = 1000

def _id(prefix): return prefix + secrets.token_hex(6)

def _tz(ctx):
    name = "America/Chicago"
    if ctx.mode == "account":
        try:
            from .. import service
            t = service.tenant_row(ctx.tid)
            if t and t["timezone"]: name = t["timezone"]
        except Exception:
            pass
    try: return zoneinfo.ZoneInfo(name)
    except Exception: return zoneinfo.ZoneInfo("America/Chicago")

def _iso(ts, tz): return datetime.datetime.fromtimestamp(ts, tz).isoformat(timespec="seconds")

def _parse_when(v, tz):
    """'2026-10-09T10:00' (store local time) or an ISO string with offset, or epoch seconds."""
    if isinstance(v, (int, float)): return float(v)
    s = str(v or "").strip()
    if not s: raise PillarErr(400, "validation failed", ["when: a date and time is required"])
    if re.match(r"^\d{9,11}(\.\d+)?$", s): return float(s)
    try: d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError: raise PillarErr(400, "validation failed", ["when: use YYYY-MM-DDTHH:MM"])
    if d.tzinfo is None: d = d.replace(tzinfo=tz)
    return d.timestamp()

# ------------------------------------------------------------------ price prefs (drive-over gap)
def price_prefs(ctx):
    d = read_json(ctx.scope.p("price_prefs.json"), {}) or {}
    gap = d.get("drive_gap")
    return {"drive_gap": gap if gap is not None else DEFAULT_DRIVE_GAP, "is_default": gap is None, "tag": "USER INPUT",
            "label": "Shopper drive-over gap", "copy": "A shopper will drive across town to save this much.",
            "note": ("Default $1,000 is Ryder Davis's rule of thumb. "
                     "It is not a statistic or a study. Change it to your own number."),
            "updated_at": d.get("updated_at"), "updated_by": d.get("updated_by")}

def save_price_prefs(ctx, body):
    if ctx.role not in MANAGERS: raise PermissionError("Your role cannot change pricing settings")
    v = body.get("drive_gap")
    try: v = float(str(v).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError): raise PillarErr(400, "validation failed", ["drive_gap: a dollar amount is required"])
    if not (0 <= v <= 20000): raise PillarErr(400, "validation failed", ["drive_gap: between $0 and $20,000"])
    with lock(): atomic_write(ctx.scope.p("price_prefs.json"), {"drive_gap": round(v), "updated_at": now_iso(), "updated_by": ctx.actor})
    return price_prefs(ctx)

# ------------------------------------------------------------------ CRM: leads with state + schedule
def _all_leads(ctx):
    from ..profit import engine as EN
    leads, src, _conn = EN._leads(ctx)
    states, _m, _n = EN._lead_states([dict(l) for l in leads])
    st = {}
    for k, lab in (("hot", "HOT"), ("at_risk", "AT RISK"), ("follow_up", "FOLLOW-UP"), ("reactivation", "REACTIVATION")):
        for l in states[k]: st[l["id"]] = lab
    return leads, st, src

def _sched(ctx): return read_json(ctx.scope.p("crm_schedule.json"), []) or []
def _save_sched(ctx, rows): atomic_write(ctx.scope.p("crm_schedule.json"), rows[-2000:])

def crm_leads(ctx):
    from ..profit import roles as R
    if not R.can_view(ctx.role, "leads"): raise PermissionError("Leads are not in your role's view")
    leads, st, src = _all_leads(ctx)
    tz = _tz(ctx); now = time.time()
    by_lead = {}
    for s in _sched(ctx):
        if s.get("status") != "cancelled": by_lead.setdefault(s["lead_id"], []).append(s)
    out = []
    for l in leads:
        state = st.get(l["id"])
        if not state:
            state = "SOLD" if l.get("outcome") == "sold" else "LOST" if l.get("outcome") == "lost" else "APPOINTMENT" if l.get("appt") else "ANSWERED" if l.get("first_response_at") else "OLDER"
        sch = sorted(by_lead.get(l["id"], []), key=lambda s: s["start_ts"])
        out.append({"id": l["id"], "name": l["name"], "source": l.get("source"), "vehicle": l.get("vehicle"), "received_at": l.get("received_at"),
                    "first_response_at": l.get("first_response_at"), "state": state, "tag": "DEMO DATA" if l.get("tag") in ("DEMO", "DEMO DATA") else "ACTUAL",
                    "schedules": sch, "next": next((s for s in sch if s["start_ts"] >= now - 3600), None)})
    order = {"HOT": 0, "AT RISK": 1, "FOLLOW-UP": 2, "REACTIVATION": 3, "APPOINTMENT": 4, "ANSWERED": 5, "OLDER": 6, "SOLD": 7, "LOST": 8}
    out.sort(key=lambda x: x["received_at"] or "", reverse=True)
    out.sort(key=lambda x: order.get(x["state"], 9))
    counts = {}
    for x in out: counts[x["state"]] = counts.get(x["state"], 0) + 1
    up = [s for s in _sched(ctx) if s.get("status") == "scheduled" and s["start_ts"] >= now - 3600]
    up.sort(key=lambda s: s["start_ts"])
    return {"leads": out[:400], "total": len(out), "counts": counts, "source": src, "demo": ctx.demo, "upcoming": up[:100], "timezone": str(tz),
            "states": {"HOT": "New and unanswered (30 min or less).", "AT RISK": "Unanswered longer than 30 minutes.", "FOLLOW-UP": "Answered, then quiet for 24 h+.",
                       "REACTIVATION": "14 to 90 days old with no outcome."},
            "note": "Scheduling stores the time in Dealer Bot and, when CRM delivery by webhook is set up, sends it to your own CRM as ADF/XML. Nothing is sent to the shopper."}

def _lead_record(ctx, lid):
    """Full contact record for ADF (account stores only)."""
    from .. import db
    from ..crm import service as CS
    try:
        r = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (lid, ctx.tid))
        if r:
            if r["is_test"]: raise PillarErr(409, "Test leads are never sent to a CRM")
            return CS._lead_obj(r)
    except PillarErr: raise
    except Exception:
        pass
    try:
        from ..integrations.vinsolutions import store as vs
        for l in vs.leads(ctx.tid):
            if l.get("id") == lid:
                if l.get("test"): raise PillarErr(409, "Test leads are never sent to a CRM")
                return {"id": lid, "first": l.get("first"), "last": l.get("last"), "email": l.get("email"), "phone": l.get("phone"), "vehicle": l.get("vehicle") or {},
                        "comments": l.get("comments"), "source": l.get("source"), "created_at": l.get("received_at")}
    except PillarErr: raise
    except Exception:
        pass
    raise PillarErr(404, "lead not found")

def schedule_adf(ctx, sid):
    from ..crm import adf as ADF
    s = next((x for x in _sched(ctx) if x["id"] == sid), None)
    if not s: raise PillarErr(404, "scheduled item not found")
    lead = _lead_record(ctx, s["lead_id"])
    kind = "appointment" if s["type"] == "appointment" else "followup"
    appt = {"id": s["id"], "start_ts": s["start_ts"], "status": "confirmed" if kind == "appointment" else "scheduled", "notes": s.get("note") or ""}
    return ADF.build(lead, ctx.cfg.get("store_name") or ctx.tid, kind, appointment=appt, approved_by=s.get("created_by"), approved_at=s.get("created_ts"))

def push_schedule(ctx, sid, audit):
    from ..crm import service as CS
    if ctx.mode != "account": return {"ok": False, "result": "demo", "note": "DEMO store: nothing is sent to any CRM."}
    if ctx.role not in LEAD_ACTORS: return {"ok": False, "result": "role", "note": "Saved. A manager who can act on leads sends it to the CRM."}
    cfg = CS.get_cfg(ctx.tid)
    if (cfg.get("mode") or "off") == "off":
        rec = {"ok": False, "result": "delivery_off", "note": "Saved in Dealer Bot. CRM delivery is off: set up the ADF webhook in step 4 to send it to your CRM.", "at": now_iso()}
    else:
        try: rec = CS.push(ctx, "schedule", sid, audit, xml=schedule_adf(ctx, sid))
        except CS.CrmErr as e: rec = {"ok": False, "result": "error", "note": e.msg, "at": now_iso()}
    with lock():
        rows = _sched(ctx)
        for s in rows:
            if s["id"] == sid: s["crm"] = {k: rec.get(k) for k in ("ok", "result", "note", "at", "mode")}
        _save_sched(ctx, rows)
    return rec

def create_schedule(ctx, body, audit):
    from ..profit import roles as R
    if not R.can_view(ctx.role, "leads"): raise PermissionError("Leads are not in your role's view")
    errs = []
    lid = str(body.get("lead_id") or "")[:60]
    typ = str(body.get("type") or "appointment")
    if typ not in ("appointment", "followup"): errs.append("type: appointment or followup")
    note = str(body.get("note") or "").replace("\x00", "").strip()[:300]
    tz = _tz(ctx)
    try: ts = _parse_when(body.get("when"), tz)
    except PillarErr as e: errs += e.details or [e.msg]; ts = None
    now = time.time()
    if ts is not None and not (now - 86400 < ts < now + 365 * 86400): errs.append("when: must be within the next year")
    if errs: raise PillarErr(400, "validation failed", errs)
    leads, st, _src = _all_leads(ctx)
    l = next((x for x in leads if x["id"] == lid), None)
    if not l: raise PillarErr(404, "lead not found")
    s = {"id": _id("s_"), "lead_id": lid, "lead_name": l["name"], "vehicle": l.get("vehicle"), "type": typ, "start_ts": ts, "start": _iso(ts, tz), "note": note,
         "status": "scheduled", "created_at": now_iso(), "created_ts": time.time(), "created_by": ctx.actor, "role": ctx.role, "crm": None,
         "tag": "DEMO DATA" if ctx.demo else "USER INPUT"}
    with lock():
        rows = _sched(ctx)
        if len([x for x in rows if x.get("status") == "scheduled"]) >= 1500: raise PillarErr(409, "Too many open scheduled items")
        rows.append(s); _save_sched(ctx, rows)
    audit("crm.schedule", lid, {"type": typ, "start": s["start"]})
    crm = None
    if body.get("send_to_crm", True):
        crm = push_schedule(ctx, s["id"], audit); s["crm"] = crm
    return {"schedule": s, "crm": crm}

def cancel_schedule(ctx, sid, audit):
    with lock():
        rows = _sched(ctx); s = next((x for x in rows if x["id"] == sid), None)
        if not s: raise PillarErr(404, "scheduled item not found")
        s["status"] = "cancelled"; s["cancelled_at"] = now_iso(); s["cancelled_by"] = ctx.actor
        _save_sched(ctx, rows)
    audit("crm.schedule_cancelled", s["lead_id"], {"id": sid})
    return {"schedule": s, "note": "Cancelled in Dealer Bot. If it was already sent to your CRM, cancel it there too."}

def pushable_schedules(ctx):
    from ..crm import service as CS
    pushed = {p.get("id") for p in CS.push_log(ctx.tid, 500) if p.get("ok") and p.get("kind") == "schedule"}
    return [{"kind": "schedule", "id": s["id"], "title": f"{'Appointment' if s['type'] == 'appointment' else 'Follow-up'}: {s['lead_name']}", "start": s["start"], "pushed": s["id"] in pushed}
            for s in reversed(_sched(ctx)) if s.get("status") == "scheduled"][:50]

# ------------------------------------------------------------------ scheduled posts
CHANNELS = [("facebook", "Facebook"), ("instagram", "Instagram"), ("gbp", "Google Business Profile"), ("x", "X")]
CH_IDS = [c for c, _ in CHANNELS]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
HORIZON_DAYS = 14

def _posts(ctx): return read_json(ctx.scope.p("posts.json"), {}) or {}
def _save_posts(ctx, d):
    d["posts"] = d.get("posts", [])[-600:]
    atomic_write(ctx.scope.p("posts.json"), d)

def _units(ctx):
    from ..pricing import api as PA
    try: a = PA._analyze(ctx)
    except Exception: return [], None
    return [r for r in a.get("rows", []) if r.get("price")], a

def _snap(ctx, r):
    return {"vin": r["vin"], "name": r["name"], "year": r.get("year"), "make": r.get("make"), "model": r.get("model"), "trim": r.get("trim"), "stock": r.get("stock"),
            "cond": r.get("cond"), "miles": r.get("miles"), "photo": r.get("photo"), "url": r.get("url"), "price": r.get("price"),
            "price_tag": "DEMO DATA" if ctx.demo else "ACTUAL", "price_captured_at": r.get("captured_at"), "days": r.get("days"),
            "price_note": ("Simulated price on the fictional DEMO store." if ctx.demo else "Advertised price read from your website at the capture time shown. Re-check before publishing: prices change.")}

def _caption(u):
    when = ""
    try: when = datetime.datetime.fromisoformat(u["price_captured_at"]).strftime("%b %-d")
    except Exception: pass
    bits = [f"{u['name']}" + (f" · {u['miles']:,} miles" if u.get("cond") == "used" and isinstance(u.get("miles"), (int, float)) else ""),
            f"Advertised at ${u['price']:,.0f}" + (f" (as listed on our website {when})" if when else "") + ". See the listing for current price and details.",
            f"Stock #{u['stock']}" if u.get("stock") else ""]
    if u.get("url"): bits.append(u["url"])
    return "\n".join(b for b in bits if b)

def _channels(v):
    ch = [c for c in (v or []) if c in CH_IDS]
    if not ch: raise PillarErr(400, "validation failed", ["channels: pick at least one of Facebook, Instagram, Google Business Profile, X"])
    return ch

def _post_view(p): return p

def posts_get(ctx):
    _topup(ctx)
    d = _posts(ctx); tz = _tz(ctx)
    posts = sorted(d.get("posts", []), key=lambda p: p.get("when_ts") or 0)
    return {"posts": posts, "cadence": d.get("cadence"), "timezone": str(tz), "demo": ctx.demo, "can_approve": ctx.role in MANAGERS,
            "channels": [{"id": c, "name": n, "status": "not_connected", "label": "Not connected — connect your account to publish"} for c, n in CHANNELS],
            "statuses": {"draft": "Waiting for manager approval", "ready": "Approved · Ready to publish (publishing is not connected: export or copy it)", "rejected": "Rejected"},
            "note": "Publishing to social accounts is not connected. Nothing is posted anywhere by Dealer Bot. Approved posts wait in Ready to publish for you to export or copy."}

def post_draft(ctx, body):
    units, _a = _units(ctx)
    vin = str(body.get("vin") or "")
    r = next((u for u in units if u["vin"] == vin), None)
    if not r: raise PillarErr(404, "That unit is not in the latest inventory read")
    ch = _channels(body.get("channels"))
    tz = _tz(ctx)
    ts = _parse_when(body.get("when"), tz) if body.get("when") else time.time() + 3600
    if not (time.time() - 3600 < ts < time.time() + 120 * 86400): raise PillarErr(400, "validation failed", ["when: within the next 120 days"])
    u = _snap(ctx, r)
    cap = str(body.get("caption") or "").replace("\x00", "").strip()[:1500] or _caption(u)
    p = {"id": _id("p_"), "vin": vin, "unit": u, "caption": cap, "channels": ch, "when_ts": ts, "when": _iso(ts, tz), "status": "draft", "source": "manual",
         "created_at": now_iso(), "created_by": ctx.actor, "publish": {"state": "not_connected", "note": "Not published. Social publishing is not connected."}}
    with lock():
        d = _posts(ctx); d.setdefault("posts", []).append(p); _save_posts(ctx, d)
    return {"post": p}

def _slots(cad, tz, start_ts, end_ts):
    hh, mm = [int(x) for x in cad["time"].split(":")]
    day = datetime.datetime.fromtimestamp(start_ts, tz).date()
    out = []
    while True:
        dt = datetime.datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
        if dt.timestamp() > end_ts: break
        if dt.timestamp() > start_ts and (cad["mode"] == "daily" or dt.weekday() in cad["days"]): out.append(dt.timestamp())
        day += datetime.timedelta(days=1)
    return out

def _pick_order(units, pick):
    if pick == "aged": return sorted(units, key=lambda r: -(r.get("days") or 0))
    if pick == "newest": return sorted(units, key=lambda r: (r.get("days") if r.get("days") is not None else 9999))
    if pick == "below_market": return sorted([r for r in units if r.get("position") in ("lower", "at_market")], key=lambda r: -(r.get("gap") or 0)) + [r for r in units if r.get("position") not in ("lower", "at_market")]
    return units

def _topup(ctx, regen=False):
    d = _posts(ctx); cad = d.get("cadence")
    if not cad or not cad.get("active"): return
    tz = _tz(ctx); now = time.time(); end = now + HORIZON_DAYS * 86400
    posts = d.setdefault("posts", [])
    if regen:   # drop future cadence posts nobody has approved yet; keep approved / rejected history
        posts[:] = [p for p in posts if not (p.get("source") == "cadence" and p["status"] == "draft" and p["when_ts"] > now)]
    have = {round(p["when_ts"]) for p in posts if p.get("source") == "cadence" and p.get("cadence_id") == cad["id"] and p["status"] != "rejected"}
    slots = [s for s in _slots(cad, tz, now, end) if round(s) not in have]
    if not slots and not regen: return
    units, _a = _units(ctx)
    if not units: return
    order = _pick_order(units, cad.get("pick") or "newest")
    future_vins = {p["vin"] for p in posts if p["when_ts"] > now and p["status"] != "rejected"}
    queue = [r for r in order if r["vin"] not in future_vins] or order
    i = 0
    for s in slots:
        r = queue[i % len(queue)]; i += 1
        u = _snap(ctx, r)
        approved = bool(cad.get("approved_at"))
        posts.append({"id": _id("p_"), "vin": r["vin"], "unit": u, "caption": _caption(u), "channels": list(cad["channels"]), "when_ts": s, "when": _iso(s, tz),
                      "status": "ready" if approved else "draft", "source": "cadence", "cadence_id": cad["id"], "created_at": now_iso(), "created_by": "cadence (" + cad["by"] + ")",
                      **({"approved_by": cad["approved_by"] + " (approved the cadence)", "approved_at": cad["approved_at"]} if approved else {}),
                      "publish": {"state": "not_connected", "note": "Not published. Social publishing is not connected."}})
    with lock(): _save_posts(ctx, d)

def save_cadence(ctx, body):
    errs = []
    mode = str(body.get("mode") or "daily")
    if mode not in ("daily", "weekly"): errs.append("mode: daily or weekly")
    tm = str(body.get("time") or "10:00")
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", tm): errs.append("time: HH:MM (24-hour)")
    days = sorted({int(x) for x in (body.get("days") or []) if str(x).isdigit() and 0 <= int(x) <= 6})
    if mode == "weekly" and not days: errs.append("days: pick at least one day")
    pick = str(body.get("pick") or "newest")
    if pick not in ("newest", "aged", "below_market"): errs.append("pick: newest, aged or below_market")
    try: ch = _channels(body.get("channels"))
    except PillarErr as e: errs += e.details; ch = []
    if errs: raise PillarErr(400, "validation failed", errs)
    cad = {"id": _id("c_"), "active": True, "mode": mode, "time": tm, "days": days if mode == "weekly" else list(range(7)), "per_week": 7 if mode == "daily" else len(days),
           "pick": pick, "channels": ch, "by": ctx.actor, "saved_at": now_iso(), "approved_at": None, "approved_by": None,
           "summary": (f"Daily at {tm}" if mode == "daily" else f"{len(days)} per week ({', '.join(DAYS[x] for x in days)}) at {tm}") + " · " + ", ".join(dict(CHANNELS)[c] for c in ch)}
    with lock():
        d = _posts(ctx); d["cadence"] = cad; _save_posts(ctx, d)
    _topup(ctx, regen=True)
    return posts_get(ctx)

def cadence_action(ctx, act):
    with lock():
        d = _posts(ctx); cad = d.get("cadence")
        if not cad: raise PillarErr(409, "Set a cadence first")
        if act == "approve":
            if ctx.role not in MANAGERS: raise PermissionError("A manager approves the cadence")
            cad["approved_at"], cad["approved_by"] = now_iso(), ctx.actor
            for p in d.get("posts", []):
                if p.get("cadence_id") == cad["id"] and p["status"] == "draft":
                    p.update(status="ready", approved_by=ctx.actor + " (approved the cadence)", approved_at=cad["approved_at"])
        elif act == "pause": cad["active"] = False
        elif act == "resume": cad["active"] = True
        elif act == "stop":
            now = time.time()
            d["posts"] = [p for p in d.get("posts", []) if not (p.get("cadence_id") == cad["id"] and p["status"] == "draft" and p["when_ts"] > now)]
            d["cadence"] = None
        else: raise PillarErr(404, "not found")
        _save_posts(ctx, d)
    if act == "resume": _topup(ctx)
    return posts_get(ctx)

def post_action(ctx, pid, act, body):
    with lock():
        d = _posts(ctx); p = next((x for x in d.get("posts", []) if x["id"] == pid), None)
        if not p: raise PillarErr(404, "post not found")
        if act in ("approve", "reject"):
            if ctx.role not in MANAGERS: raise PermissionError("A manager approves posts")
            p.update(status="ready" if act == "approve" else "rejected", **({"approved_by": ctx.actor, "approved_at": now_iso()} if act == "approve" else {"rejected_by": ctx.actor, "rejected_at": now_iso()}))
        elif act == "edit":
            if "caption" in body:
                cap = str(body.get("caption") or "").replace("\x00", "").strip()[:1500]
                if not cap: raise PillarErr(400, "validation failed", ["caption: cannot be empty"])
                p["caption"] = cap
            if body.get("channels") is not None: p["channels"] = _channels(body.get("channels"))
            if body.get("when"):
                ts = _parse_when(body.get("when"), _tz(ctx)); p["when_ts"] = ts; p["when"] = _iso(ts, _tz(ctx))
            if p["status"] == "ready": p.update(status="draft", approved_by=None, approved_at=None)   # edits need a fresh approval
            p["edited_at"], p["edited_by"] = now_iso(), ctx.actor
        elif act == "delete":
            d["posts"] = [x for x in d["posts"] if x["id"] != pid]
        else: raise PillarErr(404, "not found")
        _save_posts(ctx, d)
    return {"post": p, "note": "Nothing was published. Social publishing is not connected."}

# ------------------------------------------------------------------ routing (called from dbx.api.route)
def route(h, method, ctx, p, body_fn, audit):
    g = method == "GET"
    if p == ["price-prefs"]:
        return price_prefs(ctx) if g else save_price_prefs(ctx, body_fn())
    if p == ["crm", "leads"] and g: return crm_leads(ctx)
    if p == ["crm", "schedule"] and g:
        r = crm_leads(ctx); return {"upcoming": r["upcoming"], "timezone": r["timezone"]}
    if p == ["crm", "schedule"] and not g: return 201, create_schedule(ctx, body_fn(), audit)
    if len(p) == 4 and p[:2] == ["crm", "schedule"] and p[3] == "cancel" and not g: body_fn(); return cancel_schedule(ctx, p[2], audit)
    if len(p) == 4 and p[:2] == ["crm", "schedule"] and p[3] == "push" and not g: body_fn(); return push_schedule(ctx, p[2], audit)
    if p == ["posts"] and g: return posts_get(ctx)
    if p == ["posts", "draft"] and not g: return 201, post_draft(ctx, body_fn())
    if p == ["posts", "cadence"] and not g: return save_cadence(ctx, body_fn())
    if len(p) == 3 and p[:2] == ["posts", "cadence"] and not g: body_fn(); return cadence_action(ctx, p[2])
    if len(p) == 3 and p[0] == "posts" and not g: return post_action(ctx, p[1], p[2], body_fn())
    return None
