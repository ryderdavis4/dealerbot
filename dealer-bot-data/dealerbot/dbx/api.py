"""/api/dbx/<tenant>/...  Connect-your-store, credential vault endpoints, alert rules, 30-day plan.
Auth = same as the Profit Engine (platform session + CSRF for real stores; per-browser sandbox for the DEMO store, which is read-only here).
Credentials: GM (role gm/manager) only; secrets are write-only (never returned, never logged)."""
import os, re, json, time, datetime
from ..pricing import api as PA
from ..pricing.store import read_json, atomic_write, now_iso, lock, Scope
from ..profit import api as EA, engine as EN, roles as R, gm as GM
from . import connectors as C, vault, rivals as RV, pillars as PL, plugins as PG

PErr = PA.PErr
WEEKS = [
    ("Week 1", "Connect and baseline", ["Connect the website and inventory feed, confirm the last-synced time.", "Point one lead source at the per-store intake address and send one test lead.",
        "Type your monthly unit and gross targets, and this month so far.", "Enter unit costs and floors for your highest-volume units."]),
    ("Week 2", "Answer faster, price with evidence", ["Approve or reject every price-match draft with your floors in place.", "Work the leads marked AT RISK before anything else each morning.",
        "Record the result (or no result) on every action you complete."]),
    ("Week 3", "Follow-ups and aged units", ["Review follow-up drafts for leads that went quiet.", "Decide every LIQUIDATE and ACCELERATE unit: price, wholesale or event.", "Import the Sold Log so results use your real sales."]),
    ("Week 4", "Measure against your own baseline", ["Import the Sold Log again and compare with the baseline captured on Day 1.", "Write down what you will keep, change or stop.", "Hold the day-30 review call."]),
]

def _need_gm(ctx):
    if ctx.role not in ("gm",): raise PermissionError("Only the General Manager can manage connections and credentials")

def _need_account(ctx):
    if ctx.mode != "account": raise PErr(403, "The DEMO store is read-only here. Create your own store (Build) to connect real systems.")

def _audit(ctx):
    def f(action, entity=None, detail=None):
        EN.ACT.audit(ctx.scope, ctx.actor, action, "connector", entity, detail or {})
    return f

def _base(h):
    host = h.headers.get("Host") or "localhost"
    proto = "https" if EA.PA._https(h) else "http"
    return f"{proto}://{host}"

def connect_overview(h, ctx):
    st = C._state(ctx.tid); facts = C.feed_facts(ctx.tid, ctx.demo)
    crm = [C.public_connector(ctx, cid, st, facts) for cid in C.ORDER]
    sites = C.sites_get(ctx.tid)
    tdir = os.path.join(PA.A.TENANTS_DIR, ctx.tid)
    status = read_json(os.path.join(tdir, "status.json"), {}) or {}
    inv = read_json(os.path.join(tdir, "inventory.json"), {}) or {}
    own = (status.get("stores") or {}).get("own") or {}
    errors = list(own.get("errors") or [])[:5]
    comps = []
    for sid, r in (status.get("stores") or {}).items():
        if sid == "own": continue
        comps.append({"id": sid, "name": r.get("name"), "status": r.get("status"), "captured_at": r.get("captured_at"), "units": (r.get("counts") or {}).get("total"), "errors": (r.get("errors") or [])[:3]})
    hours = 6
    try: hours = int((read_json(ctx.scope.p("refresh.json"), {}) or {}).get("hours") or 6)
    except Exception: pass
    last = status.get("last_run_finished")
    nxt = None
    if last:
        try: nxt = (datetime.datetime.fromisoformat(last) + datetime.timedelta(hours=hours)).isoformat(timespec="seconds")
        except ValueError: pass
    out = {"demo": ctx.demo, "mode": ctx.mode, "role": ctx.role, "can_manage": ctx.mode == "account" and ctx.role == "gm",
           "store": {"name": ctx.cfg.get("store_name"), "website": ctx.cfg.get("website_url") if not ctx.demo else None},
           "website": {"platform": own.get("platform") or (inv.get("store") or {}).get("platform"), "status": own.get("status") or status.get("status") or "never_synced",
                       "last_synced": own.get("captured_at") or inv.get("captured_at"), "units": (own.get("counts") or {}).get("total") or len(inv.get("units") or []),
                       "failure_reasons": errors, "extra_sites": sites.get("extra_sites") or [], "feed_url": sites.get("feed_url"), "feed_last": sites.get("feed_last"),
                       "source": inv.get("source"), "resync_hours": hours, "next_expected": nxt, "simulated": bool(inv.get("simulated")),
                       "competitors": comps, "tag": "DEMO" if ctx.demo else "ACTUAL"},
           "crm": crm, "primary_crm": st.get("_primary"), "feed": facts, "generated_at": now_iso(),
           "outbound": {"email": "OFF", "sms": "OFF", "note": "Email and SMS are OFF. Nothing is sent to a customer without a named manager approving it."}}
    try:
        sv = RV.sites(ctx.tid); out["sites"] = sv
        out["website"]["competitors"] = [{"id": r["id"], "name": r["name"], "status": r["status"], "captured_at": r["captured_at"], "units": r["units"], "errors": r["errors"][:3]} for r in sv["rivals"]]
    except Exception:
        out["sites"] = None
    if ctx.mode == "account":
        from .. import service
        t = service.tenant_row(ctx.tid)
        if t and ctx.role == "gm":
            b = _base(h) + "/api/v2/intake/" + t["key"]
            out["intake"] = {"adf_url": b + "/adf", "json_url": b + "/json", "email_url": b + "/email",
                             "auth": "Send the lead secret in the X-Lead-Secret header (shown once when the store was created or rotated; rotate it in this panel).",
                             "secret_shown": False}
    return out

