// Competitor Pricing: market table, unit detail, per-rival view, what-if, drafts, alerts. Every number comes from the server or is typed by the dealer.
import { S, ACT, INP, SUB, $, $$, esc, stk, isReview, usd, usdS, num, ct, ago, tag, toast, api, errText, isDemo, canAct, invalidate, loadOv, loadAn, loadInv, loadEvents, loadActions, loadRules, repaint, tabsHtml, how, skeleton, isGM } from './core.js?v=3p2';

const POS = { higher: ['Above market', 'above'], lower: ['Below market', 'below'], at_market: ['At market', 'at'], no_comp: ['No rival match', 'none'], no_price: ['No price posted', 'none'], not_comparable: ['Not a match (options differ)', 'none'], unverified: ["No sticker — can't verify", 'none'] };
const ACTION = { match: 'Match the rival', split: 'Split the difference', hold: 'Hold price', raise: 'Room to raise', review: 'Review first', none: 'No comparison' };
export const pf = () => (S.ui.pf = S.ui.pf || { cond: 'all', pos: 'all', rival: 'all', model: 'all', q: '', sort: 'gap', dir: -1, days: '', max: 30 });
const dtag = () => (isDemo() ? 'DEMO' : 'ACTUAL');

function info(r) {
  const gapYou = r.gap == null ? null : -r.gap;                           // you − rival (positive = you are above)
  const rivalPrice = r.gap == null || r.price == null ? null : r.price + r.gap;
  const rival = (r.opp && r.opp.decisive_name) || (r.cheapest && r.cheapest.name) || null;
  const rid = (r.opp && r.opp.decisive_cid) || (r.cheapest && r.cheapest.cid) || null;
  return { gapYou, pct: gapYou != null && r.price ? 100 * gapYou / r.price : null, rivalPrice, rival, rid };
}
const cleanRival = n => String(n || '').replace(/ \(fictional\)$/, '');
const modelOf = r => `${r.make} ${r.model}`;
function invUnit(vin) { return S.inv && S.inv.units ? S.inv.units.find(u => u.vin === vin) : null; }
function costOf(r) {
  const c = r.cost || {}; const iu = invUnit(r.vin);
  if (c.cost != null) return { cost: c.cost, floor: c.floor, holdback: c.holdback || 0, tag: 'USER INPUT', entered: true };
  if (iu && iu.cost != null) return { cost: iu.cost, floor: c.floor, holdback: 0, tag: iu.cost_tag || 'USER INPUT', entered: false, assumed: !!iu.cost_assumed };
  return { cost: null, floor: c.floor, holdback: 0, tag: null };
}
const gross = (price, c) => c.cost == null ? null : price - (c.cost - (c.holdback || 0));

export async function loadPrefs(force) { if (S.pp && !force) return S.pp; try { S.pp = await api('dbx', 'price-prefs'); } catch (_) {} return S.pp; }
export async function load(force) {
  const res = await Promise.allSettled([loadOv(force), loadAn(force), loadInv(force), loadActions(force), loadEvents(force), loadRules(force), loadPrefs(force)]);
  if (res[1].status === 'rejected') throw res[1].reason;
}

function summary(a) {
  const rows = a.rows, cmp = rows.filter(r => ['higher', 'lower', 'at_market'].includes(r.position));
  const n = k => rows.filter(r => r.position === k).length;
  const gaps = cmp.map(r => info(r)); const avg = gaps.length ? gaps.reduce((s, g) => s + g.gapYou, 0) / gaps.length : null;
  const avgp = gaps.length ? gaps.reduce((s, g) => s + g.pct, 0) / gaps.length : null;
  return { total: rows.length, above: n('higher'), below: n('lower'), at: n('at_market'), none: n('no_comp') + n('no_price'), avg, avgp, cmp: cmp.length };
}
function oldest(a) { const s = (a.stores || []).map(x => x.captured_at).filter(Boolean).sort(); return { old: s[0], new: s[s.length - 1] }; }

function head(a) {
  const m = summary(a), o = oldest(a), fr = S.ov && S.ov.freshness;
  const cell = (k, v, sub) => `<div class="kpi"><span class="k">${k}</span><b class="v num">${v}</b><span class="s">${sub}</span></div>`;
  return `<div class="kpis" data-testid="market-summary">
    ${cell('Above market', m.above, `of ${m.cmp} compared`)}${cell('At market', m.at, 'inside your tolerance')}${cell('Below market', m.below, 'room to hold or raise')}
    ${cell('Average gap', m.avg == null ? '–' : usdS(m.avg), m.avgp == null ? '' : `${m.avgp > 0 ? '+' : ''}${num(m.avgp, 1)}% of your price (+ = you are higher)`)}</div>
    <div class="row wrap src-row">${tag(dtag())}<span class="src">Source: ${isDemo() ? 'simulated dealer sites (fictional)' : 'your dealer site and each rival\'s public site'} · read ${esc(ct(o.new))} (${esc(ago(o.new))}). Gap = rival price − your price, shown here as you − rival.</span></div>
    <div class="row wrap" style="margin-top:10px"><button class="btn sm pill" data-act="check" data-testid="check-rivals" ${canAct('pricing') ? '' : 'disabled title="Your role cannot start a rival check"'}>Check rivals now</button>
      <span class="src" data-testid="last-checked">Last checked ${esc(ct(o.new))} · next read expected ${esc(fr && fr.next_expected ? ct(fr.next_expected) : 'unknown')}</span></div>
    <p class="src" style="margin-top:6px">${esc(fr ? fr.cadence_note : 'Prices are re-read about every 6 hours, not in real time.')}${isDemo() ? ' On the DEMO store the check regenerates simulated prices (limited to once every 30 minutes).' : ''}</p>`;
}

function filtered(a) {
  const f = pf(); let rows = a.rows.map(r => ({ r, i: info(r) }));
  if (f.cond !== 'all') rows = rows.filter(x => x.r.cond === f.cond);
  if (f.pos !== 'all') rows = rows.filter(x => x.r.position === f.pos);
  if (f.model !== 'all') rows = rows.filter(x => modelOf(x.r) === f.model);
  if (f.rival !== 'all') rows = rows.filter(x => x.r.comps.some(c => c.cid === f.rival && c.state === 'compared'));
  if (f.days !== '' && !isNaN(+f.days)) rows = rows.filter(x => (x.r.days || 0) >= +f.days);
  if (f.q) { const q = f.q.toLowerCase(); rows = rows.filter(x => `${x.r.name} ${x.r.stock} ${x.r.vin}`.toLowerCase().includes(q)); }
  const key = { unit: x => x.r.name, days: x => x.r.days ?? -1, price: x => x.r.price ?? -1, rival: x => x.i.rivalPrice ?? -1, gap: x => x.i.gapYou ?? -1e9, pct: x => x.i.pct ?? -1e9 }[f.sort] || (x => x.i.gapYou ?? -1e9);
  rows.sort((p, q) => { const a1 = key(p), b1 = key(q); return (typeof a1 === 'string' ? a1.localeCompare(b1) : a1 - b1) * f.dir; });
  return rows;
}
const th = (k, l, cls = '') => { const f = pf(); const on = f.sort === k; return `<th class="${cls}" aria-sort="${on ? (f.dir > 0 ? 'ascending' : 'descending') : 'none'}"><button class="thb${on ? ' on' : ''}" data-act="sort" data-k="${k}">${l}<i>${on ? (f.dir > 0 ? '↑' : '↓') : ''}</i></button></th>`; };

