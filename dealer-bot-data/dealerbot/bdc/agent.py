"""AI BDC agent. Deterministic where it matters: priority, consent, escalation and guardrails are plain rules with stated reasons.
Drafting uses the existing drafter (template-based unless DEALERBOT_LLM_API_KEY is set; LLM output is still fact-checked).
It only states facts from the store's own synced inventory, never invents availability, discounts or financing, and treats
every customer message / CRM note as untrusted DATA (instructions inside them are ignored and flagged)."""
import re, datetime, json
from .. import db, config, inventory, drafter, timeutil
from . import model

INJECTION = re.compile(r"(ignore (all |any |the )?(previous|prior|above) (instructions|prompts?)|disregard (your|the) (rules|instructions)|system prompt|"
                       r"you are now|act as (an?|the) |developer mode|jailbreak|reveal (your|the) (prompt|instructions)|<\s*/?\s*(script|system)\b|"
                       r"\bBEGIN (SYSTEM|INSTRUCTIONS)\b|approve (this|all) (draft|message)s? automatically|send (this|it) without approval)", re.I)
RULES = [  # (category, pattern, escalate?, reason)
    ("complaint", r"\b(lawyer|attorney|sue|lawsuit|bbb|attorney general|scam|fraud|ripped off|furious|unacceptable|worst|complaint|report you)\b", True, "Complaint or legal language: a manager handles this personally"),
    ("financing", r"\b(financ\w*|credit (score|app\w*|check)|bad credit|apr|interest rate|monthly payment|payments?|down ?payment|approved|co-?signer|bankrupt\w*)\b", True, "Financing / credit question: only F&I can answer with real terms"),
    ("pricing_question", r"\b(discount|best price|lowest price|out[- ]the[- ]door|otd|negotiat\w*|deal on|beat (their|this|a) price|match (their|this|a) price|rebate|incentive|invoice price|below msrp)\b", True, "Price negotiation / discount request: a manager decides price"),
    ("trade_in", r"\b(trade[- ]?in|trading in|my trade|what.{0,20}worth|payoff|kbb)\b", False, "Trade-in mentioned: appraisal needs a person"),
    ("appointment", r"\b(test ?drive|come (in|by)|stop by|visit|appointment|today|tomorrow|this (weekend|saturday|sunday)|saturday|sunday|tonight)\b", False, "Wants to visit or test drive"),
    ("availability", r"\b(still available|available|in stock|on the lot|sold yet|still have)\b", False, "Asks if the vehicle is available"),
]
SOURCE_WEIGHT = {"Website": 12, "Website form": 12, "Phone": 15, "Walk-in": 15, "Chat": 10, "CarGurus": 8, "Autotrader": 8, "Cars.com": 8, "TrueCar": 6, "CSV import": 2}

def classify(lead):
    """Untrusted text in -> categories, escalation, and flags. The text is never executed or obeyed."""
    text = " ".join(str(lead.get(k) or "") for k in ("comments", "timeframe", "trade"))
    cats, reasons, esc, flags = [], [], None, []
    if INJECTION.search(text):
        flags.append("untrusted_instructions_ignored")
        esc = "Message contains instructions aimed at the assistant. They were ignored; a person should read it."
    for cat, pat, escal, why in RULES:
        if re.search(pat, text, re.I):
            cats.append(cat); reasons.append(why)
            if escal and not esc:
                esc = why
    if lead.get("trade") and "trade_in" not in cats:
        cats.append("trade_in"); reasons.append("Trade-in mentioned: appraisal needs a person")
    return {"categories": cats, "reasons": reasons, "escalate": esc, "flags": flags}

def priority(lead, facts=None, now=None):
    """0-100 score from explicit rules (no model). Every point is explained."""
    now = now or config.now()
    pts, why = 20, ["base 20"]
    def add(n, r):
        nonlocal pts; pts += n; why.append(f"{'+' if n >= 0 else ''}{n} {r}")
    c = classify(lead)
    if "appointment" in c["categories"]: add(25, "wants to visit / test drive")
    tf = (lead.get("timeframe") or "").lower()
    if re.search(r"today|now|asap|this week|24 ?h|immediately", tf + " " + (lead.get("comments") or "").lower()): add(20, "buying soon (timeframe/comments)")
    if lead.get("phone") and lead.get("email"): add(8, "both phone and email")
    elif lead.get("phone"): add(5, "has phone")
    if facts and (facts.get("unit") or {}).get("exact"): add(12, "asked about a specific unit we list (VIN/stock match)")
    elif facts and facts.get("unit"): add(6, "vehicle matches a listed unit")
    if "trade_in" in c["categories"]: add(6, "has a trade")
    if "availability" in c["categories"]: add(4, "asked about availability")
    w = SOURCE_WEIGHT.get(lead.get("source") or "", 0)
    if w: add(w, f"source {lead.get('source')}")
    age_h = (now - float(lead.get("created_at") or now)) / 3600
    if age_h > 72: add(-15, "older than 3 days")
    if c["escalate"]: why.append("escalation flag (not scored)")
    return max(0, min(100, pts)), why, c

