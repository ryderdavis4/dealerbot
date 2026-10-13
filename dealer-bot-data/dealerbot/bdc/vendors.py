"""CRM connection status, field mappings and setup checklists per vendor. HONEST BY CONSTRUCTION:
no vendor adapter has passed a real end-to-end test, so every API path is "Not connected" (adapter = mock / UNVERIFIED).
Dealer Bot is not a partner of, certified by, or endorsed by VinSolutions, Tekion, vAuto or Cox Automotive.
Auth facts below come from public pages read Oct 9 2026 (sources listed); anything not publicly documented is marked unknown."""
import time
from .. import db

ADF_MAP = [("identity.first", "customer/contact/name[@part='first']"), ("identity.last", "customer/contact/name[@part='last']"),
           ("contact.email", "customer/contact/email"), ("contact.phone", "customer/contact/phone"), ("vehicle.year/make/model/trim", "vehicle/year, make, model, trim"),
           ("vehicle.vin / vehicle.stock", "vehicle/vin, vehicle/stock"), ("comments", "customer/comments"), ("source", "provider/name"),
           ("external_id", "prospect/id[@source]"), ("created_at", "prospect/requestdate")]

VENDORS = [
    {"id": "vinsolutions", "name": "VinSolutions (Cox Automotive)", "priority": 1,
     "auth": "OAuth 2.0 client credentials plus an api_key header, issued only after vendor approval (third-party connector docs; VinSolutions' own reference is behind its developer portal).",
     "prereqs": ["Cox Automotive developer account (developer.coxautoinc.com)", "Approval into VinSolutions' integration program and a signed participation form",
                 "QA testing and certification by VinSolutions before go-live", "Dealer enables Dealer Bot in Settings > Dealer Settings (enablement) and creates a service user",
                 "Dealer ID for each rooftop"],
     "today": "ADF/XML lead feed in and ADF out to the store's CRM lead-intake address work without vendor approval. Sold Log CSV import works.",
     "checklist": ["Ask your VinSolutions admin for the ADF/XML lead-intake address of a new lead source named Dealer Bot",
                   "Point lead providers (or a forwarding rule) at this store's signed webhook or intake address",
                   "Export the Sold Log as CSV monthly and import it (results stay MEASURED, never causal)",
                   "Founder: apply for VinSolutions API access (Dealer Bot is not a partner today)",
                   "After approval: map statuses below and run one end-to-end test lead before anything is marked connected"],
     "sources": ["https://developer.coxautoinc.com/", "https://docs.nexla.com/user-guides/connectors/vins_api/vins_api_auth", "VINSOLUTIONS.md (Sep 29 2026 research)"]},
    {"id": "tekion", "name": "Tekion", "priority": 2,
     "auth": "Tekion-issued credentials (App ID + Secret Key per application, plus a per-dealer Dealer ID). Tekion's API license says these tokens are the only way to access its APIs. Exact token flow is in Tekion's gated docs: unknown publicly.",
     "prereqs": ["Developer sign-up at apc.tekioncloud.com, use-case description and API selection (Tekion approves or follows up)",
                 "Acceptance of Tekion's API License and Data Sharing Agreement", "Dealer requests the connection in Tekion's Integration Hub, then the integration is marked onboarded",
                 "Standard vs premium API tier decides read/write scope (premium needed for richer write-back)"],
     "today": "ADF/XML lead feed and CSV exports work without vendor approval.",
     "checklist": ["Ask your Tekion admin for the ADF/XML lead-intake address for a new lead source named Dealer Bot",
                   "Export recent leads from Tekion CRM reports as CSV and import them",
                   "Founder: register on Tekion's developer portal and request API access (Dealer Bot is not a partner today)",
                   "After approval: dealer connects Dealer Bot in Integration Hub; run one end-to-end test"],
     "sources": ["https://apc.tekioncloud.com/user/home", "https://www.tekion.com/legal/agreements/api-license-and-data-sharing-agreement", "https://community.cyclr.com/connector-guides/tekion/tekion-setup"]},
    {"id": "vauto", "name": "vAuto (Cox Automotive)", "priority": 3,
     "auth": "Cox Automotive Bridge ID sign-in, approved access through the Cox developer portal, OAuth plus an issued x-api-key (third-party API catalogs; reference docs are behind login).",
     "prereqs": ["Cox Automotive developer account and access request for the vAuto Inventory API", "Cox review and approval; commercial terms negotiated",
                 "Dealer authorization for the rooftop"],
     "today": "Inventory and prices come from the dealer's public website and feeds. Dealer Bot never changes a live price.",
     "checklist": ["Keep the website inventory read healthy (Start panel)", "Founder: request vAuto Inventory API access (read-only first)",
                   "Price write-back stays OFF permanently unless a manager approves each change"],
     "sources": ["https://apis.io/apis/vauto/vauto-inventory-api/", "https://coxautoapi.statuspage.io/"]},
    {"id": "generic", "name": "Any ADF-compatible CRM (DealerSocket, Elead, DriveCentric, ...)", "priority": 4,
     "auth": "None for ADF over email/webhook. Inbound to Dealer Bot: signed webhook (HMAC-SHA256) or per-store lead secret.",
     "prereqs": ["The CRM's ADF/XML lead-intake address"], "today": "Works now for leads in; ADF out is webhook-only until an email provider is connected.",
     "checklist": ["Get the ADF intake address from the CRM admin", "Send one test lead through the signed webhook", "Confirm it appears in the lead queue"],
     "sources": ["ADF 1.0 specification (May 3 2000)"]},
]

def status(tid, demo=False, review=False):
    out = []
    has = lambda cid: False
    if not demo and not review:
        try:
            from ..dbx import vault
            has = lambda cid: vault.has_secret(tid, cid)
        except Exception:
            pass
    last_in = None if (demo or review) else db.one("SELECT MAX(at) m FROM sync_log WHERE tenant_id=? AND direction='in' AND ok=1", (tid,))["m"]
    for v in VENDORS:
        creds = has(v["id"])
        out.append({"id": v["id"], "name": v["name"], "priority": v["priority"], "state": "not_connected", "label": "Not connected",
                    "adapter": "mock (UNVERIFIED): no real end-to-end test has passed",
                    "api": "credentials saved, encrypted; no calls made until vendor approval" if creds else "no vendor API access",
                    "feed": ("ADF/webhook leads received " + time.strftime("%b %d %H:%M", time.localtime(last_in)) + " (ACTUAL)") if last_in and v["id"] in ("vinsolutions", "tekion", "generic") else "no lead feed traffic yet",
                    "auth": v["auth"], "prereqs": v["prereqs"], "today": v["today"], "checklist": v["checklist"], "sources": v["sources"]})
    return out

def field_mappings():
    return {"adf": [{"dealerbot": a, "crm": b, "tag": "ACTUAL (ADF 1.0 spec)"} for a, b in ADF_MAP],
            "api": {"tag": "UNVERIFIED", "note": "Vendor API field names are only published to approved integrators. They stay blank until a real test passes."}}