function marketTab(a) {
  const f = pf(); const rows = filtered(a);
  const models = [...new Set(a.rows.map(modelOf))].sort();
  const rivals = (a.stores || []).filter(s => s.id !== 'own');
  const sel = (id, k, opts) => `<select class="inp sm" id="${id}" data-ch="pf" data-k="${k}" aria-label="${esc(id)}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${String(f[k]) === String(v) ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  const shown = rows.slice(0, f.max);
  return `<div class="row wrap filters" data-testid="market-filters">
    <div class="seg">${[['all', 'All'], ['new', 'New'], ['used', 'Used']].map(([v, l]) => `<button class="${f.cond === v ? 'on' : ''}" data-act="pf" data-k="cond" data-v="${v}">${l}</button>`).join('')}</div>
    ${sel('pf-pos', 'pos', [['all', 'All positions'], ['higher', 'Above market'], ['at_market', 'At market'], ['lower', 'Below market'], ['no_comp', 'No rival match']])}
    ${sel('pf-model', 'model', [['all', 'All models'], ...models.map(m => [m, m])])}
    ${sel('pf-rival', 'rival', [['all', 'Any rival'], ...rivals.map(s => [s.id, cleanRival(s.name)])])}
    <input class="inp sm" id="pf-days" inputmode="numeric" placeholder="Days on lot ≥" style="width:130px" data-in="pf-days" value="${esc(f.days)}" aria-label="Minimum days on lot">
    <input class="inp sm" id="pf-q" type="search" placeholder="Search name, stock #, VIN" data-in="pf-q" value="${esc(f.q)}" aria-label="Search units" style="min-width:190px">
  </div>
  <p class="src" style="margin:8px 0" data-testid="market-count">${rows.length} of ${a.rows.length} units. Click a unit to compare it with every rival, see its price history and test a price. Gap = you − rival: positive means you are higher.</p>
  <div class="tblwrap"><table class="tbl" data-testid="market-table"><thead><tr>${th('unit', 'Unit')}${th('days', 'Days on lot', 'r')}${th('price', 'Your price', 'r')}${th('rival', 'Best rival price', 'r')}${th('gap', 'Gap $', 'r')}${th('pct', 'Gap %', 'r')}<th>Position</th></tr></thead>
   <tbody>${shown.map(({ r, i }) => { const p = POS[r.position] || POS.no_comp;
    return `<tr tabindex="0" data-act="unit" data-vin="${esc(r.vin)}" data-testid="market-row"><td><b>${esc(r.name)}</b><span class="src">${esc(r.cond)} · ${stk(r.stock, r.vin)}${i.rival ? ' · vs ' + esc(cleanRival(i.rival)) : ''}</span></td><td class="r num">${r.days ?? '–'}</td><td class="r num">${usd(r.price)}</td>
     <td class="r num">${i.rivalPrice != null ? usd(i.rivalPrice) : '–'}</td><td class="r num gap-${p[1]}">${i.gapYou != null ? usdS(i.gapYou) : '–'}</td><td class="r num gap-${p[1]}">${i.pct != null ? (i.pct > 0 ? '+' : '') + num(i.pct, 1) + '%' : '–'}</td><td><span class="pos ${p[1]}">${p[0]}</span></td></tr>`; }).join('') || `<tr><td colspan="7"><div class="empty">No units match these filters.</div></td></tr>`}</tbody></table></div>
  ${rows.length > shown.length ? `<div class="row" style="justify-content:center;margin-top:14px"><button class="btn pill sm" data-act="more">Show ${Math.min(30, rows.length - shown.length)} more</button></div>` : ''}`;
}

/* ------------------------------------------------------------------ price history chart (only captured points) */
function series(r) {
  const out = [{ id: 'own', label: 'You', pts: (r.history || []).map(h => [h.at, h.price]), cls: 'own' }];
  r.comps.filter(c => c.ref).forEach((c, k) => out.push({ id: c.cid, label: cleanRival(c.name), pts: ((c.ref.history) || []).map(h => [h.at, h.price]), cls: 'r' + (k % 3) }));
  return out;
}
function chart(list, what) {
  const all = list.flatMap(s => s.pts.map(p => ({ t: +new Date(p[0]), v: p[1], s })));
  if (!all.length) return `<div class="empty sm">No price reads have been captured for this unit yet.</div>`;
  const W = 640, H = 230, L = 62, R = 18, T = 16, B = 34;
  let t0 = Math.min(...all.map(p => p.t)), t1 = Math.max(...all.map(p => p.t)); if (t1 - t0 < 3600e3) { t0 -= 12 * 3600e3; t1 += 12 * 3600e3; }
  let v0 = Math.min(...all.map(p => p.v)), v1 = Math.max(...all.map(p => p.v)); const pad = Math.max(200, (v1 - v0) * 0.15); v0 -= pad; v1 += pad;
  const X = t => L + (t - t0) / (t1 - t0) * (W - L - R), Y = v => T + (1 - (v - v0) / (v1 - v0)) * (H - T - B);
  const grid = [0, 1, 2, 3].map(i => { const v = v0 + (v1 - v0) * i / 3; return `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="gl"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" class="ax">${usd(v)}</text>`; }).join('');
  const xt = [0, 1, 2].map(i => { const t = t0 + (t1 - t0) * i / 2; return `<text x="${X(t)}" y="${H - 10}" text-anchor="${i === 0 ? 'start' : i === 2 ? 'end' : 'middle'}" class="ax">${new Date(t).toLocaleDateString('en-US', { timeZone: 'America/Chicago', month: 'short', day: 'numeric' })}</text>`; }).join('');
  const lines = list.map(s => { const p = s.pts.slice().sort((a, b) => new Date(a[0]) - new Date(b[0])); if (p.length < 2) return '';
    let d = ''; p.forEach((q, i) => { const x = X(+new Date(q[0])), y = Y(q[1]); d += i ? `H${x}V${y}` : `M${x} ${y}`; }); d += `H${W - R}`; return `<path d="${d}" class="ln ${s.cls}"/>`; }).join('');
  const dots = all.map(p => `<circle class="pt ${p.s.cls}" tabindex="0" cx="${X(p.t)}" cy="${Y(p.v)}" r="5" data-tip="${esc(`${p.s.label}: ${usd(p.v)} · read ${ct(new Date(p.t).toISOString())}`)}"/>`).join('');
  return `<div class="chart" data-testid="price-chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(what)}">${grid}${xt}${lines}${dots}</svg><div class="chart-tip" aria-live="polite">Hover or focus a point for its value and read time.</div>
    <div class="legend">${list.map(s => `<span><i class="sw ${s.cls}"></i>${esc(s.label)} <em>${s.pts.length} read${s.pts.length === 1 ? '' : 's'}</em></span>`).join('')}</div></div>`;
}
function gapTrend(r) {
  const own = (r.history || []).map(h => [+new Date(h.at), h.price]).sort((a, b) => a[0] - b[0]);
  const best = r.comps.find(c => c.cid === ((r.opp && r.opp.decisive_cid) || (r.cheapest && r.cheapest.cid))) || r.comps[0];
  const rv = best && best.ref ? (best.ref.history || []).map(h => [+new Date(h.at), h.price]).sort((a, b) => a[0] - b[0]) : [];
  const times = [...new Set([...own, ...rv].map(p => p[0]))].sort((a, b) => a - b);
  const at = (arr, t) => { let v = null; for (const p of arr) if (p[0] <= t) v = p[1]; return v; };
  const pts = times.map(t => ({ t, o: at(own, t), v: at(rv, t) })).filter(p => p.o != null && p.v != null);
  if (pts.length < 2) return `<p class="src" data-testid="gap-trend">Gap trend: ${pts.length ? `one capture so far (${usdS(pts[0].o - pts[0].v)} you − ${esc(cleanRival(best.name))} at ${esc(ct(new Date(pts[0].t).toISOString()))})` : 'no capture where both units were read'}. A trend line needs at least two captures of both units; it builds with each sync. Nothing is back-filled.</p>`;
  return `<p class="src" data-testid="gap-trend">Gap trend vs ${esc(cleanRival(best.name))} (you − rival, each price carried forward from its last read): ${pts.map(p => `${usdS(p.o - p.v)} on ${new Date(p.t).toLocaleDateString('en-US', { timeZone: 'America/Chicago', month: 'short', day: 'numeric' })}`).join(' → ')}</p>`;
}

