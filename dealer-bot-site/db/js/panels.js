// Product panels (money, approvals, leads, inventory, specialists, calculator, proof). Same data and formulas as the command center, in the showcase's visual language.
import { S, ACT, INP, SUB, $, $$, esc, usd, usdS, num, ct, ago, tag, toast, api, errText, isDemo, isAcct, canAct, canView, invalidate, loadOv, loadInv, loadMoney, loadActions, repaint, tabsHtml, how, skeleton, roleLabel } from './core.js?v=3p2';
import * as PR from './pricing.js?v=3p2';

const OPEN = ['New', 'Expired'], ACTIONED = ['Assigned', 'In progress', 'Waiting'];
const ALABEL = { sales: 'Sales', leads: 'Leads', inventory: 'Inventory', pricing: 'Pricing', service: 'Service', fi: 'F&I', retention: 'Retention', profit: 'Profit' };
const AWHY = { sales: 'Sold / lost / appointment outcomes', leads: 'Inbound leads and how fast they are answered', inventory: 'Units, age and holding cost', pricing: 'Your prices against same-brand rivals', service: 'Declined work and appointments', fi: 'Product penetration and PVR', retention: 'Past buyers in a trade or lease-end window', profit: 'Where every dollar found ends up' };
const stLabel = s => ({ New: 'Open', Expired: 'Overdue', Assigned: 'Actioned', 'In progress': 'Actioned', Waiting: 'Actioned', Completed: 'Completed', Rejected: 'Rejected', Snoozed: 'Snoozed' }[s] || s);
const dtag = () => (isDemo() ? 'DEMO' : 'ACTUAL');
const after = async (t, s) => { invalidate('ov', 'inv', 'an', 'actions', 'money', 'plan', 'pace'); try { await loadOv(true); } catch (_) {} if (t) toast(t, s); repaint(); };

/* ------------------------------------------------------------------ opportunity rows with inline detail + actions */
function oppRow(o) {
  const open = S.ui.opp && S.ui.opp.id === o.id;
  const v = o.overlap ? `<span class="src">not in total</span>` : o.value != null ? `<b class="num">${usd(o.value)}</b> ${tag(o.value_tag)}` : '<span class="src">needs input</span>';
  return `<div class="orow${open ? ' open' : ''}" data-testid="opp-row"><button class="ohead" data-act="opp" data-id="${esc(o.id)}" aria-expanded="${open}"><span class="od ${OPEN.includes(o.status) ? 'o' : o.status === 'Rejected' ? 'x' : 'a'}"></span><span class="ot"><b>${esc(o.title)}</b><span class="src">${esc(ALABEL[o.dept] || o.dept)}${o.agent ? ' · ' + esc(((S.ov.agents || []).find(a => a.id === o.agent) || {}).name || '') : ''} · ${esc(o.owner_label)} · ${esc(stLabel(o.status))}</span></span><span class="ov">${v}</span></button>${open ? oppDetail(o) : ''}</div>`;
}
function oppDetail(o) {
  const p = S.ui.opp.panel, can = o.can_act && canAct(o.dept), price = ['price_gap', 'price_room'].includes(o.type);
  const owners = Object.entries(S.ov.roles || {}).map(([k, r]) => `<option value="${esc(k)}" ${k === o.owner ? 'selected' : ''}>${esc(r.label)}</option>`).join('');
  const form = {
    assign: `<label class="lab" for="oa-owner">Owner</label><select class="inp" id="oa-owner">${owners}</select><label class="lab" for="oa-dl">Deadline</label><input class="inp" type="date" id="oa-dl"><label class="lab" for="oa-note">Note (optional)</label><input class="inp" id="oa-note">`,
    snooze: `<label class="lab" for="oa-h">Snooze for</label><select class="inp" id="oa-h"><option value="4">4 hours</option><option value="24" selected>1 day</option><option value="72">3 days</option><option value="168">1 week</option></select>`,
    complete: `<label class="lab" for="oa-usd">Result in dollars (optional: what actually happened)</label><input class="inp" id="oa-usd" inputmode="decimal" placeholder="leave blank if unknown"><p class="src">Typed by you, tagged USER INPUT. Dealer Bot does not verify it or claim it caused the result.</p><label class="lab" for="oa-note">Note</label><input class="inp" id="oa-note">`,
    note: `<label class="lab" for="oa-note">Note</label><input class="inp" id="oa-note">`,
    reject: `<label class="lab" for="oa-reason">Why reject? (teaches the ranking)</label><input class="inp" id="oa-reason" placeholder="e.g. already handled by phone">`,
  }[p];
  const inputs = (o.inputs || []).map(i => `<dt>${esc(i.label)}</dt><dd class="num">${esc(i.value)} ${tag(i.tag)}${i.note ? `<span class="src"> ${esc(i.note)}</span>` : ''}</dd>`).join('');
  return `<div class="odet" data-testid="opp-detail"><p>${esc(o.what)}</p><p class="src"><b>Why it matters:</b> ${esc(o.why)}</p><p><b>Recommendation:</b> ${esc(o.recommendation)}</p>
    ${how('How calculated', `<p>${esc(o.formula || 'No dollar formula.')}</p>${inputs ? `<dl class="kv">${inputs}</dl>` : ''}${o.needs ? `<p class="src">Needs: ${esc(o.needs)}</p>` : ''}`)}
    <p class="src">Owner <b>${esc(o.owner_label)}</b> · deadline ${o.deadline ? esc(ct(o.deadline)) : 'none'} · status ${esc(stLabel(o.status))}${o.decision ? ' · ' + esc(o.decision.by || '') : ''}${o.result && o.result.usd != null ? ` · recorded result ${usd(o.result.usd)} ` : ''}</p>
    ${(o.notes || []).length ? `<ul class="pts sm">${o.notes.map(n => `<li>${esc(typeof n === 'string' ? n : (n.text || n.note || ''))}</li>`).join('')}</ul>` : ''}
    ${can ? (p ? `<div class="mini" data-testid="opp-form">${form}<div class="row wrap"><button class="btn pill ${p === 'reject' ? 'bad' : 'primary'} sm" data-act="opp-do" data-id="${esc(o.id)}" data-a="${p}" data-testid="opp-${p}-go">${{ assign: 'Assign', snooze: 'Snooze', complete: 'Mark completed', note: 'Add note', reject: 'Reject' }[p]}</button><button class="btn pill sm" data-act="opp-panel" data-p="">Cancel</button></div></div>`
      : `<div class="row wrap">${OPEN.includes(o.status) ? `<button class="btn pill primary sm" data-act="opp-do" data-id="${esc(o.id)}" data-a="approve" data-testid="opp-approve">Approve recommendation</button>` : `<button class="btn pill sm" data-act="opp-do" data-id="${esc(o.id)}" data-a="start">Start work</button><button class="btn pill sm" data-act="opp-do" data-id="${esc(o.id)}" data-a="wait">Mark waiting</button><button class="btn pill primary sm" data-act="opp-panel" data-p="complete">Complete…</button>`}
        ${price ? `<button class="btn pill sm" data-act="to-unit" data-vin="${esc(o.unit.vin)}">Open unit, test a price</button>` : ''}<button class="btn pill sm" data-act="opp-panel" data-p="assign">Assign…</button><button class="btn pill sm" data-act="opp-panel" data-p="snooze">Snooze…</button><button class="btn pill sm" data-act="opp-panel" data-p="note">Note…</button><button class="btn pill sm bad" data-act="opp-panel" data-p="reject">Reject…</button></div>
        <p class="src">${price ? 'Approving records your decision and creates the price change as an internal draft; customer messages wait in approvals. Nothing is sent and nothing on your website changes.' : 'Approving records the decision, owner and deadline. Nothing is sent to anyone.'}</p>`)
      : `<p class="src">${o.can_act ? '' : 'Your role can view this but not act on it.'}</p>`}</div>`;
}
ACT.opp = el => { const id = el.dataset.id; S.ui.opp = S.ui.opp && S.ui.opp.id === id ? null : { id, panel: '' }; repaint(); };
ACT['opp-panel'] = el => { if (S.ui.opp) S.ui.opp.panel = el.dataset.p; repaint(); };
ACT['to-unit'] = el => { PR.openUnit(el.dataset.vin); window.__openPanel('reads'); };
ACT['opp-do'] = async el => {
  const a = el.dataset.a, id = el.dataset.id, g = x => { const e = $('#' + x); return e ? e.value : undefined; }; const body = {};
  if (a === 'assign') Object.assign(body, { owner: g('oa-owner'), deadline: g('oa-dl'), note: g('oa-note') });
  if (a === 'snooze') body.hours = +g('oa-h');
  if (a === 'complete') { const u = g('oa-usd'); if (u && u.trim()) body.result_usd = u.trim(); body.note = g('oa-note'); }
  if (a === 'note') body.note = g('oa-note');
  if (a === 'reject') body.reason = g('oa-reason');
  try { await api('engine', `decide/${encodeURIComponent(id)}/${a}`, body); S.ui.opp = null; await after({ approve: 'Actioned', assign: 'Assigned', snooze: 'Snoozed', complete: 'Completed', note: 'Note added', reject: 'Rejected', start: 'In progress', wait: 'Waiting' }[a], a === 'approve' ? 'Open → Actioned. Owner and deadline recorded. Nothing was sent.' : ''); } catch (e) { toast('Not saved', errText(e)); }
};

