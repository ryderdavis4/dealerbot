"""Dealer Bot platform service layer: accounts, tenants, leads, drafts, approvals, delivery, appointments, metrics.
Every function that touches tenant data takes tenant_id and filters on it (isolation by construction)."""
import json, re, secrets, statistics, hashlib, datetime, os
from . import config, db, security, timeutil, intake, drafter, providers, inventory, engine
from .security import Invalid, new_id, new_token, token_hash
from .logs import log

class ApiError(Exception):
    def __init__(self, code, msg, details=None):
        self.code, self.msg, self.details = code, msg, details

def now():
    return config.now()

ROLES = ("manager", "salesperson")

# ---- tenants + accounts ---------------------------------------------------------------------------------
def tenant_row(tid):
    r = db.one("SELECT * FROM tenants WHERE id=?", (tid,))
    return tenant_dict(r) if r else None

def tenant_by_key(key):
    r = db.one("SELECT * FROM tenants WHERE key=?", (key or "",))
    return tenant_dict(r) if r else None

def tenant_dict(r):
    return {"id": r["id"], "key": r["key"], "name": r["name"], "website": r["website"], "brands": db.jl(r["brands"], []), "address": r["address"],
            "phone": r["phone"], "timezone": r["timezone"], "window_open": r["window_open"], "window_close": r["window_close"],
            "settings": db.jl(r["settings"], {}), "rev": r["rev"], "created_at": r["created_at"], "sync_job_id": r["sync_job_id"],
            "_secret_hash": r["lead_secret"]}

def public_tenant(t, role=None):
    return {"id": t["id"], "key": t["key"], "name": t["name"], "website": t["website"], "brands": t["brands"], "address": t["address"], "phone": t["phone"],
            "timezone": t["timezone"], "window": [t["window_open"], t["window_close"]],
            "rep_name": t["settings"].get("rep_name", ""), "reply_to": t["settings"].get("reply_to", ""),
            "email_domain_confirmed_at": t["settings"].get("email_domain_confirmed_at"), "role": role, "created_at": t["created_at"]}

def validate_store(body):
    errs = []
    try:
        name = security.clean_text(body.get("store_name"), "store_name", 120, True)
        if not security.TEXT_RE.match(name):
            errs.append("store_name: letters, numbers, spaces and basic punctuation only")
    except Invalid as e:
        errs.extend(e.details); name = None
    url = body.get("website_url")
    brands = body.get("brands", [])
    if not isinstance(brands, list) or len(brands) > 10 or not all(isinstance(b, str) and security.BRAND_RE.match(b.strip()) for b in brands):
        errs.append("brands: list of up to 10 short names"); brands = []
    comps = body.get("competitors", [])
    if not isinstance(comps, list) or len(comps) > 5:
        errs.append("competitors: up to 5"); comps = []
    clean = []
    for i, c in enumerate(comps):
        if not isinstance(c, dict):
            errs.append(f"competitors[{i}]: object expected"); continue
        cn = c.get("name")
        if not isinstance(cn, str) or not security.TEXT_RE.match(cn.strip()):
            errs.append(f"competitors[{i}].name invalid")
        cb = c.get("brands") or brands
        clean.append({"name": (cn or "").strip(), "website_url": c.get("website_url"), "brands": [b.strip() for b in cb if isinstance(b, str)][:10]})
    from .netguard import validate_url, Blocked
    for field, u in [("website_url", url)] + [(f"competitors[{i}].website_url", c["website_url"]) for i, c in enumerate(clean)]:
        try: validate_url(u)
        except Blocked as e: errs.append(f"{field}: {e}")
        except Exception: errs.append(f"{field}: invalid URL")
    if errs:
        raise Invalid(*errs)
    return name, url, [b.strip() for b in brands], clean