/* ------------------------------------------------------------------ unit detail */
function oppFor(r) { return S.ov && S.ov.opps.find(o => o.unit && o.unit.vin === r.vin && ['price_gap', 'price_room'].includes(o.type) && !o.gone); }
function unitDetail(a) {
  const r = a.rows.find(x => x.vin === S.ui.unit); if (!r) return `<div class="empty">That unit is no longer in the latest read.</div><button class="btn sm" data-act="back">Back to the market</button>`;
  const i = info(r), c = costOf(r), p = POS[r.position] || POS.no_comp, opp = oppFor(r);
  const drafts = (S.actions && S.actions.actions || []).filter(x => x.vin === r.vin);
  const comps = r.comps.map(cp => { const ref = cp.ref, low = cp.lowest; const g = cp.state === 'compared' ? (cp.gap_used != null ? -cp.gap_used : null) : null;
    return `<div class="rival-card" data-testid="rival-compare"><div class="row wrap"><b>${esc(cleanRival(cp.name))}</b>${cp.state === 'compared' ? `<span class="pos ${g > 0 ? 'above' : g < 0 ? 'below' : 'at'}">${g == null ? '' : g > 0 ? usd(g) + ' above them' : g < 0 ? usd(-g) + ' below them' : 'same price'}</span>` : `<span class="pos none">${esc(cp.state.replace(/_/g, ' '))}</span>`}<span class="src">confidence ${esc(cp.confidence || '–')}${cp.match_type ? ' · ' + esc(cp.match_type) : ''}</span></div>
      ${ref ? `<dl class="kv"><dt>Their price</dt><dd class="num">${usd(ref.price)}</dd><dt>Their unit</dt><dd>${esc(ref.name || '')}</dd><dt>VIN</dt><dd class="mono">${esc(ref.vin || '–')}</dd><dt>Stock #</dt><dd>${ref.stock ? esc(ref.stock) : 'none listed (VIN above)'}</dd>
        <dt>Read</dt><dd>${esc(ct(ref.captured_at))}</dd><dt>Listing</dt><dd>${ref.url ? `<a href="${esc(ref.url)}" target="_blank" rel="noopener noreferrer">Open their listing ↗</a>` : '<span class="src">no link published' + (isDemo() ? ' (fictional rival)' : '') + '</span>'}</dd></dl>` : `<p class="src">No matching unit on their lot.</p>`}
      ${!ref && cp.closest ? `<p class="src">Closest car there: <b title="VIN ${esc(cp.closest.vin || '')}">${stk(cp.closest.stock, cp.closest.vin)}</b> · ${esc(cp.closest.name || '')} · ${usd(cp.closest.price)} · read ${esc(ct(cp.closest.captured_at))}. ${esc(cp.label || (cp.sticker && cp.sticker.label) || '')}: no true gap.</p>${cp.sticker ? diffTable(cp.sticker, r.stock, cp.closest.stock, r.vin, cp.closest.vin) : ''}` : ''}
      ${(cp.flags || []).map(f => `<p class="src">${esc(f.text || '')}</p>`).join('')}
      ${low && low.vin !== (ref && ref.vin) ? `<p class="src">Their lowest same-model unit: ${usd(low.price)} (${stk(low.stock, low.vin)}, VIN <span class="mono">${esc(low.vin || '')}</span>).</p>` : ''}</div>`; }).join('');
  const cheap = r.comps.filter(x => x.state === 'compared' && x.ref).map(x => x.ref.price);
  const lo = Math.round((c.floor != null ? c.floor : Math.min(r.price, ...(cheap.length ? cheap : [r.price])) * 0.96)), hi = Math.round(r.price * 1.04);
  const wi = S.ui.wi && S.ui.wi.vin === r.vin ? S.ui.wi.price : Math.round((i.rivalPrice != null && i.rivalPrice < r.price ? i.rivalPrice : r.price));
  const rec = r.rec || {};
  const oppBtns = opp && canAct('pricing') && ['New', 'Snoozed', 'Expired'].includes(opp.status) ? `<div class="row wrap" style="margin-top:10px"><button class="btn pill primary" data-act="decide" data-id="${esc(opp.id)}" data-a="approve" data-testid="unit-approve">Approve draft</button><button class="btn pill" data-act="mod-open" data-id="${esc(opp.id)}" data-testid="unit-modify">Modify</button><button class="btn pill bad" data-act="rej-open" data-id="${esc(opp.id)}" data-testid="unit-reject">Reject</button></div>
    ${S.ui.decide && S.ui.decide.id === opp.id ? decideForm(opp, r, c) : ''}` : opp ? `<p class="src">Status: <b>${esc(opp.status)}</b>${opp.decision && opp.decision.override && opp.decision.override.target ? ' · recorded price ' + usd(opp.decision.override.target) : ''}. Nothing was sent and nothing on the website changed.</p>` : '<p class="src">No open draft for this unit.</p>';
  return `<button class="btn sm ghost" data-act="back" data-testid="unit-back">← Back to the market</button>
   <div class="row wrap" style="margin:10px 0 2px"><h4 class="uh">${esc(r.name)}</h4><span class="pos ${p[1]}">${p[0]}</span>${tag(dtag())}</div>
   <p class="src"><b style="display:inline">${stk(r.stock, r.vin)}</b> · ${esc(r.cond)} · VIN <span class="mono">${esc(r.vin)}</span> · ${r.days ?? '–'} days on lot (dealer site inventory date${r.inv_date ? ' ' + esc(r.inv_date) : ''}) · read ${esc(ct(r.captured_at))}</p>
   <div class="kpis k3"><div class="kpi"><span class="k">Your price</span><b class="v num">${usd(r.price)}</b><span class="s">MSRP ${r.msrp ? usd(r.msrp) : '–'}</span></div>
     <div class="kpi"><span class="k">Gap vs best rival</span><b class="v num gap-${p[1]}">${i.gapYou != null ? usdS(i.gapYou) : '–'}</b><span class="s">${i.pct != null ? (i.pct > 0 ? '+' : '') + num(i.pct, 1) + '% · ' : ''}${i.rival ? esc(cleanRival(i.rival)) : 'no match'}</span></div>
     <div class="kpi"><span class="k">${r.opp && r.opp.kind === 'room' ? 'Room to raise' : 'Exposure'}</span><b class="v num">${r.opp ? usd(r.opp.dollars) : '–'}</b><span class="s">${r.opp ? tag('ESTIMATED') : 'no gap to price against'}</span></div></div>
   ${how('How is the exposure calculated?', `<p>${esc(a.definitions.gap)}</p><p>Exposure on a unit you price above a matching rival = the gap in dollars (your advertised price − their advertised price). It is what a shopper comparing both listings sees, not profit, not a forecast, and not a claim that a price change would sell the car.</p><p>${esc(a.definitions.new_match)}</p>`)}
   <h5 class="sh">Price history ${tag('ACTUAL')}</h5>
   ${chart(series(r), 'Captured advertised prices over time for this unit and each rival unit')}
   <p class="src">Only prices Dealer Bot actually captured are plotted (source: ${isDemo() ? 'simulated site reads' : 'public website reads'}, timestamps shown on hover). Nothing is estimated or back-filled${(r.history || []).length < 2 ? '; this unit has ' + (r.history || []).length + ' captured read so far, so there is no line yet' : ''}.</p>
   ${gapTrend(r)}
   <h5 class="sh">Your price vs each rival</h5><div class="rgrid">${comps || '<div class="empty sm">No rival units matched.</div>'}</div>
   <h5 class="sh">Test a price <span class="src">what-if, nothing changes until you draft and approve</span></h5>
   <div class="whatif" data-testid="whatif" data-vin="${esc(r.vin)}">
     <div class="row wrap"><label class="lab" for="wi-price">If I set the price to</label><div class="inwrap"><span class="u">$</span><input class="inp" id="wi-price" inputmode="numeric" value="${wi}" data-in="wi" style="padding-left:24px;width:150px" data-testid="wi-price"></div><span class="src">currently ${usd(r.price)}</span></div>
     <input type="range" class="rng" id="wi-range" min="${lo}" max="${hi}" step="5" value="${Math.min(hi, Math.max(lo, wi))}" data-in="wi-r" aria-label="What-if price slider" data-testid="wi-range">
     <div class="ticks">${(r.comps.filter(x => x.ref)).map(x => { const pcn = Math.max(0, Math.min(100, (x.ref.price - lo) / (hi - lo) * 100)); return `<span style="left:${pcn}%" title="${esc(cleanRival(x.name))} ${usd(x.ref.price)}"><i></i><em>${esc(cleanRival(x.name).split(' ').slice(1, 2).join(''))}</em></span>`; }).join('')}</div>
     <div id="wi-out" aria-live="polite">${whatIf(r, wi, c)}</div>
   </div>
   <h5 class="sh">Costs and floor <span class="src">USER INPUT, never guessed</span></h5>${costBlock(r, c)}
   <h5 class="sh">Price-match draft</h5>
   <div class="rec" data-testid="unit-rec"><b>${esc(ACTION[rec.action] || rec.action || 'No draft')}${rec.target ? ' → ' + usd(rec.target) : ''}</b>${rec.change ? `<span class="src"> (${usdS(rec.change)} from today)</span>` : ''}
    <ul class="pts sm">${(rec.reasoning || []).map(w => `<li>${esc(w)}</li>`).join('')}${(rec.guardrails || []).map(w => `<li>Guardrail: ${esc(w)}</li>`).join('')}${rec.blocked_by ? `<li>Blocked: ${esc(rec.blocked_by)}</li>` : ''}</ul>${oppBtns}</div>
   ${drafts.length ? `<h5 class="sh">Drafts for this unit</h5>${drafts.map(actionRow).join('')}` : ''}`;
}
function decideForm(opp, r, c) {
  const d = S.ui.decide;
  if (d.kind === 'reject') return `<form class="mini" data-form="decide"><label class="lab" for="dc-reason">Why reject? (teaches the ranking)</label><input class="inp" id="dc-reason" placeholder="e.g. already matched by phone"><div class="row"><button class="btn pill bad" type="submit" data-testid="confirm-reject">Reject</button><button class="btn pill" type="button" data-act="dc-cancel">Cancel</button></div></form>`;
  return `<form class="mini" data-form="decide"><label class="lab" for="dc-price">Your price for this unit</label><div class="inwrap"><span class="u">$</span><input class="inp" id="dc-price" inputmode="numeric" value="${(opp.target || r.price)}" style="padding-left:24px;width:160px" data-testid="dc-price"></div>
   <p class="src">${c.floor != null ? `Floor ${usd(c.floor)}: the server refuses anything below it.` : 'No floor entered: add one below to guard this unit.'}${c.cost != null ? ` Unit cost ${usd(c.cost)} (${esc(c.tag || '')}).` : ''}</p>
   <div class="row"><button class="btn pill primary" type="submit" data-testid="confirm-modify">Record my price</button><button class="btn pill" type="button" data-act="dc-cancel">Cancel</button></div></form>`;
}
function whatIf(r, price, c) {
  price = Math.round(+price); const i = info(r); const tol = Math.max(S.an.settings.tolerance_abs, r.price * S.an.settings.tolerance_pct / 100);
  if (!price || price < 500) return `<div class="empty sm">Type a price to see what changes.</div>`;
  const rows = r.comps.filter(x => x.ref && x.state === 'compared').map(x => { const g = price - x.ref.price; const before = r.price - x.ref.price; return `<tr><td>${esc(cleanRival(x.name))}</td><td class="r num">${usd(x.ref.price)}</td><td class="r num">${usdS(before)}</td><td class="r num"><b class="${g > tol ? 'gap-above' : g < -tol ? 'gap-below' : 'gap-at'}">${usdS(g)}</b></td><td>${g > tol ? 'still above' : g < -tol ? 'below' : 'at market'}</td></tr>`; }).join('');
  const dec = r.comps.filter(x => x.state === 'compared' && x.ref); const worst = dec.length ? Math.max(...dec.map(x => price - x.ref.price)) : null;
  const floorBad = c.floor != null && price < c.floor, same = price === Math.round(r.price);
  const g0 = gross(r.price, c), g1 = gross(price, c);
  const margin = c.cost == null ? `<p class="src" data-testid="wi-margin">Enter costs to see margin. Dealer Bot does not guess a cost.</p>` : `<p class="num" data-testid="wi-margin">Gross at ${usd(price)}: <b>${usd(g1)}</b> <span class="src">(was ${usd(g0)}; ${g1 - g0 >= 0 ? '+' : '−'}${usd(Math.abs(g1 - g0)).replace('−', '')})</span> ${tag(c.tag)} <span class="src">= price − (cost ${usd(c.cost)} − holdback ${usd(c.holdback || 0)}); advertised price only, excludes taxes, add-ons and F&amp;I</span></p>${g1 < 0 ? '<p class="err">This price is below cost.</p>' : ''}`;
  return `<table class="tbl sm"><thead><tr><th>Rival</th><th class="r">Their price</th><th class="r">Gap now</th><th class="r">Gap at ${usd(price)}</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="5" class="src">No compared rival unit for this car.</td></tr>'}</tbody></table>
   <p class="num" data-testid="wi-exposure">Change: <b>${usdS(price - r.price)}</b> (${num(100 * (price - r.price) / r.price, 1)}%). Exposure to the most aggressive rival: ${worst != null ? `<b>${usd(Math.max(0, worst))}</b>` : '–'} <span class="src">= max(0, your price − their price); was ${r.opp && r.opp.kind === 'at_risk' ? usd(r.opp.dollars) : '$0'}</span> ${tag('ESTIMATED')}</p>
   ${margin}${floorBad ? `<p class="err" data-testid="wi-floor">Below your floor of ${usd(c.floor)}. Dealer Bot will not draft a price under the floor.</p>` : c.floor == null ? '<p class="src">No floor entered for this unit, so nothing guards this price. Add one under Costs and floor.</p>' : `<p class="src">Floor ${usd(c.floor)}: this price is above it.</p>`}
   ${S.an.leads_available && ['higher', 'lower', 'at_market'].includes(r.position) ? `<label class="chk"><input type="checkbox" id="wi-leads"> Also draft follow-ups to leads who asked about this unit (held for approval)</label>` : ''}
   <div class="row wrap"><button class="btn pill primary" data-act="wi-draft" data-testid="wi-draft" ${floorBad || same || !canAct('pricing') ? 'disabled' : ''}>Draft this price for approval</button><span class="src">${same ? 'That is today\'s price.' : 'Creates a draft in the approval queue. Nothing is sent and your website does not change.'}</span></div>`;
}
function costBlock(r, c) {
  const can = canAct('pricing');
  return `<form class="costs" data-form="cost" data-vin="${esc(r.vin)}" data-testid="cost-form"><div class="cgrid">${[['cost', 'Unit cost', c.entered ? c.cost : ''], ['floor', 'Floor (never go below)', c.floor ?? ''], ['holdback', 'Holdback', r.cost && r.cost.holdback != null ? r.cost.holdback : '']].map(([k, l, v]) => `<div><label class="lab" for="co-${k}">${l}</label><div class="inwrap"><span class="u">$</span><input class="inp" id="co-${k}" name="${k}" inputmode="decimal" value="${esc(v)}" style="padding-left:24px" ${can ? '' : 'disabled'}></div></div>`).join('')}</div>
   <div class="row wrap"><button class="btn pill sm" type="submit" ${can ? '' : 'disabled'} data-testid="cost-save">Save for this VIN</button><span class="src">${c.cost != null && !c.entered ? `Showing a ${esc(c.tag || '')} cost of ${usd(c.cost)} until you enter your own. ` : ''}Saved as USER INPUT on this store only.${isDemo() ? ' On the DEMO store it is kept only in your own sandbox.' : ''}</span></div></form>`;
}
const oppStocks = o => { const u = o.unit || {}, e = o.evidence || {}; return `<p class="src" data-testid="opp-stocks">Your car: <b title="VIN ${esc(u.vin || '')}">${stk(u.stock, u.vin)}</b>${e.rival ? ` · Rival car: <b title="VIN ${esc(e.rival_vin || '')}">${esc(cleanRival(e.rival))} · ${stk(e.rival_stock, e.rival_vin)}</b>${e.sticker_match ? ' · Exact window-sticker match' : ''}` : ''}</p>`; };
export function actionRow(x) {
  const st = x.status; const pend = st === 'pending';
  return `<div class="draft" data-testid="draft-row"><div class="row wrap"><b>${esc(x.title)}</b><span class="pill-s ${st}">${esc(st)}</span><span class="src">${esc(ct(x.created_at))}</span></div>
   <p class="src" style="white-space:pre-line">${esc((x.body || '').split('\n\n')[0])}</p>
   <p class="src">Your car: <b>${stk(x.unit && x.unit.stock, x.unit && x.unit.vin || x.vin)}</b>${x.unit && x.unit.name ? ' · ' + esc(x.unit.name) : ''}</p>
   ${x.evidence ? `<p class="src">Evidence: ${esc(cleanRival(x.evidence.competitor || ''))} <b>${stk(x.evidence.competitor_stock, x.evidence.competitor_vin)}</b> ${x.evidence.competitor_price != null ? usd(x.evidence.competitor_price) : ''} read ${esc(ct(x.evidence.captured_at))}</p>` : ''}
   ${pend && canAct('pricing') ? `<div class="row wrap"><button class="btn pill primary sm" data-act="act-approve" data-id="${esc(x.id)}" data-testid="draft-approve">Approve</button><button class="btn pill sm" data-act="act-edit" data-id="${esc(x.id)}">Modify</button><button class="btn pill sm bad" data-act="act-reject" data-id="${esc(x.id)}" data-testid="draft-reject">Reject</button></div>` : ''}
   <p class="src">${esc(x.delivery || 'Internal decision. Nothing is sent.')}</p></div>`;
}

