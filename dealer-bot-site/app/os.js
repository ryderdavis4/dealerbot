/* Dealer Bot OS · command center, department views, Action Center, specialists, calculator, pilot plan.
   Data: /api/engine/<tenant>/... (Profit Engine). Rules: no invented numbers, every $ has a tag + "how calculated", nothing is sent from here,
   role gating mirrors the server (server is authoritative). 3D is lazy-loaded and optional: the 2D map is always there. */
(() => {
'use strict';
const D = window.DBX; if (!D) return;
const { $, $$, esc, money } = D;
const API = new URL('../api/engine/', location.href).href;
const PAPI = new URL('../api/pricing/', location.href).href;
const CT = { timeZone: 'America/Chicago' };
const LS = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { } } };

const V2 = new URL('../api/v2/', location.href).href;
const AREAS = ['sales', 'leads', 'inventory', 'pricing', 'service', 'fi', 'retention', 'profit', 'calc'];
const ALABEL = { sales: 'Sales', leads: 'Leads', inventory: 'Inventory', pricing: 'Pricing', service: 'Service', fi: 'F&I', retention: 'Retention', profit: 'Profit', calc: 'Profit calculator' };
const AWHY = { sales: 'Sold / lost / appointment outcomes', leads: 'Inbound leads and how fast they are answered', inventory: 'Units, age and holding cost', pricing: 'Your prices against same-brand rivals', service: 'Declined work and appointments', fi: 'Product penetration and PVR', retention: 'Past buyers in a trade or lease-end window', profit: 'Where every dollar found ends up', calc: 'Your own store numbers' };
const TABS = [['os', 'Command'], ['brief', 'Briefing'], ['rivals', 'Rival moves'], ['money', 'Where is the money?'], ['actions', 'Action Center'], ['agents', 'Specialists'], ['inventory', 'Inventory'], ['leads', 'Leads'], ['profit', 'Profit engine'], ['calc', 'Profit calculator'], ['pilot', '30-day pilot'], ['setup', 'Set up my store'], ['golive', 'Go-live checklist'], ['proof', 'Proof']];
const AG_MONO = { cmo: 'CM', customer_psychology: 'CP', competitor_intel: 'CI', analytics: 'An', marketing: 'Mk', content_strategy: 'CS', search_engine: 'SE', copywriting: 'Cw', creative_director: 'CD', social_media: 'SM', distributor: 'Di', outbound_sales: 'OS', cro: 'CR' };
const ROLE_ORDER = ['gm', 'gsm', 'sales_mgr', 'used_mgr', 'internet_mgr', 'service_mgr', 'fi_mgr', 'salesperson'];
const OPEN_ST = ['New', 'Expired'], ACTIONED_ST = ['Assigned', 'In progress', 'Waiting'];
const O = { tid: null, d: null, inv: null, hist: null, money: null, err: null, loading: false, at: 0, role: LS.get('dbos.role', 'gm'), theme: LS.get('dbos.theme', 'dark'), motion: LS.get('dbos.motion', 'auto'),
  show: null, flash: null, scene: null, f: { dept: 'all', status: 'open', agent: 'all', q: '', cond: 'all', cls: 'all', sort: 'age', lead: 'all', astatus: 'open', iq: '' }, calcOut: null, moneyBusy: false };
D.OS = O;

/* ---------------- theme + motion (persisted) ---------------- */
function applyTheme() { const h = document.documentElement; h.dataset.theme = O.theme; h.style.colorScheme = O.theme; const m = document.querySelector('meta[name=color-scheme]'); if (m) m.content = O.theme;
  const tc = document.querySelector('meta[name=theme-color]'); if (tc) tc.content = O.theme === 'light' ? '#f6f4ef' : '#000000';
  h.dataset.motion = O.motion === 'reduce' ? 'reduce' : O.motion === 'full' ? 'full' : 'auto'; if (O.scene) { O.scene.setTheme(O.theme === 'light'); O.scene.setReduce(reduced()); } }
const reduced = () => O.motion === 'reduce' || (O.motion !== 'full' && matchMedia('(prefers-reduced-motion: reduce)').matches);
applyTheme();

