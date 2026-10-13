/* Dealer Bot demo: boot, tenants, router, events. */
(() => {
'use strict';
const D = window.DBX; const { $, $$, esc, money, now, fmtTime, fmtDT, vehName, HR, DAY } = D;
const API = new URL('../api/', location.href).href;
D.API = API;
async function getJSON(url, ms = 4000) { const c = new AbortController(); const t = setTimeout(() => c.abort(), ms);
  try { const r = await fetch(url, { signal: c.signal, headers: { Accept: 'application/json' } }); if (!r.ok) throw new Error(r.status); const ct = r.headers.get('content-type') || '';
    if (!ct.includes('json')) throw new Error('not json'); return await r.json(); } finally { clearTimeout(t); } }
D.getJSON = getJSON;

async function loadTenants() {
  let base = []; try { base = (await getJSON('data/tenants.json')).tenants || []; } catch (e) { console.warn('tenants.json', e); }
  let api = []; D.apiUp = false;
  try { const j = await getJSON(API + 'tenants', 3000); api = Array.isArray(j) ? j : (j.tenants || []); D.apiUp = true; } catch { /* backend optional */ }
  const map = new Map(); for (const t of base) map.set(t.id, { ...t, origin: 'config' });
  for (const t of api) { if (!t || !t.id) continue; const prev = map.get(t.id) || {}; map.set(t.id, D.normalizeTenant ? D.normalizeTenant({ ...prev, ...t, origin: 'api' }) : { ...prev, ...t, origin: 'api' }); }
  for (const t of D.meta.localTenants || []) if (!map.has(t.id)) map.set(t.id, D.normalizeTenant ? D.normalizeTenant({ ...t }) : { ...t });
  if (!map.has(D.DEMO_ID)) map.set(D.DEMO_ID, { id: D.DEMO_ID, name: 'Example Motors', kind: 'demo', brands: ['Chevrolet'], competitors: [], origin: 'builtin' });
  D.tenants = [...map.values()].sort((a, b) => (a.kind === 'demo' ? -1 : b.kind === 'demo' ? 1 : 0));
}
function selectTenant(id) {
  const t = D.tenants.find(x => x.id === id) || D.tenants.find(x => x.id === D.DEMO_ID); D.T = t; D.meta.tenantId = t.id; D.saveMeta();
  const saved = D.load(D.PREFIX + 'state:' + t.id);
  D.st = saved && saved.v === 2 ? saved : D.seedState(t); D.saveSt();
  D.live = { status: 'idle', data: null, error: null };
  const u = new URL(location.href); if (u.searchParams.get('tenant') !== t.id) { u.searchParams.set('tenant', t.id); history.replaceState(null, '', u.pathname + u.search + u.hash); }
}
D.selectTenant = selectTenant;

/* ---------------- render ---------------- */
const app = $('#app');
function render(opts = {}) {
  syncClock();
  const r = D.route();
  if (r[0] === 'onboarding' && D.onboardingView) { app.innerHTML = D.onboardingView(); document.title = 'Get started · Dealer Bot demo'; D.afterOnboardingRender && D.afterOnboardingRender(); return; }
  if (!D.meta.user && r[0] === 'os' && r[1] === 'setup') { D.meta.user = { email: 'guest@example-motors.com' }; D.meta.role = 'manager'; D.saveMeta(); }
  if (!D.meta.user) { app.innerHTML = D.loginView(); document.title = 'Sign in · Dealer Bot demo'; return; }
  const cur = r[0] === 'lead' ? 'lead' : r[0];
  const views = { inbox: D.inboxView, lead: () => D.leadView(r[1]), queue: D.queueView, appointments: D.apptsView, pricing: D.pricingView, social: D.socialView, results: D.resultsView, money: D.moneyView, os: D.osView };
  const fn = views[cur]; if (!fn) { location.hash = '#/os'; return; }
  const focus = opts.keepFocus && document.activeElement && document.activeElement.getAttribute('data-in');
  const selStart = focus && document.activeElement.selectionStart;
  const sy = window.scrollY;
  app.innerHTML = D.shell(); $('#view').innerHTML = fn();
  const title = cur === 'lead' ? (() => { const l = D.leadOf(r[1]); return l ? `${l.first} ${l.last}` : 'Lead'; })() : D.TITLES[cur];
  $('#title').textContent = title; document.title = `${title} · Dealer Bot demo`;
  if (focus) { const el = $(`[data-in="${focus}"]`); if (el) { el.focus(); try { el.setSelectionRange(selStart, selStart); } catch { } } }
  if (opts.keepScroll) window.scrollTo(0, sy);
  D.afterRender && D.afterRender(cur);
}
D.render = render;
D.renderShellBadges = () => { /* cheap: full shell re-render only when not typing */ if (!isTyping() && D.route()[0] !== 'os') render({ keepScroll: true }); };
const isTyping = () => { const a = document.activeElement; return a && (a.tagName === 'TEXTAREA' || (a.tagName === 'INPUT' && a.type !== 'checkbox') || a.tagName === 'SELECT'); };
const commit = (opts = { keepScroll: true }) => { D.saveSt(); render(opts); };
D.commit = commit;
window.addEventListener('hashchange', () => { D.leadUI.editing = false; render(); window.scrollTo(0, 0); });

/* ---------------- events ---------------- */
const qOf = id => D.st.queue.find(q => q.id === id);
function afterApprove(q, res) {
  if (res === 'scheduled') D.toast(`Approved · Scheduled ${fmtTime(q.scheduledFor)}`, 'Outside the 9:00 a.m.–8:00 p.m. send window. It sends when the window opens.');
  else if (q.type === 'reply') { const l = D.leadOf(q.leadId); D.toast('Sent', `${l.first} ${l.last} · ${D.dur(q.responseSec)} after the lead arrived. Follow-ups scheduled (Day 1/3/7).`); }
  else if (q.type === 'price-match') { const n = q.result ? q.result.drafts : 0; D.toast('Price matched (simulated)', n ? `${n} price-drop alert draft${n === 1 ? '' : 's'} added to the approval queue.` : 'No simulated shoppers are waiting on this model, so no price-drop alerts were drafted.', n ? '#/queue' : null); }
  else if (q.type === 'social') D.toast('Post scheduled (simulated)', 'Nothing is actually posted.');
  else if (q.type === 'review') D.toast('Review reply marked sent (simulated)', 'Nothing is actually posted.');
  else D.toast('Sent (simulated)', q.title);
}
// Keep simulated history consistent with the demo clock: when the clock offset changes, shift relative
// timestamps (received, sent, drafted…) by the same amount. Fixed slots (appointments, scheduled sends, post times) stay put.
const FIXED_KEYS = new Set(['start', 'end', 'scheduledFor', 'slot', 'at', 'date']);
function shiftTimes(o, d, depth = 0) {
  if (!o || typeof o !== 'object' || depth > 8) return;
  for (const k of Object.keys(o)) { const v = o[k];
    if (typeof v === 'number' && v > 1.6e12 && v < 2.1e12 && !FIXED_KEYS.has(k)) o[k] = v + d;
    else if (v && typeof v === 'object' && k !== 'inventory') shiftTimes(v, d, depth + 1); }
}
function syncClock() {
  const st = D.st; if (!st) return; const off = D.meta.clockOffset || 0; const base = st._off || 0;
  if (off !== base) { shiftTimes(st, off - base); st._off = off; D.saveSt(); }
}
D.syncClock = syncClock;
function cycleClock() {
  const n = new Date(); const tgt = h => { const d = new Date(n); d.setHours(Math.floor(h), Math.round((h % 1) * 60), 0, 0); return d.getTime() - Date.now(); };
  const cur = D.meta.clockMode || 'live'; const next = { live: 'evening', evening: 'late', late: 'live' }[cur];
  D.meta.clockMode = next; D.meta.clockOffset = next === 'live' ? 0 : next === 'evening' ? tgt(19.5) : tgt(21.25); D.saveMeta(); syncClock();
  D.toast(next === 'live' ? 'Clock: live time' : `Demo clock set to ${fmtTime(now())}`, next === 'late' ? 'After hours: approvals will be held until 9:00 AM.' : next === 'evening' ? 'Inside the 9:00 a.m.–8:00 p.m. send window.' : '');
}
function resetDemo() {
  D.modal('Reset demo?', '<p class="dim" style="margin:0">This clears all demo data on this device (leads, drafts, appointments, posts and any dealerships you added) and starts fresh.</p>',
    '<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="reset-confirm" data-testid="reset-confirm">Reset demo</button>');
}
function menuSheet() {
  const tSel = D.menuTenants().map(t => `<option value="${esc(t.id)}" ${t.id === D.T.id ? 'selected' : ''}>${esc(t.name)}${t.kind === 'demo' ? ' (demo)' : ''}</option>`).join('');
  D.modal('Menu', `<label class="lab">Store</label><select class="inp" data-in="tenant" data-testid="tenant-switch-m">${tSel}<option value="__new">+ Add a dealership…</option></select>
    <div class="col" style="margin-top:16px"><button class="btn ghost" data-a="switch-role">Switch to ${D.meta.role === 'manager' ? 'Salesperson' : 'Manager'}</button>
    <button class="btn ghost" data-a="clock">Demo clock: ${D.meta.clockOffset ? fmtTime(now()) : 'live'} (tap to cycle)</button>
    <button class="btn ghost" data-a="reset" data-testid="reset-btn-m">Reset demo</button><button class="btn ghost" data-a="signout">Sign out</button><a class="btn ghost" href="../">Back to the Dealer Bot site</a></div>
    <p class="tiny" style="margin-top:14px">${esc(D.simText())}</p>`, '');
}
document.addEventListener('submit', e => {
  const f = e.target.closest('[data-form]'); if (!f) return; e.preventDefault();
  if (f.dataset.form === 'login') { const email = f.email.value.trim() || 'manager@example-motors.com'; D.meta.user = { email }; D.saveMeta(); D.toast('Signed in', `${D.meta.role === 'manager' ? 'Manager' : 'Salesperson'} · ${D.storeName()} · demo`); location.hash = '#/os'; render(); }
  if (D.onSubmit) D.onSubmit(f, e);
});
document.addEventListener('click', e => {
  const el = e.target.closest('[data-a]'); if (!el) return; const a = el.dataset.a; const ds = el.dataset;
  if (el.tagName === 'A' && !ds.a) return;
  switch (a) {
    case 'close-modal': D.closeModal(); break;
    case 'login-role': D.meta.role = ds.role; D.saveMeta(); $$('[data-a="login-role"]').forEach(b => b.classList.toggle('on', b === el)); break;
    case 'onboard': location.hash = '#/onboarding'; break;
    case 'signout': D.closeModal(); D.meta.user = null; D.saveMeta(); location.hash = '#/os'; render(); break;
    case 'switch-role': D.closeModal(); D.meta.role = D.meta.role === 'manager' ? 'sales' : 'manager'; D.saveMeta(); D.toast(`Now: ${D.meta.role === 'manager' ? 'Manager' : 'Salesperson'}`, D.meta.role === 'manager' ? 'Can approve everything and reprice.' : 'Pricing and marketing approvals need a manager.'); render({ keepScroll: true }); break;
    case 'clock': D.closeModal(); cycleClock(); render({ keepScroll: true }); break;
    case 'reset': D.closeModal(); resetDemo(); break;
    case 'reset-confirm': Object.keys(localStorage).filter(k => k.startsWith(D.PREFIX)).forEach(k => localStorage.removeItem(k)); location.href = location.pathname + '?tenant=' + encodeURIComponent(D.meta.tenantId || D.DEMO_ID); break;
    case 'menu': menuSheet(); break;
    case 'inbox-f': D.inboxF.f = ds.f; render({ keepScroll: true }); break;
    case 'sim-lead': { const l = D.simulateLead(); l.flash = true; D.saveSt(); D.toast(`New lead · ${l.source}`, `${l.first} ${l.last} · ${vehName(D.unitOf(l.stock))} · drafting a reply…`, '#/lead/' + l.id); D.inboxF.f = 'all'; render({ keepScroll: true }); setTimeout(() => { l.flash = false; }, 2500); break; }
    case 'edit-toggle': D.leadUI.editing = !D.leadUI.editing; render({ keepScroll: true }); break;
    case 'tone': case 'regen': { const q = qOf(ds.q); const l = D.leadOf(q.leadId); const tone = a === 'tone' ? ds.tone : q.tone; const variant = a === 'tone' ? 0 : (q.variant || 0) + 1;
      Object.assign(q, D.genDraft(l, tone, variant)); q.orig = q.body; D.leadUI.editing = false; D.toast(a === 'tone' ? `Redrafted · ${tone === 'spanish' ? 'Spanish' : tone}` : 'Regenerated', 'Still waiting for your approval.'); commit(); break; }
    case 'approve': { const q = qOf(ds.q); if (!q || !D.canApprove(q)) return; const res = D.approve(q); D.leadUI.editing = false; D.meta.queueSel = D.meta.queueSel.filter(x => x !== q.id); D.saveMeta(); afterApprove(q, res); commit(); break; }
    case 'reject': { const q = qOf(ds.q); if (!q) return; D.reject(q); D.toast('Draft rejected', 'Nothing was sent.'); commit(); break; }
    case 'q-edit': { const q = qOf(ds.q); D.modal('Edit draft', `${q.subject != null ? `<label class="lab">Subject</label><input class="inp" id="me-subj" value="${esc(q.subject)}" data-testid="modal-subject">` : ''}<label class="lab" style="margin-top:10px">Message</label><textarea class="inp" id="me-body" rows="10" data-testid="modal-body">${esc(q.body)}</textarea>`,
      `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="q-save" data-q="${q.id}" data-testid="modal-save">Save edits</button>`); break; }
    case 'q-save': { const q = qOf(ds.q); const s = $('#me-subj'); if (s) q.subject = s.value; q.body = $('#me-body').value; D.closeModal(); D.toast('Edits saved', 'Still waiting for approval.'); commit(); break; }
    case 'sel': { const id = ds.q; const s = new Set(D.meta.queueSel); el.checked ? s.add(id) : s.delete(id); D.meta.queueSel = [...s]; D.saveMeta(); render({ keepScroll: true }); break; }
    case 'sel-all': { const ids = $$('[data-a="sel"]:not([disabled])').map(x => x.dataset.q); D.meta.queueSel = el.checked ? ids : []; D.saveMeta(); render({ keepScroll: true }); break; }
    case 'batch': { let sent = 0, sch = 0; for (const id of D.meta.queueSel) { const q = qOf(id); if (q && q.status === 'pending' && D.canApprove(q)) { const r = D.approve(q); r === 'sent' ? sent++ : sch++; } }
      D.meta.queueSel = []; D.saveMeta(); D.toast(`Approved ${sent + sch} drafts`, `${sent} sent${sch ? ` · ${sch} scheduled for ${fmtTime(D.nextOpen(now()))}` : ''} (simulated)`); commit(); break; }
    case 'queue-f': D.queueF = ds.f; render({ keepScroll: true }); break;
    case 'redraft': { const l = D.leadOf(ds.l); D.addReplyDraft(l); commit(); break; }
    case 'cust-reply': { const l = D.leadOf(ds.l); D.customerReply(l); D.toast(`${l.first} replied`, 'Follow-ups stopped. Book the test drive.'); commit(); break; }
    case 'next-touch': { const l = D.leadOf(ds.l); const c = l.cadence.find(c => c.status === 'scheduled'); if (!c) return; c.status = 'drafted';
      D.addQueue({ type: 'followup', leadId: l.id, day: c.day, ...D.genFollowup(l, c.day) }); D.toast(`Day ${c.day} follow-up drafted`, 'Waiting in the approval queue.', '#/queue'); commit(); break; }
    case 'staff': { const l = D.leadOf(ds.l); l.status = 'staff'; D.stopCadence(l, 'staff takeover'); l.history.push({ t: now(), k: 'staff', title: 'Staff handling', sub: 'scheduled follow-ups stopped' }); commit(); break; }
    case 'sold': { const l = D.leadOf(ds.l); l.status = 'sold'; D.stopCadence(l, 'sold'); l.history.push({ t: now(), k: 'sold', title: 'Marked sold', sub: 'simulated' }); D.st.events.push({ t: now(), k: 'sold', leadId: l.id }); D.toast('Marked sold', 'Counted in Results (simulated).'); commit(); break; }
    case 'book': D.bookModal(ds.l); break;
    case 'appt-day': D.apptUI.day = +ds.d; render({ keepScroll: true }); break;
    case 'pick-day': D.pick.day = +ds.d; D.pick.slot = null; D.renderBook(); break;
    case 'pick-slot': if ($('#scrim')) { D.pick.slot = +ds.s; D.renderBook(); } else { D.bookModal(null); D.pick.day = D.apptUI.day; D.pick.slot = +ds.s; D.renderBook(); } break;
    case 'book-confirm': { const p = D.pick; if (!p.slot || !p.lead) return; const l = D.leadOf(p.lead); let ap;
      if (p.appt) { ap = D.st.appts.find(x => x.id === p.appt); ap.start = p.slot; ap.reminder = 'scheduled'; l.history.push({ t: now(), k: 'appt', title: 'Test drive rescheduled', sub: fmtDT(p.slot) }); }
      else ap = D.book(l, p.slot);
      D.closeModal(); D.toast(p.appt ? 'Rescheduled' : 'Test drive booked', `${l.first} ${l.last} · ${fmtDT(p.slot)} · reminder drafted the day before`); commit(); break; }
    case 'appt-confirm': { const ap = D.st.appts.find(x => x.id === ds.appt); ap.status = 'confirmed'; ap.reminder = 'scheduled'; D.toast('Confirmed', fmtDT(ap.start)); commit(); break; }
    case 'appt-resched': D.bookModal(null, ds.appt); D.pick.day = Math.max(0, Math.round((D.dayStart(0) - D.dayStart(0)) / DAY)); D.renderBook(); break;
    case 'appt-remind': { const ap = D.st.appts.find(x => x.id === ds.appt); const l = D.leadOf(ap.leadId); ap.reminder = 'queued';
      D.addQueue({ type: 'reminder', leadId: l.id, apptId: ap.id, title: `Reminder · ${l.first} ${l.last}`, subject: `See you ${fmtDT(ap.start)}`, body: `Hi ${l.first}, a friendly reminder of your test drive at ${D.storeName()} ${fmtDT(ap.start)}. Reply here if you need to change the time.\n\n${D.rep().name} · ${D.storeName()}` });
      D.toast('Reminder drafted', 'Waiting in the approval queue.', '#/queue'); commit(); break; }
    case 'appt-showed': { const ap = D.st.appts.find(x => x.id === ds.appt); ap.status = 'showed'; D.st.events.push({ t: now(), k: 'showed', leadId: ap.leadId }); commit(); break; }
    case 'appt-open': { const ap = D.st.appts.find(x => x.id === ds.appt); if (ap) { D.closeModal(); location.hash = '#/lead/' + ap.leadId; } break; }
    default: if (D.onAction) D.onAction(a, el, e);
  }
});
document.addEventListener('input', e => {
  const el = e.target.closest('[data-in]'); if (!el) return; const k = el.dataset.in;
  if (k === 'inbox-q') { D.inboxF.q = el.value; render({ keepFocus: true, keepScroll: true }); }
  else if (k === 'q-subject' || k === 'q-body') { const q = qOf(el.dataset.q); q[k === 'q-subject' ? 'subject' : 'body'] = el.value; D.saveSt(); }
  else if (D.onInput) D.onInput(k, el, e);
});
document.addEventListener('change', e => {
  const el = e.target.closest('[data-in]'); if (!el) return; const k = el.dataset.in;
  if (k === 'inbox-src') { D.inboxF.src = el.value; render({ keepScroll: true }); }
  else if (k === 'tenant') { D.closeModal(); if (el.value === '__new') { location.hash = '#/onboarding'; return; } selectTenant(el.value); D.toast(`Switched to ${D.T.name}`, D.T.kind === 'demo' ? 'Fully simulated demo store.' : 'Real public prices where available · operations simulated until lead sources are connected.'); if (!['results', 'pricing'].includes(D.route()[0])) location.hash = '#/os'; render(); }
  else if (k === 'pick-lead') { D.pick.lead = el.value || null; D.renderBook(); }
  else if (D.onChange) D.onChange(k, el, e);
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') D.closeModal(); });

/* ---------------- tick ---------------- */
setInterval(() => {
  const ch = D.tick(); if (!ch) return; D.saveSt();
  if (typeof ch === 'string' && ch.startsWith('draft:')) { const l = D.leadOf(ch.slice(6)); D.toast('Draft ready for approval', `${l.first} ${l.last} · personal reply drafted`, '#/lead/' + l.id); }
  if (ch === 'sent') D.toast('Scheduled messages sent', 'The send window opened.');
  if (!isTyping() && !$('#scrim') && D.route()[0] !== 'os') render({ keepScroll: true });
}, 1000);
setInterval(() => { if (D.osTick && D.osTick()) return; if (D.meta.user && !isTyping() && !$('#scrim') && D.route()[0] !== 'onboarding') render({ keepScroll: true }); }, 30000);

/* ---------------- boot ---------------- */
(async () => {
  await loadTenants();
  const qt = new URLSearchParams(location.search).get('tenant');
  selectTenant(qt && D.tenants.some(t => t.id === qt) ? qt : (D.meta.tenantId || D.DEMO_ID));
  D.tick(); D.saveSt(); render(); window.__appReady = true;
})();
})();