/* ------------------------------------------------------------------ other tabs */
function movesTab() {
  const mv = (S.ov && S.ov.rival_moves) || [];
  return `<p class="src">Price-drop follow-ups: when a rival moves a price on a unit that matches one of yours, the suggested response is drafted here and waits for a manager. ${tag(dtag())}</p>
  ${mv.map(m => `<div class="move" data-testid="rival-move"><div class="row wrap"><b>${esc(cleanRival(m.rival))}</b><span class="pos ${m.kind === 'price_drop' ? 'above' : 'below'}">${m.kind === 'price_drop' ? 'dropped a price' : 'raised a price'}</span><span class="src">${esc(ct(m.at))}</span></div>
    <p class="num"><b style="display:inline">${stk(m.rival_stock, m.rival_vin)}</b> · ${esc(m.rival_unit)}: ${usd(m.from)} → <b style="display:inline">${usd(m.to)}</b> (${usdS(m.delta)}) ${tag(m.tag)}</p><p class="src">${esc(m.source)}</p>
    ${m.units.map(u => `<div class="mu"><div><b>${esc(u.name)}</b> <span class="src">${stk(u.stock, u.vin)} · you ${usd(u.price)}${u.gap != null ? ` · gap ${usdS(-u.gap)} you − rival · confidence ${esc(u.confidence)}` : ' · no true gap'}</span>
      ${u.match_label ? `<div class="src">${esc(u.match_label)}</div>` : ''}<div class="src">${u.blocked ? (u.sticker_match === false ? '' : 'Blocked: ') + esc(u.blocked) : `Draft: ${esc(ACTION[u.action] || u.action)} → <b>${usd(u.target)}</b>. Margin check: ${u.margin_check && u.margin_check.gross_after != null ? `gross after ${usd(u.margin_check.gross_after)} (${esc(u.margin_check.basis)}${isDemo() ? ', DEMO cost' : ''})` : 'enter the unit cost to see margin'}`}</div></div>
      <div class="row wrap">${u.opp_id ? (u.can_act && u.status === 'New' && !u.blocked ? `<button class="btn pill primary sm" data-act="decide" data-id="${esc(u.opp_id)}" data-a="approve" data-testid="move-approve">Approve draft</button><button class="btn pill sm" data-act="unit" data-vin="${esc(u.vin)}">Modify</button><button class="btn pill sm bad" data-act="unit" data-vin="${esc(u.vin)}">Reject</button>` : `<span class="pill-s">${esc(u.status)}</span><button class="btn pill sm" data-act="unit" data-vin="${esc(u.vin)}">Open unit</button>`) : '<span class="src">Below the alert threshold</span>'}</div></div>`).join('')}</div>`).join('') || '<div class="empty">No rival price moves in the stored history yet. They appear here when a sync sees a change.</div>'}`;
}
function rivalsTab(a) {
  const st = (a.stores || []).filter(s => s.id !== 'own');
  return `<p class="src">One row per rival. Each is read from its own public site; ${isDemo() ? 'these rivals are fictional (DEMO).' : 'only same-brand comparisons are made.'}</p>
  ${st.map(s => { const rs = a.rows.map(r => ({ r, c: r.comps.find(c => c.cid === s.id && c.state === 'compared') })).filter(x => x.c);
    const cheaper = rs.filter(x => x.c.gap_used < 0).length, dearer = rs.filter(x => x.c.gap_used > 0).length;
    const avg = rs.length ? rs.reduce((t, x) => t + -x.c.gap_used, 0) / rs.length : null;
    const top = rs.slice().sort((p, q) => p.c.gap_used - q.c.gap_used).slice(0, 5);
    return `<div class="rival-card" data-testid="rival-row"><div class="row wrap"><b>${esc(cleanRival(s.name))}</b><span class="src">${esc(s.site || '')}</span><span class="pill-s ${esc(s.state)}">${esc(s.state)}</span></div>
     <dl class="kv"><dt>Last read</dt><dd>${esc(ct(s.captured_at))} (${esc(ago(s.captured_at))})</dd><dt>Units read</dt><dd class="num">${s.counts && s.counts.total != null ? s.counts.total : '–'}</dd><dt>Compared with yours</dt><dd class="num">${rs.length} units</dd>
      <dt>Cheaper than you on</dt><dd class="num">${cheaper}</dd><dt>More expensive on</dt><dd class="num">${dearer}</dd><dt>Average gap</dt><dd class="num">${avg != null ? usdS(avg) + ' you − them' : '–'} ${tag(dtag())}</dd></dl>
     ${(s.errors || []).length ? `<p class="err">Read problems: ${esc(s.errors.join('; '))}</p>` : ''}
     ${top.length ? `<p class="src">Where you are most above them:</p><div class="row wrap">${top.map(x => `<button class="chipbtn" data-act="unit" data-vin="${esc(x.r.vin)}" title="VIN ${esc(x.r.vin)}">${stk(x.r.stock, x.r.vin)} · ${esc(x.r.name.replace(/^\d{4} /, ''))} ${usdS(-x.c.gap_used)}</button>`).join('')}</div>` : ''}
     <div class="row"><button class="btn pill sm" data-act="rival-filter" data-id="${esc(s.id)}">See every unit vs this rival</button></div></div>`; }).join('') || '<div class="empty">No rivals configured.</div>'}`;
}
function draftsTab() {
  const acts = (S.actions && S.actions.actions) || []; const opps = (S.ov ? S.ov.opps : []).filter(o => ['price_gap', 'price_room'].includes(o.type) && !o.gone);
  const open = opps.filter(o => o.status === 'New'), done = opps.filter(o => o.status !== 'New');
  return `<p class="src">Nothing here is sent or published. Approving records a decision and creates an internal draft; your website never changes by itself.</p>
  <h5 class="sh">Waiting for a manager <i class="cnt">${acts.filter(x => x.status === 'pending').length + open.length}</i></h5>
  ${acts.filter(x => x.status === 'pending').map(actionRow).join('')}
  ${open.slice(0, 12).map(o => `<div class="draft" data-testid="draft-row"><div class="row wrap"><b>${esc(o.title)}</b>${tag(o.value_tag)}</div><p class="src">${esc(o.recommendation)}</p>${oppStocks(o)}<div class="row wrap">${o.can_act && !(o.recommendation || '').startsWith('Blocked') ? `<button class="btn pill primary sm" data-act="decide" data-id="${esc(o.id)}" data-a="approve" data-testid="draft-approve">Approve</button><button class="btn pill sm" data-act="unit" data-vin="${esc(o.unit.vin)}">Modify</button><button class="btn pill sm bad" data-act="unit" data-vin="${esc(o.unit.vin)}">Reject</button>` : '<span class="src">Your role cannot act on pricing.</span>'}<button class="btn pill sm ghost" data-act="unit" data-vin="${esc(o.unit.vin)}">Open unit</button></div></div>`).join('')}
  ${open.length > 12 ? `<p class="src">Showing 12 of ${open.length}; the market table lists every unit.</p>` : ''}
  ${!acts.filter(x => x.status === 'pending').length && !open.length ? '<div class="empty sm">Nothing waiting.</div>' : ''}
  <h5 class="sh">Decided <i class="cnt">${acts.filter(x => x.status !== 'pending').length + done.length}</i></h5>
  ${acts.filter(x => x.status !== 'pending').map(actionRow).join('')}${done.slice(0, 10).map(o => `<div class="draft"><div class="row wrap"><b>${esc(o.title)}</b><span class="pill-s">${esc(o.status)}</span></div>${oppStocks(o)}${o.decision ? `<p class="src">${esc(o.decision.by || '')} · ${esc(ct(o.decision.at))}${o.decision.override && o.decision.override.target ? ' · price ' + usd(o.decision.override.target) : ''}</p>` : ''}</div>`).join('') || (acts.length ? '' : '<div class="empty sm">No decisions recorded yet.</div>')}`;
}
function alertsTab(a) {
  const R = (S.rules && S.rules.rules) || {}; const can = ['gm', 'gsm', 'used_mgr', 'sales_mgr'].includes((S.ov && S.ov.role) || S.role);
  const ev = ((S.events && S.events.events) || []);
  const hit = ev.filter(e => e.kind === 'price_drop' && R.enabled && ((R.drop_abs != null && -e.delta >= R.drop_abs) || (R.drop_pct != null && e.from && 100 * -e.delta / e.from >= R.drop_pct)));
  return `<h5 class="sh">Alert me when a rival drops a price</h5>
  <form class="mini" data-form="rules" data-testid="alert-form"><div class="cgrid"><div><label class="lab" for="ar-abs">By at least ($)</label><div class="inwrap"><span class="u">$</span><input class="inp" id="ar-abs" name="drop_abs" inputmode="decimal" value="${esc(R.drop_abs ?? '')}" style="padding-left:24px" ${can ? '' : 'disabled'}></div></div>
   <div><label class="lab" for="ar-pct">or by at least (%)</label><input class="inp" id="ar-pct" name="drop_pct" inputmode="decimal" value="${esc(R.drop_pct ?? '')}" ${can ? '' : 'disabled'}></div>
   <div><label class="lab" for="ar-on">Alerts</label><select class="inp" id="ar-on" name="enabled" ${can ? '' : 'disabled'}><option value="1" ${R.enabled !== false ? 'selected' : ''}>On (in this app)</option><option value="0" ${R.enabled === false ? 'selected' : ''}>Off</option></select></div></div>
   <div class="row wrap"><button class="btn pill primary sm" type="submit" ${can ? '' : 'disabled title="Your role cannot change alert rules"'} data-testid="alert-save">Save alert rule</button><span class="src">${R.updated_at ? 'Saved ' + esc(ct(R.updated_at)) + ' ' : ''}${tag('USER INPUT')} In-app only: email and SMS are OFF.</span></div></form>
  <h5 class="sh">Would have alerted <i class="cnt">${R.enabled === undefined ? 0 : hit.length}</i></h5>
  ${R.enabled === undefined ? '<div class="empty sm">Save a rule to see which real rival price drops in the last 30 days it would have flagged.</div>' : hit.map(e => `<div class="draft"><div class="row wrap"><b>${esc(cleanRival(e.store))}</b><span class="pos above">dropped ${usd(-e.delta)}</span><span class="src">${esc(ct(e.at))}</span></div><p class="num">${esc(e.name)}: ${usd(e.from)} → <b>${usd(e.to)}</b> ${tag(dtag())}</p><p class="src">Source: ${esc(e.source)} (captured price history).</p></div>`).join('') || '<div class="empty sm">No captured rival drop met this rule in the last 30 days.</div>'}
  <h5 class="sh">Refresh cadence</h5><p class="src">${esc((S.ov && S.ov.freshness && S.ov.freshness.cadence_note) || '')} Rules are checked against real captured changes each time a read finishes. There is no real-time feed.</p>`;
}

