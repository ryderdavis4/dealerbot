"""'Connect your tools': VinSolutions, vAuto, DMS. Honest statuses only:
  not_connected    - nothing saved
  saved_verifying  - credentials saved (encrypted with this tenant's own key); verification pending. No login attempted.
  connected        - ONLY after a person on the Dealer Bot team has verified access with the dealer (no code path sets it today)
  needs_attention  - saved credentials are incomplete or could not be decrypted; re-enter them
Dealer Bot is NOT a partner of, certified by, or endorsed by Cox Automotive, VinSolutions, vAuto, CDK Global, Reynolds and
Reynolds, Dealertrack or Tekion, and has no official integration with any of them. Saving or testing credentials never logs in
anywhere: no live system is touched until (1) a live adapter exists, (2) the dealer's signed authorization is on file and
(3) Ryder Davis approves turning it on."""
import re, hashlib
from . import store, crypto, twofa

NOT_PARTNER = ("Dealer Bot is not a partner of, certified by, or endorsed by this vendor, and this is not an official integration. "
               "Saving or testing credentials does not log in anywhere.")
COMMON_TIPS = ["Create a dedicated user for Dealer Bot (for example 'dealerbot@yourstore') instead of sharing a person's login, so you can see and revoke its access on its own.",
               "Give that user the least access that covers the jobs below. Nothing more.",
               "Two-factor sign-in: if the account uses a code by text or an authenticator app, leave it on. Tell us who receives the code; Dealer Bot will never turn 2FA off.",
               "You can remove these credentials at any time from this page."]
TOOLS = {
    "vinsolutions": {"name": "VinSolutions", "kind": "CRM", "used_for": ["Leads: follow-up drafts"],
        "access": "A VinSolutions user that can view leads and add notes / tasks for your store (a BDC or sales-rep level role is usually enough). No admin rights, no desking.",
        "bot_will": ["Read new and open leads", "Draft follow-up emails and texts for a manager to approve", "After approval (once live automation is enabled), log the approved follow-up on the lead"],
        "fields": [("username", "Login username", False), ("password", "Login password", True), ("dealer_id", "Dealer ID (optional)", False)]},
    "vauto": {"name": "vAuto", "kind": "Inventory, pricing, appraisal", "used_for": ["Dealer trades", "Pricing", "Used-car ordering / appraisal"],
        "access": "A vAuto user that can view inventory, pricing and appraisals for your rooftop. Price-change rights only if you want approved price changes applied later.",
        "bot_will": ["Read inventory, days in stock and appraisals", "Draft price reviews, dealer-trade requests and appraisal / acquisition worksheets", "Never change a price or buy a car without a manager's approval"],
        "fields": [("username", "Login username", False), ("password", "Login password", True), ("store_id", "Rooftop / store ID (optional)", False)]},
    "dms": {"name": "DMS", "kind": "Dealer management system", "used_for": ["Paperwork email", "Deal jackets"],
        "providers": {"cdk": "CDK Global", "reynolds": "Reynolds and Reynolds", "dealertrack": "Dealertrack DMS", "tekion": "Tekion", "other": "Other"},
        "access": "A read-only DMS user that can open deals and print / export deal documents. No posting, accounting or F&I contract rights.",
        "bot_will": ["Read deal status and which documents are missing", "Draft paperwork emails to the business office or the customer", "Never post, fund or change a deal"],
        "fields": [("username", "Login username", False), ("password", "Login password", True), ("dealer_id", "Dealer / logon ID (optional)", False)]},
}
# Copy from the Dealer Bot Dealership Onboarding Guide (draft, Nov 2026).
GUIDE = {
    "vinsolutions": {"who": "BDC Manager or Internet Sales Manager, with the GM approving; your VinSolutions admin creates any user.",
        "steps": ["Decide the access method: a dedicated dealer-authorized user account for Dealer Bot, or API / data-export access your store requests from VinSolutions. Confirm with your vendor rep which options your contract allows.",
                  "If using a dedicated user: have your VinSolutions administrator create a separate user (do not share a person's own login). Least access needed: read leads and customer activity; no delete or mass-change rights. Exact role and permission names: confirm with your vendor rep.",
                  "Enter the login below. It is stored encrypted; Dealer Bot staff do not need to see the password.",
                  "Run a test: Dealer Bot drafts replies to a few recent leads into the approval inbox. Nothing is sent.",
                  "Text and email sending stay OFF until your store turns them on."],
        "needs": "Lead records (source, vehicle of interest, contact info, timestamps), lead status / activity history, assigned salesperson, and your store's reply guidelines."},
    "vauto": {"who": "Used Car Manager or Inventory Manager, with the GM approving; the store's vAuto admin creates any user.",
        "steps": ["Decide the access method: a dedicated dealer-authorized user, or vendor-provided data access / export requested by your store. Confirm with your vendor rep.",
                  "Create the user with the least access needed: view inventory, pricing and appraisals. Dealer Bot does not need rights to change prices during the pilot; it drafts price changes for a manager to apply or approve. Exact permission names: confirm with your vendor rep.",
                  "Enter the login below (stored encrypted).",
                  "Run a test: Dealer Bot drafts a small set of appraisal notes, price-change suggestions and used-car order ideas into the approval inbox, each labeled Actual, Demo or Estimated."],
        "needs": "Current inventory list (VIN, stock number, year / make / model / trim, mileage, days in stock, price, cost if you choose to share), appraisal records, and any pricing rules your managers use."},
    "dms": {"who": "Controller or Office Manager together with store IT and the DMS vendor rep; GM approves. DMS access is usually the most tightly controlled, so start this request early.",
        "steps": ["Ask your DMS vendor rep what third-party access your store's contract permits (a dedicated user, an approved data-access program, or scheduled reports / exports) and what the store must sign or request. Do not assume.",
                  "Limit access to what is needed: deal status, deal documents / paperwork checklists and vehicle inventory records. Avoid payroll, accounting ledgers, or parts / service unless your store chooses to add them later.",
                  "Enter any credentials below (stored encrypted), or set up the export the vendor approves.",
                  "Run a test: Dealer Bot drafts paperwork-reminder emails and deal-status summaries into the approval inbox. Nothing is sent."],
        "needs": "Deal records (status, stage, deal number, vehicle, required documents outstanding), contact info for paperwork follow-up, and inventory / stock records.",
        "provider_notes": {"cdk": "Ask your CDK rep what third-party access options your store has and how to request them. Your store's IT or office manager typically coordinates.",
                           "reynolds": "Third-party access may be restricted or require a specific vendor process. Ask your Reynolds rep what is permitted under your contract before creating any user or export.",
                           "dealertrack": "Ask your Dealertrack rep what user or data-access options are available to your store and how to request them.",
                           "tekion": "Ask your Tekion rep what dealer-authorized access is permitted and follow their process.",
                           "other": "Same approach: ask your vendor rep what dealer-authorized access is permitted and follow their process."}},
}
ORDER = ["vinsolutions", "vauto", "dms"]
STATUS_TEXT = {"not_connected": "Not connected", "saved_verifying": "Saved – verification pending",
               "connected": "Connected", "needs_attention": "Needs attention"}