/* ---------------- helpers ---------------- */
const usd = n => n == null ? 'needs input' : (n < 0 ? '−' : '') + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
const ct = iso => { if (!iso) return 'unknown'; const d = new Date(iso); return isNaN(d) ? String(iso) : d.toLocaleString('en-US', { ...CT, month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' CT'; };
const dayCT = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleDateString('en-US', { ...CT, month: 'short', day: 'numeric' }); };
const agoTxt = iso => { if (!iso) return 'never'; const m = (Date.now() - new Date(iso).getTime()) / 60000; if (isNaN(m)) return 'unknown'; return m < 1 ? 'just now' : m < 90 ? Math.round(m) + ' min ago' : m < 2880 ? (m / 60).toFixed(1) + ' h ago' : Math.round(m / 1440) + ' d ago'; };
const tagCls = t => 't-' + String(t || '').toLowerCase().replace(/\s+/g, '-');
const TAGTIP = { ACTUAL: 'Read from a real source (dealer site, CRM feed)', DEMO: 'Simulated demo data, fictional', 'USER INPUT': 'Typed in by the dealer', ESTIMATED: "Computed from a formula shown on the item (not a forecast)", MEASURED: 'Observed in data after the fact; no causation claimed', FORECAST: 'A projection (Dealer Bot makes none today)' };
const tag = t => t ? `<span class="os-tag ${tagCls(t)}" title="${esc(TAGTIP[t] || t)}" data-testid="tag-${esc(tagCls(t).slice(2))}">${esc(t)}</span>` : '';
const roleLabel = r => (O.d && O.d.roles && O.d.roles[r] && O.d.roles[r].label) || r;
const isDemo = () => !!(O.d ? O.d.tenant.demo : D.isDemo());
const canAct = dept => !O.d || !O.d.roles || !O.d.roles[O.d.role] || O.d.roles[O.d.role].act.includes(dept);
const canView = dept => !O.d || !O.d.roles || !O.d.roles[O.d.role] || O.d.roles[O.d.role].view.includes(dept);
const stLabel = s => ({ New: 'Open', Expired: 'Overdue', Assigned: 'Actioned', 'In progress': 'Actioned', Waiting: 'Actioned', Completed: 'Completed', Rejected: 'Rejected', Snoozed: 'Snoozed' }[s] || s);
const stCls = s => OPEN_ST.includes(s) ? 'open' : ACTIONED_ST.includes(s) || s === 'Completed' ? 'act' : s === 'Rejected' ? 'bad' : '';
const carSvg = '<svg viewBox="0 0 120 50" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M8 34l6-12c2-4 5-6 10-6h44c6 0 9 2 13 7l10 8c4 1 7 3 7 7v3H8z"/><circle cx="32" cy="38" r="6" fill="var(--os-panel2)"/><circle cx="90" cy="38" r="6" fill="var(--os-panel2)"/><path d="M40 17l-4 11M74 17l6 11"/></svg>';
const toast = (t, s, h) => D.toast(t, s, h);

/* ---------------- API ---------------- */
async function api(path, opt = {}) {
  if (opt.body !== undefined && !O.csrf) await ensureCsrf();
  const c = new AbortController(); const to = setTimeout(() => c.abort(), opt.ms || 25000);
  try {
    const r = await fetch(API + path, { method: opt.body !== undefined ? 'POST' : 'GET', signal: c.signal, credentials: 'same-origin', headers: { Accept: 'application/json', 'X-DB-Role': O.role, ...(opt.body !== undefined ? { 'Content-Type': 'application/json', ...(O.csrf ? { 'X-CSRF-Token': O.csrf } : {}) } : {}) }, body: opt.body !== undefined ? JSON.stringify(opt.body) : undefined });
    const ct_ = r.headers.get('content-type') || ''; if (!ct_.includes('json')) throw Object.assign(new Error('The Profit Engine API is not available on this server.'), { status: 0 });
    const j = await r.json(); if (!r.ok) throw Object.assign(new Error(j.error || 'HTTP ' + r.status), { status: r.status, details: j.details }); return j;
  } finally { clearTimeout(to); }
}
async function papi(path, body) {
  if (body !== undefined && !O.csrf) await ensureCsrf();
  const r = await fetch(PAPI + path, { method: body !== undefined ? 'POST' : 'GET', credentials: 'same-origin', headers: { Accept: 'application/json', 'X-DB-Role': O.role === 'salesperson' ? 'sales' : 'manager', ...(body !== undefined ? { 'Content-Type': 'application/json', ...(O.csrf ? { 'X-CSRF-Token': O.csrf } : {}) } : {}) }, body: body !== undefined ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(j.error || 'HTTP ' + r.status), { details: j.details }); return j;
}
const tid = () => encodeURIComponent(D.T.id);
async function load(force) {
  if (!D.T) return; if (O.loading) return;
  if (O.tid !== D.T.id) { Object.assign(O, { tid: D.T.id, d: null, inv: null, hist: null, money: null, err: null, at: 0 }); }
  if (!force && O.d && Date.now() - O.at < 60000) return;
  O.loading = true;
  try {
    if (String(D.T.id).startsWith('local-')) throw Object.assign(new Error('This dealership only exists in this browser (no synced data yet).'), { status: 404, local: true });
    O.d = await api(`${tid()}/overview`); O.err = null; O.at = Date.now();
    try { O.pace = await api(`${tid()}/pace`); } catch { O.pace = null; }
    if (O.d.role) O.role = O.d.role;
  } catch (e) { O.err = e; O.d = null; }
  O.loading = false; if (D.route()[0] === 'os') paint();
}
async function loadInv(force) { if (O.inv && !force) return; try { O.inv = await api(`${tid()}/inventory`); } catch (e) { O.inv = { error: e.message, units: [] }; } if (D.route()[0] === 'os') paint(true); }
async function loadHist() { try { O.hist = await api(`${tid()}/history`); } catch (e) { O.hist = { events: [], learning: [], error: e.message }; } if (D.route()[0] === 'os') paint(true); }
async function loadMoney() { try { const r = await fetch(new URL('../api/vin/', location.href).href + tid() + '/money?days=30', { headers: { Accept: 'application/json' } }); const j = r.ok ? await r.json() : null; O.money = j || { error: 'not available' }; } catch { O.money = { error: 'not available' }; } if (D.route()[0] === 'os') paint(true); }

/* ---------------- routing ---------------- */
const sub = () => { const r = D.route(); return r[0] === 'os' ? (r[1] || 'os') : 'os'; };
function go(v) { const root = $('#os-root'); const h = v === 'os' ? '#/os' : '#/os/' + v; if (root && !reduced()) { root.classList.add('out'); setTimeout(() => { location.hash = h; }, 200); } else location.hash = h; }
D.osGo = go;

/* ---------------- entry points used by the app shell ---------------- */
D.osView = () => { disposeScene(); applyTheme(); const T = D.T; if (O.tid !== (T && T.id)) { O.d = null; O.inv = null; O.hist = null; O.money = null; O.show = null; }
  setTimeout(() => { if (!O.d && !O.err) load(); else paint(); }, 0);
  return `<div id="os-root" class="os os-view in" data-testid="os-root">${O.d || O.err ? '' : '<div class="os-empty" data-testid="os-loading"><h3>Loading the command center…</h3>Reading your latest prices, leads and inventory.</div>'}</div>`; };
const PREV_AFTER = D.afterRender;
D.afterRender = cur => { if (PREV_AFTER) PREV_AFTER(cur); };

function paint(keep) {
  const root = $('#os-root'); if (!root) return; const sy = window.scrollY; const v = sub();
  if (v !== 'os') disposeScene();
  else if (keep && O.scene && $('#os-stage canvas')) { const old = $('#os-stage'), fo = document.activeElement; const fk = fo && fo.dataset && fo.dataset.in, fs = fk && fo.selectionStart; root.innerHTML = page(v); const nw = $('#os-stage'); if (nw && old) nw.replaceWith(old); updateHomeDynamic(); window.scrollTo(0, sy); if (fk) { const e2 = $(`[data-in="${fk}"]`); if (e2) { e2.focus(); try { e2.setSelectionRange(fs, fs); } catch { } } } return; }
  if (v === 'os') disposeScene();
  const fo = document.activeElement; const fk = keep && fo && fo.dataset && fo.dataset.in, fs = fk && fo.selectionStart;
  root.classList.remove('out'); root.innerHTML = page(v);
  if (fk) { const e2 = $(`[data-in="${fk}"]`); if (e2) { e2.focus(); try { e2.setSelectionRange(fs, fs); } catch { } } }
  root.classList.add('in'); root.dataset.view = v; document.title = `${(TABS.find(t => t[0] === v) || [0, ALABEL[v] || 'Command'])[1]} · Dealer Bot`;
  if (v === 'os') mountStage();
  if (v === 'inventory') loadInv(); if (v === 'actions' || v === 'profit' || v === 'brief') { if (!O.hist) loadHist(); } if ((v === 'profit' || v === 'sales') && !O.money) loadMoney();
  if (v === 'calc' || v === 'pilot') calcRefresh();
  if (v === 'proof' && !O.money) loadMoney();
  if (v === 'setup' && !O.golive && O.d) loadGolive().then(() => { if (sub() === 'setup') paint(true); });
  window.scrollTo(0, keep ? sy : 0);
  if (O.flash) { const id = O.flash; O.flash = null; setTimeout(() => $$(`[data-opp="${CSS.escape(id)}"]`).forEach(e => e.classList.add('flash')), 30); }
}

/* ---------------- page frame ---------------- */
const VIEW_DEPT = { sales: 'sales', service: 'service', fi: 'fi', retention: 'retention', pricing: 'pricing' };
function page(v) {
  if (v === 'setup' && (O.err || !O.d)) return `<div class="os-crumb"><a class="os-btn sm" href="../">← Dealer Bot home</a></div>` + setupView({ tenant: { name: '' }, role: 'gm' });
  if (O.err) return errView();
  if (!O.d) return '<div class="os-empty" data-testid="os-loading"><h3>Loading the command center…</h3></div>';
  const d = O.d; let body;
  if (v === 'os') body = home(d);
  else if (v === 'brief') body = briefView(d);
  else if (v === 'rivals') body = rivalsView(d);
  else if (v === 'money') body = moneyTable(d);
  else if (v === 'actions') body = actionsView(d);
  else if (v === 'agents') body = agentsView(d);
  else if (v === 'inventory') body = inventoryView(d);
  else if (v === 'leads') body = leadsView(d);
  else if (v === 'profit') body = profitView(d);
  else if (v === 'calc') body = calcView(d);
  else if (v === 'pilot') body = pilotView(d);
  else if (v === 'setup') body = setupView(d);
  else if (v === 'golive') body = goliveView(d);
  else if (v === 'proof') body = proofView(d);
  else if (VIEW_DEPT[v]) body = deptView(d, v);
  else body = home(d);
  const crumb = v === 'os' ? '' : `<div class="os-crumb"><button data-a="os-go" data-v="os" data-testid="os-back">← Command center</button><span>/</span><span>${esc(ALABEL[v] || (TABS.find(t => t[0] === v) || [0, v])[1])}</span></div>`;
  return header(d, v) + tabBar(v, d) + crumb + body;
}
function errView() {
  const e = O.err; const local = e && e.local;
  return `<div class="os-panel os-pad" data-testid="os-error"><h2>${local ? 'This store has no synced data yet' : 'The Profit Engine could not load'}</h2><p class="os-note">${esc(e && e.message || 'error')}${local ? ' Add your dealership from “Add a dealership…” so Dealer Bot can read your public prices, or switch to the demo store.' : ''}</p>
    <div class="os-row"><button class="os-btn p" data-a="os-reload" data-testid="os-retry">Try again</button><button class="os-btn" data-a="os-demo">Open the demo store</button></div></div>`;
}
function tabBar(v, d) {
  const vis = TABS.filter(([k]) => k !== 'agents' || true);
  const n = { actions: d.opps.filter(o => OPEN_ST.includes(o.status) && !o.gone).length };
  return `<div class="os-tabs" role="tablist" aria-label="Dealer Bot OS views">${vis.map(([k, l]) => `<button class="os-btn sm ${((v === k) || (v === 'os' && k === 'os')) ? 'p' : ''}" role="tab" aria-selected="${v === k}" data-a="os-go" data-v="${k}" data-testid="os-tab-${k}">${esc(l)}${n[k] ? `<span class="n" style="opacity:.7">${n[k]}</span>` : ''}</button>`).join('')}</div>`;
}
function header(d, v) {
  const now = new Date(); const dateTxt = now.toLocaleDateString('en-US', { ...CT, weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
  const f = d.freshness; const chk = (f.manual && f.manual.at) ? `last manual check ${agoTxt(f.manual.at)}` : 'no manual check yet';
  const roles = ROLE_ORDER.map(r => `<option value="${r}" ${d.role === r ? 'selected' : ''}>${esc(roleLabel(r))}</option>`).join('');
  const sandbox = d.mode === 'sandbox';
  const stores = D.tenants.filter(t => t.kind === 'demo' || O.showAll).map(t => `<option value="${esc(t.id)}" ${t.id === D.T.id ? 'selected' : ''}>${esc(t.name)}${t.kind === 'demo' ? ' (demo)' : ''}</option>`).join('') + (D.tenants.some(t => t.id === D.T.id && t.kind !== 'demo') && !O.showAll ? `<option value="${esc(D.T.id)}" selected>${esc(D.T.name)}</option>` : '');
  return `<div class="os-head"><div class="t">
      <div class="os-row" style="gap:8px"><span class="os-eyebrow">${esc(dateTxt)}</span>${isDemo() ? '<span class="os-badge-demo" data-testid="demo-badge" title="Every number here is simulated. Names are fictional.">DEMO DATA</span>' : tag('ACTUAL')}</div>
      <div class="os-greet" data-testid="os-greet">${esc(d.briefing.greeting)}${d.tenant.name ? ', ' + esc(d.tenant.name.split(' ').slice(0, 2).join(' ')) + ' team' : ''}.</div>
      <details class="os-fresh-d" data-testid="os-fresh-d"><summary><span class="os-note">Viewing as <b>${esc(roleLabel(d.role))}</b>${sandbox ? ' (demo role switch)' : ''} · ${isDemo() ? 'fictional store, simulated data' : 'real public prices'} · prices refreshed every ${f.refresh_hours} h, not real time · nothing here sends anything</span></summary>
        <div class="os-fresh" data-testid="os-fresh">${f.stores.map(s => `<span class="os-fchip ${esc(s.state)}" title="${esc(s.status || '')}"><i></i>${esc(s.name)} · read ${esc(ct(s.captured_at))} (${esc(agoTxt(s.captured_at))})${s.errors && s.errors.length ? ' · last error: ' + esc(String(s.errors[0]).slice(0, 80)) : ''}</span>`).join('')}</div>
        <div class="os-src" style="margin-top:6px">${esc(f.cadence_note)} Next read expected about ${esc(ct(f.next_expected))}; ${esc(chk)}.</div></details></div>
    <div class="os-ctl">
      <select class="os-inp" data-in="os-store" aria-label="Store" data-testid="os-store">${stores}${O.showAll ? '' : ''}<option value="__new">+ Add a dealership…</option></select>
      ${sandbox ? `<select class="os-inp" data-in="os-role" aria-label="View as role" data-testid="os-role">${roles}</select>` : `<span class="os-chip" data-testid="os-role-fixed" title="Your role comes from your sign-in">${esc(roleLabel(d.role))}</span>`}
      ${isDemo() || d.mode === 'sandbox' ? `<button class="os-btn sm money" data-a="os-go" data-v="setup" data-testid="os-setup-cta">Set up my store</button>` : `<button class="os-btn sm" data-a="os-go" data-v="golive" data-testid="os-golive-cta">Go-live checklist</button>`}
      <button class="os-btn sm" data-a="os-theme" data-testid="os-theme" aria-label="Toggle light or dark">${O.theme === 'light' ? '☾ Dark' : '☀ Light'}</button>
      <button class="os-btn sm" data-a="os-motion" data-testid="os-motion" title="Reduce motion">${reduced() ? 'Motion: reduced' : 'Motion: on'}</button>
    </div></div>`;
}

/* ---------------- cards ---------------- */
function amt(o) { return o.value == null ? (o.no_dollars ? `<span class="amt none">no dollar value (${esc('count only')})</span>` : `<span class="amt none" data-testid="needs-input">needs input: ${esc(o.needs || 'inputs')}</span>`) : `<span class="amt os-num">${usd(o.value)}</span> ${tag(o.value_tag)}${o.overlap ? ' <span class="os-tag" title="Overlaps other opportunities, so it is not added to the total">not in total</span>' : ''}`; }
function oppCard(o, opt = {}) {
  const st = stLabel(o.status); const closed = ['Completed', 'Rejected'].includes(o.status);
  const flip = O.flip === o.id ? ' flip' : '';
  const lead = o.lead ? `<span class="os-chip ${{ HOT: 'hot', 'AT RISK': 'risk', 'FOLLOW-UP': 'fu' }[o.lead.state] || 'react'}">${esc(o.lead.state)}</span>` : (o.type === 'lead_reactivation' ? '<span class="os-chip react">REACTIVATION</span>' : '');
  const ag = o.agent && O.d.agents.find(a => a.id === o.agent);
  return `<article class="os-oc ${closed ? 'closed' : ''}" data-opp="${esc(o.id)}" data-testid="opp-card">
    <div class="h"><span class="rk" title="Rank by score: ${esc(String(o.score))}">${o.rank || '·'}</span><div class="tt">${esc(o.title)}</div></div>
    <div class="meta">${amt(o)}</div>
    <div class="meta"><span class="os-pill ${stCls(o.status)}${flip}" data-testid="opp-status">${esc(st)}</span><span class="os-chip">${esc(ALABEL[o.dept])}</span>${lead}${ag ? `<span class="os-chip" title="Specialist that found this">${esc(ag.name)}</span>` : ''}<span class="os-chip" title="Owner">${esc(o.owner_label)}</span></div>
    <div class="why">${esc(o.why)}</div>
    <div class="os-src">Deadline ${esc(ct(o.deadline))}</div>
    <div class="act">${o.can_act && !closed ? `${OPEN_ST.includes(o.status) ? `<button class="os-btn money sm" data-a="os-quick" data-id="${esc(o.id)}" data-act="approve" data-testid="opp-take">TAKE ACTION</button>` : ''}<button class="os-btn sm" data-a="os-open" data-id="${esc(o.id)}" data-panel="assign" data-testid="opp-assign">ASSIGN</button>` : ''}<button class="os-btn sm" data-a="os-open" data-id="${esc(o.id)}" data-testid="opp-details">VIEW DETAILS</button></div>
    ${!o.can_act && !closed ? `<div class="os-src">Your role (${esc(roleLabel(O.d.role))}) can view this; ${esc(o.owner_label)} decides.</div>` : ''}
  </article>`;
}
const topOpps = (d, n = 5) => d.opps.filter(o => !o.gone && OPEN_ST.includes(o.status)).slice(0, n);
function scoreLine(d) {
  const all = Object.values(d.scoreboard); const S = k => all.reduce((a, s) => a + (s[k] || 0), 0);
  return { found: S('found'), foundV: S('found_value'), acted: S('actioned'), actedV: S('actioned_value'), done: S('completed'), rej: S('rejected'), res: S('result_usd'), resN: S('results_entered'), meas: S('measured') };
}

/* ---------------- HOME: command center ---------------- */
function totalsBlock(d) {
  const t = d.totals; const demo = d.tenant.demo; const total = demo ? t.estimated : t.estimated;
  const rows = AREAS.filter(a => a !== 'calc').filter(a => d.depts[a]).map(a => ({ id: a, ...d.depts[a] }));
  const mx = Math.max(1, ...rows.map(r => r.value || 0));
  const dTag = demo ? 'DEMO' : 'ESTIMATED';
  return `<div class="os-panel os-engine" data-testid="os-engine">
    <div class="os-eyebrow">Money engine · total opportunity</div>
    <div><span class="os-total os-num" id="os-total" data-testid="os-total">${usd(total)}</span> ${tag(dTag)}</div>
    <div class="os-note">Sum of ${t.counted} opportunities that have a documented formula. Exposure and estimates, not profit, not a forecast.${t.needs_input ? ` <b>${t.needs_input}</b> more have no dollar value yet because an input is missing.` : ''}
      ${demo && t.demo ? ` Includes ${usd(t.demo)} from simulated Service, F&I, Retention and marketing areas (DEMO).` : ''}</div>
    <details class="os-how" data-testid="total-how"><summary>How is this calculated?</summary><div class="b">${esc(t.note)}<table>${rows.filter(r => r.connected).map(r => `<tr><td>${esc(r.label)}</td><td class="os-num">${usd(r.value)}</td></tr>`).join('')}</table><p class="os-src">Each row is the sum of its open opportunities that have a formula. Open one to see its inputs and where each came from.</p></div></details>
    <button class="os-btn money big" data-a="os-show" data-testid="show-money" id="show-money">SHOW ME WHERE THE MONEY IS</button>
    <div class="os-bars" data-testid="os-bars">${rows.map(r => `<button class="os-bar ${r.connected ? '' : 'off'}" data-a="os-area" data-area="${r.id}" title="${r.connected ? esc(AWHY[r.id]) : 'Not connected: ' + esc(r.needs || '')}"><span>${esc(r.label)}</span><span class="tr"><i style="width:${r.connected && r.value ? Math.max(3, Math.round(100 * r.value / mx)) : 0}%"></i></span><span class="os-num">${r.connected ? (r.value ? usd(r.value) : '$0') : 'not connected'}</span></button>`).join('')}</div>
    <div class="os-src">${esc(d.lead_source ? 'Leads: ' + d.lead_source : 'Leads: not connected')} · updated ${esc(agoTxt(d.generated_at))}</div>
  </div>`;
}
function tiles(d, compact) {
  const tl = AREAS.map(a => {
    if (a === 'calc') return `<button class="os-tile normal" data-a="os-area" data-area="calc" data-testid="tile-calc"><b>Profit calculator</b><span class="v">Your numbers</span><small>${esc(AWHY.calc)}</small></button>`;
    const x = d.depts[a]; if (!x) return `<button class="os-tile locked" disabled title="Not available to your role"><b>${esc(ALABEL[a])}</b><span class="v">–</span><small>Not in your role's view</small></button>`;
    const st = x.connected ? x.state : 'off';
    return `<button class="os-tile ${st}" data-a="os-area" data-area="${a}" data-testid="tile-${a}"><b>${esc(x.label)}${x.connected ? tag(x.tag) : ''}</b><span class="v os-num">${x.connected ? usd(x.value || 0) : 'needs data'}</span><small>${x.connected ? `${x.open} open · ${{ opportunity: 'high opportunity', attention: 'needs attention', normal: 'normal', off: '' }[st]}` : esc((x.needs || '').split('(')[0])}</small></button>`;
  }).join('');
  return tl;
}
function home(d) {
  const tot = d.totals; const sl = scoreLine(d);
  const noWebgl = !O.webgl;
  const stage = `<div class="os-panel os-stage-wrap" data-testid="os-stage-wrap"><div id="os-stage" data-testid="os-stage" role="group" aria-label="Dealership command center: eight departments, the profit calculator and 13 specialists">
    <div class="os-stage-note" id="os-stage-note"></div><div id="os-labels"></div>${noWebgl ? '' : ''}</div>
    <div class="os-map2d ${O.webgl ? 'os-tiles-compact' : ''}" id="os-map2d" data-testid="os-map2d">${O.webgl === true ? tiles(d, true) : '<div class="os-tile core" data-testid="tile-core"><b>Total opportunity</b><span class="v os-num">' + usd(tot.estimated) + '</span><small>' + tot.counted + ' opportunities with a formula</small></div>' + tiles(d)}</div>
    <div class="os-stage-bar"><span class="os-legend"><span><i style="background:var(--os-amber)"></i>high opportunity</span><span><i style="background:var(--os-mint)"></i>normal</span><span><i style="background:var(--os-coral)"></i>needs attention</span><span><i style="background:var(--os-slate)"></i>not connected</span></span></div></div>`;
  return `<section class="os-top" data-testid="os-top">${stage}${totalsBlock(d)}</section>
  ${paceBlock(d)}
  <div id="os-show-slot">${showPanel(d)}</div>
  <section class="os-sec"><div class="os-sh"><h2>Rival moves</h2>${tag(d.tenant.demo ? 'DEMO' : 'ACTUAL')}<span class="grow"></span><button class="os-btn sm" data-a="os-go" data-v="rivals">All rival moves</button></div>${rivalHero(d, 2)}</section>
  <section class="os-sec"><div class="os-sh"><h2>Top opportunities</h2><span class="os-src">ranked by estimated $ impact, urgency, probability, time-sensitivity and intent</span><span class="grow"></span><button class="os-btn sm" data-a="os-go" data-v="money">Where is the money?</button></div>
    <div class="os-grid os-auto" data-testid="top-opps">${topOpps(d, 6).map(o => oppCard(o)).join('') || '<div class="os-empty"><h3>Nothing open right now</h3>Every current opportunity has been decided.</div>'}</div></section>
  <section class="os-sec"><div class="os-sh"><h2>Specialist team</h2><span class="os-src">13 specialists watch your data. Click one to see what it found.</span><span class="grow"></span><button class="os-btn sm" data-a="os-go" data-v="agents">Open the roster</button></div>${agentStrip(d)}</section>
  <section class="os-sec"><div class="os-sh"><h2>Scoreboard</h2><span class="os-src">only what is recorded here</span></div>${scoreboard(d, sl)}</section>`;
}
function scoreboard(d, sl) {
  const L = d.learning;
  return `<div class="os-grid os-g4" data-testid="scoreboard">
    <div class="os-panel os-pad"><div class="os-eyebrow">Found</div><div class="os-greet os-num" data-testid="sb-found">${sl.found}</div><div class="os-src">${usd(sl.foundV)} ${tag('ESTIMATED')} in ${sl.found} opportunities</div></div>
    <div class="os-panel os-pad"><div class="os-eyebrow">Actioned</div><div class="os-greet os-num" data-testid="sb-actioned">${sl.acted}</div><div class="os-src">${usd(sl.actedV)} of estimated exposure now has an owner and a deadline</div></div>
    <div class="os-panel os-pad"><div class="os-eyebrow">Results recorded</div><div class="os-greet os-num" data-testid="sb-results">${sl.resN ? usd(sl.res) : '–'}</div><div class="os-src">${sl.resN ? `${sl.resN} result${sl.resN > 1 ? 's' : ''} typed in by your team ${tag('USER INPUT')}` : 'No results entered yet. Complete an action and type what happened.'}${sl.meas ? ` ${sl.meas} price change${sl.meas > 1 ? 's' : ''} seen live on your site ${tag('MEASURED')}` : ''}</div></div>
    <div class="os-panel os-pad"><div class="os-eyebrow">Learning</div><div class="os-greet os-num" data-testid="sb-learning">${L.decisions}</div><div class="os-src">decisions recorded (${sl.done} completed, ${sl.rej} rejected). ${L.decisions < 5 ? 'Ranking adjusts after 5 decisions on a recommendation type.' : 'Ranking is nudged by accept rate (max ±15%).'}</div></div></div>`;
}
function agentStrip(d) {
  return `<div class="os-grid os-auto" data-testid="agent-strip">${d.agents.map(a => agentTile(a)).join('')}</div>`;
}
const agCls = a => a.status === 'needs data' ? 'needs' : a.status === 'monitoring' ? 'monitoring' : 'opportunity';
function agentTile(a) {
  return `<button class="os-ag ${agCls(a)}" data-a="os-agent" data-id="${esc(a.id)}" data-testid="agent-${esc(a.id)}"><div class="os-row" style="flex-wrap:nowrap"><span class="mono">${AG_MONO[a.id] || '··'}</span><div><div class="nm">${esc(a.name)}</div><div class="os-src">${esc(a.group)}</div></div></div>
    <div class="st">${a.status === 'opportunity detected' ? '● ' : a.status === 'needs data' ? '○ ' : '◐ '}${esc(a.status)}</div>
    <div class="os-src">${a.status === 'needs data' ? 'needs ' + esc(a.needs) : a.open ? `${a.open} open · ${a.open_value ? usd(a.open_value) + ' ' + esc(a.value_tag) : 'no dollar value'}` : 'watching: ' + esc(a.watches[0])}</div></button>`;
}

/* ---------------- rival moves (hero) ---------------- */
function rivalHero(d, limit) {
  const mv = d.rival_moves || []; const can = canAct('pricing');
  const bar = `<div class="os-row" style="margin-bottom:var(--s-3)"><span class="os-note" data-testid="rival-fresh">Rival prices refreshed every ${d.freshness.refresh_hours} hours (not real time). Last read ${esc(ct(d.freshness.worst.oldest_capture))} (${esc(agoTxt(d.freshness.worst.oldest_capture))}).</span><span class="grow" style="flex:1"></span>
    <button class="os-btn sm" data-a="os-check" data-testid="check-rivals" ${can ? '' : 'disabled title="Your role cannot start a rival check"'}>Check rivals now</button>
    <select class="os-inp" style="width:auto;min-height:30px;font-size:12.5px" data-in="os-hours" aria-label="Refresh cadence (hours)" data-testid="cadence" ${d.role === 'gm' || d.role === 'gsm' ? '' : 'disabled'}>${[3, 4, 6, 8, 12, 24].map(h => `<option value="${h}" ${h === d.freshness.refresh_hours ? 'selected' : ''}>every ${h} h</option>`).join('')}</select></div>`;
  if (!canView('pricing')) return '<div class="os-empty">Your role does not include Pricing.</div>';
  if (!mv.length) return `<div class="os-hero" data-testid="rival-hero">${bar}<div class="os-empty"><h3>No rival price moves in the last 14 days on units you stock</h3>${d.freshness.stores.length > 1 ? 'Rival prices are being watched. A move will appear here with a price-match draft.' : 'Add same-brand rivals in Pricing → Costs & rules to watch their prices.'}</div></div>`;
  return `<div class="os-hero" data-testid="rival-hero">${bar}<div class="os-grid" style="gap:var(--s-3)">${mv.slice(0, limit || 99).map(m => moveCard(m, d)).join('')}</div>${limit && mv.length > limit ? `<p class="os-src" style="margin-top:8px">${mv.length - limit} more in Rival moves.</p>` : ''}
    <p class="os-src" style="margin-top:10px">Source: rival advertised prices read from their public sites (${esc(m0src(d))}); not their deal or out-the-door price. Price changes only leave as manager-approved drafts; approving here records the decision and creates drafts. Nothing is sent and nothing on any website changes. Site terms-of-use review is still open.</p></div>`;
}
const m0src = d => (d.rival_moves[0] && d.rival_moves[0].source) || '';
function moveCard(m, d) {
  return `<div class="os-move" data-testid="rival-move"><div><div class="os-eyebrow">${m.kind === 'price_drop' ? 'Rival dropped a price' : 'Rival raised a price'} · ${esc(ct(m.at))}</div>
      <div class="who">${esc(m.rival)}</div><div class="os-note">${esc(m.rival_unit)}</div>
      <div class="delta ${m.kind === 'price_drop' ? 'dn' : 'up'} os-num">${usd(m.from)} → ${usd(m.to)} <small style="font-size:13px">(${m.delta < 0 ? '−' : '+'}${usd(Math.abs(m.delta)).replace('−', '')})</small></div><div class="os-row" style="gap:6px;margin-top:6px">${tag(m.tag)}<span class="os-src">${esc(m.source)}</span></div></div>
    <div>${m.units.map(u => {
      const o = d.opps.find(x => x.id === u.opp_id);
      return `<div class="os-mu"><div><div class="n">${esc(u.name)} · ${esc(u.stock)}</div><div class="os-src">You advertise ${usd(u.price)} · gap ${usd(u.gap)} · ${u.position === 'higher' ? 'you are higher' : 'you are lower'} · confidence ${esc(u.confidence)}</div>
        <div class="os-src">${u.blocked ? `Blocked: ${esc(u.blocked)}` : `Draft: ${esc({ match: 'match', split: 'split the difference', raise: 'raise', hold: 'hold', review: 'review, then match' }[u.action] || u.action)} → <b>${usd(u.target)}</b> (${u.change < 0 ? '−' : '+'}${usd(Math.abs(u.change)).replace('−', '')}). Margin check: ${u.margin_check && u.margin_check.gross_after != null ? `gross after ${usd(u.margin_check.gross_after)} (${esc(u.margin_check.basis)}${isDemo() ? ', DEMO cost' : ''})` : 'needs the unit cost (Pricing → Costs & rules)'}`}${(u.guardrails || []).length ? ' · ' + esc(u.guardrails.join('; ')) : ''}</div></div>
        <div class="os-row" style="gap:6px">${u.opp_id && o ? (u.can_act && OPEN_ST.includes(u.status) && !u.blocked ? `<button class="os-btn money sm" data-a="os-quick" data-id="${esc(u.opp_id)}" data-act="approve" data-testid="move-approve">Approve draft</button><button class="os-btn sm" data-a="os-open" data-id="${esc(u.opp_id)}" data-panel="modify" data-testid="move-modify">Modify</button><button class="os-btn sm bad" data-a="os-open" data-id="${esc(u.opp_id)}" data-panel="reject" data-testid="move-reject">Reject</button>` : `<span class="os-pill ${stCls(u.status)}">${esc(stLabel(u.status))}</span><button class="os-btn sm" data-a="os-open" data-id="${esc(u.opp_id)}">Details</button>`) : '<span class="os-src">Below the alert threshold</span>'}</div></div>`; }).join('')}</div></div>`;
}
function rivalsView(d) { return `<div class="os-sec" style="margin-top:0"><div class="os-sh"><h2>Rival moves</h2>${tag(d.tenant.demo ? 'DEMO' : 'ACTUAL')}</div>${rivalHero(d)}</div>`; }

/* ---------------- SHOW ME WHERE THE MONEY IS ---------------- */
function showPanel(d) {
  const s = O.show; if (!s) return '';
  const ranked = d.opps.filter(o => !o.gone && o.value != null && !o.overlap && OPEN_ST.includes(o.status) && ['ESTIMATED', 'DEMO'].includes(o.value_tag)).sort((a, b) => b.value - a.value).slice(0, 5);
  const steps = s.steps.slice(0, s.n).map(t => `<div class="os-step"><i>✓</i><span>${t}</span></div>`).join('');
  const sum = ranked.reduce((a, o) => a + o.value, 0);
  return `<section class="os-show os-sec" data-testid="show-panel" aria-live="polite"><div class="os-row"><b>Where the money is</b>${tag(d.tenant.demo ? 'DEMO' : 'ESTIMATED')}<span class="grow" style="flex:1"></span><button class="os-btn sm" data-a="os-show-close">Close</button></div>
    <div style="margin:8px 0">${steps}${s.n < s.steps.length ? '<div class="os-step"><i>…</i><span>analyzing</span></div>' : ''}</div>
    ${s.n >= s.steps.length ? `<div class="os-note" style="margin-bottom:6px">Top ${ranked.length} by estimated dollars: <b class="os-num" data-testid="show-sum">${usd(sum)}</b> of ${usd(d.totals.estimated)} total. Click one for the why.</div>${ranked.map((o, i) => `<button class="os-rk" style="animation-delay:${i * 90}ms" data-a="os-open" data-id="${esc(o.id)}" data-testid="show-rank"><span class="r">${i + 1}</span><span class="t">${esc(o.title)}<div class="os-src">${esc(ALABEL[o.dept])} · owner ${esc(o.owner_label)} · ${esc(o.evidence && o.evidence.rival ? 'rival price read ' + agoTxt(d.freshness.worst.oldest_capture) : o.what.slice(0, 80))}</div></span><span class="a os-num">${usd(o.value)}</span></button>`).join('') || '<div class="os-empty"><h3>No opportunity has a dollar value yet</h3>Enter costs or your assumptions so dollars can be computed. Nothing is invented.</div>'}` : ''}</section>`;
}
function runShow() {
  const d = O.d; if (!d || O.show) return;
  const un = d.opps.filter(o => o.value == null && !o.no_dollars && OPEN_ST.includes(o.status)).length;
  const conn = Object.values(d.depts).filter(x => x.connected).length, off = Object.values(d.depts).filter(x => !x.connected).length;
  O.show = { n: 0, steps: [
    `Reading ${d.inventory.units} units and ${d.freshness.stores.length - 1} rival store${d.freshness.stores.length > 2 ? 's' : ''} (last read ${esc(agoTxt(d.freshness.worst.oldest_capture))}).`,
    `${conn} areas connected${off ? `, ${off} not connected (they show what data they need, not numbers)` : ''}. 13 specialists checked their data.`,
    `Priced ${d.totals.counted} opportunities with a formula${un ? `; ${un} skipped because an input is missing` : ''}.`,
    `Ranked by estimated dollars, urgency, probability, time-sensitivity and intent.`] };
  if (O.scene) { O.scene.analyze(true); O.scene.reset(); }
  $$('#show-money').forEach(b => b.disabled = true);
  const slot = $('#os-show-slot'); const tick = () => { if (!O.show) return; O.show.n++; if (slot) slot.innerHTML = showPanel(O.d);
    if (O.show.n <= O.show.steps.length) setTimeout(tick, reduced() ? 60 : 650);
    else { if (O.scene) { O.scene.analyze(false); } $$('#show-money').forEach(b => b.disabled = false); const sp = $('[data-testid=show-panel]'); if (sp && !reduced()) sp.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } };
  const stageEl = $('#os-stage'); if (stageEl && !reduced() && !$('.os-scan')) { const sc = document.createElement('div'); sc.className = 'os-scan'; stageEl.appendChild(sc); setTimeout(() => sc.remove(), 2800); }
  tick();
}

/* ---------------- detail sheet (why / how calculated / owner / decision) ---------------- */
function openOpp(id, panel) {
  const o = O.d.opps.find(x => x.id === id); if (!o) return; O.sel = id; O.panel = panel || 'view'; renderSheet();
  if (O.scene) O.scene.emphasize(id);
}
function inputsTable(o) { return o.inputs && o.inputs.length ? `<table>${o.inputs.map(i => `<tr><td>${esc(i.label)}${i.note ? `<div class="os-src">${esc(i.note)}</div>` : ''}</td><td class="os-num">${typeof i.value === 'number' ? (String(i.label).toLowerCase().match(/price|cost|gross|gap|rival|holding|order|pvr|total|exposure/) ? usd(i.value) : Math.round(i.value * 100) / 100) : esc(String(i.value))} ${tag(i.tag)}</td></tr>`).join('')}</table>` : ''; }
function renderSheet() {
  const o = O.d.opps.find(x => x.id === O.sel); if (!o) return; const p = O.panel; const closed = ['Completed', 'Rejected'].includes(o.status);
  const owners = O.d.owner_options.map(x => `<option value="${x.id}" ${x.id === o.owner ? 'selected' : ''}>${esc(x.label)}</option>`).join('');
  const dlv = (o.deadline || '').slice(0, 10);
  const can = o.can_act;
  const isPrice = ['price_gap', 'price_room'].includes(o.type);
  const acts = !can ? `<p class="os-note" data-testid="no-perm">Your role (${esc(roleLabel(O.d.role))}) can view this but not decide it. ${esc(o.owner_label)} owns it.</p>` : closed ? `<div class="os-row"><span class="os-pill ${stCls(o.status)}">${esc(stLabel(o.status))}</span><button class="os-btn sm" data-a="os-act" data-act="reopen" data-id="${esc(o.id)}" data-testid="act-reopen">Reopen</button></div>` : `
    <div class="os-tabs" style="margin:0 0 10px">${[['view', 'Decide'], ['assign', 'Assign / reassign'], ['snooze', 'Snooze'], ['complete', 'Complete'], ['note', 'Add note']].concat(isPrice ? [['modify', 'Modify price']] : []).map(([k, l]) => `<button class="os-btn sm ${p === k ? 'p' : ''}" data-a="os-panel" data-panel="${k}" data-testid="panel-${k}">${l}</button>`).join('')}</div>${sheetPanel(o, p, owners, dlv)}`;
  const hist = (o.history || []).length ? `<ul class="os-timeline" data-testid="opp-history">${o.history.slice().reverse().map(h => `<li>${esc(h.what)}${h.owner ? ' → ' + esc(roleLabel(h.owner)) : ''}<span>${esc(ct(h.at))} · ${esc(h.by)}${h.note ? ' · “' + esc(h.note) + '”' : ''}</span></li>`).join('')}</ul>` : '<p class="os-src">No decisions recorded yet.</p>';
  const notes = (o.notes || []).length ? `<div style="margin-top:10px"><div class="os-eyebrow">Notes</div>${o.notes.map(n => `<p class="os-note" style="margin:4px 0">“${esc(n.text)}” <span class="os-src">${esc(n.by)}, ${esc(ct(n.at))}</span></p>`).join('')}</div>` : '';
  const meas = o.measured ? `<div class="os-panel os-pad" style="margin-top:10px">${tag('MEASURED')} <span class="os-note">Approved target ${usd(o.measured.target)}; your latest public price read shows ${usd(o.measured.current_price)} → ${o.measured.on_site ? '<b>target is live on your site</b>' : '<b>not live yet</b>'}. ${esc(o.measured.note)}</span></div>` : '';
  const res = o.result ? `<div class="os-panel os-pad" style="margin-top:10px">${tag('USER INPUT')} <span class="os-note">Result recorded by ${esc(o.result.by)}: ${o.result.usd != null ? '<b>' + usd(o.result.usd) + '</b>' : 'no dollar amount'} ${o.result.note ? '· ' + esc(o.result.note) : ''}. Entered by your team; not verified by Dealer Bot and not a claim of cause.</span></div>` : '';
  const link = o.decision && o.decision.link ? `<p class="os-src" data-testid="opp-link">${esc(o.decision.link.note || '')}</p>` : '';
  const unit = o.unit ? `<dl class="os-kv" style="margin:8px 0"><dt>Unit</dt><dd>${esc(o.unit.name)} · ${esc(o.unit.stock || '')}</dd><dt>You advertise</dt><dd class="os-num">${usd(o.unit.price)}</dd>${o.unit.rival_price != null ? `<dt>${esc(o.unit.rival || 'Rival')}</dt><dd class="os-num">${usd(o.unit.rival_price)}</dd>` : ''}<dt>Days listed</dt><dd>${o.unit.days ?? '–'}</dd><dt>Unit cost</dt><dd>${o.unit.cost != null ? usd(o.unit.cost) + ' ' + tag(o.unit.cost_tag || 'USER INPUT') : 'not entered (Pricing → Costs & rules)'}</dd></dl>` : '';
  const html = `<div class="os" data-testid="opp-sheet"><div class="os-row" style="margin-bottom:8px"><span class="os-pill ${stCls(o.status)}" data-testid="sheet-status">${esc(stLabel(o.status))}</span><span class="os-chip">${esc(ALABEL[o.dept])}</span>${o.agent ? `<span class="os-chip">${esc((O.d.agents.find(a => a.id === o.agent) || {}).name || '')}</span>` : ''}</div>
    <h3 style="font-size:19px;margin-bottom:6px">${esc(o.title)}</h3><div style="margin-bottom:8px">${amt(o)}</div>
    <div class="os-eyebrow">What is happening</div><p class="os-note" style="margin:4px 0 10px">${esc(o.what)}</p>${unit}
    <div class="os-eyebrow">Why it matters</div><p class="os-note" style="margin:4px 0 10px">${esc(o.why)}</p>
    <div class="os-eyebrow">Recommended action</div><p class="os-note" style="margin:4px 0 10px">${esc((o.decision && o.decision.override && o.decision.override.recommendation) || o.recommendation)}</p>
    <dl class="os-kv"><dt>Owner</dt><dd data-testid="sheet-owner">${esc(o.owner_label)}</dd><dt>Deadline</dt><dd>${esc(ct(o.deadline))}</dd><dt>Score</dt><dd class="os-num">${o.score} (rank ${o.rank || '–'})</dd></dl>
    <details class="os-how" open data-testid="how-calc"><summary>How calculated</summary><div class="b">${esc(o.formula)}${inputsTable(o)}${o.needs ? `<p class="os-err">Needs input: ${esc(o.needs)}.</p>` : ''}<p class="os-src">Score = 35% impact + 20% urgency + 15% probability + 15% time-sensitivity + 15% intent${o.rank_adjust && o.rank_adjust !== 1 ? `, × ${o.rank_adjust} from your past accept rate` : ''}: ${Object.entries(o.score_parts || {}).map(([k, v]) => k.replace(/_/g, ' ') + ' ' + v).join(' · ')}.</p></div></details>
    ${meas}${res}${link}<div style="margin-top:14px">${acts}</div><div style="margin-top:14px"><div class="os-eyebrow">History</div>${hist}${notes}</div></div>`;
  D.modal(o.type === 'price_gap' ? 'Price opportunity' : 'Opportunity', html, '');
  const mb = $('#scrim .modal'); if (mb) mb.style.maxWidth = '720px';
}
function sheetPanel(o, p, owners, dlv) {
  const F = (inner, btn) => `<div class="os-calc" style="display:grid;gap:10px">${inner}<div class="os-row">${btn}</div></div>`;
  const dl = `<div class="f"><label class="os-lab" for="sh-dl">Deadline</label><input class="os-inp" type="date" id="sh-dl" value="${esc(dlv)}"></div>`;
  const ow = `<div class="f"><label class="os-lab" for="sh-owner">Owner</label><select class="os-inp" id="sh-owner" data-testid="sh-owner">${owners}</select></div>`;
  const note = `<div class="f"><label class="os-lab" for="sh-note">Note (optional)</label><textarea class="os-inp" id="sh-note" rows="2" data-testid="sh-note" style="min-height:64px"></textarea></div>`;
  if (p === 'assign') return F(ow + dl + note, `<button class="os-btn money" data-a="os-act" data-act="assign" data-id="${esc(o.id)}" data-testid="act-assign">${OPEN_ST.includes(o.status) ? 'Assign' : 'Reassign'}</button>`);
  if (p === 'snooze') return F(`<div class="f"><label class="os-lab" for="sh-hours">Snooze for</label><select class="os-inp" id="sh-hours" data-testid="sh-hours"><option value="4">4 hours</option><option value="24" selected>1 day</option><option value="72">3 days</option><option value="168">1 week</option></select></div>`, `<button class="os-btn money" data-a="os-act" data-act="snooze" data-id="${esc(o.id)}" data-testid="act-snooze">Snooze</button>`);
  if (p === 'complete') return F(`<div class="f"><label class="os-lab" for="sh-usd">Result in dollars (optional: what actually happened)</label><input class="os-inp" id="sh-usd" inputmode="decimal" placeholder="leave blank if unknown" data-testid="sh-usd"><span class="hint os-src">Typed by you; tagged USER INPUT. Dealer Bot does not verify it or claim it caused the result.</span></div>` + note, `<button class="os-btn money" data-a="os-act" data-act="complete" data-id="${esc(o.id)}" data-testid="act-complete">Mark completed</button>`);
  if (p === 'note') return F(note, `<button class="os-btn money" data-a="os-act" data-act="note" data-id="${esc(o.id)}" data-testid="act-note">Add note</button>`);
  if (p === 'reject') return F(`<div class="f"><label class="os-lab" for="sh-reason">Why reject? (teaches the ranking)</label><input class="os-inp" id="sh-reason" data-testid="sh-reason" placeholder="e.g. already matched by phone"></div>`, `<button class="os-btn bad" data-a="os-act" data-act="reject" data-id="${esc(o.id)}" data-testid="act-reject">Reject</button>`);
  if (p === 'modify') return F(`<div class="f"><label class="os-lab" for="sh-price">Your price for this unit</label><input class="os-inp" id="sh-price" inputmode="decimal" value="${(o.decision && o.decision.override && o.decision.override.target) || o.target || ''}" data-testid="sh-price"><span class="hint os-src">Current advertised ${usd(o.unit && o.unit.price)}${o.unit && o.unit.cost != null ? ` · unit cost ${usd(o.unit.cost)} → gross at your price is checked by the server` : ''}.</span></div>${o.unit && o.unit.cost != null ? `<label class="os-note" style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="sh-below" data-testid="sh-below"> Confirm this price may be below unit cost</label>` : ''}` + ow + dl + note, `<button class="os-btn money" data-a="os-act" data-act="modify" data-id="${esc(o.id)}" data-testid="act-modify">Approve modified draft</button>`);
  const isPrice = ['price_gap', 'price_room'].includes(o.type);
  return `<div class="os-row"><button class="os-btn money" data-a="os-act" data-act="approve" data-id="${esc(o.id)}" data-testid="act-approve">Approve recommendation</button><button class="os-btn" data-a="os-panel" data-panel="assign">Assign…</button><button class="os-btn bad" data-a="os-panel" data-panel="reject" data-testid="panel-reject-go">Reject…</button>${OPEN_ST.includes(o.status) ? '' : `<button class="os-btn" data-a="os-act" data-act="start" data-id="${esc(o.id)}">Start work</button><button class="os-btn" data-a="os-act" data-act="wait" data-id="${esc(o.id)}">Mark waiting</button>`}</div>
    <p class="os-src" style="margin-top:8px">${isPrice ? 'Approving records your decision and creates the price change as an internal draft; customer messages wait in Approvals. Nothing is sent and nothing on your website changes.' : 'Approving records the decision, owner and deadline. Nothing is sent to anyone.'}</p>`;
}
async function doAct(id, act, extra) {
  const body = { ...(extra || {}) };
  try {
    const before = O.d.opps.find(x => x.id === id); const wasOpen = before && OPEN_ST.includes(before.status);
    const r = await api(`${tid()}/decide/${encodeURIComponent(id)}/${act}`, { body });
    O.flip = ['approve', 'modify', 'assign', 'start'].includes(act) && wasOpen ? id : null; O.flash = id;
    D.closeModal(); await load(true);
    const o = O.d.opps.find(x => x.id === id);
    const msg = { approve: ['Actioned', 'Open → Actioned. Owner and deadline recorded. Nothing was sent.'], modify: ['Actioned (modified)', 'Your price was recorded as an internal draft. Nothing was sent.'], assign: ['Assigned', 'Owner updated.'], reject: ['Rejected', 'Recorded. The ranking learns from it.'], snooze: ['Snoozed', 'It comes back when the snooze ends.'], complete: ['Completed', 'Result recorded as you entered it.'], note: ['Note added', ''], start: ['In progress', ''], wait: ['Waiting', ''], reopen: ['Reopened', ''] }[act];
    toast(msg[0], (r.link && r.link.note) || msg[1]);
    O.hist = null; paint(true); if (O.scene) { O.scene.setData(O.d.depts, rankedForScene(), O.d.totals.estimated); }
    setTimeout(() => { O.flip = null; }, 2200);
  } catch (e) { toast('Not saved', e.message + (e.details ? ': ' + e.details.join('; ') : '')); }
}
const rankedForScene = () => O.d.opps.filter(o => !o.gone && OPEN_ST.includes(o.status) && o.value && !o.overlap);

/* ---------------- briefing ---------------- */
function briefView(d) {
  const b = d.briefing; const y = b.yesterday; const sl = scoreLine(d); const top = b.top5.map(id => d.opps.find(o => o.id === id)).filter(Boolean);
  const t = d.totals;
  const health = null; // Health score intentionally not shown: no validated formula exists yet.
  return `<div class="os-grid os-g2" style="align-items:start"><div class="os-panel os-pad" data-testid="brief-main"><div class="os-eyebrow">${esc(new Date().toLocaleDateString('en-US', { ...CT, weekday: 'long', month: 'long', day: 'numeric' }))}</div>
    <h2 style="font-size:26px;margin:4px 0 10px">${esc(b.greeting)}. Here is what needs you.</h2>
    <div class="os-row" style="align-items:flex-end;gap:16px"><div><div class="os-eyebrow">Money at stake</div><div class="os-total os-num" data-testid="brief-total">${usd(t.estimated)}</div></div>${tag(t.tag)}</div>
    <p class="os-note">${t.counted} open opportunities with a formula${t.needs_input ? `, ${t.needs_input} waiting on an input` : ''}. Exposure, not profit; not a forecast.</p>
    <p class="os-src" data-testid="no-health">No “health score” is shown: a score needs a validated formula and your own data over time, and Dealer Bot does not have one yet. What is shown instead is counted and sourced.</p>
    <div class="os-eyebrow" style="margin-top:14px">What we see</div><ul class="os-note" style="margin:6px 0 0;padding-left:18px">${b.lines.map(l => `<li style="margin:4px 0">${esc(l)}</li>`).join('')}</ul></div>
    <div class="os-panel os-pad" data-testid="brief-recap"><div class="os-eyebrow">Yesterday recap</div>
      ${y.decisions ? `<div class="os-greet os-num">${y.decisions} decision${y.decisions > 1 ? 's' : ''}</div><p class="os-note">${y.approved} approved, ${y.rejected} rejected, ${y.completed} completed.</p><ul class="os-timeline">${y.events.map(e => `<li>${esc(e.action)}: ${esc(e.title || '')}<span>${esc(ct(e.at))} · ${esc(e.actor)}</span></li>`).join('')}</ul>` : '<p class="os-note">No decisions were recorded yesterday.</p>'}
      <div class="os-eyebrow" style="margin-top:12px">Today so far</div><p class="os-note">${b.today.decisions} decision${b.today.decisions === 1 ? '' : 's'} recorded. ${d.eod.carry.length} open items carry into tomorrow.</p></div></div>
  <section class="os-sec"><div class="os-sh"><h2>The 5 most important actions</h2><span class="os-src">highest score first</span></div><div class="os-grid os-auto" data-testid="brief-top5">${top.map(o => oppCard(o)).join('') || '<div class="os-empty"><h3>Nothing open</h3>All caught up.</div>'}</div></section>
  <section class="os-sec"><div class="os-sh"><h2>AI alerts</h2><span class="os-src">“We found something”</span></div>${alerts(d)}</section>
  <section class="os-sec"><div class="os-sh"><h2>End-of-day review</h2></div><div class="os-panel os-pad" data-testid="eod"><div class="os-grid os-g4"><div><div class="os-eyebrow">Recommended today</div><div class="os-greet os-num">${d.eod.recommended_today}</div></div><div><div class="os-eyebrow">Decided today</div><div class="os-greet os-num">${d.eod.decided_today}</div></div><div><div class="os-eyebrow">Completed today</div><div class="os-greet os-num">${d.eod.completed_today}</div></div><div><div class="os-eyebrow">Carry to tomorrow</div><div class="os-greet os-num">${d.eod.carry.length}</div></div></div>
    ${d.eod.results_today.length ? `<p class="os-note" style="margin-top:8px">Results entered today: ${d.eod.results_today.map(r => esc(r.title) + (r.detail && r.detail.result_usd != null ? ' (' + usd(r.detail.result_usd) + ' USER INPUT)' : '')).join('; ')}</p>` : ''}</div></section>
  <section class="os-sec"><div class="os-sh"><h2>Scoreboard</h2></div>${scoreboard(d, sl)}</section>`;
}
const DISMISSED = () => { try { return JSON.parse(LS.get('dbos.dismiss.' + (D.T && D.T.id), '[]')); } catch { return []; } };
function alerts(d) {
  const dis = DISMISSED(); const list = d.opps.filter(o => !o.gone && OPEN_ST.includes(o.status) && (o.urgency >= .8 || o.status === 'Expired') && !dis.includes(o.id)).slice(0, 4);
  if (!list.length) return '<div class="os-empty" data-testid="alerts-empty"><h3>No alerts</h3>Nothing urgent has been found.</div>';
  return `<div class="os-grid os-g2" data-testid="alerts">${list.map(o => `<div class="os-panel os-pad" data-testid="alert"><div class="os-eyebrow" style="color:var(--os-amber)">We found something${o.status === 'Expired' ? ' · overdue' : ''}</div><div class="tt" style="font-weight:650;margin:4px 0">${esc(o.title)}</div><div class="os-note">${esc(o.what)}</div><div class="os-row" style="margin-top:10px">${amt(o)}</div><div class="os-row" style="margin-top:10px"><button class="os-btn sm p" data-a="os-open" data-id="${esc(o.id)}" data-testid="alert-review">Review</button><button class="os-btn sm" data-a="os-open" data-id="${esc(o.id)}" data-panel="assign" data-testid="alert-assign">Assign</button><button class="os-btn sm" data-a="os-dismiss" data-id="${esc(o.id)}" data-testid="alert-dismiss">Dismiss</button></div></div>`).join('')}</div>`;
}

/* ---------------- Where is the money? ---------------- */
function filterOpps(d, f) {
  return d.opps.filter(o => !o.gone || f.status === 'all' || f.status === 'closed').filter(o => {
    if (f.dept !== 'all' && o.dept !== f.dept) return false;
    if (f.agent !== 'all' && o.agent !== f.agent) return false;
    const st = f.status; if (st === 'open' && !OPEN_ST.includes(o.status)) return false; if (st === 'actioned' && ![...ACTIONED_ST].includes(o.status)) return false;
    if (st === 'closed' && !['Completed', 'Rejected'].includes(o.status)) return false; if (st === 'snoozed' && o.status !== 'Snoozed') return false;
    if (f.q && !(o.title + ' ' + o.what).toLowerCase().includes(f.q.toLowerCase())) return false; return true; });
}
function moneyTable(d) {
  const f = O.f; const rows = filterOpps(d, f); const cnt = k => d.opps.filter(o => !o.gone && (k === 'open' ? OPEN_ST.includes(o.status) : k === 'actioned' ? ACTIONED_ST.includes(o.status) : k === 'closed' ? ['Completed', 'Rejected'].includes(o.status) : k === 'snoozed' ? o.status === 'Snoozed' : true)).length;
  return `<div class="os-sh"><h2>Where is the money?</h2>${tag(d.tenant.demo ? 'DEMO' : 'ESTIMATED')}<span class="os-src">Department · Opportunity · Estimated impact · Action. Dollars are exposure with a formula, never a promise.</span></div>
   <div class="os-row" style="margin-bottom:12px"><div class="os-seg" data-testid="mf-status">${[['open', 'Open'], ['actioned', 'Actioned'], ['closed', 'Done / rejected'], ['snoozed', 'Snoozed'], ['all', 'All']].map(([k, l]) => `<button class="${f.status === k ? 'on' : ''}" data-a="os-f" data-k="status" data-v="${k}" data-testid="mf-${k}">${l}<span class="n">${cnt(k)}</span></button>`).join('')}</div>
    <select class="os-inp" style="width:auto" data-in="os-fdept" aria-label="Department" data-testid="mf-dept"><option value="all">All departments</option>${AREAS.filter(a => d.depts[a]).map(a => `<option value="${a}" ${f.dept === a ? 'selected' : ''}>${ALABEL[a]}</option>`).join('')}</select>
    <select class="os-inp" style="width:auto" data-in="os-fagent" aria-label="Specialist" data-testid="mf-agent"><option value="all">All specialists</option>${d.agents.map(a => `<option value="${a.id}" ${f.agent === a.id ? 'selected' : ''}>${esc(a.name)}</option>`).join('')}</select>
    <input class="os-inp" style="max-width:240px" type="search" placeholder="Search opportunities" value="${esc(f.q)}" data-in="os-fq" data-testid="mf-q" aria-label="Search"></div>
   <div class="os-panel os-scroll"><table class="os-tbl" data-testid="money-table"><thead><tr><th>#</th><th>Department</th><th>Opportunity</th><th class="r">Estimated impact</th><th>Owner</th><th>Status</th><th>Action</th></tr></thead><tbody>
    ${rows.map(o => `<tr class="click" data-a="os-open" data-id="${esc(o.id)}" data-opp="${esc(o.id)}" data-testid="money-row"><td class="os-num">${o.rank || '·'}</td><td>${esc(ALABEL[o.dept])}${o.agent ? `<div class="os-src">${esc((d.agents.find(a => a.id === o.agent) || {}).name || '')}</div>` : ''}</td><td><b>${esc(o.title)}</b><div class="os-src">${esc(o.recommendation).slice(0, 110)}</div></td><td class="r">${amt(o)}</td><td>${esc(o.owner_label)}<div class="os-src">by ${esc(dayCT(o.deadline))}</div></td><td><span class="os-pill ${stCls(o.status)}">${esc(stLabel(o.status))}</span></td><td>${o.can_act && OPEN_ST.includes(o.status) ? `<button class="os-btn money sm" data-a="os-quick" data-id="${esc(o.id)}" data-act="approve" data-testid="row-take">TAKE ACTION</button>` : `<button class="os-btn sm" data-a="os-open" data-id="${esc(o.id)}">VIEW DETAILS</button>`}</td></tr>`).join('') || `<tr><td colspan="7"><div class="os-empty"><h3>Nothing matches these filters</h3>Change the status or department.</div></td></tr>`}</tbody></table></div>
   <p class="os-src" style="margin-top:8px">${rows.length} shown. Total of the visible dollar values: ${usd(rows.filter(o => o.value != null && !o.overlap).reduce((a, o) => a + o.value, 0))}. Rows marked “not in total” overlap other rows.</p>`;
}

/* ---------------- Action Center ---------------- */
function actionsView(d) {
  const f = O.f; const st = f.astatus; const list = d.opps.filter(o => !o.gone || ['Completed', 'Rejected'].includes(o.status)).filter(o => st === 'all' ? true : st === 'open' ? OPEN_ST.includes(o.status) : st === 'actioned' ? ACTIONED_ST.includes(o.status) : st === 'done' ? o.status === 'Completed' : st === 'rejected' ? o.status === 'Rejected' : o.status === 'Snoozed');
  const c = k => d.opps.filter(o => k === 'open' ? OPEN_ST.includes(o.status) : k === 'actioned' ? ACTIONED_ST.includes(o.status) : k === 'done' ? o.status === 'Completed' : k === 'rejected' ? o.status === 'Rejected' : o.status === 'Snoozed').length;
  const sl = scoreLine(d);
  return `<div class="os-sh"><h2>Action Center</h2><span class="os-src">Approve, assign, reassign, reject, snooze, complete, add notes. Every change updates the scoreboard.</span></div>
  <div class="os-grid os-g4" style="margin-bottom:var(--s-4)" data-testid="ac-score"><div class="os-panel os-pad"><div class="os-eyebrow">Open</div><div class="os-greet os-num" data-testid="ac-open">${c('open')}</div></div><div class="os-panel os-pad"><div class="os-eyebrow">Actioned</div><div class="os-greet os-num" data-testid="ac-actioned">${c('actioned')}</div><div class="os-src">${usd(sl.actedV)} exposure with an owner</div></div><div class="os-panel os-pad"><div class="os-eyebrow">Completed</div><div class="os-greet os-num" data-testid="ac-done">${c('done')}</div></div><div class="os-panel os-pad"><div class="os-eyebrow">Rejected</div><div class="os-greet os-num" data-testid="ac-rejected">${c('rejected')}</div></div></div>
  <div class="os-seg" style="margin-bottom:12px" data-testid="ac-filter">${[['open', 'Open'], ['actioned', 'Actioned'], ['done', 'Completed'], ['rejected', 'Rejected'], ['snoozed', 'Snoozed'], ['all', 'All']].map(([k, l]) => `<button class="${st === k ? 'on' : ''}" data-a="os-f" data-k="astatus" data-v="${k}" data-testid="acf-${k}">${l}<span class="n">${k === 'all' ? d.opps.length : c(k)}</span></button>`).join('')}</div>
  <div class="os-grid os-auto" data-testid="ac-list">${list.map(o => oppCard(o)).join('') || '<div class="os-empty" data-testid="ac-empty"><h3>Nothing here</h3>Nothing matches this status.</div>'}</div>
  <section class="os-sec"><div class="os-sh"><h2>Decision log</h2><span class="os-src">who did what, when</span></div>${histView()}</section>
  <section class="os-sec"><div class="os-sh"><h2>Learning recorded</h2></div>${learnView(d)}</section>`;
}
function histView() {
  if (!O.hist) return '<div class="os-empty">Loading history…</div>';
  const ev = O.hist.events; if (!ev.length) return '<div class="os-empty" data-testid="log-empty"><h3>No decisions yet</h3>Decisions you make are recorded here with who and when.</div>';
  return `<div class="os-panel os-pad"><ul class="os-timeline" data-testid="decision-log">${ev.slice(0, 25).map(e => `<li><b>${esc(e.action)}</b> · ${esc(e.title || '')}${e.detail && e.detail.owner ? ' → ' + esc(roleLabel(e.detail.owner)) : ''}<span>${esc(ct(e.at))} · ${esc(e.actor)} (${esc(roleLabel(e.role))})${e.detail && e.detail.note ? ' · “' + esc(e.detail.note) + '”' : ''}${e.detail && e.detail.reason ? ' · reason: ' + esc(e.detail.reason) : ''}</span></li>`).join('')}</ul></div>`;
}
function learnView(d) {
  const L = d.learning.by_type; if (!L.length) return `<div class="os-empty" data-testid="learn-empty"><h3>Nothing learned yet</h3>${esc(d.learning.note)}</div>`;
  return `<div class="os-panel os-scroll" data-testid="learn"><table class="os-tbl"><thead><tr><th>Recommendation type</th><th class="r">Approved</th><th class="r">Modified</th><th class="r">Rejected</th><th class="r">Accept rate</th><th class="r">Rank effect</th></tr></thead><tbody>${L.map(t => `<tr><td>${esc(t.type.replace(/_/g, ' '))}<div class="os-src">${esc(ALABEL[t.dept] || t.dept)}</div></td><td class="r os-num">${t.approved}</td><td class="r os-num">${t.modified}</td><td class="r os-num">${t.rejected}</td><td class="r os-num">${t.accept_rate == null ? '–' : Math.round(t.accept_rate * 100) + '%'}</td><td class="r os-num">${t.rank_adjust === 1 ? 'none yet' : (t.rank_adjust > 1 ? '+' : '') + Math.round((t.rank_adjust - 1) * 100) + '%'}</td></tr>`).join('')}</tbody></table></div><p class="os-src" style="margin-top:8px">${esc(d.learning.note)}</p>`;
}

/* ---------------- specialists: roster + network ---------------- */
function agentsView(d) {
  const sel = O.agentSel || null;
  const A = d.agents; const need = A.filter(a => a.status === 'needs data').length, opp = A.filter(a => a.status === 'opportunity detected').length;
  return `<div class="os-sh"><h2>Specialist team</h2>${tag(d.tenant.demo ? 'DEMO' : 'ACTUAL')}<span class="os-src">13 specialists. Each watches specific data, finds one kind of opportunity, and hands it to a human owner. None acts on its own.</span></div>
  <div class="os-row" style="margin-bottom:12px"><span class="os-chip opportunity">${opp} opportunity detected</span><span class="os-chip normal">${A.length - opp - need} monitoring</span><span class="os-chip off">${need} needs data</span></div>
  <div class="os-panel os-pad" style="margin-bottom:var(--s-4)"><div class="os-eyebrow">Network · click a specialist</div>${network(d)}</div>
  ${sel ? agentDetail(d, A.find(a => a.id === sel)) : '<div class="os-grid os-auto" data-testid="agent-roster">' + A.map(agentTile).join('') + '</div>'}`;
}
function network(d) {
  const A = d.agents; const W = 900, H = 520, cx = W / 2, cy = H / 2; const depts = AREAS.filter(a => a !== 'calc');
  const dp = {}; depts.forEach((a, i) => { const t = -Math.PI / 2 + i / depts.length * Math.PI * 2; dp[a] = [cx + Math.cos(t) * 118, cy + Math.sin(t) * 92]; });
  const col = s => s === 'opportunity detected' ? 'var(--os-amber)' : s === 'monitoring' ? 'var(--os-mint)' : 'var(--os-slate)';
  const ap = A.map((a, i) => { const t = -Math.PI / 2 + (i + .5) / A.length * Math.PI * 2; return [cx + Math.cos(t) * 375, cy + Math.sin(t) * 225]; });
  return `<svg class="os-net" viewBox="0 0 ${W} ${H}" role="group" aria-label="Specialist network" data-testid="network">
    ${A.map((a, i) => dp[a.dept] ? `<line x1="${ap[i][0]}" y1="${ap[i][1]}" x2="${dp[a.dept][0]}" y2="${dp[a.dept][1]}" stroke="${col(a.status)}" stroke-opacity="${a.status === 'needs data' ? .3 : .7}" stroke-width="${a.status === 'opportunity detected' ? 2 : 1.2}" ${a.status === 'needs data' ? 'stroke-dasharray="4 5"' : ''}/>` : '').join('')}
    ${depts.map(a => { const x = d.depts[a]; return `<g class="node" data-a="os-area" data-area="${a}" tabindex="0" role="button" aria-label="${esc(ALABEL[a])}"><circle class="c" cx="${dp[a][0]}" cy="${dp[a][1]}" r="30" fill="var(--os-panel2)" stroke="${x ? (x.state === 'attention' ? 'var(--os-coral)' : x.state === 'opportunity' ? 'var(--os-amber)' : x.connected ? 'var(--os-mint)' : 'var(--os-slate)') : 'var(--os-slate)'}" stroke-width="2"/><text x="${dp[a][0]}" y="${dp[a][1] + 4}" text-anchor="middle" class="lbl">${esc(ALABEL[a])}</text></g>`; }).join('')}
    ${A.map((a, i) => `<g class="node" data-a="os-agent" data-id="${esc(a.id)}" tabindex="0" role="button" aria-label="${esc(a.name)}: ${esc(a.status)}"><circle class="c" cx="${ap[i][0]}" cy="${ap[i][1]}" r="20" fill="var(--os-panel)" stroke="${col(a.status)}" stroke-width="2.4" ${a.status === 'needs data' ? 'stroke-dasharray="3 3"' : ''}/><text x="${ap[i][0]}" y="${ap[i][1] + 4}" text-anchor="middle" style="font-size:11px;font-weight:750">${AG_MONO[a.id]}</text><text x="${ap[i][0]}" y="${ap[i][1] + (ap[i][1] < cy ? -29 : 37)}" text-anchor="middle" class="lbl">${esc(a.name)}</text></g>`).join('')}
    <text x="${cx}" y="${cy + 4}" text-anchor="middle" style="font-size:13px;font-weight:700;fill:var(--os-amber)">${usd(d.totals.estimated)}</text></svg>`;
}
function agentDetail(d, a) {
  if (!a) return '';
  const mine = d.opps.filter(o => o.agent === a.id && !o.gone);
  const acc = a.accept_rate == null ? 'no decisions yet' : `${Math.round(a.accept_rate * 100)}% accepted (${a.approved} of ${a.decided})`;
  return `<div class="os-panel os-pad" data-testid="agent-detail"><div class="os-row"><button class="os-btn sm" data-a="os-agent" data-id="">← Roster</button><span class="mono os-ag opportunity" style="display:inline-flex;width:38px;height:38px;border-radius:10px;align-items:center;justify-content:center;border:1px solid var(--os-line2);font-weight:750">${AG_MONO[a.id]}</span><h2 style="font-size:22px">${esc(a.name)}</h2><span class="os-chip ${a.status === 'needs data' ? 'off' : a.status === 'monitoring' ? 'normal' : 'opportunity'}" data-testid="agent-status">${esc(a.status)}</span></div>
    <p class="os-note" style="margin-top:10px">${esc(a.role)}</p>
    ${a.status === 'needs data' ? `<div class="os-empty" style="margin:12px 0" data-testid="agent-needs"><h3>Needs data</h3>This specialist has nothing to work with yet. It needs: <b>${esc(a.needs)}</b>. Until then it shows no numbers.</div>` : ''}
    <div class="os-grid os-g3" style="margin-top:12px"><div><div class="os-eyebrow">Watches</div><ul class="os-note" style="padding-left:16px;margin:6px 0">${a.watches.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div><div><div class="os-eyebrow">Detects</div><ul class="os-note" style="padding-left:16px;margin:6px 0">${a.detects.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>
      <div><div class="os-eyebrow">Owner and estimate</div><p class="os-note" style="margin:6px 0">Follow-up owner: <b>${esc(a.owner_label)}</b><br>Feeds: ${esc(ALABEL[a.dept])}<br>Open: ${a.open}${a.open_value != null ? ` · ${usd(a.open_value)} ${tag(a.value_tag)}` : ''}<br>Accept rate: <b data-testid="agent-accept">${esc(acc)}</b></p></div></div>
    <details class="os-how"><summary>How this specialist estimates dollars</summary><div class="b">${esc(a.formula)}</div></details>
    <div class="os-eyebrow" style="margin-top:14px">Findings and recommended actions</div>
    <div class="os-grid os-auto" style="margin-top:8px">${mine.map(o => oppCard(o)).join('') || `<div class="os-empty"><h3>${a.status === 'needs data' ? 'No findings: needs data' : 'Monitoring: nothing to report'}</h3>${a.status === 'needs data' ? '' : 'It is watching its data and will raise an opportunity when it sees one.'}</div>`}</div>
    <div class="os-eyebrow" style="margin-top:14px">Approval history</div>${a.history.length ? `<ul class="os-timeline" data-testid="agent-history">${a.history.map(h => `<li>${esc(h.action)}: ${esc(h.title || '')}<span>${esc(ct(h.at))} · ${esc(h.by)}</span></li>`).join('')}</ul>` : '<p class="os-src">No approvals or rejections recorded for this specialist yet.</p>'}</div>`;
}

/* ---------------- department views ---------------- */
function deptOpps(d, dept) { return d.opps.filter(o => o.dept === dept && !o.gone); }
function notConnected(x, label) {
  return `<div class="os-empty" data-testid="not-connected"><h3>${esc(label)} is not connected</h3>Dealer Bot needs <b>${esc(x.needs || 'data')}</b> to show real numbers here. No numbers are shown or invented until it is connected.<div class="os-row" style="justify-content:center;margin-top:12px"><button class="os-btn p" data-a="os-go" data-v="pilot">See how data is connected (30-day pilot)</button></div></div>`;
}
function deptView(d, v) {
  const x = d.depts[v]; if (!x) return `<div class="os-empty"><h3>${esc(ALABEL[v])} is not in your role's view</h3>Switch role to see it.</div>`;
  const head = `<div class="os-sh"><h2>${esc(x.label)}</h2>${x.connected ? tag(x.tag) : ''}<span class="os-chip ${x.connected ? x.state : 'off'}">${x.connected ? { opportunity: 'high opportunity', attention: 'needs attention', normal: 'normal' }[x.state] : 'not connected'}</span><span class="os-src">${esc(AWHY[v])}</span></div>`;
  if (!x.connected) return head + notConnected(x, x.label);
  const ops = deptOpps(d, v); const K = (d.kpis && d.kpis[v]) || [];
  const kp = K.length ? `<div class="os-grid os-g4" style="margin-bottom:var(--s-4)" data-testid="dept-kpis">${K.map(k => `<div class="os-panel os-pad"><div class="os-eyebrow">${esc(k.label)}</div><div class="os-greet os-num">${esc(k.value)}</div>${tag(k.tag)}</div>`).join('')}</div>` : '';
  const summ = v === 'sales' ? `<div class="os-panel os-pad" style="margin-bottom:var(--s-4)"><p class="os-note">${d.tenant.demo ? 'Simulated Sold Log connected (DEMO): 4 sold and 2 lost in the last 30 days.' : 'Outcomes come from your imported CRM Sold Log.'} See the Profit engine view for the flow.</p></div>` : '';
  return head + kp + summ + `<div class="os-grid os-auto" data-testid="dept-opps">${ops.map(o => oppCard(o)).join('') || `<div class="os-empty"><h3>No opportunities in ${esc(x.label)} right now</h3>${x.needs_input ? '' : 'It is being watched.'}</div>`}</div>`;
}

/* ---------------- inventory ---------------- */
function inventoryView(d) {
  if (!canView('inventory')) return '<div class="os-empty"><h3>Inventory is not in your role\'s view</h3></div>';
  if (!O.inv) return '<div class="os-empty" data-testid="inv-loading">Loading units…</div>';
  if (O.inv.error) return `<div class="os-empty"><h3>Inventory not available</h3>${esc(O.inv.error)}</div>`;
  const f = O.f; let u = O.inv.units.slice();
  if (f.cond !== 'all') u = u.filter(x => x.cond === f.cond); if (f.cls !== 'all') u = u.filter(x => (x.cls || 'OK') === f.cls);
  if (f.iq) u = u.filter(x => (x.name + ' ' + x.stock + ' ' + x.vin).toLowerCase().includes(f.iq.toLowerCase()));
  u.sort((a, b) => f.sort === 'age' ? (b.days || 0) - (a.days || 0) : f.sort === 'price' ? (b.price || 0) - (a.price || 0) : f.sort === 'gap' ? (a.gap || 0) - (b.gap || 0) : String(a.name).localeCompare(b.name));
  const shown = u.slice(0, O.invMax || 24);
  const cls = ['all', 'LIQUIDATE', 'ACCELERATE', 'MARKET', 'PROTECT GROSS', 'OK'];
  return `<div class="os-sh"><h2>Inventory</h2>${tag(O.inv.tag)}<span class="os-src">Read ${esc(ct(O.inv.captured))} (${esc(agoTxt(O.inv.captured))}). Age comes from the dealer site's published inventory date. Cost only where the dealer entered it.</span></div>
  <div class="os-row" style="margin-bottom:12px"><div class="os-seg">${['all', 'new', 'used'].map(k => `<button class="${f.cond === k ? 'on' : ''}" data-a="os-f" data-k="cond" data-v="${k}" data-testid="inv-c-${k}">${k === 'all' ? 'All' : k[0].toUpperCase() + k.slice(1)}</button>`).join('')}</div>
    <select class="os-inp" style="width:auto" data-in="os-fcls" data-testid="inv-cls" aria-label="Class">${cls.map(c => `<option value="${c}" ${f.cls === c ? 'selected' : ''}>${c === 'all' ? 'All classes' : c === 'OK' ? 'No flag' : c}</option>`).join('')}</select>
    <select class="os-inp" style="width:auto" data-in="os-fsort" data-testid="inv-sort" aria-label="Sort"><option value="age" ${f.sort === 'age' ? 'selected' : ''}>Oldest first</option><option value="gap" ${f.sort === 'gap' ? 'selected' : ''}>Biggest rival gap</option><option value="price" ${f.sort === 'price' ? 'selected' : ''}>Highest price</option><option value="name" ${f.sort === 'name' ? 'selected' : ''}>Name</option></select>
    <input class="os-inp" style="max-width:240px" type="search" placeholder="Search name, stock #, VIN" value="${esc(f.iq)}" data-in="os-iq" data-testid="inv-q" aria-label="Search"></div>
  <p class="os-src" style="margin-bottom:8px"><span data-testid="inv-count">${u.length}</span> of ${O.inv.units.length} units. ${esc(O.inv.rules.join(' '))}</p>
  <div class="os-grid os-auto" data-testid="inv-grid">${shown.map(vehCard).join('') || '<div class="os-empty"><h3>No units match</h3>Clear a filter.</div>'}</div>
  ${u.length > shown.length ? `<div class="os-row" style="justify-content:center;margin-top:16px"><button class="os-btn" data-a="os-more" data-testid="inv-more">Show ${Math.min(24, u.length - shown.length)} more</button></div>` : ''}`;
}
function vehCard(x) {
  const c = x.cls; const chip = c ? `<span class="os-chip ${c === 'LIQUIDATE' ? 'attention' : c === 'ACCELERATE' ? 'opportunity' : c === 'PROTECT GROSS' ? 'normal' : 'off'}">${esc(c)}</span>` : '';
  return `<button class="os-vc" data-a="os-veh" data-vin="${esc(x.vin)}" data-testid="veh-card"><div class="ph">${x.photo ? `<img loading="lazy" src="${esc(x.photo)}" alt="">` : carSvg}<span class="age">${x.days != null ? `<span class="os-chip" style="background:var(--os-panel)">${x.days} days</span>` : ''}</span></div>
    <div class="bd"><div class="nm">${esc(x.name)}</div><div class="os-src">Stock ${esc(x.stock)} · ${esc(x.cond)}</div><div class="pr os-num">${x.price != null ? usd(x.price) : 'no price posted'}</div>
    <div class="os-row" style="gap:6px">${chip}${x.rival_price != null ? `<span class="os-chip ${x.gap < 0 ? 'risk' : ''}" style="${x.gap < 0 ? 'color:var(--os-amber)' : ''}">${x.gap < 0 ? usd(-x.gap) + ' above rival' : x.gap > 0 ? usd(x.gap) + ' below rival' : 'at rival'}</span>` : '<span class="os-chip off">no rival match</span>'}</div></div></button>`;
}
function vehSheet(vin) {
  const x = O.inv.units.find(u => u.vin === vin); if (!x) return; const o = O.d.opps.find(q => q.id === x.opp_id) || O.d.opps.find(q => q.unit && q.unit.vin === vin && !q.gone);
  const html = `<div class="os" data-testid="veh-sheet"><div class="os-row"><span class="os-tag t-actual">ACTUAL</span><span class="os-src">price read ${esc(ct(x.captured_at))}</span></div><h3 style="font-size:20px;margin:6px 0">${esc(x.name)}</h3>
    <h4 class="os-eyebrow" style="margin-top:10px">Vehicle economics</h4>
    <dl class="os-kv"><dt>Advertised price</dt><dd class="os-num">${usd(x.price)}</dd><dt>MSRP</dt><dd class="os-num">${x.msrp ? usd(x.msrp) : '–'}</dd><dt>Days listed</dt><dd>${x.days ?? '–'} <span class="os-src">(dealer site inventory date)</span></dd>
      <dt>Unit cost</dt><dd class="os-num">${x.cost != null ? usd(x.cost) + ' ' + tag(x.cost_tag) + (x.cost_assumed ? ' ' + '<span class="os-tag">assumed</span>' : '') : '<span class="os-err">not entered</span>'}</dd>
      <dt>Gross at today's price</dt><dd class="os-num" data-testid="veh-gross">${x.gross_now != null ? usd(x.gross_now) : 'needs a unit cost'}</dd>
      <dt>${esc(x.rival || 'Best rival price')}</dt><dd class="os-num">${x.rival_price != null ? usd(x.rival_price) : 'no matching unit'}</dd><dt>Gap (rival − you)</dt><dd class="os-num">${x.gap != null ? usd(x.gap) : '–'}</dd><dt>Match confidence</dt><dd>${esc(x.confidence || '–')}</dd></dl>
    ${x.cost == null ? `<p class="os-note">Cost is never guessed. ${canAct('pricing') ? 'Enter it below to unlock margin checks.' : 'A pricing manager can enter it.'}</p>` : ''}
    ${canAct('pricing') && !isDemo() ? `<div class="os-row" style="margin:8px 0"><input class="os-inp" style="max-width:180px" id="veh-cost" inputmode="decimal" placeholder="Unit cost ($)" data-testid="veh-cost-in" value="${x.cost != null && x.cost_tag === 'USER INPUT' ? x.cost : ''}"><button class="os-btn sm p" data-a="os-cost" data-vin="${esc(vin)}" data-testid="veh-cost-save">Save cost</button></div>` : ''}
    <h4 class="os-eyebrow" style="margin-top:10px">AI recommendation</h4><p class="os-note" data-testid="veh-rec"><b>${esc({ match: 'Match the rival', split: 'Split the difference', hold: 'Hold price', raise: 'Room to raise', review: 'Review first', none: 'No comparison' }[x.rec_action] || x.rec_action)}${x.rec_target ? ' → ' + usd(x.rec_target) : ''}</b>${x.cls ? ` · ${esc(x.cls)}${x.cls_flag ? ' — ' + esc(x.cls_flag) : ''}` : ''}</p>
    <ul class="os-note" style="padding-left:16px;margin:4px 0">${(x.rec_why || []).map(w => `<li>${esc(w)}</li>`).join('')}${x.cls_why ? `<li>${esc(x.cls_why)}</li>` : ''}${(x.guardrails || []).map(w => `<li>${esc(w)}</li>`).join('')}</ul>
    <div class="os-row" style="margin-top:12px">${o ? `<button class="os-btn money" data-a="os-open" data-id="${esc(o.id)}" data-testid="veh-open-opp">Open the opportunity (${esc(stLabel(o.status))})</button>` : '<span class="os-src">No open opportunity for this unit.</span>'}${x.url ? `<a class="os-btn" href="${esc(x.url)}" target="_blank" rel="noopener">Dealer site listing ↗</a>` : ''}</div></div>`;
  D.modal('Vehicle', html, ''); const mb = $('#scrim .modal'); if (mb) mb.style.maxWidth = '660px';
}

/* ---------------- leads ---------------- */
function leadsView(d) {
  const x = d.depts.leads; if (!x) return '<div class="os-empty"><h3>Leads are not in your role\'s view</h3></div>';
  if (!x.connected) return `<div class="os-sh"><h2>Leads</h2></div>` + notConnected(x, 'Leads');
  const f = O.f; const all = d.opps.filter(o => o.dept === 'leads' && !o.gone && (o.lead || o.type === 'lead_reactivation'));
  const kind = o => o.type === 'lead_hot' ? 'HOT' : o.type === 'lead_at_risk' ? 'AT RISK' : o.type === 'lead_follow_up' ? 'FOLLOW-UP' : 'REACTIVATION';
  const list = all.filter(o => f.lead === 'all' || kind(o) === f.lead); const cnt = k => all.filter(o => kind(o) === k).length; const r = d.response;
  return `<div class="os-sh"><h2>Leads</h2>${tag(d.tenant.demo ? 'DEMO' : 'ACTUAL')}<span class="os-src">${esc(d.lead_source || '')}. Median first reply ${r.median_sec != null ? Math.round(r.median_sec / 60) + ' min' : 'not enough replies'} over ${r.n} answered leads.</span></div>
  <div class="os-seg" style="margin-bottom:12px" data-testid="lead-filter">${[['all', 'All'], ['HOT', 'Hot'], ['AT RISK', 'At risk'], ['FOLLOW-UP', 'Follow-up'], ['REACTIVATION', 'Reactivation']].map(([k, l]) => `<button class="${f.lead === k ? 'on' : ''}" data-a="os-f" data-k="lead" data-v="${k}" data-testid="lf-${k.toLowerCase().replace(' ', '-')}">${l}<span class="n">${k === 'all' ? all.length : cnt(k)}</span></button>`).join('')}</div>
  <p class="os-src" style="margin-bottom:8px">HOT = new and unanswered (≤30 min). AT RISK = unanswered longer. FOLLOW-UP = answered, then quiet for 24 h+. REACTIVATION = 14–90 days old with no outcome. A lead is only “answered” if a reply was actually sent.</p>
  <div class="os-grid os-auto" data-testid="lead-cards">${list.map(o => `<div class="os-lc">${oppCard(o)}</div>`).join('') || '<div class="os-empty"><h3>No leads in this group</h3></div>'}</div>`;
}

/* ---------------- profit engine flows ---------------- */
function node(k, v, sub, needs, area, tg) { return `<button class="os-fn ${needs ? 'needs' : ''}" ${area ? `data-a="os-area" data-area="${area}"` : ''} data-testid="flow-node"><div class="k">${esc(k)}</div><div class="v os-num">${esc(v)}</div><div class="os-src">${sub}</div>${tg ? tag(tg) : ''}</button>`; }
function profitView(d) {
  const M = O.money && !O.money.error ? O.money : null; const dm = d.tenant.demo;
  const tg = dm ? 'DEMO' : 'ACTUAL';
  const S = M ? { leads: M.leads.received, appts: M.appointments.crm_confirmed || M.appointments.dealerbot_logged, shows: M.appointments.crm_showed, sold: M.deals.sold, gross: M.deals.gross_total } : null;
  const noCrm = !M || (M.empty && M.empty.outcomes);
  const flow1 = `<div class="os-flow" data-testid="flow-sales">${node('Leads', S ? String(S.leads) : '…', S ? 'last 30 days · ' + esc(d.lead_source || 'CRM feed') : 'loading', !S || !S.leads, 'leads', S && S.leads ? tg : null)}${node('Appointments', S && S.appts ? String(S.appts) : 'needs data', S && S.appts ? (M.appointments.crm_confirmed ? 'confirmed in your CRM' : 'logged by Dealer Bot (not CRM-confirmed)') : 'needs a CRM appointment export', !(S && S.appts), 'leads', S && S.appts ? tg : null)}${node('Shows', S && S.shows ? String(S.shows) : 'needs data', S && S.shows ? 'from your CRM' : 'needs CRM show data', !(S && S.shows), 'sales', S && S.shows ? tg : null)}${node('Sales', S && S.sold != null && !noCrm ? String(S.sold) : 'needs data', !noCrm ? 'from your Sold Log import' : 'needs a Sold Log CSV (Money view)', noCrm, 'sales', !noCrm ? tg : null)}${node('Gross', S && !noCrm && M.deals.rows_with_gross ? usd(S.gross) : 'needs data', !noCrm ? `${M.deals.rows_with_gross} of ${M.deals.sold + M.deals.lost} rows have gross` : 'needs gross in the Sold Log', noCrm || !M.deals.rows_with_gross, 'sales', !noCrm ? tg : null)}${node('Profit', 'needs data', 'Profit needs your expenses (floorplan, payroll, advertising). Dealer Bot shows gross only and never guesses profit.', true, 'profit')}</div>`;
  const inv = O.inv && !O.inv.error ? O.inv.units : null; const costs = inv ? inv.filter(u => u.gross_now != null) : [];
  const aged = inv ? inv.filter(u => u.days >= 60).length : null; const higher = inv ? inv.filter(u => u.position === 'higher').length : null;
  const flow2 = `<div class="os-flow" data-testid="flow-inv">${node('Inventory', String(d.inventory.units), `${d.inventory.new} new · ${d.inventory.used} used`, false, 'inventory', tg)}${node('Pricing', higher != null ? `${higher} above rival` : '…', 'units priced above a matching rival unit', higher == null, 'pricing', tg)}${node('Turn', aged != null ? `${aged} aged 60+ d` : '…', 'days since the dealer site inventory date', aged == null, 'inventory', tg)}${node('Gross', costs.length ? usd(costs.reduce((a, u) => a + u.gross_now, 0)) : 'needs unit costs', costs.length ? `gross at today's prices on ${costs.length} units with ${dm ? 'DEMO' : 'entered'} costs` : 'enter unit costs (Pricing → Costs & rules)', !costs.length, 'pricing', costs.length ? (dm ? 'DEMO' : 'USER INPUT') : null)}</div>`;
  const s = d.depts.service, kp = d.kpis || {};
  const flow3 = s && s.connected ? `<div class="os-flow" data-testid="flow-service">${node('Service', kp.service ? kp.service[0].value : '–', kp.service ? esc(kp.service[0].label) : '', false, 'service', 'DEMO')}${node('Customer', kp.service ? kp.service[1].value : '–', kp.service ? esc(kp.service[1].label) : '', false, 'service', 'DEMO')}${node('Trade window', kp.retention ? kp.retention[0].value : '–', 'past buyers in a trade or lease-end window', false, 'retention', 'DEMO')}${node('Sale', 'needs data', 'Service-to-sale conversion needs DMS history', true, 'sales')}${node('Gross', 'needs data', 'not connected', true, 'profit')}</div>` : `<div class="os-flow" data-testid="flow-service">${node('Service', 'needs data', esc(d.depts.service ? d.depts.service.needs : 'Service drive data'), true, 'service')}${node('Customer', 'needs data', 'needs service history', true, 'service')}${node('Trade', 'needs data', 'needs past-buyer dates', true, 'retention')}${node('Sale', 'needs data', 'needs Sold Log', true, 'sales')}${node('Gross', 'needs data', 'not connected', true, 'profit')}</div>`;
  const sl = scoreLine(d);
  return `<div class="os-sh"><h2>Profit engine</h2><span class="os-src">How a dollar moves through the store. A step with no connected data says so. Click a step to open that area.</span></div>
  <div class="os-panel os-pad"><h3 style="font-size:16px;margin-bottom:10px">Leads → appointments → shows → sales → gross → profit</h3>${flow1}<p class="os-src">${S ? 'Counts for the last 30 days.' : 'Loading counts…'} ${noCrm && M ? 'Import your CRM Sold Log in the Money view to fill in sales and gross.' : ''}</p></div>
  <div class="os-panel os-pad" style="margin-top:var(--s-4)"><h3 style="font-size:16px;margin-bottom:10px">Inventory → pricing → turn → gross</h3>${flow2}${inv ? '' : '<p class="os-src">Open the Inventory view once to load unit data.</p>'}</div>
  <div class="os-panel os-pad" style="margin-top:var(--s-4)"><h3 style="font-size:16px;margin-bottom:10px">Service → customer → trade → sale → gross</h3>${flow3}</div>
  <section class="os-sec"><div class="os-sh"><h2>Tracked results</h2><span class="os-src">what has been recorded from decisions made here</span></div>${scoreboard(d, sl)}</section>
  <section class="os-sec"><div class="os-sh"><h2>Learning</h2></div>${learnView(d)}</section>
  <div class="os-row" style="margin-top:14px"><a class="os-btn" href="#/money" data-testid="to-money">Open the Money view (leads, deals, imports)</a><a class="os-btn" href="#/pricing">Open Pricing (costs & rules)</a></div>`;
}

/* ---------------- Profit calculator (same math + storage key as /gm/calculator.html) ---------------- */
const CKEY = 'dealerbot.gm.calc.v1';
const CIDS = [['leads', 'Monthly internet leads', '', 'e.g. from your CRM'], ['resp', 'Current average response time (optional)', 'min', 'not used in the math'], ['appt', 'Appointment set %', '%', ''], ['show', 'Show %', '%', ''], ['close', 'Close %', '%', ''], ['gross', 'Average front + back gross per deal', '$', ''], ['price', 'Dealer Bot monthly price (optional)', '$', 'any number you want to test']];
const CRULES = { leads: [0, 1e6], appt: [0, 100], show: [0, 100], close: [0, 100], gross: [0, 1e6], price: [0, 1e7], resp: [0, 1e5] };
const cparse = v => { if (v == null) return null; const s = String(v).replace(/[$,%\s]/g, ''); if (s === '') return null; return /^-?\d*\.?\d+$/.test(s) ? parseFloat(s) : NaN; };
const cnum = (n, d = 1) => (Math.round(n * 10 ** d) / 10 ** d).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: d });
const cload = () => { try { return JSON.parse(localStorage.getItem(CKEY) || 'null') || { in: {}, scen: {} }; } catch { return { in: {}, scen: {} }; } };
const csave = s => { try { localStorage.setItem(CKEY, JSON.stringify(s)); return true; } catch { return false; } };
const cchain = (l, a, s, c, g) => { const ap = l * a / 100, sh = ap * s / 100, dl = sh * c / 100; return { appts: ap, shows: sh, deals: dl, gross: dl * g }; };
const clamp = x => Math.min(100, Math.max(0, x));
function cbase(S) {
  const v = {}; let ok = true; const bad = [];
  ['leads', 'appt', 'show', 'close', 'gross', 'price', 'resp'].forEach(id => { const x = cparse(S.in[id]); const r = CRULES[id]; const inv = x != null && (isNaN(x) || x < r[0] || x > r[1]); if (inv) bad.push(id); v[id] = inv ? NaN : x; if (['leads', 'appt', 'show', 'close', 'gross'].includes(id) && (x == null || inv)) ok = false; });
  return { v, ok, bad };
}
function calcView(d) {
  const S = cload();
  const fields = CIDS.map(([id, lab, u, hint]) => `<div class="f"><label class="os-lab" for="c-${id}">${esc(lab)}</label><div class="os-inwrap">${u === '$' ? '<span class="u">$</span>' : ''}<input class="os-inp" id="c-${id}" data-in="os-calc" data-f="${id}" inputmode="decimal" autocomplete="off" value="${esc(S.in[id] ?? '')}" data-testid="calc-${id}" ${u === '$' ? 'style="padding-left:26px"' : ''}>${u === '%' ? '<span class="u r">%</span>' : u === 'min' ? '<span class="u r">min</span>' : ''}</div>${hint ? `<div class="os-src">${esc(hint)}</div>` : ''}<div class="os-err" id="c-${id}-e" hidden></div></div>`).join('');
  const scen = [['cons', 'Conservative'], ['base', 'Base'], ['opt', 'Optimistic']].map(([k, l]) => `<tr data-row="${k}" data-testid="scen-row-${k}"><td><b>${l}</b></td>${['appt', 'show', 'close'].map(f => `<td><input class="os-inp" style="width:84px" inputmode="decimal" data-in="os-calc-s" data-k="${k}" data-f="${f}" id="cs-${k}-${f}" aria-label="${l}: change in ${f} percentage points" value="${esc((S.scen[k] || {})[f] ?? '')}" placeholder="± pts" data-testid="cs-${k}-${f}"></td>`).join('')}<td class="r os-num" data-o="appts">–</td><td class="r os-num" data-o="deals">–</td><td class="r os-num" data-o="xdeals">–</td><td class="r os-num" data-o="xgross">–</td><td class="r os-num" data-o="net">–</td></tr>`).join('');
  const dm = isDemo(); const gmOK = d.role === 'gm' || d.role === 'gsm';
  const A = d.assumptions;
  return `<div class="os-sh"><h2>Profit calculator</h2>${tag('USER INPUT')}<span class="os-src">Your store's numbers. Every box starts empty: nothing is assumed for you.</span></div>
  <div class="os-grid os-g2" style="align-items:start">
   <div class="os-panel os-pad"><div class="os-eyebrow">Your inputs, not a forecast</div><div class="os-calc" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:10px">${fields}</div>
     <div class="os-row" style="margin-top:12px"><button class="os-btn sm" data-a="os-calc-clear" data-testid="calc-clear">Clear saved inputs</button><button class="os-btn sm" data-a="os-calc-copy" data-testid="calc-copy">Copy my summary</button></div>
     <p class="os-src" id="calc-saved" role="status" data-testid="calc-saved">Saved in this browser only (same store as the GM page). Nothing is sent anywhere.</p></div>
   <div class="os-panel os-pad" aria-live="polite" data-testid="calc-output"><div class="os-eyebrow">Your baseline ${tag('USER INPUT')}</div>
     <div id="calc-empty" class="os-empty" data-testid="calc-empty" style="margin-top:8px">Fill in leads, appointment %, show %, close % and average gross. Nothing is shown until you do.</div>
     <div id="calc-main" hidden><div class="os-eyebrow" style="margin-top:10px">Break-even</div><div class="os-total os-num" id="be-val" data-testid="be-val">–</div><p class="os-note" id="be-exp"></p><dl class="os-kv" id="kv-base" data-testid="kv-base"></dl><p class="os-src" id="calc-formula" data-testid="calc-formula"></p>
     <div class="os-panel os-pad" style="margin-top:10px" data-testid="calc-engine"><div class="os-eyebrow">Use in the Money engine</div><p class="os-note" id="calc-eng-note"></p><div class="os-row"><button class="os-btn money sm" data-a="os-calc-apply" data-testid="calc-apply" ${dm || !gmOK ? 'disabled' : ''}>Use my numbers in the Money engine</button></div>
       <p class="os-src">${dm ? 'The demo store keeps its own labeled DEMO assumptions so shared demo numbers are never changed by a visitor. Open your own store to apply yours.' : gmOK ? 'Sets average gross and lead-to-sale rate for this store (tagged USER INPUT). Lead value = leads × your rate × your gross. Not a forecast.' : 'Only the GM or GSM can change the engine assumptions.'}</p>
       <p class="os-src" data-testid="calc-engine-now">Engine currently uses: average gross ${A.avg_front_gross.value != null ? usd(A.avg_front_gross.value) + ' ' + esc(A.avg_front_gross.tag || '') : 'not set'} · lead-to-sale rate ${A.lead_close_rate_pct.value != null ? A.lead_close_rate_pct.value + '% ' + esc(A.lead_close_rate_pct.tag || '') : 'not set'}.</p></div></div></div></div>
  <section class="os-sec"><div class="os-sh"><h2>Scenarios</h2><span class="os-src">You type the improvements (percentage points). Nothing is pre-filled.</span></div>
   <div class="os-panel os-scroll"><table class="os-tbl" data-testid="scen-table"><thead><tr><th>Scenario</th><th>Δ appointment %</th><th>Δ show %</th><th>Δ close %</th><th class="r">Appts / mo</th><th class="r">Deals / mo</th><th class="r">Extra deals</th><th class="r">Extra gross</th><th class="r" id="net-h">Extra gross</th></tr></thead><tbody>${scen}</tbody></table></div>
   <p class="os-src" id="scen-note" style="margin-top:8px"></p><p class="os-src" id="scen-empty" data-testid="scen-empty">Enter your baseline first, then type your own assumptions in any row.</p></section>
  <div class="os-row" style="margin-top:14px"><a class="os-btn" href="../gm/calculator.html" data-testid="to-gm-calc">Open the standalone GM page</a><button class="os-btn p" data-a="os-go" data-v="pilot">Use this in a go/no-go rule (30-day pilot)</button></div>`;
}
function calcRefresh() {
  if (sub() === 'pilot') return pilotSheet();
  if (!$('#calc-main')) return; const S = cload(); const { v: b, ok, bad } = cbase(S);
  CIDS.forEach(([id]) => { const e = $('#c-' + id + '-e'), i = $('#c-' + id); if (!e) return; const isBad = bad.includes(id); i.setAttribute('aria-invalid', isBad); e.hidden = !isBad; e.textContent = isBad ? (id === 'leads' || id === 'gross' || id === 'price' || id === 'resp' ? 'Enter a number, 0 or more.' : 'Enter a percent from 0 to 100.') : ''; });
  const rows = $$('[data-row]'); const out = $('#calc-main'), empty = $('#calc-empty');
  if (!ok) { out.hidden = true; empty.hidden = false; $('#scen-empty').hidden = false; $('#scen-note').textContent = ''; rows.forEach(r => $$('[data-o]', r).forEach(c => { c.textContent = '–'; c.className = 'r os-num'; })); return; }
  empty.hidden = true; out.hidden = false; const base = cchain(b.leads, b.appt, b.show, b.close, b.gross); const hp = b.price != null && !isNaN(b.price) && b.price > 0;
  const be = $('#be-val'), ex = $('#be-exp');
  if (!hp) { be.textContent = '–'; ex.textContent = 'Add a monthly price (any number you want to test) to see how many extra deals per month cover it.'; }
  else if (b.gross <= 0) { be.textContent = '–'; ex.textContent = 'Average gross must be above $0 to compute break-even.'; }
  else { const n = b.price / b.gross; be.textContent = cnum(n, 2) + (Math.abs(n - 1) < .005 ? ' extra deal' : ' extra deals'); const ea = b.show > 0 && b.close > 0 ? n / (b.show / 100 * b.close / 100) : null;
    ex.textContent = `At ${usd(b.gross)} average gross, ${usd(b.price)} a month is covered by ${cnum(n, 2)} extra deal${Math.abs(n - 1) < .005 ? '' : 's'} a month.` + (ea != null ? ` At your current show and close rates that is about ${cnum(ea, 1)} extra appointments a month.` : ''); }
  const kv = [['Appointments set / month', cnum(base.appts, 1)], ['Shows / month', cnum(base.shows, 1)], ['Deals / month (your baseline)', cnum(base.deals, 1)], ['Gross / month (your baseline)', usd(base.gross)]];
  if (hp) { kv.push(['Dealer Bot price / month (your input)', usd(b.price)]); if (base.deals > 0 && b.gross > 0) kv.push(['Break-even as a share of your current deals', cnum(100 * (b.price / b.gross) / base.deals, 1) + '%']); }
  if (b.resp != null && !isNaN(b.resp)) kv.push(['Current avg response time (your input, not used in math)', cnum(b.resp, 1) + ' min']);
  $('#kv-base').innerHTML = kv.map(r => `<dt>${r[0]}</dt><dd class="os-num">${r[1]}</dd>`).join('');
  $('#calc-formula').textContent = `Your math: ${cnum(b.leads, 0)} leads × ${b.appt}% × ${b.show}% × ${b.close}% = ${cnum(base.deals, 2)} deals; × ${usd(b.gross)} = ${usd(base.gross)}${hp && b.gross > 0 ? `; ${usd(b.price)} ÷ ${usd(b.gross)} = ${cnum(b.price / b.gross, 2)} deals` : ''}. Counts gross only, ignoring other costs (for example commissions). Your inputs, not a forecast.`;
  const rate = b.appt * b.show * b.close / 10000; const en = $('#calc-eng-note'); if (en) en.innerHTML = `Your chain gives a lead-to-sale rate of <b class="os-num">${cnum(rate, 2)}%</b> (${b.appt}% × ${b.show}% × ${b.close}%) and average gross <b class="os-num">${usd(b.gross)}</b> ${tag('USER INPUT')}.`;
  let any = false; const nh = $('#net-h'); if (nh) nh.textContent = hp ? 'Extra gross − price' : 'Extra gross';
  rows.forEach(r => { const k = r.dataset.row, dd = {}; let typed = false, isbad = false;
    ['appt', 'show', 'close'].forEach(f => { const t = String((S.scen[k] || {})[f] ?? '').trim(); const x = cparse(t); if (t === '') { dd[f] = 0; return; } if (isNaN(x) || x < -100 || x > 100) { isbad = true; return; } dd[f] = x; typed = true; });
    const cells = {}; $$('[data-o]', r).forEach(c => { cells[c.dataset.o] = c; c.className = 'r os-num'; });
    if (isbad || !typed) { Object.values(cells).forEach(c => c.textContent = isbad ? 'check inputs' : '–'); return; } any = true;
    const s = cchain(b.leads, clamp(b.appt + dd.appt), clamp(b.show + dd.show), clamp(b.close + dd.close), b.gross); const xd = s.deals - base.deals, xg = s.gross - base.gross;
    cells.appts.textContent = cnum(s.appts, 1); cells.deals.textContent = cnum(s.deals, 1); cells.xdeals.textContent = (xd >= 0 ? '+' : '−') + cnum(Math.abs(xd), 2); cells.xgross.textContent = usd(xg);
    if (hp) { const nt = xg - b.price; cells.net.textContent = usd(nt); cells.net.style.color = nt >= 0 ? 'var(--os-mint)' : 'var(--os-coral)'; } else cells.net.textContent = usd(xg); });
  $('#scen-empty').hidden = any; $('#scen-note').textContent = any ? 'Each row applies only the percentage-point changes you typed to your own baseline (rates held between 0% and 100%). These are your assumptions, not results from any dealership, and not a forecast.' : '';
}
function calcInput(el) {
  const S = cload(); if (el.dataset.in === 'os-calc') S.in[el.dataset.f] = el.value; else { (S.scen[el.dataset.k] = S.scen[el.dataset.k] || {})[el.dataset.f] = el.value; }
  const ok = csave(S); const n = $('#calc-saved'); if (n) n.textContent = ok ? 'Saved in this browser only (same store as the GM page). Nothing is sent anywhere.' : 'Could not save (private mode?). Your numbers still work on this page.'; calcRefresh();
}
async function calcApply() {
  const { v: b, ok } = cbase(cload()); if (!ok) return toast('Fill in your baseline first', 'Leads, three percentages and average gross are needed.');
  try { const rate = Math.round(b.appt * b.show * b.close / 100) / 100; await api(`${tid()}/assumptions`, { body: { assumptions: { avg_front_gross: b.gross, lead_close_rate_pct: rate } } });
    toast('Money engine updated', `Average gross ${usd(b.gross)} and lead-to-sale rate ${rate}% are now used, tagged USER INPUT.`); await load(true); paint(true); } catch (e) { toast('Not saved', e.message + (e.details ? ': ' + e.details.join('; ') : '')); }
}
function calcCopy() {
  const { v: b, ok } = cbase(cload()); const n = $('#calc-saved'); if (!ok) { n.textContent = 'Fill in the first five boxes to copy a summary.'; return; } const base = cchain(b.leads, b.appt, b.show, b.close, b.gross), hp = b.price > 0;
  const t = `My store’s numbers (my inputs, not a forecast)\nLeads/month: ${b.leads}; appointment set ${b.appt}%; show ${b.show}%; close ${b.close}%; avg front+back gross ${usd(b.gross)}\nBaseline deals/month: ${cnum(base.deals, 2)}; gross/month: ${usd(base.gross)}${hp && b.gross > 0 ? `\nDealer Bot price tested: ${usd(b.price)}/month; break-even: ${cnum(b.price / b.gross, 2)} extra deals/month` : ''}`;
  window.__lastCopy = t; const done = () => { n.textContent = 'Summary copied to your clipboard.'; };
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, () => { n.textContent = 'Copy blocked by the browser.'; }); else n.textContent = 'Copy is not available in this browser.';
}

/* ---------------- 30-day pilot ---------------- */
function pilotView(d) {
  const steps = [['Day 0', 'You sign the pilot agreement and data agreement and name a project owner per rooftop.'], ['Day 1', '30-minute kickoff with the GM or Internet/BDC director: approvers, send window, sending method, your CRM and vendors.'], ['Days 1–3', 'Lead providers and your website vendor add Dealer Bot as an additional lead recipient (or you set one forwarding rule). You start the baseline export. We load inventory from your public site and start the price sync and the same-brand rival monitor.'], ['Days 3–5', 'One test lead per source, confirmed end to end. CRM write-back stays off unless confirmed.'], ['Days 5–6', 'Your approvers do a dry run on test leads (approve, edit, reject) and set price-alert thresholds with your sales managers.'], ['Day 7', 'Go-live call on the sources that passed testing.'], ['Pilot days 1–30', 'Your team approves drafts daily and marks outcomes. Daily digest and a weekly 15-minute check-in.'], ['Pilot day 30', 'Review call: measured results against your own prior 60–90 days, with projections labeled separately.']];
  return `<div class="os-sh"><h2>30-day pilot</h2><span class="os-src">Prove it on your leads, against your own baseline. Email and text stay off until you approve them.</span></div>
  <div class="os-grid os-g2" style="align-items:start"><div class="os-panel os-pad"><div class="os-eyebrow">What we set up</div><ol class="os-timeline" data-testid="pilot-steps">${steps.map(s => `<li><b>${esc(s[0])}</b> ${esc(s[1])}</li>`).join('')}</ol></div>
   <div class="os-panel os-pad" data-testid="gonogo"><div class="os-eyebrow">A go/no-go rule, written before the data exists</div><p class="os-note">On Day 1 the GM sets the thresholds in writing. Your worksheet uses the numbers from the Profit calculator:</p><div id="gng-sheet" data-testid="gng-sheet"></div>
    <p class="os-src">Everything is compared with your own prior 60–90 days. No industry benchmarks. Projections are always labeled and never mixed with measured results.</p></div></div>
  <section class="os-sec"><div class="os-sh"><h2>Request a pilot</h2><span class="os-src">Saved for a personal follow-up. Nothing is emailed or sent when you press this.</span></div>
   <div class="os-panel os-pad"><form id="pilot-form" novalidate class="os-calc" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px" data-testid="pilot-form">
    <div class="f"><label class="os-lab" for="pr-name">Name</label><input class="os-inp" id="pr-name" name="name" autocomplete="name" data-testid="pr-name"></div>
    <div class="f"><label class="os-lab" for="pr-store">Dealership</label><input class="os-inp" id="pr-store" name="dealership" autocomplete="organization" data-testid="pr-store"></div>
    <div class="f"><label class="os-lab" for="pr-email">Email</label><input class="os-inp" id="pr-email" name="email" type="email" autocomplete="email" data-testid="pr-email"></div>
    <div class="f"><label class="os-lab" for="pr-msg">Anything we should know (optional)</label><input class="os-inp" id="pr-msg" name="message" data-testid="pr-msg"></div>
    <div class="f" style="grid-column:1/-1"><div class="os-row"><button class="os-btn money" type="submit" data-testid="pr-submit">Request a pilot</button><span class="os-src" id="pr-status" role="status" data-testid="pr-status">Saved for follow-up only. Not sent to your CRM, not emailed.</span></div></div></form></div></section>
  <div class="os-row" style="margin-top:14px"><a class="os-btn" href="../gm/pilot.html" data-testid="to-gm-pilot">Open the full pilot plan (GM page)</a><button class="os-btn" data-a="os-go" data-v="calc">Back to the Profit calculator</button></div>`;
}
function pilotSheet() {
  const el = $('#gng-sheet'); if (!el) return; const { v: b, ok } = cbase(cload());
  if (!ok) { el.innerHTML = `<div class="os-empty" style="padding:14px">Run the <button class="os-btn sm" data-a="os-go" data-v="calc">Profit calculator</button> first. Nothing is filled in for you.</div>`; return; }
  const base = cchain(b.leads, b.appt, b.show, b.close, b.gross);
  el.innerHTML = `<dl class="os-kv"><dt>Your baseline deals / month</dt><dd class="os-num">${cnum(base.deals, 1)}</dd><dt>Your baseline gross / month</dt><dd class="os-num">${usd(base.gross)}</dd>${b.price > 0 && b.gross > 0 ? `<dt>Extra deals per month to cover ${usd(b.price)}</dt><dd class="os-num">${cnum(b.price / b.gross, 2)}</dd>` : ''}</dl><p class="os-src">Your thresholds are yours to write on Day 1. This page fills nothing in for you. ${tag('USER INPUT')}</p>`;
}
async function pilotSubmit(f) {
  const st = $('#pr-status'); const body = { name: f.name.value, dealership: f.dealership.value, email: f.email.value, message: f.message.value, source: 'app-pilot' };
  try { const r = await fetch(new URL('../api/v1/demo-requests', location.href).href, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((j.details || [j.error || 'failed']).join('; ')); st.textContent = 'Saved. Nothing was emailed or sent; Ryder will follow up personally.'; st.style.color = 'var(--os-mint)'; f.reset(); }
  catch (e) { st.textContent = 'Not saved: ' + e.message; st.style.color = 'var(--os-coral)'; }
}

/* ---------------- GM self-serve: session, setup wizard, targets vs pace, go-live ---------------- */
async function ensureCsrf() {
  if (O.csrf || O.csrfTried) return O.csrf; O.csrfTried = true;
  try { const r = await fetch(V2 + 'auth/me', { credentials: 'same-origin', headers: { Accept: 'application/json' } }); const j = await r.json(); if (j && j.signed_in) { O.csrf = j.csrf; O.me = j; } } catch { }
  return O.csrf;
}
async function v2post(path, body) {
  const r = await fetch(V2 + path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json', ...(O.csrf ? { 'X-CSRF-Token': O.csrf } : {}) }, body: JSON.stringify(body || {}) });
  const j = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error((j.details && j.details.join && j.details.join('; ')) || j.error || 'HTTP ' + r.status), { status: r.status }); return j;
}
async function rawPost(url, text) {
  await ensureCsrf();
  const r = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'text/csv', Accept: 'application/json', ...(O.csrf ? { 'X-CSRF-Token': O.csrf } : {}) }, body: text });
  const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || 'HTTP ' + r.status); return j;
}
function adoptTenant(t) {
  const n = D.normalizeTenant ? D.normalizeTenant({ ...t, kind: 'live', origin: 'api-private' }) : { ...t, kind: 'live' };
  D.meta.localTenants = (D.meta.localTenants || []).filter(x => x.id !== n.id).concat([{ ...n, origin: 'api-private' }]);
  D.tenants = (D.tenants || []).filter(x => x.id !== n.id).concat([n]);
  if (!D.meta.user) D.meta.user = { email: (t.email || 'gm@store') }; D.meta.role = 'manager'; D.saveMeta();
  D.selectTenant(n.id); O.err = null; O.d = null; O.tid = null; O.pace = null; O.golive = null; O.inv = null; O.hist = null; O.money = null; O.at = 0;
}
const SU = () => (O.su = O.su || { csv: {}, res: {}, busy: {}, brands: '', rivals: ['', '', ''], mode: 'new', err: '' });
function isAcct() { return !!(O.d && O.d.mode === 'account'); }
function stepDone(k) { const g = O.golive; if (!g) return false; const i = g.items.find(x => x.key === k); return !!(i && i.done); }
const stBadge = ok => ok ? '<span class="os-pill act" style="margin-left:6px">Done</span>' : '<span class="os-pill open" style="margin-left:6px">To do</span>';
function csvCard(kind, title, tg, need, help, cols, optional) {
  const S = SU(), c = S.csv[kind], res = S.res[kind], can = isAcct();
  const prev = c ? (() => { const lines = c.text.split(/\r?\n/).filter(l => l.trim()); return `<div class="os-src" data-testid="su-prev-${kind}">${esc(c.name || 'pasted text')}: ${Math.max(0, lines.length - 1)} data rows. Columns found: <b>${esc((lines[0] || '').slice(0, 200))}</b></div>`; })() : '';
  const out = res ? (res.error ? `<div class="os-err" role="alert" data-testid="su-err-${kind}">${esc(res.error)}</div>` : `<div class="os-ok" data-testid="su-ok-${kind}">${esc(res.summary)}</div>${(res.rejected || []).length ? `<details><summary class="os-src">${res.rejected.length} row(s) skipped: why</summary><ul class="os-note">${res.rejected.slice(0, 8).map(r => `<li>${esc(typeof r === 'string' ? r : ('line ' + r.line + ': ' + r.reason))}</li>`).join('')}</ul></details>` : ''}`) : '';
  return `<div class="os-panel os-pad" data-testid="su-card-${kind}"><div class="os-row"><h3 style="margin:0;font-size:16px">${esc(title)}</h3>${tag('ACTUAL')}${optional ? '<span class="os-chip">optional</span>' : ''}${stBadge(stepDone(need))}</div>
   <p class="os-note">${help}</p><p class="os-src">Columns it understands: ${esc(cols)}</p>
   <div class="os-row" style="margin-top:8px"><input type="file" accept=".csv,text/csv,text/plain" data-in="os-file" data-kind="${kind}" aria-label="Choose a ${esc(title)} CSV file" data-testid="su-file-${kind}" ${can ? '' : 'disabled'}></div>
   <textarea class="os-inp" rows="3" style="margin-top:8px" placeholder="…or paste CSV text here (first row = column names)" data-in="os-csv" data-kind="${kind}" data-testid="su-text-${kind}" ${can ? '' : 'disabled'}>${c && !c.name ? esc(c.text) : ''}</textarea>
   <div id="su-prev-${kind}">${prev}</div>
   <div class="os-row" style="margin-top:8px"><button class="os-btn money sm" data-a="os-import" data-kind="${kind}" data-testid="su-import-${kind}" ${can && c && !S.busy[kind] ? '' : 'disabled'}>${S.busy[kind] ? 'Importing…' : 'Import ' + esc(title.toLowerCase())}</button>${can ? '' : '<span class="os-src">Create your store first (step 1).</span>'}</div>
   <div id="su-out-${kind}" aria-live="polite">${out}</div></div>`;
}
function targetsForm(p, pre) {
  const T = (p && p.targets) || {}, sf = (p && p.so_far) || {}; const typed = sf.source && sf.source.kind === 'typed';
  const v = x => (x == null ? '' : x);
  const soldLog = sf.source && sf.source.kind === 'sold_log';
  return `<form id="${pre}-form" novalidate data-testid="${pre}-form" class="os-calc" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px">
   <div class="f"><label class="os-lab" for="${pre}-u">Monthly unit target</label><input class="os-inp" id="${pre}-u" name="units" inputmode="decimal" value="${esc(v(T.set ? T.units : ''))}" data-testid="${pre}-units"></div>
   <div class="f"><label class="os-lab" for="${pre}-g">Monthly gross target ($)</label><input class="os-inp" id="${pre}-g" name="gross" inputmode="decimal" value="${esc(v(T.set ? T.gross : ''))}" data-testid="${pre}-gross"></div>
   <div class="f"><label class="os-lab" for="${pre}-mu">Units sold so far this month${soldLog ? ' (from your Sold Log)' : ''}</label><input class="os-inp" id="${pre}-mu" name="mtd_units" inputmode="decimal" value="${esc(v(typed ? sf.units : ''))}" placeholder="${soldLog ? 'using your Sold Log' : 'e.g. 9'}" data-testid="${pre}-mtdu"></div>
   <div class="f"><label class="os-lab" for="${pre}-mg">Gross so far this month ($)</label><input class="os-inp" id="${pre}-mg" name="mtd_gross" inputmode="decimal" value="${esc(v(typed ? sf.gross : ''))}" placeholder="${soldLog ? 'using your Sold Log' : 'e.g. 21000'}" data-testid="${pre}-mtdg"></div>
   <div class="f" style="grid-column:1/-1"><div class="os-row"><button class="os-btn money" type="submit" data-testid="${pre}-save">Save targets</button><span class="os-src" id="${pre}-st" role="status" data-testid="${pre}-status">${tag('USER INPUT')} Typed by you. Stored on your store only.</span></div></div></form>`;
}
function setupView(d) {
  const S = SU(), acct = isAcct();
  const g = O.golive; const gl = g ? `${g.done} of ${g.total} go-live items done` : '';
  const acc = acct ? `<div class="os-panel os-pad" data-testid="su-card-account"><div class="os-row"><h3 style="margin:0;font-size:16px">1 · Your store</h3>${stBadge(true)}</div><p class="os-note">Signed in to <b>${esc(d.tenant.name)}</b> as ${esc(roleLabel(d.role))}. ${esc(gl)}.</p>
     <div class="os-row"><button class="os-btn sm" data-a="os-go" data-v="golive" data-testid="su-to-golive">Go-live checklist</button><button class="os-btn sm" data-a="os-signout" data-testid="su-signout">Sign out</button></div></div>`
   : `<div class="os-panel os-pad" data-testid="su-card-account"><div class="os-row"><h3 style="margin:0;font-size:16px">1 · Create your store</h3><span class="os-chip">${S.mode === 'new' ? 'new account' : 'sign in'}</span></div>
     <p class="os-note">This makes a private workspace for your dealership. Your data stays in it. Email and text are OFF: nothing is ever sent without a manager's approval.</p>
     ${S.mode === 'new' ? `<form id="su-form" novalidate data-testid="su-form" class="os-calc" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px">
      <div class="f"><label class="os-lab" for="su-store">Dealership name</label><input class="os-inp" id="su-store" name="store_name" autocomplete="organization" data-testid="su-store"></div>
      <div class="f"><label class="os-lab" for="su-web">Dealership website (required)</label><input class="os-inp" id="su-web" name="website_url" placeholder="https://www.yourdealer.com" data-testid="su-web"></div>
      <div class="f"><label class="os-lab" for="su-brands">Brands you sell (comma separated)</label><input class="os-inp" id="su-brands" name="brands" placeholder="Chevrolet, Buick" data-testid="su-brands"></div>
      <div class="f"><label class="os-lab" for="su-name">Your name</label><input class="os-inp" id="su-name" name="name" autocomplete="name" data-testid="su-name"></div>
      <div class="f"><label class="os-lab" for="su-email">Work email</label><input class="os-inp" id="su-email" name="email" type="email" autocomplete="email" data-testid="su-email"></div>
      <div class="f"><label class="os-lab" for="su-pw">Password (10+ characters)</label><input class="os-inp" id="su-pw" name="password" type="password" autocomplete="new-password" data-testid="su-pw"></div>
      <div class="f" style="grid-column:1/-1"><label class="os-lab">Rival dealers to watch (website + optional name, up to 3)</label>${[0, 1, 2].map(i => `<input class="os-inp" style="margin-top:6px" name="rival${i}" placeholder="https://www.rivaldealer.com" data-testid="su-rival${i}" aria-label="Rival ${i + 1} website">`).join('')}</div>
      <div class="f" style="grid-column:1/-1"><div class="os-row"><button class="os-btn money" type="submit" data-testid="su-create" ${S.busy.acct ? 'disabled' : ''}>${S.busy.acct ? 'Creating…' : 'Create my store'}</button><button class="os-btn" type="button" data-a="os-su-mode" data-m="in" data-testid="su-havelogin">I already have an account</button><span class="os-src" id="su-status" role="status" data-testid="su-status">${esc(S.err)}</span></div></div></form>`
      : `<form id="su-login" novalidate data-testid="su-login" class="os-calc" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px"><div class="f"><label class="os-lab" for="sl-email">Work email</label><input class="os-inp" id="sl-email" name="email" type="email" autocomplete="username" data-testid="sl-email"></div><div class="f"><label class="os-lab" for="sl-pw">Password</label><input class="os-inp" id="sl-pw" name="password" type="password" autocomplete="current-password" data-testid="sl-pw"></div>
      <div class="f" style="grid-column:1/-1"><div class="os-row"><button class="os-btn money" type="submit" data-testid="sl-go">Sign in</button><button class="os-btn" type="button" data-a="os-su-mode" data-m="new">Create a new store instead</button><span class="os-src" id="su-status" role="status" data-testid="su-status">${esc(S.err)}</span></div></div></form>`}
     <p class="os-src">Just looking? <button class="os-btn sm" data-a="os-demo" data-testid="su-demo">Open the demo store</button> (fictional Example Motors, tagged DEMO).</p></div>`;
  const sold = csvCard('sold', '4 · Sold Log (sales and gross)', 'sold', 'sold', 'Your CRM sold-deals export. Powers units and gross so far this month, and the Where-is-the-money outcome tracking. Without it you can type this month\'s numbers in step 5.', 'VIN, Status (sold/lost), Sold Date, Front Gross, Back Gross, Salesperson, Source', true);
  const T = O.pace;
  return `<div class="os-sh"><h2>Set up my store</h2><span class="os-src">Self-serve, about 10 minutes. Nothing is invented for you: each step uses your own files and numbers.</span></div>
  <div class="os-grid" style="gap:14px" data-testid="su-steps">
   ${acc}
   ${csvCard('inventory', '2 · Inventory', 'inventory', 'inventory', 'Upload your inventory export. If your public website already lists your cars, the site read can also fill this in; a file is the reliable route. Unit cost columns are imported too, so margin checks work.', 'VIN, Stock #, Year, Make, Model, Trim, New/Used, Price, MSRP, Mileage, Inventory Date (or Days in Stock), Cost, Photo URL')}
   ${csvCard('leads', '3 · Leads', 'leads', 'leads', 'Upload recent internet leads. Duplicates are skipped. If your file has no first-response times, response speed shows as unknown instead of a guess.', 'First Name, Last Name, Email, Phone, Lead Source, Lead Date, Vehicle, Comments, First Response Time (optional)')}
   ${sold}
   <div class="os-panel os-pad" data-testid="su-card-targets"><div class="os-row"><h3 style="margin:0;font-size:16px">5 · Monthly targets and this month so far</h3>${stBadge(stepDone('targets'))}</div><p class="os-note">Your own numbers. The command center shows pace against them, with the math.</p>${acct ? targetsForm(T, 'su-t') : '<div class="os-empty">Create your store (step 1) to save targets.</div>'}</div>
   <div class="os-panel os-pad" data-testid="su-card-finish"><div class="os-row"><h3 style="margin:0;font-size:16px">6 · Costs and finish</h3></div><p class="os-note">Unit costs come from the inventory file above, or one at a time in Inventory. Enter your average gross and lead-to-sale rate in the Profit calculator so leads can be valued.</p>
    <div class="os-row"><button class="os-btn" data-a="os-go" data-v="calc">Profit calculator</button><button class="os-btn" data-a="os-go" data-v="golive" data-testid="su-checklist">Go-live checklist</button><button class="os-btn money" data-a="os-go" data-v="os" data-testid="su-finish">Open my command center</button></div></div>
  </div>`;
}
async function suCreate(f) {
  const S = SU(); const st = $('#su-status'); const val = n => (f[n] ? f[n].value.trim() : '');
  const rivals = [0, 1, 2].map(i => val('rival' + i)).filter(Boolean).map((u, i) => ({ name: (u.replace(/^https?:\/\/(www\.)?/, '').split(/[\/.]/)[0] || 'Rival ' + (i + 1)), website_url: /^https?:/.test(u) ? u : 'https://' + u }));
  let web = val('website_url'); if (web && !/^https?:/.test(web)) web = 'https://' + web;
  const body = { email: val('email'), name: val('name'), password: f.password.value, store_name: val('store_name'), website_url: web, brands: val('brands').split(',').map(x => x.trim()).filter(Boolean), competitors: rivals, timezone: 'America/Chicago' };
  if (!body.store_name || !body.email || !body.name) { st.textContent = 'Dealership name, your name and email are needed.'; st.style.color = 'var(--os-coral)'; return; }
  S.busy.acct = true; f.querySelector('[data-testid=su-create]').disabled = true; st.textContent = 'Creating your workspace…'; st.style.color = '';
  try {
    const j = await v2post('auth/signup', body); O.csrf = j.csrf; O.csrfTried = true;
    S.secret = j.intake_secret || null;
    adoptTenant({ id: j.tenant_id, name: body.store_name, store_name: body.store_name, website: web, website_url: web, brands: body.brands, competitors: [], email: body.email });
    S.busy.acct = false; S.err = ''; toast('Store created', 'Now upload your inventory and leads. Nothing is sent to anyone.');
    await load(true); await loadGolive(); paint();
  } catch (e) { S.busy.acct = false; S.err = 'Not created: ' + e.message; const b = f.querySelector('[data-testid=su-create]'); if (b) b.disabled = false; st.textContent = S.err; st.style.color = 'var(--os-coral)'; }
}
async function suLogin(f) {
  const S = SU(); const st = $('#su-status');
  try { const j = await v2post('auth/login', { email: f.email.value.trim(), password: f.password.value }); O.csrf = j.csrf; O.csrfTried = true;
    const me = await (await fetch(V2 + 'auth/me', { credentials: 'same-origin' })).json(); const t = me.tenant || {};
    adoptTenant({ id: t.id, name: t.name, store_name: t.name, website: t.website, brands: t.brands || [], competitors: [], email: (me.user || {}).email });
    S.err = ''; await load(true); await loadGolive(); go('os');
  } catch (e) { S.err = 'Could not sign in: ' + e.message; st.textContent = S.err; st.style.color = 'var(--os-coral)'; }
}
async function suSignout() { try { await ensureCsrf(); await v2post('auth/logout', {}); } catch { } O.csrf = null; O.csrfTried = false; D.selectTenant(D.DEMO_ID); O.d = null; O.tid = null; O.pace = null; O.golive = null; toast('Signed out', 'Showing the demo store.'); go('os'); }
async function loadGolive() { try { O.golive = await api(`${tid()}/golive`); } catch { O.golive = null; } }
async function suImport(kind) {
  const S = SU(), c = S.csv[kind]; if (!c) return; S.busy[kind] = true; suRepaintCard(kind);
  try {
    let j, sum;
    if (kind === 'inventory') { j = await api(`${tid()}/onboarding/inventory`, { body: { csv: c.text } }); sum = `${j.units} vehicles loaded (${j.new} new, ${j.used} used), ${j.with_price} with a price, ${j.costs_imported} unit costs. ${j.note || ''}`; }
    else if (kind === 'leads') { j = await api(`${tid()}/onboarding/leads`, { body: { csv: c.text } }); sum = `${j.created} leads loaded, ${j.duplicates} duplicates skipped. ${j.note || ''}`; }
    else { j = await rawPost(new URL('../api/vin/', location.href).href + tid() + '/outcomes/import?filename=' + encodeURIComponent(c.name || 'sold-log.csv'), c.text); const s = j.stats || {}; sum = `${s.accepted || 0} rows accepted (${s.sold || 0} sold, ${s.lost || 0} lost); ${s.sold_with_gross || 0} sold rows carry gross. Nothing was sent to anyone.`; j.rejected = j.rejected || []; }
    S.res[kind] = { summary: sum, rejected: j.rejected || [] }; toast('Imported', sum.slice(0, 90));
    O.d = null; O.at = 0; await loadGolive(); await load(true);
  } catch (e) { S.res[kind] = { error: e.status === 403 ? 'Sign in to your own store first: uploads are only allowed on your private workspace.' : e.message }; }
  S.busy[kind] = false; if (sub() === 'setup') suRepaintCard(kind);
}
function suRepaintCard(kind) { const old = $(`[data-testid="su-card-${kind}"]`); if (!old) return; const t = document.createElement('div'); const n = { inventory: ['2 · Inventory', 'inventory'], leads: ['3 · Leads', 'leads'], sold: ['4 · Sold Log (sales and gross)', 'sold'] }[kind]; t.innerHTML = kind === 'inventory' || kind === 'leads' ? '' : ''; paint(true); }
async function targetsSave(f, pre) {
  const st = $(`#${pre}-st`); const b = {}; ['units', 'gross', 'mtd_units', 'mtd_gross'].forEach(k => { const v = f[k].value.replace(/[$,\s]/g, ''); if (v !== '') b[k] = v; });
  if (b.units == null || b.gross == null) { st.textContent = 'Enter both a unit target and a gross target.'; st.style.color = 'var(--os-coral)'; return; }
  try { await ensureCsrf(); O.pace = await api(`${tid()}/targets`, { body: b }); await loadGolive(); toast('Targets saved', 'Pace now compares your month so far with these targets (USER INPUT).'); paint(); }
  catch (e) { st.textContent = 'Not saved: ' + (e.status === 403 ? 'only the GM or GSM can set targets on this store.' : e.message); st.style.color = 'var(--os-coral)'; }
}
function fileRead(el) {
  const f = el.files && el.files[0]; if (!f) return; const kind = el.dataset.kind;
  if (f.size > 2 * 1024 * 1024) { SU().res[kind] = { error: 'That file is over 2 MB. Export a smaller date range.' }; paint(true); return; }
  const rd = new FileReader(); rd.onload = () => { SU().csv[kind] = { name: f.name, text: String(rd.result || '') }; SU().res[kind] = null; paint(true); }; rd.readAsText(f);
}
function csvInput(el) { const kind = el.dataset.kind; const S = SU(); S.csv[kind] = el.value.trim() ? { name: '', text: el.value } : null; const pv = $('#su-prev-' + kind); if (pv) { const lines = el.value.split(/\r?\n/).filter(l => l.trim()); pv.innerHTML = lines.length ? `<div class="os-src">${Math.max(0, lines.length - 1)} data rows. Columns: <b>${esc((lines[0] || '').slice(0, 200))}</b></div>` : ''; } const b = $(`[data-testid="su-import-${kind}"]`); if (b) b.disabled = !S.csv[kind] || !isAcct(); }

