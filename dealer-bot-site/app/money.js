/* Dealer Bot · manager "Money" view + Connect VinSolutions panel (new module; hooks into the app via D.* only).
   Data comes from /api/vin/<tenant>/... (VinSolutions integration module). Rules: real imported data only, empty states instead of fake numbers,
   the example tenant is labeled SIMULATED, nothing is ever sent from here. Not a VinSolutions or Cox Automotive partner. */
(() => {
'use strict';
const D = window.DBX; const { $, $$, esc, money, chip } = D;
const API = new URL('../api/vin/', location.href).href;
const CT = { timeZone: 'America/Chicago' };
const M = { tid: null, days: 30, data: null, status: null, leads: null, err: null, at: 0, loading: false, digest: null, pending: null, msg: null, form: {}, busy: false, fileName: '' };

const isExample = () => D.isDemo();
const tidOf = () => D.T && D.T.id;
const isLocal = () => !tidOf() || String(tidOf()).startsWith('local-');
const fmt = iso => { if (!iso) return '–'; const d = new Date(iso); if (isNaN(d)) return esc(String(iso)); return d.toLocaleString('en-US', { ...CT, month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' CT'; };
const fmtD = iso => { if (!iso) return '–'; const d = new Date(iso); return isNaN(d) ? esc(String(iso)) : d.toLocaleDateString('en-US', { ...CT, month: 'short', day: 'numeric' }); };
const dur = s => s == null ? '–' : D.dur(s);
const ageTxt = min => min == null ? '' : min < 90 ? Math.round(min) + ' min' : min < 2880 ? Math.round(min / 60) + ' h' : Math.round(min / 1440) + ' days';
const empty = (h, p) => `<div class="empty mv-empty"><h3>${esc(h)}</h3><div>${p}</div></div>`;

async function req(method, path, body, ctype) {
  const opt = { method, headers: { Accept: 'application/json' } };
  if (body != null) { opt.body = body; if (ctype) opt.headers['Content-Type'] = ctype; }
  let r; try { r = await fetch(API + path, opt); } catch { throw { error: 'Network problem.' }; }
  const ct = r.headers.get('content-type') || ''; let j = null; if (ct.includes('json')) { try { j = await r.json(); } catch { } }
  if (!r.ok) throw { status: r.status, error: (j && (j.error + (j.details ? ': ' + j.details.join('; ') : ''))) || ('HTTP ' + r.status) };
  if (!j && !ct.includes('csv')) throw { status: 0, error: 'The VinSolutions integration API is not mounted on this server.' };
  return j;
}
const rerender = () => { const r = D.route()[0]; if (['money', 'inbox', 'onboarding'].includes(r) && !$('#scrim')) { const a = document.activeElement; if (a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA' || a.tagName === 'SELECT')) return; D.render({ keepScroll: true }); } };

async function load(force) {
  const tid = tidOf(); if (!tid || M.loading) return;
  if (!force && M.tid === tid && Date.now() - M.at < 45000) return;
  if (M.tid !== tid) { Object.assign(M, { tid, data: null, status: null, leads: null, err: null, digest: null, pending: null, msg: null }); }
  if (isLocal()) { M.err = 'local'; M.at = Date.now(); return; }
  M.loading = true; M.at = Date.now(); const enc = encodeURIComponent(tid);
  try {
    M.data = await req('GET', `${enc}/money?days=${M.days}`); M.err = null;
    if (!isExample()) { try { M.status = await req('GET', `${enc}/status`); M.leads = (await req('GET', `${enc}/leads`)).leads || []; } catch { M.status = null; } }
  } catch (e) { M.err = e.error || 'error'; M.data = null; if (e.status === 404 || e.status === 0) M.at = Date.now() + 10 * 60000; }
  M.loading = false; rerender();
}
async function loadStatus(tid) { // wizard (tenant may not be selected yet)
  if (!tid || String(tid).startsWith('local-')) return;
  if (M.form['w:' + tid] === 'loading') return; M.form['w:' + tid] = 'loading';
  try { M.wstatus = M.wstatus || {}; M.wstatus[tid] = await req('GET', `${encodeURIComponent(tid)}/status`); M.form['w:' + tid] = 'ok'; }
  catch (e) { M.wstatus = M.wstatus || {}; M.wstatus[tid] = { error: e.error || 'unavailable' }; M.form['w:' + tid] = 'err'; }
  rerender();
}

/* ---------------- Connect VinSolutions panel (shared by the wizard and the Money page) ---------------- */
const LABEL = { done: ['ok', 'done'], todo: ['warn', 'requires setup'], blocked: ['bad', 'requires VinSolutions credentials + partner agreement'] };
function connectPanel(tid, st, opts = {}) {
  if (!st) return `<div class="card pad" data-testid="vin-connect"><p class="h-eyebrow">Connect VinSolutions</p><p class="dim">Loading…</p></div>`;
  if (st.error) return `<div class="card pad" data-testid="vin-connect"><p class="h-eyebrow">Connect VinSolutions</p>${chip('Requires setup', 'warn')}<p class="dim small" style="margin-top:10px">${esc(st.error)}</p></div>`;
  const f = M.form[tid] = M.form[tid] || {};
  const connected = st.state === 'connected_inbound';
  const items = st.checklist.map(it => { const k = it.blocked ? 'blocked' : it.done ? 'done' : 'todo'; const [c, l] = LABEL[k];
    return `<div class="appt mv-item" style="grid-template-columns:1fr auto" data-testid="vin-item-${esc(it.key)}"><span><b>${esc(it.title)}</b><div class="tiny">${esc(it.how)}</div>
      ${it.manual && !it.blocked && st.writable ? `<label class="tiny" style="display:inline-flex;gap:6px;align-items:center;margin-top:6px"><input type="checkbox" data-in="vin-step" data-k="${esc(it.key)}" ${it.done ? 'checked' : ''}> I've done this</label>` : ''}</span>
      <span>${chip(l, c)}</span></div>`; }).join('');
  const addr = st.inbound_address;
  return `<div class="card" data-testid="vin-connect"><div class="pad" style="padding-bottom:0;display:flex;gap:10px;align-items:center;flex-wrap:wrap"><p class="h-eyebrow" style="margin:0">Connect VinSolutions (Cox Automotive CRM)</p>
      <span data-testid="vin-state">${chip(connected ? 'Connected: inbound leads' : 'Requires setup', connected ? 'ok' : 'warn')}</span>${chip('API: requires VinSolutions credentials', 'bad')}</div>
    <p class="tiny" style="padding:6px 20px 0;margin:0" data-testid="vin-disclaimer">${esc(st.disclaimer)}</p>
    ${st.writable ? `<div class="pad"><div class="lab">Your per-store lead address (add as an extra ADF/XML recipient at each lead provider)</div>
      <div class="mv-code" data-testid="vin-address"><code>${esc(addr)}</code>${st.inbound_domain_is_placeholder ? ` ${chip('placeholder domain: email delivery not live yet', 'warn')}` : ''}</div>
      <div class="tiny" style="margin-top:4px">Until email delivery is set up for this domain, leads can be posted to <code>${esc(st.inbound_webhook_path)}</code> (the token is the credential; keep it private).</div></div>` :
      `<div class="pad"><div class="banner warn" style="margin:0" data-testid="vin-readonly">This is a public showcase store, so it has no lead address and can't be connected. Create your own dealership in setup to connect VinSolutions.</div></div>`}
    <div class="list" style="border:0;border-top:1px solid var(--hair);border-radius:0">${items}</div>
    ${st.writable ? `<div class="pad" style="border-top:1px solid var(--hair)"><div class="mv-form">
      <div><label class="lab" for="vin-adf">Your VinSolutions ADF/XML intake address (optional)</label><input class="inp" id="vin-adf" data-in="vin-adf" data-testid="vin-adf-input" placeholder="from your CRM admin / VinSolutions support" value="${esc(f.adf != null ? f.adf : st.config.crm_adf_address)}"></div>
      <div><label class="lab" for="vin-mgr">Manager email for the weekly digest DRAFT</label><input class="inp" id="vin-mgr" data-in="vin-mgr" data-testid="vin-mgr-input" placeholder="manager@yourdealership.com" value="${esc(f.mgr != null ? f.mgr : st.config.manager_email)}"></div></div>
      <div class="row wrap" style="margin-top:12px;gap:10px"><button class="btn ghost sm" data-a="vin-save" data-testid="vin-save">Save</button>
        <button class="btn sm" data-a="vin-test-lead" data-testid="vin-test-lead">Send a TEST lead (test only)</button>
        <span class="tiny">The test lead is labeled TEST, is excluded from all results, and is never sent to a CRM or a shopper. Real leads so far: <b data-testid="vin-real-count">${st.counts.real_leads}</b> · test leads: ${st.counts.test_leads}</span></div>
      ${M.msg ? `<div class="banner" style="margin:12px 0 0" data-testid="vin-msg">${esc(M.msg)}</div>` : ''}</div>` : ''}
    <div class="pad tiny" style="border-top:1px solid var(--hair)">Outbound write-back to VinSolutions is <b>OFF</b> (${esc(st.outbound.state.replace(/_/g, ' '))}). Fallbacks that need no API access: a daily activity CSV you can import, or a BCC / CRM-email dry-run (built but never sent). Outbound API needs: ${esc((st.outbound.missing || []).join(', '))}.</div></div>`;
}

/* ---------------- Money page ---------------- */
const ATTR = { influenced_price_match: ['Influenced · price-match alert sent', 'new'], influenced_response: ['Influenced · reply sent', 'new'], not_attributed: ['No Dealer Bot touch', ''], unmatched: ['Not matched to a lead', 'warn'] };
function kpi(label, val, sub, tid) { return `<div class="card pad kpi" ${tid ? `data-testid="${tid}"` : ''}><p class="h-eyebrow">${esc(label)}</p><div class="v num">${val}</div><div class="tiny">${sub}</div></div>`; }

function moneyView() {
  if (D.meta.role !== 'manager') return empty('Managers only', 'The Money view shows sold gross and is for managers. Use the menu to switch role in this demo.');
  load();
  const ex = isExample(); const m = M.data;
  const head = `<div class="row wrap" style="margin-bottom:14px;gap:10px"><div class="seg" role="group" aria-label="Period">${[7, 30, 90].map(d => `<button class="${M.days === d ? 'on' : ''}" data-a="vin-days" data-d="${d}" data-testid="vin-days-${d}">${d} days</button>`).join('')}</div>
    <span class="grow"></span>${ex ? `<span class="extag" data-testid="vin-sim">SIMULATED EXAMPLE · fictional data</span>` : `<span class="extag" data-testid="vin-real">Your data only · no projections</span>`}</div>`;
  if (isLocal()) return head + empty('Nothing to show yet', 'This dealership only exists on this device. Create it on the server in setup, then connect VinSolutions to see leads answered, missed opportunities and sold data here.');
  if (M.err && !m) return head + empty('Money view unavailable', esc(M.err === 'error' ? 'The integration API did not respond.' : M.err) + ' <button class="btn ghost sm" data-a="vin-reload">Retry</button>');
  if (!m) return head + `<p class="dim" data-testid="vin-loading">Loading…</p>`;
  const L = m.leads, R = m.response, A = m.appointments, Dl = m.deals, E = m.empty;
  const kpis = `<div class="kpis kpis4" style="margin-bottom:14px" data-testid="vin-kpis">
    ${kpi('Leads answered', E.leads ? '–' : `${L.answered}<span class="dim" style="font-size:.5em"> / ${L.received}</span>`, E.leads ? 'No leads received yet' : `${L.missed} missed (unanswered after ${m.config.missed_after_minutes} min)${L.waiting ? ` · ${L.waiting} still within the window` : ''}`, 'vin-k-answered')}
    ${kpi('Median first response', E.leads || !R.n ? '–' : dur(R.median_sec), R.n ? `${R.n} answered · 90th pct ${dur(R.p90_sec)}` : 'No sent replies logged yet', 'vin-k-response')}
    ${kpi('Appointments set', E.leads ? '–' : A.dealerbot_logged, `Logged by Dealer Bot · CRM-confirmed ${A.crm_confirmed} · showed ${A.crm_showed} (from imports)`, 'vin-k-appts')}
    ${kpi('Deals sold', E.outcomes ? '–' : Dl.sold, E.outcomes ? 'Import your Sold Log to see this' : `Gross ${Dl.gross_total == null ? '–' : money(Dl.gross_total)} · ${Dl.lost} lost · from imported CRM data`, 'vin-k-sold')}</div>`;
  const leadsEmpty = E.leads ? `<div class="card" style="margin-bottom:14px">${empty('No leads have reached Dealer Bot yet', 'Add your per-store lead address at a lead provider (see “Connect VinSolutions” below), or send a TEST lead. Test leads are never counted.')}</div>` : '';
  const attrRules = `<details class="mv-rules" data-testid="vin-rules"><summary>How “influenced” is decided (never “caused”)</summary><ul>${m.rules.map(r => `<li>${esc(r)}</li>`).join('')}</ul></details>`;
  const deals = `<section class="section" data-testid="vin-deals"><div class="sh"><h2>Deals and gross</h2><span class="tiny">Only from your imported CRM file. No estimates.</span></div>
    ${E.outcomes ? `<div class="card">${empty('No sold data imported', 'Export your Sold Log from VinSolutions (Dashboard → Sold Log → Export CSV) and upload it below. Until then there are no deal or gross numbers here, not even zero.')}</div>` : `<div class="card"><div class="pad" style="padding-bottom:6px"><div class="row wrap" style="gap:8px">
      ${Object.entries(Dl.attribution).map(([k, v]) => `<span data-testid="vin-attr-${k}">${chip(`${ATTR[k][0]}: ${v}`, ATTR[k][1])}</span>`).join('')}</div>${attrRules}</div>
      <div class="tscroll"><table class="ptable"><thead><tr><th>Customer</th><th>Sold</th><th>Stock</th><th>Gross</th><th>Dealer Bot involvement</th></tr></thead><tbody>${Dl.detail.map(r => `<tr><td>${esc(r.name)}</td><td>${fmtD(r.date)}</td><td>${esc(r.stock || '–')}</td><td class="num">${r.gross == null ? '<span class="dim">not in file</span>' : money(r.gross)}</td><td>${chip(ATTR[r.label][0], ATTR[r.label][1])}<div class="tiny">${esc(r.reason)}</div></td></tr>`).join('')}</tbody></table></div></div>`}</section>`;
  const pm = m.price_match.actions;
  const pmSec = `<section class="section" data-testid="vin-pm"><div class="sh"><h2>Price-match actions and outcomes</h2><span class="tiny">Alerts count only if actually sent. Outcomes come from imported data.</span></div>
    ${pm.length ? `<div class="card tscroll"><table class="ptable"><thead><tr><th>When</th><th>Unit</th><th>Price</th><th>Against</th><th>Alerts sent</th><th>Outcomes of those shoppers</th></tr></thead><tbody>${pm.map(a => `<tr><td>${fmt(a.at)}</td><td>${esc(a.unit)}</td><td class="num">${money(a.from)} → ${money(a.to)}</td><td>${esc(a.competitor || '–')}<div class="tiny">${esc(a.basis || '')}</div></td><td class="num">${a.alerts_sent}${a.alerts_approved_not_sent ? `<div class="tiny">${a.alerts_approved_not_sent} approved, not sent</div>` : ''}</td><td>${a.outcomes.sold} sold · ${a.outcomes.lost} lost · ${a.outcomes.open} open<div class="tiny">${a.influenced_sold} sold row(s) “influenced”, not proven caused</div></td></tr>`).join('')}</tbody></table></div>` : `<div class="card">${empty('No price-match actions logged', 'When you approve and send a price-match alert, it shows up here with what happened to those shoppers afterward.')}</div>`}</section>`;
  const un = m.missed.unanswered, sp = m.missed.stale_prices, ws = m.missed.waiting_shoppers;
  const missed = `<section class="section" data-testid="vin-missed"><div class="sh"><h2>Missed opportunities</h2><span class="tiny">Call these first</span></div><div class="mgrid" style="grid-template-columns:repeat(2,1fr)">
    <div class="card"><div class="pad" style="padding-bottom:0"><p class="h-eyebrow">Unanswered leads</p></div>${un.length ? `<div class="list" style="border:0">${un.map(u => `<div class="appt" style="grid-template-columns:1fr auto" data-testid="vin-unanswered"><span><b>${esc(u.name || '(no name)')}</b><div class="tiny">${esc(u.vehicle || 'No vehicle given')} · ${esc(u.source)} · ${fmt(u.received_at)}</div></span><span>${chip('waiting ' + ageTxt(u.age_min), 'bad')}</span></div>`).join('')}</div>` : empty(E.leads ? 'No leads yet' : 'No unanswered leads', E.leads ? 'Nothing to list until leads arrive.' : 'Every lead older than the response window has a sent reply on record.')}</div>
    <div class="card"><div class="pad" style="padding-bottom:0"><p class="h-eyebrow">Priced above a rival's public price</p></div>${sp.length ? `<div class="list" style="border:0;max-height:420px;overflow:auto">${sp.slice(0, 12).map(s => `<div class="appt" style="grid-template-columns:1fr auto" data-testid="vin-stale"><span><b>${esc(s.unit)}</b><div class="tiny">Stock ${esc(s.stock || '–')} · you ${money(s.your_price)} · rival ${money(s.rival_price)}${s.like_for_like ? '' : ' · not like-for-like'}${s.open_shoppers ? ` · ${s.open_shoppers} open shopper(s)` : ''}</div></span><span>${chip(money(s.gap), 'warn')}</span></div>`).join('')}</div><div class="tiny" style="padding:10px 16px">${esc(m.missed.price_basis_note)}</div>` : empty('No price gaps on record', E.market ? 'No competitor price data for this store yet.' : 'No unit is currently priced above a tracked rival.')}</div></div>
    ${ws.length ? `<p class="tiny">${ws.length} open shopper(s) asked about units where a rival is cheaper.</p>` : ''}</section>`;
  const imp = `<section class="section" data-testid="vin-import"><div class="sh"><h2>Import results from your CRM</h2><span class="tiny">CSV from VinSolutions (Sold Log, appointment or lead report). Nothing is uploaded anywhere else.</span></div><div class="card pad">
    ${ex ? '<p class="dim" style="margin:0">The example store is read-only and simulated.</p>' : M.status && !M.status.writable ? '<p class="dim" style="margin:0">Public showcase stores are read-only. Create your own dealership to import data.</p>' : `<div class="row wrap" style="gap:10px"><input type="file" accept=".csv,text/csv" data-in="vin-file" data-testid="vin-file" aria-label="CSV file"><span class="tiny">${esc(M.fileName)}</span></div>
      ${M.pending ? importPreview() : ''}`}
    ${m.imports.length ? `<div class="tiny" style="margin-top:12px">Past imports: ${m.imports.map(i => `${esc(i.filename)} (${i.rows_accepted} rows, ${fmtD(i.at)})${i.source === 'simulated' ? ' · simulated' : ''}`).join(' · ')}</div>` : ''}
    <div class="row wrap" style="margin-top:14px;gap:10px">${ex ? '' : `<a class="btn ghost sm" href="${API}${encodeURIComponent(tidOf())}/export.csv" data-testid="vin-export">Download daily activity CSV</a><span class="tiny">What Dealer Bot did (replies, follow-ups, price-match alerts, appointments) for you to import or file in the CRM. Works without any VinSolutions API access.</span>`}</div></div></section>`;
  const dig = `<section class="section" data-testid="vin-digest"><div class="sh"><h2>Weekly manager email</h2>${chip('DRAFT · never sent automatically', 'warn')}</div><div class="card pad">
    <div class="row wrap" style="gap:10px"><button class="btn ghost sm" data-a="vin-digest" data-testid="vin-digest-btn">Preview this week's draft</button>${!ex && M.digest ? `<button class="btn ghost sm" data-a="vin-digest-save" data-testid="vin-digest-save">Save draft (still not sent)</button>` : ''}</div>
    ${M.digest ? `<div class="mv-mail" data-testid="vin-digest-body"><div class="tiny">To: ${esc(M.digest.to || '(set a manager email in Connect VinSolutions)')} · ${chip('NOT SENT', 'warn')}${M.digest.simulated ? ' ' + chip('SIMULATED', '') : ''}</div><div class="mail-subj">${esc(M.digest.subject)}</div><div class="mail-text">${esc(M.digest.text)}</div></div>` : '<p class="tiny" style="margin:10px 0 0">This app has no send button for it. Sending needs an approved email sender, which is not connected.</p>'}</div></section>`;
  const conn = ex ? `<section class="section"><div class="card pad"><p class="h-eyebrow">Connect VinSolutions</p><p class="dim small" style="margin:6px 0 0">The example store shows simulated numbers only. Switch to your own dealership to see the connection checklist.</p></div></section>` : `<section class="section" data-testid="vin-connect-sec">${connectPanel(tidOf(), M.status)}</section>`;
  return head + kpis + leadsEmpty + deals + pmSec + missed + imp + dig + conn +
    `<p class="tiny" style="margin-top:22px">Dealer Bot is not a VinSolutions or Cox Automotive partner and has no live connection to any VinSolutions account. Everything above is computed from leads that reached Dealer Bot and files you imported.</p>`;
}
function importPreview() {
  const p = M.pending; const pv = p.preview; if (p.error) return `<div class="banner warn" style="margin:12px 0 0" data-testid="vin-preview-err">${esc(p.error)}</div>`;
  if (!pv) return '<p class="dim">Reading…</p>'; const s = pv.stats;
  return `<div class="mv-preview" data-testid="vin-preview"><p class="h-eyebrow" style="margin-top:14px">Preview · nothing imported yet</p>
    <div class="tiny">Columns mapped: ${Object.entries(pv.mapping).map(([k, v]) => `<b>${esc(k)}</b> ← “${esc(v)}”`).join(' · ') || 'none'}${pv.unmapped.length ? ` · ignored: ${pv.unmapped.map(esc).join(', ')}` : ''}</div>
    <div class="row wrap" style="gap:8px;margin:8px 0">${chip(`${s.accepted} of ${s.total} rows usable`, s.accepted ? 'ok' : 'bad')}${chip(`${s.sold} sold`, '')}${chip(`${s.lost} lost`, '')}${chip(`${s.sold_with_gross} sold with gross`, '')}${pv.rejected.length ? chip(`${pv.rejected.length} rejected`, 'warn') : ''}</div>
    ${pv.rejected.length ? `<div class="tiny">Rejected: ${pv.rejected.slice(0, 5).map(r => `line ${r.line} (${esc(r.reason)})`).join('; ')}</div>` : ''}
    <div class="tscroll"><table class="ptable"><thead><tr><th>Name</th><th>Status (raw → ours)</th><th>Date</th><th>Stock</th><th>Gross</th></tr></thead><tbody>${pv.rows.map(r => `<tr><td>${esc((r.first + ' ' + r.last).trim())}</td><td>${esc(r.status_raw)} → ${esc(r.status)}</td><td>${fmtD(r.date)}</td><td>${esc(r.stock || '–')}</td><td class="num">${r.gross == null ? '–' : money(r.gross)}</td></tr>`).join('')}</tbody></table></div>
    <div class="row" style="margin-top:10px"><button class="btn sm" data-a="vin-import" data-testid="vin-import-btn" ${s.accepted ? '' : 'disabled'}>Import ${s.accepted} rows</button><button class="btn ghost sm" data-a="vin-cancel">Cancel</button></div></div>`;
}

/* ---------------- wizard card + inbox strip ---------------- */
D.vinWizardCard = (tid, name) => {
  if (!tid || String(tid).startsWith('local-')) return `<div class="card" style="margin-bottom:12px" data-testid="vin-connect"><div class="pad"><p class="h-eyebrow">Connect VinSolutions (Cox Automotive CRM)</p>${chip('Requires setup', 'warn')}<p class="tiny" style="margin:8px 0 0">Needs the server-side store first (the store wasn't created on the server). Nothing here connects to VinSolutions until you provide credentials or a lead-forwarding setup.</p></div></div>`;
  M.wstatus = M.wstatus || {}; if (!M.wstatus[tid]) loadStatus(tid);
  return `<div style="margin-bottom:12px">${connectPanel(tid, M.wstatus[tid])}</div>`;
};
const origInbox = D.inboxView;
D.inboxView = () => {
  const base = origInbox(); if (isExample() || isLocal() || !String(tidOf()).startsWith('t_')) return base;   // public showcase stores have no CRM feed: don't even call the API
  load(); const st = M.status; if (!st || !st.writable) return base;
  const rows = (M.leads || []).slice(0, 6);
  const strip = `<section class="card" style="margin-bottom:14px" data-testid="vin-inbox-strip"><div class="pad" style="padding-bottom:6px;display:flex;gap:10px;align-items:center;flex-wrap:wrap"><p class="h-eyebrow" style="margin:0">Leads from your CRM feed (ADF/XML)</p>${chip(st.state === 'connected_inbound' ? 'Connected' : 'Requires setup', st.state === 'connected_inbound' ? 'ok' : 'warn')}<span class="grow"></span><a class="btn ghost sm" href="#/money">Money view</a></div>
    ${rows.length ? `<div class="list" style="border:0">${rows.map(l => `<div class="appt" style="grid-template-columns:1fr auto" data-testid="vin-inbox-lead"><span><b>${esc(((l.first || '') + ' ' + (l.last || '')).trim() || l.email || 'Lead')}</b><div class="tiny">${esc([l.vehicle && l.vehicle.year, l.vehicle && l.vehicle.make, l.vehicle && l.vehicle.model].filter(Boolean).join(' ') || 'No vehicle given')} · ${esc(l.source)} · ${fmt(l.received_at)}</div></span><span>${l.test ? chip('TEST', 'warn') : chip('Real lead · via ADF', 'ok')}</span></div>`).join('')}</div>` : `<div class="pad tiny" style="padding-top:0">No CRM leads yet. Use “Connect VinSolutions” on the Money page to add your lead address or send a TEST lead.</div>`}</section>`;
  return strip + base;
};
D.moneyView = moneyView; D.TITLES.money = 'Money'; D.ICON.money = '<circle cx="12" cy="12" r="9"/><path d="M14.5 9.2c-.4-.8-1.4-1.2-2.5-1.2-1.4 0-2.5.7-2.5 1.8 0 2.6 5 1.4 5 4 0 1.1-1.1 1.9-2.6 1.9-1.2 0-2.2-.5-2.6-1.4M12 6.500v1.500M12 16v1.500"/>';

/* ---------------- actions ---------------- */
const post = (path, body, ctype = 'application/json') => req('POST', `${encodeURIComponent(M.actTid || tidOf())}/${path}`, typeof body === 'string' ? body : JSON.stringify(body), ctype);
const tidNow = () => (D.route()[0] === 'onboarding' ? (document.querySelector('[data-testid=onboarding]') && M.wizTid) : tidOf());
const prevAction = D.onAction, prevInput = D.onInput, prevChange = D.onChange;
async function guarded(fn) { if (M.busy) return; M.busy = true; try { await fn(); } catch (e) { M.msg = e.error || 'Something went wrong'; } M.busy = false; }
async function refreshStatus(tid) { try { const s = await req('GET', `${encodeURIComponent(tid)}/status`); M.wstatus = M.wstatus || {}; M.wstatus[tid] = s; if (tid === M.tid) M.status = s; } catch { } }
D.onAction = (a, el, e) => {
  const ds = el.dataset;
  const wiz = D.route()[0] === 'onboarding'; const tid = wiz ? M.wizTid : tidOf(); M.actTid = tid;
  switch (a) {
    case 'vin-days': M.days = +ds.d; load(true); return;
    case 'vin-reload': load(true); return;
    case 'vin-save': guarded(async () => { const f = M.form[tid] || {}; const body = {}; if (f.adf != null) body.crm_adf_address = f.adf; if (f.mgr != null) body.manager_email = f.mgr;
      const s = await post('config', body); (M.wstatus = M.wstatus || {})[tid] = s; if (tid === M.tid) M.status = s; M.form[tid] = {}; M.msg = 'Saved. Nothing was sent anywhere.'; }).then(() => { D.render({ keepScroll: true }); if (!wiz) load(true); }); return;
    case 'vin-test-lead': guarded(async () => { const r = await post('test-lead', {}); M.msg = 'TEST lead created (' + r.created.length + '). It is excluded from all results and never sent to a CRM or a shopper.'; await refreshStatus(tid); M.leads = null; if (!wiz) { M.at = 0; } })
      .then(() => { D.render({ keepScroll: true }); if (!wiz) load(true); }); return;
    case 'vin-digest': guarded(async () => { M.digest = await req('GET', `${encodeURIComponent(tidOf())}/digest`); }).then(() => D.render({ keepScroll: true })); return;
    case 'vin-digest-save': guarded(async () => { await post('digest/save', {}); M.msg = 'Draft saved on the server. Still not sent.'; D.toast('Draft saved', 'Not sent. This app cannot send email.'); }).then(() => D.render({ keepScroll: true })); return;
    case 'vin-cancel': M.pending = null; M.fileName = ''; D.render({ keepScroll: true }); return;
    case 'vin-import': guarded(async () => { const p = M.pending; const r = await post(`outcomes/import?filename=${encodeURIComponent(p.name)}`, p.text, 'text/csv');
      M.pending = null; M.fileName = ''; D.toast('Imported', `${r.new} new rows${r.duplicates ? `, ${r.duplicates} already imported` : ''}. Results now use your real data.`); }).then(() => load(true)); return;
  }
  if (prevAction) prevAction(a, el, e);
};
D.onInput = (k, el, e) => {
  if (k === 'vin-adf' || k === 'vin-mgr') { const tid = D.route()[0] === 'onboarding' ? M.wizTid : tidOf(); const f = M.form[tid] = M.form[tid] || {}; f[k === 'vin-adf' ? 'adf' : 'mgr'] = el.value; return; }
  if (prevInput) prevInput(k, el, e);
};
D.onChange = (k, el, e) => {
  if (k === 'vin-step') { const wiz = D.route()[0] === 'onboarding'; const tid = wiz ? M.wizTid : tidOf(); M.actTid = tid; const st = wiz ? (M.wstatus || {})[tid] : M.status;
    const steps = {}; for (const it of st.checklist) if (it.manual && !it.blocked) steps[it.key] = it.done; steps[el.dataset.k] = el.checked;
    guarded(async () => { const s = await post('config', { steps }); (M.wstatus = M.wstatus || {})[tid] = s; if (tid === M.tid) M.status = s; }).then(() => D.render({ keepScroll: true })); return; }
  if (k === 'vin-file') {
    const file = el.files && el.files[0]; if (!file) return; M.fileName = file.name; M.pending = { name: file.name, text: null, preview: null };
    if (file.size > 2 * 1024 * 1024) { M.pending.error = 'File too large (2 MB max).'; D.render({ keepScroll: true }); return; }
    file.text().then(async t => { M.pending.text = t; M.actTid = tidOf(); try { M.pending.preview = await post(`outcomes/preview?filename=${encodeURIComponent(file.name)}`, t, 'text/csv'); } catch (er) { M.pending.error = er.error || 'Could not read this file.'; } D.render({ keepScroll: true }); });
    return; }
  if (prevChange) prevChange(k, el, e);
};
// the wizard needs the tenant id of the store being created
Object.defineProperty(M, 'wizTid', { get: () => (D.wizardTenantId ? D.wizardTenantId() : null) });
D.vinLoad = load; D.vinState = M;
})();
