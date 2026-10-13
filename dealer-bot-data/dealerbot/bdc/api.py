"""HTTP for the 24/7 BDC.
Signed-in (session cookie + CSRF + same-origin, RBAC on the server):   /api/v2/bdc/...
Public, secret-authenticated intake:                                   POST /api/v2/bdc/hooks/<store key>/lead  (HMAC-SHA256)
                                                                       POST /api/v2/bdc/form/<store key>        (website form)
Front-end dashboard (demo / private review / account):                 GET  /api/dbx/<tenant>/bdc/dashboard"""
import json, re, urllib.parse
from .. import db, config, security, service
from ..security import Invalid, LIMITER
from ..service import ApiError
from . import model, automation, dashboard, rbac, mfa, ingest, cadence

KEY_RE = re.compile(r"^k[0-9a-f]{16}$")

def _need(s, perm):
    try:
        return rbac.need(s, perm)
    except rbac.Denied as e:
        db.audit(s["tenant_id"], s["user_id"], "rbac.denied", "permission", perm, {"role": e.role})
        raise ApiError(403, str(e))

def _rate(key, limit, window, msg="Too many requests, slow down"):
    ok, retry = LIMITER.hit(key, limit, window)
    if not ok:
        raise ApiError(429, msg, [f"retry after {retry}s"])

def public_route(h, method, p, q, ip, api2):
    """Before authentication. Returns None if not a public BDC route."""
    if len(p) == 4 and p[:2] == ["bdc", "hooks"] and p[3] == "lead" and method == "POST":
        key = p[2]
        if not KEY_RE.match(key): raise ApiError(404, "not found")
        _rate("bdc-hook-ip:" + ip, 120, 60, "Rate limit: too many webhook calls from this address")
        t = service.tenant_by_key(key)
        if not t: raise ApiError(404, "not found")
        _rate("bdc-hook-t:" + t["id"], 600, 60, "Rate limit: too many leads for this dealership per minute")
        ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        raw = api2.read_body(h, config.MAX_INTAKE_BODY, ("application/json", "application/xml", "text/xml"))
        try:
            ingest.verify(t["id"], h.headers, raw)
        except ingest.HookError as e:
            model.log_sync(t["id"], "in", "signed-webhook", "lead", False, 0, [e.msg])
            raise ApiError(e.code, e.msg)
        try:
            lid, dup = ingest.webhook(t["id"], ctype, raw, ip)
        except Invalid as e:
            model.log_sync(t["id"], "in", "signed-webhook", "lead", False, 0, e.details)
            raise
        return (200 if dup else 201), {"ok": True, "lead_id": lid, "duplicate": dup}
    if len(p) == 3 and p[:2] == ["bdc", "form"] and method == "POST":
        key = p[2]
        if not KEY_RE.match(key): raise ApiError(404, "not found")
        _rate("bdc-form-ip:" + ip, 10, 600, "Too many form submissions from this address; try again later")
        t = service.tenant_by_key(key)
        if not t: raise ApiError(404, "not found")
        org = h.headers.get("Origin") or ""
        allowed = {urllib.parse.urlsplit(t["website"] or "").netloc.lower(), (h.headers.get("Host") or "").lower()}
        if org and urllib.parse.urlsplit(org).netloc.lower() not in allowed:
            raise ApiError(403, "This form can only be posted from the dealership's own website")
        ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        raw = api2.read_body(h, 16 * 1024, ("application/json", "application/x-www-form-urlencoded"))
        if ctype == "application/json":
            try: fields = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError): raise ApiError(400, "invalid JSON")
            if not isinstance(fields, dict): raise ApiError(400, "JSON object expected")
        else:
            fields = {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode("utf-8", "replace"), max_num_fields=30).items()}
        fields = {str(k)[:40]: (v[:4000] if isinstance(v, str) else v if isinstance(v, (bool, int)) else str(v)[:200]) for k, v in fields.items()}
        lid, dup = ingest.form(t["id"], fields, ip)
        return 201, {"ok": True, "received": True}        # never reveal lead ids or duplicate status to the public
    return None

