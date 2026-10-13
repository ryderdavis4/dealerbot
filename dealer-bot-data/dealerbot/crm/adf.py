"""ADF/XML 1.0 (Auto-lead Data Format, the auto-industry lead standard every CRM's lead intake accepts).
build_*: Dealer Bot -> dealer's CRM (approved leads / appointments). Parsing inbound ADF reuses dealerbot.intake.parse_adf (XXE-safe)."""
import datetime, hashlib
from xml.sax.saxutils import escape, quoteattr

def _e(s, n=400):
    return escape(str(s if s is not None else "").replace("\x00", "")[:n])

def _iso(ts):
    if ts in (None, ""): return ""
    if isinstance(ts, (int, float)): return datetime.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
    return str(ts)

def build(lead, dealer_name, kind="lead", appointment=None, note=None, approved_by=None, approved_at=None, source_id=None):
    """lead: {id, first, last, email, phone, vehicle{year,make,model,trim,vin,stock,condition}, comments, source, created_at}
    kind 'lead' = an approved lead; 'appointment' = a confirmed appointment (time in <comments> and <timeframe>);
    'followup' = a follow-up time scheduled by the store (same fields, labeled FOLLOW-UP)."""
    v = lead.get("vehicle") or {}
    lines = []
    if kind == "appointment" and appointment:
        lines.append(f"APPOINTMENT {appointment.get('status', 'confirmed').upper()}: {_iso(appointment.get('start_ts'))}")
    if kind == "followup" and appointment:
        lines.append(f"FOLLOW-UP SCHEDULED: {_iso(appointment.get('start_ts'))}")
        if appointment.get("notes"): lines.append("Appointment notes: " + str(appointment["notes"])[:300])
    if kind == "followup" and appointment and appointment.get("notes"): lines.append("Follow-up notes: " + str(appointment["notes"])[:300])
    if lead.get("comments"): lines.append("Customer comments: " + str(lead["comments"])[:1500])
    if lead.get("source"): lines.append("Original lead source: " + str(lead["source"])[:80])
    if approved_by or approved_at: lines.append(f"Approved in Dealer Bot by {approved_by or 'a manager'} at {_iso(approved_at)}")
    if note: lines.append(str(note)[:800])
    sid = source_id or hashlib.sha1(f"{lead.get('id')}|{kind}|{(appointment or {}).get('id', '')}".encode()).hexdigest()[:16]
    cond = (v.get("condition") or "").lower()
    status = "used" if cond.startswith("u") or cond == "cpo" else "new"
    tf = ""
    if kind in ("appointment", "followup") and appointment and appointment.get("start_ts"):
        tf = f"<timeframe><description>{'Appointment' if kind == 'appointment' else 'Follow-up'} {_e(_iso(appointment.get('start_ts')))}</description><earliestdate>{_e(_iso(appointment.get('start_ts')))}</earliestdate></timeframe>"
    phone = lead.get("phone") or ""
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<?adf version="1.0"?>
<adf>
 <prospect status="new">
  <id sequence="1" source="Dealer Bot">{_e(sid, 64)}</id>
  <requestdate>{_e(_iso(lead.get("created_at")) or _iso(datetime.datetime.now().timestamp()))}</requestdate>
  <vehicle interest="buy" status={quoteattr(status)}>
   <year>{_e(v.get("year"), 8)}</year><make>{_e(v.get("make"), 40)}</make><model>{_e(v.get("model"), 60)}</model><trim>{_e(v.get("trim"), 60)}</trim>
   <vin>{_e(v.get("vin"), 20)}</vin><stock>{_e(v.get("stock"), 30)}</stock>
  </vehicle>
  <customer>
   <contact>
    <name part="first">{_e(lead.get("first"), 60)}</name><name part="last">{_e(lead.get("last"), 60)}</name>
    {f"<email>{_e(lead.get('email'), 254)}</email>" if lead.get("email") else ""}{f'<phone type="voice">{_e(phone, 30)}</phone>' if phone else ""}
   </contact>
   {tf}
   <comments>{_e(chr(10).join(lines), 3800)}</comments>
  </customer>
  <vendor><vendorname>{_e(dealer_name, 120)}</vendorname></vendor>
  <provider><name part="full">Dealer Bot</name><service>{"Appointment" if kind == "appointment" else "Follow-up scheduled" if kind == "followup" else "Approved lead"}</service></provider>
 </prospect>
</adf>
'''
