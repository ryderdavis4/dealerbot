"""SIMULATED Service / F&I / Retention / Sales inputs for the DEMO dealership only. Every number here is invented (tag DEMO).
Real tenants never see this: they get 'not connected' cards. Each entry carries its own formula inputs so the UI can show 'how calculated'."""
def opportunities(a):
    """a = assumptions dict (values already resolved). Returns list of partial opportunity dicts."""
    out = []
    # Service: declined recommended work
    n, ro = 38, 412
    rate = 0.22
    out.append({"dept": "service", "type": "service_declined", "title": "38 customers declined recommended service in the last 60 days",
        "what": "38 service customers declined recommended work (brakes, tires, batteries) in the last 60 days and have not been re-contacted (DEMO DATA).",
        "why": "Declined work is the cheapest revenue to recapture: the customer already trusts the shop and the need was diagnosed.",
        "value": round(n * ro * rate), "formula": "customers × avg repair order × recapture rate = 38 × $412 × 22%",
        "inputs": [("Customers with declined work", n, "DEMO"), ("Average repair order", ro, "DEMO"), ("Recapture rate assumption", "22%", "DEMO")],
        "urgency": .55, "confidence": .5, "action": "Service advisors call or text (after approval) the declined-work list, oldest first.", "owner": "service_mgr", "days": 3})
    out.append({"dept": "service", "type": "service_noshow", "title": "9 service appointments this week are unconfirmed",
        "what": "9 booked service appointments for this week have no confirmation (DEMO DATA).", "why": "Unconfirmed appointments no-show more often; each empty bay-hour is lost labor.",
        "value": round(9 * 0.25 * 165), "formula": "unconfirmed appts × no-show assumption × avg labor per visit = 9 × 25% × $165",
        "inputs": [("Unconfirmed appointments", 9, "DEMO"), ("No-show assumption", "25%", "DEMO"), ("Avg labor per visit", 165, "DEMO")],
        "urgency": .8, "confidence": .5, "action": "BDC confirms tomorrow's and Thursday's service appointments today.", "owner": "bdc", "days": 1})
    # F&I
    deals, pen, tgt, pvr = 46, .61, .70, 1180
    out.append({"dept": "fi", "type": "fi_penetration", "title": "Finance product penetration is 61% vs a 70% goal",
        "what": "On 46 delivered deals last month, F&I product penetration was 61% against the store's own 70% goal (DEMO DATA).",
        "why": "Every point of penetration is incremental back-end gross with no extra lead needed.",
        "value": round((tgt - pen) * deals * pvr), "formula": "(goal − actual) × deals × avg product PVR = (70% − 61%) × 46 × $1,180",
        "inputs": [("Delivered deals last month", deals, "DEMO"), ("Penetration actual / goal", "61% / 70%", "DEMO"), ("Avg product PVR", pvr, "DEMO")],
        "urgency": .45, "confidence": .45, "action": "F&I manager reviews declined-product menus from the last 30 deals and resets the menu order.", "owner": "fi_mgr", "days": 5})
    # Retention
    out.append({"dept": "retention", "type": "retention_window", "title": "41 customers are in a trade / lease-end window",
        "what": "41 past customers are inside a 90-day trade-in or lease-end window (DEMO DATA).", "why": "Existing customers cost far less to win back than new leads; the window is the moment they shop.",
        "value": round(41 * 0.06 * 2100), "formula": "customers × conversion assumption × avg front gross = 41 × 6% × $2,100",
        "inputs": [("Customers in window", 41, "DEMO"), ("Conversion assumption", "6%", "DEMO"), ("Avg front gross", 2100, "DEMO")],
        "urgency": .5, "confidence": .45, "action": "Sales manager assigns the 41-name list to two salespeople with a same-week outreach plan (approved messages only).", "owner": "sales_mgr", "days": 4})
    # Content / Social / CRO (DEMO only; real tenants need a connected calendar / social accounts / site analytics)
    out.append({"dept": "inventory", "type": "content_gap", "title": "11 aged units were never featured in a post this month",
        "what": "11 units older than 60 days have no feature post on any channel in the last 30 days (DEMO DATA).", "why": "Aged units that nobody sees keep aging; a feature post is the cheapest exposure.",
        "value": round(11 * 3 * 0.08 * 1850 / 10) , "formula": "unfeatured aged units × leads per feature post × lead-to-sale rate × average front gross ÷ 10 (conservative haircut) = 11 × 3 × 8% × $1,850 ÷ 10",
        "inputs": [("Unfeatured aged units", 11, "DEMO"), ("Leads per feature post (assumption)", 3, "DEMO"), ("Lead-to-sale rate", "8%", "DEMO"), ("Average front gross", 1850, "DEMO")],
        "urgency": .4, "confidence": .35, "action": "Content Strategy proposes a 2-week feature calendar for the 11 units; Social drafts the posts; manager approves each one.", "owner": "gsm", "days": 3, "overlap": True})
    out.append({"dept": "inventory", "type": "social_gap", "title": "No social post has gone out in 6 days",
        "what": "The last scheduled post was 6 days ago; 4 drafted posts are waiting for approval (DEMO DATA).", "why": "A quiet channel loses reach; approving the waiting drafts costs one click.",
        "value": round(4 * 2 * 0.08 * 1850 / 10), "formula": "waiting posts × leads per post × lead-to-sale rate × average front gross ÷ 10 = 4 × 2 × 8% × $1,850 ÷ 10",
        "inputs": [("Drafted posts waiting", 4, "DEMO"), ("Leads per post (assumption)", 2, "DEMO"), ("Lead-to-sale rate", "8%", "DEMO"), ("Average front gross", 1850, "DEMO")],
        "urgency": .35, "confidence": .3, "action": "Manager reviews the 4 drafted posts; approved posts schedule (nothing posts by itself).", "owner": "gsm", "days": 2, "overlap": True})
    out.append({"dept": "sales", "type": "cro_form_abandon", "title": "42 shoppers started the lead form and left this month",
        "what": "42 shoppers started but did not submit the vehicle inquiry form (DEMO DATA).", "why": "These shoppers already picked a vehicle; a shorter form or a clearer button recovers some of them.",
        "value": round(42 * 0.10 * 0.08 * 1850), "formula": "abandoned starts × recovered share (10% assumption) × lead-to-sale rate × average front gross = 42 × 10% × 8% × $1,850",
        "inputs": [("Abandoned form starts", 42, "DEMO"), ("Recovered share (assumption)", "10%", "DEMO"), ("Lead-to-sale rate", "8%", "DEMO"), ("Average front gross", 1850, "DEMO")],
        "urgency": .3, "confidence": .3, "action": "CRO proposes a 3-field form test on the vehicle page; the GM approves before it goes live.", "owner": "gsm", "days": 5})
    return out

def service_kpis():
    return [("Declined work list", "38 customers", "DEMO"), ("Unconfirmed appts (week)", "9", "DEMO"), ("Avg repair order", "$412", "DEMO")]
def fi_kpis():
    return [("Penetration", "61%", "DEMO"), ("Goal", "70%", "DEMO"), ("Avg product PVR", "$1,180", "DEMO")]
def retention_kpis():
    return [("In trade / lease-end window", "41", "DEMO"), ("Contacted last 30 days", "12", "DEMO")]
