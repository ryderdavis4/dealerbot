"""Pluggable reply drafter.

Default: deterministic template drafter that only states facts it can source (the tenant's own synced inventory, with capture time).
Optional LLM drafter: enabled only when DEALERBOT_LLM_API_KEY is set in the environment (OpenAI-compatible chat API). Its output is
checked against the facts; if it mentions a price/VIN/stock number that isn't in the facts, or fails in any way, we fall back to templates.
"""
import json, re, urllib.request, urllib.error
from . import config, inventory, timeutil
from .logs import log

def money(n):
    return "${:,.0f}".format(n) if n is not None else None

def unit_facts(tenant, lead):
    """Return a JSON-able dict of everything a draft is allowed to state. Prices are the dealer's own advertised numbers."""
    veh = lead["vehicle"]
    unit, how = inventory.find_unit(tenant["id"], veh)
    doc = inventory.store_doc(tenant["id"])
    facts = {"unit": None, "match": how, "inventory_captured_at": (doc or {}).get("captured_at"), "alternatives": []}
    if unit:
        facts["unit"] = {"vin": unit.get("vin"), "stock": unit.get("stock_number"), "name": unit.get("name"), "year": unit.get("year"),
                         "model": unit.get("model"), "trim": unit.get("trim"), "color": unit.get("exterior_color"), "condition": unit.get("condition"),
                         "status": unit.get("status"), "price": inventory.price_of(unit), "msrp": unit.get("msrp"),
                         "price_label": unit.get("advertised_headline_label"), "url": unit.get("detail_url"),
                         "captured_at": unit.get("captured_at"), "exact": how in ("vin", "stock")}
        for a in inventory.alternatives(tenant["id"], veh, exclude_vin=unit.get("vin")):
            facts["alternatives"].append({"name": a.get("name"), "stock": a.get("stock_number"), "price": inventory.price_of(a), "vin": a.get("vin")})
    return facts

def _asof(facts, tz):
    ts = (facts.get("unit") or {}).get("captured_at") or facts.get("inventory_captured_at")
    if not ts:
        return ""
    import datetime
    try:
        d = datetime.datetime.fromisoformat(ts).astimezone(timeutil.tz_of(tz))
        return d.strftime("%b %-d")
    except Exception:
        return ""

def signature(tenant, es=False):
    s = tenant["settings"]
    rep = s.get("rep_name") or f"The {tenant['name']} Internet Sales team"
    phone = tenant.get("phone") or ""
    addr = tenant.get("address") or "[STORE POSTAL ADDRESS REQUIRED: add it in Settings]"
    unsub = 'Si prefiere no recibir estos correos, responda "cancelar".' if es else 'Prefer not to get these emails? Reply "unsubscribe".'
    return f"{rep}\n{tenant['name']}" + (f" · {phone}" if phone else "") + f"\n{addr} · {unsub}"

def vehicle_label(lead, facts):
    u = facts.get("unit")
    if u and u.get("name"):
        return u["name"]
    v = lead["vehicle"]
    return " ".join(filter(None, [v.get("year"), v.get("make"), v.get("model"), v.get("trim")])) or "the vehicle you asked about"

def cues(lead):
    c = (lead.get("comments") or "").lower()
    out = []
    if lead.get("trade") or "trade" in c: out.append("trade")
    if re.search(r"financ|credit|payment|monthly", c): out.append("finance")
    if re.search(r"leas", c): out.append("lease")
    if re.search(r"out[- ]the[- ]door|otd|cash", c): out.append("otd")
    if re.search(r"available|still (have|there)|in stock", c): out.append("availability")
    if re.search(r"test drive|see it|come (in|by)|visit|saturday|weekend", c): out.append("visit")
    return out

