"""Outbound: log Dealer Bot activity back to the CRM record. OFF by default. Nothing here contacts a real customer or a real
VinSolutions account.

Adapter modes (config.outbound_mode):
  off          nothing is queued or exported                                           <- default
  csv          activity rows are exported daily as a CSV the dealer can import/reference (works with no API, no partner status)
  bcc_dry_run  builds the ADF/plain note email that WOULD go to the dealer's CRM intake address; stored in the outbox, never sent.
               Real sending needs (1) the dealer's written OK, (2) VinSolutions to confirm the address updates the existing lead
               instead of creating a duplicate, (3) an SMTP account owned by us. None exist yet, so the SMTP sender below raises.
  api          VinSolutionsAPIAdapter. Requires partner credentials; without them every call raises MissingCredentials.

The MockVinSolutionsServer (mock_server.py) implements OUR ASSUMPTION of a lead-note endpoint. VinSolutions' real endpoint paths are
only published to approved partners, so the paths here are placeholders and are labelled so everywhere they appear.
"""
import csv, io, json, os, re, datetime, urllib.request, urllib.error
from . import store, adf


class MissingCredentials(RuntimeError):
    pass


class NotEnabled(RuntimeError):
    pass


CSV_COLUMNS = ["activity_id", "logged_at", "lead_id", "customer_first", "customer_last", "customer_email", "customer_phone", "vehicle", "stock",
               "activity_type", "delivery_state", "summary", "dealerbot_user"]

KIND_LABEL = {"reply_sent": "Reply sent", "followup_sent": "Follow-up sent", "price_match_alert_sent": "Price-match alert sent", "price_match_approved": "Price match approved",
              "appointment_set": "Appointment set", "appointment_showed": "Appointment showed", "note": "Note", "first_response_import": "First response (imported)"}


def _lead_of(tid, lid, cache={}):
    for l in store.leads(tid):
        if l["id"] == lid:
            return l
    return {}


def _summary(a):
    return re.sub(r"\s+", " ", (a.get("summary") or a.get("subject") or "")).strip()[:500]


def export_csv(tid, since=None, until=None, include_dry=False):
    """Daily export rows for the dealer to import or reference. Only real (non-test) leads. Returns (csv_text, row_count)."""
    acts = store.activity(tid)
    leads = {l["id"]: l for l in store.leads(tid)}
    out = io.StringIO(); w = csv.writer(out); w.writerow(CSV_COLUMNS); n = 0
    for a in acts:
        l = leads.get(a.get("lead_id"))
        if not l or l.get("test") or a.get("kind") in ("first_response_import",):
            continue
        if a.get("delivery") == "dry_run" and not include_dry:
            continue
        if since and a["at"] < since or until and a["at"] >= until:
            continue
        v = l.get("vehicle") or {}
        w.writerow([a["id"], a["at"], l["id"], l.get("first"), l.get("last"), l.get("email"), l.get("phone"),
                    " ".join(x for x in [v.get("year"), v.get("make"), v.get("model"), v.get("trim")] if x), v.get("stock"),
                    KIND_LABEL.get(a["kind"], a["kind"]), a.get("delivery", "sent"), _summary(a), a.get("by", "")]); n += 1
    return out.getvalue(), n


def build_note_email(tid, lead, act, dealer_name):
    """The email that WOULD be sent to the CRM address. Returns dict(to, subject, body_text, adf_xml)."""
    cfg = store.load_cfg(tid)
    note = f"[Dealer Bot log · {KIND_LABEL.get(act['kind'], act['kind'])} · {act['at']}] {_summary(act)}"
    return {"to": cfg.get("crm_adf_address") or "(dealer has not provided a CRM address)", "subject": f"Dealer Bot activity note: {lead.get('first', '')} {lead.get('last', '')}".strip(),
            "body_text": note, "adf_xml": adf.build_adf(lead, dealer_name, note), "sent": False, "dry_run": True}


def enqueue_dry_run(tid, dealer_name="Dealer"):
    """Build outbox entries for activities not yet queued. Never sends. Only when outbound_mode == bcc_dry_run."""
    cfg = store.load_cfg(tid)
    if cfg["outbound_mode"] != "bcc_dry_run":
        raise NotEnabled(f"outbound_mode is '{cfg['outbound_mode']}'; set bcc_dry_run to preview notes")
    box = store.outbox(tid); done = {b["activity_id"] for b in box}
    leads = {l["id"]: l for l in store.leads(tid)}
    added = 0
    for a in store.activity(tid):
        l = leads.get(a.get("lead_id"))
        if not l or l.get("test") or a["id"] in done or a.get("delivery") not in ("sent", "imported") or a["kind"] == "first_response_import":
            continue
        e = build_note_email(tid, l, a, dealer_name); e.update(activity_id=a["id"], lead_id=l["id"], created_at=store.now_iso()); box.append(e); added += 1
    store.save_outbox(tid, box)
    return added


