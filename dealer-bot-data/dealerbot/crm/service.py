"""CRM integration that works today without vendor partner approval:
  inbound  - per-store ADF/XML webhook (/api/v2/intake/<key>/adf), JSON webhook, forwarded-email intake, documented intake email
             address format (<key>@DEALERBOT_INTAKE_EMAIL_DOMAIN, routed by mailpoll catch-all mode), CSV lead import.
  outbound - ADF/XML for approved leads / confirmed appointments, pushed to the dealer's CRM webhook (HTTPS, public hosts only),
             or to the CRM's ADF intake email address (OFF until an email provider is configured; the ADF is kept for download).
Statuses are honest: 'connected_adf' only when ADF really flowed. Direct vendor APIs: 'awaiting_vendor_approval', never called.
Secrets (webhook auth header value) are stored encrypted in the vault, never returned and never logged."""
import os, re, json, time, datetime, hashlib, http.client, urllib.parse
from ..pricing.store import read_json, atomic_write, now_iso, lock, append_jsonl, read_jsonl
from ..dbx import vault
from . import adf as ADF, guides as G

HDR_RE = re.compile(r"^[A-Za-z0-9-]{1,40}$")
EMAIL_RE = re.compile(r"^[^@\s<>\"']{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,}$")
FORBIDDEN_HDRS = {"host", "content-length", "content-type", "transfer-encoding", "connection", "cookie"}

class CrmErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

def _dir(tid):
    if not vault.TID_RE.match(tid or ""): raise CrmErr(404, "tenant not found")
    d = os.path.join(vault.STATE, tid); os.makedirs(d, exist_ok=True); return d

def get_cfg(tid): return read_json(os.path.join(_dir(tid), "crm_out.json"), {}) or {}
def push_log(tid, n=50): return list(reversed(read_jsonl(os.path.join(_dir(tid), "crm_push.jsonl"))[-n:])) if os.path.exists(os.path.join(_dir(tid), "crm_push.jsonl")) else []

def email_provider_configured():
    from .. import config
    return bool(config.email_provider() and config.email_provider() != "fake" and config.sending_enabled())

def intake_email_domain(): return (os.environ.get("DEALERBOT_INTAKE_EMAIL_DOMAIN") or "").strip().lower() or None

def public_cfg(tid):
    c = get_cfg(tid)
    return {"crm": c.get("crm") or "generic", "mode": c.get("mode") or "off", "webhook_url": c.get("webhook_url"), "auth_header_name": c.get("auth_header_name"),
            "has_auth_secret": vault.has_secret(tid, "crm_webhook"), "email_to": c.get("email_to"), "saved_at": c.get("saved_at"), "saved_by": c.get("saved_by")}

def save_cfg(ctx, body, audit):
    from ..netguard import validate_url, Blocked
    allowed = {"crm", "mode", "webhook_url", "auth_header_name", "auth_header_value", "email_to", "clear_auth"}
    extra = set(body) - allowed; errs = []
    if extra: errs.append("unknown fields: " + ", ".join(sorted(extra))[:80])
    crm = str(body.get("crm") or "generic")
    if crm not in G.GUIDES: errs.append("crm: choose one of " + ", ".join(G.ORDER))
    mode = str(body.get("mode") or "off")
    if mode not in ("off", "webhook", "email"): errs.append("mode: off, webhook or email")
    url = str(body.get("webhook_url") or "").strip() or None
    if url:
        if not url.lower().startswith("https://"): errs.append("webhook_url: must start with https://")
        else:
            try: validate_url(url)
            except Blocked as e: errs.append(f"webhook_url: {e}")
            except Exception: errs.append("webhook_url: invalid address")
    if mode == "webhook" and not url: errs.append("webhook_url: required for webhook delivery")
    em = str(body.get("email_to") or "").strip() or None
    if em and not EMAIL_RE.match(em): errs.append("email_to: that does not look like an email address")
    if mode == "email" and not em: errs.append("email_to: your CRM's ADF lead-intake email address is required for email delivery")
    hn = str(body.get("auth_header_name") or "").strip() or None
    hv = body.get("auth_header_value")
    if hn and (not HDR_RE.match(hn) or hn.lower() in FORBIDDEN_HDRS): errs.append("auth_header_name: letters, numbers and dashes (e.g. Authorization or X-Api-Key)")
    if hv not in (None, "") and (not isinstance(hv, str) or not re.match(r"^[\x20-\x7e]{1,400}$", hv)): errs.append("auth_header_value: printable characters, up to 400")
    if hv and not hn: errs.append("auth_header_name: required when a header value is given")
    if errs: raise CrmErr(400, "validation failed", errs)
    with lock():
        c = get_cfg(ctx.tid)
        c.update({"crm": crm, "mode": mode, "webhook_url": url, "auth_header_name": hn, "email_to": em, "saved_at": now_iso(), "saved_by": ctx.actor})
        atomic_write(os.path.join(_dir(ctx.tid), "crm_out.json"), c)
        if hv: vault.put_secret(ctx.tid, "crm_webhook", {"value": hv})
        if body.get("clear_auth"): vault.delete_secret(ctx.tid, "crm_webhook")
    audit("crm.outbound_saved", crm, {"mode": mode, "webhook": bool(url), "email_to_set": bool(em), "auth_secret_saved": bool(hv)})
    return public_cfg(ctx.tid)