def signup(body, ip):
    errs = []
    try: email = security.clean_email(body.get("email"))
    except Invalid as e: errs += e.details; email = ""
    try: uname = security.clean_text(body.get("name"), "name", 80, True)
    except Invalid as e: errs += e.details; uname = ""
    pw = body.get("password")
    p = security.password_problem(pw, email, uname)
    if p: errs.append(p)
    try: name, url, brands, comps = validate_store(body)
    except Invalid as e: errs += e.details; name = None
    tz = body.get("timezone") or config.DEFAULT_TZ
    if tz not in config.US_TZS:
        errs.append("timezone: choose a US time zone")
    extra = set(body) - {"email", "name", "password", "store_name", "website_url", "brands", "competitors", "timezone"}
    if extra:
        errs.append("unknown fields: " + ", ".join(sorted(extra))[:100])
    if errs:
        raise Invalid(*errs)
    if db.one("SELECT 1 FROM users WHERE email=?", (email,)):
        raise ApiError(409, "An account with this email already exists. Sign in instead.")
    pwh = security.hash_password(pw)
    uid, tid, key = new_id("u_"), "t_" + secrets.token_hex(12), "k" + secrets.token_hex(8)
    secret = "lsk_" + secrets.token_urlsafe(24)
    t0 = now()
    with db.tx() as c:
        c.execute("INSERT INTO users(id,email,name,pw_hash,created_at) VALUES(?,?,?,?,?)", (uid, email, uname, pwh, t0))
        c.execute("INSERT INTO tenants(id,key,lead_secret,name,website,brands,timezone,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  (tid, key, token_hash(secret), name, url, json.dumps(brands), tz, t0))
        c.execute("INSERT INTO memberships(user_id,tenant_id,role,created_at) VALUES(?,?,?,?)", (uid, tid, "manager", t0))
        db.audit(tid, uid, "tenant.created", "tenant", tid, {"store": name}, ip)
    cfg = engine.create_tenant(name, url, brands, comps, tid=tid)
    cfg["private"] = True
    engine.atomic_write(os.path.join(engine.tenant_dir(tid), "config.json"), cfg)
    return uid, tid, secret

# ---- sessions -------------------------------------------------------------------------------------------
def create_session(user_id, tenant_id):
    tok, csrf = new_token(32), new_token(24)
    t = now()
    db.run("INSERT INTO sessions(id_hash,user_id,tenant_id,csrf,created_at,expires_at,last_seen) VALUES(?,?,?,?,?,?,?)",
           (token_hash(tok), user_id, tenant_id, csrf, t, t + config.SESSION_TTL, t))
    return tok, csrf

def load_session(tok):
    if not tok or len(tok) > 200:
        return None
    r = db.one("""SELECT s.*, u.email, u.name AS uname, u.disabled, m.role FROM sessions s JOIN users u ON u.id=s.user_id
                  JOIN memberships m ON m.user_id=s.user_id AND m.tenant_id=s.tenant_id WHERE s.id_hash=?""", (token_hash(tok),))
    if not r or r["expires_at"] < now() or r["disabled"]:
        return None
    if now() - r["last_seen"] > 300:
        db.run("UPDATE sessions SET last_seen=? WHERE id_hash=?", (now(), r["id_hash"]))
    return {"user_id": r["user_id"], "tenant_id": r["tenant_id"], "csrf": r["csrf"], "email": r["email"], "name": r["uname"], "role": r["role"], "sid": r["id_hash"]}

def destroy_session(tok):
    db.run("DELETE FROM sessions WHERE id_hash=?", (token_hash(tok or ""),))

def login(email, pw, ip):
    try: email = security.clean_email(email)
    except Invalid: email = ""
    u = db.one("SELECT * FROM users WHERE email=?", (email,)) if email else None
    if not u:
        security.dummy_verify(pw if isinstance(pw, str) else "")
        raise ApiError(401, "Wrong email or password")
    if not security.verify_password(pw if isinstance(pw, str) else "", u["pw_hash"]) or u["disabled"]:
        db.audit(None, u["id"], "login.failed", "user", u["id"], {}, ip)
        raise ApiError(401, "Wrong email or password")
    ms = db.all_("SELECT tenant_id, role FROM memberships WHERE user_id=? ORDER BY created_at", (u["id"],))
    if not ms:
        raise ApiError(403, "This account isn't attached to a dealership")
    db.run("UPDATE users SET last_login=? WHERE id=?", (now(), u["id"]))
    tid = ms[0]["tenant_id"]
    db.audit(tid, u["id"], "login", "user", u["id"], {}, ip)
    return u["id"], tid

# ---- invites / team ---------------------------------------------------------------------------------------
def create_invite(ctx, email, role, ip):
    if ctx["role"] != "manager": raise ApiError(403, "Managers only")
    email = security.clean_email(email)
    if role not in ROLES: raise Invalid("role must be manager or salesperson")
    if db.one("SELECT 1 FROM users u JOIN memberships m ON m.user_id=u.id WHERE u.email=? AND m.tenant_id=?", (email, ctx["tenant_id"])):
        raise ApiError(409, "That person is already on your team")
    tok = new_token(24)
    db.run("INSERT INTO invites(id_hash,tenant_id,email,role,created_by,created_at,expires_at) VALUES(?,?,?,?,?,?,?)",
           (token_hash(tok), ctx["tenant_id"], email, role, ctx["user_id"], now(), now() + config.INVITE_TTL))
    db.audit(ctx["tenant_id"], ctx["user_id"], "invite.created", "invite", None, {"email": email, "role": role}, ip)
    return tok

def accept_invite(tok, name, pw, ip):
    r = db.one("SELECT * FROM invites WHERE id_hash=?", (token_hash(tok or ""),))
    if not r or r["used_at"] or r["expires_at"] < now():
        raise ApiError(400, "This invite link is invalid or has expired")
    name = security.clean_text(name, "name", 80, True)
    u = db.one("SELECT * FROM users WHERE email=?", (r["email"],))
    with db.tx() as c:
        if u:
            if not security.verify_password(pw if isinstance(pw, str) else "", u["pw_hash"]):
                raise ApiError(401, "An account for this email already exists: enter its password to join")
            uid = u["id"]
        else:
            p = security.password_problem(pw, r["email"], name)
            if p: raise Invalid(p)
            uid = new_id("u_")
            c.execute("INSERT INTO users(id,email,name,pw_hash,created_at) VALUES(?,?,?,?,?)", (uid, r["email"], name, security.hash_password(pw), now()))
        c.execute("INSERT OR IGNORE INTO memberships(user_id,tenant_id,role,created_at) VALUES(?,?,?,?)", (uid, r["tenant_id"], r["role"], now()))
        c.execute("UPDATE invites SET used_at=? WHERE id_hash=?", (now(), r["id_hash"]))
        db.audit(r["tenant_id"], uid, "invite.accepted", "user", uid, {"role": r["role"]}, ip)
    return uid, r["tenant_id"]

def team(tid):
    rows = db.all_("SELECT u.id,u.email,u.name,m.role,u.last_login FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.tenant_id=? ORDER BY m.created_at", (tid,))
    inv = db.all_("SELECT email,role,created_at,expires_at FROM invites WHERE tenant_id=? AND used_at IS NULL AND expires_at>? ORDER BY created_at", (tid, now()))
    return {"members": [dict(r) for r in rows], "invites": [dict(r) for r in inv]}

def remove_member(ctx, user_id, ip):
    if ctx["role"] != "manager": raise ApiError(403, "Managers only")
    if user_id == ctx["user_id"]: raise ApiError(400, "You can't remove yourself")
    r = db.one("SELECT role FROM memberships WHERE user_id=? AND tenant_id=?", (user_id, ctx["tenant_id"]))
    if not r: raise ApiError(404, "not found")
    with db.tx() as c:
        c.execute("DELETE FROM memberships WHERE user_id=? AND tenant_id=?", (user_id, ctx["tenant_id"]))
        c.execute("DELETE FROM sessions WHERE user_id=? AND tenant_id=?", (user_id, ctx["tenant_id"]))
        db.audit(ctx["tenant_id"], ctx["user_id"], "member.removed", "user", user_id, {}, ip)

# ---- settings ---------------------------------------------------------------------------------------------
def update_settings(ctx, body, ip):
    if ctx["role"] != "manager": raise ApiError(403, "Managers only")
    t = tenant_row(ctx["tenant_id"])
    errs, upd, settings = [], {}, dict(t["settings"])
    allowed = {"name", "address", "phone", "timezone", "rep_name", "reply_to", "window", "email_domain_confirmed"}
    extra = set(body) - allowed
    if extra: errs.append("unknown fields: " + ", ".join(sorted(extra))[:100])
    try:
        if "name" in body:
            n = security.clean_text(body["name"], "name", 120, True)
            if not security.TEXT_RE.match(n): raise Invalid("name: letters, numbers, spaces and basic punctuation only")
            upd["name"] = n
        if "address" in body: upd["address"] = security.clean_text(body["address"], "address", 200)
        if "phone" in body:
            upd["phone"] = security.clean_phone(body["phone"]) if body["phone"] else ""
        if "timezone" in body:
            if body["timezone"] not in config.US_TZS: raise Invalid("timezone: choose a US time zone")
            upd["timezone"] = body["timezone"]
        if "rep_name" in body: settings["rep_name"] = security.clean_text(body["rep_name"], "rep_name", 80)
        if "reply_to" in body: settings["reply_to"] = security.clean_email(body["reply_to"], "reply_to", required=False)
        if "window" in body:
            w = body["window"]
            if not (isinstance(w, list) and len(w) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in w) and 9 <= w[0] < w[1] <= 20):
                raise Invalid("window: [open, close] hours within 9 to 20 (you can narrow the default 9 AM to 8 PM window, not widen it)")
            upd["window_open"], upd["window_close"] = w
        if "email_domain_confirmed" in body:
            settings["email_domain_confirmed_at"] = now() if body["email_domain_confirmed"] else None
    except Invalid as e:
        errs += e.details
    if errs: raise Invalid(*errs)
    sets = ", ".join(f"{k}=?" for k in upd) + (", " if upd else "") + "settings=?"
    with db.tx() as c:
        c.execute(f"UPDATE tenants SET {sets} WHERE id=?", (*upd.values(), json.dumps(settings), ctx["tenant_id"]))
        db.audit(ctx["tenant_id"], ctx["user_id"], "settings.updated", "tenant", ctx["tenant_id"], {"fields": sorted(body)}, ip)
        db.bump(ctx["tenant_id"])

def rotate_secret(ctx, ip):
    if ctx["role"] != "manager": raise ApiError(403, "Managers only")
    secret = "lsk_" + secrets.token_urlsafe(24)
    with db.tx() as c:
        c.execute("UPDATE tenants SET lead_secret=? WHERE id=?", (token_hash(secret), ctx["tenant_id"]))
        db.audit(ctx["tenant_id"], ctx["user_id"], "intake.secret_rotated", "tenant", ctx["tenant_id"], {}, ip)
    return secret

def check_secret(t, presented):
    return bool(presented) and security.eq(token_hash(presented), t["_secret_hash"])

# ---- leads -----------------------------------------------------------------------------------------------
def lead_view(r):
    return {"id": r["id"], "created_at": r["created_at"], "source": r["source"], "channel_in": r["channel_in"], "first": r["first"], "last": r["last"],
            "email": r["email"], "phone": r["phone"], "vehicle": db.jl(r["vehicle"], {}), "comments": r["comments"], "timeframe": r["timeframe"], "trade": r["trade"],
            "lang": r["lang"], "status": r["status"], "unread": bool(r["unread"]), "is_test": bool(r["is_test"]), "stopped": r["stopped"],
            "sms_consent": bool(r["sms_consent"]), "sms_consent_source": r["sms_consent_source"], "sms_consent_at": r["sms_consent_at"],
            "first_response_at": r["first_response_at"], "updated_at": r["updated_at"]}

def _dedupe(tid, l):
    if l.get("external_id"):
        r = db.one("SELECT id FROM leads WHERE tenant_id=? AND external_id=?", (tid, l["external_id"]))
        if r: return r["id"]
    since = now() - 24 * 3600
    vk = json.dumps(sorted((l["vehicle"] or {}).items()))
    for r in db.all_("SELECT id, vehicle FROM leads WHERE tenant_id=? AND created_at>? AND is_test=0 AND ((email!='' AND email=?) OR (phone!='' AND phone=?))",
                     (tid, since, l["email"], l["phone"])):
        if json.dumps(sorted(db.jl(r["vehicle"], {}).items())) == vk:
            return r["id"]
    return None