/* targets vs pace on the command center */
function paceBlock(d) {
  const p = O.pace; const gm = d.role === 'gm' || d.role === 'gsm';
  const demoBanner = isDemo() ? `<div class="os-panel os-pad" data-testid="first-look" style="margin-bottom:12px"><div class="os-row"><span class="os-badge-demo">DEMO DATA</span><b>First look: this is Example Motors, a fictional store.</b><span class="grow"></span><button class="os-btn sm money" data-a="os-go" data-v="setup" data-testid="first-look-setup">Start with my store</button><button class="os-btn sm" data-a="os-go" data-v="pilot">See the 30-day pilot</button></div><p class="os-note" style="margin:6px 0 0">Everything below is simulated so you can try every button. Nothing is sent. Set up your own store and the same screens run on your inventory, leads and targets.</p></div>` : '';
  if (!p) return demoBanner;
  const ttag = p.targets.tag, stag = p.so_far.source ? p.so_far.source.tag : null;
  let body;
  if (p.state === 'needs_targets') {
    body = `<div class="os-sh"><h2>Targets vs pace</h2>${tag('USER INPUT')}</div><p class="os-note" data-testid="pace-needs-targets">Enter your monthly unit and gross targets to see where you are against them and what it takes to close the gap. Nothing is assumed for you.</p>${gm ? targetsForm(p, 'pc-t') : `<div class="os-empty">Only the GM or GSM can set targets.</div>`}`;
  } else if (p.state === 'needs_mtd') {
    body = `<div class="os-sh"><h2>Targets vs pace</h2>${tag(ttag)}</div><p class="os-note" data-testid="pace-needs-mtd">Targets: ${p.targets.units} units, ${usd(p.targets.gross)}. To show pace, enter this month's units and gross so far (or import your Sold Log in Set up my store).</p>${gm ? targetsForm(p, 'pc-t') : ''}`;
  } else {
    const u = p.units, gr = p.gross, lm = p.lead_math || {};
    const bar = (lab, pctv, runv, tg) => `<div class="os-bar2" data-testid="pace-bar-${lab}"><div class="os-src">${lab === 'units' ? 'Units' : 'Gross'}: <b>${pctv}%</b> of target, month ${p.days_elapsed && u.pct_of_month != null ? u.pct_of_month : ''}% elapsed</div><div class="tr"><i style="width:${Math.min(100, pctv)}%"></i><em style="left:${Math.min(100, u.pct_of_month)}%" title="Straight-line pace: where you would be if sales were even across the month"></em></div></div>`;
    const short = u.gap_at_run_rate > 0.05;
    const ops = d.opps.filter(o => !o.gone && OPEN_ST.includes(o.status) && o.value != null).slice(0, 3);
    const opsTot = ops.reduce((s, o) => s + (o.value || 0), 0);
    body = `<div class="os-sh"><h2>Targets vs pace</h2>${tag(ttag)}${tag(stag)}<span class="os-src">${esc(p.month)} · day ${Math.floor(p.days_elapsed)} of ${p.days_in_month}</span><span class="grow"></span>${gm ? '<button class="os-btn sm" data-a="os-toggle-t" data-testid="pace-edit">Edit targets</button>' : ''}</div>
    <div class="os-grid os-g2" style="align-items:start">
     <div class="os-panel os-pad" data-testid="pace-panel">
      <div class="os-kpi2"><div><div class="os-eyebrow">Units</div><div class="os-big os-num" data-testid="pace-units">${cnum(u.sold, 0)} <small>of ${cnum(u.target, 0)}</small></div></div><div><div class="os-eyebrow">Gross</div><div class="os-big os-num" data-testid="pace-gross">${usd(gr.so_far)} <small>of ${usd(gr.target)}</small></div></div></div>
      ${bar('units', u.pct_of_target, u.run_rate, u.target)}${bar('gross', gr.pct_of_target, gr.run_rate, gr.target)}
      <p class="os-note" data-testid="pace-gap"><b>${short ? 'You are behind pace.' : 'You are on or ahead of pace.'}</b> Sales so far (${esc(p.so_far.source.label)}). At today's straight-line rate you would finish near <b>${cnum(u.run_rate, 1)} units</b> and <b>${usd(gr.run_rate)}</b> ${tag('ESTIMATED')}${short ? `, about <b>${cnum(u.gap_at_run_rate, 1)} units</b> and <b>${usd(gr.gap_at_run_rate)}</b> short of target` : ''}. That is a straight-line projection of the days so far, not a forecast.</p>
      ${!gm ? '' : `<div id="pace-edit" hidden>${targetsForm(p, 'pc-t')}</div>`}
     </div>
     <div class="os-panel os-pad" data-testid="pace-math"><div class="os-eyebrow">The math, visible ${tag('ESTIMATED')}</div>
      <dl class="os-kv"><dt>Units still needed</dt><dd class="os-num">${cnum(u.target, 0)} − ${cnum(u.sold, 0)} = <b>${cnum(u.remaining, 0)}</b></dd>
       <dt>Days left</dt><dd class="os-num">${cnum(p.days_left, 0)}</dd>
       <dt>Units per day needed</dt><dd class="os-num">${cnum(u.remaining, 0)} ÷ ${cnum(p.days_left, 0)} = <b>${u.per_day_needed != null ? cnum(u.per_day_needed, 1) : 'n/a (month is over)'}</b> <span class="os-src">vs ${cnum(u.per_day_now, 2)} per day so far</span></dd>
       <dt>Gross still needed</dt><dd class="os-num">${usd(gr.target)} − ${usd(gr.so_far)} = <b>${usd(gr.remaining)}</b></dd>
       <dt>Gross per remaining unit</dt><dd class="os-num">${usd(gr.remaining)} ÷ ${cnum(u.remaining, 0)} = <b>${usd(gr.gross_per_remaining_unit)}</b> <span class="os-src">vs ${usd(gr.avg_gross_per_unit_so_far)} avg so far</span></dd>
       <dt>Leads to fill the gap</dt><dd>${lm.leads_needed_for_remaining != null ? `${cnum(u.remaining, 0)} units ÷ ${cnum(lm.close_rate_pct, 1)}% lead-to-sale rate = <b>${cnum(lm.leads_needed_for_remaining, 0)}</b> workable leads ${tag(lm.close_rate_tag)} <span class="os-src">you have ${lm.workable_leads} workable now (about ${cnum(lm.pipeline_units, 1)} units of pipeline)</span>` : `<span class="os-src">${esc(lm.needs || 'Needs your leads and lead-to-sale rate.')}</span>`}</dd></dl>
      <p class="os-src">Targets and typed numbers are USER INPUT. Sold Log figures are MEASURED (DEMO on the demo store). Projections are ESTIMATED and always labeled.</p></div>
    </div>
    <div class="os-panel os-pad" data-testid="pace-actions" style="margin-top:12px"><div class="os-eyebrow">Top actions to close the gap</div>
     ${ops.length ? `<ol class="os-timeline">${ops.map(o => `<li><a href="#/os" data-a="os-open" data-id="${esc(o.id)}" data-testid="pace-op"><b>${esc(o.title)}</b></a> <span class="os-num">${usd(o.value)}</span> ${tag(o.value_tag || 'ESTIMATED')}<span>${esc(o.why)}</span></li>`).join('')}</ol><p class="os-note">If these ${ops.length} were all worked, the estimated exposure at stake is <b>${usd(opsTot)}</b> ${tag('ESTIMATED')} against a ${usd(gr.gap_at_run_rate)} gross gap. That is exposure, not a promise of profit.</p>`
      : '<div class="os-empty">No open opportunities with a valued formula right now. Load inventory, costs and leads so more can be found.</div>'}
     <div class="os-row"><button class="os-btn sm money" data-a="os-show" data-testid="pace-show">Show me where the money is</button><button class="os-btn sm" data-a="os-go" data-v="actions">Action Center</button></div></div>`;
  }
  return demoBanner + `<section class="os-sec" data-testid="pace-section">${body}</section>`;
}