/* ------------------------------------------------------------------ money */
export const mf = () => (S.ui.mf = S.ui.mf || { status: 'open', dept: 'all', q: '', max: 15 });
export function money() {
  const d = S.ov; if (!d) return skeleton('Finding the money…'); const t = d.totals, f = mf();
  const rows = Object.entries(d.depts).map(([k, x]) => ({ id: k, ...x }));
  const mx = Math.max(1, ...rows.map(r => r.value || 0));
  const st = o => f.status === 'all' ? true : f.status === 'open' ? OPEN.includes(o.status) : f.status === 'actioned' ? ACTIONED.includes(o.status) : f.status === 'closed' ? ['Completed', 'Rejected'].includes(o.status) : o.status === 'Snoozed';
  let list = d.opps.filter(o => (!o.gone || ['Completed', 'Rejected'].includes(o.status)) && st(o) && (f.dept === 'all' || o.dept === f.dept) && (!f.q || (o.title + o.what).toLowerCase().includes(f.q.toLowerCase())));
  list.sort((a, b) => (a.rank || 999) - (b.rank || 999));
  const cnt = k => d.opps.filter(o => !o.gone && (k === 'open' ? OPEN.includes(o.status) : k === 'actioned' ? ACTIONED.includes(o.status) : k === 'closed' ? ['Completed', 'Rejected'].includes(o.status) : o.status === 'Snoozed')).length;
  const shown = list.slice(0, f.max);
  const dep = f.dept !== 'all' ? d.depts[f.dept] : null;
  return `<div class="bigtotal" data-testid="os-engine"><span class="k">Total opportunity</span><b class="big num" data-testid="os-total">${usd(t.estimated)}</b> ${tag(isDemo() ? 'DEMO' : 'ESTIMATED')}
    <p class="src">Sum of ${t.counted} opportunities that have a documented formula. Exposure and estimates, not profit, not a forecast.${t.needs_input ? ` ${t.needs_input} more have no dollar value yet because an input is missing.` : ''}${isDemo() && t.demo ? ` Includes ${usd(t.demo)} from simulated Service, F&amp;I, Retention and marketing areas (DEMO).` : ''}</p>
    ${how('How is this calculated?', `<p>${esc(t.note)}</p><dl class="kv">${rows.filter(r => r.connected).map(r => `<dt>${esc(r.label)}</dt><dd class="num">${usd(r.value)}</dd>`).join('')}</dl><p class="src">Each row is the sum of its open opportunities that have a formula. Open one to see its inputs and where each came from.</p>`)}
    <div class="bars" data-testid="os-bars">${rows.map(r => `<button class="bar${r.connected ? '' : ' off'}${f.dept === r.id ? ' on' : ''}" data-act="mdept" data-v="${r.id}" title="${r.connected ? esc(AWHY[r.id] || '') : 'Not connected: ' + esc(r.needs || '')}"><span>${esc(r.label)}</span><span class="tr"><i style="width:${r.connected && r.value ? Math.max(3, Math.round(100 * r.value / mx)) : 0}%"></i></span><span class="num">${r.connected ? usd(r.value || 0) : 'not connected'}</span></button>`).join('')}</div>
    <p class="src">${esc(d.lead_source ? 'Leads: ' + d.lead_source : 'Leads: not connected')} · updated ${esc(ago(d.generated_at))}${isDemo() ? '' : ''}</p></div>
  ${dep && !dep.connected ? `<div class="empty" data-testid="not-connected"><b>${esc(dep.label)} is not connected yet</b><p>Dealer Bot needs <b>${esc(dep.needs || 'data')}</b> to show real numbers here. Nothing is shown or invented until it is connected.</p><button class="btn pill primary sm" data-act="goto" data-k="connect">Connect your store</button></div>` : ''}
  ${dep && dep.connected && d.kpis && d.kpis[f.dept] ? `<div class="kpis">${d.kpis[f.dept].map(k => `<div class="kpi"><span class="k">${esc(k.label)}</span><b class="v num">${esc(k.value)}</b><span class="s">${tag(k.tag)}</span></div>`).join('')}</div>` : ''}
  <div class="row wrap filters"><div class="seg">${[['open', 'Open'], ['actioned', 'Actioned'], ['closed', 'Done / rejected'], ['snoozed', 'Snoozed'], ['all', 'All']].map(([k, l]) => `<button class="${f.status === k ? 'on' : ''}" data-act="mstatus" data-v="${k}" data-testid="mf-${k}">${l}${k === 'all' ? '' : `<i>${cnt(k)}</i>`}</button>`).join('')}</div>
   <select class="inp sm" data-ch="mdept" aria-label="Department"><option value="all">All departments</option>${rows.map(r => `<option value="${r.id}" ${f.dept === r.id ? 'selected' : ''}>${esc(r.label)}</option>`).join('')}</select>
   <input class="inp sm" type="search" placeholder="Search opportunities" data-in="mq" value="${esc(f.q)}" aria-label="Search opportunities"></div>
  <p class="src" data-testid="money-count">${list.length} shown. Department · opportunity · estimated impact · action. Dollars are exposure with a formula, never a promise.</p>
  <div class="olist" data-testid="money-table">${shown.map(oppRow).join('') || '<div class="empty sm">Nothing matches.</div>'}</div>
  ${list.length > shown.length ? `<div class="row" style="justify-content:center;margin-top:12px"><button class="btn pill sm" data-act="mmore">Show ${Math.min(15, list.length - shown.length)} more</button></div>` : ''}`;
}
ACT.mstatus = el => { mf().status = el.dataset.v; mf().max = 15; repaint(); };
ACT.mdept = el => { mf().dept = mf().dept === el.dataset.v ? 'all' : el.dataset.v; mf().max = 15; repaint(); };
INP.mdept = el => { mf().dept = el.value; mf().max = 15; repaint(); };
INP.mq = el => { mf().q = el.value; repaint(); const i = $('[data-in="mq"]'); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } };
ACT.mmore = () => { mf().max += 15; repaint(); };

