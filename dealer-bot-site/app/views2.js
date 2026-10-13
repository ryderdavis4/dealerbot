/* Dealer Bot demo: pricing, social, results, onboarding, tenant data (API + fallback). */
(() => {
'use strict';
const D = window.DBX; const { S, $, $$, esc, money, now, fmtTime, fmtDT, fmtDay, ago, dur, vehName, MIN, HR, DAY, chip } = D;
const tz = { timeZone: 'America/Chicago' };
const fmtCT = iso => { if (!iso) return 'unknown time'; const d = new Date(String(iso).replace(' PT', '-07:00').replace(' ', 'T')); if (isNaN(d)) return String(iso);
  return d.toLocaleString('en-US', { ...tz, month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' CT'; };
const compName = () => { const c = primaryComp(); return c ? c.name : 'your competitor'; };
function primaryComp() { const T = D.T; if (!T || !T.competitors || !T.competitors.length) return null; return T.competitors.find(c => c.id === T.primaryCompetitor) || T.competitors[0]; }

/* ---------------- tenant normalization + live data ---------------- */
D.normalizeTenant = t => ({ ...t, name: t.name || t.store_name || t.id, website: t.website || t.website_url, brands: t.brands || [],
  competitors: (t.competitors || []).map(c => ({ ...c, website: c.website || c.website_url })), primaryCompetitor: t.primaryCompetitor || (t.competitors && t.competitors[0] && t.competitors[0].id), kind: t.kind || 'live' });
function pairsToMatches(file, cfg, T) {
  const pairs = (file.pairs || []).filter(p => !cfg.brand || p.brand === cfg.brand);
  const conv = x => x ? ({ vin: x.vin, stock_number: x.stock_number, year: x.year, make: x.make, model: x.model, trim: x.trim, msrp: x.msrp, advertised_price_with_fees: x.advertised_price,
    detail_url: x.url, captured_at: x.captured_at_pt, conditional_offers: x.conditional_offers_not_included || [] }) : null;
  const c = primaryComp();
  return { tenant: T.id, generated_at: file.captured_at_pt, source: 'fallback-file', competitors: [{ own_store: T.name, competitor_store: c ? c.name : 'Competitor', competitor_id: c && c.id,
    gap_definition: 'competitor price - own price (negative = competitor is cheaper)', price_basis: 'advertised_price_with_fees',
    pairs: pairs.map(p => ({ year: p.year, make: p.brand, model: p.model, trim: p.trim, own: conv(p[cfg.selfKey]), competitor: conv(p[cfg.compKey]), gap: p.difference, msrp_gap: p.difference_msrp, like_for_like: p.difference_msrp === 0 })) }] };
}
async function loadLive(force) {
  const T = D.T; if (!T || T.kind === 'demo') return; if (D.live.status === 'loading' || (D.live.status !== 'idle' && !force)) return;
  D.live = { status: 'loading', data: null, inv: null, error: null, source: null }; rerenderIf(['pricing', 'results']);
  let matches = null, inv = null, source = null, err = null;
  try { matches = await D.getJSON(D.API + 'tenants/' + encodeURIComponent(T.id) + '/matches', 6000); source = 'api';
    try { inv = await D.getJSON(D.API + 'tenants/' + encodeURIComponent(T.id) + '/inventory?condition=new', 8000); } catch { inv = null; }
  } catch (e) { err = e; }
  const pricedCount = m => ((m && m.competitors) || []).reduce((n, c) => n + (c.pairs || []).filter(p => p.gap != null).length, 0);
  if (matches && !pricedCount(matches) && T.fallbackPrices) { matches = null; inv = inv; }
  if (!matches && T.fallbackPrices) { try { const f = await D.getJSON(T.fallbackPrices.file); matches = pairsToMatches(f, T.fallbackPrices, T); source = 'file'; } catch (e) { err = e; } }
  D.live = matches ? { status: 'ok', data: matches, inv, source, error: null } : { status: 'error', data: null, inv: null, source: null, error: String(err && err.message || err) };
  rerenderIf(['pricing', 'results']);
}
D.loadLive = loadLive;
function rerenderIf(views) { const r = D.route()[0]; if (views.includes(r) && !$('#scrim')) D.render({ keepScroll: true }); }
function livePairs() { const d = D.live.data; if (!d) return []; const c = primaryComp();
  const block = (d.competitors || []).find(x => c && (x.competitor_id === c.id || x.competitor_store === c.name)) || (d.competitors || [])[0];
  return block ? block.pairs.map(p => ({ ...p, _block: block })) : []; }
D.afterRender = cur => { if ((cur === 'pricing' || cur === 'results') && D.T.kind !== 'demo' && D.live.status === 'idle') loadLive(); };

/* ---------------- pricing ---------------- */
let pf = { q: '', pos: 'all' };
function position(u) { const cs = S.COMPETITORS.map(c => ({ ...c, price: u.comps[c.id] })); const all = [...cs.map(c => c.price), u.price].sort((a, b) => a - b);
  const avg = cs.reduce((s, c) => s + c.price, 0) / cs.length; return { cs, rank: all.indexOf(u.price) + 1, of: all.length, avg, diff: u.price - avg }; }
D.pricingView = () => D.T.kind === 'demo' ? pricingDemo() : pricingLive();
function pricingDemo() {
  const mgr = D.meta.role === 'manager'; const q = pf.q.toLowerCase();
  const rows = D.st.inventory.map(u => ({ u, p: position(u) })).filter(({ u, p }) => (!q || `${vehName(u)} ${u.stock} ${u.color}`.toLowerCase().includes(q)) && (pf.pos === 'all' || (pf.pos === 'above' ? p.diff > 50 : pf.pos === 'below' ? p.diff < -50 : true)));
  const drops = (D.st.drops || []).filter(d => d.status !== 'matched');
  return `<div class="banner" style="margin:0 0 16px">${esc(D.storeName())} inventory and nearby same-brand competitors are fictional example data. Real dealerships see their own public prices here.</div>
  <div class="section" style="margin-top:0"><div class="sh"><h2>Competitor price drops</h2><span class="dim small">Fictional competitors · you decide whether to match</span></div>
  <div class="list" data-testid="drop-list">${drops.map(d => { const u = D.unitOf(d.stock); const c = S.COMPETITORS.find(x => x.id === d.comp);
    return `<div class="appt" data-testid="drop-row"><span>${chip('Price drop', 'warn')}</span><span><b>${esc(c.name)}</b> dropped a comparable ${esc(u.model + ' ' + u.trim)} from ${money(d.from)} to <b>${money(d.to)}</b><div class="tiny">Yours: ${money(u.price)} · stock ${u.stock} · ${ago(d.t)} · competitor price is never quoted to customers</div></span>
    <span>${d.status === 'queued' ? chip('Decision in approval queue', 'new') : `<button class="btn sm" data-a="price-match" data-drop="${d.id}" ${mgr ? '' : 'disabled title="Manager only"'} data-testid="price-match-btn">Price-match ${money(d.to)}</button>`}</span></div>`; }).join('') || '<div class="empty">No open competitor drops.</div>'}</div></div>
  <div class="section"><div class="sh"><h2>Inventory &amp; market position</h2><span class="dim small">${D.st.inventory.length} units · rank 1 = lowest advertised price of 4 stores</span></div>
  <div class="toolbar"><input class="inp search" type="search" placeholder="Search model, stock #" value="${esc(pf.q)}" data-in="pf-q" aria-label="Search inventory">
    <div class="seg">${[['all', 'All'], ['above', 'Above market'], ['below', 'Below market']].map(([k, l]) => `<button class="${pf.pos === k ? 'on' : ''}" data-a="pf-pos" data-p="${k}">${l}</button>`).join('')}</div></div>
  <div class="card tscroll"><table class="ptable" data-testid="inventory-table"><thead><tr><th>Unit</th><th class="hide-m">Stock / VIN</th><th>Your price</th><th class="hide-m">Market avg</th><th>Position</th><th>Rank</th><th></th></tr></thead><tbody>
  ${rows.map(({ u, p }) => `<tr data-testid="inv-row" data-stock="${u.stock}"><td><b>${esc(vehName(u))}</b><div class="tiny">${esc(u.color)} · ${u.cond}${u.cond === 'Used' ? ' · ' + u.miles.toLocaleString() + ' mi' : ''}</div></td>
    <td class="hide-m tiny">${u.stock}<br>${u.vin}</td><td class="num"><b>${money(u.price)}</b>${u.was ? `<div class="tiny">was ${money(u.was)}</div>` : ''}</td><td class="hide-m num">${money(p.avg)}</td>
    <td class="num ${p.diff > 50 ? 'pos-above' : p.diff < -50 ? 'pos-below' : ''}">${Math.abs(p.diff) <= 50 ? 'At market' : (p.diff > 0 ? money(p.diff) + ' above' : money(-p.diff) + ' below')}</td>
    <td><span class="rankbar">${Array.from({ length: p.of }, (_, i) => `<i class="${i < p.rank ? 'on' : ''}"></i>`).join('')}</span>${p.rank} of ${p.of}</td>
    <td><button class="btn ghost sm" data-a="reprice" data-stock="${u.stock}" ${mgr ? '' : 'disabled title="Manager only"'} data-testid="reprice-btn">Reprice</button></td></tr>`).join('')}</tbody></table></div>
  ${mgr ? '' : '<p class="tiny">Repricing and price-match are manager-only. Switch role in the sidebar or menu.</p>'}</div>`;
}
function pricingLive() {
  const L = D.live; const c = primaryComp(); const mgr = D.meta.role === 'manager';
  if (L.status === 'loading' || L.status === 'idle') return `<div class="card pad" data-testid="live-loading"><h3>Loading public prices for ${esc(D.storeName())}…</h3><p class="dim">Reading synced inventory and ${esc(compName())} matches.</p></div>`;
  if (L.status === 'error') return `<div class="card pad" data-testid="live-error"><h3>Price data isn't available right now</h3><p class="dim">The Dealer Bot sync service didn't respond, and there's no saved snapshot for ${esc(D.storeName())} yet. Operations (inbox, approvals, appointments) still work with simulated data.</p><button class="btn sm" data-a="live-retry">Try again</button></div>`;
  const pairs = livePairs(); const priced = pairs.filter(p => p.own && p.competitor && p.gap != null);
  const compLower = priced.filter(p => p.gap < 0).sort((a, b) => a.gap - b.gap), ownLower = priced.filter(p => p.gap > 0).sort((a, b) => b.gap - a.gap), same = priced.filter(p => p.gap === 0);
  const blk = pairs[0] && pairs[0]._block; const gen = L.data.generated_at;
  const inv = L.inv && L.inv.units ? L.inv.units : null;
  return `<div class="banner" style="margin:0 0 16px" data-testid="live-source">Real public data · ${esc(D.storeName())} vs ${esc(compName())}. ${esc(sourceLabel())}</div>
  <div class="kpis kpis4"><div class="card pad kpi"><div class="tiny">Priced model/trim matches</div><div class="v num">${priced.length}</div></div><div class="card pad kpi"><div class="tiny">${esc(compName())} lower</div><div class="v num">${compLower.length}</div></div><div class="card pad kpi"><div class="tiny">You're lower</div><div class="v num">${ownLower.length}</div></div><div class="card pad kpi"><div class="tiny">Your new units read</div><div class="v num">${inv ? inv.length : '–'}</div></div></div>
  <div class="section"><div class="sh"><h2>Where ${esc(compName())} is lower</h2><span class="dim small">Match decisions go to the approval queue · simulated, nothing changes on your website</span></div>${pairTable(compLower, true, mgr)}</div>
  <div class="section"><div class="sh"><h2>Where you're lower</h2><span class="dim small">Your advantage · worth promoting</span></div>${pairTable(ownLower.concat(same), false, mgr)}</div>
  ${inv ? `<div class="section"><div class="sh"><h2>Your inventory (public site)</h2><span class="dim small">${inv.length} new units · captured ${esc(fmtCT(L.inv.captured_at))}</span></div><div class="card tscroll"><table class="ptable" data-testid="live-inventory"><thead><tr><th>Unit</th><th class="hide-m">Stock / VIN</th><th>Advertised (incl. fees)</th><th class="hide-m">MSRP</th><th></th></tr></thead><tbody>
    ${inv.slice(0, 60).map(u => { const ov = (D.st.priceOverrides || {})[u.vin]; return `<tr><td><b>${esc(u.name || `${u.year} ${u.make} ${u.model} ${u.trim || ''}`)}</b><div class="tiny">${esc(u.exterior_color || '')}</div></td><td class="hide-m tiny">${esc(u.stock_number || '')}<br>${esc(u.vin)}</td>
      <td class="num">${u.advertised_price_with_fees ? money(u.advertised_price_with_fees) : '<span class="dim">No price posted</span>'}${ov ? `<div class="tiny">Simulated reprice: ${money(ov)}</div>` : ''}</td><td class="hide-m num">${u.msrp ? money(u.msrp) : '–'}</td>
      <td>${u.detail_url ? `<a class="tiny" href="${esc(u.detail_url)}" target="_blank" rel="noopener noreferrer">Source ›</a>` : ''} <button class="btn ghost sm" data-a="live-reprice" data-vin="${esc(u.vin)}" ${mgr && u.advertised_price_with_fees ? '' : 'disabled'} data-testid="live-reprice">Reprice (sim)</button></td></tr>`; }).join('')}</tbody></table></div>${inv.length > 60 ? `<p class="tiny">Showing 60 of ${inv.length}.</p>` : ''}</div>` : ''}`;
}
function sourceLabel() { const L = D.live; const gen = L.data && L.data.generated_at;
  return `Advertised prices incl. fees, read from each dealer's public site ${fmtCT(gen)}; conditional rebates excluded; equipment may differ.${L.source === 'file' ? ' (Saved snapshot; live sync service unavailable.)' : ''}`; }
function pairTable(list, compLowerSide, mgr) {
  if (!list.length) return '<div class="card empty">None in the latest read.</div>';
  return `<div class="card tscroll"><table class="ptable" data-testid="${compLowerSide ? 'comp-lower' : 'own-lower'}"><thead><tr><th>Model</th><th>You</th><th>${esc(compName())}</th><th>Gap</th><th class="hide-m">Equipment</th><th></th></tr></thead><tbody>
  ${list.map(p => { const gap = Math.abs(p.gap); const k = `${p.year}|${p.model}|${p.trim}`; const queued = D.st.queue.some(q => q.liveKey === k && ['pending', 'sent', 'scheduled'].includes(q.status));
    return `<tr data-testid="pair-row"><td><b>${esc(`${p.year} ${p.model} ${p.trim}`)}</b></td><td class="num">${money(p.own.advertised_price_with_fees)}${p.own.detail_url ? ` <a class="tiny" href="${esc(p.own.detail_url)}" target="_blank" rel="noopener noreferrer">src</a>` : ''}</td>
    <td class="num">${money(p.competitor.advertised_price_with_fees)}${p.competitor.detail_url ? ` <a class="tiny" href="${esc(p.competitor.detail_url)}" target="_blank" rel="noopener noreferrer">src</a>` : ''}</td>
    <td class="num ${compLowerSide ? 'pos-above' : 'pos-below'}">${gap ? money(gap) + (compLowerSide ? ' higher' : ' lower') : 'Same'}</td>
    <td class="hide-m tiny">${p.like_for_like ? 'Same MSRP' : p.msrp_gap != null ? 'MSRP differs by ' + money(Math.abs(p.msrp_gap)) : 'May differ'}</td>
    <td>${compLowerSide ? (queued ? chip('In approval queue', 'new') : `<button class="btn sm" data-a="live-match" data-k="${esc(k)}" ${mgr ? '' : 'disabled title="Manager only"'} data-testid="live-match-btn">Match ${money(p.competitor.advertised_price_with_fees)}</button>`) : ''}</td></tr>`; }).join('')}</tbody></table></div>`;
}
function liveMatch(k) {
  const p = livePairs().find(p => `${p.year}|${p.model}|${p.trim}` === k); if (!p) return;
  const to = p.competitor.advertised_price_with_fees, from = p.own.advertised_price_with_fees;
  D.addQueue({ type: 'price-match', liveKey: k, live: { vin: p.own.vin, model: p.model, trim: p.trim, year: p.year, from, to }, title: `Price-match decision · ${p.year} ${p.model} ${p.trim}`,
    body: `${compName()} advertises a ${p.year} ${p.model} ${p.trim} at ${money(to)} incl. fees (yours: ${money(from)}), read from its public site ${fmtCT(p.competitor.captured_at)}.\nApprove to match at ${money(to)} (simulated: nothing changes on your website) and draft price-drop alerts to interested shoppers.\n${p.like_for_like ? 'Same MSRP on both units.' : 'Equipment may differ: MSRPs differ by ' + money(Math.abs(p.msrp_gap || 0)) + '.'} Competitor prices are never quoted to customers.` });
  D.toast('Price-match decision queued', `${p.model} ${p.trim}: match ${money(to)} · waiting for manager approval`, '#/queue'); D.commit();
}
D.applyLiveMatch = q => { const L = q.live; D.st.priceOverrides = D.st.priceOverrides || {}; D.st.priceOverrides[L.vin] = L.to; return liveDrops(L.model, L.trim, L.year, L.from, L.to); };
function liveDrops(model, trim, year, from, to) {
  let drafts = 0; const leads = D.st.leads.filter(l => { const u = D.unitOf(l.stock); return u && u.model.toLowerCase() === String(model).toLowerCase() && !['sold', 'staff'].includes(l.status); });
  const vu = { year, model, trim, stock: 'public listing', make: '' };
  for (const l of leads) { D.addQueue({ type: 'price-drop', leadId: l.id, ...D.genPriceDrop(l, vu, from, to) }); drafts++; }
  return { drafts };
}

/* ---------------- social ---------------- */
let soc = { stock: null, platform: 'Instagram', variant: 0, caption: null, date: null, time: '12:00' };
const PLATFORMS = ['Instagram', 'Facebook', 'TikTok', 'Google Business'];
D.socialView = () => {
  const inv = D.st.inventory; if (!soc.stock || !D.unitOf(soc.stock)) soc.stock = inv[0].stock; const u = D.unitOf(soc.stock);
  const caps = D.CAPTION_T.map(f => f(u)); if (soc.caption == null) soc.caption = caps[soc.variant];
  if (!soc.date) { const d = new Date(now() + DAY); soc.date = d.toISOString().slice(0, 10); }
  const mgr = D.meta.role === 'manager';
  const ds = Array.from({ length: 14 }, (_, i) => D.dayStart(i));
  return `<div class="banner warn" style="margin:0 0 16px" data-testid="social-sim">Simulated · nothing is posted. Connecting social accounts requires setup with our team.</div>
  <div class="soc-grid"><section class="card pad"><h2 style="font-size:19px">Post composer</h2>
    <div class="row wrap" style="margin-top:12px;gap:12px"><div class="grow" style="min-width:220px"><label class="lab">Vehicle</label><select class="inp" data-in="soc-unit" data-testid="soc-unit">${inv.map(x => `<option value="${x.stock}" ${x.stock === soc.stock ? 'selected' : ''}>${esc(vehName(x))} · ${x.stock} · ${money(x.price)}</option>`).join('')}</select></div>
      <div><label class="lab">Platform</label><div class="seg" data-testid="soc-platforms">${PLATFORMS.map(p => `<button class="${soc.platform === p ? 'on' : ''}" data-a="soc-platform" data-p="${p}">${p === 'Google Business' ? 'Google' : p}</button>`).join('')}</div></div></div>
    <label class="lab" style="margin-top:14px">Caption variants (generated locally from the listing)</label>
    ${caps.map((c, i) => `<div class="variant ${soc.variant === i ? 'on' : ''}" data-a="soc-variant" data-v="${i}" data-testid="soc-variant">${esc(c)}</div>`).join('')}
    <label class="lab" style="margin-top:6px">Edit caption</label><textarea class="inp" rows="5" data-in="soc-caption" data-testid="soc-caption">${esc(soc.caption)}</textarea>
    <div class="row wrap" style="margin-top:12px;gap:12px"><div><label class="lab">Date</label><input class="inp" type="date" value="${soc.date}" data-in="soc-date" data-testid="soc-date"></div><div><label class="lab">Time</label><input class="inp" type="time" value="${soc.time}" data-in="soc-time" data-testid="soc-time"></div>
      <span class="grow"></span><button class="btn" data-a="soc-schedule" data-testid="soc-schedule" style="align-self:flex-end">Schedule · send for approval</button></div>
    <p class="tiny" style="margin:10px 0 0">Scheduled posts wait in the approval queue${mgr ? '' : ' for a manager'}. Price shown is your advertised price.</p></section>
  <section><div class="phone" data-testid="soc-preview">${preview(u, soc.platform, soc.caption)}</div><p class="tiny" style="text-align:center;margin-top:10px">${esc(soc.platform)} preview mockup · simulated</p></section></div>
  <div class="section"><div class="sh"><h2>Content calendar</h2><span class="dim small">Next 14 days · dashed = waiting for approval</span></div>
    <div class="calgrid" data-testid="content-calendar">${ds.map(d => { const ps = D.st.posts.filter(p => p.at >= d && p.at < d + DAY && p.status !== 'rejected');
      return `<div class="cday"><div class="dn">${new Date(d).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}</div>${ps.map(p => `<span class="cpost ${p.status === 'pending' ? 'pending' : ''}" title="${esc(p.caption)}" data-testid="cal-post">${esc(p.platform)} · ${fmtTime(p.at)} · ${esc((D.unitOf(p.stock) || {}).model || '')}</span>`).join('')}</div>`; }).join('')}</div></div>
  <div class="section"><div class="sh"><h2>Reviews inbox</h2><span class="dim small">AI-drafted responses go to the approval queue · simulated reviews</span></div>
    <div class="list" data-testid="reviews">${D.st.reviews.map(r => `<div class="appt" data-testid="review-row"><span><span class="stars">${'★'.repeat(r.rating)}${'☆'.repeat(5 - r.rating)}</span><div class="tiny">${esc(r.platform)}</div></span>
      <span><b>${esc(r.author)} (fictional)</b> · <span class="tiny">${ago(r.t)}</span><div class="small" style="margin-top:2px">${esc(r.text)}</div>${r.reply ? `<div class="tiny" style="margin-top:6px">Your reply: ${esc(r.reply)}</div>` : ''}</span>
      <span>${r.status === 'replied' ? chip('Replied', 'ok') : r.status === 'drafted' ? chip('Draft in queue', 'new') : `<button class="btn ghost sm" data-a="review-draft" data-r="${r.id}" data-testid="review-draft">Draft reply</button>`}</span></div>`).join('')}</div></div>`;
};
function carSvg() { return '<svg viewBox="0 0 260 90" fill="none" stroke="#fff" stroke-width="2.4" stroke-linejoin="round"><path d="M14 64h16a16 16 0 0 1 32 0h122a16 16 0 0 1 32 0h30V46q0-8-10-10l-34-6-26-18H96L70 34l-44 6q-12 2-12 12z"/><circle cx="46" cy="64" r="11"/><circle cx="200" cy="64" r="11"/><path d="M100 18h52l22 16H80z"/></svg>'; }
function preview(u, pf, cap) {
  const nm = D.storeName(); const ini = nm.split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase(); const ov = `${u.model} ${u.trim} · ${money(u.price)}`;
  if (pf === 'TikTok') return `<div class="pv tt dark"><div class="img">${carSvg()}<div class="ov">@${esc(nm.replace(/\s+/g, '').toLowerCase())}<br><span style="font-weight:500;font-size:13px">${esc(cap.split('\n')[0])}</span></div></div></div>`;
  if (pf === 'Google Business') return `<div class="pv"><div class="ph"><span class="pav">${ini}</span><div>${esc(nm)}<div style="font-weight:400;font-size:11px;color:#555">Google Business Profile · Update</div></div></div><div class="img" style="aspect-ratio:16/10">${carSvg()}</div><div class="cap">${esc(cap)}</div><div style="padding:0 12px 14px"><span style="display:inline-block;border:1px solid #1a73e8;color:#1a73e8;border-radius:999px;padding:6px 14px;font-weight:600">Learn more</span></div></div>`;
  if (pf === 'Facebook') return `<div class="pv"><div class="ph"><span class="pav">${ini}</span><div>${esc(nm)}<div style="font-weight:400;font-size:11px;color:#555">Scheduled · 🌐</div></div></div><div class="cap" style="padding-top:0">${esc(cap)}</div><div class="img" style="aspect-ratio:16/11">${carSvg()}<div class="ov">${esc(ov)}</div></div><div style="padding:10px 12px;color:#555;font-size:12px">👍 Like · 💬 Comment · ↗ Share</div></div>`;
  return `<div class="pv"><div class="ph"><span class="pav">${ini}</span>${esc(nm.replace(/\s+/g, '').toLowerCase())}</div><div class="img">${carSvg()}<div class="ov">${esc(ov)}</div></div><div style="padding:8px 12px 0;font-size:18px">♡ 💬 ↗</div><div class="cap"><b>${esc(nm.replace(/\s+/g, '').toLowerCase())}</b> ${esc(cap)}</div></div>`;
}

/* ---------------- results ---------------- */
const CALC_DEF = { leads: 300, extraAppts: 6, show: 60, close: 50, gross: 2000, baseAppt: 20, compResp: 60, ourResp: 1 };
function calc() { D.st.calc = Object.assign({}, CALC_DEF, D.st.calc || {}); return D.st.calc; }
function sessionMetrics() {
  const L = D.st.leads; const answered = L.filter(l => l.firstResponseAt); const rts = answered.map(l => (l.firstResponseAt - l.receivedAt) / 1000);
  const contacted = L.filter(l => l.messages.some(m => m.dir === 'in') || ['appointment', 'staff', 'sold'].includes(l.status));
  const replied = answered.filter(l => l.messages.some(m => m.dir === 'in'));
  const appts = D.st.appts.filter(a => a.status !== 'cancelled'); const apptLeads = new Set(appts.map(a => a.leadId)); const showed = appts.filter(a => a.status === 'showed');
  const sold = L.filter(l => l.status === 'sold').length; const s = D.st.stats;
  return { total: L.length, answered: answered.length, med: D.median(rts), p90: D.pct(rts, .9), contacted: contacted.length, replied: replied.length, appts: appts.length, apptLeads: apptLeads.size, showed: showed.length, sold, s,
    approved: s.approvedAsIs + s.edited, pending: D.st.queue.filter(q => q.status === 'pending').length };
}
const pctS = (a, b) => b ? Math.round(100 * a / b) + '%' : '–';
D.resultsView = () => {
  const m = sessionMetrics(); const c = calc(); const deals = c.extraAppts * c.show / 100 * c.close / 100; const gross = deals * c.gross;
  const comp = primaryComp(); const s = m.s; const maxS = Math.max(1, s.created);
  const tSel = D.tenants.filter(t => t.competitors && t.competitors.length).map(t => `<option value="${esc(t.id)}" ${t.id === D.T.id ? 'selected' : ''}>${esc(t.name)}${t.competitors && t.competitors[0] ? ' (vs ' + esc((t.competitors.find(x => x.id === t.primaryCompetitor) || t.competitors[0]).name) + ')' : ''}${t.kind === 'demo' ? ' · generic demo' : ''}</option>`).join('');
  return `<div class="row wrap" style="margin-bottom:14px"><div><div class="headline">Live session results</div><div class="dim small">These counters change as you work in the demo · simulated leads${D.isDemo() ? '' : ' until your lead sources are connected'}</div></div></div>
  <div class="kpis" data-testid="kpis">
    <div class="card pad kpi"><div class="tiny">Leads answered</div><div class="v num" data-testid="kpi-answered">${m.answered}<span class="tiny"> / ${m.total}</span></div></div>
    <div class="card pad kpi"><div class="tiny">Median response time</div><div class="v num" data-testid="kpi-median">${m.med != null ? dur(m.med) : '–'}</div></div>
    <div class="card pad kpi"><div class="tiny">Appointments set</div><div class="v num" data-testid="kpi-appts">${m.appts}</div></div>
    <div class="card pad kpi"><div class="tiny">Drafts approved</div><div class="v num" data-testid="kpi-approved">${m.approved}</div></div>
    <div class="card pad kpi"><div class="tiny">Waiting for approval</div><div class="v num">${m.pending}</div></div></div>
  <div class="section"><div class="sh"><h2>Pilot metrics</h2><span class="extag">Simulated demo session · metric names from the pilot guide</span></div>
  <div class="mgrid">
    <div class="card pad"><p class="h-eyebrow">Time to first response</p><div class="headline num" style="margin-top:8px">${m.med != null ? dur(m.med) : '–'} <span class="dim small">median</span></div><div class="small dim">90th percentile: ${m.p90 != null ? dur(m.p90) : '–'}</div><p class="tiny">Lead submission to first personal follow-up sent. Auto-responses don't count.</p></div>
    <div class="card pad"><p class="h-eyebrow">Contact rate</p><div class="headline num" style="margin-top:8px">${pctS(m.contacted, m.total)}</div><p class="tiny">Leads with a two-way conversation (${m.contacted} of ${m.total}).</p></div>
    <div class="card pad"><p class="h-eyebrow">Reply rate</p><div class="headline num" style="margin-top:8px">${pctS(m.replied, m.answered)}</div><p class="tiny">Answered leads that replied to at least one message (${m.replied} of ${m.answered}).</p></div>
    <div class="card pad"><p class="h-eyebrow">Appointments set</p><div class="headline num" style="margin-top:8px">${pctS(m.apptLeads, m.total)}</div><p class="tiny">${m.apptLeads} of ${m.total} leads have a test drive booked.</p></div>
    <div class="card pad"><p class="h-eyebrow">Show rate</p><div class="headline num" style="margin-top:8px">${pctS(m.showed, m.appts)}</div><p class="tiny">Appointments marked showed ÷ appointments set.</p></div>
    <div class="card pad"><p class="h-eyebrow">Sold</p><div class="headline num" style="margin-top:8px">${m.sold}</div><p class="tiny">Leads marked sold in this session. In a pilot this is re-checked 30 and 60 days after, from your CRM export.</p></div>
    <div class="card pad" style="grid-column:1/-1"><p class="h-eyebrow">Follow-ups sent vs. approved</p>
      ${[['Drafts created', s.created], ['Approved as-is', s.approvedAsIs], ['Edited, then approved', s.edited], ['Rejected', s.rejected], ['Held for send window', s.held], ['Sent', s.sent]].map(([k, v]) => `<div class="fr"><span>${k}</span><div class="bar"><i style="width:${Math.round(100 * v / maxS)}%"></i></div><b class="num" style="text-align:right">${v}</b></div>`).join('')}</div></div></div>
  <div class="section"><div class="sh"><h2>Your numbers</h2><span class="extag">Example inputs · enter your store's numbers</span></div>
  <div class="card pad"><div class="calc-in" data-testid="calc">${[['leads', 'Monthly internet leads', ''], ['extraAppts', 'Extra appointments / month', ''], ['show', 'Show rate', '%'], ['close', 'Close rate (of shows)', '%'], ['gross', 'Avg gross per deal', '$']].map(([k, l, u]) => `<div><label class="lab">${l}${u ? ` (${u})` : ''}</label><input class="inp num" type="number" min="0" step="any" inputmode="decimal" value="${c[k]}" data-in="calc" data-k="${k}" data-testid="calc-${k}"></div>`).join('')}</div>
    <div class="row wrap" style="gap:14px;margin-top:16px"><div class="res grow"><div class="tiny">Extra deals per month</div><div class="n num" data-testid="calc-deals">${deals.toFixed(1)}</div><div class="tiny num">${c.extraAppts} appts × ${c.show}% show × ${c.close}% close</div></div>
      <div class="res grow"><div class="tiny">Extra gross per month</div><div class="n num" data-testid="calc-gross">${money(gross)}</div><div class="tiny num">${deals.toFixed(1)} deals × ${money(c.gross)} avg gross</div></div></div>
    <p class="tiny" style="margin:12px 0 0">${c.leads ? `${c.extraAppts} extra appointments is ${(100 * c.extraAppts / c.leads).toFixed(1)}% of ${c.leads} monthly leads. ` : ''}Illustrative math on your inputs, not a forecast or a promise.</p></div></div>
  ${comp ? vsSection(tSel, c, m) : ''}`;
};
function vsSection(tSel, c, m) {
  const comp = primaryComp(); const cn = comp.name; const own = D.storeName(); const live = D.T.kind !== 'demo';
  let priceHtml;
  if (live) {
    const L = D.live;
    if (L.status === 'ok') { const pr = livePairs().filter(p => p.own && p.competitor && p.gap != null); const cl = pr.filter(p => p.gap < 0).sort((a, b) => a.gap - b.gap), ol = pr.filter(p => p.gap > 0).sort((a, b) => b.gap - a.gap);
      priceHtml = `<div class="row wrap" style="gap:14px"><div class="grow" style="min-width:260px"><p class="h-eyebrow">${esc(own)} is lower</p>${ol.slice(0, 6).map(p => `<div class="fr" style="grid-template-columns:1fr auto"><span>${esc(p.year + ' ' + p.model + ' ' + p.trim)}</span><b class="num pos-below">${money(p.gap)} lower</b></div>`).join('') || '<p class="dim small">None in the latest read.</p>'}</div>
        <div class="grow" style="min-width:260px"><p class="h-eyebrow">${esc(cn)} is lower</p>${cl.slice(0, 6).map(p => { const k = `${p.year}|${p.model}|${p.trim}`; const queued = D.st.queue.some(q => q.liveKey === k && ['pending', 'sent', 'scheduled'].includes(q.status)); return `<div class="fr" style="grid-template-columns:1fr auto auto"><span>${esc(p.year + ' ' + p.model + ' ' + p.trim)}</span><b class="num pos-above">${money(-p.gap)}</b>${queued ? chip('Queued', 'new') : `<button class="btn sm" data-a="live-match" data-k="${esc(k)}" ${D.meta.role === 'manager' ? '' : 'disabled'} data-testid="vs-match-btn">Match ${money(p.competitor.advertised_price_with_fees)}</button>`}</div>`; }).join('') || '<p class="dim small">None in the latest read.</p>'}</div></div>
        <p class="tiny" style="margin:12px 0 0" data-testid="vs-price-label">${esc(sourceLabel())}</p>`; }
    else if (L.status === 'error') priceHtml = `<p class="dim">Price data isn't available right now. <button class="btn ghost sm" data-a="live-retry">Try again</button></p>`;
    else priceHtml = '<p class="dim">Loading public prices…</p>';
  } else {
    const rows = D.st.inventory.map(u => ({ u, gap: u.comps[comp.id] - u.price })).filter(x => x.gap != null && !isNaN(x.gap));
    const ol = rows.filter(r => r.gap > 0).sort((a, b) => b.gap - a.gap).slice(0, 5), cl = rows.filter(r => r.gap < 0).sort((a, b) => a.gap - b.gap).slice(0, 5);
    priceHtml = `<div class="row wrap" style="gap:14px"><div class="grow" style="min-width:260px"><p class="h-eyebrow">${esc(own)} is lower</p>${ol.map(r => `<div class="fr" style="grid-template-columns:1fr auto"><span>${esc(vehName(r.u))}</span><b class="num pos-below">${money(r.gap)} lower</b></div>`).join('')}</div>
      <div class="grow" style="min-width:260px"><p class="h-eyebrow">${esc(cn)} is lower</p>${cl.map(r => `<div class="fr" style="grid-template-columns:1fr auto"><span>${esc(vehName(r.u))}</span><b class="num pos-above">${money(-r.gap)}</b></div>`).join('')}</div></div><p class="tiny" style="margin:12px 0 0">Fictional example prices.</p>`;
  }
  // projection
  const ourR = Math.max(0.1, +c.ourResp || 1), compR = Math.max(0, +c.compResp || 0); const first = ourR < compR; const shift = first ? c.extraAppts : 0;
  const base = c.leads * c.baseAppt / 100; const conv = (c.show / 100) * (c.close / 100);
  const A = { appts: base + shift, sold: (base + shift) * conv }, B = { appts: base - shift, sold: Math.max(0, base - shift) * conv };
  const P = '<span class="extag">Projection · simulated</span>';
  return `<div class="section" data-testid="vs-section"><div class="sh"><h2>vs. ${esc(cn)}</h2><span class="grow"></span><label class="lab" style="margin:0">Your store</label><select class="inp" style="width:auto;max-width:100%;min-width:0" data-in="tenant" data-testid="vs-store">${tSel}</select></div>
  <div class="card pad"><div class="headline" data-testid="vs-headline">Beat ${esc(cn)} on price where it matters, answer first, win more of the local market.</div>
    <div class="row wrap" style="gap:14px;margin-top:14px"><div class="res grow"><div class="tiny">Projected extra cars / month for ${esc(own)}</div><div class="n num" data-testid="vs-extra-cars">+${(shift * conv).toFixed(1)}</div><div class="tiny">Projection · simulated · not ${esc(cn)}'s actual performance</div></div>
      <div class="res grow"><div class="tiny">Projected extra gross / month</div><div class="n num" data-testid="vs-extra-gross">${money(shift * conv * c.gross)}</div><div class="tiny">Projection · simulated · from your inputs above</div></div></div></div>
  <div class="card pad" style="margin-top:14px"><div class="row"><h3 style="font-size:17px">Price position</h3><span class="grow"></span>${live ? '<span class="extag">Real public data</span>' : '<span class="extag">Example data</span>'}</div><div style="margin-top:12px">${priceHtml}</div></div>
  <div class="card pad" style="margin-top:14px"><div class="row wrap"><h3 style="font-size:17px">Speed and market share</h3><span class="grow"></span>${P}</div>
    <div class="calc-in" style="grid-template-columns:repeat(3,1fr);margin-top:12px"><div><label class="lab">Your response time with Dealer Bot (min)</label><input class="inp num" type="number" min="0" step="any" value="${c.ourResp}" data-in="calc" data-k="ourResp" data-testid="calc-ourResp"></div>
      <div><label class="lab">Assumed ${esc(cn)} response time (min)</label><input class="inp num" type="number" min="0" step="any" value="${c.compResp}" data-in="calc" data-k="compResp" data-testid="calc-compResp"></div>
      <div><label class="lab">Baseline appointment rate, both stores (%)</label><input class="inp num" type="number" min="0" step="any" value="${c.baseAppt}" data-in="calc" data-k="baseAppt" data-testid="calc-baseAppt"></div></div>
    <div class="vs" style="margin-top:14px" data-testid="vs-table"><div class="h"></div><div class="h us">${esc(own)} with Dealer Bot</div><div class="h">${esc(cn)} without (assumed)</div>
      <div>Response time</div><div class="us num">${ourR} min</div><div class="num">${compR} min <span class="tiny">(your assumption)</span></div>
      <div>Leads worked / month</div><div class="us num">${c.leads}</div><div class="num">${c.leads} <span class="tiny">(assumed same volume)</span></div>
      <div>Appointments / month</div><div class="us num">${A.appts.toFixed(0)}</div><div class="num">${B.appts.toFixed(0)}</div>
      <div>Cars sold / month</div><div class="us num">${A.sold.toFixed(1)}</div><div class="num">${B.sold.toFixed(1)}</div>
      <div style="border-bottom:0">Gross / month</div><div class="us num" style="border-bottom:0">${money(A.sold * c.gross)}</div><div class="num" style="border-bottom:0">${money(B.sold * c.gross)}</div></div>
    <p class="tiny" style="margin:12px 0 0" data-testid="vs-proj-label">Projection · simulated · not ${esc(cn)}'s actual performance. Both columns use your inputs: the same lead volume, baseline appointment rate (${c.baseAppt}%), show rate and close rate. The store that answers first gets your "extra appointments" (${c.extraAppts}) from shoppers who contact both. ${first ? '' : `With these inputs ${esc(own)} doesn't answer first, so no appointments shift.`} Only the advertised prices above are real data.</p></div></div>`;
}

/* ---------------- onboarding ---------------- */
let ob = { step: 1, name: '', url: '', brands: [], brandOther: '', comps: [{ name: '', url: '' }], job: null, tenantId: null, error: null, apiDown: false, poll: null, log: [] };
const BRANDS = ['Chevrolet', 'Cadillac', 'GMC', 'Buick', 'Ford', 'Toyota', 'Honda', 'Nissan', 'Hyundai', 'Kia', 'Jeep', 'Ram', 'Subaru', 'BMW', 'Mercedes-Benz', 'Lexus'];
D.onboardingView = () => {
  const steps = ['Your store', 'Competitors', 'Pull prices', 'Connect'];
  return `<div class="login" style="align-items:flex-start"><div class="topl"><a class="wordmark" href="../"><span class="wdot"></span>Dealer Bot</a><a class="btn ghost sm" href="#/inbox" data-testid="ob-exit">Exit setup</a></div>
  <div class="login-card" style="max-width:640px" data-testid="onboarding"><p class="h-eyebrow" style="margin:0 0 8px">Get started · step ${ob.step} of 4</p>
    <div class="row" style="gap:6px;margin-bottom:18px">${steps.map((s, i) => `<div class="grow" style="height:4px;border-radius:9px;background:${i < ob.step ? '#f5f5f7' : '#2a2a2e'}"></div>`).join('')}</div>
    ${[null, obStep1, obStep2, obStep3, obStep4][ob.step]()}</div></div>`;
};
function obStep1() { return `<h1>Your dealership</h1><p class="dim" style="margin:0 0 18px">We read your public website to pull inventory and prices. No logins needed.</p>
  <div class="field"><label class="lab" for="ob-name">Store name</label><input class="inp" id="ob-name" data-in="ob-name" value="${esc(ob.name)}" placeholder="e.g. Example Motors" data-testid="ob-name"></div>
  <div class="field"><label class="lab" for="ob-url">Website URL</label><input class="inp" id="ob-url" data-in="ob-url" value="${esc(ob.url)}" placeholder="https://www.yourstore.com" inputmode="url" data-testid="ob-url"></div>
  <div class="field"><span class="lab">Brands you sell</span><div class="row wrap" style="gap:6px">${BRANDS.map(b => `<button type="button" class="fbtn ${ob.brands.includes(b) ? 'on' : ''}" data-a="ob-brand" data-b="${b}" data-testid="ob-brand">${b}</button>`).join('')}</div>
    <input class="inp" style="margin-top:8px" data-in="ob-brand-other" value="${esc(ob.brandOther)}" placeholder="Other brands (comma separated)"></div>
  ${ob.error ? `<p class="small" style="color:var(--bad)">${esc(ob.error)}</p>` : ''}
  <div class="row"><span class="grow"></span><button class="btn" data-a="ob-next" data-testid="ob-next">Continue</button></div>`; }
function obStep2() { const b = allBrands()[0] || 'same-brand'; return `<h1>Who do you compete with?</h1><p class="dim" style="margin:0 0 18px">Add one or more nearby stores. Same-brand (${esc(b)}) dealers give the cleanest price comparisons.</p>
  ${ob.comps.map((c, i) => `<div class="card pad" style="margin-bottom:10px"><div class="row"><b>Competitor ${i + 1}</b><span class="grow"></span>${ob.comps.length > 1 ? `<button class="btn ghost sm" data-a="ob-comp-del" data-i="${i}">Remove</button>` : ''}</div>
    <label class="lab" style="margin-top:10px">Name</label><input class="inp" data-in="ob-comp-name" data-i="${i}" value="${esc(c.name)}" placeholder="e.g. Example North ${esc(b)}" data-testid="ob-comp-name">
    <label class="lab" style="margin-top:10px">Website URL</label><input class="inp" data-in="ob-comp-url" data-i="${i}" value="${esc(c.url)}" placeholder="https://www.competitor.com" inputmode="url" data-testid="ob-comp-url"></div>`).join('')}
  ${ob.comps.length < 5 ? '<button class="btn ghost sm" data-a="ob-comp-add" data-testid="ob-comp-add">+ Add another competitor</button>' : ''}
  ${ob.error ? `<p class="small" style="color:var(--bad)">${esc(ob.error)}</p>` : ''}
  <div class="row" style="margin-top:18px"><button class="btn ghost" data-a="ob-back">Back</button><span class="grow"></span><button class="btn" data-a="ob-start" data-testid="ob-start">Pull my inventory and prices</button></div>`; }
function obStep3() {
  const j = ob.job; const total = j && j.progress ? j.progress.stores_total : 1 + ob.comps.length; const done = j && j.progress ? j.progress.stores_done : 0;
  const pctv = j && j.status === 'done' ? 100 : Math.round(100 * done / Math.max(1, total)) * .9 + (j && j.status === 'running' ? 8 : 2);
  const finished = j && ['done', 'needs_feed', 'error'].includes(j.status);
  return `<h1>Pulling your inventory and competitor prices…</h1><p class="dim" style="margin:0 0 18px">We read each store's public website politely (rate-limited), then match models and trims.</p>
  ${ob.apiDown ? `<div class="banner warn" style="margin:0 0 14px" data-testid="ob-api-down">Our sync service isn't reachable right now${ob.error ? ` (${esc(ob.error)})` : ''}. Your dealership is saved in this browser with simulated operations data, and our team can finish the price sync with you.</div>`
    : `<div class="bar" style="height:12px"><i style="width:${Math.min(100, pctv)}%;background:#f5f5f7;transition:width .6s"></i></div>
    <p class="small" style="margin:10px 0 0" data-testid="ob-job-status">${j ? esc(({ queued: 'Queued…', running: 'Reading websites…', done: 'Done', needs_feed: 'Needs an inventory feed', error: 'Something went wrong' })[j.status] || j.status) : 'Starting…'} · ${done} of ${total} stores</p>
    ${j && j.message ? `<p class="tiny">${esc(j.message)}</p>` : ''}
    ${j && j.progress && j.progress.detail && j.progress.detail.length ? `<ul class="tiny" style="padding-left:18px">${j.progress.detail.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    ${j && j.counts ? `<div class="tiny" style="margin-top:8px">${Object.entries(j.counts).filter(([k, v]) => v && typeof v === 'object').map(([k, v]) => `${esc(k)}: ${v.units ?? '–'} units, ${v.priced ?? '–'} priced (${esc(v.status || '')})`).join('<br>')}</div>` : ''}
    ${j && j.status === 'needs_feed' ? '<div class="banner warn" style="margin:12px 0 0">We couldn\'t read inventory from the public site automatically. That usually means we need a feed (CSV/XML/API) from your website vendor or DMS. Our team will set it up with you.</div>' : ''}`}
  <div class="row" style="margin-top:18px"><span class="grow"></span><button class="btn" data-a="ob-next" data-testid="ob-continue" ${finished || ob.apiDown ? '' : 'disabled'}>Continue</button></div>
  ${!finished && !ob.apiDown ? '<p class="tiny" style="margin-top:8px">This can take a few minutes for larger stores. You can continue once it finishes.</p><button class="btn ghost sm" data-a="ob-skip-wait" data-testid="ob-skip-wait">Continue now, finish in the background</button>' : ''}`;
}
function obStep4() {
  const id = String(ob.name || 'your-store').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'your-store'; // readable slug, never the secret tenant id
  const item = (t, need) => `<div class="appt" style="grid-template-columns:1fr auto"><span><b>${t}</b><div class="tiny">${need}</div></span><span>${chip('Requires setup with our team', 'warn')}</span></div>`;
  return `<h1>Connect your systems</h1><p class="dim" style="margin:0 0 18px">Until these are connected, the inbox, social and metrics use simulated data, clearly labeled. Pricing uses your real public prices.</p>
  <div class="card" style="margin-bottom:12px"><div class="pad" style="padding-bottom:0"><p class="h-eyebrow">Connect lead sources</p></div><div class="list" style="border:0">
    ${item('Lead forwarding address', `Your per-dealer forwarding address is issued when your inbound email domain is set up with Dealer Bot; until then no address exists and no email is received.`)}
    ${item('Add it at each lead provider', 'Ask CarGurus, Cars.com, Autotrader, TrueCar, your website vendor and Facebook lead ads to add it as an additional ADF/XML recipient. Keep your CRM address as is.')}
    ${item('Test lead per provider', "We confirm each source parses correctly before go-live.")}</div></div>
  <div class="card" style="margin-bottom:12px"><div class="pad" style="padding-bottom:0"><p class="h-eyebrow">Connect social</p></div><div class="list" style="border:0">
    ${item('Facebook & Instagram', 'Business Page and Instagram professional account access for scheduling (after approval).')}${item('Google Business Profile', 'Manager access to post updates and reply to reviews.')}${item('TikTok', 'TikTok business account (optional).')}</div></div>
  ${D.vinWizardCard ? D.vinWizardCard(ob.tenantId, ob.name) : ''}
  <div class="card" style="margin-bottom:12px"><div class="pad" style="padding-bottom:0"><p class="h-eyebrow">Connect CRM / DMS</p></div><div class="list" style="border:0">
    ${item('CRM write-back', 'Your CRM\'s ADF intake address so approved follow-ups are logged on the lead. Your CRM vendor confirms duplicate-lead handling first.')}${item('Inventory feed (only if needed)', 'A CSV/XML feed from your website vendor or DMS if your public site can\'t be read.')}${item('Approver and send window', 'Who approves drafts, the "from" identity, and quiet hours (default 9:00 a.m.–8:00 p.m.).')}</div></div>
  <div class="row" style="margin-top:18px"><span class="grow"></span><button class="btn" data-a="ob-finish" data-testid="ob-finish">Open ${esc(ob.name || 'my dealership')}</button></div>`;
}
D.wizardTenantId = () => ob.tenantId;
const allBrands = () => [...ob.brands, ...ob.brandOther.split(',').map(s => s.trim()).filter(Boolean)];
const normUrl = u => { u = (u || '').trim(); if (!u) return ''; if (!/^https?:\/\//i.test(u)) u = 'https://' + u; try { const x = new URL(u); return x.protocol === 'https:' || x.protocol === 'http:' ? x.href : ''; } catch { return ''; } };
async function obStart() {
  ob.error = null; const comps = ob.comps.filter(c => c.name.trim() || c.url.trim());
  for (const c of comps) if (!c.name.trim() || !normUrl(c.url)) { ob.error = 'Each competitor needs a name and a valid website URL.'; D.render(); return; }
  if (!comps.length) { ob.error = 'Add at least one competitor.'; D.render(); return; }
  ob.comps = comps; ob.step = 3; ob.job = null; ob.apiDown = false; D.render();
  const body = { store_name: ob.name.trim(), website_url: normUrl(ob.url), brands: allBrands(), competitors: comps.map(c => ({ name: c.name.trim(), website_url: normUrl(c.url), brands: allBrands() })) };
  try {
    const r = await fetch(D.API + 'tenants', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) });
    const ct = r.headers.get('content-type') || ''; const j = ct.includes('json') ? await r.json() : null;
    if (!r.ok || !j) { ob.apiDown = true; ob.error = j && j.error ? j.error + (j.details ? ': ' + j.details.join('; ') : '') : `HTTP ${r.status}`; if (r.status === 400) { ob.apiDown = false; ob.step = 2; ob.error = 'Please check the details: ' + (j.details || [j.error]).join('; '); } saveLocalTenant(null); D.render(); return; }
    ob.tenantId = j.id; saveLocalTenant(j.id); ob.job = { status: 'queued', progress: { stores_total: 1 + comps.length, stores_done: 0, detail: [] } }; D.render(); pollJob(j.job_id);
  } catch (e) { ob.apiDown = true; ob.error = 'network error'; saveLocalTenant(null); D.render(); }
}
function saveLocalTenant(apiId) {
  const id = apiId || ('local-' + (ob.name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'store') + '-' + Math.random().toString(36).slice(2, 5));
  ob.tenantId = id; const cfg = { id, name: ob.name.trim(), website: normUrl(ob.url), brands: allBrands(), kind: apiId ? 'live' : 'local', origin: apiId ? 'api-private' : 'local',
    competitors: ob.comps.map((c, i) => ({ id: apiId ? undefined : 'c' + i, name: c.name.trim(), website: normUrl(c.url) })), primaryCompetitor: apiId ? undefined : 'c0' };
  D.meta.localTenants = (D.meta.localTenants || []).filter(t => t.id !== id).concat([cfg]); D.saveMeta();
}
function pollJob(jid) {
  clearTimeout(ob.poll);
  const go = async () => { try { const j = await D.getJSON(D.API + 'jobs/' + encodeURIComponent(jid), 5000); ob.job = j; if (D.route()[0] === 'onboarding' && ob.step === 3) D.render();
      if (!['done', 'needs_feed', 'error'].includes(j.status)) ob.poll = setTimeout(go, 2000); } catch (e) { ob.poll = setTimeout(go, 4000); } };
  go();
}
async function obFinish() {
  clearTimeout(ob.poll); const id = ob.tenantId;
  if (id && !id.startsWith('local-')) { try { const t = await D.getJSON(D.API + 'tenants/' + encodeURIComponent(id), 4000); const n = D.normalizeTenant({ ...t, kind: 'live' });
      D.meta.localTenants = (D.meta.localTenants || []).filter(x => x.id !== id).concat([{ ...n, origin: 'api-private' }]); D.saveMeta(); } catch { } }
  const list = D.tenants.filter(t => t.id !== id); const cfg = (D.meta.localTenants || []).find(t => t.id === id); if (cfg) list.push(D.normalizeTenant(cfg)); D.tenants = list;
  if (!D.meta.user) D.meta.user = { email: 'manager@example-motors.com' }; D.meta.role = 'manager'; D.saveMeta();
  D.selectTenant(id); D.toast(`Welcome, ${D.storeName()}`, 'Pricing uses your real public prices. Inbox and social are simulated until your lead sources are connected.');
  ob = { step: 1, name: '', url: '', brands: [], brandOther: '', comps: [{ name: '', url: '' }], job: null, tenantId: null, error: null, apiDown: false, poll: null };
  location.hash = '#/pricing';
}

/* ---------------- actions / inputs ---------------- */
D.onAction = (a, el) => { const ds = el.dataset;
  switch (a) {
    case 'pf-pos': pf.pos = ds.p; D.render({ keepScroll: true }); break;
    case 'price-match': { const d = D.st.drops.find(x => x.id === ds.drop); D.queuePriceMatch(d); D.toast('Price-match decision queued', 'Waiting for manager approval in the queue.', '#/queue'); D.commit(); break; }
    case 'reprice': { const u = D.unitOf(ds.stock); const n = D.st.leads.filter(l => { const lu = D.unitOf(l.stock); return lu && lu.model === u.model; }).length;
      D.modal(`Reprice ${vehName(u)}`, `<p class="dim small" style="margin-top:0">Stock ${u.stock} · current advertised ${money(u.price)} · market avg ${money(position(u).avg)}</p><label class="lab">New advertised price</label><input class="inp num" type="number" id="rp-price" value="${Math.round(u.price - 500)}" data-testid="reprice-input">
        <p class="tiny">${n} shopper${n === 1 ? '' : 's'} interested in a ${esc(u.model)} will get a price-drop alert draft (in the approval queue) if you lower the price. Simulated: nothing changes on a real website.</p>`,
        `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="reprice-save" data-stock="${u.stock}" data-testid="reprice-save">Save price</button>`); break; }
    case 'reprice-save': { const u = D.unitOf(ds.stock); const v = +$('#rp-price').value; if (!v || v < 1000) return; const r = D.reprice(u, v); D.closeModal();
      D.toast(`Repriced to ${money(v)}`, r.drafts ? `${r.drafts} price-drop alert draft${r.drafts === 1 ? '' : 's'} added to the approval queue.` : 'No price-drop alerts (price not lower or no matching shoppers).', r.drafts ? '#/queue' : null); D.commit(); break; }
    case 'live-retry': D.live = { status: 'idle' }; loadLive(true); break;
    case 'live-match': liveMatch(ds.k); break;
    case 'live-reprice': { const u = (D.live.inv.units || []).find(x => x.vin === ds.vin); D.modal(`Reprice ${u.year} ${u.model} ${u.trim || ''} (simulated)`, `<p class="dim small" style="margin-top:0">Public advertised price ${money(u.advertised_price_with_fees)} · captured ${esc(fmtCT(u.captured_at))}</p><label class="lab">New advertised price</label><input class="inp num" type="number" id="lrp-price" value="${Math.round(u.advertised_price_with_fees - 500)}">
        <p class="tiny">Simulated: nothing changes on your website. Simulated shoppers interested in a ${esc(u.model)} get price-drop alert drafts in the approval queue.</p>`, `<button class="btn ghost" data-a="close-modal">Cancel</button><button class="btn" data-a="live-reprice-save" data-vin="${esc(u.vin)}">Save (simulated)</button>`); break; }
    case 'live-reprice-save': { const u = (D.live.inv.units || []).find(x => x.vin === ds.vin); const v = +$('#lrp-price').value; if (!v) return; D.st.priceOverrides = D.st.priceOverrides || {}; D.st.priceOverrides[u.vin] = v;
      const r = v < u.advertised_price_with_fees ? liveDrops(u.model, u.trim, u.year, u.advertised_price_with_fees, v) : { drafts: 0 }; D.closeModal(); D.toast(`Simulated reprice ${money(v)}`, `${r.drafts} price-drop alert drafts added to the approval queue.`); D.commit(); break; }
    case 'soc-platform': soc.platform = ds.p; D.render({ keepScroll: true }); break;
    case 'soc-variant': { const u = D.unitOf(soc.stock); soc.variant = +ds.v; soc.caption = D.CAPTION_T[soc.variant](u); D.render({ keepScroll: true }); break; }
    case 'soc-schedule': { const u = D.unitOf(soc.stock); const at = new Date(`${soc.date}T${soc.time || '12:00'}`).getTime(); if (isNaN(at)) return;
      const p = { id: 'P' + (++D.st.seq), stock: u.stock, platform: soc.platform, caption: soc.caption, at, status: 'pending' }; D.st.posts.push(p);
      D.addQueue({ type: 'social', postId: p.id, title: `${soc.platform} post · ${vehName(u)}`, body: soc.caption });
      D.toast('Post sent for approval', `${soc.platform} · ${fmtDT(at)} · simulated, nothing is posted`, '#/queue'); soc.caption = null; D.commit(); break; }
    case 'review-draft': { const r = D.st.reviews.find(x => x.id === ds.r); r.status = 'drafted'; D.addQueue({ type: 'review', reviewId: r.id, title: `Review reply · ${r.author} · ${r.rating}★`, body: D.genReviewReply(r) }); D.toast('Review reply drafted', 'Waiting in the approval queue.', '#/queue'); D.commit(); break; }
    case 'ob-brand': { const b = ds.b; ob.brands = ob.brands.includes(b) ? ob.brands.filter(x => x !== b) : [...ob.brands, b]; D.render(); break; }
    case 'ob-next': if (ob.step === 1) { if (!ob.name.trim() || !normUrl(ob.url)) { ob.error = 'Enter your store name and a valid website URL.'; D.render(); return; } if (!allBrands().length) { ob.error = 'Pick at least one brand.'; D.render(); return; } ob.error = null; ob.step = 2; }
      else if (ob.step === 3) ob.step = 4; D.render(); break;
    case 'ob-skip-wait': ob.step = 4; D.render(); break;
    case 'ob-back': ob.step = Math.max(1, ob.step - 1); ob.error = null; D.render(); break;
    case 'ob-comp-add': ob.comps.push({ name: '', url: '' }); D.render(); break;
    case 'ob-comp-del': ob.comps.splice(+ds.i, 1); D.render(); break;
    case 'ob-start': obStart(); break;
    case 'ob-finish': obFinish(); break;
  } };
D.onInput = (k, el) => {
  if (k === 'pf-q') { pf.q = el.value; D.render({ keepFocus: true, keepScroll: true }); }
  else if (k === 'soc-caption') { soc.caption = el.value; const pv = $('[data-testid=soc-preview]'); if (pv) pv.innerHTML = preview(D.unitOf(soc.stock), soc.platform, soc.caption); }
  else if (k === 'calc') { const c = calc(); const v = parseFloat(el.value); c[el.dataset.k] = isNaN(v) ? 0 : v; D.saveSt(); D.render({ keepFocus: true, keepScroll: true }); }
  else if (k === 'ob-name') ob.name = el.value; else if (k === 'ob-url') ob.url = el.value; else if (k === 'ob-brand-other') ob.brandOther = el.value;
  else if (k === 'ob-comp-name') ob.comps[+el.dataset.i].name = el.value; else if (k === 'ob-comp-url') ob.comps[+el.dataset.i].url = el.value;
};
D.onChange = (k, el) => {
  if (k === 'soc-unit') { soc.stock = el.value; soc.caption = null; D.render({ keepScroll: true }); }
  else if (k === 'soc-date') soc.date = el.value; else if (k === 'soc-time') soc.time = el.value;
};
})();