# ------------------------------------------------------------------ inbound facts / statuses
def inbound_facts(tid):
    from .. import db
    out = {"adf_30d": 0, "json_30d": 0, "email_30d": 0, "csv_total": 0, "last_adf_at": None}
    try:
        since = time.time() - 30 * 86400
        for r in db.all_("SELECT channel_in, COUNT(*) n, MAX(created_at) m FROM leads WHERE tenant_id=? AND is_test=0 AND created_at>? GROUP BY channel_in", (tid, since)):
            k = {"adf": "adf_30d", "json": "json_30d", "webhook": "json_30d", "email": "email_30d"}.get(r["channel_in"])
            if k: out[k] += r["n"]
            if r["channel_in"] in ("adf", "email") and r["m"]: out["last_adf_at"] = datetime.datetime.fromtimestamp(r["m"]).astimezone().isoformat(timespec="seconds")
    except Exception:
        pass
    try:
        from ..integrations.vinsolutions import store as vs
        out["csv_total"] = len([l for l in vs.leads(tid) if not l.get("test")])
    except Exception:
        pass
    return out

def statuses(tid, demo=False):
    f = inbound_facts(tid) if not demo else {"adf_30d": 0, "json_30d": 0, "email_30d": 0, "csv_total": 0, "last_adf_at": None}
    c = public_cfg(tid) if not demo else {"crm": "generic", "mode": "off"}
    last_ok = next((p for p in push_log(tid, 200) if p.get("ok")), None) if not demo else None
    inbound_ok = (f["adf_30d"] + f["email_30d"]) > 0
    out = []
    for cid in G.ORDER:
        g = G.GUIDES[cid]; mine = c.get("crm") == cid
        outbound_ok = mine and last_ok is not None
        if demo: st, label = "needs_setup", "DEMO store: not connected"
        elif mine and (inbound_ok or outbound_ok): st, label = "connected_adf", "Connected via ADF"
        else: st, label = "needs_setup", "Needs setup"
        out.append({"id": cid, "name": g["name"], "status": st, "status_label": label, "selected": mine,
                    "paths": [{"kind": "adf_in", "label": "ADF/XML leads in (webhook / intake email)", "status": "connected_adf" if inbound_ok else "needs_setup"},
                              {"kind": "adf_out", "label": "ADF/XML to your CRM (approved leads, appointments)", "status": "connected_adf" if outbound_ok else ("needs_setup" if not mine or c.get("mode") == "off" else "configured_not_used")},
                              {"kind": "csv", "label": "CSV lead export import", "status": "connected_adf" if f["csv_total"] else "needs_setup"},
                              {"kind": "api", "label": "Direct API", "status": "not_applicable" if cid == "generic" else "awaiting_vendor_approval"}],
                    "steps": g["steps"], "api_note": g["api"], "partner_claim": "Dealer Bot is not a partner of, certified by, or endorsed by " + ("any CRM vendor." if cid == "generic" else g["name"] + ".")})
    return out, f

