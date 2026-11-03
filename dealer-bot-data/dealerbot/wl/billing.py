"""Subscription billing via Stripe Checkout + Billing (customer portal). OFF unless STRIPE_SECRET_KEY and STRIPE_PRICE_ID are set.
With no keys: 'Billing not configured – test mode'; no network call is made and nothing is ever charged.
The plan price is NOT a fact in code: it comes from the Stripe Price (when configured) or a clearly labeled placeholder."""
import os, json, time, hmac, hashlib, urllib.request, urllib.parse
from . import store

API = "https://api.stripe.com/v1/"

def cfg():
    return {"secret": (os.environ.get("STRIPE_SECRET_KEY") or "").strip(), "price": (os.environ.get("STRIPE_PRICE_ID") or "").strip(),
            "webhook": (os.environ.get("STRIPE_WEBHOOK_SECRET") or "").strip()}

def configured():
    c = cfg()
    return bool(c["secret"] and c["price"])

def test_mode():
    return not configured() or cfg()["secret"].startswith("sk_test_")

def plan():
    return {"id": "store", "name": os.environ.get("DEALERBOT_PLAN_NAME") or "Dealer Bot store plan",
            "price_label": os.environ.get("DEALERBOT_PLAN_PRICE_LABEL") or "PLACEHOLDER – price not set. It will come from the Stripe Price (STRIPE_PRICE_ID) once billing is configured.",
            "price_tag": "USER INPUT" if os.environ.get("DEALERBOT_PLAN_PRICE_LABEL") else "PLACEHOLDER",
            "includes": ["White-label store page", "Connect-your-tools vault", "Bot workers in safe mode (drafts only)", "Approval inbox + action log"]}

def store_enabled(tid):
    """Per-store pricing hook: billing applies to a store only when its tenant record says so (pilot stores: inactive)."""
    t = store.tenant(tid) or {}
    return bool((t.get("billing") or {}).get("enabled", not t.get("pilot") and not t.get("demo")))

def status(tid):
    b = store.read(tid, "billing.json", {}) or {}
    t = store.tenant(tid) or {}
    if not store_enabled(tid):
        return {"configured": configured(), "store_billing": "inactive", "mode": "off",
                "message": "Billing inactive for this store (" + ("pilot" if t.get("pilot") else "demo") + "). Nothing is charged.",
                "plan": plan(), "subscription": {"status": "none"}}
    on = configured()
    return {"configured": on, "store_billing": "enabled", "mode": ("test" if test_mode() else "live") if on else "off",
            "message": None if on else "Billing not configured – test mode. Nothing is charged.",
            "plan": plan(), "subscription": {"status": b.get("status") or "none", "updated_at": b.get("updated_at"),
                                             "has_customer": bool(b.get("customer")), "source": "Stripe webhook" if b.get("status") else None}}

class BErr(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def _stripe(method, path, form=None, opener=None):
    c = cfg()
    if not configured():
        raise BErr(409, "Billing not configured – test mode")       # never reaches the network without keys
    data = urllib.parse.urlencode(form or {}).encode() if form is not None else None
    rq = urllib.request.Request(API + path, data=data, method=method, headers={"Authorization": "Bearer " + c["secret"], "Content-Type": "application/x-www-form-urlencoded"})
    with (opener or urllib.request.urlopen)(rq, timeout=20) as r:
        return json.loads(r.read().decode())

def checkout(tid, base_url, opener=None):
    if not store_enabled(tid):
        raise BErr(409, "Billing inactive for this store. Nothing is charged.")
    if not configured():
        raise BErr(409, "Billing not configured – test mode. Nothing is charged.")
    b = store.read(tid, "billing.json", {}) or {}
    form = {"mode": "subscription", "line_items[0][price]": cfg()["price"], "line_items[0][quantity]": "1",
            "client_reference_id": tid, "metadata[tenant]": tid, "subscription_data[metadata][tenant]": tid,
            "success_url": f"{base_url}/s/{tid}/#billing?checkout=done", "cancel_url": f"{base_url}/s/{tid}/#billing?checkout=cancelled"}
    if b.get("customer"): form["customer"] = b["customer"]
    s = _stripe("POST", "checkout/sessions", form, opener)
    return {"url": s.get("url")}

def portal(tid, base_url, opener=None):
    b = store.read(tid, "billing.json", {}) or {}
    if not configured(): raise BErr(409, "Billing not configured – test mode.")
    if not b.get("customer"): raise BErr(409, "No subscription yet.")
    s = _stripe("POST", "billing_portal/sessions", {"customer": b["customer"], "return_url": f"{base_url}/s/{tid}/#billing"}, opener)
    return {"url": s.get("url")}

def verify_signature(payload, header, secret, tolerance=300, now=None):
    if not secret or not header: return False
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    sigs = [p.split("=", 1)[1] for p in header.split(",") if p.startswith("v1=")]
    try: ts = int(parts.get("t", ""))
    except ValueError: return False
    if abs((now or time.time()) - ts) > tolerance: return False
    exp = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(exp, s) for s in sigs)

def webhook(payload, header):
    """Stripe -> us. Tenant comes from metadata we set on the session/subscription; the signature proves Stripe sent it."""
    if not cfg()["webhook"]:
        raise BErr(409, "Billing not configured – test mode")
    if not verify_signature(payload, header, cfg()["webhook"]):
        raise BErr(400, "bad signature")
    ev = json.loads(payload.decode())
    obj = (ev.get("data") or {}).get("object") or {}
    tid = (obj.get("metadata") or {}).get("tenant") or obj.get("client_reference_id")
    if not store.exists(tid or ""):
        return {"ignored": True}
    with store.lock(tid):
        b = store.read(tid, "billing.json", {}) or {}
        t = ev.get("type")
        if t == "checkout.session.completed":
            b.update(customer=obj.get("customer"), subscription=obj.get("subscription"), status="active")
        elif t in ("customer.subscription.updated", "customer.subscription.created", "customer.subscription.deleted"):
            b.update(customer=obj.get("customer") or b.get("customer"), subscription=obj.get("id"), status=obj.get("status") or ("canceled" if t.endswith("deleted") else None))
        else:
            return {"ignored": True}
        b["updated_at"] = store.now_iso(); b["last_event"] = t
        store.write(tid, "billing.json", b)
    return {"ok": True}