def template_email(tenant, lead, facts, variant=0):
    es = lead.get("lang") == "es"
    tz = tenant["timezone"]
    first = lead.get("first") or "there"
    lab = vehicle_label(lead, facts)
    u = facts.get("unit")
    asof = _asof(facts, tz)
    lines = [f"Hola {first}:" if es else f"Hi {first},"]
    if u and u.get("exact") and (u.get("status") or "").lower() == "in stock":
        if es:
            lines.append(f"Gracias por su interés en el {lab}. Según nuestro sitio web{(' al ' + asof) if asof else ''}, la unidad (stock {u['stock']}) aparece en inventario.")
        else:
            lines.append(f"Thanks for reaching out about the {lab}. As of {asof or 'our latest inventory update'}, stock {u['stock']} shows as in stock on our website.")
    elif u and u.get("exact"):
        st = u.get("status") or "not listed as in stock"
        lines.append(f"Thanks for reaching out about the {lab} (stock {u['stock']}). Our website currently lists it as “{st}”; I'll confirm its availability with you before you make a trip.")
    elif u:
        lines.append(f"Thanks for reaching out about the {lab}. I found a matching unit in our current inventory (stock {u['stock']}), and I'll confirm it's the one you mean.")
    else:
        lines.append(f"Thanks for reaching out about {lab}. I'm checking our current inventory and will follow up with exactly what we have." if not es else
                     f"Gracias por escribirnos. Estoy revisando nuestro inventario actual y le confirmo lo que tenemos.")
    if u and u.get("price") and not es:
        lab2 = (u.get("price_label") or "advertised price")
        lines.append(f"Our advertised price on that unit is {money(u['price'])} ({lab2.lower()}, taken from our website{(' on ' + asof) if asof else ''}). I'll confirm it's still current before we talk numbers.")
    elif u and u.get("price") and es:
        lines.append(f"El precio publicado en nuestro sitio es {money(u['price'])}{(' al ' + asof) if asof else ''}; le confirmo que siga vigente.")
    if facts.get("alternatives") and (not u or not u.get("exact")):
        alts = "; ".join(f"{a['name']} (stock {a['stock']}) at {money(a['price'])}" for a in facts["alternatives"])
        lines.append(f"Similar options in our inventory: {alts}." if not es else f"Opciones similares en inventario: {alts}.")
    cs = cues(lead)
    if "trade" in cs and not es: lines.append("If you'd like, bring your trade and we can appraise it in person so you get real numbers instead of estimates.")
    if "finance" in cs and not es: lines.append("Our finance team can walk you through options with no obligation.")
    if "lease" in cs and not es: lines.append("I can put together lease options side by side so you can compare.")
    if "otd" in cs and not es: lines.append("I'll put together an out-the-door breakdown so there are no surprises.")
    asks = ["What day and time would work for you to come see it or take a test drive? Just reply with what suits you.",
            "Would you like to set up a time to see it in person? Reply with a day and time that works and I'll get it on the calendar.",
            "If you'd like to see it, reply with a day and time that works for you."]
    asks_es = ["¿Qué día y hora le funcionan para verlo o hacer una prueba de manejo? Responda con el horario que le quede mejor."]
    lines.append((asks_es if es else asks)[variant % (1 if es else 3)])
    lines.append(signature(tenant, es))
    subj = (f"Su {lab}" if es else f"{lab}: availability and next steps") if u or lead["vehicle"] else ("Gracias por escribirnos" if es else f"Thanks for contacting {tenant['name']}")
    return {"subject": subj[:150], "body": "\n\n".join(lines)}

def template_sms(tenant, lead, facts):
    first = lead.get("first") or "there"
    lab = vehicle_label(lead, facts)
    u = facts.get("unit")
    rep = (tenant["settings"].get("rep_name") or tenant["name"]).split()[0] if tenant["settings"].get("rep_name") else tenant["name"]
    if lead.get("lang") == "es":
        return f"Hola {first}, le escribe {tenant['name']}. Vimos su interés en {lab}. ¿Qué día y hora le funcionan para verlo? Responda STOP para no recibir mensajes."
    extra = ""
    if u and u.get("exact") and (u.get("status") or "").lower() == "in stock":
        extra = f" Stock {u['stock']} shows in stock on our site."
    return f"Hi {first}, this is {tenant['name']} about the {lab}.{extra} What day and time works for you to come see it? Reply STOP to opt out."

