"""Per-CRM setup guides for the Connect panel. Honest: Dealer Bot is NOT a partner of, certified by, or endorsed by any vendor.
Every CRM listed accepts standard ADF/XML leads at a lead-intake email address (that is how third-party lead sources reach them);
exact menu names vary by version, so each guide says who to ask when the setting is not visible to the dealer."""
COMMON_IN = ("Inbound (CRM or lead sources → Dealer Bot): give your lead providers, website form vendor or CRM lead-forwarding rule the store's "
             "ADF/XML webhook URL (with the X-Lead-Secret header, or ?secret=) or forward lead emails to the store's intake email address.")
COMMON_OUT = ("Outbound (Dealer Bot → your CRM): approved leads and confirmed appointments are sent as ADF/XML to your CRM's lead-intake "
              "address. Webhook delivery works now; email delivery stays OFF until an email provider is configured for Dealer Bot.")
GUIDES = {
    "vinsolutions": {"name": "VinSolutions", "steps": [
        "Ask your VinSolutions administrator (or VinSolutions support) to create a new lead source named “Dealer Bot” and give you its ADF/XML lead-intake email address. VinSolutions issues a separate intake address per lead source.",
        "Paste that address into “Your CRM's ADF lead-intake email” below. Dealer Bot will send approved leads and confirmed appointments to it as ADF/XML once email sending is enabled.",
        "To bring existing leads in: in VinSolutions run a lead report for the last 30-90 days and export it to CSV (Excel), then upload it in GM setup → Leads.",
        "To send new internet leads to Dealer Bot too: ask the administrator to add a lead-forwarding rule (or ask each lead provider to add a second ADF destination) pointing at the store's intake address."],
        "api": "Direct VinSolutions API access requires the vendor's partner program. Dealer Bot does not have it, so no API calls are made."},
    "dealersocket": {"name": "DealerSocket", "steps": [
        "Ask your DealerSocket CRM administrator or DealerSocket support for the store's ADF/XML lead-intake email address for a new lead source “Dealer Bot”.",
        "Paste it below as the CRM lead-intake email.",
        "Export recent leads to CSV from DealerSocket's lead or sales reports and upload the file in GM setup → Leads.",
        "Ask lead providers to copy their ADF feed to the store's Dealer Bot intake address, or set up email forwarding of lead notifications."],
        "api": "DealerSocket API access is granted by the vendor per integration. Dealer Bot has not been approved, so no API calls are made."},
    "eleads": {"name": "eLeads", "steps": [
        "Ask your eLeads administrator or eLeads support for the ADF/XML lead-import email address for a new lead source “Dealer Bot”.",
        "Paste it below as the CRM lead-intake email.",
        "Export recent leads to CSV from eLeads reporting and upload in GM setup → Leads.",
        "Add the store's Dealer Bot intake address as an extra ADF destination at your lead providers."],
        "api": "eLeads API integrations are provisioned by the vendor. Dealer Bot has no approved access, so no API calls are made."},
    "elead_cdk": {"name": "Elead (CDK Global)", "steps": [
        "Ask your Elead CRM administrator or CDK support for the ADF/XML lead-intake email address for a new lead source “Dealer Bot” (Elead assigns intake addresses per lead source).",
        "Paste it below as the CRM lead-intake email.",
        "Export recent leads to CSV from Elead's reports and upload in GM setup → Leads.",
        "Have lead providers send a copy of their ADF leads to the store's Dealer Bot intake address."],
        "api": "CDK/Elead API access goes through CDK's partner program. Dealer Bot has not been approved, so no API calls are made."},
    "tekion": {"name": "Tekion", "steps": [
        "Ask your Tekion administrator or Tekion support for the ADF/XML lead-intake email address for a new lead source “Dealer Bot”.",
        "Paste it below as the CRM lead-intake email.",
        "Export recent leads to CSV from Tekion's CRM reports and upload in GM setup → Leads.",
        "Add the store's Dealer Bot intake address as an ADF destination at your lead providers."],
        "api": "Tekion's API uses OAuth credentials issued through its partner program. Dealer Bot has no approved access, so no API calls are made."},
    "drivecentric": {"name": "DriveCentric", "steps": [
        "Ask your DriveCentric administrator or DriveCentric support for the store's ADF/XML lead-intake email address for a new lead source “Dealer Bot”.",
        "Paste it below as the CRM lead-intake email.",
        "Export recent leads to CSV from DriveCentric and upload in GM setup → Leads.",
        "Add the store's Dealer Bot intake address as an ADF destination at your lead providers."],
        "api": "DriveCentric API access is issued by the vendor. Dealer Bot has no approved access, so no API calls are made."},
    "generic": {"name": "Other CRM (any ADF-compatible system)", "steps": [
        "Almost every automotive CRM accepts ADF/XML leads at an intake email address. Ask your CRM administrator for it (a new lead source named “Dealer Bot”).",
        "If your CRM or middleware accepts ADF over HTTPS (a webhook), paste that URL below; Dealer Bot can push to it now.",
        "Export leads as CSV and upload in GM setup → Leads.",
        "Point lead providers or a forwarding rule at the store's Dealer Bot intake address."],
        "api": "No vendor API involved."},
}
ORDER = ["vinsolutions", "dealersocket", "eleads", "elead_cdk", "tekion", "drivecentric", "generic"]
