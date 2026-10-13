/* Dealer Bot · Pricing intelligence (competitor pricing, opportunities, recommendations, approval-queue drafts, value log).
   Loaded after views2.js. Replaces the Pricing view for live tenants when /api/pricing is reachable; otherwise falls back to the
   original view. Real data only: every number is an advertised price read from a public dealer site (source + capture time shown)
   or a value the dealer typed. Nothing is ever sent from here. */
(() => {
'use strict';
const D = window.DBX; if (!D || !D.pricingView) return;
const { $, $$, esc, money } = D;
const OLD = D.pricingView, OLD_AFTER = D.afterRender, OLD_ACT = D.onAction, OLD_IN = D.onInput, OLD_CH = D.onChange;
const API = new URL('../api/pricing/', location.href).href;
const TZ = { timeZone: 'America/Chicago' };
const fmtCT = iso => { if (!iso) return 'unknown'; const d = new Date(iso); if (isNaN(d)) return String(iso);
  return d.toLocaleString('en-US', { ...TZ, month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' CT'; };
const fmtDay = iso => { if (!iso) return '–'; const d = new Date(iso); return isNaN(d) ? String(iso) : d.toLocaleDateString('en-US', { ...TZ, month: 'short', day: 'numeric', year: 'numeric' }); };
const ageTxt = h => h == null ? 'never' : h < 1 ? Math.round(h * 60) + ' min ago' : h < 48 ? h.toFixed(1) + ' h ago' : Math.round(h / 24) + ' d ago';
const m2 = n => n == null ? '–' : money(n);
const signed = n => n == null ? '–' : (n > 0 ? '+' : n < 0 ? '−' : '') + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');

const P = { status: 'idle', tid: null, data: null, brief: null, sync: null, events: null, actions: null, value: null, audit: null, err: null, loaded: 0,
  tab: 'briefing', q: '', cond: 'all', pos: 'all', act: 'all', conf: 'all', cost: 'all', sort: 'rank', dir: 1, page: 0, per: 40, busy: false, detailVin: null, mobile: false };
D.P2 = P;
const ACT_LABEL = { match: 'Match', split: 'Split the difference', hold: 'Hold', raise: 'Raise', review: 'Review first', none: 'No comparison' };
const POS_LABEL = { higher: 'You’re higher', lower: 'You’re lower', at_market: 'At market', no_comp: 'No match found', no_price: 'No price posted' };
const CONF_LABEL = { high: 'High', medium: 'Medium', low: 'Low' };
const role = () => D.meta && D.meta.role === 'manager' ? 'manager' : 'sales';

async function api(path, opts = {}) {
  const c = new AbortController(); const t = setTimeout(() => c.abort(), opts.ms || 20000);
  try {
    const r = await fetch(API + path, { method: opts.body ? 'POST' : 'GET', signal: c.signal, credentials: 'same-origin',
      headers: { Accept: 'application/json', 'X-DB-Role': role(), ...(opts.body ? { 'Content-Type': 'application/json' } : {}) }, body: opts.body ? JSON.stringify(opts.body) : undefined });
    const ct = r.headers.get('content-type') || ''; if (!ct.includes('json')) throw new Error('not available');
    const j = await r.json(); if (!r.ok) { const e = new Error(j.error || r.status); e.details = j.details; e.status = r.status; throw e; } return j;
  } finally { clearTimeout(t); }
}
const rerender = () => { if (D.route()[0] === 'pricing' && !$('#scrim')) D.render({ keepScroll: true, keepFocus: true }); };
async function load(force) {
  const T = D.T; if (!T) return;
  if (P.tid !== T.id) Object.assign(P, { tid: T.id, status: 'idle', data: null, brief: null, sync: null, events: null, actions: null, value: null, audit: null, page: 0, detailVin: null });
  if (P.status === 'loading' || (P.status !== 'idle' && !force)) return;
  P.status = 'loading'; P.err = null; const id = encodeURIComponent(T.id);
  try {
    const [a, b] = await Promise.all([api(`${id}/analysis`), api(`${id}/briefing`)]);
    P.data = a; P.brief = b; P.status = 'ok'; P.loaded = Date.now();
    api(`${id}/actions`).then(x => { P.actions = x.actions; rerender(); }).catch(() => {});
  } catch (e) { P.status = e.message === 'not available' || e.name === 'AbortError' || e.status === 404 || e.status === 401 ? 'unavailable' : 'error'; P.err = e; }
  rerender();
}
async function loadTab(tab) {
  const id = encodeURIComponent(D.T.id);
  try {
    if (tab === 'approvals') { const [x, au] = await Promise.all([api(`${id}/actions`), api(`${id}/audit`)]); P.actions = x.actions; P.audit = au.audit; }
    if (tab === 'value') P.value = await api(`${id}/value`);
    if (tab === 'sync') { const [s, e] = await Promise.all([api(`${id}/sync`), api(`${id}/events?days=7`)]); P.sync = s; P.events = e; }
    if (tab === 'settings') P.settingsDoc = await api(`${id}/settings`);
  } catch (e) { toast('Could not load', e.message); }
  rerender();
}
const toast = (t, s, h) => D.toast(t, s, h);
async function refreshAll() { const id = encodeURIComponent(D.T.id);
  const [a, b, x] = await Promise.all([api(`${id}/analysis`), api(`${id}/briefing`), api(`${id}/actions`)]); P.data = a; P.brief = b; P.actions = x.actions; P.loaded = Date.now(); }

/* ---------------- view ---------------- */
D.pricingView = () => { if (!D.T) return OLD(); if (P.tid !== D.T.id) { P.status = 'idle'; P.tid = D.T.id; }
  if (P.status === 'unavailable') return OLD();
  if (P.status !== 'ok') return P.status === 'error' ? `<div class="p2-empty" data-testid="live-error">Price data isn’t available right now (${esc(P.err && P.err.message || 'error')}).<br><button class="btn sm" style="margin-top:12px" data-a="p2-reload">Try again</button></div>`
      : '<div class="p2 p2-load" data-testid="p2-loading">Loading real public prices and running the comparison…</div>';
  const d = P.data; const tabs = [['briefing', 'Daily briefing'], ['opps', 'Opportunities', d.summary.units], ['approvals', 'Approvals', (P.actions || []).filter(a => a.status === 'pending').length], ['value', 'Value log'], ['settings', 'Costs & rules'], ['sync', 'Sync & alerts']];
  return `<div class="p2" data-testid="p2-root">${head(d)}${kpis(d)}
    <div class="p2-tabs" role="tablist">${tabs.map(([k, l, n]) => `<button class="p2-tab ${P.tab === k ? 'on' : ''}" role="tab" data-a="p2-tab" data-t="${k}" data-testid="p2-tab-${k}">${l}${n ? `<span class="n">${n}</span>` : ''}</button>`).join('')}</div>
    ${P.tab === 'briefing' ? briefing() : P.tab === 'opps' ? opps() : P.tab === 'approvals' ? approvals() : P.tab === 'value' ? valueTab() : P.tab === 'settings' ? settingsTab() : syncTab()}</div>`; };
D.afterRender = cur => { if (OLD_AFTER) OLD_AFTER(cur); if (cur === 'pricing' && D.T) { if (P.status === 'idle') load(); else if (P.status === 'ok' && Date.now() - P.loaded > 5 * 60 * 1000) load(true); } };

function head(d) { const fr = d.stores;
  return `<div class="p2-head"><div class="grow"><div class="p2-title" data-testid="p2-title">Competitor pricing · ${esc(d.tenant.name)}</div>
    <div class="p2-note" style="margin-top:4px">Real advertised prices read from each dealer’s public website. Nothing on this page sends anything to anyone; every draft waits in the approval queue.</div>
    <div class="p2-fresh" data-testid="p2-fresh">${fr.map(s => `<span class="p2-fchip ${s.state}" title="${esc(s.status || '')}"><i></i>${esc(s.name)} · read ${esc(fmtCT(s.captured_at))} (${esc(ageTxt(s.age_hours))})${s.stale_flag ? ' · showing last good data' : ''}</span>`).join('')}</div></div>
    <div class="row wrap" style="gap:8px"><button class="btn ghost sm" data-a="p2-reload" data-testid="p2-reload">Refresh view</button><button class="btn ghost sm" data-a="p2-export" data-testid="p2-export">Export CSV</button></div></div>
    ${d.summary.freshness.state !== 'fresh' ? `<div class="p2-banner warn" data-testid="p2-stale">Prices may be stale: ${esc(d.summary.freshness.worst_store)} data is ${esc(d.summary.freshness.state.replace('_', ' '))}. ${esc((d.summary.freshness.problems || []).join(' · '))}</div>` : ''}`; }
function kpis(d) { const s = d.summary, n = s.by_condition.new, u = s.by_condition.used, mg = s.margin; const rows = d.rows;
  const higher = n.higher + u.higher, lower = n.lower + u.lower;
  return `<div class="p2-kpis" data-testid="p2-kpis"><div class="card p2-kpi"><div class="k">Units compared</div><div class="v">${n.compared + u.compared}<span class="dim" style="font-size:15px;font-weight:500"> of ${s.units}</span></div><div class="s">${n.compared} new · ${u.compared} used (looser match)</div></div>
    <div class="card p2-kpi"><div class="k">You’re higher (at risk)</div><div class="v p2-up">${higher}</div><div class="s">${m2(s.at_risk_dollars_total)} total gap vs cheapest match</div></div>
    <div class="card p2-kpi"><div class="k">You’re lower (room)</div><div class="v p2-down">${lower}</div><div class="s">${m2(s.room_dollars_total)} total gap</div></div>
    <div class="card p2-kpi"><div class="k">Margin at stake</div>${mg.units_with_cost ? `<div class="v">${m2(mg.gross_at_stake_total)}</div><div class="s">gross on at-risk units with a cost (${mg.units_with_entered_cost} entered)</div>` : `<div class="v dim" style="font-size:20px;margin-top:10px">Add costs</div><div class="s">No cost entered, so no margin is shown</div>`}</div></div>`; }

/* ---------------- briefing ---------------- */
function briefing() { const b = P.brief; const dd = P.data;
  const items = b.top_actions.map((t, i) => `<div class="p2-item" data-testid="p2-brief-item"><span class="rk">${i + 1}</span><div><div class="t">${esc(t.title)}</div><div class="d">${esc(t.detail)}</div><div class="d">${t.confidence ? 'Confidence: ' + esc(CONF_LABEL[t.confidence]) + ' · ' : ''}${t.cond === 'used' ? 'Used: looser match' : 'New'}</div></div>
    <div class="row" style="gap:6px"><button class="btn ghost sm" data-a="p2-open" data-vin="${esc(t.vin)}">Review</button><button class="btn sm" data-a="p2-draft" data-vin="${esc(t.vin)}" data-testid="p2-brief-draft" ${role() === 'manager' || true ? '' : 'disabled'}>Draft</button></div></div>`).join('');
  const trig = b.triggers.map(t => `<div class="p2-item ${t.done ? 'done' : ''}" data-testid="p2-trigger"><span class="p2-pill ${t.kind === 'competitor_drop' ? 'match' : 'raise'}">${t.kind === 'competitor_drop' ? 'Competitor drop' : 'Your change'}</span><div><div class="d" style="color:#e5e5ea">${esc(t.text)}</div><div class="d">Source: ${esc(t.source)}</div></div>
    <div>${t.done ? '<span class="p2-note">Handled</span>' : `<button class="btn sm" data-a="p2-trig" data-vin="${esc(t.vin)}" data-id="${esc(t.id)}" data-kind="${esc(t.kind)}" data-testid="p2-trigger-draft">${t.kind === 'competitor_drop' ? 'Draft follow-up' : 'Draft alert to leads'}</button>`}</div></div>`).join('');
  return `<div class="p2-banner" data-testid="p2-brief-note">${esc(b.source_note)} As of ${esc(fmtCT(b.as_of))}. Ranked by confidence, then dollars of gap; there are no forecasts or estimated lift.</div>
    ${b.problems.length ? `<div class="p2-banner warn">${b.problems.map(esc).join('<br>')}</div>` : ''}${b.needs_input.length ? `<div class="p2-banner warn" data-testid="p2-needs-input">${esc(b.needs_input[0])} <a href="#" data-a="p2-tab" data-t="settings" style="text-decoration:underline">Add costs</a></div>` : ''}
    <div class="p2-brief"><section><h3 class="p2-h3">Top actions today</h3><div class="p2-list" data-testid="p2-brief-list">${items || '<div class="p2-empty">Nothing needs action from the latest read.</div>'}</div></section>
    <section><h3 class="p2-h3">Price-change triggers · last 72 h <span class="p2-note">(${b.trigger_count_open} open)</span></h3><div class="p2-list" data-testid="p2-triggers">${trig || '<div class="p2-empty" style="border:0">No competitor drops or own-price changes above the alert threshold in the last 72 hours of syncs.</div>'}</div>
    <p class="p2-note" style="margin-top:8px">Moves under max($${dd.settings.event_min_abs}, ${dd.settings.event_min_pct}%) are treated as fee/stack noise and don’t trigger anything. Change it in Costs &amp; rules.</p></section></div>`; }

/* ---------------- opportunities table ---------------- */
const SORTS = { rank: r => r.rank, name: r => r.name.toLowerCase(), price: r => r.price ?? -1, cheapest: r => r.cheapest ? r.cheapest.price : 1e12, gap: r => r.gap == null ? 1e12 : r.gap, absgap: r => r.opp ? -r.opp.dollars : 0,
  rec: r => ['match', 'split', 'review', 'raise', 'hold', 'none'].indexOf(r.rec.action), conf: r => ({ high: 0, medium: 1, low: 2 })[r.confidence] ?? 3, days: r => r.days ?? -1, margin: r => r.cost.gross_now ?? -1e12 };
function filtered() { const d = P.data; const q = P.q.trim().toLowerCase();
  let rows = d.rows.filter(r => (P.cond === 'all' || r.cond === P.cond) && (P.pos === 'all' || r.position === P.pos) && (P.act === 'all' || r.rec.action === P.act) && (P.conf === 'all' || r.confidence === P.conf)
    && (P.cost === 'all' || (P.cost === 'has' ? r.cost.eff_cost != null : r.cost.eff_cost == null)) && (!q || `${r.name} ${r.stock} ${r.vin} ${r.color || ''} ${r.model}`.toLowerCase().includes(q)));
  const f = SORTS[P.sort] || SORTS.rank; rows = rows.slice().sort((a, b) => { const x = f(a), y = f(b); return (x < y ? -1 : x > y ? 1 : a.rank - b.rank) * P.dir; }); return rows; }
const th = (k, l, cls = '') => `<th class="${cls}" data-a="p2-sort" data-k="${k}" data-testid="p2-th-${k}" aria-sort="${P.sort === k ? (P.dir > 0 ? 'ascending' : 'descending') : 'none'}">${l}${P.sort === k ? `<span class="ar">${P.dir > 0 ? '▲' : '▼'}</span>` : ''}</th>`;
const thumb = (u, cls = 'p2-th') => u.photo ? `<img class="${cls}" loading="lazy" referrerpolicy="no-referrer" alt="" src="${esc(u.photo)}" onerror="this.style.visibility='hidden'">` : `<span class="${cls}"></span>`;
function gapCell(r) { if (r.gap == null) return `<span class="dim">–</span>`; const g = r.gap;
  return g < 0 && r.position === 'higher' ? `<b class="p2-up p2-num">${m2(-g)} higher</b>` : g > 0 && r.position === 'lower' ? `<b class="p2-down p2-num">${m2(g)} lower</b>` : `<span class="p2-num">${Math.abs(g) < 1 ? 'Same' : m2(Math.abs(g)) + (g < 0 ? ' higher' : ' lower')}</span>`; }
const recPill = r => `<span class="p2-pill ${r.rec.action}">${ACT_LABEL[r.rec.action]}${r.rec.target ? ' · ' + m2(r.rec.target) : ''}</span>`;
const confPill = r => r.confidence ? `<span class="p2-pill ${r.confidence === 'high' ? 'hi' : r.confidence === 'medium' ? 'md' : 'lo'}" title="${esc(r.match_type || '')}">${CONF_LABEL[r.confidence]}</span>` : '';
function opps() { const rows = filtered(); const pages = Math.max(1, Math.ceil(rows.length / P.per)); if (P.page >= pages) P.page = pages - 1; const view = rows.slice(P.page * P.per, (P.page + 1) * P.per);
  const sel = (k, opts) => `<select class="inp" data-in="p2-f" data-k="${k}" aria-label="${k}" data-testid="p2-f-${k}">${opts.map(([v, l]) => `<option value="${v}" ${P[k] === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
  return `<div class="p2-filters"><input class="inp search" type="search" placeholder="Search model, stock #, VIN, color" value="${esc(P.q)}" data-in="p2-q" aria-label="Search" data-testid="p2-search">
    ${sel('cond', [['all', 'New + used'], ['new', 'New'], ['used', 'Used / CPO']])}${sel('pos', [['all', 'Any position'], ['higher', 'You’re higher'], ['lower', 'You’re lower'], ['at_market', 'At market'], ['no_comp', 'No match'], ['no_price', 'No price']])}
    ${sel('act', [['all', 'Any action'], ['match', 'Match'], ['split', 'Split'], ['raise', 'Raise'], ['hold', 'Hold'], ['review', 'Review first']])}${sel('conf', [['all', 'Any confidence'], ['high', 'High'], ['medium', 'Medium'], ['low', 'Low']])}${sel('cost', [['all', 'Any cost status'], ['has', 'Has cost'], ['none', 'No cost']])}</div>
  <p class="p2-note" style="margin:0 0 10px"><b>Gap</b> = competitor advertised price − yours, vs the cheapest matching competitor unit. <b>New</b>: same year/make/model/trim; “High” = same MSRP (like-for-like). <b>Used</b>: looser match on year/make/model/trim + mileage band. Rebates that are conditional (military, first responder…) are excluded; call-for-price units are excluded. ${rows.length} of ${P.data.rows.length} units shown.</p>
  <div class="card tscroll"><table class="p2-tbl wide" data-testid="p2-table"><thead><tr>${th('rank', '#')}${th('name', 'Unit')}${th('price', 'Your price')}${th('cheapest', 'Cheapest match')}${th('absgap', 'Gap')}${th('conf', 'Match')}${th('rec', 'Recommendation')}${th('margin', 'Gross now')}${th('days', 'Days')}</tr></thead><tbody>
  ${view.map(r => `<tr class="r" data-a="p2-open" data-vin="${esc(r.vin)}" data-testid="p2-row"><td class="p2-num dim">${r.rank}</td><td><div class="p2-unit">${thumb(r)}<div><b>${esc(r.name)}</b><div class="p2-sub">${r.cond === 'used' ? (r.miles || 0).toLocaleString() + ' mi · ' : ''}${esc(r.stock || r.vin.slice(-8))} · ${esc(r.color || '')}${r.certified ? ' · CPO' : ''}</div></div></div></td>
    <td class="p2-num"><b>${m2(r.price)}</b>${r.flags.some(f => f.code === 'own_above_msrp') ? '<div class="p2-sub p2-up">above MSRP</div>' : ''}</td>
    <td class="p2-num">${r.cheapest ? `${m2(r.cheapest.price)}<div class="p2-sub">${esc(r.cheapest.name)}</div>` : `<span class="dim">${esc(POS_LABEL[r.position])}</span>`}</td><td>${gapCell(r)}</td><td>${confPill(r)}${r.cond === 'used' && r.confidence ? '<div class="p2-sub">looser</div>' : ''}</td>
    <td>${recPill(r)}${r.leads && r.leads.open ? `<div class="p2-sub">${r.leads.open} open lead${r.leads.open > 1 ? 's' : ''}</div>` : ''}</td><td class="p2-num">${r.cost.gross_now != null ? m2(r.cost.gross_now) + (r.cost.source === 'assumed' ? '<div class="p2-sub">assumed</div>' : '') : '<span class="dim">–</span>'}</td><td class="p2-num dim">${r.days ?? '–'}</td></tr>`).join('') || `<tr><td colspan="9"><div class="p2-empty" style="border:0">No units match these filters.</div></td></tr>`}</tbody></table>
  <div class="p2-cards">${view.map(r => `<div class="p2-card" data-a="p2-open" data-vin="${esc(r.vin)}" data-testid="p2-card">${thumb(r)}<div><b style="font-size:14px">${esc(r.name)}</b><div class="p2-sub">${m2(r.price)} · ${r.cheapest ? esc(r.cheapest.name) + ' ' + m2(r.cheapest.price) : esc(POS_LABEL[r.position])}</div><div style="margin-top:4px">${recPill(r)}</div></div><div style="text-align:right">${gapCell(r)}<div style="margin-top:4px">${confPill(r)}</div></div></div>`).join('')}</div></div>
  <div class="p2-pager"><span class="p2-note">Page ${P.page + 1} of ${pages}</span><span class="row" style="gap:8px"><button class="btn ghost sm" data-a="p2-page" data-d="-1" ${P.page ? '' : 'disabled'}>Previous</button><button class="btn ghost sm" data-a="p2-page" data-d="1" ${P.page + 1 < pages ? '' : 'disabled'}>Next</button></span></div>`; }

/* ---------------- detail ---------------- */
function spark(h) { if (!h || h.length < 2) return '<div class="p2-note">Only one price captured so far; no history yet.</div>'; const v = h.map(x => x.price), lo = Math.min(...v), hi = Math.max(...v), r = hi - lo || 1;
  const pts = h.map((x, i) => `${(i / (h.length - 1) * 296 + 2).toFixed(1)},${(58 - (x.price - lo) / r * 50).toFixed(1)}`).join(' ');
  return `<svg class="p2-spark" viewBox="0 0 300 64" preserveAspectRatio="none" role="img" aria-label="Price history"><polyline points="${pts}" fill="none" stroke="#9cc3ff" stroke-width="2"/></svg><div class="p2-note">${h.length} captures: ${m2(h[0].price)} (${esc(fmtCT(h[0].at))}) → ${m2(h[h.length - 1].price)}</div>`; }
function openDetail(vin) { const r = P.data.rows.find(x => x.vin === vin); if (!r) return; P.detailVin = vin; const mgr = role() === 'manager';
  const c = r.cost; const rec = r.rec;
  const comps = r.comps.map(k => k.state === 'compared' ? `<div class="p2-comp" data-testid="p2-comp">${thumb(k.ref, 'p2-th')}<div><div class="row wrap" style="gap:8px"><b>${esc(k.name)}</b>${confPill({ confidence: k.confidence, match_type: k.match_type })}<span class="p2-pill">${k.match_type === 'exact' ? 'Like-for-like' : k.match_type === 'equipment-adjusted' ? 'MSRP differs' : 'Looser (used)'}</span></div>
      <div style="margin:4px 0"><b class="p2-num">${m2(k.ref.price)}</b> <span class="p2-note">${esc(k.ref.name)}${k.ref.miles != null && r.cond === 'used' ? ' · ' + k.ref.miles.toLocaleString() + ' mi' : ''}${k.ref.msrp ? ' · MSRP ' + m2(k.ref.msrp) : ''}</span> · gap ${signed(k.gap_used)} (${k.gap_used < 0 ? 'they’re cheaper' : k.gap_used > 0 ? 'you’re cheaper' : 'equal'})</div>
      ${k.lowest ? `<div class="p2-note">Cheapest of ${k.n_priced} matching units there: ${m2(k.lowest.price)}</div>` : ''}<div class="p2-note">Read ${esc(fmtCT(k.captured_at))} · ${k.ref.url ? `<a href="${esc(k.ref.url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:underline">source listing</a>` : ''} · rebates in price ${m2(k.ref.rebates)}${k.ref.conditional ? ` · conditional offers excluded ${m2(k.ref.conditional)}` : ''}</div>
      ${k.flags.map(f => `<div class="p2-flag">${esc(f.text)}</div>`).join('')}</div></div>` : `<div class="p2-comp"><span class="p2-th"></span><div><b>${esc(k.name)}</b><div class="p2-note">${({ no_match: 'No unit with the same year/make/model/trim' + (r.cond === 'used' ? ' and mileage band' : '') + ' in the latest read.', comp_no_price: 'Matching unit has no published price ("Call for price"); excluded.', own_no_price: 'You have no published price.', no_miles: 'Mileage not published.', no_key: 'Trim not published.' })[k.state] || k.state}</div>${(k.flags || []).map(f => `<div class="p2-flag">${esc(f.text)}</div>`).join('')}</div></div>`).join('');
  const why = rec.reasoning.map(x => `<li>${esc(x)}</li>`).join('');
  const marg = rec.margin ? `<dl class="p2-kv"><dt>Cost basis</dt><dd>${esc(rec.margin.basis)}</dd><dt>Effective cost</dt><dd>${m2(rec.margin.eff_cost)}</dd><dt>Gross now</dt><dd>${m2(rec.margin.gross_now)}</dd>${rec.margin.gross_after != null ? `<dt>Gross after suggestion</dt><dd>${m2(rec.margin.gross_after)}</dd>` : ''}</dl><div class="p2-note">Excludes taxes, add-ons, F&amp;I. ${rec.margin.assumed.length ? 'Uses your assumption for: ' + esc(rec.margin.assumed.join(', ')) + '.' : ''}</div>` : '<div class="p2-note">No cost entered for this unit, so no margin is shown. Only the price gap is known.</div>';
  const canAct = rec.target && rec.action !== 'hold'; const lc = r.leads || { open: 0, past: 0 };
  const body = `<div class="p2-detail" data-testid="p2-detail"><div>${r.photo ? `<img class="p2-photo" referrerpolicy="no-referrer" alt="${esc(r.name)}" src="${esc(r.photo)}" onerror="this.style.visibility='hidden'">` : '<div class="p2-photo"></div>'}
    <dl class="p2-kv"><dt>Your advertised price</dt><dd><b>${m2(r.price)}</b> (${r.basis === 'with_fees' ? 'with-fees stack' : 'headline price'})</dd>${r.msrp ? `<dt>MSRP</dt><dd>${m2(r.msrp)}</dd>` : ''}<dt>Rebates included</dt><dd>${m2(r.rebates)}${r.rebate_names.length ? ' (' + esc(r.rebate_names.join(', ')) + ')' : ''}</dd>${r.conditional ? `<dt>Conditional offers (excluded)</dt><dd>${m2(r.conditional)}</dd>` : ''}
      <dt>Stock / VIN</dt><dd>${esc(r.stock || '–')} · ${esc(r.vin)}</dd><dt>Listed since</dt><dd>${r.inv_date ? esc(fmtDay(r.inv_date + 'T12:00:00')) + (r.days != null ? ` (${r.days} d)` : '') : '–'}</dd>${r.status ? `<dt>Status on site</dt><dd>${esc(r.status)}</dd>` : ''}<dt>Price read</dt><dd>${esc(fmtCT(r.captured_at))}</dd></dl>
    <div class="p2-box"><h4>Your price history (captured by syncs)</h4>${spark(r.history)}</div>
    ${r.flags.length ? `<div class="p2-box"><h4>Flags</h4>${r.flags.map(f => `<div class="p2-flag">${esc(f.text)}</div>`).join('')}</div>` : ''}
    <div class="p2-box"><h4>Your cost / floor (optional)</h4><div class="p2-form"><div><label>Unit cost $</label><input class="inp" type="number" min="0" id="p2c-cost" value="${c.cost ?? ''}" placeholder="not entered" data-testid="p2-cost"></div><div><label>Holdback $</label><input class="inp" type="number" min="0" id="p2c-hb" value="${c.holdback ?? ''}" placeholder="none"></div><div><label>Floor price $</label><input class="inp" type="number" min="0" id="p2c-floor" value="${c.floor ?? ''}" placeholder="none" data-testid="p2-floor"></div></div>
      <div class="p2-actions"><button class="btn sm" data-a="p2-cost-save" data-vin="${esc(r.vin)}" ${mgr ? '' : 'disabled title="Manager only"'} data-testid="p2-cost-save">Save cost</button>${c.cost != null || c.floor != null ? `<button class="btn ghost sm" data-a="p2-cost-clear" data-vin="${esc(r.vin)}" ${mgr ? '' : 'disabled'}>Clear</button>` : ''}</div><div class="p2-note" style="margin-top:6px">Stays in your workspace. Margin is only computed from what you enter.</div></div></div>
    <div><div class="p2-box"><h4>Recommendation</h4><div class="row wrap" style="gap:8px;margin-bottom:8px">${recPill(r)}${rec.change ? `<span class="p2-note">change ${signed(rec.change)}</span>` : ''}</div><ul class="p2-why" data-testid="p2-why">${why}</ul>${rec.guardrails.map(g => `<div class="p2-guard">Guardrail: ${esc(g)}</div>`).join('')}${marg}</div>
    <div class="p2-box"><h4>Competitor comparison</h4>${comps}</div>
    <div class="p2-box"><h4>Drafts → approval queue</h4><div class="p2-note" style="margin-bottom:8px">Open leads on this unit: <b>${lc.open}</b> · past leads on this model: <b>${lc.past}</b>. Nothing sends; drafts wait for a manager’s approval.</div>
      <div class="p2-actions" style="margin-top:0"><button class="btn sm" data-a="p2-create" data-vin="${esc(r.vin)}" data-kinds="reprice" ${canAct ? '' : 'disabled'} data-testid="p2-draft-reprice">Repricing suggestion</button><button class="btn sm" data-a="p2-create" data-vin="${esc(r.vin)}" data-kinds="lead_match" ${canAct && lc.open && rec.action !== 'raise' ? '' : 'disabled'} data-testid="p2-draft-match">Price-match reply to open leads</button><button class="btn sm" data-a="p2-create" data-vin="${esc(r.vin)}" data-kinds="lead_followup" ${canAct && lc.past && rec.action !== 'raise' ? '' : 'disabled'} data-testid="p2-draft-follow">Follow-up to past leads</button></div>
      ${!canAct ? `<div class="p2-note" style="margin-top:8px">No repricing suggestion for this unit (${esc(ACT_LABEL[rec.action].toLowerCase())}).</div>` : ''}${canAct && !lc.open && !lc.past ? `<div class="p2-note" style="margin-top:8px">No leads recorded for this unit or model. ${D.P2.data.mode === 'sandbox' ? 'In this demo workspace you can add fictional example leads from the Approvals tab.' : 'Leads from your lead intake appear here automatically.'}</div>` : ''}</div></div></div>`;
  D.modal(r.name, body, '<button class="btn ghost" data-a="close-modal">Close</button>' + (r.url ? `<a class="btn ghost" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Open your listing</a>` : ''));
  const sc = $('#scrim'); if (sc) sc.classList.add('p2-modal'); }

/* ---------------- approvals ---------------- */
const KIND = { reprice: 'Repricing suggestion (internal)', lead_match: 'Price update to open lead', lead_followup: 'Follow-up to past lead' };
function approvals() { const A = P.actions; if (!A) { loadTab('approvals'); return '<div class="p2-load">Loading…</div>'; } const mgr = role() === 'manager';
  const pend = A.filter(a => a.status === 'pending'), done = A.filter(a => a.status !== 'pending' && a.status !== 'superseded').slice(0, 10);
  const card = a => `<div class="p2-q" data-testid="p2-action" data-id="${a.id}" data-kind="${a.kind}"><div class="row wrap" style="gap:8px;margin-bottom:8px"><span class="p2-pill ${a.kind === 'reprice' ? 'split' : 'raise'}">${KIND[a.kind]}</span><span class="grow"></span><span class="p2-note">${esc(fmtCT(a.created_at))}</span></div>
    <b>${esc(a.title)}</b>${a.to ? `<div class="p2-note">To ${esc(a.to.name)} · ${esc(a.to.email || 'no email')} · ${esc(a.to.origin)}</div>` : ''}${a.subject != null ? `<div style="font-weight:600;margin-top:8px">${esc(a.subject)}</div>` : ''}
    ${a.status === 'pending' ? `<textarea class="inp" style="margin-top:8px" data-in="p2-body" data-id="${a.id}" aria-label="Draft text">${esc(a.body)}</textarea>` : `<div class="mail-text" style="margin-top:8px">${esc(a.body)}</div>`}
    ${a.evidence ? `<div class="p2-note" style="margin-top:8px">Evidence: ${esc(a.evidence.competitor)} ${m2(a.evidence.competitor_price)} (${esc(a.evidence.competitor_unit)}), read ${esc(fmtCT(a.evidence.captured_at))}. Confidence ${esc(CONF_LABEL[a.evidence.confidence])}.</div>` : ''}${a.hold_until_repriced ? '<div class="p2-note" style="margin-top:6px">Held until the repricing suggestion is approved and the price is changed on your site.</div>' : ''}
    <div class="p2-actions">${a.status === 'pending' ? `<button class="btn sm" data-a="p2-approve" data-id="${a.id}" ${mgr ? '' : 'disabled title="Manager approval required"'} data-testid="p2-approve">${a.kind === 'reprice' ? 'Approve price change' : 'Approve draft'}</button><button class="btn ghost sm" data-a="p2-save-edit" data-id="${a.id}">Save edit</button><button class="btn danger sm" data-a="p2-reject" data-id="${a.id}" ${mgr ? '' : 'disabled'} data-testid="p2-reject">Reject</button>` : `<span class="p2-pill ${a.status === 'approved' ? 'hi' : 'lo'}">${a.status === 'approved' ? 'Approved' : 'Rejected'}</span><span class="p2-note">${a.handoff ? esc(a.handoff.note) : a.kind === 'reprice' ? 'Logged in the Value log. Change the price on your own site/DMS; Dealer Bot does not edit your website.' : ''}</span>`}
    <button class="btn ghost sm" data-a="p2-open" data-vin="${esc(a.vin)}">Unit</button></div></div>`;
  const au = (P.audit || []).slice(0, 25).map(x => `<div class="p2-flag" style="border-top:1px solid var(--hair)"><b>${esc(x.action)}</b> · ${esc(x.actor || '')} · ${esc(fmtCT(x.at))} <span class="p2-note">${esc(Object.entries(x.detail || {}).map(([k, v]) => k + ': ' + (typeof v === 'object' ? JSON.stringify(v) : v)).join(' · ').slice(0, 140))}</span></div>`).join('');
  return `<div class="p2-banner" data-testid="p2-queue-note">Approval queue for pricing. Approving records your decision and keeps the message inside Dealer Bot. <b>Nothing here is sent to anyone</b>, and price changes are not applied to your website automatically. Customer drafts also go through the main approvals queue rules (send window, consent, unsubscribe) if you connect a sending provider.</div>
  ${D.P2.data.mode === 'sandbox' ? `<div class="row wrap" style="margin-bottom:12px;gap:8px"><button class="btn ghost sm" data-a="p2-examples" data-testid="p2-examples">Add fictional example leads (demo only)</button><span class="p2-note">Adds 9 example.com leads attached to real units so you can try lead drafts.</span></div>` : ''}
  <h3 class="p2-h3">Waiting for approval <span class="p2-note">(${pend.length})</span></h3>${pend.map(card).join('') || '<div class="p2-empty" data-testid="p2-queue-empty">Nothing waiting. Open a unit in Opportunities and choose a draft.</div>'}
  ${done.length ? `<h3 class="p2-h3" style="margin-top:22px">Recently decided</h3>${done.map(card).join('')}` : ''}<h3 class="p2-h3" style="margin-top:22px">Audit trail</h3><div class="p2-box" data-testid="p2-audit">${au || '<div class="p2-note">No activity yet.</div>'}</div>`; }

/* ---------------- value ---------------- */
function valueTab() { const V = P.value; if (!V) { loadTab('value'); return '<div class="p2-load">Loading…</div>'; } const mgr = role() === 'manager';
  return `<div class="p2-banner" data-testid="p2-value-note">${esc(V.empty_note)}</div>
  ${V.entries.length ? `<div class="p2-kpis" style="grid-template-columns:repeat(3,1fr)"><div class="card p2-kpi"><div class="k">Accepted price changes</div><div class="v">${V.summary.accepted_changes}</div></div><div class="card p2-kpi"><div class="k">With a recorded outcome</div><div class="v">${V.summary.with_outcomes}</div></div><div class="card p2-kpi"><div class="k">Recorded as sold</div><div class="v">${V.summary.sold_recorded}</div><div class="s">only from real records</div></div></div>
  ${V.entries.map(v => `<div class="p2-q" data-testid="p2-value-entry"><div class="row wrap" style="gap:8px"><b>${esc(v.unit.name)}</b><span class="p2-pill ${v.kind === 'raise' ? 'raise' : 'match'}">${v.kind === 'raise' ? 'Raised' : 'Lowered'} ${m2(v.from)} → ${m2(v.to)}</span><span class="grow"></span><span class="p2-note">accepted ${esc(fmtCT(v.accepted_at))} by ${esc(v.accepted_by)}</span></div>
    ${v.current_price != null ? `<div class="p2-note" style="margin-top:6px">Your site shows ${m2(v.current_price)} as of ${esc(fmtCT(v.current_captured_at))} · ${v.price_matches_accepted ? 'matches the accepted price' : 'differs from the accepted price (not yet applied, or changed again)'}</div>` : ''}
    <div style="margin-top:8px">${v.outcomes.length ? v.outcomes.map(o => `<div class="p2-flag">${esc(o.text || o.kind.replace('manual_', ''))} <span class="p2-note">· ${esc(o.source)}${o.at ? ' · ' + esc(fmtCT(typeof o.at === 'number' ? new Date(o.at * 1000).toISOString() : o.at)) : ''}</span></div>`).join('') : '<div class="p2-note">No outcome recorded yet.</div>'}</div>
    <div class="p2-actions">${['sold', 'lead', 'appointment', 'no_effect'].map(k => `<button class="btn ghost sm" data-a="p2-outcome" data-id="${v.id}" data-k="${k}" ${mgr ? '' : 'disabled'}>Record: ${({ sold: 'sold', lead: 'new lead', appointment: 'appointment', no_effect: 'no effect' })[k]}</button>`).join('')}</div></div>`).join('')}` : '<div class="p2-empty" data-testid="p2-value-empty">No accepted price changes yet.<br>Approve a repricing suggestion in the Approvals tab and it will be logged here with the real numbers and date.</div>'}`; }

/* ---------------- settings & costs ---------------- */
function settingsTab() { const S = P.settingsDoc; if (!S) { loadTab('settings'); return '<div class="p2-load">Loading…</div>'; } const mgr = role() === 'manager'; const cost = P.data.summary.margin;
  return `<div class="p2-banner">These are <b>your rules</b>, not market data. Cost-related fields are blank by default so Dealer Bot never invents a margin. Anything you fill in is labeled “assumed” wherever it’s used.</div>
  <div class="p2-detail"><div class="p2-box"><h4>Rules and guardrails</h4><div class="p2-set" data-testid="p2-settings">${Object.entries(S.spec).map(([k, [t, lo, hi, l, h]]) => `<div><div class="l">${esc(l)}</div><div class="h">${esc(h || '')}</div></div><input class="inp" type="number" step="any" min="${lo}" max="${hi}" data-in="p2-set" data-k="${k}" value="${S.settings[k] ?? ''}" placeholder="off" ${mgr ? '' : 'disabled'}>`).join('')}</div>
    <div class="p2-actions"><button class="btn sm" data-a="p2-set-save" ${mgr ? '' : 'disabled title="Manager only"'} data-testid="p2-set-save">Save rules</button><button class="btn ghost sm" data-a="p2-set-reset" ${mgr ? '' : 'disabled'}>Reset to defaults</button></div></div>
  <div><div class="p2-box"><h4>Import unit costs (CSV)</h4><div class="p2-note" style="margin-bottom:8px">Header: <code>vin,cost,floor,holdback</code> (or <code>stock</code> instead of vin; floor and holdback optional). ${cost.units_with_entered_cost} of ${cost.units_total} units have an entered cost.</div><textarea class="inp" id="p2-csv" style="min-height:130px" placeholder="vin,cost,floor&#10;1GNXXXXXXXXXXXXXX,41250,42900" data-testid="p2-csv" ${mgr ? '' : 'disabled'}></textarea><div class="p2-actions"><button class="btn sm" data-a="p2-csv-import" ${mgr ? '' : 'disabled'} data-testid="p2-csv-import">Import</button></div><div id="p2-csv-res" class="p2-note" style="margin-top:8px"></div></div>
  <div class="p2-box"><h4>How margin is computed</h4><div class="p2-note">${esc(P.data.definitions.margin)}</div></div></div></div>`; }

/* ---------------- sync ---------------- */
const EVL = { price_drop: 'Price drop', price_rise: 'Price rise', new_listing: 'New listing', removed: 'Removed', status_change: 'Status change', price_appeared: 'Price posted', price_removed: 'Price removed', sync_problem: 'Sync problem' };
function syncTab() { const S = P.sync; if (!S) { loadTab('sync'); return '<div class="p2-load">Loading…</div>'; }
  return `<div class="p2-banner" data-testid="p2-sync-note">${esc(S.resync)}</div>${S.alerts.length ? `<div class="p2-banner warn" data-testid="p2-alerts">${S.alerts.map(esc).join('<br>')}</div>` : '<div class="p2-banner">All stores were read within the freshness window.</div>'}
  <div class="p2-list" style="margin-bottom:16px" data-testid="p2-stores">${S.stores.map(s => `<div class="p2-item" style="grid-template-columns:1fr auto"><div><div class="t">${esc(s.name)}</div><div class="d">Read ${esc(fmtCT(s.captured_at))} (${esc(ageTxt(s.age_hours))}) · ${s.counts ? s.counts.total + ' units, ' + s.units_with_price + ' priced' : ''} · ${esc(s.platform || '')} · changes: ${s.changes ? s.changes.changed + ' price/field changes, ' + s.changes.new + ' new, ' + s.changes.removed + ' removed' : '–'}</div>${s.errors.length ? `<div class="d p2-up">${esc(s.errors[0])}</div>` : ''}</div><span class="p2-fchip ${s.state}"><i></i>${esc(s.state.replace('_', ' '))}</span></div>`).join('')}</div>
  <p class="p2-note">Last sync finished ${esc(fmtCT(S.last_sync_finished))}; next expected by ${esc(fmtCT(S.next_expected_by))} (every ${S.interval_hours} h).</p>
  <h3 class="p2-h3" style="margin-top:18px">Price changes detected · last 7 days</h3><div class="p2-list" data-testid="p2-events">${(P.events ? P.events.events : []).slice(0, 60).map(e => `<div class="p2-item" style="grid-template-columns:auto 1fr auto"><span class="p2-pill ${e.kind === 'price_drop' ? 'match' : e.kind === 'price_rise' ? 'raise' : ''}">${esc(EVL[e.kind] || e.kind)}</span><div><div class="t" style="font-size:13.5px">${esc(e.name || e.detail || '')}</div><div class="d">${esc(e.store)} · ${e.kind.startsWith('price') && e.from != null && e.to != null ? m2(e.from) + ' → ' + m2(e.to) + ' (' + signed(e.delta) + ')' : e.kind === 'status_change' ? esc((e.from || '–') + ' → ' + (e.to || '–')) : ''}</div></div><span class="p2-note">${esc(fmtCT(e.at))}</span></div>`).join('') || '<div class="p2-empty" style="border:0">No changes above the alert threshold in the last 7 days.</div>'}</div>
  <p class="p2-note" style="margin-top:8px">Detected by comparing each sync’s snapshot and each unit’s stored price history. Changes under the alert threshold (often a small fee line) are logged but not shown.</p>`; }

/* ---------------- CSV export ---------------- */
function csvCell(v) { if (v == null) return ''; let s = String(v); if (/^[=+\-@\t\r]/.test(s) && isNaN(Number(s))) s = "'" + s; return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }
function exportCSV() { const rows = filtered(); const d = P.data;
  const H = ['rank', 'condition', 'year', 'make', 'model', 'trim', 'stock', 'vin', 'miles', 'your_price', 'price_basis', 'your_msrp', 'position', 'cheapest_competitor', 'competitor_price', 'competitor_unit_vin', 'gap_competitor_minus_you', 'match_type', 'confidence', 'recommendation', 'suggested_price', 'unit_cost_entered', 'gross_now', 'cost_source', 'days_in_inventory', 'your_price_read_at', 'competitor_read_at', 'competitor_listing_url', 'flags'];
  const lines = [H.join(',')];
  for (const r of rows) { const dec = r.cheapest && r.comps.find(k => k.cid === r.cheapest.cid && k.state === 'compared');
    lines.push([r.rank, r.cond, r.year, r.make, r.model, r.trim, r.stock, r.vin, r.miles, r.price, r.basis, r.msrp, r.position, r.cheapest && r.cheapest.name, r.cheapest && r.cheapest.price, dec && dec.ref.vin, r.gap, r.match_type, r.confidence, r.rec.action, r.rec.target, r.cost.cost, r.cost.gross_now, r.cost.source, r.days, r.captured_at, dec && dec.captured_at, dec && dec.ref.url, (dec ? dec.flags : []).map(f => f.text).concat(r.flags.map(f => f.text)).join(' | ')].map(csvCell).join(',')); }
  lines.push(''); lines.push(csvCell(`# Dealer Bot competitor pricing export for ${d.tenant.name}. Generated ${new Date().toISOString()}. Prices are advertised prices read from public dealer websites at the capture times shown; gap = competitor - you; used matches are looser. Not a valuation.`));
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `dealerbot-pricing-${d.tenant.id}-${new Date().toISOString().slice(0, 10)}.csv`; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  toast('CSV exported', `${rows.length} units with sources and read times`); }

/* ---------------- actions ---------------- */
async function guard(fn) { if (P.busy) return; P.busy = true; try { await fn(); } catch (e) { toast('Could not do that', (e.details && e.details.join('; ')) || e.message); } finally { P.busy = false; } }
async function createFor(vin, kinds, trigger) { const id = encodeURIComponent(D.T.id);
  const r = await api(`${id}/actions/create`, { body: { vin, kinds, trigger_id: trigger } }); await refreshAll(); D.closeModal();
  const n = r.created.length; toast(`${n} draft${n === 1 ? '' : 's'} added to the approval queue`, 'Nothing was sent. Review and approve in Approvals.', '#/pricing'); P.tab = 'approvals'; P.actions = (await api(`${id}/actions`)).actions; P.audit = (await api(`${id}/audit`)).audit; D.render({ keepScroll: false }); }
D.onAction = (a, el, e) => { const ds = el.dataset; const id = () => encodeURIComponent(D.T.id);
  switch (a) {
    case 'p2-reload': P.status = 'idle'; load(true); return;
    case 'p2-tab': if (e) e.preventDefault(); P.tab = ds.t; if (ds.t === 'approvals') P.actions = null, P.audit = null; if (ds.t === 'value') P.value = null; if (ds.t === 'sync') P.sync = null, P.events = null; if (ds.t === 'settings') P.settingsDoc = null; D.render({ keepScroll: false }); return;
    case 'p2-sort': if (P.sort === ds.k) P.dir *= -1; else { P.sort = ds.k; P.dir = 1; } P.page = 0; D.render({ keepScroll: true }); return;
    case 'p2-page': P.page = Math.max(0, P.page + (+ds.d)); D.render({ keepScroll: true }); window.scrollTo(0, 0); return;
    case 'p2-open': openDetail(ds.vin); return;
    case 'p2-export': exportCSV(); return;
    case 'p2-draft': case 'p2-create': return void guard(() => createFor(ds.vin, ds.kinds ? [ds.kinds] : undefined));
    case 'p2-trig': return void guard(async () => { const kinds = ds.kind === 'competitor_drop' ? ['reprice', 'lead_match', 'lead_followup'] : ['lead_match']; await createFor(ds.vin, kinds, ds.id); });
    case 'p2-cost-save': return void guard(async () => { const v = k => $('#p2c-' + k).value; await api(`${id()}/costs`, { body: { vin: ds.vin, cost: v('cost'), holdback: v('hb'), floor: v('floor') } }); await refreshAll(); toast('Saved', 'Cost and floor stored in your workspace.'); openDetail(ds.vin); rerender(); });
    case 'p2-cost-clear': return void guard(async () => { await api(`${id()}/costs`, { body: { vin: ds.vin } }); await refreshAll(); toast('Cleared', ''); openDetail(ds.vin); });
    case 'p2-approve': return void guard(async () => { const r = await api(`${id()}/actions/${ds.id}/approve`, { body: {} }); P.actions = (await api(`${id()}/actions`)).actions; P.audit = (await api(`${id()}/audit`)).audit; P.value = null;
      toast(r.action.kind === 'reprice' ? 'Price change approved and logged' : 'Draft approved (not sent)', r.action.kind === 'reprice' ? 'Update the price on your own site/DMS. See Value log.' : 'Stays inside Dealer Bot. Nothing was sent.'); D.render({ keepScroll: true }); });
    case 'p2-reject': return void guard(async () => { await api(`${id()}/actions/${ds.id}/reject`, { body: {} }); P.actions = (await api(`${id()}/actions`)).actions; P.audit = (await api(`${id()}/audit`)).audit; toast('Rejected', 'Nothing was sent.'); D.render({ keepScroll: true }); });
    case 'p2-save-edit': return void guard(async () => { const ta = $(`textarea[data-id="${ds.id}"]`); await api(`${id()}/actions/${ds.id}/edit`, { body: { body: ta.value } }); P.actions = (await api(`${id()}/actions`)).actions; P.audit = (await api(`${id()}/audit`)).audit; toast('Edit saved', ''); D.render({ keepScroll: true }); });
    case 'p2-examples': return void guard(async () => { const r = await api(`${id()}/leads`, { body: { example: true } }); await refreshAll(); toast('Example leads added', r.note); D.render({ keepScroll: true }); });
    case 'p2-outcome': return void guard(async () => { await api(`${id()}/value/${ds.id}/outcome`, { body: { kind: ds.k } }); P.value = null; toast('Outcome recorded', 'Entered by you and labeled as such.'); D.render({ keepScroll: true }); });
    case 'p2-set-save': return void guard(async () => { const o = {}; $$('[data-in="p2-set"]').forEach(i => o[i.dataset.k] = i.value); await api(`${id()}/settings`, { body: { settings: o } }); await refreshAll(); P.settingsDoc = null; toast('Rules saved', 'Recommendations recalculated.'); D.render({ keepScroll: true }); });
    case 'p2-set-reset': return void guard(async () => { const o = {}; Object.keys(P.settingsDoc.spec).forEach(k => o[k] = ''); await api(`${id()}/settings`, { body: { settings: o } }); await refreshAll(); P.settingsDoc = null; toast('Defaults restored', ''); D.render({ keepScroll: true }); });
    case 'p2-csv-import': return void guard(async () => { const r = await api(`${id()}/costs/import`, { body: { csv: $('#p2-csv').value } }); await refreshAll(); $('#p2-csv-res').textContent = `Imported ${r.imported} · rejected ${r.rejected_count}${r.rejected.length ? ': ' + r.rejected.slice(0, 5).join('; ') : ''}`; toast('Costs imported', `${r.imported} units`); });
  }
  if (OLD_ACT) return OLD_ACT(a, el, e); };
D.onInput = (k, el, e) => { if (k === 'p2-q') { P.q = el.value; P.page = 0; D.render({ keepFocus: true, keepScroll: true }); return; } if (k === 'p2-body' || k === 'p2-set') return; if (OLD_IN) return OLD_IN(k, el, e); };
D.onChange = (k, el, e) => { if (k === 'p2-f') { P[el.dataset.k] = el.value; P.page = 0; D.render({ keepScroll: true }); return; } if (k === 'p2-body' || k === 'p2-set') return; if (OLD_CH) return OLD_CH(k, el, e); };
D.pricing2 = { load, P, exportCSV };
})();