def inbound_info(t, base_url):
    b = f"{base_url}/api/v2/intake/{t['key']}"
    dom = intake_email_domain()
    return {"adf_url": b + "/adf", "json_url": b + "/json", "email_post_url": b + "/email",
            "auth": "Send the store's lead secret in the X-Lead-Secret header, or append ?secret=<lead secret> if the sender cannot set headers. Rotate it in Setup.",
            "email_address": f"{t['key']}@{dom}" if dom else None, "email_format": "<store intake key>@<intake domain>  (this store: " + t["key"] + "@<intake domain>)",
            "email_status": "on" if dom else "off",
            "email_note": ("Forward lead emails (ADF attachments or lead-notification emails) to this address." if dom else
                           "Intake email addresses turn on when an inbound mailbox and domain are configured (DEALERBOT_INTAKE_EMAIL_DOMAIN plus the catch-all mail poller). Until then use the ADF webhook URL, or POST raw emails to the email URL."),
            "content_types": {"adf": "application/xml or text/xml (ADF 1.0)", "json": "application/json", "email": "message/rfc822"},
            "csv": "Upload a CRM lead export (CSV) in GM setup → Leads. Duplicates are skipped."}

# ------------------------------------------------------------------ outbound: pushable items, payloads, push
def _lead_obj(r):
    from .. import db
    return {"id": r["id"], "first": r["first"], "last": r["last"], "email": r["email"], "phone": r["phone"], "vehicle": db.jl(r["vehicle"], {}),
            "comments": r["comments"], "source": r["source"], "created_at": r["created_at"]}

def pushable(tid, limit=50):
    """Approved leads (a manager approved a reply) and confirmed appointments. Test leads excluded."""
    from .. import db
    pushed = {(p.get("kind"), p.get("id")) for p in push_log(tid, 500) if p.get("ok")}
    items = []
    for r in db.all_("SELECT * FROM leads WHERE tenant_id=? AND is_test=0 AND first_approved_at IS NOT NULL ORDER BY first_approved_at DESC LIMIT ?", (tid, limit)):
        items.append({"kind": "lead", "id": r["id"], "title": f"{r['first']} {r['last']}".strip() or r["email"] or r["id"], "approved_at": datetime.datetime.fromtimestamp(r["first_approved_at"]).astimezone().isoformat(timespec="seconds"), "pushed": ("lead", r["id"]) in pushed})
    for a in db.all_("SELECT a.*, l.first, l.last FROM appointments a JOIN leads l ON l.id=a.lead_id WHERE a.tenant_id=? AND l.tenant_id=? AND l.is_test=0 AND a.status='confirmed' ORDER BY a.start_ts DESC LIMIT ?", (tid, tid, limit)):
        items.append({"kind": "appointment", "id": a["id"], "title": f"Appointment: {a['first']} {a['last']}".strip(), "start": datetime.datetime.fromtimestamp(a["start_ts"]).astimezone().isoformat(timespec="seconds"), "pushed": ("appointment", a["id"]) in pushed})
    return items

def payload(tid, kind, item_id):
    from .. import db, service
    t = service.tenant_row(tid)
    if kind == "lead":
        r = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (item_id, tid))
        if not r: raise CrmErr(404, "lead not found")
        if r["is_test"]: raise CrmErr(409, "Test leads are never sent to a CRM")
        if not r["first_approved_at"]: raise CrmErr(409, "Only leads a manager has approved can be sent to the CRM")
        ap = db.one("SELECT u.name FROM drafts d LEFT JOIN users u ON u.id=d.approved_by WHERE d.lead_id=? AND d.tenant_id=? AND d.approved_at IS NOT NULL ORDER BY d.approved_at LIMIT 1", (item_id, tid))
        return ADF.build(_lead_obj(r), t["name"], "lead", approved_by=(ap["name"] if ap else None), approved_at=r["first_approved_at"])
    if kind == "appointment":
        a = db.one("SELECT * FROM appointments WHERE id=? AND tenant_id=?", (item_id, tid))
        if not a: raise CrmErr(404, "appointment not found")
        if a["status"] != "confirmed": raise CrmErr(409, "Only confirmed appointments can be sent to the CRM")
        r = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (a["lead_id"], tid))
        if not r or r["is_test"]: raise CrmErr(409, "Test leads are never sent to a CRM")
        u = db.one("SELECT name FROM users WHERE id=?", (a["created_by"],))
        return ADF.build(_lead_obj(r), t["name"], "appointment", appointment=dict(a), approved_by=(u["name"] if u else None), approved_at=a["created_at"])
    raise CrmErr(400, "kind must be lead or appointment")