def market_rules(ctx):
    return read_json(ctx.scope.p("alert_rules.json"), {}) or {}

def plan_get(ctx):
    doc = read_json(ctx.scope.p("plan30.json"), None)
    pace = GM.pace(ctx)
    cur = {"pace": {k: pace.get(k) for k in ("month", "state", "targets", "so_far", "units", "gross")}}
    try:
        from ..integrations.vinsolutions import store as vs
        cur["leads_loaded"] = len([l for l in vs.leads(ctx.tid) if not l.get("test")])
    except Exception:
        cur["leads_loaded"] = None
    return {"plan": doc, "now": cur, "weeks": [{"n": w, "title": t, "actions": a} for w, t, a in WEEKS], "demo": ctx.demo, "mode": ctx.mode,
            "note": "Nothing here promises or predicts a lift. The baseline is your own data on Day 1; results are compared with it and labeled MEASURED or USER INPUT. Email and SMS stay OFF."}

def plan_start(ctx, b):
    _need_account(ctx)
    if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can start the plan")
    pace = GM.pace(ctx); ov = EN.overview(ctx)
    t = GM.get_targets(ctx)
    baseline = {"captured_at": now_iso(), "by": ctx.actor,
                "targets": {"units": t.get("units"), "gross": t.get("gross"), "tag": "USER INPUT" if t.get("units") is not None else None},
                "so_far": {"units": (pace.get("so_far") or {}).get("units"), "gross": (pace.get("so_far") or {}).get("gross"), "source": ((pace.get("so_far") or {}).get("source") or {}).get("label"), "tag": ((pace.get("so_far") or {}).get("source") or {}).get("tag")},
                "response_median_sec": (ov.get("response") or {}).get("median_sec"), "response_n": (ov.get("response") or {}).get("n"),
                "open_opportunities": ov["totals"].get("open"), "exposure_estimated": ov["totals"].get("estimated"),
                "units_in_inventory": ov["inventory"].get("units")}
    plan = {"started_at": now_iso(), "started_by": ctx.actor, "baseline": baseline, "done": {}}
    with lock(): atomic_write(ctx.scope.p("plan30.json"), plan)
    EN.ACT.audit(ctx.scope, ctx.actor, "plan.started", "plan", None, {})
    return plan_get(ctx)

def plan_check(ctx, b):
    _need_account(ctx)
    plan = read_json(ctx.scope.p("plan30.json"), None)
    if not plan: raise PErr(409, "Start the plan first")
    k = str(b.get("key") or "")
    if not re.match(r"^w[1-4]-\d$", k): raise PErr(400, "bad item")
    if b.get("done"): plan["done"][k] = {"at": now_iso(), "by": ctx.actor}
    else: plan["done"].pop(k, None)
    with lock(): atomic_write(ctx.scope.p("plan30.json"), plan)
    return plan_get(ctx)

