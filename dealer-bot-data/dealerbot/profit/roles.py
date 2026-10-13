"""Role model (authoritative on the server). GM full; GSM sales/inventory/mgmt; Sales Mgr sales+leads; Used Car Mgr used inventory+pricing;
Internet Mgr leads; Service Mgr service; F&I Mgr F&I. 'view' = departments whose numbers the role sees, 'act' = departments whose recommendations the role may decide."""
DEPTS = ["sales", "leads", "inventory", "pricing", "service", "fi", "retention", "profit"]
ROLES = {
    "gm":           {"label": "General Manager",        "view": DEPTS, "act": DEPTS, "cond": None},
    "gsm":          {"label": "General Sales Manager",  "view": ["sales", "leads", "inventory", "pricing", "retention", "profit"], "act": ["sales", "leads", "inventory", "pricing", "retention"], "cond": None},
    "sales_mgr":    {"label": "Sales Manager",          "view": ["sales", "leads", "inventory", "retention"], "act": ["sales", "leads"], "cond": None},
    "used_mgr":     {"label": "Used Car Manager",       "view": ["inventory", "pricing", "leads"], "act": ["inventory", "pricing"], "cond": "used"},
    "internet_mgr": {"label": "Internet / BDC Manager", "view": ["leads", "sales", "retention"], "act": ["leads", "retention"], "cond": None},
    "service_mgr":  {"label": "Service Manager",        "view": ["service", "retention"], "act": ["service", "retention"], "cond": None},
    "fi_mgr":       {"label": "F&I Manager",            "view": ["fi", "sales"], "act": ["fi"], "cond": None},
    "salesperson":  {"label": "Salesperson",            "view": ["leads", "inventory"], "act": [], "cond": None},
}
OWNER_ONLY = {"bdc": "BDC"}
def norm(role):
    r = str(role or "gm").lower()
    if r == "manager": return "gm"
    if r in ("sales", "salesperson"): return "salesperson"
    return r if r in ROLES else "salesperson"
def can_view(role, dept): return dept in ROLES[norm(role)]["view"]
def can_act(role, dept, cond=None):
    r = ROLES[norm(role)]
    if dept not in r["act"]: return False
    return not (r["cond"] and cond and cond != r["cond"])
def label(role):
    r = norm(role)
    return ROLES[r]["label"] if r in ROLES else OWNER_ONLY.get(role, str(role))