/* go-live checklist */
function goliveView(d) {
  const g = O.golive; if (!g) { setTimeout(async () => { await loadGolive(); if (sub() === 'golive') paint(true); }, 0); return '<div class="os-empty">Loading the checklist…</div>'; }
  const gm = d.role === 'gm' || d.role === 'gsm';
  const target = { account: 'setup', inventory: 'setup', costs: 'setup', leads: 'setup', sold: 'setup', targets: 'setup', assumptions: 'calc', rivals: 'rivals' };
  const row = i => `<li class="os-gl" data-testid="gl-${esc(i.key)}"><span class="os-gl-ck ${i.done ? 'ok' : ''}" aria-hidden="true">${i.done ? '✓' : ''}</span><div class="grow"><b>${esc(i.title)}</b> ${i.done ? '<span class="os-pill act">Done</span>' : '<span class="os-pill open">To do</span>'}<div class="os-src">${esc(i.how)}</div><div class="os-note" style="margin:2px 0 0">${esc(i.detail || '')}</div></div>
    ${i.manual ? (gm ? `<button class="os-btn sm" data-a="os-gl-toggle" data-key="${esc(i.key)}" data-done="${i.done ? '' : '1'}" data-testid="gl-toggle-${esc(i.key)}">${i.done ? 'Undo' : 'Mark done'}</button>` : '') : `<button class="os-btn sm" data-a="os-go" data-v="${target[i.key] || 'setup'}">${i.done ? 'Review' : 'Do this'}</button>`}</li>`;
  const auto = g.items.filter(i => !i.manual), man = g.items.filter(i => i.manual);
  return `<div class="os-sh"><h2>Go-live checklist</h2><span class="os-src">${g.done} of ${g.total} done</span></div>
  <div class="os-panel os-pad" data-testid="gl-off"><div class="os-row"><span class="os-tag t-forecast">EMAIL OFF</span><span class="os-tag t-forecast">SMS OFF</span></div><p class="os-note" style="margin:6px 0 0">${esc(g.outbound.note)} Approving in the app records a decision and creates an internal draft only. Turning email or text on is a separate step below, done with you, after your approvers and send window are set.</p></div>
  <div class="os-tb" style="height:8px;border-radius:99px;background:var(--os-panel2);margin:12px 0;overflow:hidden"><i style="display:block;height:100%;width:${Math.round(100 * g.done / g.total)}%;background:var(--os-mint)"></i></div>
  <div class="os-grid os-g2" style="align-items:start"><div class="os-panel os-pad"><div class="os-eyebrow">Data and setup (checked automatically)</div><ul class="os-gls" data-testid="gl-auto">${auto.map(row).join('')}</ul></div>
   <div class="os-panel os-pad"><div class="os-eyebrow">Before real customers hear from us (you confirm)</div><ul class="os-gls" data-testid="gl-manual">${man.map(row).join('')}</ul>${gm ? '' : '<p class="os-src">Only the GM or GSM can tick these.</p>'}</div></div>
  <div class="os-row" style="margin-top:14px"><button class="os-btn money" data-a="os-go" data-v="pilot" data-testid="gl-pilot">Start the 30-day pilot</button><button class="os-btn" data-a="os-go" data-v="setup">Set up my store</button><button class="os-btn" data-a="os-go" data-v="os">Command center</button></div>`;
}