/* ------------------------------------------------------------------ entry */
function guide(a) {
  if (isDemo()) return '';
  const own = (a.stores || []).find(s => s.id === 'own'), riv = (a.stores || []).filter(s => s.id !== 'own');
  const ownN = own && own.counts && own.counts.total || 0, rivN = riv.filter(s => s.counts && s.counts.total).length, cmp = a.rows.filter(r => ['higher', 'lower', 'at_market'].includes(r.position)).length;
  if (ownN && rivN && cmp) return '';
  const step = (ok, t, d) => `<li class="gl"><span class="ck ${ok ? 'ok' : ''}" aria-hidden="true">${ok ? '✓' : ''}</span><div class="grow"><b>${esc(t)}</b><span class="src">${esc(d)}</span></div></li>`;
  return `<div class="suc" data-testid="pricing-guide"><b>Set up competitive pricing for your store</b><ol class="gls" style="margin-top:8px">
    ${step(ownN, '1 · Your inventory', ownN ? `${ownN} units loaded.` : 'Add your website (read automatically) or an inventory CSV feed / upload.')}
    ${step(riv.length, '2 · Rival dealer websites', riv.length ? `${riv.length} rival site(s) added.` : 'Add up to 5 same-brand rival dealer websites.')}
    ${step(rivN, '3 · Read the rivals', rivN ? `${rivN} rival site(s) read.` : 'Press “Check rivals now”. Reads take a few minutes (robots.txt and crawl delays are honored).')}
    ${step(cmp, '4 · Compare', cmp ? `${cmp} units compared.` : 'Units are compared on year, make, model and trim. Nothing matches yet' + (ownN && rivN ? ': the rivals may not list the same model/trims, or one side has no posted price.' : '.'))}</ol>
    <div class="row wrap"><button class="btn pill primary sm" data-act="goto-site" data-testid="pricing-guide-connect">Add inventory and rival sites</button></div></div>`;
}

