/* Dealer Bot demo: shell, router and core views. */
(() => {
'use strict';
const D = window.DBX; const { $, $$, esc, money, now, fmtTime, fmtDT, fmtDay, ago, dur, vehName, MIN, HR, DAY } = D;
const ICON = {
  inbox: '<path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 2h6l1-2h5"/>',
  queue: '<path d="M9 11l3 3 8-8"/><path d="M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9"/>',
  appts: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  pricing: '<path d="M20.6 13.4L13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  social: '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1"/>',
  results: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  os: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
};
const ic = k => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;
const NAV = [['os', 'Command', 'os'], ['inbox', 'Inbox', 'inbox'], ['queue', 'Approvals', 'queue'], ['appointments', 'Appointments', 'appts'], ['pricing', 'Pricing', 'pricing'], ['social', 'Social', 'social'], ['results', 'Results', 'results'], ['money', 'Money', 'money']];
const SRC_ICO = { CarGurus: 'CG', TrueCar: 'TC', Website: 'W', 'Cars.com': 'C', Autotrader: 'AT', Facebook: 'f' };
const STATUS = l => {
  if (l.drafting) return ['Drafting…', 'new'];
  const sched = D.st.queue.find(q => q.leadId === l.id && q.type === 'reply' && q.status === 'scheduled');
  if (sched) return ['Scheduled ' + fmtTime(sched.scheduledFor), 'warn'];
  return ({ new: ['New', 'new'], drafted: ['Draft ready', 'new'], sent: ['Sent', ''], replied: ['Replied', 'ok'], appointment: ['Appointment', 'ok'], staff: ['Staff handling', ''], sold: ['Sold', 'ok'] }[l.status] || [l.status, '']);
};
const chip = (t, c = '') => `<span class="chip ${c}"><span class="d"></span>${esc(t)}</span>`;
const pendingCount = () => D.st ? D.st.queue.filter(q => q.status === 'pending').length : 0;
const unreadCount = () => D.st ? D.st.leads.filter(l => l.unread).length : 0;
const simText = () => D.isDemo() ? `${D.storeName()} · simulated data · names fictional` : `${D.storeName()} · Prices: real public data · Inbox, social, appointments & metrics: Simulated until your lead sources are connected · names fictional`;

/* ---------------- toasts & modal ---------------- */
function toast(title, sub, href) {
  const box = $('#toasts'); if (!box) return; const el = document.createElement('div'); el.className = 'toast'; el.setAttribute('data-testid', 'toast'); el.setAttribute('role', 'status');
  el.innerHTML = `<span class="wdot" style="margin-top:5px"></span><div><b>${esc(title)}</b>${sub ? `<span class="dim">${esc(sub)}</span>` : ''}</div>`;
  el.onclick = () => { if (href) location.hash = href; el.remove(); }; box.appendChild(el); setTimeout(() => el.remove(), 5200);
}
let modalClose = null;
function modal(title, body, foot, onMount) {
  closeModal(); const w = document.createElement('div'); w.className = 'scrim'; w.id = 'scrim';
  w.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="mh"><h3>${esc(title)}</h3><button class="x" data-a="close-modal" aria-label="Close">✕</button></div><div class="mb">${body}</div>${foot ? `<div class="mf">${foot}</div>` : ''}</div>`;
  w.addEventListener('click', e => { if (e.target === w) closeModal(); }); document.body.appendChild(w); if (onMount) onMount(w); const f = w.querySelector('input,textarea,select'); if (f && innerWidth > 900) f.focus();
}
function closeModal() { const w = $('#scrim'); if (w) w.remove(); }

/* ---------------- shell ---------------- */
D.menuTenants = () => D.tenants.filter(t => t.kind === 'demo' || t.id === D.T.id || t.origin === 'local' || (D.meta.localTenants || []).some(x => x.id === t.id) || new URLSearchParams(location.search).get('all') === '1');
function shell() {
  const r = route(); const cur = r[0] === 'lead' ? 'inbox' : r[0];
  const tSel = D.menuTenants().map(t => `<option value="${esc(t.id)}" ${t.id === D.T.id ? 'selected' : ''}>${esc(t.name)}${t.kind === 'demo' ? ' (demo)' : ''}</option>`).join('');
  const badge = k => k === 'inbox' ? (unreadCount() ? `<span class="badge" data-testid="badge-inbox">${unreadCount()}</span>` : '') : k === 'queue' ? (pendingCount() ? `<span class="badge" data-testid="badge-queue">${pendingCount()}</span>` : '') : '';
  const clock = D.meta.clockOffset ? `Demo clock ${fmtTime(now())}` : `Live ${fmtTime(now())}`;
  return `<div class="shell">
  <aside class="side"><a class="wordmark" href="../" aria-label="Dealer Bot home"><span class="wdot"></span>Dealer Bot</a>
    <nav class="nav" aria-label="App">${NAV.map(([k, lab, i]) => `<a href="#/${k}" class="${cur === k ? 'on' : ''}" data-testid="nav-${k}">${ic(i)}${lab}${badge(k)}</a>`).join('')}</nav>
    <div class="me"><div class="row"><span class="av">${D.meta.role === 'manager' ? 'ML' : 'JC'}</span><div><b>${D.meta.role === 'manager' ? 'Morgan Lee' : 'Jamie Cole'}</b><div class="tiny">${D.meta.role === 'manager' ? 'Manager' : 'Salesperson'} · ${esc(D.storeName())}</div></div></div>
      <div class="row" style="margin-top:10px"><button class="btn ghost sm grow" data-a="switch-role" data-testid="switch-role">Switch to ${D.meta.role === 'manager' ? 'Salesperson' : 'Manager'}</button></div>
      <div class="row" style="margin-top:8px"><button class="btn ghost sm grow" data-a="signout">Sign out</button></div></div>
  </aside>
  <div class="main">
    <header class="topbar"><button class="btn ghost sm mobile-only" data-a="menu" aria-label="Menu" data-testid="menu-btn" style="padding:0 9px">${ic('menu').replace('<svg', '<svg width="20" height="20" style="stroke:#fff;fill:none;stroke-width:1.8"')}</button>
      <h1 id="title">${esc(TITLES[cur] || '')}</h1><span class="sp"></span>
      <select class="inp desk-only" style="width:auto;min-height:34px;padding:4px 10px;font-size:13px" data-in="tenant" aria-label="Store" data-testid="tenant-switch">${tSel}<option value="__new">+ Add a dealership…</option></select>
      <button class="clockbtn desk-only" data-a="clock" data-testid="clock-btn" title="Cycle demo clock to test the 9 AM–8 PM send window">${esc(clock)}</button>
      <button class="btn ghost sm desk-only" data-a="reset" data-testid="reset-btn">Reset demo</button>
    </header>
    <div style="padding:6px 24px;border-bottom:1px solid var(--hair);display:flex;gap:8px;align-items:center;flex-wrap:wrap" class="simstrip"><span class="simlabel" data-testid="sim-label">${esc(simText())}</span><span class="tiny desk-only">${D.meta.role === 'manager' ? 'Signed in as Manager' : 'Signed in as Salesperson · pricing & marketing approvals need a manager'}</span></div>
    <main class="view" id="view"></main>
  </div></div>
  <nav class="tabbar" aria-label="App tabs">${NAV.map(([k, lab, i]) => `<a href="#/${k}" class="${cur === k ? 'on' : ''}" data-testid="tab-${k}">${ic(i)}${lab === 'Appointments' ? 'Appts' : lab}${badge(k)}</a>`).join('')}</nav>`;
}
const TITLES = { os: 'Command center', inbox: 'Leads inbox', queue: 'Approval queue', appointments: 'Appointments', pricing: 'Pricing tools', social: 'Social marketing', results: 'Results', lead: 'Lead' };
function route() { const h = (location.hash || '#/os').replace(/^#\/?/, ''); return h.split('/'); }

/* ---------------- login ---------------- */
function loginView() {
  const qt = new URLSearchParams(location.search).get('tenant'); const tt = qt && D.tenants.find(t => t.id === qt);
  return `<div class="login"><div class="topl"><a class="wordmark" href="../"><span class="wdot"></span>Dealer Bot</a><span class="simlabel">Example Motors · simulated data · names fictional</span></div>
  <form class="login-card" data-form="login" autocomplete="off">
    <p class="h-eyebrow" style="margin:0 0 8px">Demo workspace</p>
    <h1>Sign in</h1><p class="dim" style="margin:0 0 22px">${tt ? `Opening <b style="color:#fff">${esc(tt.name)}</b>` : 'Try Dealer Bot end to end. No real authentication.'}</p>
    <div class="field"><label class="lab" for="lg-email">Work email</label><input class="inp" id="lg-email" name="email" value="manager@example-motors.com" data-testid="login-email"></div>
    <div class="field"><label class="lab" for="lg-pw">Password</label><input class="inp" id="lg-pw" name="pw" type="password" value="demo-password" data-testid="login-password"><div class="tiny" style="margin-top:6px">Any password works in the demo.</div></div>
    <div class="field"><span class="lab">Role</span><div class="seg" role="group" aria-label="Role"><button type="button" class="${D.meta.role === 'manager' ? 'on' : ''}" data-a="login-role" data-role="manager" data-testid="role-manager">Manager</button><button type="button" class="${D.meta.role === 'sales' ? 'on' : ''}" data-a="login-role" data-role="sales" data-testid="role-sales">Salesperson</button></div></div>
    <button class="btn" type="submit" data-testid="signin-btn">Sign in</button>
    <button class="btn ghost" type="button" data-a="onboard" data-testid="get-started" style="width:100%;min-height:46px;margin-top:10px">Get started with your dealership</button>
    <p class="tiny" style="text-align:center;margin:16px 0 0">Simulated demo. Nothing is sent, posted or charged.</p>
  </form></div>`;
}

/* ---------------- inbox ---------------- */
let inboxF = { q: '', f: 'all', src: 'all' };
function inboxView() {
  const L = D.st.leads; const cnt = f => L.filter(l => match(l, f)).length;
  const match = (l, f) => f === 'all' || (f === 'unread' ? l.unread : f === 'new' ? (l.status === 'new' || l.drafting) : l.status === f);
  const q = inboxF.q.toLowerCase();
  const rows = L.filter(l => match(l, inboxF.f) && (inboxF.src === 'all' || l.source === inboxF.src) &&
    (!q || `${l.first} ${l.last} ${l.email} ${l.source} ${vehName(D.unitOf(l.stock))} ${l.stock}`.toLowerCase().includes(q)));
  const F = [['all', 'All'], ['unread', 'Unread'], ['new', 'New'], ['drafted', 'Draft ready'], ['sent', 'Sent'], ['replied', 'Replied'], ['appointment', 'Appointment'], ['staff', 'Staff handling']];
  const srcs = [...new Set(L.map(l => l.source))].sort();
  return `<div class="toolbar"><input class="inp search" type="search" placeholder="Search name, vehicle, stock #" value="${esc(inboxF.q)}" data-in="inbox-q" data-testid="inbox-search" aria-label="Search leads">
    <select class="inp" style="width:auto" data-in="inbox-src" aria-label="Source" data-testid="inbox-source"><option value="all">All sources</option>${srcs.map(s => `<option ${inboxF.src === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>
    <button class="btn" data-a="sim-lead" data-testid="simulate-lead">＋ Simulate new lead</button></div>
  <div class="filters" style="margin-bottom:14px" role="tablist">${F.map(([k, lab]) => `<button class="fbtn ${inboxF.f === k ? 'on' : ''}" data-a="inbox-f" data-f="${k}" data-testid="filter-${k}">${lab}<span class="n">${cnt(k)}</span></button>`).join('')}</div>
  <div class="list" data-testid="lead-list"><div class="lrow head"><span></span><span>Shopper</span><span>Source</span><span>Vehicle of interest</span><span>Received</span><span>Status</span></div>
  ${rows.map(l => { const [s, c] = STATUS(l); const u = D.unitOf(l.stock); return `<a class="lrow ${l.unread ? 'unread' : ''} ${l.flash ? 'flash' : ''}" href="#/lead/${l.id}" data-testid="lead-row" data-id="${l.id}">
    <span class="c-u">${l.unread ? '<span class="udot" title="Unread"></span>' : ''}</span>
    <span class="c-n"><b>${esc(l.first)} ${esc(l.last)}</b><div class="sub">${esc(l.email)}<span class="mobile-only"> · ${esc(l.source)} · ${ago(l.receivedAt)}</span></div></span>
    <span class="c-src src"><span class="sico">${SRC_ICO[l.source] || '•'}</span>${esc(l.source)}</span>
    <span class="c-v">${esc(vehName(u))}${u && u.cond === 'Used' ? ' · Used' : ''}</span>
    <span class="c-t num dim">${fmtTime(l.receivedAt)}<div class="tiny">${ago(l.receivedAt)}</div></span>
    <span class="c-s">${chip(s, c)}</span></a>`; }).join('') || '<div class="empty">No leads match these filters.</div>'}</div>`;
}

/* ---------------- lead detail ---------------- */
let leadUI = { editing: false };
function leadView(id) {
  const l = D.leadOf(id); if (!l) return `<div class="empty">Lead not found. <a href="#/inbox">Back to inbox</a></div>`;
  if (l.unread) { l.unread = false; D.saveSt(); setTimeout(updateBadges, 0); }
  const u = D.unitOf(l.stock); const q = D.st.queue.find(x => x.leadId === l.id && x.type === 'reply' && x.status === 'pending');
  const held = D.st.queue.find(x => x.leadId === l.id && x.type === 'reply' && x.status === 'scheduled');
  const sentQ = D.st.queue.find(x => x.leadId === l.id && x.type === 'reply' && x.status === 'sent');
  const cs = D.cues(l); const appt = D.st.appts.find(a => a.leadId === l.id && a.status !== 'cancelled');
  const left = `<div class="c-left col">
    <section class="card pad"><p class="h-eyebrow">Shopper</p><h2 style="font-size:24px;margin-top:6px" data-testid="lead-name">${esc(l.first)} ${esc(l.last)}</h2>
      <div class="tiny">${esc(l.source)} · ${esc(l.service)} · ${fmtDT(l.receivedAt)}</div>
      <div class="kv"><span>Email</span><div>${esc(l.email)}</div><span>Phone</span><div>${esc(l.phone)}${l.pref === 'evening' ? ' · evenings' : ''}</div><span>Timeframe</span><div>${esc(l.timeframe || '—')}</div><span>Language</span><div>${l.lang === 'es' ? 'Spanish' : 'English'}</div>${l.trade ? `<span>Trade-in</span><div>${esc(l.trade)}</div>` : ''}</div>
      <div class="quote">“${esc(l.comments)}”</div>
      <div class="flags" data-testid="consent-flags">${l.sms ? chip('SMS consent documented', 'ok') : chip('SMS consent not documented', 'warn')}${chip('Email OK · opt-out in every email', 'ok')}${chip('Not on do-not-contact list', 'ok')}</div>
    </section>
    <section class="card pad"><p class="h-eyebrow">Vehicle of interest</p><h3 style="font-size:19px;margin-top:6px">${esc(vehName(u))}</h3>
      <div class="tiny">${u ? `${esc(u.color)} · ${u.cond} · Stock ${u.stock} · VIN ${u.vin}` : ''}</div>
      <div class="kv"><span>Advertised</span><div class="num">${u ? money(u.price) : '–'}${u && u.was ? ` <span class="tiny">(was ${money(u.was)})</span>` : ''}</div><span>Inventory</span><div>In stock · checked ${fmtTime(now())}</div>${u && u.cond === 'Used' ? `<span>Mileage</span><div>${u.miles.toLocaleString()} mi</div>` : ''}</div>
      <p class="tiny" style="margin:10px 0 0">Example inventory · simulated</p></section></div>`;
  let mid;
  if (q) {
    const e = leadUI.editing;
    mid = `<section class="card" data-testid="draft-card"><div class="draft-head"><p class="h-eyebrow" style="margin:0">AI-drafted first reply</p>${chip('Waiting for approval', 'new')}
      <span class="grow"></span><div class="seg" role="group" aria-label="Tone">${[['friendly', 'Friendly'], ['concise', 'Concise'], ['spanish', 'Spanish']].map(([k, lab]) => `<button class="${q.tone === k ? 'on' : ''}" data-a="tone" data-tone="${k}" data-q="${q.id}" data-testid="tone-${k}">${lab}</button>`).join('')}</div></div>
      <div class="flags" style="padding:12px 18px 0;margin:0">${cs.map(c => chip(D.CUE_LABEL[c] || c)).join('')}</div>
      <div class="draft-body">${e ? `<label class="lab">Subject</label><input class="inp" data-in="q-subject" data-q="${q.id}" value="${esc(q.subject)}" data-testid="edit-subject"><label class="lab" style="margin-top:10px">Email</label><textarea class="inp" data-in="q-body" data-q="${q.id}" rows="12" data-testid="edit-body">${esc(q.body)}</textarea>`
        : `<div class="mail-subj" data-testid="draft-subject">${esc(q.subject)}</div><div class="mail-text" data-testid="draft-body">${esc(q.body)}</div>`}
        <div class="smsbox"><div class="tiny" style="margin-bottom:4px">SMS version ${l.sms ? '· will send with the email' : '· held: no documented text consent'}</div>${esc(q.sms || '')}</div></div>
      <div class="checks"><div><span class="ck">✓</span>Inventory: stock ${esc(l.stock)} in stock · checked ${fmtTime(now())}</div><div><span class="ck">✓</span>Doesn't repeat the CRM auto-response · no price quoted without a source</div>
        <div><span class="ck ${D.inWindow(now()) ? '' : 'no'}">${D.inWindow(now()) ? '✓' : '!'}</span>${D.inWindow(now()) ? 'Send window open (9:00 a.m.–8:00 p.m.)' : `Outside the send window. Approving schedules it for ${fmtTime(D.nextOpen(now()))}.`}</div>
        <div><span class="ck ${l.sms ? '' : 'no'}">${l.sms ? '✓' : '–'}</span>${l.sms ? 'SMS consent documented' : 'SMS held: consent not documented'}</div></div>
      <div class="draft-foot"><button class="btn ghost sm" data-a="edit-toggle" data-testid="edit-btn">${e ? 'Done editing' : 'Edit'}</button><button class="btn ghost sm" data-a="regen" data-q="${q.id}" data-testid="regen-btn">Regenerate</button><button class="btn danger sm" data-a="reject" data-q="${q.id}" data-testid="reject-btn">Reject</button>
        <span class="tiny grow" style="min-width:120px">Nothing sends without approval</span><button class="btn" data-a="approve" data-q="${q.id}" data-testid="approve-send-btn">Approve &amp; send</button></div></section>`;
  } else if (l.drafting) {
    mid = `<section class="card pad" data-testid="drafting"><p class="h-eyebrow">AI-drafted first reply</p><h3 style="margin-top:10px">Drafting a personal reply…</h3><p class="dim">Reading the lead, checking stock ${esc(l.stock)} and the send window.</p></section>`;
  } else {
    const rs = sentQ && sentQ.responseSec != null ? sentQ.responseSec : (l.firstResponseAt ? (l.firstResponseAt - l.receivedAt) / 1000 : null);
    const next = l.cadence.find(c => c.status === 'scheduled');
    mid = `<section class="card" data-testid="lead-status-card"><div class="draft-head"><p class="h-eyebrow" style="margin:0">First response</p>${held ? chip('Scheduled ' + fmtTime(held.scheduledFor), 'warn') : rs != null ? chip('Sent', 'ok') : chip('No reply drafted', '')}</div>
      ${held ? `<div class="banner warn" style="margin-top:14px" data-testid="scheduled-banner">Approved by ${esc(held.approvedBy)}. Scheduled ${fmtTime(held.scheduledFor)}: outside the 9:00 a.m.–8:00 p.m. send window, so it's held until the window opens.</div>` : ''}
      ${rs != null ? `<div class="banner" style="margin-top:14px" data-testid="response-time">Sent ${dur(rs)} after the lead arrived${sentQ ? ` · approved by ${esc(sentQ.approvedBy)}` : ''}</div>` : ''}
      ${sentQ ? `<div class="draft-body" style="padding-top:0"><div class="mail-subj">${esc(sentQ.subject)}</div><div class="mail-text" style="max-height:180px;overflow:auto">${esc(sentQ.body)}</div></div>` : ''}
      ${!held && rs == null ? `<div class="draft-body"><p class="dim">This lead has no pending draft.</p><button class="btn sm" data-a="redraft" data-l="${l.id}" data-testid="redraft-btn">Draft a reply</button></div>` : ''}
      <div class="draft-foot">
        ${!['replied', 'appointment', 'sold'].includes(l.status) && rs != null ? `<button class="btn ghost sm" data-a="cust-reply" data-l="${l.id}" data-testid="sim-reply-btn">Simulate customer reply</button>` : ''}
        ${next ? `<button class="btn ghost sm" data-a="next-touch" data-l="${l.id}" data-testid="next-touch-btn">Draft Day ${next.day} follow-up now</button>` : ''}
        <button class="btn ${l.status === 'replied' ? '' : 'ghost'} sm" data-a="book" data-l="${l.id}" data-testid="book-btn">${appt ? 'Reschedule test drive' : 'Book test drive'}</button>
        ${l.status !== 'staff' ? `<button class="btn ghost sm" data-a="staff" data-l="${l.id}">Mark staff handling</button>` : ''}
        ${l.status !== 'sold' ? `<button class="btn ghost sm" data-a="sold" data-l="${l.id}" data-testid="sold-btn">Mark sold</button>` : ''}
      </div>
      ${l.messages.length ? `<div class="draft-body" style="border-top:1px solid var(--hair)"><p class="h-eyebrow">Conversation</p>${l.messages.map(m => `<div class="smsbox" style="${m.dir === 'in' ? '' : 'margin-left:auto;border-radius:16px 16px 5px 16px'}" data-testid="msg-in"><div class="tiny">${m.dir === 'in' ? esc(l.first) : 'You'} · ${fmtDT(m.t)}</div>${esc(m.text)}</div>`).join('')}
        ${l.status === 'replied' ? `<div class="banner" style="margin:12px 0 0">Customer replied, so scheduled follow-ups stopped. Next step: book the test drive.</div>` : ''}</div>` : ''}
      ${appt ? `<div class="banner" style="margin-top:0" data-testid="appt-banner">Test drive ${appt.status} · ${fmtDT(appt.start)} · reminder: ${esc(reminderText(appt))}</div>` : ''}
    </section>`;
  }
  const cad = l.cadence.length ? `<div class="cad" data-testid="cadence">${l.cadence.map(c => `<div class="touch ${c.status}" data-testid="touch-${c.day}"><b>${esc(c.label)}</b>${c.status === 'sent' ? 'Sent ' + fmtDT(c.sentAt || c.due) : c.status === 'drafted' ? 'Draft in approval queue' : c.status === 'stopped' ? 'Stopped · ' + esc(c.why || '') : 'Scheduled ' + fmtDay(c.due)}</div>`).join('')}</div>
    <p class="tiny" style="margin:8px 0 0">Pilot default cadence (Day 0/1/3/7). Every touch waits for approval. Stops on reply, staff takeover, opt-out, appointment set, or sold/lost. After Day 7 the lead returns to your CRM's long-term follow-up.</p>` : '<p class="tiny" style="margin-top:10px">The follow-up schedule starts when the first reply is sent.</p>';
  const right = `<aside class="col"><section class="card pad"><p class="h-eyebrow">Follow-up schedule</p>${cad}</section>
    <section class="card pad"><p class="h-eyebrow">Lead history</p><ol class="hist" data-testid="history">${[...l.history].sort((a, b) => a.t - b.t).map(h => `<li class="${['sent', 'draft', 'appt'].includes(h.k) ? 'hi' : h.k === 'in' ? 'in' : ''}"><b>${esc(h.title)}</b><span>${fmtDT(h.t)}${h.sub ? ' · ' + esc(h.sub) : ''}</span></li>`).join('')}</ol></section></aside>`;
  return `<p style="margin:0 0 14px"><a href="#/inbox" class="dim" style="text-decoration:none">‹ Inbox</a></p><div class="lead-grid">${left}${mid}${right}</div>`;
}
const reminderText = a => a.reminder === 'sent' ? 'sent' : a.reminder === 'queued' ? 'in approval queue' : a.status === 'pending' ? 'after confirmation' : 'scheduled for the day before, 6:00 PM (needs approval)';

/* ---------------- approval queue ---------------- */
let queueF = 'all';
const QTYPE = { reply: 'Reply', followup: 'Follow-up', 'price-drop': 'Price-drop alert', 'price-match': 'Price-match', social: 'Social post', review: 'Review reply', reminder: 'Reminder' };
function queueView() {
  const all = D.st.queue; const pend = all.filter(q => q.status === 'pending');
  const grp = { all: () => true, replies: q => q.type === 'reply', followups: q => ['followup', 'reminder'].includes(q.type), price: q => ['price-drop', 'price-match'].includes(q.type), marketing: q => ['social', 'review'].includes(q.type) };
  const list = pend.filter(grp[queueF]); const sel = D.meta.queueSel.filter(id => list.some(q => q.id === id && D.canApprove(q)));
  const sched = all.filter(q => q.status === 'scheduled'); const sent = all.filter(q => q.status === 'sent').sort((a, b) => b.sentAt - a.sentAt).slice(0, 6);
  const F = [['all', 'All'], ['replies', 'Replies'], ['followups', 'Follow-ups'], ['price', 'Pricing'], ['marketing', 'Social & reviews']];
  return `<div class="row wrap" style="margin-bottom:14px;gap:14px"><div><div class="headline" data-testid="queue-counter">${pend.length} to review</div><div class="dim small">${sched.length} scheduled · ${D.st.stats.sent} sent · ${D.st.stats.rejected} rejected · nothing sends without approval</div></div><span class="grow"></span>
    <label class="row small" style="cursor:pointer"><input type="checkbox" class="cb" data-a="sel-all" ${sel.length && sel.length === list.filter(D.canApprove).length ? 'checked' : ''} data-testid="select-all"> Select all</label>
    <button class="btn" data-a="batch" ${sel.length ? '' : 'disabled'} data-testid="batch-approve">Approve selected (${sel.length})</button></div>
    <div class="filters" style="margin-bottom:14px">${F.map(([k, lab]) => `<button class="fbtn ${queueF === k ? 'on' : ''}" data-a="queue-f" data-f="${k}">${lab}<span class="n">${pend.filter(grp[k]).length}</span></button>`).join('')}</div>
    ${!D.inWindow(now()) ? `<div class="banner warn" style="margin:0 0 14px" data-testid="window-banner">It's ${fmtTime(now())}, outside the 9:00 a.m.–8:00 p.m. send window. Approved customer messages will be scheduled for ${fmtTime(D.nextOpen(now()))}.</div>` : ''}
    <div class="qgrid" data-testid="queue-list">${list.map(q => qcard(q, sel.includes(q.id))).join('') || '<div class="card empty" data-testid="queue-empty">All caught up. New drafts appear here for approval.</div>'}</div>
    ${sched.length ? `<div class="section"><div class="sh"><h2>Scheduled</h2><span class="dim small">Approved, waiting for the send window</span></div><div class="list">${sched.map(q => `<div class="appt" data-testid="scheduled-item"><span>${chip('Scheduled ' + fmtTime(q.scheduledFor), 'warn')}</span><span><b>${esc(q.title)}</b><div class="tiny">${esc(q.subject || '')}</div></span><span class="tiny">${fmtDT(q.scheduledFor)}</span></div>`).join('')}</div></div>` : ''}
    ${sent.length ? `<div class="section"><div class="sh"><h2>Recently sent</h2><span class="dim small">Simulated · logged to lead history</span></div><div class="list">${sent.map(q => `<div class="appt"><span>${chip(QTYPE[q.type] || q.type, 'ok')}</span><span><b>${esc(q.title)}</b><div class="tiny">${esc(q.subject || (q.body || '').slice(0, 80))}</div></span><span class="tiny">${fmtDT(q.sentAt)}</span></div>`).join('')}</div></div>` : ''}`;
}
function qcard(q, selected) {
  const ok = D.canApprove(q); const l = D.leadOf(q.leadId);
  return `<article class="card qcard ${selected ? 'sel' : ''}" data-testid="queue-card" data-id="${q.id}" data-type="${q.type}">
    <div class="qh"><input type="checkbox" class="cb" data-a="sel" data-q="${q.id}" ${selected ? 'checked' : ''} ${ok ? '' : 'disabled'} aria-label="Select"> ${chip(QTYPE[q.type] || q.type, q.type === 'price-match' ? 'warn' : 'new')}<span class="grow"></span><span class="tiny">${ago(q.createdAt)}</span></div>
    <div class="qb"><b style="font-size:15px">${esc(q.title)}</b>${l ? `<div class="tiny">To ${esc(l.email)}${q.type !== 'price-match' ? ` · email${q.sms ? (l.sms ? ' + SMS' : ' (SMS held: no consent)') : ''}` : ''}</div>` : ''}
      ${q.subject ? `<div style="font-weight:600;margin-top:8px">${esc(q.subject)}</div>` : ''}<div class="mail-text" style="margin-top:6px">${esc(q.body)}</div>${q.edited || q.body !== q.orig ? '<div class="tiny" style="margin-top:6px">Edited</div>' : ''}</div>
    <div class="qf"><button class="btn sm" data-a="approve" data-q="${q.id}" ${ok ? '' : 'disabled title="Manager approval required"'} data-testid="q-approve">Approve</button><button class="btn ghost sm" data-a="q-edit" data-q="${q.id}" data-testid="q-edit">Edit</button><button class="btn danger sm" data-a="reject" data-q="${q.id}" ${ok ? '' : 'disabled'} data-testid="q-reject">Reject</button>
      ${l ? `<a class="tiny" href="#/lead/${l.id}" style="margin-left:auto">Open lead ›</a>` : ''}${ok ? '' : '<span class="tiny" style="width:100%">Manager approval required</span>'}</div></article>`;
}

/* ---------------- appointments ---------------- */
let apptUI = { day: 0 };
const SLOT_HOURS = [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19];
function dayStart(offset) { const d = new Date(now()); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + offset); return d.getTime(); }
function slotGrid(dayOff, selected, testPrefix = 'slot') {
  const ds = dayStart(dayOff); const t = now();
  return `<div class="slots">${SLOT_HOURS.map(h => { const s = ds + h * HR; const a = D.st.appts.find(a => a.status !== 'cancelled' && a.start === s); const l = a && D.leadOf(a.leadId);
    const past = s < t; const cls = a ? 'taken' : past ? 'past' : (selected === s ? 'on' : '');
    return `<button class="slot ${cls}" ${a || past ? (a ? `data-a="appt-open" data-appt="${a.id}"` : 'disabled') : `data-a="pick-slot" data-s="${s}"`} data-testid="${testPrefix}"><b>${fmtTime(s)}</b>${a ? esc(l ? l.first + ' ' + l.last[0] + '.' : 'Booked') : past ? 'Past' : 'Open'}</button>`; }).join('')}</div>`;
}
function dayChips(sel, act = 'appt-day') { return `<div class="days" role="tablist">${Array.from({ length: 7 }, (_, i) => { const ds = dayStart(i); const n = D.st.appts.filter(a => a.status !== 'cancelled' && a.start >= ds && a.start < ds + DAY).length;
  return `<button class="day ${sel === i ? 'on' : ''}" data-a="${act}" data-d="${i}" data-testid="day-${i}"><span>${new Date(ds).toLocaleDateString('en-US', { weekday: 'short' })}</span><b>${new Date(ds).getDate()}</b><span class="cnt">${n ? n + ' booked' : '—'}</span></button>`; }).join('')}</div>`; }
function apptsView() {
  const up = D.st.appts.filter(a => a.status !== 'cancelled').sort((a, b) => a.start - b.start);
  return `<div class="row wrap" style="margin-bottom:14px"><div><div class="headline">Test drives</div><div class="dim small">Pick an open slot to book · simulated calendar</div></div></div>
    <section class="card pad">${dayChips(apptUI.day)}${slotGrid(apptUI.day, null)}</section>
    <div class="section"><div class="sh"><h2>Upcoming</h2><span class="dim small">${up.length} appointments</span></div>
    <div class="list" data-testid="appt-list">${up.map(a => { const l = D.leadOf(a.leadId); const u = l && D.unitOf(l.stock);
      return `<div class="appt" data-testid="appt-row" data-id="${a.id}"><span><b class="num">${fmtDT(a.start)}</b></span><span><b>${esc(l ? l.first + ' ' + l.last : '')}</b> · ${esc(vehName(u))}<div class="tiny">${chip(a.status === 'confirmed' ? 'Confirmed' : a.status === 'showed' ? 'Showed' : 'Pending confirmation', a.status === 'pending' ? 'warn' : 'ok')} <span data-testid="reminder-status">Reminder: ${esc(reminderText(a))}</span></div></span>
        <span class="row wrap">${a.status === 'pending' ? `<button class="btn sm" data-a="appt-confirm" data-appt="${a.id}" data-testid="appt-confirm">Confirm</button>` : ''}<button class="btn ghost sm" data-a="appt-resched" data-appt="${a.id}" data-testid="appt-resched">Reschedule</button>${a.reminder !== 'sent' && a.reminder !== 'queued' && a.status !== 'pending' ? `<button class="btn ghost sm" data-a="appt-remind" data-appt="${a.id}" data-testid="appt-remind">Draft reminder</button>` : ''}${a.status !== 'showed' && a.start < now() + DAY ? `<button class="btn ghost sm" data-a="appt-showed" data-appt="${a.id}">Mark showed</button>` : ''}</span></div>`; }).join('') || '<div class="empty">No appointments yet.</div>'}</div></div>`;
}
let pick = { lead: null, day: 1, slot: null, appt: null };
function bookModal(leadId, apptId) {
  const a = apptId && D.st.appts.find(x => x.id === apptId); pick = { lead: leadId || (a && a.leadId) || null, day: 1, slot: null, appt: apptId || null };
  renderBook();
}
function renderBook() {
  const cands = D.st.leads.filter(l => !['sold'].includes(l.status)).sort((a, b) => (b.status === 'replied') - (a.status === 'replied'));
  const l = pick.lead && D.leadOf(pick.lead);
  const body = `${pick.appt ? '' : `<label class="lab">Shopper</label><select class="inp" data-in="pick-lead" data-testid="pick-lead">${pick.lead ? '' : '<option value="">Choose a shopper…</option>'}${cands.map(c => `<option value="${c.id}" ${c.id === pick.lead ? 'selected' : ''}>${esc(c.first + ' ' + c.last)} · ${esc(vehName(D.unitOf(c.stock)))}${c.status === 'replied' ? ' · replied' : ''}</option>`).join('')}</select>`}
    ${l ? `<p class="dim small" style="margin:10px 0">${esc(l.first)} ${esc(l.last)} · ${esc(vehName(D.unitOf(l.stock)))}</p>` : ''}
    <div style="margin-top:12px">${dayChips(pick.day, 'pick-day')}</div>${slotGrid(pick.day, pick.slot, 'pick-slot')}
    <p class="tiny" style="margin:12px 0 0">A confirmation goes to the approval queue style flow: reminder drafted the day before at 6:00 PM, waiting for approval.</p>`;
  const foot = `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="book-confirm" ${pick.slot && pick.lead ? '' : 'disabled'} data-testid="book-confirm">${pick.appt ? 'Reschedule' : 'Confirm test drive'}${pick.slot ? ' · ' + fmtDT(pick.slot) : ''}</button>`;
  const open = $('#scrim'); const title = pick.appt ? 'Reschedule test drive' : 'Book test drive';
  if (open) { open.querySelector('.mb').innerHTML = body; open.querySelector('.mf').innerHTML = foot; } else modal(title, body, foot);
}

Object.assign(D, { ICON, ic, chip, toast, modal, closeModal, shell, route, loginView, inboxView, leadView, queueView, apptsView, bookModal, renderBook, TITLES, QTYPE,
  reminderText, simText, pendingCount, unreadCount, updateBadges, dayStart });
Object.defineProperties(D, { inboxF: { get: () => inboxF, configurable: true }, leadUI: { get: () => leadUI, configurable: true }, apptUI: { get: () => apptUI, configurable: true }, pick: { get: () => pick, configurable: true }, queueF: { get: () => queueF, set: v => { queueF = v; }, configurable: true } });
function updateBadges() { if (D.renderShellBadges) D.renderShellBadges(); }
})();