/* ------------------------------------------------------------------ approvals */
export function approvals() {
  const d = S.ov; if (!d) return skeleton();
  const open = d.opps.filter(o => !o.gone && OPEN.includes(o.status) && !o.overlap);
  const pend = (S.actions && S.actions.actions || []).filter(x => x.status === 'pending');
  return `<p class="src">Anything that changes a price or contacts a shopper waits here for a named manager. Email and SMS are OFF: approving records a decision and creates an internal draft only. ${tag(dtag())}</p>
  <div class="kpis k3"><div class="kpi"><span class="k">Waiting</span><b class="v num">${open.length + pend.length}</b><span class="s">${pend.length} drafts · ${open.length} opportunities</span></div><div class="kpi"><span class="k">Your role</span><b class="v">${esc(roleLabel(d.role))}</b><span class="s">${esc((d.roles[d.role] || {}).act ? 'can act on ' + d.roles[d.role].act.map(a => ALABEL[a]).join(', ') : '')}</span></div><div class="kpi"><span class="k">Sent to customers</span><b class="v num">0</b><span class="s">nothing sends without approval</span></div></div>
  ${pend.length ? `<h5 class="sh">Drafts waiting</h5>${pend.map(PR.actionRow).join('')}` : ''}
  <h5 class="sh">Opportunities waiting for a decision <i class="cnt">${open.length}</i></h5>
  <div class="olist">${open.slice(0, S.ui.appMax || 12).map(oppRow).join('') || '<div class="empty sm">Nothing waiting.</div>'}</div>
  ${open.length > (S.ui.appMax || 12) ? `<div class="row" style="justify-content:center;margin-top:12px"><button class="btn pill sm" data-act="amore">Show more</button></div>` : ''}`;
}
ACT.amore = () => { S.ui.appMax = (S.ui.appMax || 12) + 12; repaint(); };

/* ------------------------------------------------------------------ leads */
export function leads() {
  const d = S.ov; if (!d) return skeleton(); const x = d.depts.leads;
  if (!canView('leads') || !x) return `<div class="empty"><b>Leads are not in your role's view</b><p>Switch role to see them.</p></div>`;
  if (!x.connected) return `<div class="empty" data-testid="not-connected"><b>Leads are not connected yet</b><p>Dealer Bot needs <b>${esc(x.needs || 'a lead feed or CSV')}</b>. Nothing is invented until then.</p><button class="btn pill primary sm" data-act="goto" data-k="connect">Connect your store</button></div>`;
  const f = (S.ui.lf = S.ui.lf || 'all');
  const kind = o => o.type === 'lead_hot' ? 'HOT' : o.type === 'lead_at_risk' ? 'AT RISK' : o.type === 'lead_follow_up' ? 'FOLLOW-UP' : 'REACTIVATION';
  const all = d.opps.filter(o => o.dept === 'leads' && !o.gone && (o.lead || o.type === 'lead_reactivation'));
  const list = all.filter(o => f === 'all' || kind(o) === f), r = d.response, c = k => all.filter(o => kind(o) === k).length;
  return `<div class="kpis k3"><div class="kpi"><span class="k">Open lead actions</span><b class="v num">${all.length}</b><span class="s">${tag(dtag())} ${esc(d.lead_source || '')}</span></div>
   <div class="kpi"><span class="k">Median first reply</span><b class="v num">${r.median_sec != null ? Math.round(r.median_sec / 60) + ' min' : '–'}</b><span class="s">${r.n} answered leads · only replies actually sent count</span></div>
   <div class="kpi"><span class="k">Drafts</span><b class="v num">held</b><span class="s">each reply waits for a manager</span></div></div>
  <div class="seg wrapseg" data-testid="lead-filter">${[['all', 'All'], ['HOT', 'Hot'], ['AT RISK', 'At risk'], ['FOLLOW-UP', 'Follow-up'], ['REACTIVATION', 'Reactivation']].map(([k, l]) => `<button class="${f === k ? 'on' : ''}" data-act="lf" data-v="${k}">${l}<i>${k === 'all' ? all.length : c(k)}</i></button>`).join('')}</div>
  <p class="src" style="margin:8px 0">HOT = new and unanswered (≤30 min). AT RISK = unanswered longer. FOLLOW-UP = answered, then quiet for 24 h+. REACTIVATION = 14–90 days old with no outcome. A lead is only “answered” if a reply was actually sent.</p>
  <div class="olist" data-testid="lead-cards">${list.slice(0, S.ui.lmax || 12).map(oppRow).join('') || '<div class="empty sm">No leads in this group.</div>'}</div>
  ${list.length > (S.ui.lmax || 12) ? `<div class="row" style="justify-content:center;margin-top:12px"><button class="btn pill sm" data-act="lmore">Show more</button></div>` : ''}`;
}
ACT.lf = el => { S.ui.lf = el.dataset.v; repaint(); };
ACT.lmore = () => { S.ui.lmax = (S.ui.lmax || 12) + 12; repaint(); };