/* ---------------- Proof: the 5 profit levers, run it now, what-if, proof log, printable report ---------------- */
const LEVERS = [
  { id: 'response', n: 1, name: 'Answer every lead fast', types: ['lead_at_risk'], how: 'Finds leads that have gone quiet or are at risk (nobody has answered or followed up in time) in your lead list.', pl: 'Appointments set → shows → deals → gross, from leads you already paid for.',
    sim: [['dappt', 'Extra appointments set per 100 leads', 'pts'], ['leads', 'Monthly internet leads', ''], ['show', 'Show %', '%'], ['close', 'Close %', '%'], ['gross', 'Average gross per deal', '$']], fx: 'extra deals = leads × (extra appts per 100 ÷ 100) × show% × close%; extra gross = extra deals × average gross',
    calc: v => { const d = v.leads * v.dappt / 100 * v.show / 100 * v.close / 100; return { deals: d, gross: d * v.gross }; } },
  { id: 'price', n: 2, name: 'Watch the price next door', types: ['price_gap', 'price_room'], how: 'Compares your advertised price with same-brand rival listings (matched by model and trim) and shows where you are higher or where there is room.', pl: 'Front-end gross.',
    sim: [['units', 'Units you would reprice', ''], ['per', 'Average price change per unit', '$'], ['pct', 'Share of those that sell as a result', '%']], fx: 'gross change = units × price change per unit × share that sell',
    calc: v => ({ deals: v.units * v.pct / 100, gross: v.units * v.per * v.pct / 100 }) },
  { id: 'followup', n: 3, name: 'Keep leads from dying', types: ['lead_follow_up', 'lead_reactivation'], how: 'Lists leads due a follow-up and old leads that could be re-opened.', pl: 'Deals from leads already bought; lower lead cost per sold unit.',
    sim: [['leads', 'Monthly internet leads', ''], ['revive', 'Extra leads revived per 100', 'pts'], ['close', 'Close % of revived', '%'], ['gross', 'Average gross per deal', '$']], fx: 'extra deals = leads × (revived per 100 ÷ 100) × close%; extra gross = extra deals × average gross',
    calc: v => { const d = v.leads * v.revive / 100 * v.close / 100; return { deals: d, gross: d * v.gross }; } },
  { id: 'nights', n: 4, name: 'Cover nights and floor rushes', types: ['lead_at_risk', 'lead_follow_up'], night: true, how: 'Shows leads that arrived outside 9 AM to 8 PM Central. Replies to them are drafted at once and held until the send window opens.', pl: 'Appointments from evening and overnight leads.',
    sim: [['leads', 'Monthly internet leads', ''], ['after', 'Share arriving after hours', '%'], ['dappt', 'Extra appointment rate on those', 'pts'], ['show', 'Show %', '%'], ['close', 'Close %', '%'], ['gross', 'Average gross per deal', '$']], fx: 'extra deals = leads × after-hours% × extra appt rate × show% × close%; extra gross = extra deals × average gross',
    calc: v => { const d = v.leads * v.after / 100 * v.dappt / 100 * v.show / 100 * v.close / 100; return { deals: d, gross: d * v.gross }; } },
  { id: 'aging', n: 5, name: 'Spot aging inventory', types: ['aged_accelerate', 'aged_liquidate'], how: 'Flags units past your age threshold using the inventory date on your site or file.', pl: 'Floorplan interest and depreciation on units that sit.',
    sim: [['units', 'Aged units you would move sooner', ''], ['days', 'Days saved per unit', 'days'], ['cost', 'Daily holding cost per unit', '$']], fx: 'holding cost saved = units × days saved × daily holding cost',
    calc: v => ({ deals: v.units, gross: v.units * v.days * v.cost }) },
];
const simKey = id => 'dbos.sim.' + id;
const simLoad = id => { try { return JSON.parse(localStorage.getItem(simKey(id)) || '{}'); } catch { return {}; } };
const leverOpps = (d, L) => d.opps.filter(o => !o.gone && L.types.includes(o.type) && (!L.night || (o.evidence && o.evidence.received_at && (() => { const h = +new Date(o.evidence.received_at).toLocaleString('en-US', { ...CT, hour: 'numeric', hour12: false }) % 24; return h < 9 || h >= 20; })())));
function simValues(L) {
  const S = simLoad(L.id), C = cload().in || {}; const v = {}; let ok = true;
  L.sim.forEach(([k]) => { const shared = ['leads', 'show', 'close', 'gross'].includes(k); const raw = S[k] != null && S[k] !== '' ? S[k] : (shared ? C[k] : ''); const x = cparse(raw); v[k] = x; if (x == null || isNaN(x) || x < 0) ok = false; });
  return { v, ok };
}
function simOut(L) {
  const { v, ok } = simValues(L); if (!ok) return `<div class="os-empty" data-testid="sim-empty-${L.id}">Fill every box with your own numbers. Nothing is filled in for you (the shared boxes read from the Profit calculator).</div>`;
  const r = L.calc(v); const money = L.id === 'aging' ? 'holding cost saved' : 'gross change';
  return `<dl class="os-kv" data-testid="sim-out-${L.id}"><dt>Before</dt><dd>Your current numbers, unchanged</dd><dt>After (what-if)</dt><dd class="os-num"><b>${cnum(r.deals, 2)}</b> ${L.id === 'aging' ? 'units moved sooner' : 'extra deals per month'}</dd><dt>${esc(money)}</dt><dd class="os-num"><b>${usd(r.gross)}</b> per month ${tag('USER INPUT')}</dd></dl><p class="os-src" data-testid="sim-formula-${L.id}">Formula: ${esc(L.fx)}. A what-if on your own inputs. It is not a forecast, and no result is claimed.</p>`;
}
function proofLog(d, L) {
  const rows = d.opps.filter(o => L.types.includes(o.type) && !o.gone && !OPEN_ST.includes(o.status));
  if (!rows.length) return '<div class="os-empty" data-testid="plog-empty">Empty until real data exists: no opportunity of this kind has been actioned yet.</div>';
  return `<table class="os-table" data-testid="plog"><thead><tr><th>Opportunity</th><th>Action</th><th>Result</th></tr></thead><tbody>${rows.map(o => `<tr><td><a href="#/os/proof" data-a="os-open" data-id="${esc(o.id)}">${esc(o.title)}</a></td><td>${esc(stLabel(o.status))}${o.decision ? ' · ' + esc(o.decision.by || o.decision.actor || '') : ''}<div class="os-src">${esc(o.decision && o.decision.at ? ct(o.decision.at) : '')}</div></td><td>${o.result && o.result.usd != null ? usd(o.result.usd) + ' ' + tag('USER INPUT') : o.result && o.result.result_usd != null ? usd(o.result.result_usd) + ' ' + tag('USER INPUT') : 'no result recorded yet'}</td></tr>`).join('')}</tbody></table><p class="os-src">Shows what was decided and what the manager recorded afterwards. It does not claim the action caused any result.</p>`;
}
function leverCard(d, L) {
  const S = simLoad(L.id), run = O.run && O.run[L.id]; const opps = run ? run.rows : null;
  const fields = L.sim.map(([k, lab, u]) => { const shared = ['leads', 'show', 'close', 'gross'].includes(k); const val = S[k] != null ? S[k] : (shared ? ((cload().in || {})[k] || '') : ''); return `<div class="f"><label class="os-lab" for="sim-${L.id}-${k}">${esc(lab)}</label><div class="os-inwrap">${u === '$' ? '<span class="u">$</span>' : ''}<input class="os-inp" id="sim-${L.id}-${k}" inputmode="decimal" value="${esc(val)}" data-in="os-sim" data-lever="${L.id}" data-k="${k}" data-testid="sim-${L.id}-${k}"></div></div>`; }).join('');
  return `<article class="os-panel os-pad" data-testid="lever-${L.id}" id="lever-${L.id}"><div class="os-row"><span class="rk" style="font-weight:700">${L.n}</span><h3 style="margin:0;font-size:18px">${esc(L.name)}</h3><span class="grow"></span><button class="os-btn money sm" data-a="os-run" data-lever="${L.id}" data-testid="run-${L.id}">${run ? 'Run it again' : 'Run it now'}</button></div>
   <p class="os-note"><b>How it works:</b> ${esc(L.how)} <b>Where it shows in your P&amp;L:</b> ${esc(L.pl)}</p>
   <div id="run-out-${L.id}" aria-live="polite" data-testid="run-out-${L.id}">${run ? runOut(d, L, run) : '<p class="os-src">Press “Run it now” to run the engine on your store’s current data and see the rows behind every count.</p>'}</div>
   <h4 class="os-eyebrow" style="margin-top:14px">Before / after on your own numbers ${tag('USER INPUT')}</h4>
   <div class="os-calc" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px">${fields}</div><div id="sim-res-${L.id}" style="margin-top:8px">${simOut(L)}</div>
   <h4 class="os-eyebrow" style="margin-top:14px">Proof log: Opportunity → Action → Result</h4>${proofLog(d, L)}</article>`;
}
function runOut(d, L, run) {
  const rows = run.rows; const val = rows.reduce((s, o) => s + (o.value || 0), 0);
  return `<div class="os-ok" data-testid="run-sum-${L.id}" style="color:var(--os-ink)"><b>${rows.length}</b> ${rows.length === 1 ? 'opportunity' : 'opportunities'} found at ${esc(ct(run.at))} on ${isDemo() ? 'the DEMO store' : 'your store'}${rows.length ? `, with an estimated exposure of <b>${usd(val)}</b> ${tag('ESTIMATED')}` : ''}.</div>
   ${rows.length ? `<table class="os-table" data-testid="run-rows-${L.id}"><thead><tr><th>Evidence row (click to open)</th><th>Estimated</th><th>Status</th></tr></thead><tbody>${rows.slice(0, 12).map(o => `<tr><td><a href="#/os/proof" data-a="os-open" data-id="${esc(o.id)}" data-testid="run-row">${esc(o.title)}</a></td><td class="os-num">${o.value != null ? usd(o.value) + ' ' + tag(o.value_tag || 'ESTIMATED') : 'needs input'}</td><td>${esc(stLabel(o.status))}</td></tr>`).join('')}</tbody></table>${rows.length > 12 ? `<p class="os-src">Showing 12 of ${rows.length}. The rest are in the Action Center.</p>` : ''}` : `<p class="os-src">${L.night ? 'No leads outside 9 AM to 8 PM Central in the current list.' : 'None right now. That may mean nothing is wrong, or that the data this lever needs is not loaded yet (see Set up my store).'}</p>`}`;
}
function proofView(d) {
  const M = O.money && !O.money.error ? O.money : null; const C = cload().in || {}; const cb = cbase(cload());
  const base = cb.ok ? cchain(cb.v.leads, cb.v.appt, cb.v.show, cb.v.close, cb.v.gross) : null;
  const sl = scoreLine(d);
  const report = `<section class="os-sec os-print" id="proof-report" data-testid="proof-report"><div class="os-sh"><h2>Pilot proof report</h2><span class="grow"></span><button class="os-btn sm" data-a="os-print" data-testid="proof-print">Print or save as PDF</button></div>
   <div class="os-panel os-pad"><p class="os-note"><b>${esc(d.tenant.name)}</b> · prepared ${esc(ct(new Date().toISOString()))}${isDemo() ? ' · <b>DEMO store, fictional data</b>' : ''}. Baseline is the dealer's own prior numbers. Measured is what the imported CRM data shows. The two are shown side by side; this report does not claim that Dealer Bot caused any change.</p>
   <table class="os-table"><thead><tr><th>Measure</th><th>Baseline (your numbers)</th><th>Measured in pilot</th></tr></thead><tbody>
    <tr><td>Internet leads per month</td><td>${C.leads ? cnum(+C.leads, 0) + ' ' + tag('USER INPUT') : 'not entered'}</td><td>${M && M.leads ? cnum(M.leads.received, 0) + ' (last 30 days) ' + tag(isDemo() ? 'DEMO' : 'MEASURED') : 'no lead data'}</td></tr>
    <tr><td>Appointment set %</td><td>${C.appt ? esc(C.appt) + '% ' + tag('USER INPUT') : 'not entered'}</td><td>${M && M.appointments && (M.appointments.crm_confirmed || M.appointments.dealerbot_logged) && M.leads.received ? cnum(100 * (M.appointments.crm_confirmed || M.appointments.dealerbot_logged) / M.leads.received, 1) + '% ' + tag(isDemo() ? 'DEMO' : 'MEASURED') : 'needs appointment data'}</td></tr>
    <tr><td>Deals sold</td><td>${base ? cnum(base.deals, 1) + ' per month (from your funnel) ' + tag('USER INPUT') : 'not entered'}</td><td>${M && M.deals && M.deals.sold != null ? cnum(M.deals.sold, 0) + ' (last 30 days) ' + tag(isDemo() ? 'DEMO' : 'MEASURED') : 'import your Sold Log'}</td></tr>
    <tr><td>Gross</td><td>${base ? usd(base.gross) + ' per month ' + tag('USER INPUT') : 'not entered'}</td><td>${M && M.deals && M.deals.gross_total != null ? usd(M.deals.gross_total) + ' (last 30 days) ' + tag(isDemo() ? 'DEMO' : 'MEASURED') : 'import your Sold Log'}</td></tr>
    <tr><td>Opportunities found / actioned</td><td>–</td><td>${sl.found} found, ${sl.acted} actioned, ${sl.resN} with a result entered ${tag('MEASURED')}</td></tr>
    <tr><td>Results the manager recorded</td><td>–</td><td>${sl.resN ? usd(sl.res) + ' ' + tag('USER INPUT') : 'none recorded yet'}</td></tr></tbody></table>
   <p class="os-src">Tags: USER INPUT typed by the dealer · MEASURED counted from imported data · ESTIMATED formula on the item · DEMO fictional. Email and SMS are OFF; nothing was sent to a customer.</p></div></section>`;
  return `<div class="os-sh"><h2>Proof: the five profit levers</h2><span class="os-src">Run each on real data, test it on your own numbers, and keep a log. No result is claimed until it exists.</span></div>
  <div class="os-grid" style="gap:14px" data-testid="levers">${LEVERS.map(L => leverCard(d, L)).join('')}</div>${report}`;
}
async function runLever(id) {
  const L = LEVERS.find(x => x.id === id); O.run = O.run || {}; const b = $(`[data-testid="run-${id}"]`); if (b) { b.disabled = true; b.textContent = 'Running…'; }
  O.d = null; O.at = 0; await load(true); if (!O.d) return; O.run[id] = { at: new Date().toISOString(), rows: leverOpps(O.d, L) }; paint(true);
  const el = $(`#lever-${id}`); if (el) el.scrollIntoView({ block: 'nearest' });
}