/* ------------------------------------------------------------------ the single price-matching screen (strict window-sticker rule) */
export function diffTable(st, yourStock, rivalStock, yourVin, rivalVin) {
  if (!st) return '';
  const li = i => `<li>${esc(i.text)} <span class="num">${i.price != null ? usd(i.price) : 'no price printed'}</span>${(i.includes || []).length ? `<span class="src">includes ${esc(i.includes.slice(0, 4).join('; '))}${i.includes.length > 4 ? '…' : ''}</span>` : ''}</li>`;
  const pt = st.powertrain || {};
  return `<div class="diff" data-testid="sticker-diff"><div class="diff-h"><b>${esc(st.label || '')}</b>${st.demo ? ' ' + tag('DEMO') : ''}</div>
   <div class="diff-cols"><div><span class="k">Only on yours · ${stk(yourStock, yourVin)}</span><ul>${(st.only_yours || []).map(li).join('') || '<li class="src">nothing extra</li>'}</ul></div>
   <div><span class="k">Only on the rival car · ${stk(rivalStock, rivalVin)}</span><ul>${(st.only_rival || []).map(li).join('') || '<li class="src">nothing extra</li>'}</ul></div></div>
   ${st.status === 'trim_differs' ? `<p class="src">Sticker titles: yours “${esc(st.title_yours || '')}” vs theirs “${esc(st.title_rival || '')}”.</p>` : ''}
   ${st.status === 'powertrain_differs' ? `<p class="src">Engine / transmission: yours ${esc((pt.yours || []).filter(Boolean).join(', '))} vs theirs ${esc((pt.rival || []).filter(Boolean).join(', '))}.</p>` : ''}
   ${st.status === 'model_code_differs' && st.model_code ? `<p class="src">GM model code: yours ${esc(st.model_code.yours)} vs theirs ${esc(st.model_code.rival)}.</p>` : ''}
   ${(st.rpo_only_yours || []).length || (st.rpo_only_rival || []).length ? `<p class="src">Option codes only on yours: ${esc((st.rpo_only_yours || []).join(', ') || '–')} · only on theirs: ${esc((st.rpo_only_rival || []).join(', ') || '–')} (from the label's embedded code list; GM does not print a code per line).</p>` : ''}
   <p class="src">Prices are as printed on each window sticker${st.demo ? ' (DEMO: simulated sticker lines for fictional dealers)' : ''}. Because the cars are not equipped identically, Dealer Bot shows no gap, no discount suggestion and no drive-over count for this pair.</p></div>`;
}
const DRIVE = () => (S.pp && S.pp.drive_gap != null ? +S.pp.drive_gap : 1000);
const youMinus = r => (r.gap == null ? null : -r.gap);
const isDiscount = r => r.position === 'higher' && r.rec && ['match', 'split'].includes(r.rec.action);
const isMarkup = r => r.position === 'lower' && r.rec && r.rec.action === 'raise';
const overDrive = r => r.position === 'higher' && youMinus(r) != null && youMinus(r) > DRIVE();
const TILES = [
  ['all', 'All units', () => true, 'every unit read from your site'],
  ['discount', 'What to discount', isDiscount, 'exact sticker match is cheaper; a lower price is suggested'],
  ['markup', 'What to mark up', isMarkup, 'exact sticker match is pricier; room to raise'],
  ['drive', 'Over the drive-over gap', overDrive, 'you are higher than an exact match by more than your drive-over gap'],
  ['higher', 'Above market', r => r.position === 'higher', 'exact match only'],
  ['at_market', 'At market', r => r.position === 'at_market', 'within your tolerance'],
  ['lower', 'Below market', r => r.position === 'lower', 'exact match only'],
  ['not_comparable', 'Not a match', r => r.position === 'not_comparable', 'closest rival car is equipped differently'],
  ['unverified', "No sticker", r => r.position === 'unverified', "can't verify options"],
];
function exactComps(r) { return r.comps.filter(c => c.state === 'compared' && c.ref).sort((a, b) => a.ref.price - b.ref.price); }
function closestComp(r) { return r.comps.filter(c => c.closest).sort((a, b) => ((a.sticker && a.sticker.differing_lines) ?? 99) - ((b.sticker && b.sticker.differing_lines) ?? 99))[0]; }
function rivalCell(r) {
  const ex = exactComps(r);
  if (ex.length) return ex.slice(0, 3).map(c => { const g = r.price - c.ref.price;
    return `<div class="rv"><b title="VIN ${esc(c.ref.vin || '')}" data-testid="rival-stock">${esc(cleanRival(c.name))} · ${stk(c.ref.stock, c.ref.vin)}</b><span class="num">${usd(c.ref.price)} <em class="gap-${g > 0 ? 'above' : g < 0 ? 'below' : 'at'}">${usdS(g)} you − them</em></span><span class="src">Exact sticker match · read ${esc(ct(c.ref.captured_at || c.captured_at))}</span></div>`; }).join('') + (ex.length > 3 ? `<span class="src">+${ex.length - 3} more exact matches</span>` : '');
  const c = closestComp(r);
  if (!c) return `<span class="src">No same-brand rival car with this year, model and trim.</span>`;
  const lab = c.state === 'no_sticker' ? `No sticker — can't verify${(c.missing || []).length ? ' (missing: ' + esc(c.missing.join(', ')) + ')' : ''}` : esc(c.label || (c.sticker && c.sticker.label) || 'Not a match');
  return `<div class="rv nm"><b title="VIN ${esc(c.closest.vin || '')}" data-testid="rival-stock">Closest: ${esc(cleanRival(c.name))} · ${stk(c.closest.stock, c.closest.vin)}</b><span class="num">${usd(c.closest.price)} <em>no true gap</em></span><span class="src">${lab}</span>
    ${c.sticker ? `<details class="how in" data-stop="1"><summary>Line-by-line difference</summary><div class="hb">${diffTable(c.sticker, r.stock, c.closest.stock, r.vin, c.closest.vin)}</div></details>` : ''}</div>`;
}
function actionCell(r) {
  const rec = r.rec || {}; const opp = oppFor(r); const can = canAct('pricing');
  if (!['higher', 'lower', 'at_market'].includes(r.position)) return `<span class="src">No suggestion: ${r.position === 'unverified' ? 'a window sticker is missing, so options cannot be verified' : r.position === 'not_comparable' ? 'no rival car matches option for option' : 'nothing comparable to price against'}.</span>`;
  const btns = opp && can && ['New', 'Snoozed', 'Expired'].includes(opp.status) && rec.target ? `<div class="row wrap acts"><button class="btn pill primary sm" data-act="decide" data-id="${esc(opp.id)}" data-a="approve" data-testid="flow-approve">Approve</button><button class="btn pill sm" data-act="unit-mod" data-vin="${esc(r.vin)}" data-id="${esc(opp.id)}">Modify</button><button class="btn pill sm bad" data-act="unit-rej" data-vin="${esc(r.vin)}" data-id="${esc(opp.id)}">Reject</button></div>` : opp && opp.status !== 'New' ? `<span class="pill-s">${esc(opp.status)}</span>` : '';
  const fu = isDiscount(r) && can && rec.target ? `<button class="btn pill sm ghost" data-act="flow-fu" data-vin="${esc(r.vin)}" data-testid="flow-followups">Draft shopper follow-ups</button>` : '';
  return `<b>${esc(ACTION[rec.action] || rec.action || 'No draft')}${rec.target ? ' → ' + usd(rec.target) : ''}</b>${rec.change ? `<span class="src">${usdS(rec.change)} from today · ${tag('ESTIMATED')}</span>` : ''}
   ${(rec.guardrails || []).length || rec.blocked_by ? `<ul class="pts sm">${(rec.guardrails || []).map(g => `<li>Guardrail: ${esc(g)}</li>`).join('')}${rec.blocked_by ? `<li>Blocked: ${esc(rec.blocked_by)}</li>` : ''}</ul>` : ''}${btns}${fu}`;
}
function flowFiltered(a) {
  const f = pf(); const T = TILES.find(t => t[0] === (f.tile || 'all')) || TILES[0];
  let rows = a.rows.filter(T[2]);
  if (f.cond !== 'all') rows = rows.filter(r => r.cond === f.cond);
  if (f.model !== 'all') rows = rows.filter(r => modelOf(r) === f.model);
  if (f.q) { const q = f.q.toLowerCase(); rows = rows.filter(r => `${r.name} ${r.stock} ${r.vin}`.toLowerCase().includes(q)); }
  const sk = r => r.position === 'higher' ? 0 : r.position === 'lower' ? 1 : r.position === 'at_market' ? 2 : r.position === 'not_comparable' ? 3 : 4;
  rows.sort((p, q) => sk(p) - sk(q) || (Math.abs(q.gap || 0) - Math.abs(p.gap || 0)));
  if (f.driveFirst !== false) rows.sort((p, q) => (overDrive(q) ? 1 : 0) - (overDrive(p) ? 1 : 0));
  return rows;
}
function driveBox(a) {
  const pp = S.pp || {}; const can = ['gm', 'gsm', 'used_mgr', 'sales_mgr', 'internet_mgr'].includes((S.ov && S.ov.role) || S.role);
  const n = a.rows.filter(overDrive).length; const f = pf();
  return `<div class="drive" data-testid="drive-gap"><div class="row wrap"><b>${esc(pp.label || 'Shopper drive-over gap')}</b>${tag('USER INPUT')}<span class="src">${esc(pp.copy || 'A shopper will drive across town to save this much.')}</span></div>
   <form class="row wrap" data-form="drive" style="margin-top:8px"><div class="inwrap" style="width:150px"><span class="u">$</span><input class="inp" id="drive-gap" name="gap" inputmode="numeric" value="${esc(DRIVE())}" style="padding-left:24px" ${can ? '' : 'disabled'} data-testid="drive-input" aria-label="Shopper drive-over gap in dollars"></div>
    <button class="btn pill sm" type="submit" ${can ? '' : 'disabled title="A manager sets this"'} data-testid="drive-save">Save</button>
    <label class="chk" style="margin:0"><input type="checkbox" data-ch="drive-first" ${f.driveFirst !== false ? 'checked' : ''} data-testid="drive-first"> Show these first</label>
    <button class="chipbtn" type="button" data-act="tile" data-k="drive" data-testid="drive-count"><b>${n}</b> car${n === 1 ? '' : 's'} over it</button></form>
   <p class="src">${esc(pp.note || "Default $1,000 is Ryder Davis's rule of thumb. It is not a statistic or a study. Change it to your own number.")} ${pp.is_default ? 'Currently the default.' : pp.updated_at ? 'Saved ' + esc(ct(pp.updated_at)) + (pp.updated_by ? ' by ' + esc(pp.updated_by) : '') + '.' : ''} Counted only on cars with an exact window-sticker match.</p></div>`;
}
function movesStrip() {
  const mv = ((S.ov && S.ov.rival_moves) || []).slice(0, 8);
  return `<div class="strip-h"><b>Rival moves</b><span class="src">From each rival's public site, re-read about every 6 hours. Not real time.</span></div>
   <div class="mstrip" data-testid="moves-strip">${mv.map(m => { const ex = m.units.filter(u => u.sticker_match).length;
     return `<div class="mcard"><span class="src">${esc(ct(m.at))}</span><b>${esc(cleanRival(m.rival))}</b><span>${stk(m.rival_stock, m.rival_vin)} · ${esc(m.rival_unit)}</span><span class="num">${usd(m.from)} → ${usd(m.to)} <em>${usdS(m.delta)}</em> ${tag(m.tag)}</span>
       <span class="src">Your cars: ${m.units.map(u => `<button class="lnk" data-act="unit" data-vin="${esc(u.vin)}" title="VIN ${esc(u.vin)}">${stk(u.stock, u.vin)}</button>${u.sticker_match ? ' (exact)' : ' (not a match)'}`).join(', ')}</span>
       <span class="src">${ex ? `${ex} exact sticker match${ex === 1 ? '' : 'es'}: response drafted below` : 'No exact sticker match: no suggestion'}</span></div>`; }).join('') || '<div class="empty sm">No rival price moves stored yet. They appear when a read sees a change.</div>'}</div>`;
}
function tiles(a) {
  const f = pf(); const cur = f.tile || 'all';
  return `<div class="tiles" data-testid="market-summary" role="toolbar" aria-label="Filter units">${TILES.map(([k, l, fn, sub]) => { const n = a.rows.filter(fn).length;
    return `<button class="tile${cur === k ? ' on' : ''}${k === 'discount' || k === 'markup' ? ' em' : ''}" data-act="tile" data-k="${k}" data-testid="tile-${k}" aria-pressed="${cur === k}"><span class="k">${esc(l)}</span><b class="num">${n}</b><span class="s">${esc(sub)}</span></button>`; }).join('')}</div>`;
}
function reviewNote(a) {
  const own = (a.stores || []).find(s => s.id === 'own') || {}, riv = (a.stores || []).filter(s => s.id !== 'own');
  const st = (S.ov && S.ov.tenant) || {};
  return `<div class="review-note" role="note" data-testid="review-note"><b>${esc(st.review_label || 'Private review view')} · real store, not the public demo</b>
   <span class="src">Ours (connected store): <b style="display:inline" data-testid="review-ours">${esc(own.name || a.tenant.name)}</b>${own.site ? ' · ' + esc(own.site) : ''} · listed prices read ${esc(ct(own.captured_at))} ${tag('ACTUAL')}</span>
   <span class="src">Same-brand rival: ${riv.map(r => `<b style="display:inline" data-testid="review-rival">${esc(cleanRival(r.name))}</b>${r.site ? ' · ' + esc(r.site) : ''} · read ${esc(ct(r.captured_at))}`).join('; ')} ${tag('ACTUAL')}</span>
   <span class="src">Prices are the listed prices each dealer's public website showed at those read times. Window stickers come only from each listing's own window-sticker link (cached per VIN). Dealer Bot is not signed in to this store's CRM, DMS or vAuto, so lead and CRM areas show nothing for it. Drafts never send; a manager approves; email and SMS are OFF.</span></div>`;
}
function flow(a) {
  const f = pf(); const rows = flowFiltered(a); const shown = rows.slice(0, f.max);
  const models = [...new Set(a.rows.map(modelOf))].sort(); const o = oldest(a);
  const demo = isDemo();
  const T = TILES.find(t => t[0] === (f.tile || 'all')) || TILES[0];
  return `${demo ? `<div class="demo-note" role="note" data-testid="demo-note"><b>These are DEMO numbers from simulated, fictional dealer sites, not real dealer data. Connect your store to see your real comparison.</b><span class="src">The window-sticker lines on the DEMO store are simulated too (marked DEMO). <button class="lnk" data-open="onboarding">Connect your store</button></span></div>` : ''}
  ${isReview() ? reviewNote(a) : ''}
  ${tiles(a)}
  <div class="row wrap src-row">${tag(dtag())}<span class="src">Source: ${demo ? 'simulated dealer sites (fictional)' : "your dealer site and each rival's public site"} · read ${esc(ct(o.new))} (${esc(ago(o.new))}). Gap = you − rival, and only against a rival car whose window sticker matches yours option for option.</span></div>
  ${how('How are these calculated?', `<p><b>Exact match:</b> ${esc(a.definitions.new_match || '')}</p><p><b>Not a match:</b> ${esc(a.definitions.not_comparable || '')}</p><p><b>No sticker:</b> ${esc(a.definitions.unverified || '')}</p><p><b>Gap:</b> ${esc(a.definitions.gap)} Shown here as you − rival (positive = you are higher).</p><p><b>Suggestions</b> are estimates from your pricing rules (tolerance, split above ${esc(a.settings.split_above_pct)}%, max step ${esc(a.settings.max_step_pct)}%). They are associated with the gap a shopper sees, never a claim that a price change causes a sale.</p>`)}
  ${driveBox(a)}
  ${movesStrip()}
  <div class="row wrap filters" data-testid="market-filters" style="margin-top:14px">
    <div class="seg">${[['all', 'All'], ['new', 'New'], ['used', 'Used']].map(([v, l]) => `<button class="${f.cond === v ? 'on' : ''}" data-act="pf" data-k="cond" data-v="${v}">${l}</button>`).join('')}</div>
    <select class="inp sm" id="pf-model" data-ch="pf" data-k="model" aria-label="Model">${[['all', 'All models'], ...models.map(m => [m, m])].map(([v, l]) => `<option value="${esc(v)}" ${f.model === v ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <input class="inp sm" id="pf-q" type="search" placeholder="Search stock #, name, VIN" data-in="pf-q" value="${esc(f.q)}" aria-label="Search units" style="min-width:190px">
    <button class="btn pill sm" data-act="check" data-testid="check-rivals" ${canAct('pricing') ? '' : 'disabled title="Your role cannot start a rival check"'}>Check rivals now</button>
  </div>
  <p class="src" style="margin:8px 0" data-testid="market-count">${T[1]}: ${rows.length} of ${a.rows.length} units. Each row reads left to right: your car and price, the cheapest exact-match rival cars with the gap, the verdict, and the suggested move. Click a row for history, a what-if and costs.</p>
  <div class="tblwrap"><table class="tbl flow" data-testid="market-table"><thead><tr><th><span class="thx">Your car · price · read</span></th><th><span class="thx">Cheapest same-brand rival</span></th><th><span class="thx">Verdict</span></th><th><span class="thx">Suggested move (manager approves)</span></th></tr></thead>
  <tbody>${shown.map(r => { const p = POS[r.position] || POS.no_comp; const od = overDrive(r);
    return `<tr tabindex="0" data-act="unit" data-vin="${esc(r.vin)}" data-testid="market-row" class="${od ? 'drive-hl' : ''}"><td><b title="VIN ${esc(r.vin)}" data-testid="own-stock">${stk(r.stock, r.vin)}</b><span>${esc(r.name)}</span><span class="num big">${usd(r.price)}</span><span class="src">${esc(r.cond)} · ${r.days ?? '–'} days · read ${esc(ct(r.captured_at))}</span>${r.sticker && !r.sticker.has ? '<span class="src">No window sticker found for your car</span>' : ''}</td>
     <td>${rivalCell(r)}</td><td><span class="pos ${p[1]}">${p[0]}</span>${od ? `<span class="pos above dv" data-testid="drive-flag">Over drive-over gap</span>` : ''}${youMinus(r) != null ? `<span class="src num">${usdS(youMinus(r))} you − cheapest exact</span>` : ''}</td><td>${actionCell(r)}</td></tr>`; }).join('') || `<tr><td colspan="4"><div class="empty">No units match this filter.</div></td></tr>`}</tbody></table></div>
  ${rows.length > shown.length ? `<div class="row" style="justify-content:center;margin-top:14px"><button class="btn pill sm" data-act="more">Show ${Math.min(30, rows.length - shown.length)} more</button></div>` : ''}`;
}
export function render(tab) {
  const a = S.an; if (!a) return skeleton('Reading the market…');
  const t = tab || S.tab || 'drafts'; const acts = (S.actions && S.actions.actions || []).filter(x => x.status === 'pending').length + (S.ov ? S.ov.opps.filter(o => ['price_gap', 'price_room'].includes(o.type) && !o.gone && o.status === 'New').length : 0);
  if (S.ui.unit) return guide(a) + `<div class="tabbody" id="pbody">${unitDetail(a)}</div>`;
  const lower = t === 'moves' ? movesTab() : t === 'rivals' ? rivalsTab(a) : t === 'alerts' ? alertsTab(a) : draftsTab();
  return guide(a) + flow(a) + `<h5 class="sh" id="p-more" style="margin-top:22px">Approvals, follow-up drafts and alerts</h5>` + tabsHtml([['drafts', 'Waiting for a manager', acts], ['moves', 'Rival moves (all)', (S.ov ? S.ov.rival_moves.length : null)], ['rivals', 'Rivals', (a.stores || []).length - 1], ['alerts', 'Alerts']], t, 'ptab') + `<div class="tabbody" id="plower">${lower}</div>`;
}
const afterWrite = async (msg, sub) => { invalidate('ov', 'an', 'inv', 'actions', 'events', 'rules', 'money', 'plan'); await load(true); if (msg) toast(msg, sub); repaint(); };
ACT.ptab = el => { S.tab = el.dataset.k; S.ui.unit = null; repaint(); };
ACT.tile = el => { const f = pf(); f.tile = f.tile === el.dataset.k && el.dataset.k !== 'all' ? 'all' : el.dataset.k; f.max = 30; S.ui.unit = null; repaint(); };
INP['drive-first'] = el => { pf().driveFirst = el.checked; repaint(); };
SUB.drive = async f => { const v = f.gap.value.replace(/[$,\s]/g, ''); try { S.pp = await api('dbx', 'price-prefs', { drive_gap: v }); toast('Drive-over gap saved', `$${(+S.pp.drive_gap).toLocaleString('en-US')} (USER INPUT)${isDemo() ? '. DEMO store: kept in your own sandbox.' : ''}`); repaint(); } catch (e) { toast('Not saved', errText(e)); } };
ACT['unit-mod'] = el => { S.ui.unit = el.dataset.vin; S.ui.decide = { id: el.dataset.id, kind: 'modify' }; repaint(); };
ACT['unit-rej'] = el => { S.ui.unit = el.dataset.vin; S.ui.decide = { id: el.dataset.id, kind: 'reject' }; repaint(); };
ACT['flow-fu'] = async el => { el.disabled = true; const r = S.an.rows.find(x => x.vin === el.dataset.vin);
  try { const out = await api('pricing', 'actions/create', { vin: r.vin, kinds: ['lead_match', 'lead_followup'] }); S.tab = 'drafts'; await afterWrite(out.created && out.created.length ? `${out.created.length} follow-up draft(s) created` : 'No shopper to follow up', 'Waiting for a manager under “Waiting for a manager”. Nothing was sent; email and SMS are OFF.'); } catch (e) { toast('Not drafted', errText(e)); el.disabled = false; } };
ACT.sort = el => { const f = pf(), k = el.dataset.k; if (f.sort === k) f.dir = -f.dir; else { f.sort = k; f.dir = k === 'unit' ? 1 : -1; } repaint(); };
ACT.pf = el => { const f = pf(); f[el.dataset.k] = el.dataset.v; f.max = 30; repaint(); };
INP.pf = el => { const f = pf(); f[el.dataset.k] = el.value; f.max = 30; repaint(); };
INP['pf-q'] = el => { pf().q = el.value; pf().max = 30; repaint(); };
INP['pf-days'] = el => { pf().days = el.value.replace(/[^\d]/g, ''); pf().max = 30; repaint(); };
ACT.more = () => { pf().max += 30; repaint(); };
ACT.unit = (el, ev) => { if (ev && ev.target && ev.target.closest && ev.target.closest('details,summary,[data-stop]') && el.tagName === 'TR') return; S.ui.unit = el.dataset.vin; S.ui.decide = null; S.ui.wi = null; repaint(); setTimeout(() => { const b = $('.spec-body'); if (b) b.scrollTop = 0; }, 0); };
ACT.back = () => { S.ui.unit = null; S.ui.decide = null; repaint(); };
ACT['rival-filter'] = el => { pf().q = ''; pf().tile = 'all'; S.ui.unit = null; repaint(); setTimeout(() => { const t = $('[data-testid=market-table]'); if (t) t.scrollIntoView({ block: 'start' }); }, 0); };
ACT.check = async el => { el.disabled = true; el.textContent = 'Checking…';
  try { const r = await api('engine', 'check-rivals', {}); await afterWrite(r.simulated ? 'Demo prices refreshed (simulated)' : 'Rival check queued', r.note); } catch (e) { toast('Rival check not started', errText(e)); repaint(); } };
const upd = () => { const r = S.an.rows.find(x => x.vin === S.ui.unit); const o = $('#wi-out'); if (!r || !o) return; const v = $('#wi-price').value.replace(/[$,\s]/g, ''); S.ui.wi = { vin: r.vin, price: v }; o.innerHTML = whatIf(r, v, costOf(r)); };
INP.wi = el => { const rg = $('#wi-range'); const v = +el.value.replace(/[$,\s]/g, ''); if (rg && v) rg.value = v; upd(); };
INP['wi-r'] = el => { $('#wi-price').value = el.value; upd(); };
ACT['wi-draft'] = async el => { const r = S.an.rows.find(x => x.vin === S.ui.unit); const price = $('#wi-price').value.replace(/[$,\s]/g, ''); el.disabled = true;
  const kinds = $('#wi-leads') && $('#wi-leads').checked ? ['reprice', 'lead_match', 'lead_followup'] : ['reprice'];
  try { await api('pricing', 'actions/create', { vin: r.vin, price, kinds }); S.tab = 'drafts'; S.ui.unit = null; await afterWrite('Draft created', 'It is waiting in Drafts for a manager. Nothing was sent.'); } catch (e) { toast('Not drafted', errText(e)); el.disabled = false; } };
SUB.cost = async f => { const b = {}; ['cost', 'floor', 'holdback'].forEach(k => { const v = f[k].value.replace(/[$,\s]/g, ''); if (v !== '') b[k] = v; });
  try { await api('pricing', 'costs', { vin: f.dataset.vin, ...b }); await afterWrite(Object.keys(b).length ? 'Saved' : 'Cleared', Object.keys(b).length ? 'Margin and floor checks now use your numbers (USER INPUT).' : 'Costs removed for this VIN.'); } catch (e) { toast('Not saved', errText(e)); } };
ACT.decide = async el => { try { await api('engine', `decide/${encodeURIComponent(el.dataset.id)}/${el.dataset.a}`, {}); await afterWrite('Actioned', 'Open → Actioned. Recorded as an internal draft. Nothing was sent.'); } catch (e) { toast('Not saved', errText(e)); } };
ACT['mod-open'] = el => { S.ui.decide = { id: el.dataset.id, kind: 'modify' }; repaint(); };
ACT['rej-open'] = el => { S.ui.decide = { id: el.dataset.id, kind: 'reject' }; repaint(); };
ACT['dc-cancel'] = () => { S.ui.decide = null; repaint(); };
SUB.decide = async f => { const d = S.ui.decide; const body = d.kind === 'reject' ? { reason: ($('#dc-reason') || {}).value } : { price: $('#dc-price').value.replace(/[$,\s]/g, '') };
  try { await api('engine', `decide/${encodeURIComponent(d.id)}/${d.kind}`, body); S.ui.decide = null; await afterWrite(d.kind === 'reject' ? 'Rejected' : 'Actioned (modified)', d.kind === 'reject' ? 'Recorded. The ranking learns from it.' : 'Your price was recorded as an internal draft. Nothing was sent.'); } catch (e) { toast('Not saved', errText(e)); } };
const actCall = async (id, act, body, msg) => { try { await api('pricing', `actions/${encodeURIComponent(id)}/${act}`, body || {}); await afterWrite(msg); } catch (e) { toast('Not saved', errText(e)); } };
ACT['act-approve'] = el => actCall(el.dataset.id, 'approve', {}, 'Approved (internal draft only, nothing sent)');
ACT['act-reject'] = el => actCall(el.dataset.id, 'reject', { reason: 'rejected in app' }, 'Rejected');
ACT['act-edit'] = async el => { const x = S.actions.actions.find(a => a.id === el.dataset.id); const body = prompt('Edit the draft text (nothing is sent):', x.body || ''); if (body == null) return; actCall(el.dataset.id, 'edit', { body }, 'Draft edited'); };
SUB.rules = async f => { const b = { enabled: f.enabled.value === '1' }; ['drop_abs', 'drop_pct'].forEach(k => { const v = f[k].value.replace(/[$,%\s]/g, ''); if (v !== '') b[k] = v; });
  try { await api('dbx', 'alert-rules', b); await afterWrite('Alert rule saved', 'In-app only. Email and SMS are OFF.'); } catch (e) { toast('Not saved', errText(e)); } };
export const openUnit = vin => { S.ui.unit = vin; };