/* ------------------------------------------------------------------ inventory */
export const inf = () => (S.ui.inf = S.ui.inf || { cond: 'all', cls: 'all', sort: 'age', q: '', max: 18 });
export function inventory() {
  const d = S.ov; if (!d) return skeleton(); if (!canView('inventory')) return `<div class="empty"><b>Inventory is not in your role's view</b></div>`;
  if (!S.inv) return skeleton('Loading units…'); if (S.inv.error) return `<div class="empty"><b>Inventory not available</b><p>${esc(S.inv.error)}</p></div>`;
  const f = inf(); let u = S.inv.units.slice();
  if (f.cond !== 'all') u = u.filter(x => x.cond === f.cond); if (f.cls !== 'all') u = u.filter(x => (x.cls || 'OK') === f.cls);
  if (f.q) u = u.filter(x => (x.name + ' ' + x.stock + ' ' + x.vin).toLowerCase().includes(f.q.toLowerCase()));
  u.sort((a, b) => f.sort === 'age' ? (b.days || 0) - (a.days || 0) : f.sort === 'price' ? (b.price || 0) - (a.price || 0) : f.sort === 'gap' ? (a.gap || 0) - (b.gap || 0) : String(a.name).localeCompare(b.name));
  const aged = S.inv.units.filter(x => (x.days || 0) >= 60).length;
  const cls = ['all', 'LIQUIDATE', 'ACCELERATE', 'MARKET', 'PROTECT GROSS', 'OK'];
  return `<div class="kpis k3"><div class="kpi"><span class="k">Units</span><b class="v num">${S.inv.units.length}</b><span class="s">${tag(S.inv.tag)} read ${esc(ct(S.inv.captured))}</span></div><div class="kpi"><span class="k">Aged 60+ days</span><b class="v num">${aged}</b><span class="s">days since the site's inventory date</span></div><div class="kpi"><span class="k">With rival match</span><b class="v num">${S.inv.units.filter(x => x.rival_price != null).length}</b><span class="s">same-brand comparable unit found</span></div></div>
  <div class="row wrap filters"><div class="seg">${['all', 'new', 'used'].map(k => `<button class="${f.cond === k ? 'on' : ''}" data-act="invf" data-k="cond" data-v="${k}">${k === 'all' ? 'All' : k[0].toUpperCase() + k.slice(1)}</button>`).join('')}</div>
   <select class="inp sm" data-ch="invf" data-k="cls" aria-label="Class">${cls.map(c => `<option value="${c}" ${f.cls === c ? 'selected' : ''}>${c === 'all' ? 'All classes' : c === 'OK' ? 'No flag' : c}</option>`).join('')}</select>
   <select class="inp sm" data-ch="invf" data-k="sort" aria-label="Sort">${[['age', 'Oldest first'], ['gap', 'Biggest rival gap'], ['price', 'Highest price'], ['name', 'Name']].map(([v, l]) => `<option value="${v}" ${f.sort === v ? 'selected' : ''}>${l}</option>`).join('')}</select>
   <input class="inp sm" type="search" placeholder="Search name, stock #, VIN" data-in="invq" value="${esc(f.q)}" aria-label="Search units"></div>
  <p class="src">${u.length} of ${S.inv.units.length} units. ${esc((S.inv.rules || []).join(' '))} Cost only where the dealer entered it. Click a unit to compare prices.</p>
  <div class="vgrid" data-testid="inv-grid">${u.slice(0, f.max).map(x => `<button class="vcardx" data-act="to-unit" data-vin="${esc(x.vin)}" data-testid="veh-card"><b>${esc(x.name)}</b><span class="src">stock ${esc(x.stock)} · ${esc(x.cond)} · ${x.days != null ? x.days + ' days' : 'age unknown'}</span><span class="num p">${x.price != null ? usd(x.price) : 'no price posted'}</span>
    <span class="row wrap" style="gap:6px">${x.cls ? `<span class="pos ${x.cls === 'LIQUIDATE' ? 'above' : x.cls === 'PROTECT GROSS' ? 'below' : 'at'}">${esc(x.cls)}</span>` : ''}${x.rival_price != null ? `<span class="pos ${x.gap < 0 ? 'above' : x.gap > 0 ? 'below' : 'at'}">${x.gap < 0 ? usd(-x.gap) + ' above rival' : x.gap > 0 ? usd(x.gap) + ' below rival' : 'at rival'}</span>` : '<span class="pos none">no rival match</span>'}</span></button>`).join('') || '<div class="empty sm">No units match.</div>'}</div>
  ${u.length > f.max ? `<div class="row" style="justify-content:center;margin-top:12px"><button class="btn pill sm" data-act="invmore">Show ${Math.min(18, u.length - f.max)} more</button></div>` : ''}`;
}
ACT.invf = el => { inf()[el.dataset.k] = el.dataset.v; inf().max = 18; repaint(); };
INP.invf = el => { inf()[el.dataset.k] = el.value; inf().max = 18; repaint(); };
INP.invq = el => { inf().q = el.value; inf().max = 18; repaint(); const i = $('[data-in="invq"]'); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } };
ACT.invmore = () => { inf().max += 18; repaint(); };

/* ------------------------------------------------------------------ specialists */
export function agents() {
  const d = S.ov; if (!d) return skeleton(); const A = d.agents, sel = S.ui.agent && A.find(a => a.id === S.ui.agent);
  const need = A.filter(a => a.status === 'needs data').length, opp = A.filter(a => a.status === 'opportunity detected').length;
  if (sel) { const mine = d.opps.filter(o => o.agent === sel.id && !o.gone);
    return `<button class="btn sm ghost" data-act="agent" data-id="">← All specialists</button><div class="row wrap" style="margin:10px 0"><h4 class="uh">${esc(sel.name)}</h4><span class="pos ${sel.status === 'opportunity detected' ? 'above' : sel.status === 'monitoring' ? 'at' : 'none'}" data-testid="agent-status">${esc(sel.status)}</span>${tag(sel.tag)}</div><p>${esc(sel.role)}</p>
     ${sel.status === 'needs data' ? `<div class="empty sm" data-testid="agent-needs"><b>Needs data</b><p>It needs: <b>${esc(sel.needs)}</b>. Until then it shows no numbers.</p></div>` : ''}
     <div class="cols3"><div><h5 class="sh">Watches</h5><ul class="pts sm">${sel.watches.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div><div><h5 class="sh">Detects</h5><ul class="pts sm">${sel.detects.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div><div><h5 class="sh">Owner</h5><p class="src">Follow-up owner <b>${esc(sel.owner_label)}</b><br>Feeds ${esc(ALABEL[sel.dept] || sel.dept)}<br>Open ${sel.open}${sel.open_value != null ? ` · ${usd(sel.open_value)} ${tag(sel.value_tag)}` : ''}<br>Accept rate <b>${sel.accept_rate == null ? 'no decisions yet' : Math.round(sel.accept_rate * 100) + '% (' + sel.approved + ' of ' + sel.decided + ')'}</b></p></div></div>
     ${how('How this specialist estimates dollars', `<p>${esc(sel.formula)}</p>`)}<h5 class="sh">Findings</h5><div class="olist">${mine.map(oppRow).join('') || `<div class="empty sm">${sel.status === 'needs data' ? 'No findings: needs data.' : 'Monitoring: nothing to report. It raises an opportunity when it sees one.'}</div>`}</div>
     <h5 class="sh">Approval history</h5>${sel.history.length ? `<ul class="pts sm">${sel.history.map(h => `<li>${esc(h.action)}: ${esc(h.title || '')} <span class="src">${esc(ct(h.at))} · ${esc(h.by)}</span></li>`).join('')}</ul>` : '<p class="src">No approvals or rejections recorded for this specialist yet.</p>'}`; }
  const groups = [...new Set(A.map(a => a.group))];
  return `<p class="src">13 specialists. Each watches specific data, finds one kind of opportunity and hands it to a human owner. None acts on its own. ${tag(dtag())}</p>
   <div class="row wrap"><span class="pos above">${opp} opportunity detected</span><span class="pos at">${A.length - opp - need} monitoring</span><span class="pos none">${need} needs data</span></div>
   ${groups.map(g => `<h5 class="sh">${esc(g)}</h5><div class="vgrid" data-testid="agent-roster">${A.filter(a => a.group === g).map(a => `<button class="vcardx" data-act="agent" data-id="${esc(a.id)}" data-testid="agent-${esc(a.id)}"><b>${esc(a.name)}</b><span class="src">${esc(a.role.slice(0, 92))}${a.role.length > 92 ? '…' : ''}</span><span class="row wrap" style="gap:6px"><span class="pos ${a.status === 'opportunity detected' ? 'above' : a.status === 'monitoring' ? 'at' : 'none'}">${esc(a.status)}</span>${a.open ? `<span class="src">${a.open} open</span>` : ''}</span></button>`).join('')}</div>`).join('')}`;
}
ACT.agent = el => { S.ui.agent = el.dataset.id || null; repaint(); };