def crm_route(h, method, ctx, p, q):
    from ..crm import service as CS
    g = method == "GET"
    try:
        if p == [] and g:
            sts, facts = CS.statuses(ctx.tid, ctx.demo)
            out = {"demo": ctx.demo, "crms": sts, "inbound_facts": facts, "email_provider": "configured" if CS.email_provider_configured() else "off",
                   "outbound": None if ctx.demo else CS.public_cfg(ctx.tid), "pushable": [] if ctx.demo or ctx.mode != "account" else CS.pushable(ctx.tid) + PL.pushable_schedules(ctx),
                   "pushes": [] if ctx.demo else CS.push_log(ctx.tid, 20), "can_manage": ctx.mode == "account" and ctx.role == "gm",
                   "notes": [CS.G.COMMON_IN, CS.G.COMMON_OUT, "Nothing is sent to a customer from here. Only manager-approved leads, confirmed appointments and scheduled follow-ups go to your own CRM."],
                   "partner_claim": "Dealer Bot is not a partner of, certified by, or endorsed by any CRM vendor."}
            if ctx.mode == "account" and ctx.role == "gm":
                from .. import service
                out["inbound"] = CS.inbound_info(service.tenant_row(ctx.tid), _base(h))
            return out
        _need_account(ctx); _need_gm(ctx)
        if p == ["outbound"] and not g:
            PA._rl("crm-cfg:" + ctx.tid, 30, 3600)
            return {"outbound": CS.save_cfg(ctx, PA._body(h), _audit(ctx)), "note": "Saved. Secrets are stored encrypted and never shown again."}
        if p == ["adf"] and g:
            kind, iid = (q.get("kind") or [""])[0], (q.get("id") or [""])[0][:40]
            xml = PL.schedule_adf(ctx, iid) if kind == "schedule" else CS.payload(ctx.tid, kind, iid)
            return {"kind": kind, "id": iid, "adf": xml, "note": "Preview only. Nothing was sent."}
        if p == ["push"] and not g:
            PA._rl("crm-push:" + ctx.tid, 120, 3600)
            b = PA._body(h)
            kind, iid = str(b.get("kind") or ""), str(b.get("id") or "")[:40]
            if kind == "schedule": return PL.push_schedule(ctx, iid, _audit(ctx))
            return CS.push(ctx, kind, iid, _audit(ctx))
    except CS.CrmErr as e:
        raise PErr(e.code, e.msg, e.details)
    except PL.PillarErr as e:
        raise PErr(e.code, e.msg, e.details)
    raise PErr(404, "not found")