/* ---------------- 3D stage (lazy) with 2D fallback ---------------- */
const STATE_TXT = { opportunity: 'high opportunity', attention: 'needs attention', normal: 'normal', off: 'not connected' };
function disposeScene() { if (O.scene) { try { O.scene.dispose(); } catch { } O.scene = null; } }
function stageLabels(d) {
  const box = $('#os-labels'); if (!box) return;
  const ar = AREAS.map(a => { if (a === 'calc') return `<button class="os-lbl normal" data-a="os-area" data-area="calc" data-lbl="calc" data-testid="lbl-calc"><b>Profit calculator</b><span>your numbers</span></button>`;
    const x = d.depts[a]; const st = x ? (x.connected ? x.state : 'off') : 'off';
    return `<button class="os-lbl ${st}" data-a="os-area" data-area="${a}" data-lbl="${a}" data-testid="lbl-${a}" aria-label="${esc(ALABEL[a])}: ${esc(STATE_TXT[st])}"><b>${esc(ALABEL[a])}</b><span>${x && x.connected ? usd(x.value || 0) : 'needs data'}</span></button>`; }).join('');
  const core = `<button class="os-lbl core" data-a="os-show" data-lbl="core" data-testid="lbl-core"><b>${usd(d.totals.estimated)}</b><span>total opportunity</span></button>`;
  const ag = d.agents.map(a => `<button class="os-agdot ${agCls(a)}" data-a="os-agent" data-id="${esc(a.id)}" data-lbl="agent:${esc(a.id)}" title="${esc(a.name)}: ${esc(a.status)}" aria-label="${esc(a.name)}: ${esc(a.status)}"></button>`).join('');
  box.innerHTML = ar + core + ag;
}
function placeLabels() {
  const sc = O.scene, box = $('#os-labels'); if (!sc || !box) return;
  $$('[data-lbl]', box).forEach(el => { const p = sc.project(el.dataset.lbl); if (!p || p.behind) { el.style.display = 'none'; return; } el.style.display = ''; el.style.left = Math.round(p.x) + 'px'; el.style.top = Math.round(p.y) + 'px'; });
}
function feedScene() { const d = O.d, sc = O.scene; if (!sc || !d) return; sc.setAgents(d.agents); sc.setData(d.depts, rankedForScene(), d.totals.estimated); stageLabels(d); placeLabels(); }
function set2d(webgl) { O.webgl = webgl; const m = $('#os-map2d'); if (!m || !O.d) return; m.classList.toggle('os-tiles-compact', !!webgl); m.innerHTML = webgl ? tiles(O.d, true) : '<div class="os-tile core" data-testid="tile-core"><b>Total opportunity</b><span class="v os-num">' + usd(O.d.totals.estimated) + '</span><small>' + O.d.totals.counted + ' opportunities with a formula</small></div>' + tiles(O.d);
  const note = $('#os-stage-note'); if (note) note.textContent = webgl ? 'Drag to look around · click a pod to open it · click the car for the money list' : 'Simplified 2D map (3D is not available in this browser). Everything works the same.'; const st = $('#os-stage'); if (st) st.classList.toggle('flat', !webgl); }