/* ------------------------------------------------------------------ profit calculator (same storage key as the GM page; every box starts empty) */
const CKEY = 'dealerbot.gm.calc.v1';
const CIDS = [['leads', 'Monthly internet leads', '', 'e.g. from your CRM'], ['resp', 'Current average response time (optional)', 'min', 'not used in the math'], ['appt', 'Appointment set %', '%', ''], ['show', 'Show %', '%', ''], ['close', 'Close %', '%', ''], ['gross', 'Average front + back gross per deal', '$', ''], ['price', 'Dealer Bot monthly price (optional)', '$', 'any number you want to test']];
const CRULES = { leads: [0, 1e6], appt: [0, 100], show: [0, 100], close: [0, 100], gross: [0, 1e6], price: [0, 1e7], resp: [0, 1e5] };
const cparse = v => { if (v == null) return null; const s = String(v).replace(/[$,%\s]/g, ''); if (s === '') return null; return /^-?\d*\.?\d+$/.test(s) ? parseFloat(s) : NaN; };
const cload = () => { try { return JSON.parse(localStorage.getItem(CKEY) || 'null') || { in: {}, scen: {} }; } catch { return { in: {}, scen: {} }; } };
const csave = s => { try { localStorage.setItem(CKEY, JSON.stringify(s)); return true; } catch { return false; } };
const cchain = (l, a, s, c, g) => { const ap = l * a / 100, sh = ap * s / 100, dl = sh * c / 100; return { appts: ap, shows: sh, deals: dl, gross: dl * g }; };
const clamp = x => Math.min(100, Math.max(0, x));
function cbase(Sx) { const v = {}; let ok = true; const bad = []; ['leads', 'appt', 'show', 'close', 'gross', 'price', 'resp'].forEach(id => { const x = cparse(Sx.in[id]); const r = CRULES[id]; const inv = x != null && (isNaN(x) || x < r[0] || x > r[1]); if (inv) bad.push(id); v[id] = inv ? NaN : x; if (['leads', 'appt', 'show', 'close', 'gross'].includes(id) && (x == null || inv)) ok = false; }); return { v, ok, bad }; }
export const calcBase = () => cbase(cload());
export const calcChain = cchain;
export function calc() {
  const C = cload(), d = S.ov, A = d && d.assumptions;
  const fields = CIDS.map(([id, lab, u, hint]) => `<div class="f"><label class="lab" for="c-${id}">${esc(lab)}</label><div class="inwrap">${u === '$' ? '<span class="u">$</span>' : ''}<input class="inp" id="c-${id}" data-in="calc" data-f="${id}" inputmode="decimal" autocomplete="off" value="${esc(C.in[id] ?? '')}" data-testid="calc-${id}" ${u === '$' ? 'style="padding-left:24px"' : ''}>${u === '%' ? '<span class="u r">%</span>' : u === 'min' ? '<span class="u r">min</span>' : ''}</div>${hint ? `<span class="src">${esc(hint)}</span>` : ''}<span class="err" id="c-${id}-e" hidden></span></div>`).join('');
  const scen = [['cons', 'Conservative'], ['base', 'Base'], ['opt', 'Optimistic']].map(([k, l]) => `<div class="scen" data-row="${k}" data-testid="scen-row-${k}"><b>${l}</b>${['appt', 'show', 'close'].map(f => `<div><label class="lab" for="cs-${k}-${f}">Δ ${f === 'appt' ? 'appointment' : f} %</label><input class="inp sm" id="cs-${k}-${f}" inputmode="decimal" data-in="calc-s" data-k="${k}" data-f="${f}" value="${esc((C.scen[k] || {})[f] ?? '')}" placeholder="± pts" data-testid="cs-${k}-${f}"></div>`).join('')}<div class="so"><span class="src">Appts / mo</span><b class="num" data-o="appts">–</b></div><div class="so"><span class="src">Deals / mo</span><b class="num" data-o="deals">–</b></div><div class="so"><span class="src">Extra deals</span><b class="num" data-o="xdeals">–</b></div><div class="so"><span class="src" data-o-h="net">Extra gross</span><b class="num" data-o="xgross">–</b></div></div>`).join('');
  return `<p class="src">Your store's numbers. Every box starts empty: nothing is assumed for you. ${tag('USER INPUT')} Saved in this browser only (same store as the GM page). Nothing is sent anywhere.</p>
  <div class="cgrid calc">${fields}</div>
  <div class="row wrap"><button class="btn pill sm" data-act="calc-clear" data-testid="calc-clear">Clear saved inputs</button><button class="btn pill sm" data-act="calc-copy" data-testid="calc-copy">Copy my summary</button><span class="src" id="calc-saved" role="status">Nothing entered yet.</span></div>
  <div class="calcout" aria-live="polite" data-testid="calc-output"><div id="calc-empty" class="empty sm" data-testid="calc-empty">Fill in leads, appointment %, show %, close % and average gross. Nothing is shown until you do.</div>
   <div id="calc-main" hidden><span class="k">Break-even</span><b class="big num" id="be-val" data-testid="be-val">–</b><p class="src" id="be-exp"></p><dl class="kv" id="kv-base" data-testid="kv-base"></dl><p class="src" id="calc-formula" data-testid="calc-formula"></p></div></div>
  <h5 class="sh">Scenarios <span class="src">you type the improvements (percentage points); nothing is pre-filled</span></h5>${scen}<p class="src" id="scen-note"></p><p class="src" id="scen-empty" data-testid="scen-empty">Enter your baseline first, then type your own assumptions in any row.</p>
  ${A ? `<p class="src" data-testid="calc-engine-now">The Where-is-the-money engine currently uses: average gross ${A.avg_front_gross.value != null ? usd(A.avg_front_gross.value) + ' ' + esc(A.avg_front_gross.tag || '') : 'not set'} · lead-to-sale rate ${A.lead_close_rate_pct.value != null ? A.lead_close_rate_pct.value + '% ' + esc(A.lead_close_rate_pct.tag || '') : 'not set'}.</p>
  <div class="row wrap"><button class="btn pill primary sm" data-act="calc-apply" data-testid="calc-apply" ${isDemo() || S.ov.role !== 'gm' && S.ov.role !== 'gsm' ? 'disabled' : ''}>Use my numbers in the money engine</button><span class="src">${isDemo() ? 'The demo store keeps its own labeled DEMO assumptions so shared demo numbers are never changed by a visitor. Open your own store to apply yours.' : 'Sets average gross and lead-to-sale rate for this store (USER INPUT). Lead value = leads × your rate × your gross. Not a forecast.'}</span></div>` : ''}`;
}
export function calcRefresh() {
  if (!$('#calc-main')) return; const Cx = cload(), { v: b, ok, bad } = cbase(Cx);
  CIDS.forEach(([id]) => { const e = $('#c-' + id + '-e'), i = $('#c-' + id); if (!e) return; const isBad = bad.includes(id); i.setAttribute('aria-invalid', isBad); e.hidden = !isBad; e.textContent = isBad ? (['leads', 'gross', 'price', 'resp'].includes(id) ? 'Enter a number, 0 or more.' : 'Enter a percent from 0 to 100.') : ''; });
  const rows = $$('[data-row]'), out = $('#calc-main'), empty = $('#calc-empty');
  const clr = () => rows.forEach(r => $$('[data-o]', r).forEach(c => { c.textContent = '–'; c.style.color = ''; }));
  if (!ok) { out.hidden = true; empty.hidden = false; $('#scen-empty').hidden = false; $('#scen-note').textContent = ''; clr(); return; }
  empty.hidden = true; out.hidden = false; const base = cchain(b.leads, b.appt, b.show, b.close, b.gross), hp = b.price != null && !isNaN(b.price) && b.price > 0;
  const be = $('#be-val'), ex = $('#be-exp');
  if (!hp) { be.textContent = '–'; ex.textContent = 'Add a monthly price (any number you want to test) to see how many extra deals per month cover it.'; }
  else if (b.gross <= 0) { be.textContent = '–'; ex.textContent = 'Average gross must be above $0 to compute break-even.'; }
  else { const n = b.price / b.gross; be.textContent = num(n, 2) + (Math.abs(n - 1) < .005 ? ' extra deal' : ' extra deals'); const ea = b.show > 0 && b.close > 0 ? n / (b.show / 100 * b.close / 100) : null;
    ex.textContent = `At ${usd(b.gross)} average gross, ${usd(b.price)} a month is covered by ${num(n, 2)} extra deal${Math.abs(n - 1) < .005 ? '' : 's'} a month.` + (ea != null ? ` At your current show and close rates that is about ${num(ea, 1)} extra appointments.` : ''); }
  const kv = [['Appointments / month', num(base.appts, 1)], ['Shows / month', num(base.shows, 1)], ['Deals / month', num(base.deals, 2)], ['Gross / month', usd(base.gross)]];
  if (hp && b.gross > 0 && base.deals > 0) kv.push(['Break-even as a share of your current deals', num(100 * (b.price / b.gross) / base.deals, 1) + '%']);
  $('#kv-base').innerHTML = kv.map(r => `<dt>${r[0]}</dt><dd class="num">${r[1]}</dd>`).join('');
  $('#calc-formula').textContent = `Your math: ${num(b.leads, 0)} leads × ${b.appt}% × ${b.show}% × ${b.close}% = ${num(base.deals, 2)} deals; × ${usd(b.gross)} = ${usd(base.gross)}${hp && b.gross > 0 ? `; ${usd(b.price)} ÷ ${usd(b.gross)} = ${num(b.price / b.gross, 2)} deals` : ''}. Counts gross only, ignoring other costs. Your inputs, not a forecast.`;
  let any = false; const nh = $('[data-o-h]'); $$('[data-o-h]').forEach(h => { h.textContent = hp ? 'Extra gross − price' : 'Extra gross'; });
  rows.forEach(r => { const k = r.dataset.row, dd = {}; let typed = false, isbad = false;
    ['appt', 'show', 'close'].forEach(f => { const t = String((Cx.scen[k] || {})[f] ?? '').trim(); const x = cparse(t); if (t === '') { dd[f] = 0; return; } if (isNaN(x) || x < -100 || x > 100) { isbad = true; return; } dd[f] = x; typed = true; });
    const cells = {}; $$('[data-o]', r).forEach(c => { cells[c.dataset.o] = c; c.style.color = ''; });
    if (isbad || !typed) { Object.values(cells).forEach(c => c.textContent = isbad ? 'check inputs' : '–'); return; } any = true;
    const s = cchain(b.leads, clamp(b.appt + dd.appt), clamp(b.show + dd.show), clamp(b.close + dd.close), b.gross); const xd = s.deals - base.deals, xg = s.gross - base.gross;
    cells.appts.textContent = num(s.appts, 1); cells.deals.textContent = num(s.deals, 1); cells.xdeals.textContent = (xd >= 0 ? '+' : '−') + num(Math.abs(xd), 2); cells.xgross.textContent = usd(hp ? xg - b.price : xg); if (hp) cells.xgross.style.color = xg - b.price >= 0 ? '#9be7b0' : '#ff9d92'; });
  $('#scen-empty').hidden = any; $('#scen-note').textContent = any ? 'Each row applies only the percentage-point changes you typed to your own baseline (rates held between 0% and 100%). These are your assumptions, not results from any dealership, and not a forecast.' : '';
}
INP.calc = el => { const Cx = cload(); Cx.in[el.dataset.f] = el.value; const ok = csave(Cx); const n = $('#calc-saved'); if (n) n.textContent = ok ? 'Saved in this browser only. Nothing is sent anywhere.' : 'Could not save (private mode?). Your numbers still work here.'; calcRefresh(); };
INP['calc-s'] = el => { const Cx = cload(); (Cx.scen[el.dataset.k] = Cx.scen[el.dataset.k] || {})[el.dataset.f] = el.value; csave(Cx); calcRefresh(); };
ACT['calc-clear'] = () => { try { localStorage.removeItem(CKEY); } catch (_) {} repaint(); };
ACT['calc-copy'] = () => { const { v: b, ok } = cbase(cload()); const n = $('#calc-saved'); if (!ok) { n.textContent = 'Fill in the first five boxes to copy a summary.'; return; } const base = cchain(b.leads, b.appt, b.show, b.close, b.gross), hp = b.price > 0;
  const t = `My store’s numbers (my inputs, not a forecast)\nLeads/month: ${b.leads}; appointment set ${b.appt}%; show ${b.show}%; close ${b.close}%; avg front+back gross ${usd(b.gross)}\nBaseline deals/month: ${num(base.deals, 2)}; gross/month: ${usd(base.gross)}${hp && b.gross > 0 ? `\nDealer Bot price tested: ${usd(b.price)}/month; break-even: ${num(b.price / b.gross, 2)} extra deals/month` : ''}`;
  window.__lastCopy = t; if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(() => { n.textContent = 'Summary copied to your clipboard.'; }, () => { n.textContent = 'Copy blocked by the browser.'; }); else n.textContent = 'Copy is not available in this browser.'; };
