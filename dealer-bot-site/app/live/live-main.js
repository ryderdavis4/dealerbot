/* Dealer Bot live app (part 5: boot, render loop, events). */
(() => {
'use strict';
const D = window.DB; const { $, $$, esc, app, S, UI, api, errText, route, shell, toast, modal, closeModal, W, fmtDT } = D;
async function load() {
  try { const me = await api('GET', 'auth/me'); S.ME = me.signed_in ? me : null; S.CSRF = me.csrf || null; S.REV = me.rev ?? null; }
  catch (e) { app.innerHTML = `<div class="login"><div class="login-card"><h1>Can't reach Dealer Bot</h1><p class="dim">${esc(e.error || 'Network problem')}. Reload to try again.</p></div></div>`; return; }
  await render(); window.__appReady = true;
}
let rendering = false, again = false;
async function render(opts = {}) {
  if (rendering) { again = true; return; } rendering = true;
  try {
    const r = route(); const sy = window.scrollY;
    if (r[0] === 'join') { app.innerHTML = D.joinView(r[1] || ''); return; }
    if (!S.ME) { app.innerHTML = r[0] === 'signup' ? D.signupView() : D.loginView(); document.title = 'Dealer Bot'; return; }
    if (r[0] === 'signup' || r[0] === 'login') { location.hash = '#/inbox'; return; }
    const views = { inbox: D.inboxView, approvals: D.approvalsView, appointments: D.apptsView, pricing: D.pricingView, results: D.resultsView, setup: D.setupView, welcome: D.welcomeView, lead: () => D.leadView(r[1]) };
    const fn = views[r[0]]; if (!fn) { location.hash = '#/inbox'; return; }
    let inner; try { inner = await fn(); } catch (e) { if (e.status === 401) { S.ME = null; rendering = false; return render(); } inner = `<div class="empty" data-testid="view-error">${esc(errText(e))}</div>`; }
    const focus = opts.keepFocus && document.activeElement && document.activeElement.getAttribute('data-in'); const ss = focus && document.activeElement.selectionStart;
    app.innerHTML = shell(inner);
    const T = { inbox: 'Leads inbox', approvals: 'Approval queue', appointments: 'Appointments', pricing: 'Inventory & prices', results: 'Results', setup: 'Setup', welcome: 'Welcome', lead: 'Lead' }[r[0]];
    $('#title').textContent = T; document.title = T + ' · Dealer Bot';
    if (focus) { const el = $(`[data-in="${focus}"]`); if (el) { el.focus(); try { el.setSelectionRange(ss, ss); } catch { } } }
    if (opts.keepScroll) window.scrollTo(0, sy);
    refreshBadges();
  } finally { rendering = false; if (again) { again = false; setTimeout(() => render({ keepScroll: true }), 50); } }
}
function setBadge(ids, n, tid) { ids.forEach(id => { const a = $(`[data-testid="${id}"]`); if (a) { $$('.badge', a).forEach(b => b.remove()); if (n) a.insertAdjacentHTML('beforeend', `<span class="badge" data-testid="${tid}">${n}</span>`); } }); }
async function refreshBadges() {
  try { const [d, l] = await Promise.all([api('GET', 'drafts?status=open&limit=1'), api('GET', 'leads?limit=1')]); S.badges.pending = (d.counts.pending || 0) + (d.counts.held_consent || 0); S.badges.unread = l.unread;
    setBadge(['nav-inbox', 'tab-inbox'], S.badges.unread, 'badge-inbox'); setBadge(['nav-approvals', 'tab-approvals'], S.badges.pending, 'badge-queue'); } catch { }
}
const isTyping = () => { const a = document.activeElement; return a && (a.tagName === 'TEXTAREA' || (a.tagName === 'INPUT' && a.type !== 'checkbox') || a.tagName === 'SELECT'); };
window.addEventListener('hashchange', () => { closeModal(); render(); window.scrollTo(0, 0); });
let lastTotal = null;
async function announce() { try { const d = await api('GET', 'leads?limit=1'); if (lastTotal != null && d.total > lastTotal) toast('New lead received', 'It just arrived in your inbox.'); lastTotal = d.total; } catch { } }
/* real time: poll the tenant change counter and refresh the current view when something changed */
setInterval(async () => {
  if (!S.ME || document.hidden || S.MODAL || S.busy) return;
  try { const r = await api('GET', 'rev'); const syncing = ['pricing', 'welcome'].includes(route()[0]); const changed = r.rev !== S.REV; S.REV = r.rev;
    if (changed && route()[0] === 'inbox') announce();
    if ((changed || syncing) && !isTyping()) render({ keepScroll: true });
  } catch (e) { if (e.status === 401) { S.ME = null; render(); } }
}, 3000);
document.addEventListener('submit', async e => {
  const f = e.target.closest('[data-form]'); if (!f) return; e.preventDefault(); const k = f.dataset.form;
  try {
    if (k === 'login') { S.busy = true; const j = await api('POST', 'auth/login', { email: f.email.value, password: f.password.value }); S.CSRF = j.csrf; if (/login|signup|join/.test(location.hash)) location.hash = '#/inbox'; await load(); }
    else if (k === 'join') { const j = await api('POST', 'auth/accept-invite', { token: f.dataset.tok, name: f.name.value, password: f.password.value }); S.CSRF = j.csrf; location.hash = '#/inbox'; await load(); }
    else if (k === 'signup') return signupNext();
    else if (k === 'invite') { const j = await api('POST', 'team/invite', { email: f.email.value, role: f.role.value }); $('#invite-out').innerHTML = `<div class="banner" style="margin:12px 0 0" data-testid="invite-link"><b>Invite link</b> (send it to them yourself; it expires in 7 days):<code class="code" style="margin-top:6px">${esc(j.invite_link)}</code></div>`; }
    else if (k === 'settings') {
      await api('POST', 'settings', { name: f.name.value, rep_name: f.rep_name.value, address: f.address.value, phone: f.phone.value, reply_to: f.reply_to.value, timezone: f.timezone.value, window: [+f.wo.value, +f.wc.value], email_domain_confirmed: f.dom.checked });
      S.ME = await api('GET', 'auth/me'); $('#settings-msg').innerHTML = '<span class="okmsg" data-testid="settings-saved">Saved.</span>'; toast('Settings saved');
    }
  } catch (err) {
    if (k === 'login') app.innerHTML = D.loginView(errText(err)); else if (k === 'join') app.innerHTML = D.joinView(f.dataset.tok, errText(err));
    else if (k === 'settings') $('#settings-msg').innerHTML = `<span class="err" data-testid="settings-error">${esc(errText(err))}</span>`; else toast('Could not do that', errText(err));
  } finally { S.busy = false; }
});
async function signupNext() {
  const s = W.step; W.err = '';
  if (s === 1) { if (!W.name.trim() || !/^\S+@\S+\.\S+$/.test(W.email) || W.pw.length < 10) { W.err = 'Enter your name, a valid email and a password of at least 10 characters.'; return app.innerHTML = D.signupView(); } W.step = 2; return app.innerHTML = D.signupView(); }
  if (s === 2) { if (!W.store.trim() || !/^https?:\/\/.+\..+/.test(W.url.trim())) { W.err = 'Enter your store name and website (starting with https://).'; return app.innerHTML = D.signupView(); } W.step = 3; return app.innerHTML = D.signupView(); }
  const brands = [...W.brands, ...W.other.split(',').map(x => x.trim()).filter(Boolean)];
  const competitors = W.comps.filter(c => c.name.trim() || c.url.trim()).map(c => ({ name: c.name.trim(), website_url: c.url.trim() }));
  try {
    S.busy = true; const j = await api('POST', 'auth/signup', { email: W.email.trim(), name: W.name.trim(), password: W.pw, store_name: W.store.trim(), website_url: W.url.trim(), brands, competitors, timezone: W.tz });
    S.CSRF = j.csrf; S.SECRET = j.intake_secret; Object.assign(W, { step: 1, name: '', email: '', pw: '', store: '', url: '', brands: [], other: '', comps: [{ name: '', url: '' }], err: '' });
    location.hash = '#/welcome'; await load();
  } catch (err) { W.err = errText(err); app.innerHTML = D.signupView(); } finally { S.busy = false; }
}
async function act(fn, okMsg) { try { S.busy = true; const r = await fn(); if (okMsg) toast(okMsg); S.busy = false; await render({ keepScroll: true }); return r; } catch (e) { toast('Could not do that', errText(e)); if (e.status === 401) { S.ME = null; render(); } } finally { S.busy = false; } }
document.addEventListener('click', async e => {
  const el = e.target.closest('[data-a]'); if (!el) return; const a = el.dataset.a, ds = el.dataset;
  switch (a) {
    case 'close-modal': closeModal(); break;
    case 'signout': closeModal(); try { await api('POST', 'auth/logout', {}); } catch { } S.ME = null; S.CSRF = null; S.SECRET = null; location.hash = '#/login'; render(); break;
    case 'menu': modal('Menu', `<div class="col">${D.NAV.map(([k, l]) => `<a class="btn ghost" href="#/${k}">${l}</a>`).join('')}<button class="btn ghost" data-a="signout">Sign out</button><a class="btn ghost" href="../../">Back to the Dealer Bot site</a></div><p class="tiny" style="margin-top:12px">${esc(S.ME.tenant.name)}</p>`); break;
    case 'su-brand': W.brands = W.brands.includes(ds.b) ? W.brands.filter(x => x !== ds.b) : [...W.brands, ds.b]; app.innerHTML = D.signupView(); break;
    case 'su-back': W.step = Math.max(1, W.step - 1); app.innerHTML = D.signupView(); break;
    case 'su-comp-add': W.comps.push({ name: '', url: '' }); app.innerHTML = D.signupView(); break;
    case 'su-comp-del': W.comps.splice(+ds.i, 1); app.innerHTML = D.signupView(); break;
    case 'inbox-f': UI.inbox.f = ds.f; render({ keepScroll: true }); break;
    case 'q-f': UI.qf = ds.f; render({ keepScroll: true }); break;
    case 'inv-c': UI.inv.cond = ds.c; render({ keepScroll: true }); break;
    case 'pr-comp': UI.pricing.comp = +ds.i; render({ keepScroll: true }); break;
    case 'res-days': UI.days = +ds.v; render({ keepScroll: true }); break;
    case 'test-lead': { const j = await act(() => api('POST', 'leads/test', {}), null); if (j) { toast('Test lead created', 'Labeled TEST. Replies go to the test outbox only.', '#/lead/' + j.lead_id); location.hash = '#/lead/' + j.lead_id; } break; }
    case 'approve': { const r = await act(() => api('POST', `drafts/${ds.d}/approve`, {}), null); if (r) { const s = r.result; toast(s.status === 'sent' ? 'Delivered' + (s.provider === 'test-outbox' ? ' to the test outbox' : '') : s.status === 'scheduled' ? 'Approved · scheduled' : 'Approved · not delivered', s.note || (s.status === 'sent' ? '' : '')); } break; }
    case 'reject': act(() => api('POST', `drafts/${ds.d}/reject`, {}), 'Draft rejected. Nothing was sent.'); break;
    case 'regen': act(() => api('POST', `drafts/${ds.d}/regenerate`, {}), 'Redrafted from current inventory'); break;
    case 'edit': { const card = el.closest('[data-id]'); const cur = card.querySelector('[data-testid="draft-body"]').textContent; const subj = card.querySelector('.mail-subj');
      modal('Edit draft', `${subj ? `<label class="lab">Subject</label><input class="inp" id="me-subj" value="${esc(subj.textContent)}" data-testid="modal-subject">` : ''}<label class="lab" style="margin-top:10px">Message</label><textarea class="inp" id="me-body" rows="12" data-testid="modal-body">${esc(cur)}</textarea>`,
        `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="edit-save" data-d="${esc(ds.d)}" data-testid="modal-save">Save edits</button>`); break; }
    case 'edit-save': { const b = { body: $('#me-body').value }; const s = $('#me-subj'); if (s) b.subject = s.value; closeModal(); act(() => api('POST', `drafts/${ds.d}/edit`, b), 'Edits saved. Still waiting for approval.'); break; }
    case 'lead-act': { if (ds.act === 'opt_out' && !confirm('Mark this shopper as opted out? All drafts and follow-ups are cancelled.')) break; act(() => api('POST', `leads/${ds.l}/action`, { action: ds.act }), 'Updated'); break; }
    case 'consent': modal('Record text consent', `<p class="small dim" style="margin:0 0 10px">Only if the shopper gave written or documented permission to receive texts. Describe how and when (saved in the audit log).</p><textarea class="inp short" id="cn-note" placeholder="e.g. Checked the text-consent box on our website form on 9/29" data-testid="consent-note"></textarea>`,
      `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="consent-save" data-l="${esc(ds.l)}" data-testid="consent-save">Record consent</button>`); break;
    case 'consent-save': { const note = $('#cn-note').value; closeModal(); act(() => api('POST', `leads/${ds.l}/action`, { action: 'record_consent', note }), 'Consent recorded'); break; }
    case 'log-reply': modal('Log a reply from the shopper', `<p class="small dim" style="margin:0 0 10px">Paste what they said. A reply stops the follow-up sequence; “STOP” or “unsubscribe” opts them out of everything.</p><textarea class="inp short" id="lr-text" data-testid="reply-text"></textarea>`,
      `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="reply-save" data-l="${esc(ds.l)}" data-testid="reply-save">Save reply</button>`); break;
    case 'reply-save': { const text = $('#lr-text').value; closeModal(); act(() => api('POST', `leads/${ds.l}/reply`, { text }), 'Reply logged'); break; }
    case 'book': { const d = new Date(Date.now() + 86400e3); d.setHours(11, 0, 0, 0); const v = new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
      modal('Book a visit', `<label class="lab">Date and time (your browser's time zone)</label><input class="inp" type="datetime-local" id="bk-at" value="${v}" data-testid="book-at"><label class="lab" style="margin-top:10px">Notes</label><input class="inp" id="bk-notes" maxlength="300">`,
        `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="book-save" data-l="${esc(ds.l)}" data-testid="book-save">Book</button>`); break; }
    case 'book-save': { const at = new Date($('#bk-at').value).getTime() / 1000; const notes = $('#bk-notes').value; closeModal(); act(() => api('POST', 'appointments', { lead_id: ds.l, start: at, notes }), 'Visit booked. Follow-ups stopped.'); break; }
    case 'appt-set': act(() => api('POST', `appointments/${ds.id}`, { status: ds.s }), 'Updated'); break;
    case 'resync': act(() => api('POST', 'sync', {}), 'Reading your website again'); break;
    case 'rotate': { if (!confirm('Generate a new secret? The old one stops working immediately.')) break; const j = await act(() => api('POST', 'intake/rotate', {}), null); if (j) { S.SECRET = j.secret; render(); } break; }
    case 'rm-member': if (confirm('Remove this person from your dealership?')) act(() => api('POST', `team/${ds.id}/remove`, {}), 'Removed'); break;
  }
});
document.addEventListener('input', e => {
  const el = e.target.closest('[data-in]'); if (!el) return; const k = el.dataset.in;
  if (k === 'inbox-q') { UI.inbox.q = el.value; clearTimeout(window.__t); window.__t = setTimeout(() => render({ keepFocus: true, keepScroll: true }), 250); }
  else if (k === 'inv-q') { UI.inv.q = el.value; clearTimeout(window.__t); window.__t = setTimeout(() => render({ keepFocus: true, keepScroll: true }), 300); }
  else if (['name', 'email', 'pw', 'store', 'url', 'other'].includes(k)) W[k] = el.value;
  else if (k === 'cname') W.comps[+el.dataset.i].name = el.value; else if (k === 'curl') W.comps[+el.dataset.i].url = el.value;
});
document.addEventListener('change', e => {
  const el = e.target.closest('[data-in]'); if (!el) return; const k = el.dataset.in;
  if (k === 'inbox-src') { UI.inbox.src = el.value; render({ keepScroll: true }); } else if (k === 'tz') W.tz = el.value;
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
load();
})();