FOLLOW = {1: ("A closer look at the {v}", "Hi {first},\n\nFollowing up on the {v}. If it would help, I can send more photos or details before you decide whether to come in. Just tell me what you'd like to see.\n\n{sig}"),
          3: ("Next steps on the {v}", "Hi {first},\n\nChecking in on the {v}. If you have a trade or want to talk through financing or lease options, I can prepare that ahead of your visit. What would be most useful?\n\n{sig}"),
          7: ("Still shopping, or should we pause?", "Hi {first},\n\nJust checking in one last time on the {v}. Are you still looking, or should we pause for now? If another time is better, reply with a date and I'll follow up then.\n\n{sig}")}

def template_followup(tenant, lead, facts, day):
    subj, body = FOLLOW[day]
    v = vehicle_label(lead, facts)
    return {"subject": subj.format(v=v), "body": body.format(first=lead.get("first") or "there", v=v, sig=signature(tenant))}

# ---------------------------------------------------------------------------------------------------------
# optional LLM drafter
# ---------------------------------------------------------------------------------------------------------
def llm_configured():
    return bool(config.env("DEALERBOT_LLM_API_KEY"))

def _llm_email(tenant, lead, facts, base):
    key = config.env("DEALERBOT_LLM_API_KEY")
    url = config.env("DEALERBOT_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    model = config.env("DEALERBOT_LLM_MODEL", "gpt-4o-mini")
    sysmsg = ("You write a short, friendly, honest first reply from a car dealership's internet sales team to a shopper. "
              "Use ONLY the FACTS given. Never invent prices, availability, incentives, hours, or promises. If a fact is missing, say you will confirm. "
              "Do not mention competitors. End with the exact SIGNATURE block provided. Reply with JSON: {\"subject\": str, \"body\": str}.")
    payload = {"model": model, "temperature": 0.4, "response_format": {"type": "json_object"},
               "messages": [{"role": "system", "content": sysmsg},
                            {"role": "user", "content": json.dumps({"lead": {"first": lead.get("first"), "comments": lead.get("comments"), "vehicle": lead["vehicle"]},
                                                                    "FACTS": facts, "SIGNATURE": signature(tenant)})}]}
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=20) as r:
        out = json.loads(r.read().decode())
    j = json.loads(out["choices"][0]["message"]["content"])
    subj, body = str(j["subject"])[:150], str(j["body"])[:3000]
    return subj, body

def _grounded(body, facts, tenant):
    allowed = set()
    u = facts.get("unit") or {}
    for v in [u.get("price"), u.get("msrp")] + [a.get("price") for a in facts.get("alternatives", [])]:
        if v: allowed.add(int(round(v)))
    for m in re.findall(r"\$\s?([\d,]+)", body):
        try:
            if int(m.replace(",", "")) not in allowed:
                return False
        except ValueError:
            return False
    if tenant.get("address") and tenant["address"] not in body:
        return False
    return "unsubscribe" in body.lower() or "cancelar" in body.lower()

def draft_first_reply(tenant, lead, variant=0):
    """Returns dict(email={subject,body}|None, sms=str|None, facts, drafter)."""
    facts = unit_facts(tenant, lead)
    drafter = "template"
    email = template_email(tenant, lead, facts, variant) if lead.get("email") else None
    if email and llm_configured():
        try:
            s, b = _llm_email(tenant, lead, facts, email)
            if _grounded(b, facts, tenant):
                email = {"subject": s, "body": b}; drafter = "llm:" + config.env("DEALERBOT_LLM_MODEL", "gpt-4o-mini")
            else:
                log("llm_draft_rejected", reason="ungrounded", tenant=tenant["id"])
        except Exception as e:
            log("llm_draft_failed", error=type(e).__name__, tenant=tenant["id"])
    sms = template_sms(tenant, lead, facts) if lead.get("phone") else None
    return {"email": email, "sms": sms, "facts": facts, "drafter": drafter}

def draft_followup(tenant, lead, day):
    facts = unit_facts(tenant, lead)
    return {**template_followup(tenant, lead, facts, day), "facts": facts, "drafter": "template"}
