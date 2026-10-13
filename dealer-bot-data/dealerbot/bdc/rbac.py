"""Role-based access control, enforced on the server for every BDC endpoint (the browser's role picker is never trusted).
Seven roles. Legacy two-role memberships map in: manager -> General Manager, salesperson -> Sales Consultant, unless a
user_roles row assigns one of the seven explicitly."""
from .. import db, config

ROLES = {
    "dealer_principal": "Dealer Principal", "general_manager": "General Manager", "sales_manager": "Sales Manager",
    "bdc_manager": "BDC Manager", "sales_consultant": "Sales Consultant", "marketing_manager": "Marketing Manager",
    "administrator": "Administrator",
}
P_ALL = {"leads.view_all", "leads.view_assigned", "leads.edit", "leads.assign", "leads.import", "approvals.decide", "drafts.edit",
         "automation.view", "automation.manage", "killswitch.engage", "killswitch.release", "tiers.manage", "statusmap.manage",
         "integrations.manage", "users.manage", "audit.view", "marketing.manage", "pricing.approve", "dashboard.gm"}
PERMS = {
    "dealer_principal": P_ALL,
    "general_manager": P_ALL,
    "sales_manager": {"leads.view_all", "leads.view_assigned", "leads.edit", "leads.assign", "leads.import", "approvals.decide", "drafts.edit",
                      "automation.view", "killswitch.engage", "audit.view", "pricing.approve", "dashboard.gm"},
    "bdc_manager": {"leads.view_all", "leads.view_assigned", "leads.edit", "leads.assign", "leads.import", "approvals.decide", "drafts.edit",
                    "automation.view", "automation.manage", "killswitch.engage", "killswitch.release", "statusmap.manage", "audit.view"},
    "sales_consultant": {"leads.view_assigned", "leads.edit", "drafts.edit"},
    "marketing_manager": {"leads.view_all", "automation.view", "marketing.manage", "killswitch.engage"},
    "administrator": {"leads.view_all", "automation.view", "integrations.manage", "users.manage", "audit.view", "killswitch.engage",
                      "killswitch.release", "statusmap.manage"},
}
# Who may hand out which role (nobody can grant a role above their own reach)
GRANTS = {"dealer_principal": set(ROLES), "general_manager": set(ROLES) - {"dealer_principal"},
          "administrator": set(ROLES) - {"dealer_principal", "general_manager"}}
LEGACY = {"manager": "general_manager", "salesperson": "sales_consultant"}
TO_LEGACY = {r: ("manager" if r in ("dealer_principal", "general_manager", "sales_manager", "bdc_manager", "administrator") else "salesperson") for r in ROLES}

class Denied(Exception):
    def __init__(self, perm, role):
        self.perm, self.role = perm, role
        super().__init__(f"Your role ({ROLES.get(role, role)}) is not allowed to do this ({perm})")

def role_of(user_id, tenant_id, legacy_role=None):
    r = db.one("SELECT role FROM user_roles WHERE user_id=? AND tenant_id=?", (user_id, tenant_id))
    if r and r["role"] in ROLES:
        return r["role"]
    if legacy_role is None:
        m = db.one("SELECT role FROM memberships WHERE user_id=? AND tenant_id=?", (user_id, tenant_id))
        legacy_role = m["role"] if m else None
    return LEGACY.get(legacy_role or "", None)

def perms(role):
    return sorted(PERMS.get(role, set()))

def can(role, perm):
    return perm in PERMS.get(role, set())

def need(session, perm):
    role = session.get("bdc_role") or role_of(session["user_id"], session["tenant_id"], session.get("role"))
    if not can(role, perm):
        raise Denied(perm, role)
    return role

def set_role(actor_session, user_id, role, ip=None):
    actor = need(actor_session, "users.manage")
    if role not in ROLES:
        raise ValueError("role must be one of: " + ", ".join(ROLES))
    if role not in GRANTS.get(actor, set()):
        raise Denied("grant:" + role, actor)
    tid = actor_session["tenant_id"]
    if not db.one("SELECT 1 FROM memberships WHERE user_id=? AND tenant_id=?", (user_id, tid)):
        raise LookupError("user is not on this dealership's team")
    if user_id == actor_session["user_id"] and role != actor:
        raise ValueError("you cannot change your own role")
    with db.tx() as c:
        c.execute("INSERT INTO user_roles(user_id,tenant_id,role,set_by,set_at) VALUES(?,?,?,?,?) ON CONFLICT(user_id,tenant_id) DO UPDATE SET role=excluded.role, set_by=excluded.set_by, set_at=excluded.set_at",
                  (user_id, tid, role, actor_session["user_id"], config.now()))
        c.execute("UPDATE memberships SET role=? WHERE user_id=? AND tenant_id=?", (TO_LEGACY[role], user_id, tid))
        db.audit(tid, actor_session["user_id"], "role.set", "user", user_id, {"role": role}, ip)
    return role