ACT['calc-apply'] = async () => { const { v: b, ok } = cbase(cload()); if (!ok) return toast('Fill in your baseline first', 'Leads, three percentages and average gross are needed.');
  try { const rate = Math.round(b.appt * b.show * b.close / 100) / 100; await api('engine', 'assumptions', { assumptions: { avg_front_gross: b.gross, lead_close_rate_pct: rate } }); toast('Money engine updated', `Average gross ${usd(b.gross)} and lead-to-sale rate ${rate}% are now used, tagged USER INPUT.`); await after(); } catch (e) { toast('Not saved', errText(e)); } };

/* ------------------------------------------------------------------ proof: five levers, run it now, before/after, proof log */
const LEVERS = [
  { id: 'response', n: 1, name: 'Answer every lead fast', types: ['lead_at_risk'], how: 'Finds leads that have gone quiet or are at risk (nobody has answered or followed up in time) in your lead list.', pl: 'Appointments set → shows → deals → gross, from leads you already paid for.',
    sim: [['dappt', 'Extra appointments set per 100 leads', 'pts'], ['leads', 'Monthly internet leads', ''], ['show', 'Show %', '%'], ['close', 'Close %', '%'], ['gross', 'Average gross per deal', '$']], fx: 'extra deals = leads × (extra appts per 100 ÷ 100) × show% × close%; extra gross = extra deals × average gross',
    calc: v => { const d = v.leads * v.dappt / 100 * v.show / 100 * v.close / 100; return { deals: d, gross: d * v.gross }; } },
  { id: 'price', n: 2, name: 'Watch the price next door', types: ['price_gap', 'price_room'], how: 'Compares your advertised price with same-brand rival listings (matched by model and trim) and shows where you are higher or where there is room.', pl: 'Front-end gross.',
    sim: [['units', 'Units you would reprice', ''], ['per', 'Average price change per unit', '$'], ['pct', 'Share of those that sell as a result', '%']], fx: 'gross change = units × price change per unit × share that sell', calc: v => ({ deals: v.units * v.pct / 100, gross: v.units * v.per * v.pct / 100 }) },
  { id: 'followup', n: 3, name: 'Keep leads from dying', types: ['lead_follow_up', 'lead_reactivation'], how: 'Lists leads due a follow-up and old leads that could be re-opened.', pl: 'Deals from leads already bought; lower lead cost per sold unit.',
    sim: [['leads', 'Monthly internet leads', ''], ['revive', 'Extra leads revived per 100', 'pts'], ['close', 'Close % of revived', '%'], ['gross', 'Average gross per deal', '$']], fx: 'extra deals = leads × (revived per 100 ÷ 100) × close%; extra gross = extra deals × average gross',
    calc: v => { const d = v.leads * v.revive / 100 * v.close / 100; return { deals: d, gross: d * v.gross }; } },
  { id: 'nights', n: 4, name: 'Cover nights and floor rushes', types: ['lead_at_risk', 'lead_follow_up'], night: true, how: 'Shows leads that arrived outside 9 AM to 8 PM Central. Replies to them are drafted at once and held until the send window opens.', pl: 'Appointments from evening and overnight leads.',
    sim: [['leads', 'Monthly internet leads', ''], ['after', 'Share arriving after hours', '%'], ['dappt', 'Extra appointment rate on those', 'pts'], ['show', 'Show %', '%'], ['close', 'Close %', '%'], ['gross', 'Average gross per deal', '$']], fx: 'extra deals = leads × after-hours% × extra appt rate × show% × close%; extra gross = extra deals × average gross',
    calc: v => { const d = v.leads * v.after / 100 * v.dappt / 100 * v.show / 100 * v.close / 100; return { deals: d, gross: d * v.gross }; } },
  { id: 'aging', n: 5, name: 'Spot aging inventory', types: ['aged_accelerate', 'aged_liquidate'], how: 'Flags units past your age threshold using the inventory date on your site or file.', pl: 'Floorplan interest and depreciation on units that sit.',
    sim: [['units', 'Aged units you would move sooner', ''], ['days', 'Days saved per unit', 'days'], ['cost', 'Daily holding cost per unit', '$']], fx: 'holding cost saved = units × days saved × daily holding cost', calc: v => ({ deals: v.units, gross: v.units * v.days * v.cost }) },
];
const simLoad = id => { try { return JSON.parse(localStorage.getItem('dbos.sim.' + id) || '{}'); } catch { return {}; } };
const nightOK = o => o.evidence && o.evidence.received_at && (() => { const h = +new Date(o.evidence.received_at).toLocaleString('en-US', { timeZone: 'America/Chicago', hour: 'numeric', hour12: false }) % 24; return h < 9 || h >= 20; })();
const leverOpps = (d, L) => d.opps.filter(o => !o.gone && L.types.includes(o.type) && (!L.night || nightOK(o)));
function simValues(L) { const Sx = simLoad(L.id), C = cload().in || {}; const v = {}; let ok = true; L.sim.forEach(([k]) => { const shared = ['leads', 'show', 'close', 'gross'].includes(k); const raw = Sx[k] != null && Sx[k] !== '' ? Sx[k] : (shared ? C[k] : ''); const x = cparse(raw); v[k] = x; if (x == null || isNaN(x) || x < 0) ok = false; }); return { v, ok }; }
function simOut(L) {
  const { v, ok } = simValues(L); if (!ok) return `<div class="empty sm" data-testid="sim-empty-${L.id}">Fill every box with your own numbers. Nothing is filled in for you (shared boxes read from the calculator).</div>`;
  const r = L.calc(v);
  return `<dl class="kv" data-testid="sim-out-${L.id}"><dt>Before</dt><dd>Your current numbers, unchanged</dd><dt>After (what-if)</dt><dd class="num"><b>${num(r.deals, 2)}</b> ${L.id === 'aging' ? 'units moved sooner' : 'extra deals per month'}</dd><dt>${L.id === 'aging' ? 'Holding cost saved' : 'Gross change'}</dt><dd class="num"><b>${usd(r.gross)}</b> per month ${tag('USER INPUT')}</dd></dl><p class="src" data-testid="sim-formula-${L.id}">Formula: ${esc(L.fx)}. A what-if on your own inputs, not a forecast. No result is claimed.</p>`;
}
function proofLog(d, L) {
  const rows = d.opps.filter(o => L.types.includes(o.type) && !o.gone && !OPEN.includes(o.status));
  if (!rows.length) return '<div class="empty sm" data-testid="plog-empty">Empty until real data exists: no opportunity of this kind has been actioned yet.</div>';
  return `<div class="plog" data-testid="plog">${rows.map(o => `<div class="pl"><b>${esc(o.title)}</b><span class="src">Action: ${esc(stLabel(o.status))}${o.decision ? ' · ' + esc(o.decision.by || '') : ''} ${esc(o.decision && o.decision.at ? ct(o.decision.at) : '')}</span><span class="num">Result: ${o.result && (o.result.usd != null || o.result.result_usd != null) ? usd(o.result.usd ?? o.result.result_usd) + ' ' + '<span class="tg tg-user-input">USER INPUT</span>' : 'no result recorded yet'}</span></div>`).join('')}</div><p class="src">Shows what was decided and what the manager recorded afterwards. It does not claim the action caused any result.</p>`;
}
function leverCard(d, L) {
  const Sx = simLoad(L.id), run = S.ui.run && S.ui.run[L.id], open = S.ui.lever === L.id;
  const fields = L.sim.map(([k, lab, u]) => { const shared = ['leads', 'show', 'close', 'gross'].includes(k); const val = Sx[k] != null ? Sx[k] : (shared ? ((cload().in || {})[k] || '') : ''); return `<div class="f"><label class="lab" for="sim-${L.id}-${k}">${esc(lab)}</label><div class="inwrap">${u === '$' ? '<span class="u">$</span>' : ''}<input class="inp" id="sim-${L.id}-${k}" inputmode="decimal" value="${esc(val)}" data-in="sim" data-lever="${L.id}" data-k="${k}" data-testid="sim-${L.id}-${k}" ${u === '$' ? 'style="padding-left:24px"' : ''}></div></div>`; }).join('');
  const val = run ? run.rows.reduce((s, o) => s + (o.value || 0), 0) : 0;
  return `<article class="lever${open ? ' open' : ''}" data-testid="lever-${L.id}" id="lever-${L.id}"><button class="lhead" data-act="lever" data-id="${L.id}" aria-expanded="${open}"><span class="ln">${L.n}</span><b>${esc(L.name)}</b><span class="src">${leverOpps(d, L).length} found now</span></button>
   ${open ? `<div class="lbody"><p class="src"><b>How it works:</b> ${esc(L.how)} <b>Where it shows in your P&amp;L:</b> ${esc(L.pl)}</p>
   <div class="row wrap"><button class="btn pill primary sm" data-act="run" data-id="${L.id}" data-testid="run-${L.id}">${run ? 'Run it again' : 'Run it now'}</button></div>
   <div id="run-out-${L.id}" aria-live="polite" data-testid="run-out-${L.id}">${run ? `<p data-testid="run-sum-${L.id}"><b>${run.rows.length}</b> ${run.rows.length === 1 ? 'opportunity' : 'opportunities'} found at ${esc(ct(run.at))} on ${isDemo() ? 'the DEMO store' : 'your store'}${run.rows.length ? `, estimated exposure <b>${usd(val)}</b> ${tag('ESTIMATED')}` : ''}.</p>
     ${run.rows.length ? `<div class="olist" data-testid="run-rows-${L.id}">${run.rows.slice(0, 8).map(oppRow).join('')}</div>${run.rows.length > 8 ? `<p class="src">Showing 8 of ${run.rows.length}.</p>` : ''}` : `<p class="src">${L.night ? 'No leads outside 9 AM to 8 PM Central in the current list.' : 'None right now. That may mean nothing is wrong, or that the data this lever needs is not loaded yet.'}</p>`}` : '<p class="src">Press “Run it now” to run the engine on current data and see the rows behind every count.</p>'}</div>
   <h5 class="sh">Before / after on your own numbers ${tag('USER INPUT')}</h5><div class="cgrid">${fields}</div><div id="sim-res-${L.id}">${simOut(L)}</div>
   <h5 class="sh">Proof log: opportunity → action → result</h5>${proofLog(d, L)}</div>` : ''}</article>`;
}
export function proof() {
  const d = S.ov; if (!d) return skeleton(); const M = S.money && !S.money.error ? S.money : null, cb = cbase(cload()), base = cb.ok ? cchain(cb.v.leads, cb.v.appt, cb.v.show, cb.v.close, cb.v.gross) : null;
  const all = Object.values(d.scoreboard), Sx = k => all.reduce((a, s) => a + (s[k] || 0), 0);
  const tg = isDemo() ? 'DEMO' : 'MEASURED';
  return `<p class="src">Run each lever on real data, test it on your own numbers and keep a log. No result is claimed until it exists.</p>
  <div class="levers" data-testid="levers">${LEVERS.map(L => leverCard(d, L)).join('')}</div>
  <h5 class="sh">Pilot proof report <button class="btn sm pill" data-act="print" style="margin-left:8px">Print or save as PDF</button></h5>
  <div class="report" data-testid="proof-report"><p class="src"><b>${esc(d.tenant.name)}</b> · prepared ${esc(ct(new Date().toISOString()))}${isDemo() ? ' · <b>DEMO store, fictional data</b>' : ''}</p>
   <div class="rt"><div class="rh"><span></span><b>Your baseline</b><b>Measured in Dealer Bot</b></div>
    <div><span>Leads</span><span>${cb.ok ? num(cb.v.leads, 0) + ' per month ' + tag('USER INPUT') : 'not entered'}</span><span>${M && M.leads ? M.leads.received + ' (last 30 days) ' + tag(tg) : 'not connected'}</span></div>
    <div><span>Median first reply</span><span>${cb.v && cb.v.resp != null && !isNaN(cb.v.resp) ? num(cb.v.resp, 1) + ' min ' + tag('USER INPUT') : 'not entered'}</span><span>${M && M.response && M.response.median_sec != null ? Math.round(M.response.median_sec / 60) + ' min (n=' + M.response.n + ') ' + tag(tg) : 'not enough replies'}</span></div>
    <div><span>Deals sold</span><span>${base ? num(base.deals, 1) + ' per month (from your funnel) ' + tag('USER INPUT') : 'not entered'}</span><span>${M && M.deals && M.deals.sold != null ? num(M.deals.sold, 0) + ' (last 30 days) ' + tag(tg) : 'import your Sold Log'}</span></div>
    <div><span>Gross</span><span>${base ? usd(base.gross) + ' per month ' + tag('USER INPUT') : 'not entered'}</span><span>${M && M.deals && M.deals.gross_total != null ? usd(M.deals.gross_total) + ' (last 30 days) ' + tag(tg) : 'import your Sold Log'}</span></div>
    <div><span>Opportunities found / actioned</span><span>–</span><span>${Sx('found')} found, ${Sx('actioned')} actioned, ${Sx('results_entered')} with a result entered ${tag('MEASURED')}</span></div>
    <div><span>Results the manager recorded</span><span>–</span><span>${Sx('results_entered') ? usd(Sx('result_usd')) + ' ' + tag('USER INPUT') : 'none recorded yet'}</span></div></div>
   <p class="src">Tags: USER INPUT typed by the dealer · MEASURED counted from imported data · ESTIMATED formula on the item · DEMO fictional. Email and SMS are OFF; nothing was sent to a customer.</p></div>`;
}
ACT.lever = el => { S.ui.lever = S.ui.lever === el.dataset.id ? null : el.dataset.id; repaint(); };
ACT.run = async el => { const L = LEVERS.find(x => x.id === el.dataset.id); el.disabled = true; el.textContent = 'Running…'; invalidate('ov'); try { await loadOv(true); } catch (_) {} S.ui.run = S.ui.run || {}; S.ui.run[L.id] = { at: new Date().toISOString(), rows: leverOpps(S.ov, L) }; repaint(); };
INP.sim = el => { const Sx = simLoad(el.dataset.lever); Sx[el.dataset.k] = el.value; try { localStorage.setItem('dbos.sim.' + el.dataset.lever, JSON.stringify(Sx)); } catch (_) {} const L = LEVERS.find(x => x.id === el.dataset.lever); const o = $('#sim-res-' + L.id); if (o) o.innerHTML = simOut(L); };
ACT.print = () => window.print();
export const initPanel = { calc: calcRefresh };