def smtp_send(*a, **k):
    raise NotEnabled("Real email sending to a CRM address is disabled in this build: needs dealer's written OK, VinSolutions duplicate-handling confirmation, and our own SMTP account.")


class Adapter:
    """Interface. Implementations must never raise on 'off' state silently succeed: they must raise NotEnabled/MissingCredentials."""
    name = "abstract"

    def status(self, tid):
        raise NotImplementedError

    def log_note(self, tid, lead, act):
        raise NotImplementedError

    def fetch_outcomes(self, tid, since):
        raise NotImplementedError


class VinSolutionsAPIAdapter(Adapter):
    """Client for the VinSolutions Connect CRM API as far as it is publicly evidenced: OAuth2 client-credentials (2-legged) + an `api_key`
    header (per Nexla's public setup doc), and dealer-provisioned service user. Endpoint PATHS are ASSUMED placeholders (real ones are
    partner-only), configured via `note_path`/`outcomes_path`. Credentials come from environment variables, never from config/disk:
        VIN_CLIENT_ID, VIN_CLIENT_SECRET, VIN_API_KEY
    """
    name = "vinsolutions-api"
    ENV = ("VIN_CLIENT_ID", "VIN_CLIENT_SECRET", "VIN_API_KEY")

    def __init__(self, base_url=None, token_url=None, note_path="/leads/{lead_id}/notes", outcomes_path="/leads", timeout=8, env=None):
        self.env = env if env is not None else os.environ
        self.base_url, self.token_url = base_url, token_url
        self.note_path, self.outcomes_path, self.timeout = note_path, outcomes_path, timeout
        self._tok = None

    def missing(self):
        return [k for k in self.ENV if not self.env.get(k)] + ([] if self.base_url and self.token_url else ["base_url/token_url (from VinSolutions partner docs)"])

    def status(self, tid):
        m = self.missing()
        return {"adapter": self.name, "state": "requires_credentials" if m else "configured", "missing": m}

    def _require(self):
        m = self.missing()
        if m:
            raise MissingCredentials("VinSolutions API not configured. Requires: " + ", ".join(m))

    def _token(self):
        self._require()
        if self._tok:
            return self._tok
        data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self.env["VIN_CLIENT_ID"], "client_secret": self.env["VIN_CLIENT_SECRET"]}).encode()
        req = urllib.request.Request(self.token_url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            self._tok = json.load(r)["access_token"]
        return self._tok

    def _call(self, method, path, body=None):
        req = urllib.request.Request(self.base_url.rstrip("/") + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + self._token(), "api_key": self.env["VIN_API_KEY"], "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)

    def log_note(self, tid, lead, act):
        cfg = store.load_cfg(tid)
        if cfg["outbound_mode"] != "api":
            raise NotEnabled("outbound_mode is not 'api'")
        self._require()
        vin_lead = lead.get("crm_lead_id")
        if not vin_lead:
            raise NotEnabled("this lead has no CRM lead id (it was not created from an API/CRM record); use the CSV fallback")
        return self._call("POST", self.note_path.format(lead_id=vin_lead), {"note": f"[Dealer Bot · {KIND_LABEL.get(act['kind'], act['kind'])}] {_summary(act)}", "dealerId": cfg["api"].get("dealer_id"), "userId": cfg["api"].get("service_user_id")})

    def fetch_outcomes(self, tid, since):
        self._require()
        return self._call("GET", self.outcomes_path + "?since=" + urllib.parse.quote(since))


import urllib.parse  # noqa: E402  (used above; kept at bottom to keep the interface docs first)


def adapter_status(tid):
    cfg = store.load_cfg(tid)
    a = VinSolutionsAPIAdapter(base_url=cfg["api"].get("base_url"), token_url=cfg["api"].get("token_url"))
    s = a.status(tid); s["mode"] = cfg["outbound_mode"]
    s["note"] = "Outbound is OFF until a mode is chosen. CSV export works without any VinSolutions credentials. API needs VinSolutions partner credentials."
    return s