def route(h, method, p, q, ip, s, api2):
    """Signed-in BDC routes (p starts after 'bdc'). s = session dict."""
    tid = s["tenant_id"]
    g = method == "GET"
    n = len(p)
    s = dict(s); s["bdc_role"] = rbac.role_of(s["user_id"], tid, s.get("role"))
    body = (lambda: api2.read_json(h)) if not g else (lambda: {})
    if p == ["me"] and g:
        return {"role": s["bdc_role"], "role_label": rbac.ROLES.get(s["bdc_role"]), "permissions": rbac.perms(s["bdc_role"]), "mfa_enabled": mfa.enabled(s["user_id"])}
    if p == ["dashboard"] and g:
        _need(s, "leads.view_assigned") if not rbac.can(s["bdc_role"], "leads.view_all") else None
        return dashboard.build(tid, "account", s)
    if p == ["leads"] and g:
        if not (rbac.can(s["bdc_role"], "leads.view_all") or rbac.can(s["bdc_role"], "leads.view_assigned")): _need(s, "leads.view_all")
        lc = (q.get("status") or [None])[0]
        sql, args = "SELECT * FROM leads WHERE tenant_id=?", [tid]
        if lc:
            if lc not in model.LKEYS: raise Invalid("status: one of " + ", ".join(model.LKEYS))
            sql += " AND lifecycle=?"; args.append(lc)
        if not rbac.can(s["bdc_role"], "leads.view_all"):
            sql += " AND assigned_to=?"; args.append(s["user_id"])
        return {"leads": [model.record(r) for r in db.all_(sql + " ORDER BY created_at DESC LIMIT 200", args)]}
    if n == 2 and p[0] == "leads" and g:
        r = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (p[1], tid))
        if not r: raise ApiError(404, "lead not found")
        if not rbac.can(s["bdc_role"], "leads.view_all") and r["assigned_to"] != s["user_id"]: raise ApiError(404, "lead not found")
        msgs = [dict(m) for m in db.all_("SELECT direction, channel, subject, body, at, provider FROM messages WHERE lead_id=? AND tenant_id=? ORDER BY at", (p[1], tid))]
        return {"lead": model.record(r, msgs), "cadence": [dict(c) for c in db.all_("SELECT step, due_at, status, why FROM cadence_steps WHERE lead_id=? AND tenant_id=? ORDER BY step", (p[1], tid))]}
    if n == 3 and p[0] == "leads" and p[2] == "status" and not g:
        _need(s, "leads.edit"); b = body()
        r = db.one("SELECT assigned_to FROM leads WHERE id=? AND tenant_id=?", (p[1], tid))
        if not r: raise ApiError(404, "lead not found")
        if not rbac.can(s["bdc_role"], "leads.view_all") and r["assigned_to"] != s["user_id"]: raise ApiError(404, "lead not found")
        st = str(b.get("status") or "")
        if st == "do_not_contact":
            service.lead_action({**s, "role": "manager", "name": s["name"]}, p[1], {"action": "opt_out"}, ip); return {"ok": True}
        try: model.set_lifecycle(tid, p[1], st, s["user_id"], "manual", ip)
        except ValueError as e: raise Invalid(str(e))
        except PermissionError as e: raise ApiError(409, str(e))
        if st in ("sold", "lost"): cadence.stop(tid, p[1], st)
        return {"ok": True}
    if n == 3 and p[0] == "leads" and p[2] == "assign" and not g:
        _need(s, "leads.assign"); b = body()
        uid = str(b.get("user_id") or "")
        if not db.one("SELECT 1 FROM memberships WHERE user_id=? AND tenant_id=?", (uid, tid)): raise Invalid("user_id: not on this store's team")
        if db.run("UPDATE leads SET assigned_to=?, updated_at=? WHERE id=? AND tenant_id=?", (uid, config.now(), p[1], tid)).rowcount != 1: raise ApiError(404, "lead not found")
        db.audit(tid, s["user_id"], "lead.assigned", "lead", p[1], {"to": uid}, ip); return {"ok": True}
    if n == 3 and p[0] == "leads" and p[2] == "resume-cadence" and not g:
        _need(s, "leads.edit"); body(); return {"resumed": cadence.resume(tid, p[1], s["user_id"], ip)}
    if n == 3 and p[0] == "approvals" and not g:
        did, act = p[1], p[2]
        legacy = {**s, "role": "manager"}
        if act == "approve":
            _need(s, "approvals.decide"); body(); _rate("approve:" + s["user_id"], 120, 60)
            return {"ok": True, "result": service.approve_draft(legacy, did, ip)}
        if act == "reject":
            _need(s, "approvals.decide"); body(); service.reject_draft(legacy, did, ip); return {"ok": True}
        if act == "edit":
            _need(s, "drafts.edit")
            if not rbac.can(s["bdc_role"], "leads.view_all"):
                d = db.one("SELECT l.assigned_to FROM drafts d JOIN leads l ON l.id=d.lead_id WHERE d.id=? AND d.tenant_id=?", (did, tid))
                if not d or d["assigned_to"] != s["user_id"]: raise ApiError(404, "draft not found")
            service.edit_draft(legacy, did, body(), ip); return {"ok": True}
    if p == ["rules"] and g:
        _need(s, "automation.view"); return {"rules": automation.rules(tid), "statuses": automation.STATUSES}
    if n == 3 and p[0] == "rules" and p[2] == "status" and not g:
        _need(s, "automation.manage")
        try: return {"status": automation.set_rule_status(tid, p[1], str(body().get("status") or ""), s["user_id"], ip)}
        except ValueError as e: raise Invalid(str(e))
        except LookupError: raise ApiError(404, "rule not found")
    if p == ["runs"] and g:
        _need(s, "automation.view"); return {"runs": automation.runs(tid, 100)}
    if p == ["kill"] and not g:
        b = body(); on = bool(b.get("on"))
        _need(s, "killswitch.engage" if on else "killswitch.release")
        reason = security.clean_text(b.get("reason"), "reason", 200, required=on)
        model.set_kill(tid, on, s["user_id"], reason, ip)
        released = 0 if on else automation.release_held(tid)
        return {"ok": True, "on": on, "events_released": released}
    if p == ["tiers"] and g:
        return {"tiers": model.settings(tid)["tiers"], "categories": model.CATEGORIES, "tier_labels": model.TIERS}
    if p == ["tiers"] and not g:
        _need(s, "tiers.manage"); b = body()
        try: return {"tiers": model.set_tier(tid, str(b.get("category")), str(b.get("tier")), bool(b.get("on")), s["user_id"], ip)}
        except ValueError as e: raise Invalid(str(e))
        except PermissionError as e: raise ApiError(409, str(e))
    if p == ["status-map"] and g:
        return model.settings(tid)["status_map"]
    if p == ["status-map"] and not g:
        _need(s, "statusmap.manage")
        try: return model.set_status_map(tid, body(), s["user_id"], ip)
        except ValueError as e: raise Invalid(str(e))
    if p == ["showroom-hours"] and not g:
        _need(s, "statusmap.manage")
        try: return {"hours": model.set_showroom_hours(tid, body().get("hours"), s["user_id"], ip), "tag": "USER INPUT"}
        except ValueError as e: raise Invalid(str(e))
    if p == ["import", "csv"] and not g:
        _need(s, "leads.import"); _rate("csv:" + tid, 20, 3600, "Too many imports this hour")
        raw = api2.read_body(h, 2 * 1024 * 1024, ("text/csv", "text/plain"))
        return ingest.csv_import(tid, raw, s["user_id"], ip)
    if p == ["webhook", "rotate"] and not g:
        _need(s, "integrations.manage"); body(); _rate("whrot:" + tid, 10, 3600)
        t = service.tenant_row(tid)
        sec = ingest.rotate_secret(tid, s["user_id"], ip)
        return {"secret": sec, "url": api2.base_url(h) + f"/api/v2/bdc/hooks/{t['key']}/lead",
                "signing": "X-DealerBot-Timestamp: <unix seconds>; X-DealerBot-Signature: v1=<hex HMAC-SHA256(secret, timestamp + '.' + raw body)>",
                "note": "Shown once. Stored encrypted. The previous secret keeps working for 24 hours."}
    if p == ["roles"] and not g:
        b = body()
        try: return {"role": rbac.set_role(s, str(b.get("user_id") or ""), str(b.get("role") or ""), ip)}
        except rbac.Denied as e: raise ApiError(403, str(e))
        except LookupError as e: raise ApiError(404, str(e))
        except ValueError as e: raise Invalid(str(e))
    if p == ["audit"] and g:
        _need(s, "audit.view")
        rows = [{"at": r["at"], "user_id": r["user_id"], "action": r["action"], "entity": r["entity"], "entity_id": r["entity_id"], "detail": db.jl(r["detail"], {})}
                for r in db.all_("SELECT * FROM audit WHERE tenant_id=? ORDER BY id DESC LIMIT 200", (tid,))]
        return {"audit": rows, "chain": dashboard.verify_audit_chain()}
    if p == ["mfa", "setup"] and not g:
        body(); _rate("mfa:" + s["user_id"], 10, 3600)
        if mfa.enabled(s["user_id"]): raise ApiError(409, "MFA is already on. Turn it off first to re-enroll.")
        return mfa.begin(s["user_id"], s["email"])
    if p == ["mfa", "confirm"] and not g:
        _rate("mfa:" + s["user_id"], 10, 3600)
        if not mfa.confirm(s["user_id"], body().get("code")): raise ApiError(400, "That code did not match. Check the device clock and try the next code.")
        db.audit(tid, s["user_id"], "mfa.enabled", "user", s["user_id"], {}, ip); return {"ok": True, "mfa_enabled": True}
    if p == ["mfa", "disable"] and not g:
        b = body()
        if mfa.enabled(s["user_id"]) and not mfa.verify(s["user_id"], b.get("code")): raise ApiError(400, "A current code is required to turn MFA off")
        mfa.disable(s["user_id"]); db.audit(tid, s["user_id"], "mfa.disabled", "user", s["user_id"], {}, ip); return {"ok": True, "mfa_enabled": False}
    raise ApiError(404, "not found")

def dbx_route(h, method, ctx, p, q):
    """GET /api/dbx/<tenant>/bdc/dashboard for the existing front end. Read-only here; actions go to /api/v2/bdc with a session."""
    from ..pricing.api import PErr
    if p != ["dashboard"] or method != "GET":
        raise PErr(404, "not found")
    if ctx.demo:
        dashboard.ensure_demo()
        return dashboard.build(dashboard.DEMO, "demo")
    if ctx.cfg.get("review"):
        return dashboard.empty_review(ctx.cfg.get("store_name"))
    if ctx.mode == "account":
        from .. import api2
        sess = api2.session_of(h)
        if not sess or sess["tenant_id"] != ctx.tid:
            raise PErr(404, "tenant not found")
        if not db.one("SELECT 1 FROM tenants WHERE id=?", (ctx.tid,)):
            return dashboard.empty_review(ctx.cfg.get("store_name"))
        return dashboard.build(ctx.tid, "account", sess)
    return dashboard.empty_review(ctx.cfg.get("store_name"))
