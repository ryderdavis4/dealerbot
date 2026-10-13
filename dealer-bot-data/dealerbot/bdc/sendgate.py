"""The single gate every delivery passes through (service.deliver calls it right before a provider send).
Order: kill switch -> Do Not Contact / suppression -> stale follow-up -> permission tier (real providers only) -> duplicate-send ledger.
The ledger makes a send claim atomic: one (tenant, idem_key) row; the same draft or the same body to the same customer on the
same channel within 24 h is refused as a duplicate. A failed attempt releases its claim so a retry can go out once."""
import hashlib
from .. import db, config
from . import model

KIND_CAT = {"first_reply": "first_response", "followup": "follow_up", "cadence": "follow_up", "reactivation": "reactivation", "appointment": "appointment"}

def _sha(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()

def check(draft, lead, provider_name):
    """Returns (verdict, note): verdict in ok | hold | cancel."""
    tid = draft["tenant_id"]
    if tid in config.DEMO_TENANTS:
        return "hold", "DEMO store: approved messages wait here. Nothing is ever delivered from the demo."
    if model.killed(tid):
        return "hold", "Kill switch engaged: delivery held. Nothing was sent."
    if lead["lifecycle"] == "do_not_contact" or lead["stopped"]:
        return "cancel", "Do Not Contact"
    if model.suppressed(tid, lead["email"] if draft["channel"] == "email" else None, lead["phone"] if draft["channel"] in ("sms", "voice") else None):
        return "cancel", "contact is on the opt-out suppression list"
    if draft["kind"] in ("cadence", "reactivation", "followup"):
        if lead["last_inbound_at"] and lead["last_inbound_at"] > draft["created_at"]:
            return "cancel", "customer replied after this follow-up was drafted"
        if draft["kind"] != "reactivation" and lead["lifecycle"] in ("appointment_set", "appointment_confirmed", "showroom_visit", "sold", "lost"):
            return "cancel", f"lead is {lead['lifecycle']}"
    if provider_name != "test-outbox":
        cat = KIND_CAT.get(draft["kind"], "first_response")
        if not model.settings(tid)["tiers"][cat]["manager_approved_send"]:
            return "hold", f"Manager-approved sending is OFF for {cat.replace('_', ' ')}. The approved message waits; it was not sent."
    return "ok", None

def claim(draft, lead):
    tid = draft["tenant_id"]
    key = _sha("draft", tid, draft["id"], draft["channel"])
    csha = _sha("body", tid, lead["id"], draft["channel"], (draft["body"] or "").strip())
    t0 = config.now()
    if db.one("SELECT 1 FROM send_ledger WHERE tenant_id=? AND lead_id=? AND channel=? AND content_sha=? AND outcome='sent' AND at>?",
              (tid, lead["id"], draft["channel"], csha, t0 - 86400)):
        return False, "duplicate: the same message already went to this customer in the last 24 h"
    cur = db.run("INSERT OR IGNORE INTO send_ledger(idem_key,tenant_id,lead_id,draft_id,channel,content_sha,at,outcome) VALUES(?,?,?,?,?,?,?,?)",
                 (key, tid, lead["id"], draft["id"], draft["channel"], csha, t0, "claimed"))
    if cur.rowcount == 1:
        return True, key
    if db.run("UPDATE send_ledger SET outcome='claimed', at=? WHERE tenant_id=? AND idem_key=? AND outcome='failed'", (t0, tid, key)).rowcount == 1:
        return True, key
    return False, "duplicate: this draft was already sent (or is being sent)"

def settle(tid, key, outcome):
    db.run("UPDATE send_ledger SET outcome=?, at=? WHERE tenant_id=? AND idem_key=?", (outcome, config.now(), tid, key))