async function mountStage() {
  const st = $('#os-stage'); if (!st || !O.d) return; const d = O.d;
  const force2d = /[?&]2d=1/.test(location.search) || LS.get('dbos.flat', '') === '1';
  const okGL = !force2d && !window.__noGL;
  if (!okGL) { set2d(false); stageLabels(d); $$('.os-agdot,.os-lbl', st).forEach(e => e.style.display = 'none'); st.dataset.mode = '2d'; return; }
  set2d(O.webgl === true); st.dataset.mode = 'loading';
  try {
    const mod = await import('./os3d.js'); if (!mod.webglOK()) throw new Error('no webgl');
    if (!$('#os-stage') || $('#os-stage') !== st || O.scene) return;
    const cv = document.createElement('canvas'); cv.setAttribute('aria-hidden', 'true'); cv.dataset.testid = 'os-canvas'; st.insertBefore(cv, st.firstChild);
    const mobile = innerWidth < 720;
    O.scene = mod.createScene(cv, { mobile, light: O.theme === 'light', reduceMotion: reduced(), onFrame: placeLabels,
      onLost: () => { disposeScene(); O.webgl = false; set2d(false); st.dataset.mode = '2d'; $$('.os-agdot,.os-lbl', st).forEach(e => e.style.display = 'none'); cv.remove(); },
      onPick: p => { if (p.area) openArea(p.area); else if (p.agent) { O.agentSel = p.agent; go('agents'); } else if (p.opp) openOpp(p.opp); else if (p.core) runShow(); } });
    set2d(true); st.dataset.mode = '3d'; feedScene(); if (O.show && O.show.n < O.show.steps.length) O.scene.analyze(true);
  } catch (e) { console.warn('3D unavailable, using 2D map:', e && e.message); disposeScene(); set2d(false); st.dataset.mode = '2d'; $$('.os-agdot,.os-lbl', st).forEach(x => x.style.display = 'none'); const cv = $('#os-stage canvas'); if (cv) cv.remove(); }
}
function updateHomeDynamic() { const d = O.d; if (!d) return; set2d(O.webgl === true); if (O.scene) feedScene(); }
function openArea(a) {
  const dest = a === 'pricing' ? null : a;
  const finish = () => { if (a === 'pricing') { location.hash = '#/pricing'; } else go(dest); };
  if (O.scene && !reduced()) { const st = $('#os-stage'); if (st) st.classList.add('zoom'); let done = false; const fin = () => { if (done) return; done = true; finish(); }; O.scene.focus(a, () => setTimeout(fin, 120)); setTimeout(fin, 900); } else finish();
}