def route(h, method, ctx, p, q):
    g = method == "GET"; n = len(p)
    if p and p[0] == "operator":
        from ..opmode import core as OPC
        if not g: PA._rl("operator:" + ctx.tid, 120, 3600)
        try: out = OPC.route(h, method, ctx, p, lambda: PA._body(h))
        except OPC.OpErr as e: raise PErr(e.code, e.msg, e.details)
        if out is None: raise PErr(404, "not found")
        return out
    if p and p[0] == "connections":
        if not g: PA._rl("plugins:" + ctx.tid, 120, 3600)
        try: out = PG.route(h, method, ctx, p, lambda: PA._body(h), _base(h))
        except PG.PlugErr as e: raise PErr(e.code, e.msg, e.details)
        except GM.GErr as e: raise PErr(e.code, e.msg, e.details)
        if out is None: raise PErr(404, "not found")
        return out
    if p and (p[0] in ("price-prefs", "posts") or p[:2] in (["crm", "leads"], ["crm", "schedule"])):
        if not g: PA._rl("pillars:" + ctx.tid + ":" + (ctx.scope.name if ctx.scope else ""), 240, 3600)
        try: out = PL.route(h, method, ctx, p, lambda: PA._body(h), _audit(ctx))
        except PL.PillarErr as e: raise PErr(e.code, e.msg, e.details)
        if out is None: raise PErr(404, "not found")
        return out
    if p == ["connect"] and g: return connect_overview(h, ctx)
    if n == 3 and p[:2] == ["connect", "connector"] and not g:
        _need_account(ctx); _need_gm(ctx); PA._rl("cred:" + ctx.tid, 30, 3600)
        body = PA._body(h)
        try: return {"connector": C.save_connector(ctx, p[2], body, _audit(ctx)), "note": "Saved encrypted. The secret cannot be read back; revoke it any time."}
        except C.CErr as e: raise PErr(e.code, e.msg, e.details)
    if n == 4 and p[:2] == ["connect", "connector"] and p[3] == "revoke" and not g:
        _need_account(ctx); _need_gm(ctx); PA._body(h)
        try: return {"connector": C.revoke_connector(ctx, p[2], _audit(ctx)), "note": "Credential deleted from the vault."}
        except C.CErr as e: raise PErr(e.code, e.msg)
    if p == ["connect", "primary"] and not g:
        _need_account(ctx); _need_gm(ctx)
        try: return C.set_primary(ctx, str(PA._body(h).get("id") or ""), _audit(ctx))
        except C.CErr as e: raise PErr(e.code, e.msg)
    if p == ["connect", "sites"] and not g:
        _need_account(ctx); _need_gm(ctx)
        try: return C.save_sites(ctx, PA._body(h), _audit(ctx))
        except C.CErr as e: raise PErr(e.code, e.msg, e.details)
    if p == ["connect", "feed"] and not g:
        _need_account(ctx); _need_gm(ctx); PA._rl("feed:" + ctx.tid, 6, 3600); PA._body(h)
        try: return C.fetch_feed(ctx, _audit(ctx))
        except C.CErr as e: raise PErr(e.code, e.msg)
    if p == ["connect", "sites"] and g:
        return RV.sites(ctx.tid) if not ctx.demo else {"demo": True, **RV.sites(ctx.tid)}
    if p == ["connect", "rivals"] and not g:
        _need_account(ctx); _need_gm(ctx); PA._rl("rival-add:" + ctx.tid, 30, 3600)
        try: return 201, {"rival": RV.add_rival(ctx, PA._body(h), _audit(ctx)), "note": "Saved. Press “Check rivals now” to read it (public pages only, robots.txt honored)."}
        except RV.RErr as e: raise PErr(e.code, e.msg, e.details)
    if n == 4 and p[:2] == ["connect", "rivals"] and p[3] == "remove" and not g:
        _need_account(ctx); _need_gm(ctx); PA._body(h)
        try: return RV.remove_rival(ctx, p[2], _audit(ctx))
        except RV.RErr as e: raise PErr(e.code, e.msg)
    if p == ["connect", "sync"] and not g:
        _need_account(ctx); _need_gm(ctx); PA._body(h)
        run = RV.job_running(read_json(os.path.join(PA.A.TENANTS_DIR, ctx.tid, "config.json"), {}) or {})
        if run: return {"job_id": run["job_id"], "already_running": True, "note": "A read is already in progress for this store."}
        PA._rl("dsync:" + ctx.tid, 6, 3600)
        RV.use_website(ctx)
        from .. import service
        try: jid = service.enqueue_sync(ctx.tid, None, None)
        except RuntimeError as e: raise PErr(503, str(e))
        if not jid: raise PErr(503, "Syncing is disabled on this server")
        return {"job_id": jid, "note": "Website read queued. It honors robots.txt and each site's crawl delay."}
    if p and p[0] == "bdc":
        from ..bdc import api as BDC
        return BDC.dbx_route(h, method, ctx, p[1:], q)
    if p and p[0] == "crm":
        return crm_route(h, method, ctx, p[1:], q)
    if p == ["alert-rules"]:
        if g: return {"rules": market_rules(ctx), "note": "Alert rules run on real rival price changes found at each sync. In-app only: email and SMS are OFF."}
        if ctx.role not in ("gm", "gsm", "used_mgr", "sales_mgr"): raise PermissionError("Your role cannot change alert rules")
        b = PA._body(h); rules = {}
        for k, lo, hi in (("drop_abs", 50, 50000), ("drop_pct", 0.1, 50)):
            v = b.get(k)
            if v in (None, ""): continue
            try: v = float(v)
            except (TypeError, ValueError): raise PErr(400, f"{k}: a number is required")
            if not (lo <= v <= hi): raise PErr(400, f"{k}: between {lo} and {hi}")
            rules[k] = v
        rules["enabled"] = bool(b.get("enabled", True)); rules["updated_at"] = now_iso(); rules["updated_by"] = ctx.actor
        with lock(): atomic_write(ctx.scope.p("alert_rules.json"), rules)
        EN.ACT.audit(ctx.scope, ctx.actor, "alert.rules", "rules", None, rules)
        return {"rules": rules}
    if p == ["plan"]:
        if g: return plan_get(ctx)
        b = PA._body(h)
        return plan_check(ctx, b) if b.get("key") else plan_start(ctx, b)
    raise PErr(404, "not found")

def handle(h, method, path, q):
    if not path.startswith("/api/dbx/"): return False
    extra = []
    try:
        parts = [x for x in path.split("/") if x][2:]
        if method not in ("GET", "POST", "HEAD"): raise PErr(405, "method not allowed")
        if not parts: raise PErr(404, "not found")
        ip = h.client_ip() if hasattr(h, "client_ip") else "?"
        PA._rl("dbx:" + ip, 300, 60)
        if method == "HEAD": method = "GET"
        ctx, pc = EA._ctx(h, method, parts[0])
        if pc.cookie: extra.append(("Set-Cookie", pc.cookie))
        out = route(h, method, ctx, parts[1:], q)
        code, obj = out if isinstance(out, tuple) else (200, out)
        PA._send(h, code, obj, extra)
    except PErr as e:
        b = {"error": e.msg}
        if e.details: b["details"] = e.details
        PA._send(h, e.code, b, extra)
    except GM.GErr as e:
        PA._send(h, e.code, {"error": e.msg, **({"details": e.details} if e.details else {})}, extra)
    except PermissionError as e:
        PA._send(h, 403, {"error": str(e)}, extra)
    except (ValueError, KeyError) as e:
        PA._send(h, 409 if isinstance(e, ValueError) else 404, {"error": str(e).strip("'\"")}, extra)
    except Exception:
        import traceback
        print(now_iso(), "dbx api error", traceback.format_exc()[-1200:], flush=True)
        PA._send(h, 500, {"error": "internal error"}, extra)
    return True
