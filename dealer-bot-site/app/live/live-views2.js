/* Dealer Bot live app (part 4: inventory & prices, results, setup, welcome). */
(() => {
'use strict';
const { esc, money, api, S, UI, fmtDT, fmtISO, chip, dur, isMgr, emptyBox, HT } = window.DB;
const STATE_CHIP = { connected: ['ok', 'Connected'], in_progress: ['new', 'In progress'], requires_setup: ['warn', 'Requires setup'], test_only: ['test', 'Test outbox only'], error: ['bad', 'Needs attention'] };
const price = u => u.advertised_price_with_fees || u.advertised_headline_price;
const unitRow = u => `<tr><td><b>${esc(u.name)}</b><div class="tiny">${esc(u.exterior_color || '')} · stock ${esc(u.stock_number)}</div></td><td class="hide-m">${esc(u.condition)}</td><td class="r">${u.msrp ? money(u.msrp) : '–'}</td>
  <td class="r"><b>${u.call_for_price ? 'Call' : price(u) ? money(price(u)) : '–'}</b></td><td class="hide-m">${esc(u.status || '')}</td><td class="hide-m">${u.detail_url && /^https?:\/\//.test(u.detail_url) ? `<a href="${esc(u.detail_url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:underline">page</a>` : ''}</td></tr>`;
function syncProgress(job) {
  const p = job.progress || {}; const tot = p.stores_total || 1; const done = p.stores_done || 0; const pct = Math.min(96, Math.round(100 * done / tot * .9) + (job.status === 'running' ? 8 : 2));
  return `<div class="card pad" style="margin-bottom:14px" data-testid="sync-progress"><b>Reading your website and your competitors' websites…</b><div class="bar" style="height:10px;margin:12px 0"><i style="width:${pct}%;background:#f5f5f7;transition:width .6s"></i></div>
    <div class="small dim">${job.status === 'queued' ? 'Queued…' : 'Reading public pages, politely and rate-limited'} · ${done} of ${tot} stores</div>
    ${p.detail && p.detail.length ? `<ul class="tiny" style="padding-left:18px;margin:8px 0 0">${p.detail.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    ${job.counts ? `<div class="tiny" style="margin-top:6px">${Object.entries(job.counts).filter(([k, v]) => v && typeof v === 'object').map(([k, v]) => `${esc(k)}: ${v.units ?? '–'} vehicles, ${v.priced ?? '–'} priced (${esc(v.status || '')})`).join('<br>')}</div>` : ''}</div>`;
}
async function pricingView() {
  const [inv, pr, sy] = await Promise.all([api('GET', 'inventory?limit=60&' + new URLSearchParams({ condition: UI.inv.cond, q: UI.inv.q })), api('GET', 'pricing'), api('GET', 'sync')]);
  const job = sy.job; const running = job && ['queued', 'running'].includes(job.status); let head = '';
  if (running) head = syncProgress(job);
  else if (job && job.status === 'needs_feed') head = `<div class="banner warn" style="margin:0 0 14px" data-testid="needs-feed">We couldn't read inventory from your public website automatically. We need a CSV/XML/API feed from your website vendor. Nothing on this page is estimated.</div>`;
  else if (job && job.status === 'error') head = `<div class="banner warn" style="margin:0 0 14px">The last website read failed: ${esc(job.message || '')} ${isMgr() ? '<button class="btn ghost sm" data-a="resync">Try again</button>' : ''}</div>`;
  const src = inv.captured_at ? `<span class="simlabel" data-testid="source-label">Source: ${esc((inv.store && inv.store.website_url) || 'your website')} · read ${fmtISO(inv.captured_at)} · advertised prices, exactly as published${inv.stale ? ' · STALE: last refresh failed' : ''}</span>` : '';
  const c = inv.counts; let comp = '';
  if (pr.available && pr.competitors.length) {
    const ci = Math.min(UI.pricing.comp, pr.competitors.length - 1), cp = pr.competitors[ci];
    comp = `<div class="section"><div class="sh"><h2>Price comparison</h2><span class="simlabel" data-testid="cmp-label">Public advertised prices · ${esc(cp.name)} read ${fmtISO(cp.captured_at)} · gap = competitor − you</span></div>
      ${pr.competitors.length > 1 ? `<div class="filters" style="margin-bottom:10px">${pr.competitors.map((x, i) => `<button class="fbtn ${i === ci ? 'on' : ''}" data-a="pr-comp" data-i="${i}">${esc(x.name)}</button>`).join('')}</div>` : ''}
      <p class="small dim" style="margin:0 0 10px">${cp.priced_pairs} same year/make/model/trim matches with prices on both sides. ${cp.competitor_lower_count} where ${esc(cp.name)} is lower, ${cp.own_lower_count} where you're lower. Lowest-priced unit on each side. “Like for like” means both MSRPs are published and equal.</p>
      ${cp.pairs.length ? `<div class="card tscroll"><table class="tbl" data-testid="price-table"><thead><tr><th>Vehicle</th><th class="r">Yours</th><th class="r">${esc(cp.name)}</th><th class="r">Gap</th><th class="hide-m">Like for like</th></tr></thead><tbody>${cp.pairs.slice(0, 40).map(p => `<tr><td><b>${p.year} ${esc(p.model)} ${esc(p.trim)}</b><div class="tiny">${p.own_units} yours · ${p.competitor_units} theirs</div></td><td class="r">${money(p.own_price)}</td><td class="r">${money(p.competitor_price)}</td><td class="r ${p.gap < 0 ? 'neg' : 'pos'}">${p.gap > 0 ? '+' : ''}${money(p.gap)}</td><td class="hide-m">${p.like_for_like ? 'yes' : 'no'}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">No models matched with prices on both sides.</div>'}</div>`;
  } else if (!running) comp = `<div class="section"><div class="sh"><h2>Price comparison</h2></div>${emptyBox('No comparison yet', (pr.competitors && pr.competitors.length) ? 'Waiting for the first successful read of your and your competitors\' websites.' : 'No competitors were added.')}</div>`;
  const list = inv.units.length ? `<div class="card tscroll"><table class="tbl" data-testid="inv-table"><thead><tr><th>Vehicle</th><th class="hide-m">Type</th><th class="r">MSRP</th><th class="r">Advertised price</th><th class="hide-m">Status</th><th class="hide-m">Source</th></tr></thead><tbody>${inv.units.map(unitRow).join('')}</tbody></table></div><p class="tiny" style="margin-top:8px">Showing ${inv.units.length} of ${inv.total.toLocaleString()} matching vehicles.</p>` : (running ? '' : emptyBox('No inventory yet', 'Inventory appears here after the first successful read of your website.'));
  return `${head}<div class="toolbar"><div class="filters">${[['', 'All'], ['new', 'New'], ['used', 'Used']].map(([k, l]) => `<button class="fbtn ${UI.inv.cond === k ? 'on' : ''}" data-a="inv-c" data-c="${k}">${l}${c ? `<span class="n">${k === '' ? c.total : c[k]}</span>` : ''}</button>`).join('')}</div>
    <input class="inp search" type="search" placeholder="Search model, stock #, VIN, color" value="${esc(UI.inv.q)}" data-in="inv-q" aria-label="Search inventory">${isMgr() ? '<button class="btn ghost sm" data-a="resync" data-testid="resync">Re-read my website</button>' : ''}</div>${src ? `<div style="margin-bottom:12px">${src}</div>` : ''}${list}${comp}`;
}
const pctOf = (a, b) => b ? Math.round(100 * a / b) + '%' : '–';
async function resultsView() {
  const days = UI.days || 0; const m = await api('GET', 'metrics?days=' + days);
  const rng = `<div class="filters" style="margin-bottom:14px">${[[0, 'All time'], [30, 'Last 30 days'], [7, 'Last 7 days']].map(([v, l]) => `<button class="fbtn ${days === v ? 'on' : ''}" data-a="res-days" data-v="${v}">${l}</button>`).join('')}</div>`;
  if (m.empty) return `${rng}<div data-testid="results-empty">${emptyBox('No data yet', 'Results are calculated only from your real leads and real approved messages. Once leads arrive and replies go out, response time, replies and visits show up here. There are no sample numbers, projections or estimates on this page.' + (m.test_leads_excluded ? `<br><span class="tiny">${m.test_leads_excluded} test lead(s) are excluded from all numbers.</span>` : ''))}</div>`;
  const fr = m.first_response, dr = m.drafts;
  return `${rng}<div class="banner" style="margin:0 0 14px">${esc(m.note)}${m.test_leads_excluded ? ` ${m.test_leads_excluded} test lead(s) excluded.` : ''}</div>
  <div class="kpis kpis4" data-testid="kpis"><div class="card pad kpi"><p class="h-eyebrow">Real leads</p><div class="v">${m.leads}</div><div class="tiny">${m.opt_outs} opted out</div></div>
    <div class="card pad kpi"><p class="h-eyebrow">Median time to first response</p><div class="v" data-testid="kpi-median">${fr.median_seconds == null ? '–' : dur(fr.median_seconds)}</div><div class="tiny">${fr.answered} answered · ${fr.unanswered} not yet · ${fr.within_5_min} within 5 min</div></div>
    <div class="card pad kpi"><p class="h-eyebrow">Shoppers who replied</p><div class="v">${m.replies.leads_replied}</div><div class="tiny">of ${m.replies.leads_contacted} contacted (${pctOf(m.replies.leads_replied, m.replies.leads_contacted)})</div></div>
    <div class="card pad kpi"><p class="h-eyebrow">Visits set</p><div class="v">${m.appointments.set}</div><div class="tiny">${m.appointments.showed} showed · ${m.appointments.no_show} no-show</div></div></div>
  <div class="grid2" style="margin-top:16px"><div class="card pad"><p class="h-eyebrow">Approval activity</p><table class="tbl"><tbody>
    ${[['Drafts created', dr.created], ['Waiting for approval', dr.waiting], ['Approved as written', dr.approved_as_written], ['Edited, then approved', dr.edited_then_approved], ['Rejected', dr.rejected], ['Delivered', dr.sent], ['Texts held (no documented consent)', dr.texts_held_no_consent], ['Approved, waiting for send window', dr.scheduled_for_window], ['Approved, not delivered (provider needs setup)', dr.approved_not_delivered]].map(([k, v]) => `<tr><td>${k}</td><td class="r"><b>${v}</b></td></tr>`).join('')}</tbody></table></div>
    <div class="card pad"><p class="h-eyebrow">Leads by source</p><table class="tbl"><tbody>${m.by_source.map(s => `<tr><td>${esc(s.source)}</td><td class="r"><b>${s.leads}</b></td></tr>`).join('')}</tbody></table>
    <p class="tiny" style="margin-top:10px">Sold, gross and ROI need your CRM/DMS connected, so they aren't shown.</p></div></div>`;
}
const ckList = it => `<div class="card" data-testid="checklist">${it.map(i => { const [c, l] = STATE_CHIP[i.state] || ['', i.state]; return `<div class="cl" data-testid="ck-${esc(i.key)}" data-state="${esc(i.state)}"><span><b>${esc(i.title)}</b><div class="tiny">${esc(i.detail)}</div></span><span>${chip(l, c)}</span></div>`; }).join('')}</div>`;
function settingsCard(t, TZS) {
  return `<form class="card pad" data-form="settings" data-testid="settings-card"><p class="h-eyebrow">Store settings</p><div class="grid2" style="margin-top:10px">
    <div><label class="lab">Store name</label><input class="inp" name="name" value="${esc(t.name)}"></div><div><label class="lab">Sales rep name on emails</label><input class="inp" name="rep_name" value="${esc(t.rep_name)}" placeholder="e.g. Alex Rivera"></div>
    <div style="grid-column:1/-1"><label class="lab">Store postal address (required in every email)</label><input class="inp" name="address" value="${esc(t.address)}" placeholder="street, city, state ZIP" data-testid="set-address"></div>
    <div><label class="lab">Store phone</label><input class="inp" name="phone" value="${esc(t.phone)}" placeholder="(555) 555-0100"></div><div><label class="lab">Reply-to email</label><input class="inp" name="reply_to" value="${esc(t.reply_to)}" type="email"></div>
    <div><label class="lab">Time zone</label><select class="inp" name="timezone">${TZS.map(([v, l]) => `<option value="${v}" ${t.timezone === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
    <div><label class="lab">Send window (store hours; you can narrow it, not widen it)</label><div class="row"><input class="inp" name="wo" type="number" min="9" max="19" value="${t.window[0]}"><span>to</span><input class="inp" name="wc" type="number" min="10" max="20" value="${t.window[1]}"></div></div></div>
    <label class="row" style="margin-top:12px;gap:8px"><input type="checkbox" class="cb" name="dom" ${t.email_domain_confirmed_at ? 'checked' : ''}> <span class="small">Our DNS admin has added SPF, DKIM and DMARC for the sending domain</span></label>
    <div class="row" style="margin-top:12px"><button class="btn sm" type="submit" data-testid="save-settings">Save settings</button><span id="settings-msg"></span></div></form>`;
}
async function setupView() {
  const [ck, tm, st, ob] = await Promise.all([api('GET', 'checklist'), api('GET', 'team'), api('GET', 'settings'), api('GET', 'outbox')]);
  const it = ck.items; const intake = isMgr() ? await api('GET', 'intake') : null; const audit = isMgr() ? (await api('GET', 'audit?limit=25')).audit : null;
  const done = it.filter(i => i.state === 'connected').length;
  return `<div class="stack"><div><h2 style="font-size:21px">Setup checklist</h2><p class="small dim" style="margin:4px 0 12px">${done} of ${it.length} connected. Anything marked “requires setup” is off and does nothing until it's connected. Dealer Bot never fakes a connection.</p>${ckList(it)}</div>
  ${intake ? `<div class="card pad" data-testid="intake-card"><p class="h-eyebrow">Lead intake addresses</p><p class="small dim" style="margin:6px 0 10px">Point your website forms, lead providers or CRM at these. Send the secret in the <code>X-Lead-Secret</code> header. ADF/XML and JSON are accepted.</p>
    <div class="stack" style="gap:8px"><div><span class="tiny">ADF / XML</span><code class="code" data-testid="adf-url">${esc(intake.adf_url)}</code></div><div><span class="tiny">JSON webhook</span><code class="code">${esc(intake.json_url)}</code></div><div><span class="tiny">Inbound email (raw message)</span><code class="code">${esc(intake.email_url)}</code></div></div>
    <p class="tiny" style="margin-top:10px">${esc(intake.email_hint)}</p>
    ${S.SECRET ? `<div class="banner" style="margin:10px 0 0" data-testid="secret-box"><b>Your intake secret (shown once):</b><code class="code" style="margin-top:6px" data-testid="secret-value">${esc(S.SECRET)}</code></div>` : ''}
    <div class="row" style="margin-top:12px"><button class="btn ghost sm" data-a="rotate" data-testid="rotate-secret">Generate a new secret</button><button class="btn sm" data-a="test-lead">Send a test lead</button></div></div>` : ''}
  ${isMgr() ? settingsCard(st, window.DB.TZS) : ''}
  <div class="card pad" data-testid="team-card"><p class="h-eyebrow">Team</p><table class="tbl"><tbody>${tm.members.map(m => `<tr><td><b>${esc(m.name)}</b><div class="tiny">${esc(m.email)}</div></td><td>${chip(m.role === 'manager' ? 'Manager' : 'Salesperson', '')}</td><td class="r">${isMgr() && m.id !== S.ME.user.id ? `<button class="btn ghost sm" data-a="rm-member" data-id="${esc(m.id)}">Remove</button>` : ''}</td></tr>`).join('')}
    ${tm.invites.map(i => `<tr><td>${esc(i.email)}<div class="tiny">invited · pending</div></td><td>${chip(i.role, 'warn')}</td><td></td></tr>`).join('')}</tbody></table>
    ${isMgr() ? `<form data-form="invite" class="row wrap" style="margin-top:12px"><input class="inp" name="email" type="email" placeholder="teammate@yourstore.com" style="flex:1;min-width:200px" required><select class="inp" name="role" style="width:auto"><option value="salesperson">Salesperson</option><option value="manager">Manager</option></select><button class="btn sm" type="submit">Create invite link</button></form><div id="invite-out"></div>` : ''}</div>
  <div class="card pad" data-testid="outbox-card"><p class="h-eyebrow">Test outbox</p><p class="small dim" style="margin:6px 0 10px">Messages for test leads land here instead of going to anyone. Nothing in this list was delivered.</p>
    ${ob.outbox.length ? `<table class="tbl"><tbody>${ob.outbox.slice(0, 8).map(o => `<tr><td>${esc(o.channel)} → ${esc(o.to_addr)}<div class="tiny">${esc(o.subject || o.body.slice(0, 80))}</div></td><td class="r tiny">${fmtDT(o.at)}</td></tr>`).join('')}</tbody></table>` : '<div class="tiny">Empty.</div>'}</div>
  ${audit ? `<details class="card" data-testid="audit-card"><summary>Audit log (latest ${audit.length})</summary><div class="pad"><table class="tbl"><tbody>${audit.map(a => `<tr><td>${esc(HT[a.action] || a.action)}<div class="tiny">${esc(a.user || 'system')}</div></td><td class="r tiny">${fmtDT(a.at)}</td></tr>`).join('')}</tbody></table></div></details>` : ''}</div>`;
}
async function welcomeView() {
  const [sy, ck] = await Promise.all([api('GET', 'sync'), api('GET', 'checklist')]);
  const job = sy.job; const running = !job || ['queued', 'running'].includes(job.status); const own = sy.own || {}; const cnt = own.counts || {};
  return `<div class="stack" style="max-width:820px" data-testid="welcome"><div><p class="h-eyebrow">Welcome</p><h2 style="font-size:26px">${esc(S.ME.tenant.name)} is set up</h2><p class="dim" style="margin:6px 0 0">We're reading your public website now. Here's what's real and what still needs to be connected.</p></div>
    ${running ? syncProgress(job || { status: 'queued', progress: {} }) : ''}
    ${job && job.status === 'done' ? `<div class="card pad" data-testid="sync-done"><b>Inventory read</b><div class="small dim" style="margin-top:6px">${(cnt.total || 0).toLocaleString()} vehicles (${cnt.new || 0} new, ${cnt.used || 0} used), ${cnt.with_price || 0} with a published price · read ${fmtISO(own.captured_at)}. ${sy.priced_pairs != null ? `${sy.priced_pairs} model/trim price matches against your competitors.` : ''}</div><div class="row" style="margin-top:12px"><a class="btn sm" href="#/pricing" data-testid="see-inventory">See inventory and price comparison</a></div></div>` : ''}
    ${job && job.status === 'needs_feed' ? `<div class="banner warn" style="margin:0" data-testid="needs-feed">We couldn't read inventory from your public site automatically. We need a CSV/XML/API feed from your website vendor.</div>` : ''}
    ${job && job.status === 'error' ? `<div class="banner warn" style="margin:0">The website read failed: ${esc(job.message || '')}. You can retry from Inventory &amp; prices.</div>` : ''}
    ${S.SECRET ? `<div class="card pad" data-testid="secret-box"><b>Your lead intake secret</b><div class="small dim" style="margin:6px 0 8px">Shown once. Give it to your lead provider or CRM (X-Lead-Secret header). You can generate a new one in Setup.</div><code class="code" data-testid="secret-value">${esc(S.SECRET)}</code></div>` : ''}
    <div><h3 style="margin-bottom:10px">Setup checklist</h3>${ckList(ck.items)}</div>
    <div class="row wrap"><a class="btn" href="#/inbox" data-testid="go-inbox">Go to my inbox</a><a class="btn ghost" href="#/setup">Open full setup</a></div></div>`;
}
Object.assign(window.DB, { pricingView, resultsView, setupView, welcomeView });
})();
