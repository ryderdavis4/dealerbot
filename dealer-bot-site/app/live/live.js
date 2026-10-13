/* Dealer Bot live app (part 1: core, helpers, shell). Same-origin /api/v2 only; every dynamic string goes through esc(). */
(() => {
'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = n => (n == null || isNaN(n)) ? '–' : (n < 0 ? '−' : '') + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
const app = $('#app');
const S = { ME: null, CSRF: null, REV: null, MODAL: false, SECRET: null, busy: false, badges: { unread: 0, pending: 0 } };
const UI = { inbox: { f: 'all', q: '', src: 'all' }, inv: { cond: '', q: '' }, pricing: { comp: 0 }, qf: 'open', days: 0 };
window.DB = { $, $$, esc, money, app, S, UI };

async function api(method, path, body) {
  const opt = { method, headers: { Accept: 'application/json' }, credentials: 'same-origin' };
  if (method !== 'GET') { opt.headers['Content-Type'] = 'application/json'; if (S.CSRF) opt.headers['X-CSRF-Token'] = S.CSRF; opt.body = JSON.stringify(body || {}); }
  let r; try { r = await fetch('/api/v2/' + path, opt); } catch { throw { status: 0, error: 'Network problem. Check your connection and try again.' }; }
  let j = null; try { j = await r.json(); } catch { }
  if (!r.ok) throw { status: r.status, error: (j && j.error) || 'Something went wrong', details: (j && j.details) || [] };
  return j;
}
const errText = e => (e.details && e.details.length && e.error === 'validation failed') ? e.details.join(' · ') : (e.error || 'Something went wrong') + (e.details && e.details.length ? ' (' + e.details.join(', ') + ')' : '');

const tz = () => (S.ME && S.ME.tenant && S.ME.tenant.timezone) || 'America/Los_Angeles';
const fmtT = (ts, opts) => new Intl.DateTimeFormat('en-US', { timeZone: tz(), ...opts }).format(new Date(ts * 1000));
const fmtDT = ts => ts ? fmtT(ts, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }) : '–';
const fmtTime = ts => ts ? fmtT(ts, { hour: 'numeric', minute: '2-digit' }) : '–';
const fmtISO = s => { if (!s) return 'unknown date'; const d = new Date(s); return isNaN(d) ? esc(s) : fmtDT(d.getTime() / 1000); };
const ago = ts => { const s = Math.max(0, Date.now() / 1000 - ts); if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + 'm ago'; if (s < 86400) return Math.floor(s / 3600) + 'h ago'; return Math.floor(s / 86400) + 'd ago'; };
const dur = sec => { if (sec == null) return '–'; sec = Math.round(sec); if (sec < 60) return sec + ' s'; if (sec < 3600) return Math.floor(sec / 60) + ' m ' + String(sec % 60).padStart(2, '0') + ' s'; const h = Math.floor(sec / 3600); return h + ' h ' + Math.floor((sec % 3600) / 60) + ' m'; };
const chip = (t, c = '') => `<span class="chip ${c}"><span class="d"></span>${esc(t)}</span>`;
const vehName = (v, u) => (u && u.name) ? u.name : ([v.year, v.make, v.model, v.trim].filter(Boolean).join(' ') || 'No vehicle given');
const isMgr = () => S.ME && S.ME.user.role === 'manager';
const emptyBox = (h, p, extra = '') => `<div class="empty"><h3>${esc(h)}</h3><div>${p}</div>${extra}</div>`;
function toast(title, sub, href) {
  const box = $('#toasts'); if (!box) return; const el = document.createElement('div'); el.className = 'toast'; el.setAttribute('data-testid', 'toast'); el.setAttribute('role', 'status');
  el.innerHTML = `<span class="wdot" style="margin-top:5px"></span><div><b>${esc(title)}</b>${sub ? `<span class="dim">${esc(sub)}</span>` : ''}</div>`;
  el.onclick = () => { if (href) location.hash = href; el.remove(); }; box.appendChild(el); setTimeout(() => el.remove(), 6000);
}
function modal(title, body, foot) {
  closeModal(); S.MODAL = true; const w = document.createElement('div'); w.className = 'scrim'; w.id = 'scrim';
  w.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="mh"><h3>${esc(title)}</h3><button class="x" data-a="close-modal" aria-label="Close">✕</button></div><div class="mb">${body}</div>${foot ? `<div class="mf">${foot}</div>` : ''}</div>`;
  w.addEventListener('click', e => { if (e.target === w) closeModal(); }); document.body.appendChild(w); const f = w.querySelector('input,textarea,select'); if (f && innerWidth > 900) f.focus();
}
function closeModal() { const w = $('#scrim'); if (w) w.remove(); S.MODAL = false; }

const NAV = [['inbox', 'Inbox'], ['approvals', 'Approvals'], ['appointments', 'Appointments'], ['pricing', 'Inventory & prices'], ['results', 'Results'], ['setup', 'Setup']];
const ICON = {
  inbox: '<path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 2h6l1-2h5"/>', approvals: '<path d="M9 11l3 3 8-8"/><path d="M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9"/>',
  appointments: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>', pricing: '<path d="M20.6 13.4L13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  results: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>', setup: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>' };
const ic = k => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;
const route = () => (location.hash || '#/inbox').replace(/^#\/?/, '').split('/');
function deliveryChips() {
  const p = S.ME.providers || {}; const m = { requires_setup: ['warn', 'requires setup'], test_outbox: ['test', 'test outbox only'], connected: ['ok', 'live'] };
  return ['email', 'sms'].map(k => { const s = p[k] || { state: 'requires_setup' }; const [c, l] = m[s.state] || ['warn', s.state]; return `<span data-testid="prov-${k}" title="${esc(s.detail || '')}">${chip(`${k === 'sms' ? 'SMS' : 'Email'} sending: ${l}`, c)}</span>`; }).join('');
}
function shell(inner) {
  const cur = route()[0] === 'lead' ? 'inbox' : route()[0]; const b = S.badges; const t = S.ME.tenant; const u = S.ME.user;
  const badge = k => k === 'inbox' && b.unread ? `<span class="badge" data-testid="badge-inbox">${b.unread}</span>` : k === 'approvals' && b.pending ? `<span class="badge" data-testid="badge-queue">${b.pending}</span>` : '';
  return `<div class="shell"><aside class="side"><a class="wordmark" href="#/inbox" aria-label="Dealer Bot"><span class="wdot"></span>Dealer Bot</a>
    <nav class="nav" aria-label="App">${NAV.map(([k, l]) => `<a href="#/${k}" class="${cur === k ? 'on' : ''}" data-testid="nav-${k}">${ic(k)}${l}${badge(k)}</a>`).join('')}</nav>
    <div class="me"><div class="row"><span class="av">${esc(u.name.split(' ').map(x => x[0]).slice(0, 2).join('').toUpperCase())}</span><div><b>${esc(u.name)}</b><div class="tiny">${isMgr() ? 'Manager' : 'Salesperson'} · ${esc(t.name)}</div></div></div>
      <div class="row" style="margin-top:10px"><button class="btn ghost sm grow" data-a="signout" data-testid="signout">Sign out</button></div></div>
  </aside>
  <div class="main"><header class="topbar"><button class="btn ghost sm mobile-only" data-a="menu" aria-label="Menu" data-testid="menu-btn" style="padding:0 9px">${ic('menu').replace('<svg', '<svg width="20" height="20" style="stroke:#fff;fill:none;stroke-width:1.8"')}</button>
    <h1 id="title"></h1><span class="sp"></span><span class="tiny desk-only">${esc(t.name)} · times in ${esc(fmtT(Date.now() / 1000, { timeZoneName: 'short' }).split(' ').pop())}</span></header>
    <div class="strip"><span class="simlabel" data-testid="live-label">Live workspace · ${esc(t.name)} · your real data only. Test leads are labeled TEST and never leave this system.</span>${deliveryChips()}</div>
    <main class="view" id="view">${inner}</main></div></div>
  <nav class="tabbar" aria-label="App tabs">${NAV.slice(0, 5).map(([k, l]) => `<a href="#/${k}" class="${cur === k ? 'on' : ''}" data-testid="tab-${k}">${ic(k)}${k === 'appointments' ? 'Appts' : k === 'pricing' ? 'Prices' : l}${badge(k)}</a>`).join('')}</nav>`;
}
Object.assign(window.DB, { api, errText, tz, fmtT, fmtDT, fmtTime, fmtISO, ago, dur, chip, vehName, isMgr, emptyBox, toast, modal, closeModal, NAV, ic, route, shell });
})();