AUTH_TEXT_V1 = ("On behalf of the dealership named above, I authorize Dealer Bot to use the accounts I connect on this page to act for the "
                "dealership: to read leads, inventory, pricing, appraisals and deal status, and to prepare drafts. I confirm I have authority "
                "to grant this access. I understand that Dealer Bot works in Draft & Approval mode: every message, price change, trade, "
                "purchase or email is a draft that a named manager must approve, nothing is sent or changed without that approval, Dealer Bot "
                "does not log in to any account until the connection has been verified with the dealership, and I can remove access at any time.")
AUTH_SHA = hashlib.sha256(AUTH_TEXT_V1.encode()).hexdigest()[:16]
SAFE = re.compile(r"^[\x20-\x7e]{1,300}$")

class CErr(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def _status(tid, cid, s):
    if not crypto.has(tid, cid):
        return "not_connected"
    st = s.get("status")
    return st if st in STATUS_TEXT else "needs_attention"

def catalog():
    return [{"id": cid, "name": t["name"], "kind": t["kind"], "used_for": t["used_for"], "access": t["access"], "bot_will": t["bot_will"],
             "tips": COMMON_TIPS, "providers": [{"id": k, "name": v} for k, v in (t.get("providers") or {}).items()] or None,
             "fields": [{"key": k, "label": l, "secret": sec} for k, l, sec in t["fields"]], "partner_claim": NOT_PARTNER,
             "who": GUIDE[cid]["who"], "steps": GUIDE[cid]["steps"], "needs": GUIDE[cid]["needs"], "provider_notes": GUIDE[cid].get("provider_notes"),
             "twofa_options": twofa.options(), "twofa_never": twofa.NEVER}
            for cid, t in ((c, TOOLS[c]) for c in ORDER)]

def overview(tid):
    st = store.read(tid, "connections.json", {}) or {}
    out = []
    for c in catalog():
        s = st.get(c["id"]) or {}
        status = _status(tid, c["id"], s)
        c.update(status=status, status_text=STATUS_TEXT[status],
                 provider=s.get("provider") if status != "not_connected" else None, provider_other=s.get("provider_other") if status != "not_connected" else None,
                 saved_at=s.get("saved_at") if status != "not_connected" else None, saved_fields=s.get("fields_present") if status != "not_connected" else [],
                 last_test=s.get("last_test") if status != "not_connected" else None, twofa=twofa.state(tid, c["id"]),
                 live_access="OFF: no live login is attempted. Needs a live adapter, the dealer's signed authorization and Ryder's approval.")
        out.append(c)
    return {"tools": out, "authorization": authorization(tid), "authorization_text": AUTH_TEXT_V1, "authorization_version": AUTH_SHA}

def save(tid, cid, body, actor):
    if cid not in TOOLS:
        raise CErr(404, "unknown tool")
    t = TOOLS[cid]
    fields = body.get("fields") or {}
    if not isinstance(fields, dict):
        raise CErr(400, "fields must be an object")
    clean = {}
    for k, label, secret in t["fields"]:
        v = fields.get(k)
        if v in (None, ""):
            if k in ("username", "password"):
                raise CErr(400, f"{label} is required")
            continue
        if not isinstance(v, str) or not SAFE.match(v):
            raise CErr(400, f"{label}: printable text up to 300 characters")
        clean[k] = v
    if set(fields) - {k for k, _, _ in t["fields"]}:
        raise CErr(400, "unknown fields")
    provider = other = None
    if t.get("providers"):
        provider = body.get("provider")
        if provider not in t["providers"]:
            raise CErr(400, "Pick your DMS: " + ", ".join(t["providers"].values()))
        if provider == "other":
            other = (body.get("provider_other") or "").strip()
            if not other or not SAFE.match(other) or len(other) > 60:
                raise CErr(400, "Type the name of your DMS")
    crypto.put(tid, cid, clean)
    with store.lock(tid):
        st = store.read(tid, "connections.json", {}) or {}
        st[cid] = {"status": "saved_verifying", "provider": provider, "provider_other": other, "saved_at": store.now_iso(),
                   "fields_present": sorted(clean), "saved_by": actor, "last_test": None}
        store.write(tid, "connections.json", st)
    return st[cid]

def test(tid, cid, actor):
    """Honest dry-run check. Confirms the credentials are stored, encrypted with this store's key, decrypt correctly and have the
    required fields. It does NOT log in to the vendor (no live adapter exists), so it can never report 'Connected'."""
    if cid not in TOOLS:
        raise CErr(404, "unknown tool")
    if not crypto.has(tid, cid):
        res = {"ok": False, "status": "not_connected", "message": "Nothing saved yet. Enter the login first."}
    else:
        try:
            f = crypto.open_(tid, cid)
            ok = bool(f and f.get("username") and f.get("password"))
        except Exception:
            ok = False
        if ok:
            res = {"ok": True, "status": "saved_verifying",
                   "message": "Dry-run check passed: the login is saved, encrypted with this store's own key, and complete. Dealer Bot did NOT sign in to "
                              f"{TOOLS[cid]['name']}. Verification pending: the Dealer Bot team confirms access with your store before anything is turned on."}
        else:
            res = {"ok": False, "status": "needs_attention", "message": "The saved login is incomplete or unreadable. Please enter it again."}
    res.update(at=store.now_iso(), by=actor, kind="dry-run (no login attempted)")
    with store.lock(tid):
        st = store.read(tid, "connections.json", {}) or {}
        if cid in st:
            st[cid]["last_test"] = res
            if res["status"] in ("saved_verifying", "needs_attention"): st[cid]["status"] = res["status"]
            store.write(tid, "connections.json", st)
    return res

def remove(tid, cid):
    if cid not in TOOLS:
        raise CErr(404, "unknown tool")
    crypto.delete(tid, cid)
    twofa.remove_all(tid, cid)         # removing a tool's login also removes its saved authenticator key and 2FA choice
    with store.lock(tid):
        st = store.read(tid, "connections.json", {}) or {}
        st.pop(cid, None)
        store.write(tid, "connections.json", st)

def authorization(tid):
    a = store.read(tid, "authorization.json", None)
    return a if a and a.get("text_version") == AUTH_SHA else None

def sign(tid, body, actor, ip_hash):
    name = (body.get("signer_name") or "").strip(); title = (body.get("signer_title") or "").strip(); sig = (body.get("signature") or "").strip()
    for v, lab in ((name, "Your name"), (title, "Your title"), (sig, "Typed signature")):
        if not v or not SAFE.match(v) or len(v) > 80:
            raise CErr(400, f"{lab} is required")
    if sig.lower() != name.lower():
        raise CErr(400, "Type your full name exactly as the signature.")
    if body.get("accept_access") is not True or body.get("accept_approval_mode") is not True:
        raise CErr(400, "Tick both boxes to sign.")
    a = {"signer_name": name, "signer_title": title, "signature": sig, "signed_at": store.now_iso(), "text_version": AUTH_SHA,
         "text": AUTH_TEXT_V1, "accept_access": True, "accept_approval_mode": True, "via": actor, "ip_hash": ip_hash}
    store.write(tid, "authorization.json", a)
    return a

def status(tid, cid):
    return next(x["status"] for x in overview(tid)["tools"] if x["id"] == cid)
