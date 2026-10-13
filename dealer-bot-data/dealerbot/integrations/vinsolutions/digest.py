"""Weekly manager digest. DRAFT ONLY: this module has no send path at all. It renders text + HTML and stores the draft
on disk; a human copies it or a future, separately-approved sender may mail it."""
import os, html, datetime
from . import metrics, store


def _dur(sec):
    if sec is None:
        return "no data"
    sec = round(sec)
    if sec < 60: return f"{sec} s"
    if sec < 3600: return f"{sec // 60} min {sec % 60:02d} s"
    return f"{sec // 3600} h {(sec % 3600) // 60} min"


def _money(v):
    return "no data" if v is None else "${:,.0f}".format(v)


def build(tid, store_name, days=7, m=None):
    m = m or metrics.compute(tid, days=days)
    cfg = store.load_cfg(tid) if not m["simulated"] else {"manager_email": "manager@example-motors.example"}
    L, R, A, D_, P, X = m["leads"], m["response"], m["appointments"], m["deals"], m["price_match"], m["missed"]
    sim = "SIMULATED EXAMPLE, NOT REAL DEALER DATA\n" if m["simulated"] else ""
    lines = [f"DRAFT: NOT SENT. Review before sending. {sim}".strip(), "",
             f"Subject: {store_name}: weekly lead and money summary ({m['period']['start'][:10]} to {m['period']['end'][:10]})", "",
             f"Hi,", ""]
    if m["empty"]["leads"]:
        lines += ["No leads have reached Dealer Bot for this store yet, so there is nothing to report. Finish 'Connect VinSolutions' to start the flow.", ""]
    else:
        lines += [f"LEADS: {L['received']} received, {L['answered']} answered, {L['missed']} not answered after {m['config']['missed_after_minutes']} minutes"
                  + (f" ({L['waiting']} still inside the window)" if L["waiting"] else "") + ".",
                  f"FIRST RESPONSE: median {_dur(R['median_sec'])} (90th percentile {_dur(R['p90_sec'])}), across {R['n']} answered lead(s). {R['basis']}",
                  f"APPOINTMENTS: {A['dealerbot_logged']} logged by Dealer Bot; {A['crm_confirmed']} confirmed in your CRM export, {A['crm_showed']} showed."]
        if m["empty"]["outcomes"]:
            lines += ["DEALS: no CRM sold/lost export has been imported, so sold counts and gross are not shown. Upload your Sold Log export to see them."]
        else:
            at = D_["attribution"]
            lines += [f"DEALS (from your imported CRM data): {D_['sold']} sold, {D_['lost']} lost. Gross: {_money(D_['gross_total'])}"
                      + (f" ({D_['rows_without_gross']} sold row(s) had no gross in the file and are excluded)" if D_["rows_without_gross"] else "") + ".",
                      f"  Of those sold: {at['influenced_price_match']} had a Dealer Bot price-match alert sent in the {m['config']['influence_days']} days before sale, "
                      f"{at['influenced_response']} had a reply/follow-up sent, {at['not_attributed']} had no Dealer Bot touch, {at['unmatched']} could not be matched to a lead.",
                      "  'Influenced' means our message was sent before the sale. It does not mean Dealer Bot caused the sale."]
        if P["actions"]:
            lines += ["", "PRICE-MATCH ACTIONS:"] + [f"  - {a['unit']}: {_money(a['from'])} to {_money(a['to'])}, {a['alerts_sent']} alert(s) sent; outcomes so far: {a['outcomes']['sold']} sold, {a['outcomes']['lost']} lost, {a['outcomes']['open']} open" for a in P["actions"][:8]]
        if X["unanswered"]:
            lines += ["", "UNANSWERED LEADS (call these first):"] + [f"  - {u['name']} · {u['vehicle']} · {u['source']} · waiting {u['age_min'] // 60} h {u['age_min'] % 60} min" for u in X["unanswered"][:8]]
        if X["stale_prices"]:
            lines += ["", "PRICES ABOVE A RIVAL'S PUBLIC PRICE (from their website; equipment may differ):"] + [f"  - {s['unit']} · yours {_money(s['your_price'])} vs {_money(s['rival_price'])}" + (f" · unchanged since we started watching ({s['unchanged_days']} d)" if s.get("unchanged_days") else "") + (f" · {s['open_shoppers']} open shopper(s)" if s["open_shoppers"] else "") for s in X["stale_prices"][:8]]
    lines += ["", "Numbers come only from leads received by Dealer Bot and files your store imported. Empty sections mean no data, not zero results.", "", "Dealer Bot"]
    text = "\n".join(lines)
    body = "<br>".join(html.escape(x) for x in lines)
    return {"to": cfg.get("manager_email") or "(no manager email set)", "subject": lines[2].replace("Subject: ", ""), "text": text,
            "html": f'<div style="font:14px/1.5 system-ui"><p style="background:#fff4d6;padding:8px"><b>DRAFT: NOT SENT</b></p><p>{body}</p></div>', "sent": False, "draft": True,
            "simulated": m["simulated"], "generated_at": m["generated_at"]}


def save_draft(tid, d):
    dr = store.tdir(tid, "digests"); os.makedirs(dr, exist_ok=True)
    p = os.path.join(dr, "digest-" + d["generated_at"][:10] + ".txt")
    open(p, "w").write(d["text"] + "\n")
    return p