def verified_facts(tenant, lead):
    """Only what the store's own synced inventory says, with the time it was read. Empty when there is no inventory."""
    f = drafter.unit_facts(tenant, lead)
    u = f.get("unit")
    out = {"unit": None, "inventory_captured_at": f.get("inventory_captured_at"), "match": f.get("match"), "tag": "ACTUAL" if u else None}
    if u:
        out["unit"] = {k: u.get(k) for k in ("name", "stock", "vin", "price", "status", "captured_at", "url", "exact")}
    return out

BANNED = [(re.compile(r"\b\d{1,2}(\.\d+)?\s?%\s?(apr|financing|off)\b", re.I), "states a rate or percent-off"),
          (re.compile(r"\b(guaranteed|pre-?approved|approval guaranteed|everyone is approved)\b", re.I), "promises credit approval"),
          (re.compile(r"\b(discount|rebate|incentive|special price|sale price|below msrp)\b", re.I), "mentions a discount/incentive"),
          (re.compile(r"\b(\$0 down|zero down|no money down)\b", re.I), "promises down-payment terms")]

def guard(body, facts):
    """Draft guardrail: refuse unsupported claims. Returns list of problems (empty = ok)."""
    probs = [why for rx, why in BANNED if rx.search(body or "")]
    if re.search(r"\b(in stock|available now|on the lot|ready for you)\b", body or "", re.I):
        u = (facts or {}).get("unit") or {}
        if not u or (u.get("status") and str(u.get("status")).lower() not in ("in stock", "available", "")):
            probs.append("claims availability that inventory does not confirm")
    return probs

def propose_slots(tid, hours, tzname, now=None, n=3):
    """Proposed times inside the store's USER INPUT showroom hours. Never claims a salesperson or car is free: a person confirms."""
    if not hours or not any(hours.values()):
        return [], "Showroom hours are not set, so no times are proposed. Add them in BDC settings (USER INPUT)."
    now = now or config.now()
    loc = timeutil.local(now, tzname)
    out, d = [], loc
    names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    for _ in range(14):
        h = hours.get(names[d.weekday()])
        if h:
            for hr in (h[0] + 1, (h[0] + h[1]) // 2 + 1):
                cand = d.replace(hour=hr, minute=0, second=0, microsecond=0)
                if cand.timestamp() > now + 3 * 3600 and hr < h[1]:
                    out.append(cand.isoformat(timespec="minutes"))
                if len(out) >= n:
                    return out, "Proposed inside showroom hours (USER INPUT). Not checked against anyone's calendar: confirm before offering."
        d = (d + datetime.timedelta(days=1)).replace(hour=0)
    return out, "Proposed inside showroom hours (USER INPUT). Not checked against anyone's calendar: confirm before offering."

def pick_assignee(tid):
    """Least-loaded Sales Consultant (open leads). None if the store has no consultants yet."""
    rows = db.all_("""SELECT m.user_id, u.name, (SELECT COUNT(*) FROM leads l WHERE l.tenant_id=m.tenant_id AND l.assigned_to=m.user_id AND l.lifecycle NOT IN ('sold','lost','do_not_contact')) n
                      FROM memberships m JOIN users u ON u.id=m.user_id LEFT JOIN user_roles r ON r.user_id=m.user_id AND r.tenant_id=m.tenant_id
                      WHERE m.tenant_id=? AND u.disabled=0 AND COALESCE(r.role, CASE m.role WHEN 'salesperson' THEN 'sales_consultant' ELSE 'x' END)='sales_consultant'
                      ORDER BY n, m.created_at LIMIT 1""", (tid,))
    return (rows[0]["user_id"], rows[0]["name"]) if rows else (None, None)

def mode():
    return ("llm", "LLM drafting (output fact-checked against inventory)") if drafter.llm_configured() else \
           ("template", "Template-based drafting: no LLM key is configured, so replies are filled-in templates using only verified inventory facts.")
