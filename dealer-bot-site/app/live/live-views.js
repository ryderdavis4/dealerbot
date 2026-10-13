/* Dealer Bot live app (part 3: inbox, lead, approvals, appointments). */
(() => {
'use strict';
const { esc, money, api, S, UI, fmtDT, fmtTime, fmtT, fmtISO, ago, chip, vehName, isMgr, emptyBox } = window.DB;
const STAT = { new: ['New', 'new'], drafted: ['Draft ready', 'new'], sent: ['Sent', ''], replied: ['Replied', 'ok'], appointment: ['Appointment', 'ok'], staff: ['Staff handling', ''], sold: ['Sold', 'ok'], stopped: ['Opted out', 'bad'] };
const HT = { 'lead.received': 'Lead received', 'draft.created': 'Reply drafted', 'draft.approved': 'Approved by manager', 'draft.sent': 'Message delivered', 'draft.edited': 'Draft edited', 'draft.rejected': 'Draft rejected', 'draft.regenerated': 'Draft redrafted',
  'draft.approval_blocked': 'Approval blocked: price changed', 'lead.opt_out': 'Shopper opted out', 'lead.staff': 'Staff took over', 'lead.sold': 'Marked sold', 'lead.record_consent': 'Text consent recorded', 'appointment.created': 'Visit booked',
  'lead.reply_logged': 'Reply logged', 'lead.stop_word': 'Shopper said STOP', 'lead.duplicate': 'Duplicate lead ignored', 'lead.end_sequence': 'Follow-ups ended', 'login': 'Sign-in', 'settings.updated': 'Settings updated', 'sync.enqueued': 'Website read started', 'tenant.created': 'Account created' };
async function inboxView() {
  const q = UI.inbox; const d = await api('GET', 'leads?' + new URLSearchParams({ status: q.f, source: q.src, q: q.q }));
  S.badges.unread = d.unread;
  const F = [['all', 'All'], ['unread', 'Unread'], ['new', 'New'], ['drafted', 'Draft ready'], ['sent', 'Sent'], ['replied', 'Replied'], ['appointment', 'Appointment'], ['staff', 'Staff handling'], ['stopped', 'Opted out']];
  const count = k => k === 'all' ? Object.values(d.counts).reduce((a, b) => a + b, 0) : k === 'unread' ? d.unread : (d.counts[k] || 0);
  const rows = d.leads.map(l => { const [s, c] = STAT[l.status] || [l.status, '']; return `<a class="lrow ${l.unread ? 'unread' : ''}" href="#/lead/${esc(l.id)}" data-testid="lead-row" data-id="${esc(l.id)}">
    <span class="c-u">${l.unread ? '<span class="udot" title="Unread"></span>' : ''}</span>
    <span class="c-n"><b>${esc(l.first)} ${esc(l.last)}</b> ${l.is_test ? chip('TEST', 'test') : ''}<div class="sub">${esc(l.email || l.phone)}<span class="mobile-only"> · ${esc(l.source)} · ${ago(l.created_at)}</span></div></span>
    <span class="c-src src">${esc(l.source)}</span><span class="c-v">${esc(vehName(l.vehicle, l.unit))}</span>
    <span class="c-t num dim">${fmtTime(l.created_at)}<div class="tiny">${ago(l.created_at)}</div></span><span class="c-s">${chip(s, c)}</span></a>`; }).join('');
  const none = !d.total && q.f === 'all' && !q.q && q.src === 'all';
  return `<div class="toolbar"><input class="inp search" type="search" placeholder="Search name, email, vehicle" value="${esc(q.q)}" data-in="inbox-q" data-testid="inbox-search" aria-label="Search leads">
    <select class="inp" style="width:auto" data-in="inbox-src" aria-label="Source" data-testid="inbox-source"><option value="all">All sources</option>${d.sources.map(s => `<option ${q.src === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>
    <button class="btn" data-a="test-lead" data-testid="send-test-lead" title="Creates a clearly labeled TEST lead. Its replies go to the test outbox only.">Send a test lead</button></div>
  <div class="filters" style="margin-bottom:14px">${F.map(([k, l]) => `<button class="fbtn ${q.f === k ? 'on' : ''}" data-a="inbox-f" data-f="${k}" data-testid="filter-${k}">${l}<span class="n">${count(k)}</span></button>`).join('')}</div>
  ${none ? `<div data-testid="inbox-empty">` + emptyBox('No leads yet', 'Leads from your website forms, lead providers and CRM show up here the moment they arrive. Connect a lead source in <a href="#/setup" style="text-decoration:underline">Setup</a>, or send a labeled test lead to see the flow.', '<div style="margin-top:14px"><button class="btn" data-a="test-lead">Send a test lead</button></div>') + '</div>'
    : `<div class="list" data-testid="lead-list"><div class="lrow head"><span></span><span>Shopper</span><span>Source</span><span>Vehicle of interest</span><span>Received</span><span>Status</span></div>${rows || '<div class="empty">No leads match these filters.</div>'}</div>`}`;
}
function draftCard(d, lead, showLead) {
  const held = d.status === 'held_consent'; const open = d.status === 'pending' || held;
  const stat = { pending: ['Waiting for approval', 'new'], held_consent: ['Held: no documented text consent', 'warn'], approved: ['Approved · not delivered yet', 'warn'], scheduled: ['Approved · scheduled ' + fmtDT(d.scheduled_for), 'warn'],
    sending: ['Sending…', ''], sent: ['Sent ' + fmtDT(d.sent_at) + (d.delivery && d.delivery.test ? ' (test outbox)' : ''), 'ok'], rejected: ['Rejected', ''], cancelled: ['Cancelled', ''], expired: ['Expired', 'warn'], failed: ['Delivery failed', 'bad'] }[d.status] || [d.status, ''];
  const f = d.facts && d.facts.unit;
  const src = f ? `<div class="tiny" style="padding:0 18px 10px" data-testid="draft-source">Price and availability source: ${lead && lead.is_test ? 'test data' : 'the dealer website'} · captured ${fmtISO(f.captured_at)}${f.exact ? '' : ' · matched by model (confirm before sending)'}</div>` : `<div class="tiny" style="padding:0 18px 10px" data-testid="draft-source">No matching vehicle found in inventory, so this draft states no price or availability.</div>`;
  const note = d.delivery && d.delivery.note ? `<div class="banner warn" style="margin:0 18px 12px">${esc(d.delivery.note)}${d.delivery.requires_setup ? ' Delivery stays off until a provider is connected.' : ''}</div>` : '';
  return `<div class="card" data-testid="draft-card" data-id="${esc(d.id)}" style="margin-bottom:14px"><div class="draft-head">${chip(d.channel === 'sms' ? 'Text message' : 'Email', '')}${chip(stat[0], stat[1])}${d.kind === 'followup' ? chip('Day ' + d.day + ' follow-up', '') : ''}
    ${lead && lead.is_test ? chip('TEST', 'test') : ''}<span class="grow"></span><span class="tiny">To ${esc(d.to)} · drafted by ${esc(d.drafter)}</span></div>
    ${showLead && lead ? `<div style="padding:12px 18px 0"><a href="#/lead/${esc(d.lead_id)}" style="text-decoration:underline"><b>${esc(lead.first)} ${esc(lead.last)}</b></a> <span class="tiny">· ${esc(lead.source)}</span></div>` : ''}
    <div class="draft-body">${d.channel === 'email' ? `<div class="mail-subj">${esc(d.subject)}</div>` : ''}<div class="mail-text" data-testid="draft-body">${esc(d.body)}</div></div>${src}
    ${held ? `<div class="banner warn" style="margin:0 18px 12px">${esc(d.hold_reason || 'Held')} ${isMgr() ? 'If the shopper gave documented consent, record it on the lead.' : ''}</div>` : (open && d.hold_reason ? `<div class="banner warn" style="margin:0 18px 12px">${esc(d.hold_reason)}</div>` : '')}${note}
    ${open ? `<div class="draft-foot"><button class="btn" data-a="approve" data-d="${esc(d.id)}" data-testid="approve-btn" ${isMgr() && !held ? '' : 'disabled'} title="${isMgr() ? '' : 'Only a manager can approve'}">Approve${d.channel === 'email' ? ' and send' : ''}</button>
      <button class="btn ghost" data-a="edit" data-d="${esc(d.id)}" data-testid="edit-btn">Edit</button>${d.kind === 'first_reply' ? `<button class="btn ghost" data-a="regen" data-d="${esc(d.id)}" data-testid="regen-btn">Redraft</button>` : ''}
      <button class="btn danger" data-a="reject" data-d="${esc(d.id)}" data-testid="reject-btn" ${isMgr() ? '' : 'disabled'}>Reject</button>${isMgr() ? '' : '<span class="tiny">Only a manager approves messages.</span>'}</div>` : ''}</div>`;
}
async function leadView(id) {
  const d = await api('GET', 'leads/' + encodeURIComponent(id));
  const L = d.lead, u = L.unit; S.badges.unread = Math.max(0, S.badges.unread - (L.unread ? 1 : 0));
  const drafts = d.drafts.map(x => draftCard(x, L, false)).join('') || '<div class="card pad dim">No drafts (opted out or nothing to reply to).</div>';
  const tl = [...d.history.map(h => ({ t: h.at, title: HT[h.action] || h.action, sub: '' })), ...d.messages.map(m => ({ t: m.at, title: m.direction === 'in' ? 'Shopper replied' : `${m.channel === 'sms' ? 'Text' : 'Email'} delivered`, sub: m.body.slice(0, 90) }))].sort((a, b) => a.t - b.t);
  const ap = d.appointments.find(a => a.status !== 'cancelled');
  const price = u && (u.advertised_price_with_fees || u.advertised_headline_price);
  return `<div class="lead-grid"><section class="card pad" data-testid="lead-info"><div class="row wrap"><h2 style="font-size:20px">${esc(L.first)} ${esc(L.last)}</h2>${L.is_test ? chip('TEST', 'test') : ''}</div>
    <div class="tiny" style="margin-top:4px">${esc(L.source)} · via ${esc(L.channel_in)} · ${fmtDT(L.created_at)}</div>
    <div class="kv"><span>Email</span><b>${esc(L.email || '–')}</b><span>Phone</span><b>${esc(L.phone || '–')}</b><span>Vehicle</span><b>${esc(vehName(L.vehicle, u))}</b>
      ${u ? `<span>Advertised</span><b>${price ? money(price) : 'not published'}<div class="tiny" style="font-weight:400">${esc(u.status || '')} · stock ${esc(u.stock_number)} · read ${fmtISO(u.captured_at)}${u.match === 'model' ? ' · matched by model' : ''}</div></b>` : `<span>In inventory</span><b>Not found</b>`}
      <span>Timeframe</span><b>${esc(L.timeframe || '–')}</b><span>Trade</span><b>${esc(L.trade || '–')}</b><span>Text consent</span><b>${L.sms_consent ? 'Documented (' + esc(L.sms_consent_source) + ')' : 'None documented'}</b></div>
    ${L.comments ? `<div class="quote">${esc(L.comments)}</div>` : ''}
    <div class="stack" style="margin-top:14px">${L.stopped ? `<div class="banner warn" style="margin:0" data-testid="optout-banner">Shopper opted out. Nothing more can be sent.</div>` : ''}
      <div class="pill-row"><button class="btn ghost sm" data-a="book" data-l="${esc(L.id)}" data-testid="book-btn">${ap ? 'Reschedule visit' : 'Book a visit'}</button><button class="btn ghost sm" data-a="log-reply" data-l="${esc(L.id)}" data-testid="log-reply-btn">Log a reply</button>
      <button class="btn ghost sm" data-a="lead-act" data-act="staff" data-l="${esc(L.id)}">I'll handle this</button>${isMgr() ? `<button class="btn ghost sm" data-a="lead-act" data-act="sold" data-l="${esc(L.id)}">Mark sold</button><button class="btn ghost sm" data-a="consent" data-l="${esc(L.id)}" data-testid="consent-btn">Record text consent</button>` : ''}
      <button class="btn danger sm" data-a="lead-act" data-act="opt_out" data-l="${esc(L.id)}" data-testid="optout-btn">Shopper opted out</button></div></div></section>
    <section>${drafts}${d.messages.length ? `<h3 style="margin:18px 0 10px">Conversation</h3><div class="stack">${d.messages.map(m => `<div class="msg ${m.direction}"><div class="t">${m.direction === 'in' ? 'Shopper' : 'Sent'} · ${esc(m.channel)} · ${fmtDT(m.at)}${m.is_test ? ' · test outbox' : ''}</div>${esc(m.body)}</div>`).join('')}</div>` : ''}</section>
    <aside class="stack"><div class="card pad"><p class="h-eyebrow">Follow-up cadence</p>${d.followups.length ? `<div class="stack" style="gap:8px;margin-top:10px">${d.followups.map(f => `<div class="touch ${esc(f.status)}"><b>Day ${f.day}</b>${esc(f.status)}${f.why ? ' · ' + esc(f.why) : ''}<div class="tiny">${fmtDT(f.due_at)}</div></div>`).join('')}</div><p class="tiny" style="margin-top:8px">Follow-ups are drafted for approval, never auto-sent. They stop when the shopper replies, books, opts out or staff takes over.</p>` : '<p class="tiny">Starts after the first approved email is delivered (Day 1, 3 and 7).</p>'}</div>
      <div class="card pad"><p class="h-eyebrow">Visit</p>${ap ? `<b>${fmtDT(ap.start)}</b><div class="tiny">${esc(ap.status)}</div>` : '<p class="tiny">No visit booked.</p>'}</div>
      <div class="card pad"><p class="h-eyebrow">Activity</p><ul class="hist">${tl.map(h => `<li><b>${esc(h.title)}</b><span>${fmtDT(h.t)}${h.sub ? ' · ' + esc(h.sub) : ''}</span></li>`).join('')}</ul></div></aside></div>`;
}
async function approvalsView() {
  const d = await api('GET', 'drafts?status=' + UI.qf); S.badges.pending = (d.counts.pending || 0) + (d.counts.held_consent || 0);
  const F = [['open', 'Waiting', S.badges.pending], ['scheduled', 'Scheduled', d.counts.scheduled || 0], ['approved', 'Approved, not delivered', d.counts.approved || 0], ['sent', 'Sent', d.counts.sent || 0], ['all', 'All', null]];
  return `<div class="banner" style="margin:0 0 14px" data-testid="rule-banner">Nothing is ever sent without a manager's approval. Messages approved outside 9:00 AM–8:00 PM (store time) are held until the window opens. Texts are held unless the shopper's consent is documented.</div>
  <div class="filters" style="margin-bottom:14px">${F.map(([k, l, n]) => `<button class="fbtn ${UI.qf === k ? 'on' : ''}" data-a="q-f" data-f="${k}" data-testid="qf-${k}">${l}${n != null ? `<span class="n">${n}</span>` : ''}</button>`).join('')}</div>
  ${d.drafts.length ? `<div class="qgrid" data-testid="queue-grid">${d.drafts.map(x => draftCard(x, x.lead, true)).join('')}</div>` : emptyBox(UI.qf === 'open' ? 'Nothing waiting for approval' : 'Nothing here', 'Drafts appear here as soon as a lead arrives.')}`;
}
async function apptsView() {
  const d = await api('GET', 'appointments');
  const rows = d.appointments.map(a => `<div class="appt" data-testid="appt-row"><div><b>${fmtT(a.start, { weekday: 'short', month: 'short', day: 'numeric' })}</b><div class="tiny">${fmtTime(a.start)}</div></div>
    <div><a href="#/lead/${esc(a.lead_id)}" style="text-decoration:underline"><b>${esc(a.lead.first)} ${esc(a.lead.last)}</b></a> ${a.lead.is_test ? chip('TEST', 'test') : ''}<div class="tiny">${esc(a.notes || '')}</div></div>
    <div class="pill-row">${chip(a.status, a.status === 'confirmed' ? 'ok' : a.status === 'pending' ? 'warn' : '')}
    ${a.status === 'pending' && isMgr() ? `<button class="btn ghost sm" data-a="appt-set" data-id="${esc(a.id)}" data-s="confirmed">Confirm</button>` : ''}
    ${['pending', 'confirmed'].includes(a.status) ? `<button class="btn ghost sm" data-a="appt-set" data-id="${esc(a.id)}" data-s="showed">Showed</button><button class="btn ghost sm" data-a="appt-set" data-id="${esc(a.id)}" data-s="no_show">No-show</button><button class="btn ghost sm" data-a="appt-set" data-id="${esc(a.id)}" data-s="cancelled">Cancel</button>` : ''}</div></div>`).join('');
  return d.appointments.length ? `<div class="card" data-testid="appt-list">${rows}</div><p class="tiny" style="margin-top:10px">Book visits from a lead. A salesperson's booking shows as pending until a manager confirms.</p>` : emptyBox('No visits booked yet', 'Open a lead and choose “Book a visit”.');
}
Object.assign(window.DB, { inboxView, leadView, approvalsView, apptsView, draftCard, HT });
})();