def create_lead(tid, l, channel_in, actor=None, is_test=False, ip=None, raw=None):
    """Insert a normalized lead, then draft replies (drafts are never sent without approval). Returns (lead_id, duplicate)."""
    t = tenant_row(tid)
    rawsha = hashlib.sha256(raw).hexdigest() if raw else None
    if not is_test:
        dup = _dedupe(tid, l)
        if dup:
            db.audit(tid, actor, "lead.duplicate", "lead", dup, {"source": l["source"], "channel": channel_in}, ip)
            try:
                from .bdc import model as _bm
                _bm.safe_merge(tid, dup, l, channel_in, actor, ip)      # fill blanks only; never overwrite contact data or consent
            except Exception as e:
                log("bdc_merge_failed", tenant=tid, lead=dup, error=f"{type(e).__name__}: {e}")
            return dup, True
    supp = None
    try:
        from .bdc import model as _bm
        supp = _bm.suppressed(tid, l.get("email"), l.get("phone"))
    except Exception:
        pass
    lid = new_id("L_")
    t0 = now()
    consent = bool(l.get("sms_consent")) and bool(l.get("sms_consent_text"))
    note = None if consent or not l.get("sms_consent") else "consent flag received without consent wording: treated as not documented"
    with db.tx() as c:
        c.execute("""INSERT INTO leads(id,tenant_id,created_at,source,channel_in,first,last,email,phone,vehicle,comments,timeframe,trade,lang,status,unread,is_test,
                     sms_consent,sms_consent_source,sms_consent_at,sms_consent_text,consent_note,external_id,raw_sha,updated_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (lid, tid, t0, l["source"], channel_in, l["first"], l["last"], l["email"], l["phone"], json.dumps(l["vehicle"]), l["comments"], l["timeframe"],
                   l["trade"], l["lang"], "new", 1, 1 if is_test else 0, 1 if consent else 0, channel_in if consent else None, t0 if consent else None,
                   l.get("sms_consent_text") if consent else None, note, l.get("external_id") or None, rawsha, t0))
        if supp:      # opted out earlier (any lead, any channel): stored for the record, never contacted
            c.execute("UPDATE leads SET stopped='opt_out', status='stopped', lifecycle='do_not_contact', sms_consent=0 WHERE id=?", (lid,))
        db.audit(tid, actor, "lead.received", "lead", lid, {"source": l["source"], "channel": channel_in, "test": is_test, "suppressed": bool(supp)}, ip)
        db.bump(tid)
    try:
        from .bdc import automation as _ba          # event-driven new-lead flow (drafts into the approval queue; never sends)
        _ba.emit(tid, "lead.created", {"lead_id": lid}, "lead.created:" + lid)
    except Exception as e:
        log("bdc_flow_failed", tenant=tid, lead=lid, error=f"{type(e).__name__}: {e}")
        try:
            make_first_drafts(t, lid)
        except Exception as e2:
            log("draft_failed", tenant=tid, lead=lid, error=f"{type(e2).__name__}: {e2}")
    return lid, False

def get_lead_row(tid, lid):
    return db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (lid, tid))

def make_first_drafts(t, lid, variant=0):
    r = get_lead_row(t["id"], lid)
    if not r or r["stopped"]:
        return []
    lead = lead_view(r)
    d = drafter.draft_first_reply(t, lead, variant)
    ids = []
    t0 = now()
    with db.tx() as c:
        if d["email"]:
            did = new_id("d_")
            c.execute("""INSERT INTO drafts(id,tenant_id,lead_id,kind,channel,to_addr,subject,body,orig_body,status,drafter,facts,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (did, t["id"], lid, "first_reply", "email", lead["email"], d["email"]["subject"], d["email"]["body"],
                                                                   d["email"]["body"], "pending", d["drafter"], json.dumps(d["facts"]), t0, t0))
            ids.append(did)
        if d["sms"]:
            did = new_id("d_")
            held = not lead["sms_consent"]
            c.execute("""INSERT INTO drafts(id,tenant_id,lead_id,kind,channel,to_addr,subject,body,orig_body,status,drafter,facts,hold_reason,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (did, t["id"], lid, "first_reply", "sms", lead["phone"], "", d["sms"], d["sms"],
                                                                     "held_consent" if held else "pending", "template", json.dumps(d["facts"]),
                                                                     "No documented text consent for this shopper, so the text is held. Email is the default channel." if held else None, t0, t0))
            ids.append(did)
        if ids:
            c.execute("UPDATE leads SET status='drafted', updated_at=? WHERE id=? AND status='new'", (t0, lid))
        db.audit(t["id"], None, "draft.created", "lead", lid, {"drafter": d["drafter"], "count": len(ids)})
        db.bump(t["id"])
    return ids

def list_leads(tid, status=None, q=None, source=None, limit=100, offset=0):
    sql, args = "SELECT * FROM leads WHERE tenant_id=?", [tid]
    if status and status != "all":
        if status == "unread": sql += " AND unread=1"
        else: sql += " AND status=?"; args.append(status)
    if source and source != "all":
        sql += " AND source=?"; args.append(source)
    if q:
        sql += " AND (first||' '||last||' '||email||' '||phone||' '||vehicle) LIKE ? ESCAPE '\\'"
        args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    total = db.one("SELECT COUNT(*) n FROM (" + sql + ")", args)["n"]
    rows = db.all_(sql + " ORDER BY created_at DESC LIMIT ? OFFSET ?", (*args, min(limit, 200), max(offset, 0)))
    counts = {r["status"]: r["n"] for r in db.all_("SELECT status, COUNT(*) n FROM leads WHERE tenant_id=? GROUP BY status", (tid,))}
    unread = db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=? AND unread=1", (tid,))["n"]
    out = []
    for r in rows:
        v = lead_view(r)
        u, how = inventory.find_unit(tid, v["vehicle"])
        v["unit"] = {"name": u.get("name"), "stock": u.get("stock_number"), "price": inventory.price_of(u)} if u else None
        out.append(v)
    return {"leads": out, "total": total, "counts": counts, "unread": unread,
            "sources": [r["source"] for r in db.all_("SELECT DISTINCT source FROM leads WHERE tenant_id=? ORDER BY source", (tid,))]}

def draft_view(r):
    return {"id": r["id"], "lead_id": r["lead_id"], "kind": r["kind"], "day": r["day"], "channel": r["channel"], "to": r["to_addr"], "subject": r["subject"],
            "body": r["body"], "status": r["status"], "drafter": r["drafter"], "facts": db.jl(r["facts"], {}), "hold_reason": r["hold_reason"], "edited": bool(r["edited"]),
            "created_at": r["created_at"], "approved_by": r["approved_by"], "approved_at": r["approved_at"], "scheduled_for": r["scheduled_for"],
            "sent_at": r["sent_at"], "delivery": db.jl(r["delivery"], {})}

def lead_detail(tid, lid):
    r = get_lead_row(tid, lid)
    if not r: raise ApiError(404, "lead not found")
    t = tenant_row(tid)
    v = lead_view(r)
    u, how = inventory.find_unit(tid, v["vehicle"])
    v["unit"] = {**inventory.public_unit(u), "match": how} if u else None
    drafts = [draft_view(d) for d in db.all_("SELECT * FROM drafts WHERE lead_id=? AND tenant_id=? ORDER BY created_at", (lid, tid))]
    msgs = [dict(m) for m in db.all_("SELECT id,direction,channel,subject,body,at,provider,is_test FROM messages WHERE lead_id=? AND tenant_id=? ORDER BY at", (lid, tid))]
    fus = [dict(f) for f in db.all_("SELECT id,day,due_at,status,why FROM followups WHERE lead_id=? AND tenant_id=? ORDER BY day", (lid, tid))]
    appts = [appt_view(a) for a in db.all_("SELECT * FROM appointments WHERE lead_id=? AND tenant_id=? ORDER BY start_ts", (lid, tid))]
    hist = [{"at": a["at"], "action": a["action"], "detail": db.jl(a["detail"], {})} for a in db.all_("SELECT at,action,detail FROM audit WHERE tenant_id=? AND entity='lead' AND entity_id=? ORDER BY id", (tid, lid))]
    return {"lead": v, "drafts": drafts, "messages": msgs, "followups": fus, "appointments": appts, "history": hist, "timezone": t["timezone"],
            "delivery_status": {"email": providers.resolve("email", v["is_test"])[1], "sms": providers.resolve("sms", v["is_test"])[1]}}

def _stop_sequence(c, tid, lid, why):
    c.execute("UPDATE followups SET status='stopped', why=? WHERE lead_id=? AND tenant_id=? AND status IN ('scheduled','drafted')", (why, lid, tid))
    c.execute("UPDATE drafts SET status='cancelled', hold_reason=?, updated_at=? WHERE lead_id=? AND tenant_id=? AND kind='followup' AND status IN ('pending','approved','scheduled')", (why, now(), lid, tid))

def _opt_out(c, tid, lid, why):
    t0 = now()
    c.execute("UPDATE leads SET stopped='opt_out', status='stopped', lifecycle='do_not_contact', sms_consent=0, updated_at=? WHERE id=?", (t0, lid))
    r = c.execute("SELECT email, phone FROM leads WHERE id=?", (lid,)).fetchone()
    try:
        from .bdc import model as _bm, cadence as _bc
        _bm.suppress(tid, r["email"], r["phone"], why[:120])       # suppression outlives this lead: new leads from this contact are never contacted
        _bc.stop(tid, lid, "opt-out")
    except Exception as e:
        log("bdc_suppress_failed", tenant=tid, lead=lid, error=f"{type(e).__name__}: {e}")
    c.execute("UPDATE drafts SET status='cancelled', hold_reason=?, updated_at=? WHERE lead_id=? AND tenant_id=? AND status IN ('pending','held_consent','approved','scheduled')",
              ("shopper opted out: " + why, t0, lid, tid))
    c.execute("UPDATE followups SET status='stopped', why='opt-out' WHERE lead_id=? AND tenant_id=? AND status IN ('scheduled','drafted')", (lid, tid))
    db.audit(tid, None, "lead.opt_out", "lead", lid, {"why": why})

def lead_action(ctx, lid, body, ip):
    tid = ctx["tenant_id"]
    r = get_lead_row(tid, lid)
    if not r: raise ApiError(404, "lead not found")
    act = body.get("action")
    t0 = now()
    with db.tx() as c:
        if act == "staff":
            c.execute("UPDATE leads SET status='staff', updated_at=? WHERE id=?", (t0, lid)); _stop_sequence(c, tid, lid, "staff takeover")
        elif act == "sold":
            if ctx["role"] != "manager": raise ApiError(403, "Managers only")
            c.execute("UPDATE leads SET status='sold', lifecycle=CASE WHEN lifecycle='do_not_contact' THEN lifecycle ELSE 'sold' END, updated_at=? WHERE id=?", (t0, lid)); _stop_sequence(c, tid, lid, "sold")
        elif act == "end_sequence":
            _stop_sequence(c, tid, lid, "ended by " + ctx["name"])
        elif act == "opt_out":
            _opt_out(c, tid, lid, "recorded by " + ctx["name"])
        elif act == "record_consent":
            if ctx["role"] != "manager": raise ApiError(403, "Managers only")
            note = security.clean_text(body.get("note"), "note", 300, True)
            if len(note) < 8: raise Invalid("note: describe how and when consent was given (at least 8 characters)")
            if r["stopped"]: raise ApiError(409, "This shopper opted out; consent can't be recorded")
            c.execute("UPDATE leads SET sms_consent=1, sms_consent_source='manager', sms_consent_at=?, sms_consent_text=?, updated_at=? WHERE id=?", (t0, note, t0, lid))
            c.execute("UPDATE drafts SET status='pending', hold_reason=NULL, updated_at=? WHERE lead_id=? AND channel='sms' AND status='held_consent'", (t0, lid))
        elif act == "read":
            c.execute("UPDATE leads SET unread=0 WHERE id=?", (lid,))
        else:
            raise Invalid("action: staff, sold, end_sequence, opt_out, record_consent or read")
        if act != "read":
            db.audit(tid, ctx["user_id"], "lead." + act, "lead", lid, {k: v for k, v in body.items() if k != "action"}, ip)
        db.bump(tid)

def log_inbound(tid, lid, text, channel, actor=None, ip=None):
    """A message FROM the shopper (logged by staff or parsed from the inbox). STOP words end all contact immediately."""
    r = get_lead_row(tid, lid)
    if not r: raise ApiError(404, "lead not found")
    text = security.clean_text(text, "text", 4000, True, multiline=True)
    t0 = now()
    stop = intake.is_stop(text)
    with db.tx() as c:
        c.execute("INSERT INTO messages(id,tenant_id,lead_id,direction,channel,body,at,is_test) VALUES(?,?,?,?,?,?,?,?)",
                  (new_id("m_"), tid, lid, "in", channel, text, t0, r["is_test"]))
        if stop:
            _opt_out(c, tid, lid, "customer replied: " + text[:40])
        else:
            if r["status"] not in ("appointment", "staff", "sold", "stopped"):
                c.execute("UPDATE leads SET status='replied', unread=1, updated_at=? WHERE id=?", (t0, lid))
            else:
                c.execute("UPDATE leads SET unread=1, updated_at=? WHERE id=?", (t0, lid))
            _stop_sequence(c, tid, lid, "customer replied")
        c.execute("UPDATE leads SET last_inbound_at=? WHERE id=?", (t0, lid))
        db.audit(tid, actor, "lead.stop_word" if stop else "lead.reply_logged", "lead", lid, {"channel": channel}, ip)
        db.bump(tid)
    if not stop:
        try:
            from .bdc import automation as _ba          # pause cadence, mark Working, hand to a person
            _ba.emit(tid, "lead.replied", {"lead_id": lid}, f"lead.replied:{lid}:{t0}")
        except Exception as e:
            log("bdc_reply_flow_failed", tenant=tid, lead=lid, error=f"{type(e).__name__}: {e}")
    return {"opted_out": stop}

def find_lead_by_email(tid, addr):
    r = db.one("SELECT id FROM leads WHERE tenant_id=? AND email=? AND email!='' ORDER BY created_at DESC LIMIT 1", (tid, (addr or "").lower()))
    return r["id"] if r else None

# ---- approvals + delivery ----------------------------------------------------------------------------------
def _draft(tid, did):
    r = db.one("SELECT * FROM drafts WHERE id=? AND tenant_id=?", (did, tid))
    if not r: raise ApiError(404, "draft not found")
    return r

def list_drafts(tid, status=None, limit=100):
    if status == "open":
        rows = db.all_("SELECT * FROM drafts WHERE tenant_id=? AND status IN ('pending','held_consent') ORDER BY created_at DESC LIMIT ?", (tid, limit))
    elif status and status != "all":
        rows = db.all_("SELECT * FROM drafts WHERE tenant_id=? AND status=? ORDER BY created_at DESC LIMIT ?", (tid, status, limit))
    else:
        rows = db.all_("SELECT * FROM drafts WHERE tenant_id=? ORDER BY created_at DESC LIMIT ?", (tid, limit))
    out = []
    for r in rows:
        v = draft_view(r)
        l = get_lead_row(tid, r["lead_id"])
        v["lead"] = {"id": l["id"], "first": l["first"], "last": l["last"], "is_test": bool(l["is_test"]), "source": l["source"]} if l else None
        out.append(v)
    counts = {r["status"]: r["n"] for r in db.all_("SELECT status, COUNT(*) n FROM drafts WHERE tenant_id=? GROUP BY status", (tid,))}
    return {"drafts": out, "counts": counts}

def edit_draft(ctx, did, body, ip):
    tid = ctx["tenant_id"]
    r = _draft(tid, did)
    if r["status"] not in ("pending", "held_consent"): raise ApiError(409, f"draft is {r['status']} and can't be edited")
    text = security.clean_text(body.get("body"), "body", 5000, True, multiline=True) if "body" in body else r["body"]
    subj = security.clean_text(body.get("subject"), "subject", 200) if "subject" in body else r["subject"]
    if r["channel"] == "sms" and len(text) > 640: raise Invalid("body: SMS is limited to 640 characters")
    with db.tx() as c:
        c.execute("UPDATE drafts SET body=?, subject=?, edited=?, updated_at=? WHERE id=?", (text, subj, 1 if text != r["orig_body"] else 0, now(), did))
        db.audit(tid, ctx["user_id"], "draft.edited", "draft", did, {}, ip)
        db.bump(tid)

def regenerate(ctx, did, ip):
    tid = ctx["tenant_id"]
    r = _draft(tid, did)
    if r["status"] not in ("pending", "held_consent") or r["kind"] != "first_reply": raise ApiError(409, "only an open first-reply draft can be regenerated")
    t = tenant_row(tid)
    lead = lead_view(get_lead_row(tid, r["lead_id"]))
    d = drafter.draft_first_reply(t, lead, variant=1 if not r["edited"] else 0)
    part = d["email"] if r["channel"] == "email" else ({"subject": "", "body": d["sms"]} if d["sms"] else None)
    if not part: raise ApiError(409, "nothing to regenerate")
    with db.tx() as c:
        c.execute("UPDATE drafts SET subject=?, body=?, orig_body=?, edited=0, facts=?, drafter=?, hold_reason=CASE WHEN status='held_consent' THEN hold_reason ELSE NULL END, updated_at=? WHERE id=?",
                  (part["subject"], part["body"], part["body"], json.dumps(d["facts"]), d["drafter"], now(), did))
        db.audit(tid, ctx["user_id"], "draft.regenerated", "draft", did, {}, ip); db.bump(tid)

def reject_draft(ctx, did, ip):
    tid = ctx["tenant_id"]
    if ctx["role"] != "manager": raise ApiError(403, "Managers only")
    r = _draft(tid, did)
    if r["status"] not in ("pending", "held_consent"): raise ApiError(409, f"draft is {r['status']}")
    with db.tx() as c:
        c.execute("UPDATE drafts SET status='rejected', updated_at=? WHERE id=?", (now(), did))
        lead = get_lead_row(tid, r["lead_id"])
        if lead and lead["status"] == "drafted" and not db.one("SELECT 1 FROM drafts WHERE lead_id=? AND status IN ('pending','held_consent') AND id!=?", (r["lead_id"], did)):
            c.execute("UPDATE leads SET status='new', updated_at=? WHERE id=?", (now(), r["lead_id"]))
        db.audit(tid, ctx["user_id"], "draft.rejected", "draft", did, {}, ip); db.bump(tid)

def _price_changed(tid, r):
    facts = db.jl(r["facts"], {})
    u = (facts or {}).get("unit")
    if not u or not u.get("vin"):
        return None
    doc = inventory.store_doc(tid)
    for cur in (doc or {}).get("units", []):
        if cur.get("vin") == u["vin"]:
            p = inventory.price_of(cur)
            if p != u.get("price") or (cur.get("status") or "") != (u.get("status") or ""):
                return {"was": u.get("price"), "now": p, "status": cur.get("status")}
            return None
    return {"was": u.get("price"), "now": None, "status": "no longer listed"}

def approve_draft(ctx, did, ip):
    """Manager approval. Approval is the ONLY path to delivery. Rules are checked here and again at delivery time."""
    tid = ctx["tenant_id"]
    if ctx["role"] != "manager": raise ApiError(403, "Only a manager can approve messages")
    r = _draft(tid, did)
    if r["status"] not in ("pending", "held_consent"): raise ApiError(409, f"draft is {r['status']}, not waiting for approval")
    lead = get_lead_row(tid, r["lead_id"])
    if lead["stopped"]:
        raise ApiError(409, "This shopper opted out. Nothing can be sent.")
    if lead["status"] in ("staff", "sold"):
        raise ApiError(409, f"Lead is marked '{lead['status']}': sequences are stopped")
    if r["channel"] == "sms" and not lead["sms_consent"]:
        raise ApiError(409, "Text held: no documented text consent for this shopper. Record consent on the lead first, or use email.")
    if r["channel"] == "email" and not lead["is_test"] and "[STORE POSTAL ADDRESS REQUIRED" in r["body"]:
        raise ApiError(409, "Add your store's postal address in Settings first (required in every marketing email), then regenerate this draft.")
    if r["channel"] == "email" and not r["to_addr"]: raise ApiError(409, "No email address on this lead")
    try:
        from .bdc import agent as _ag
        probs = _ag.guard(r["body"], db.jl(r["facts"], {}))
    except Exception:
        probs = []
    if probs:
        raise ApiError(409, "Guardrail: " + "; ".join(probs) + ". Edit the draft so it only states verified facts, then approve.")
    ch = _price_changed(tid, r)
    if ch and r["kind"] == "first_reply":
        with db.tx() as c:
            c.execute("UPDATE drafts SET hold_reason=? WHERE id=?", ("The vehicle's advertised price or status changed since this draft was written. Regenerate it, then approve.", did))
            db.audit(tid, ctx["user_id"], "draft.approval_blocked", "draft", did, {"reason": "price changed", **ch}, ip)
        raise ApiError(409, "The advertised price or availability changed since this draft was written. Regenerate the draft to refresh it, then approve.")
    t0 = now()
    edited = 1 if r["body"] != r["orig_body"] else 0
    with db.tx() as c:
        c.execute("UPDATE drafts SET status='approved', approved_by=?, approved_at=?, edited=?, hold_reason=NULL, updated_at=? WHERE id=? AND status IN ('pending','held_consent')",
                  (ctx["user_id"], t0, edited, t0, did))
        if r["kind"] == "first_reply" and not lead["first_approved_at"]:
            c.execute("UPDATE leads SET first_approved_at=? WHERE id=?", (t0, lead["id"]))
        db.audit(tid, ctx["user_id"], "draft.approved", "draft", did, {"edited": bool(edited), "channel": r["channel"]}, ip)
        db.bump(tid)
    return deliver(did, ctx["user_id"])

def _from_header(t):
    frm = config.env("DEALERBOT_EMAIL_FROM", "")
    if not frm: return "noreply@localhost"
    addr = frm.split("<")[-1].strip(">").strip()
    return f'{t["name"].replace(chr(34), "")} <{addr}>'

def deliver(did, actor=None):
    """Deliver an APPROVED/SCHEDULED draft. Re-checks every rule. A draft that was never approved is never sent."""
    r = db.one("SELECT * FROM drafts WHERE id=?", (did,))
    if not r or r["status"] not in ("approved", "scheduled"):
        return {"status": r["status"] if r else "missing"}
    tid = r["tenant_id"]
    t = tenant_row(tid)
    lead = get_lead_row(tid, r["lead_id"])
    t0 = now()
    def setst(status, note=None, **extra):
        d = db.jl(r["delivery"], {}); d.update({k: v for k, v in extra.items() if k != "scheduled_for"})
        d["note"] = note
        with db.tx() as c:
            c.execute("UPDATE drafts SET status=?, delivery=?, updated_at=?, scheduled_for=COALESCE(?,scheduled_for) WHERE id=?",
                      (status, json.dumps(d), now(), extra.get("scheduled_for"), did))
            db.bump(tid)
        return {"status": status, "note": note, **extra}
    if not r["approved_by"] or not r["approved_at"]:
        return setst("cancelled", "never approved")
    if lead["stopped"]:
        return setst("cancelled", "shopper opted out")
    if r["kind"] == "followup" and lead["status"] in ("replied", "appointment", "staff", "sold", "stopped"):
        return setst("cancelled", f"lead is {lead['status']}")
    if r["channel"] == "sms" and not lead["sms_consent"]:
        return setst("held_consent", "no documented text consent")
    if t0 - r["approved_at"] > config.DRAFT_APPROVAL_TTL:
        return setst("expired", "approval expired before delivery; redraft and approve again")
    if not timeutil.in_window(t0, t["timezone"], t["window_open"], t["window_close"]):
        nxt = timeutil.next_open(t0, t["timezone"], t["window_open"], t["window_close"])
        return setst("scheduled", f"outside the {t['window_open']}:00-{t['window_close']}:00 send window; it will send when the window opens", scheduled_for=nxt)
    prov, why = providers.resolve(r["channel"], bool(lead["is_test"]))
    if prov is None:
        return setst("approved", why, requires_setup=True)
    from .bdc import sendgate as _sg                    # kill switch, Do Not Contact, suppression, permission tier, duplicate-send ledger
    verdict, gnote = _sg.check(r, lead, prov.name)
    if verdict == "cancel":
        return setst("cancelled", gnote)
    if verdict == "hold":
        return setst("approved", gnote, held=True)
    ok, key = _sg.claim(r, lead)
    if not ok:
        db.audit(tid, actor, "draft.duplicate_blocked", "draft", did, {"why": key})
        return setst("cancelled", key)
    with db.tx() as c:
        n = c.execute("UPDATE drafts SET status='sending' WHERE id=? AND status IN ('approved','scheduled')", (did,)).rowcount
    if n != 1:
        _sg.settle(tid, key, "failed")
        return {"status": "busy"}
    msg = {"tenant_id": tid, "lead_id": lead["id"], "draft_id": did, "to": r["to_addr"], "subject": r["subject"], "body": r["body"],
           "from": _from_header(t), "reply_to": t["settings"].get("reply_to") or None}
    try:
        res = prov.send(msg)
    except Exception as e:
        _sg.settle(tid, key, "failed")
        att = db.jl(r["delivery"], {}).get("attempts", 0) + 1
        log("delivery_failed", tenant=tid, draft=did, provider=prov.name, error=str(e)[:200])
        return setst("failed" if att >= 3 else "approved", f"delivery error via {prov.name}: {str(e)[:120]}", attempts=att)
    ts = now()
    _sg.settle(tid, key, "sent")
    with db.tx() as c:
        c.execute("UPDATE leads SET last_contact_at=? WHERE id=?", (ts, lead["id"]))
        d = db.jl(r["delivery"], {}); d.update({"provider": prov.name, "provider_id": res.get("provider_id"), "note": None, "test": bool(lead["is_test"])})
        c.execute("UPDATE drafts SET status='sent', sent_at=?, delivery=?, updated_at=? WHERE id=?", (ts, json.dumps(d), ts, did))
        c.execute("INSERT INTO messages(id,tenant_id,lead_id,direction,channel,subject,body,at,draft_id,provider,provider_id,is_test) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (new_id("m_"), tid, lead["id"], "out", r["channel"], r["subject"], r["body"], ts, did, prov.name, res.get("provider_id"), lead["is_test"]))
        if r["kind"] == "first_reply" and r["channel"] == "email" and not lead["first_response_at"]:
            c.execute("UPDATE leads SET first_response_at=?, first_response_method='email', status=CASE WHEN status IN ('new','drafted') THEN 'sent' ELSE status END, updated_at=? WHERE id=?", (ts, ts, lead["id"]))
            _schedule_followups(c, t, lead["id"], ts)
        elif r["kind"] == "first_reply":
            c.execute("UPDATE leads SET status=CASE WHEN status IN ('new','drafted') THEN 'sent' ELSE status END, updated_at=? WHERE id=?", (ts, lead["id"]))
        db.audit(tid, actor, "draft.sent", "draft", did, {"provider": prov.name, "channel": r["channel"], "test": bool(lead["is_test"])})
        db.bump(tid)
    return {"status": "sent", "provider": prov.name}

def _schedule_followups(c, t, lid, sent_at):
    if c.execute("SELECT 1 FROM followups WHERE lead_id=?", (lid,)).fetchone():
        return
    base = timeutil.local(sent_at, t["timezone"])
    for day in (1, 3, 7):
        due = (base + datetime.timedelta(days=day)).replace(hour=10, minute=0, second=0, microsecond=0).timestamp()
        c.execute("INSERT INTO followups(id,tenant_id,lead_id,day,due_at) VALUES(?,?,?,?,?)", (new_id("f_"), t["id"], lid, day, due))

def run_due():
    """Scheduler tick: deliver approved/scheduled drafts that are ready; draft due follow-ups (they still wait for approval)."""
    t0 = now()
    out = {"delivered": 0, "followups_drafted": 0}
    for r in db.all_("SELECT id FROM drafts WHERE status IN ('approved','scheduled') AND (scheduled_for IS NULL OR scheduled_for<=?) LIMIT 200", (t0,)):
        st = deliver(r["id"])
        if st.get("status") == "sent": out["delivered"] += 1
    for f in db.all_("SELECT * FROM followups WHERE status='scheduled' AND due_at<=? LIMIT 100", (t0,)):
        lead = get_lead_row(f["tenant_id"], f["lead_id"])
        if not lead or lead["stopped"] or lead["status"] in ("replied", "appointment", "staff", "sold", "stopped") or not lead["email"]:
            db.run("UPDATE followups SET status='stopped', why=? WHERE id=?", (f"lead is {lead['status'] if lead else 'gone'}", f["id"])); continue
        t = tenant_row(f["tenant_id"])
        d = drafter.draft_followup(t, lead_view(lead), f["day"])
        did = new_id("d_")
        with db.tx() as c:
            c.execute("""INSERT INTO drafts(id,tenant_id,lead_id,kind,day,channel,to_addr,subject,body,orig_body,status,drafter,facts,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (did, t["id"], lead["id"], "followup", f["day"], "email", lead["email"], d["subject"], d["body"], d["body"],
                                                                     "pending", d["drafter"], json.dumps(d["facts"]), t0, t0))
            c.execute("UPDATE followups SET status='drafted', draft_id=? WHERE id=?", (did, f["id"]))
            db.audit(t["id"], None, "draft.created", "lead", lead["id"], {"kind": "followup", "day": f["day"]}); db.bump(t["id"])
        out["followups_drafted"] += 1
    db.run("DELETE FROM sessions WHERE expires_at<?", (t0,))
    return out

# ---- appointments -----------------------------------------------------------------------------------------
ASTAT = ("pending", "confirmed", "showed", "no_show", "cancelled")

def appt_view(a):
    return {"id": a["id"], "lead_id": a["lead_id"], "start": a["start_ts"], "status": a["status"], "notes": a["notes"], "created_at": a["created_at"]}

def list_appts(tid):
    rows = db.all_("SELECT a.*, l.first, l.last, l.is_test FROM appointments a JOIN leads l ON l.id=a.lead_id WHERE a.tenant_id=? ORDER BY a.start_ts", (tid,))
    return {"appointments": [{**appt_view(a), "lead": {"id": a["lead_id"], "first": a["first"], "last": a["last"], "is_test": bool(a["is_test"])}} for a in rows]}

def create_appt(ctx, body, ip):
    tid = ctx["tenant_id"]
    lead = get_lead_row(tid, str(body.get("lead_id") or ""))
    if not lead: raise ApiError(404, "lead not found")
    try: start = float(body.get("start"))
    except (TypeError, ValueError): raise Invalid("start: epoch seconds expected")
    if not (now() - 86400 < start < now() + 365 * 86400): raise Invalid("start: must be within the next year")
    notes = security.clean_text(body.get("notes"), "notes", 300)
    aid = new_id("a_"); t0 = now()
    with db.tx() as c:
        c.execute("INSERT INTO appointments(id,tenant_id,lead_id,start_ts,status,notes,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                  (aid, tid, lead["id"], start, "confirmed" if ctx["role"] == "manager" else "pending", notes, ctx["user_id"], t0, t0))
        if lead["status"] not in ("sold", "stopped"):
            c.execute("UPDATE leads SET status='appointment', lifecycle=CASE WHEN lifecycle IN ('sold','do_not_contact') THEN lifecycle ELSE ? END, updated_at=? WHERE id=?",
                      ("appointment_confirmed" if ctx["role"] == "manager" else "appointment_set", t0, lead["id"]))
            c.execute("UPDATE cadence_steps SET status='stopped', why='appointment set' WHERE lead_id=? AND status IN ('scheduled','paused')", (lead["id"],))
        _stop_sequence(c, tid, lead["id"], "appointment set")
        db.audit(tid, ctx["user_id"], "appointment.created", "lead", lead["id"], {"start": start}, ip); db.bump(tid)
    return aid

def update_appt(ctx, aid, body, ip):
    tid = ctx["tenant_id"]
    a = db.one("SELECT * FROM appointments WHERE id=? AND tenant_id=?", (aid, tid))
    if not a: raise ApiError(404, "appointment not found")
    st = body.get("status", a["status"])
    if st not in ASTAT: raise Invalid("status: " + ", ".join(ASTAT))
    if st == "confirmed" and ctx["role"] != "manager": raise ApiError(403, "Managers confirm appointments")
    start = a["start_ts"]
    if "start" in body:
        try: start = float(body["start"])
        except (TypeError, ValueError): raise Invalid("start: epoch seconds expected")
    with db.tx() as c:
        c.execute("UPDATE appointments SET status=?, start_ts=?, updated_at=? WHERE id=?", (st, start, now(), aid))
        lc = {"confirmed": "appointment_confirmed", "showed": "showroom_visit", "no_show": "at_risk"}.get(st)
        if lc:
            c.execute("UPDATE leads SET lifecycle=? WHERE id=? AND lifecycle NOT IN ('sold','lost','do_not_contact')", (lc, a["lead_id"]))
        db.audit(tid, ctx["user_id"], "appointment." + st, "lead", a["lead_id"], {"start": start}, ip); db.bump(tid)

# ---- metrics (REAL activity only) --------------------------------------------------------------------------
def metrics(tid, days=None):
    t = tenant_row(tid)
    since = now() - days * 86400 if days else 0
    real = db.all_("SELECT * FROM leads WHERE tenant_id=? AND is_test=0 AND created_at>=?", (tid, since))
    tests = db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=? AND is_test=1", (tid,))["n"]
    n = len(real)
    out = {"period_days": days, "leads": n, "test_leads_excluded": tests, "empty": n == 0, "timezone": t["timezone"],
           "note": "Computed only from this dealership's real activity. Test leads are excluded. No projections."}
    if n == 0:
        out.update(first_response=None, replies=None, appointments=None, drafts=None, by_source=[], opt_outs=0, sold_marked=0)
        return out
    ids = [r["id"] for r in real]
    q = ",".join("?" * len(ids))
    secs = sorted(r["first_response_at"] - r["created_at"] for r in real if r["first_response_at"])
    out["first_response"] = {"answered": len(secs), "unanswered": n - len(secs),
                             "median_seconds": statistics.median(secs) if secs else None,
                             "within_5_min": sum(1 for s in secs if s <= 300), "definition": "time from lead arriving to the first approved email being delivered"}
    replied = db.one(f"SELECT COUNT(DISTINCT lead_id) n FROM messages WHERE tenant_id=? AND direction='in' AND lead_id IN ({q})", (tid, *ids))["n"]
    out["replies"] = {"leads_contacted": len(secs), "leads_replied": replied}
    a = {r["status"]: r["n"] for r in db.all_(f"SELECT status, COUNT(*) n FROM appointments WHERE tenant_id=? AND lead_id IN ({q}) GROUP BY status", (tid, *ids))}
    out["appointments"] = {"set": sum(a.values()), "confirmed": a.get("confirmed", 0), "showed": a.get("showed", 0), "no_show": a.get("no_show", 0)}
    dr = {r["status"]: r["n"] for r in db.all_(f"SELECT status, COUNT(*) n FROM drafts WHERE tenant_id=? AND lead_id IN ({q}) GROUP BY status", (tid, *ids))}
    edited = db.one(f"SELECT COUNT(*) n FROM drafts WHERE tenant_id=? AND lead_id IN ({q}) AND approved_by IS NOT NULL AND edited=1", (tid, *ids))["n"]
    approved = db.one(f"SELECT COUNT(*) n FROM drafts WHERE tenant_id=? AND lead_id IN ({q}) AND approved_by IS NOT NULL", (tid, *ids))["n"]
    out["drafts"] = {"created": sum(dr.values()), "waiting": dr.get("pending", 0), "approved": approved, "approved_as_written": approved - edited, "edited_then_approved": edited,
                     "rejected": dr.get("rejected", 0), "sent": dr.get("sent", 0), "texts_held_no_consent": dr.get("held_consent", 0),
                     "scheduled_for_window": dr.get("scheduled", 0), "approved_not_delivered": dr.get("approved", 0)}
    out["opt_outs"] = sum(1 for r in real if r["stopped"])
    out["sold_marked"] = sum(1 for r in real if r["status"] == "sold")
    src = {}
    for r in real: src[r["source"]] = src.get(r["source"], 0) + 1
    out["by_source"] = sorted(({"source": k, "leads": v} for k, v in src.items()), key=lambda x: -x["leads"])
    return out

# ---- sync state, pricing, checklist ------------------------------------------------------------------------
def sync_state(tid):
    d = engine.tenant_dir(tid)
    st = engine.read_json(os.path.join(d, "status.json"), {}) or {}
    doc = inventory.store_doc(tid)
    t = tenant_row(tid)
    job = None
    if t["sync_job_id"]:
        from . import jobsvc
        j = jobsvc.load_job(t["sync_job_id"])
        if j: job = {k: j.get(k) for k in ("job_id", "status", "progress", "counts", "message", "created_at", "started_at", "finished_at")}
    own = (st.get("stores") or {}).get("own") or {}
    return {"status": st.get("status") or "never_synced", "last_run_finished": st.get("last_run_finished"), "matched_models": st.get("matched_models"),
            "priced_pairs": st.get("priced_pairs"), "own": {k: own.get(k) for k in ("status", "platform", "counts", "captured_at", "errors")},
            "captured_at": (doc or {}).get("captured_at"), "job": job, "stale": (doc or {}).get("stale")}

def pricing(tid):
    m = inventory.matches_doc(tid)
    cfg = engine.load_config(tid) or {}
    if not m:
        return {"available": False, "competitors": [c["name"] for c in cfg.get("competitors", [])], "captured_at": None}
    comps = []
    for c in m.get("competitors", []):
        pairs = [p for p in c.get("pairs", []) if p.get("gap") is not None]
        pairs.sort(key=lambda p: p["gap"])
        cd = inventory.competitor_doc(tid, c["competitor_id"]) or {}
        comps.append({"competitor_id": c["competitor_id"], "name": c["competitor_store"], "matched_models": c["matched_models"], "priced_pairs": c["priced_pairs"],
                      "competitor_lower_count": c["competitor_lower_count"], "own_lower_count": c["own_lower_count"], "gap_definition": c["gap_definition"],
                      "captured_at": cd.get("captured_at"), "source_url": (cd.get("store") or {}).get("website_url"), "stale": cd.get("stale"),
                      "pairs": [{"year": p["year"], "make": p["make"], "model": p["model"], "trim": p["trim"], "own_units": p["own_units"], "competitor_units": p["competitor_units"],
                                 "own_price": (p.get("own") or {}).get(p.get("price_basis") or "advertised_price_with_fees"),
                                 "competitor_price": (p.get("competitor") or {}).get(p.get("price_basis") or "advertised_price_with_fees"), "gap": p["gap"],
                                 "basis": p.get("price_basis"), "like_for_like": p.get("like_for_like"),
                                 "own_url": (p.get("own") or {}).get("detail_url"), "competitor_url": (p.get("competitor") or {}).get("detail_url")}
                                for p in pairs[:150]]})
    own = inventory.store_doc(tid) or {}
    return {"available": True, "generated_at": m.get("generated_at"), "own_captured_at": own.get("captured_at"), "own_store": own.get("store"), "competitors": comps}

def _fmt_date(ts, tz):
    if not ts: return "an unknown date"
    if isinstance(ts, str):
        try: ts = datetime.datetime.fromisoformat(ts).timestamp()
        except ValueError: return ts
    return timeutil.local(ts, tz).strftime("%b %-d, %Y %-I:%M %p %Z")

def checklist(tid):
    t = tenant_row(tid)
    s = sync_state(tid)
    pv = providers.status()
    real_leads = db.one("SELECT COUNT(*) n, MAX(created_at) last FROM leads WHERE tenant_id=? AND is_test=0", (tid,))
    test_leads = db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=? AND is_test=1", (tid,))["n"]
    def item(key, title, state, detail, action=None):
        return {"key": key, "title": title, "state": state, "detail": detail, "action": action}
    own = s["own"] or {}
    cnt = own.get("counts") or {}
    job = s["job"]
    if s["status"] in ("ok", "partial") and cnt.get("total"):
        inv = item("inventory", "Inventory from your website", "connected", f"{cnt['total']:,} vehicles ({cnt.get('new', 0):,} new, {cnt.get('used', 0):,} used), read from {t['website']} on {_fmt_date(s['captured_at'], t['timezone'])}.")
    elif job and job["status"] in ("queued", "running"):
        inv = item("inventory", "Inventory from your website", "in_progress", "Reading your website now.")
    elif s["status"] == "needs_feed" or (job and job["status"] == "needs_feed"):
        inv = item("inventory", "Inventory from your website", "requires_setup", "We couldn't read inventory from your public site automatically. We need a CSV/XML/API feed from your website vendor.")
    elif s["status"] == "never_synced" and not job:
        inv = item("inventory", "Inventory from your website", "requires_setup", "Not synced yet.", "sync")
    else:
        inv = item("inventory", "Inventory from your website", "error", "The last read failed: " + "; ".join((own.get("errors") or [(job or {}).get("message") or "unknown error"])[:1]), "sync")
    pp = s.get("priced_pairs")
    comp = item("competitors", "Competitor price comparison", "connected" if pp else ("in_progress" if inv["state"] == "in_progress" else "requires_setup"),
                f"{pp} model/trim price matches against your competitors (public advertised prices)." if pp else "No comparable priced models yet. Add same-brand competitors in Settings.")
    if real_leads["n"]:
        ls = item("lead_source", "Lead source (ADF / webhook / email)", "connected", f"{real_leads['n']} real lead(s) received; latest {_fmt_date(real_leads['last'], t['timezone'])}.")
    else:
        ls = item("lead_source", "Lead source (ADF / webhook / email)", "requires_setup",
                  "No real leads received yet. Give your lead providers or CRM the intake address on the Setup page." + (f" ({test_leads} test lead(s) sent.)" if test_leads else ""), "intake")
    addr = bool(t["address"])
    def prov_item(key, title, ch, extra):
        p = pv[ch]
        return item(key, title, {"connected": "connected", "test_outbox": "test_only"}.get(p["state"], "requires_setup"), p["detail"] + extra)
    em = prov_item("email", "Email sending", "email", "" if addr else " Add the store's postal address in Settings (required in every email).")
    if em["state"] == "connected" and not addr: em["state"] = "requires_setup"
    dom_ok = bool(t["settings"].get("email_domain_confirmed_at"))
    dom = item("email_domain", "Email domain (SPF / DKIM / DMARC)", "connected" if dom_ok else "requires_setup",
               "Marked as confirmed by your manager." if dom_ok else "A DNS admin adds SPF, DKIM and DMARC records for your sending subdomain; then mark it confirmed in Settings.")
    sms = prov_item("sms", "Text messages (SMS, 10DLC registration)", "sms", " Texts stay held for every shopper without documented consent.")
    soc = item("social", "Social posting and Google Business", "requires_setup", "Not available yet. Dealer Bot does not post anything anywhere.")
    crm = item("crm", "CRM / DMS for sold and gross", "requires_setup", "Not connected. Sold status is marked by hand; Dealer Bot shows no gross or ROI numbers.")
    sd = item("store_details", "Store postal address and phone", "connected" if addr else "requires_setup", "Set." if addr else "Required for the email footer.", "settings")
    return {"items": [inv, comp, ls, em, dom, sms, soc, crm, sd]}

def intake_info(t, base_url):
    b = f"{base_url}/api/v2/intake/{t['key']}"
    return {"adf_url": b + "/adf", "json_url": b + "/json", "email_url": b + "/email",
            "auth": "Send the secret in the X-Lead-Secret header (or as ?secret=... if your provider can't set headers). Rotate it any time in Settings.",
            "email_hint": f"For an inbox: run the mail poller (see PLATFORM.md) with tenant key {t['key']}; or forward raw messages to the /email URL."}

# ---- test lead -------------------------------------------------------------------------------------------
def send_test_lead(ctx, body, ip):
    tid = ctx["tenant_id"]
    ok, _ = security.LIMITER.hit("testlead:" + tid, 20, 3600)
    if not ok: raise ApiError(429, "Too many test leads this hour")
    veh = {}
    doc = inventory.store_doc(tid)
    if doc:
        cands = [u for u in doc.get("units", []) if u.get("condition") == "new" and inventory.price_of(u) and (u.get("status") or "").lower() == "in stock"]
        if cands:
            u = cands[int(now()) % len(cands)]
            veh = {"year": str(u.get("year")), "make": u.get("make"), "model": u.get("model"), "trim": u.get("trim"), "stock": u.get("stock_number"), "vin": u.get("vin")}
    with_consent = bool(body.get("with_sms_consent"))
    n = db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=? AND is_test=1", (tid,))["n"] + 1
    lead = {"first": "Test", "last": f"Lead {n}", "email": f"test.lead{n}@example.com", "phone": "+14155550100", "vehicle": veh,
            "comments": "TEST LEAD: is this one still available? Could I come see it this weekend?", "timeframe": "", "trade": "", "source": "TEST",
            "sms_consent": with_consent, "sms_consent_text": "TEST: simulated consent checkbox" if with_consent else "", "external_id": "", "lang": "en"}
    lid, _ = create_lead(tid, lead, "test", ctx["user_id"], True, ip)
    return lid

# ---- audit / outbox ----------------------------------------------------------------------------------------
def audit_list(tid, limit=100):
    return {"audit": [{"id": a["id"], "at": a["at"], "action": a["action"], "entity": a["entity"], "entity_id": a["entity_id"], "detail": db.jl(a["detail"], {}), "user": a["uname"]}
                      for a in db.all_("SELECT a.*, u.name AS uname FROM audit a LEFT JOIN users u ON u.id=a.user_id WHERE a.tenant_id=? ORDER BY a.id DESC LIMIT ?", (tid, min(limit, 300)))]}

def outbox_list(tid, limit=50):
    return {"outbox": [dict(r) for r in db.all_("SELECT id,lead_id,draft_id,channel,to_addr,subject,body,at,sink FROM outbox WHERE tenant_id=? ORDER BY at DESC LIMIT ?", (tid, limit))],
            "note": "Test outbox: messages here were NOT delivered to anyone."}

# ---- sync ------------------------------------------------------------------------------------------------
def enqueue_sync(tid, actor=None, ip=None):
    from . import jobsvc
    if config.env_bool("DEALERBOT_SYNC_DISABLED"):
        return None
    jid = jobsvc.enqueue(tid)
    db.run("UPDATE tenants SET sync_job_id=?, last_sync_enqueued=? WHERE id=?", (jid, now(), tid))
    db.audit(tid, actor, "sync.enqueued", "tenant", tid, {"job": jid}, ip)
    db.bump(tid)
    return jid

def _refresh_interval(tid):
    """Per-store cadence chosen in the app (3-24 h, default SYNC_INTERVAL); stored by the Profit Engine API."""
    try:
        p = os.path.join(config.ROOT, "pricing_state", tid, "scopes", "main", "refresh.json")
        h = int(json.load(open(p)).get("hours"))
        return max(3, min(24, h)) * 3600
    except Exception:
        return config.SYNC_INTERVAL

def resync_due():
    n = 0
    for r in db.all_("SELECT id, COALESCE(last_sync_enqueued,0) AS last FROM tenants WHERE COALESCE(last_sync_enqueued,0)<?", (now() - 3 * 3600,)):
        if now() - r["last"] < _refresh_interval(r["id"]):
            continue
        try:
            if enqueue_sync(r["id"]): n += 1
        except Exception as e:
            log("resync_failed", tenant=r["id"], error=str(e)[:100])
    return n