def _netguard_post(url, body, headers, timeout=20):
    """HTTPS POST to a public host only (IP pinned after validation, no redirects followed). Returns (status, short_body)."""
    from .. import netguard
    p, host, port, ips = netguard.validate_url(url)
    if p.scheme != "https": raise CrmErr(400, "webhook must be https")
    conn = netguard._PinnedHTTPS(host, ips[0], port, timeout)
    try:
        conn.request("POST", (p.path or "/") + ("?" + p.query if p.query else ""), body=body, headers={"Host": p.netloc, "User-Agent": "DealerBot-CRM-Push/1.0", **headers})
        r = conn.getresponse(); txt = r.read(2048)
        return r.status, txt.decode("utf-8", "replace")[:200]
    finally:
        conn.close()

POSTER = _netguard_post      # tests replace this with a local poster

def push(ctx, kind, item_id, audit, xml=None):
    """xml: a prebuilt ADF payload (used for scheduled appointments / follow-ups, kind 'schedule')."""
    cfg = get_cfg(ctx.tid); mode = cfg.get("mode") or "off"
    if xml is None: xml = payload(ctx.tid, kind, item_id)
    rec = {"at": now_iso(), "kind": kind, "id": item_id, "mode": mode, "by": ctx.actor, "ok": False, "bytes": len(xml.encode())}
    if mode == "off":
        raise CrmErr(409, "CRM delivery is off. Choose webhook (works now) or email (OFF until an email provider is configured) in Connect → CRM & leads.")
    if mode == "email":
        rec.update(result="email_off", note="Email delivery is OFF: no email provider is configured. The ADF/XML was built and can be downloaded; nothing was sent.")
        if email_provider_configured():
            rec.update(result="email_not_enabled", note="An email provider exists, but CRM email delivery is not enabled in this build. Nothing was sent.")
    else:
        hdrs = {"Content-Type": "application/xml; charset=utf-8", "X-DealerBot-Event": "approved_" + kind, "X-DealerBot-Id": hashlib.sha1(f"{ctx.tid}|{kind}|{item_id}".encode()).hexdigest()[:16]}
        if cfg.get("auth_header_name"):
            from ..dbx import connectors as _C
            sec = _C.crm_webhook_secret(ctx.tid)
            if sec and sec.get("value"): hdrs[cfg["auth_header_name"]] = sec["value"]
        try:
            st, _txt = POSTER(cfg["webhook_url"], xml.encode("utf-8"), hdrs)
            rec.update(result=f"http_{st}", ok=200 <= st < 300, note=("Accepted by your CRM webhook." if 200 <= st < 300 else f"Your CRM webhook answered HTTP {st}."))
        except CrmErr: raise
        except Exception as e:
            rec.update(result="error", note="Could not reach the webhook: " + type(e).__name__)
        finally:
            hdrs.clear()
    with lock(): append_jsonl(os.path.join(_dir(ctx.tid), "crm_push.jsonl"), rec)
    audit("crm.push", kind, {"id": item_id, "mode": mode, "result": rec.get("result")})
    return rec

# ------------------------------------------------------------------ intake email routing (catch-all mailbox)
KEY_IN_ADDR = re.compile(r"(?:^|[<\s,;:\"'])(k[0-9a-f]{16})@([A-Za-z0-9.-]+)", re.I)
def route_inbound_email(raw):
    """Route one raw email from a catch-all intake mailbox to the store whose key is in To/Cc/Delivered-To/X-Original-To."""
    import email
    from .. import service, api2
    msg = email.message_from_bytes(raw if isinstance(raw, bytes) else raw.encode())
    dom = intake_email_domain()
    hdr = " ".join(str(msg.get_all(h, []) and " ".join(msg.get_all(h)) or "") for h in ("Delivered-To", "X-Original-To", "To", "Cc"))
    for m in KEY_IN_ADDR.finditer(hdr):
        key, d = m.group(1).lower(), m.group(2).lower()
        if dom and d != dom: continue
        t = service.tenant_by_key(key)
        if t:
            code, out = api2.process_inbound_email(t, raw, None)
            return {"tenant": t["id"], **out}
    return {"ok": False, "result": "unrouted", "reason": "no store intake address found in the recipients"}
