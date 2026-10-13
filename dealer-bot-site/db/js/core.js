// Dealer Bot · shared state, API helpers, formatting. No business numbers are invented here.
export const S = {
  tid: 'example-motors', role: 'gm', csrf: null, csrfTried: false, me: null,
  ov: null, an: null, inv: null, pace: null, golive: null, money: null, conn: null, plan: null, events: null, actions: null, rules: null,
  at: {}, panel: null, tab: null, ui: {}, review: null,
};
try { const t = localStorage.getItem('dbx.role'); if (t) S.role = t; } catch (_) {}
export const isDemo = () => S.tid === 'example-motors' || !!(S.ov && S.ov.tenant && S.ov.tenant.demo);
export const isAcct = () => !!(S.ov && S.ov.mode === 'account');
// private review view of a real store (opened only by its own link with a review key; never stored as the default store)
export const isReview = () => !!S.review;
// stock number label: every car shows its stock #; a listing without one falls back to its VIN, labeled as such
export const stk = (stock, vin) => stock ? 'Stock ' + esc(stock) : 'No stock # · VIN ' + esc(vin || '–');
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const usd = n => n == null || isNaN(n) ? 'needs input' : (n < 0 ? '−' : '') + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
export const usdS = n => n == null || isNaN(n) ? '–' : (n > 0 ? '+' : n < 0 ? '−' : '') + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
export const num = (n, d = 1) => n == null || isNaN(n) ? '–' : (Math.round(n * 10 ** d) / 10 ** d).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: d });
const CT = { timeZone: 'America/Chicago' };
export const ct = iso => { if (!iso) return 'unknown'; const d = new Date(iso); return isNaN(d) ? String(iso) : d.toLocaleString('en-US', { ...CT, month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' CT'; };
export const ago = iso => { if (!iso) return 'never'; const m = (Date.now() - new Date(iso).getTime()) / 60000; if (isNaN(m)) return 'unknown'; return m < 1 ? 'just now' : m < 90 ? Math.round(m) + ' min ago' : m < 2880 ? (m / 60).toFixed(1) + ' h ago' : Math.round(m / 1440) + ' d ago'; };
const TIPS = { ACTUAL: 'Read from a real source (dealer site, CRM feed, your file)', DEMO: 'Simulated demo data, fictional', 'DEMO DATA': 'Simulated demo data, fictional', 'USER INPUT': 'Typed in by the dealer', ESTIMATED: 'Computed from a formula shown on the item. Not a forecast.', MEASURED: 'Observed in data after the fact. No causation claimed.', FORECAST: 'A projection, always labeled' };
export const tag = t => t ? `<span class="tg tg-${esc(String(t).toLowerCase().replace(/\s+/g, '-'))}" title="${esc(TIPS[t] || t)}">${esc(t)}</span>` : '';
export const dataTag = () => isDemo() ? 'DEMO' : 'ACTUAL';

export function toast(title, sub) {
  let box = $('#toasts'); if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.setAttribute('role', 'status'); box.setAttribute('aria-live', 'polite'); document.body.appendChild(box); }
  const t = document.createElement('div'); t.className = 'toast'; t.innerHTML = `<b>${esc(title)}</b>${sub ? `<span>${esc(sub)}</span>` : ''}`;
  box.appendChild(t); requestAnimationFrame(() => t.classList.add('in'));
  setTimeout(() => { t.classList.remove('in'); setTimeout(() => t.remove(), 500); }, 5200);
}

const BASE = { engine: () => `/api/engine/${encodeURIComponent(S.tid)}/`, pricing: () => `/api/pricing/${encodeURIComponent(S.tid)}/`, dbx: () => `/api/dbx/${encodeURIComponent(S.tid)}/`, vin: () => `/api/vin/${encodeURIComponent(S.tid)}/`, v2: () => '/api/v2/', root: () => '/api/' };
export async function ensureCsrf() {
  if (S.csrf || S.csrfTried) return S.csrf; S.csrfTried = true;
  try { const r = await fetch('/api/v2/auth/me', { credentials: 'same-origin', headers: { Accept: 'application/json' } }); const j = await r.json(); if (j && j.signed_in) { S.csrf = j.csrf; S.me = j; } } catch (_) {}
  return S.csrf;
}
export async function api(kind, path, body, opt = {}) {
  const post = body !== undefined;
  if (post && !S.csrf) await ensureCsrf();
  const c = new AbortController(); const to = setTimeout(() => c.abort(), opt.ms || 30000);
  const role = kind === 'pricing' ? (S.role === 'salesperson' ? 'sales' : 'manager') : S.role;
  try {
    const r = await fetch(BASE[kind]() + path, { method: post ? 'POST' : 'GET', signal: c.signal, credentials: 'same-origin',
      headers: { Accept: 'application/json', 'X-DB-Role': role, ...(S.review ? { 'X-DB-Review': S.review } : {}), ...(post ? { 'Content-Type': opt.text ? 'text/csv' : 'application/json', ...(S.csrf ? { 'X-CSRF-Token': S.csrf } : {}) } : {}) },
      body: post ? (opt.text ? body : JSON.stringify(body)) : undefined });
    const ctype = r.headers.get('content-type') || '';
    const j = ctype.includes('json') ? await r.json() : {};
    if (!r.ok) throw Object.assign(new Error((j && (j.error || j.message)) || 'HTTP ' + r.status), { status: r.status, details: j && j.details });
    return j;
  } finally { clearTimeout(to); }
}
export const errText = e => (e && e.message || 'Something went wrong') + (e && e.details ? ': ' + [].concat(e.details).join('; ') : '');

async function cached(key, fn, force, ttl = 45000) {
  if (!force && S[key] && Date.now() - (S.at[key] || 0) < ttl) return S[key];
  try { S[key] = await fn(); S.at[key] = Date.now(); S.err = null; } catch (e) { S[key + 'Err'] = e; if (!S[key]) throw e; }
  return S[key];
}
export const loadOv = f => cached('ov', async () => { const o = await api('engine', 'overview'); if (o.role) S.role = o.role; return o; }, f);
export const loadAn = f => cached('an', () => api('pricing', 'analysis'), f);
export const loadInv = f => cached('inv', () => api('engine', 'inventory'), f);
export const loadPace = f => cached('pace', () => api('engine', 'pace'), f);
export const loadGolive = f => cached('golive', () => api('engine', 'golive'), f);
export const loadMoney = f => cached('money', () => api('vin', 'money?days=30'), f);
export const loadConn = f => cached('conn', () => api('dbx', 'connect'), f, 15000);
export const loadPlan = f => cached('plan', () => api('dbx', 'plan'), f, 15000);
export const loadEvents = f => cached('events', () => api('pricing', 'events?days=30'), f);
export const loadActions = f => cached('actions', () => api('pricing', 'actions'), f, 10000);
export const loadRules = f => cached('rules', () => api('dbx', 'alert-rules'), f, 15000);
export function invalidate(...keys) { (keys.length ? keys : ['ov', 'an', 'inv', 'pace', 'golive', 'money', 'conn', 'plan', 'events', 'actions', 'rules']).forEach(k => { S.at[k] = 0; }); }
export function resetTenant(tid) { S.tid = tid; S.crmx = null; S.crmxErr = null; ['plug', 'op', 'cl', 'posts', 'pp', 'sites', 'bdc'].forEach(k => { S[k] = null; S.at[k] = 0; }); ['ov', 'an', 'inv', 'pace', 'golive', 'money', 'conn', 'plan', 'events', 'actions', 'rules'].forEach(k => { S[k] = null; S.at[k] = 0; }); if (!S.review) { try { localStorage.setItem('dbx.tid', tid); } catch (_) {} } }

// role permissions (from the server's own role table in the overview)
export const canAct = dept => { const r = S.ov && S.ov.roles && S.ov.roles[S.ov.role || S.role]; return !r || r.act.includes(dept); };
export const canView = dept => { const r = S.ov && S.ov.roles && S.ov.roles[S.ov.role || S.role]; return !r || r.view.includes(dept); };
export const isGM = () => (S.ov && S.ov.role || S.role) === 'gm';
export const roleLabel = r => (S.ov && S.ov.roles && S.ov.roles[r] && S.ov.roles[r].label) || r;

// delegated actions
export const ACT = {};
export const INP = {};
export const SUB = {};
export function wire(root = document) {
  root.addEventListener('click', e => { const el = e.target.closest('[data-act]'); if (!el || el.disabled) return; const st = e.target.closest('summary, [data-stop]'); if (st && st !== el && el.contains(st)) return; const fn = ACT[el.dataset.act]; if (fn) { e.preventDefault(); fn(el, e); } });
  root.addEventListener('input', e => { const el = e.target.closest('[data-in]'); if (el && INP[el.dataset.in]) INP[el.dataset.in](el, e); });
  root.addEventListener('change', e => { const el = e.target.closest('[data-ch]'); if (el && INP[el.dataset.ch]) INP[el.dataset.ch](el, e); });
  root.addEventListener('submit', e => { const f = e.target.closest('[data-form]'); if (f && SUB[f.dataset.form]) { e.preventDefault(); SUB[f.dataset.form](f, e); } });
}
export let repaint = () => {};
export const setRepaint = f => { repaint = f; };
export const pts = arr => `<ul class="pts">${arr.map(p => `<li>${esc(p)}</li>`).join('')}</ul>`;
export const skeleton = (msg = 'Loading…') => `<div class="empty"><span class="spin"></span>${esc(msg)}</div>`;
export const errBox = (e, retry = 'reload') => `<div class="empty" role="alert"><b>Could not load this</b><p>${esc(errText(e))}</p><button class="btn sm" data-act="${retry}">Try again</button></div>`;
export const tabsHtml = (list, cur, act = 'tab') => `<div class="tabs" role="tablist">${list.map(([k, l, n]) => `<button class="tab${cur === k ? ' on' : ''}" role="tab" aria-selected="${cur === k}" data-act="${act}" data-k="${esc(k)}">${esc(l)}${n != null ? `<i>${n}</i>` : ''}</button>`).join('')}</div>`;
export const how = (summary, body) => `<details class="how"><summary>${esc(summary)}</summary><div class="hb">${body}</div></details>`;