/* ---------------- events ---------------- */
async function costSave(vin) {
  const v = ($('#veh-cost') || {}).value; try { await papi(`${tid()}/costs`, { vin, cost: v }); toast('Cost saved', 'Margin checks now use it. Tagged USER INPUT.'); O.inv = null; await loadInv(true); await load(true); vehSheet(vin); } catch (e) { toast('Not saved', e.message + (e.details ? ': ' + e.details.join('; ') : '')); }
}
function actExtra(act) {
  const g = id => { const e = $('#' + id); return e ? e.value : undefined; }; const x = {};
  if (act === 'assign') { x.owner = g('sh-owner'); x.deadline = g('sh-dl'); x.note = g('sh-note'); }
  else if (act === 'snooze') x.hours = +g('sh-hours');
  else if (act === 'complete') { const u = g('sh-usd'); if (u && u.trim()) x.result_usd = u.trim(); x.note = g('sh-note'); }
  else if (act === 'note') x.note = g('sh-note');
  else if (act === 'reject') x.reason = g('sh-reason');
  else if (act === 'modify') { x.price = g('sh-price'); x.owner = g('sh-owner'); x.deadline = g('sh-dl'); x.note = g('sh-note'); const b = $('#sh-below'); if (b && b.checked) x.confirm_below_cost = true; }
  return x;
}
const PREV = { a: D.onAction, i: D.onInput, c: D.onChange };
D.onAction = (a, el, e) => {
  const ds = el.dataset; if (!a.startsWith('os-')) return PREV.a && PREV.a(a, el, e);
  switch (a) {
    case 'os-go': go(ds.v); break;
    case 'os-reload': O.err = null; load(true); break;
    case 'os-demo': D.selectTenant(D.DEMO_ID); O.err = null; D.render(); break;
    case 'os-theme': O.theme = O.theme === 'light' ? 'dark' : 'light'; LS.set('dbos.theme', O.theme); applyTheme(); paint(true); break;
    case 'os-motion': O.motion = reduced() ? 'full' : 'reduce'; LS.set('dbos.motion', O.motion); applyTheme(); paint(true); break;
    case 'os-show': if (sub() !== 'os') { go('os'); setTimeout(runShow, 400); } else runShow(); break;
    case 'os-show-close': O.show = null; { const s = $('#os-show-slot'); if (s) s.innerHTML = ''; } if (O.scene) O.scene.analyze(false); $$('#show-money').forEach(b => b.disabled = false); break;
    case 'os-area': openArea(ds.area); break;
    case 'os-agent': O.agentSel = ds.id || null; if (sub() === 'agents') paint(true); else go('agents'); break;
    case 'os-open': D.closeModal(); openOpp(ds.id, ds.panel); break;
    case 'os-quick': doAct(ds.id, ds.act); break;
    case 'os-act': doAct(ds.id, ds.act, actExtra(ds.act)); break;
    case 'os-panel': O.panel = ds.panel; renderSheet(); break;
    case 'os-dismiss': { const l = DISMISSED(); l.push(ds.id); LS.set('dbos.dismiss.' + D.T.id, JSON.stringify(l)); paint(true); break; }
    case 'os-check': (async () => { try { const r = await api(`${tid()}/check-rivals`, { body: {} }); toast(r.simulated ? 'Demo prices refreshed (simulated)' : 'Rival check queued', r.note); await load(true); } catch (er) { toast('Rival check not started', er.message); } })(); break;
    case 'os-f': O.f[ds.k] = ds.v; paint(true); break;
    case 'os-more': O.invMax = (O.invMax || 24) + 24; paint(true); break;
    case 'os-veh': vehSheet(ds.vin); break;
    case 'os-cost': costSave(ds.vin); break;
    case 'os-calc-clear': try { localStorage.removeItem(CKEY); } catch { } D.render({ keepScroll: true }); break;
    case 'os-calc-copy': calcCopy(); break;
    case 'os-calc-apply': calcApply(); break;
    case 'os-import': suImport(ds.kind); break;
    case 'os-run': runLever(ds.lever); break;
    case 'os-print': window.print(); break;
    case 'os-su-mode': SU().mode = ds.m; SU().err = ''; paint(true); break;
    case 'os-signout': suSignout(); break;
    case 'os-toggle-t': { const e2 = $('#pace-edit'); if (e2) e2.hidden = !e2.hidden; break; }
    case 'os-gl-toggle': (async () => { try { await ensureCsrf(); O.golive = await api(`${tid()}/golive`, { body: { key: ds.key, done: !!ds.done } }); paint(true); } catch (er) { toast('Not changed', er.message); } })(); break;
  }
};
D.onInput = (k, el, e) => {
  if (k === 'os-calc' || k === 'os-calc-s') return calcInput(el);
  if (k === 'os-csv') return csvInput(el);
  if (k === 'os-sim') { const S = simLoad(el.dataset.lever); S[el.dataset.k] = el.value; try { localStorage.setItem(simKey(el.dataset.lever), JSON.stringify(S)); } catch { } const L = LEVERS.find(x => x.id === el.dataset.lever); const t = $('#sim-res-' + L.id); if (t) t.innerHTML = simOut(L); return; }
  if (k === 'os-fq') { O.f.q = el.value; return paint(true); }
  if (k === 'os-iq') { O.f.iq = el.value; return paint(true); }
  return PREV.i && PREV.i(k, el, e);
};
D.onChange = (k, el, e) => {
  switch (k) {
    case 'os-store': D.closeModal(); if (el.value === '__new') { location.hash = '#/os/setup'; return; } D.selectTenant(el.value); O.err = null; D.render(); return;
    case 'os-role': O.role = el.value; LS.set('dbos.role', O.role); O.hist = null; load(true); return;
    case 'os-hours': (async () => { try { await api(`${tid()}/refresh-hours`, { body: { hours: +el.value } }); toast('Cadence updated', `Rival prices will be refreshed about every ${el.value} hours.`); await load(true); } catch (er) { toast('Not changed', er.message); await load(true); } })(); return;
    case 'os-file': return fileRead(el);
    case 'os-fdept': O.f.dept = el.value; return paint(true);
    case 'os-fagent': O.f.agent = el.value; return paint(true);
    case 'os-fcls': O.f.cls = el.value; return paint(true);
    case 'os-fsort': O.f.sort = el.value; return paint(true);
    case 'os-calc': case 'os-calc-s': return calcInput(el);
  }
  return PREV.c && PREV.c(k, el, e);
};
document.addEventListener('submit', e => { const t = e.target; const f = t.closest('#pilot-form'); if (f) { e.preventDefault(); e.stopImmediatePropagation(); pilotSubmit(f); return; }
  if (t.id === 'su-form') { e.preventDefault(); e.stopImmediatePropagation(); suCreate(t); } else if (t.id === 'su-login') { e.preventDefault(); e.stopImmediatePropagation(); suLogin(t); }
  else if (t.id === 'su-t-form') { e.preventDefault(); e.stopImmediatePropagation(); targetsSave(t, 'su-t'); } else if (t.id === 'pc-t-form') { e.preventDefault(); e.stopImmediatePropagation(); targetsSave(t, 'pc-t'); } }, true);
D.osTick = () => { if (D.route()[0] !== 'os') return false; if (!O.d && !O.err) { load(); return true; } if (O.d && Date.now() - O.at > 90000 && !document.hidden && !$('#scrim')) load(true); return true; };
window.addEventListener('resize', () => { if (O.scene) { O.scene.resize(); placeLabels(); } });
})();
