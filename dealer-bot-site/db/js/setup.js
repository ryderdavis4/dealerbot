// Connect your store, GM setup (targets vs pace, CSV uploads, go-live), 30-day plan and pilot request.
import { S, ACT, INP, SUB, $, $$, esc, usd, num, ct, ago, tag, toast, api, errText, isDemo, isAcct, isGM, canAct, invalidate, loadOv, loadConn, loadPlan, loadPace, loadGolive, loadInv, loadMoney, loadAn, repaint, tabsHtml, how, skeleton, ensureCsrf, resetTenant, roleLabel } from './core.js?v=3p2';
import * as P from './panels.js?v=3p2';

const dtag = () => (isDemo() ? 'DEMO' : 'ACTUAL');
const STAT = { connected: ['Connected', 'at'], needs_credentials: ['Needs credentials', 'none'], awaiting_vendor_approval: ['Awaiting vendor approval', 'above'], needs_setup: ['Needs setup', 'none'], ok: ['OK', 'at'], never_synced: ['Never synced', 'none'], failed: ['Failed', 'above'], error: ['Error', 'above'] };
const pill = s => { const x = STAT[s] || [String(s || '').replace(/_/g, ' '), 'none']; return `<span class="pos ${x[1]}">${esc(x[0])}</span>`; };
const wrap = (t, s) => { invalidate('conn', 'ov', 'golive', 'plan', 'pace', 'inv', 'an'); toast(t, s); return refresh(true); };
export async function refresh(force) { try { await Promise.allSettled([loadConn(force), loadOv(force), loadGolive(force), loadPace(force)]); } catch (_) {} repaint(); }
export async function loadConnect(force) { await Promise.allSettled([loadOv(force), loadConn(force), loadGolive(force), loadMoney(force), loadAn(force)]); if (!S.conn) await loadConn(force); }

/* ------------------------------------------------------------------ connect your store */
function unlocksFor(c) { return (c.unlocks || []).map(u => `<li>${esc(u)}</li>`).join(''); }
function wiring(C) {
  const w = C.website, f = C.feed || {}, prim = C.crm.find(x => x.primary) || C.crm.find(x => x.status === 'connected');
  const node = (k, status, v, sub, unlock) => `<div class="wnode ${status}"><span class="k">${k}</span><b>${v}</b><span class="src">${sub}</span><span class="unl">${unlock}</span></div>`;
  const invOK = w.status === 'ok' && w.units; const soldN = (S.money && S.money.deals) ? (S.money.deals.sold || 0) + (S.money.deals.lost || 0) : 0;
  const RIV = (w.competitors || []).length ? w.competitors : ((S.an && S.an.stores) || []).filter(x => x.id !== 'own').map(x => ({ name: x.name }));
  const nodes = [
    node('Website + inventory', invOK ? 'on' : 'off', invOK ? `${w.units} units` : 'Not connected', invOK ? `last synced ${esc(ct(w.last_synced))} ${w.simulated ? '(simulated)' : ''}` : 'Add your website or an inventory feed', 'Unlocks: live price reads, rival comparison, aging inventory'),
    node('Rival sites', RIV.length ? 'on' : 'off', `${RIV.length} watched`, RIV.map(x => esc((x.name || '').replace(/ \(fictional\)$/, ''))).join(', ') || 'none added yet', 'Unlocks: market table, price-match drafts, rival-drop alerts'),
    node('Lead source / CRM', prim && prim.status === 'connected' ? 'on' : 'off', prim && prim.status === 'connected' ? esc(prim.name) : 'Not connected', `${f.total_30d || 0} leads in 30 days · ${f.csv_total || 0} from CSV`, 'Unlocks: lead response, follow-ups, at-risk leads'),
    node('Sold Log (CSV)', soldN ? 'on' : 'off', soldN ? `${soldN} rows` : 'Not imported', soldN ? (isDemo() ? 'simulated outcomes (DEMO)' : 'outcomes measured') : 'needs a CRM sold-deals export', 'Unlocks: units and gross so far, proof log, pace'),
    node('Unit costs', (S.an && S.an.summary.margin.units_with_entered_cost) ? 'on' : 'off', S.an ? `${S.an.summary.margin.units_with_entered_cost || 0} of ${S.an.summary.margin.units_total} units` : 'Not entered', 'typed or imported by you, never guessed', 'Unlocks: margin check, floor guard'),
    node('Service / F&I / Retention', 'off', 'Not connected yet', 'needs a DMS or service feed', 'Unlocks: declined work, penetration, lease-end windows')].join('');
  return `<div class="wiring" data-testid="wiring">${nodes}</div><p class="src">Green = connected and flowing real data. Grey = not connected: those areas show “not connected” and never invented numbers. ${isDemo() ? 'This is the DEMO store, so simulated data fills website and rivals.' : ''}</p>`;
}
function siteTab(C) {
  const w = C.website, gm = C.can_manage;
  const st = STAT[w.status] || [w.status, 'none'];
  return `<div class="kpis k3"><div class="kpi"><span class="k">Website read</span><b class="v">${st[0]}</b><span class="s">${tag(w.tag)}${w.simulated ? ' simulated' : ''}</span></div><div class="kpi"><span class="k">Last synced</span><b class="v num">${w.last_synced ? esc(ago(w.last_synced)) : 'never'}</b><span class="s">${esc(ct(w.last_synced))}</span></div><div class="kpi"><span class="k">Units</span><b class="v num">${w.units ?? 0}</b><span class="s">${esc(w.source || 'public site read')}</span></div></div>
  <p class="src" data-testid="sync-cadence">Re-read about every ${w.resync_hours} hours${w.next_expected ? ' · next expected ' + esc(ct(w.next_expected)) : ''}. Reads honor robots.txt and each site's crawl delay. Not real time.</p>
  ${(w.failure_reasons || []).length ? `<div class="empty sm" role="alert" data-testid="sync-failures"><b>Why the last read had problems</b><ul class="pts sm">${w.failure_reasons.map(r => `<li>${esc(typeof r === 'string' ? r : JSON.stringify(r))}</li>`).join('')}</ul></div>` : w.status === 'ok' ? '<p class="src">No failures on the last read.</p>' : ''}
  ${w.feed_last ? `<p class="src" data-testid="feed-last">Inventory feed: ${w.feed_last.ok ? 'last import OK' : '<b>last import failed</b>'} ${esc(ct(w.feed_last.at))} · ${esc(w.feed_last.ok ? (w.feed_last.units ?? 0) + ' units' : (w.feed_last.reason || 'unknown reason'))}</p>` : ''}
  <h5 class="sh">Website(s) and inventory feed</h5>
  ${isDemo() ? '<p class="src">The DEMO store is read-only here. Create your own store in GM setup, then add your real website and feed here.</p>' : ''}
  <form class="mini" data-form="sites" data-testid="sites-form"><label class="lab" for="sw-1">Website address(es), up to 4</label>${[0, 1, 2, 3].map(i => `<input class="inp" id="sw-${i + 1}" name="u${i}" placeholder="${i ? 'Another rooftop or used-car site (optional)' : 'https://www.yourdealer.com'}" value="${esc(i === 0 ? (C.store.website || '') : (w.extra_sites || [])[i - 1] || '')}" ${gm ? '' : 'disabled'} style="margin-bottom:6px">`).join('')}
   <label class="lab" for="sw-feed">Inventory feed address (CSV file URL, optional)</label><input class="inp" id="sw-feed" name="feed_url" placeholder="https://feeds.example.com/inventory.csv" value="${esc(w.feed_url || '')}" ${gm ? '' : 'disabled'}>
   <p class="src">A feed URL must not contain a login. If it needs one, upload the CSV in GM setup instead. A valid CSV feed is re-imported every ${w.resync_hours} hours.</p>
   <div class="row wrap"><button class="btn pill primary sm" type="submit" ${gm && !isDemo() ? '' : 'disabled'} data-testid="sites-save">Save addresses</button><button class="btn pill sm" type="button" data-act="sync-now" ${gm && !isDemo() ? '' : 'disabled'} data-testid="sync-now" title="Reads your website and every rival site now. If you were using a CSV feed, this switches your inventory source back to the website.">Read my website now</button><button class="btn pill sm" type="button" data-act="feed-now" ${gm && !isDemo() && w.feed_url ? '' : 'disabled'} data-testid="feed-now">Import feed now</button></div>
   ${gm ? '' : '<p class="src">Only the General Manager can change connections.</p>'}</form>
  ${rivalsBlock(C)}`;
}
const SITEST = { ok: ['Read OK', 'at'], partial: ['Partly read', 'above'], needs_feed: ['Needs a feed', 'above'], error: ['Read failed', 'above'], blocked: ['Blocked', 'above'], never_synced: ['Not read yet', 'none'] };
const sitePill = s => { const x = SITEST[s] || [String(s || '').replace(/_/g, ' '), 'none']; return `<span class="pos ${x[1]}" data-testid="site-status">${esc(x[0])}</span>`; };
function siteRow(r, gm) {
  const m = r.matches;
  return `<div class="draft" data-testid="${r.kind === 'own' ? 'own-site' : 'rival-site'}"><div class="row wrap"><b>${esc((r.name || '').replace(/ \(fictional\)$/, ''))}</b>${sitePill(r.status)}${r.platform ? `<span class="pos none">${esc(r.platform)}</span>` : ''}<span class="src">${r.website_url ? esc(r.website_url) : ''}</span></div>
   <p class="src">${r.units != null ? `${r.units} units read (${r.priced_units ?? 0} with a posted price)` : 'No units read yet'} · ${r.captured_at ? 'read ' + esc(ct(r.captured_at)) + ' (' + esc(ago(r.captured_at)) + ')' : 'never read'}${r.stale ? ' · <b>showing the last good read (latest attempt failed)</b>' : ''}${m ? ` · ${m.priced_pairs ?? 0} priced model/trim matches with yours` : ''} ${r.units != null ? tag('ACTUAL') : ''}</p>
   ${r.note ? `<p class="src">${esc(r.note)}</p>` : ''}
   ${(r.reasons || []).length ? `<div class="empty sm" role="alert" data-testid="site-reasons"><b>${r.status === 'ok' ? 'Notes from the last read' : 'Why the last read had problems'}</b><ul class="pts sm">${r.reasons.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}
   ${r.kind === 'rival' && gm ? `<div class="row wrap"><button class="btn pill sm bad" data-act="rival-rm" data-id="${esc(r.id)}" data-testid="rival-remove">Remove</button></div>` : ''}</div>`;
}
function rivalsBlock(C) {
  const sv = C.sites, gm = C.can_manage && !isDemo();
  if (!sv) return '<div class="empty sm">Rival status is unavailable right now.</div>';
  const j = sv.job, running = j && (j.status === 'queued' || j.status === 'running');
  const jobLine = j ? `<p class="src" data-testid="sync-job">${running ? '<span class="spin"></span> ' : ''}Last read job: <b>${esc(j.status)}</b>${j.stores_total ? ` · ${j.stores_done || 0} of ${j.stores_total} sites done` : ''} · ${esc(j.message || '')} · started ${esc(ct(j.created_at))}${j.finished_at ? ', finished ' + esc(ct(j.finished_at)) : ''}</p>${running && (j.detail || []).length ? `<ul class="pts sm">${j.detail.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}` : '';
  return `<h5 class="sh">Your inventory source</h5>${siteRow(sv.own, gm)}
  <h5 class="sh">Rival dealer websites (${sv.rivals.length} of ${sv.max_rivals})</h5>
  ${sv.rivals.map(r => siteRow(r, gm)).join('') || `<div class="empty sm" data-testid="no-rivals"><b>No rival sites yet</b><p>${gm ? 'Add the website of each same-brand dealer you compete with. Dealer Bot reads their public listings and compares them with your units.' : isDemo() ? 'The DEMO store uses fictional rivals.' : 'Only the General Manager can add rivals.'}</p></div>`}
  ${gm ? `<form class="mini" data-form="rival-add" data-testid="rival-form"><div class="cgrid"><div><label class="lab" for="rv-url">Rival website</label><input class="inp" id="rv-url" name="website_url" placeholder="https://www.rivaldealer.com" data-testid="rival-url" ${sv.rivals.length >= sv.max_rivals ? 'disabled' : ''}></div>
     <div><label class="lab" for="rv-name">Rival name (optional)</label><input class="inp" id="rv-name" name="name" placeholder="e.g. Valley Chevrolet" data-testid="rival-name" ${sv.rivals.length >= sv.max_rivals ? 'disabled' : ''}></div></div>
     <div class="row wrap"><button class="btn pill primary sm" type="submit" data-testid="rival-add" ${sv.rivals.length >= sv.max_rivals ? 'disabled' : ''}>Add rival</button><button class="btn pill sm" type="button" data-act="rivals-check" data-testid="rivals-check" ${sv.rivals.length && !running ? '' : 'disabled'}>${running ? 'Checking…' : 'Check rivals now'}</button><button class="btn pill sm" type="button" data-act="open-market" data-testid="open-market">Open market table</button></div></form>` : ''}
  ${jobLine}
  ${how('Which dealer websites can be read?', `<ul class="pts sm">${(sv.supported_platforms || []).map(x => `<li><b>${esc(x.label)}</b>: ${esc(x.how)}</li>`).join('')}</ul><p>${esc(sv.polite || '')}</p><p>Prices are the advertised prices on each public site at the time of the read. They are not deal or out-the-door prices.</p>`)}`;
}
SUB['rival-add'] = async f => { const b = { website_url: f.website_url.value.trim() }; if (f.name.value.trim()) b.name = f.name.value.trim(); if (!b.website_url) { toast('Not added', 'Type the rival dealer\'s website address.'); return; }
  const btn = $('[type=submit]', f); btn.disabled = true;
  try { const r = await api('dbx', 'connect/rivals', b); await wrap('Rival added', r.note); } catch (e) { toast('Not added', errText(e)); btn.disabled = false; } };
ACT['rival-rm'] = async el => { if (!confirm('Stop watching this rival and delete its stored prices?')) return; try { await api('dbx', `connect/rivals/${encodeURIComponent(el.dataset.id)}/remove`, {}); await wrap('Rival removed'); } catch (e) { toast('Not removed', errText(e)); } };
let jobTimer = null;
function pollJob(n = 0) { clearTimeout(jobTimer); if (n > 180) return; jobTimer = setTimeout(async () => { invalidate('conn'); await loadConn(true).catch(() => {}); const j = S.conn && S.conn.sites && S.conn.sites.job; if (S.panel === 'connect') repaint();
  if (j && (j.status === 'queued' || j.status === 'running')) pollJob(n + 1); else { invalidate('an', 'ov', 'inv', 'events'); if (j) toast('Read finished', j.message || j.status); if (S.panel === 'connect') refresh(true); } }, 5000); }
ACT['rivals-check'] = async el => { el.disabled = true; try { const r = await api('engine', 'check-rivals', {}); await wrap(r.already_running ? 'Already checking' : 'Rival check queued', r.note); pollJob(); } catch (e) { toast('Rival check not started', errText(e)); el.disabled = false; } };
ACT['open-market'] = () => { invalidate('an', 'ov'); S.tab = 'market'; ACT.goto({ dataset: { k: 'reads' } }); };
ACT['goto-site'] = () => { S.tab = 'site'; ACT.goto({ dataset: { k: 'connect' } }); };
const CST = { connected_adf: ['Connected via ADF', 'at'], needs_setup: ['Needs setup', 'none'], awaiting_vendor_approval: ['Direct API: awaiting vendor approval', 'above'], not_applicable: ['Not needed', 'none'], configured_not_used: ['Set up, nothing sent yet', 'none'] };
const cpill = s => { const x = CST[s] || [String(s || '').replace(/_/g, ' '), 'none']; return `<span class="pos ${x[1]}">${esc(x[0])}</span>`; };
function kickCrm() { if (S.crmxLoading) return; S.crmxLoading = true; loadCrmX().finally(() => { S.crmxLoading = false; repaint(); }); }
async function loadCrmX(force) { if (S.crmx && !force) return S.crmx; try { S.crmx = await api('dbx', 'crm'); S.crmxErr = null; } catch (e) { S.crmxErr = e; } return S.crmx; }
function crmTab(C) {
  const X = S.crmx; if (!X) { if (S.crmxErr) return `<div class="empty" role="alert"><b>Could not load CRM setup</b><p>${esc(errText(S.crmxErr))}</p></div>`; kickCrm(); return skeleton('Loading CRM setup…'); }
  const gm = X.can_manage && !isDemo(), sel = S.ui.crm, o = X.outbound || {};
  const legacy = id => C.crm.find(c => c.id === id);
  const list = X.crms.map(c => `<div class="crm ${sel === c.id ? 'open' : ''}" data-testid="crm-${esc(c.id)}"><button class="crmh" data-act="crm" data-id="${esc(c.id)}" aria-expanded="${sel === c.id}"><b>${esc(c.name)}</b>${cpill(c.status)}${c.selected ? '<span class="pos at">Your CRM</span>' : ''}<span class="src">${esc(c.status_label)}</span></button>
   ${sel === c.id ? `<div class="crmb"><div class="cols2"><div><h5 class="sh">How it connects today</h5>${c.paths.map(p => `<div class="path"><span>${esc(p.label)}</span>${cpill(p.status)}</div>`).join('')}<p class="src">${esc(c.api_note)}</p><p class="src">${esc(c.partner_claim)}</p></div>
    <div><h5 class="sh">Setup guide: where to find it</h5><ol class="pts sm">${c.steps.map(x => `<li>${esc(x)}</li>`).join('')}</ol></div></div>
    ${legacy(c.id) && c.id !== 'generic' ? `<details class="how"><summary>Direct API credentials (optional, unused until the vendor approves access)</summary><div class="hb">${credForm(legacy(c.id), C.can_manage)}</div></details>` : ''}</div>` : ''}</div>`).join('');
  const opts = X.crms.map(c => `<option value="${esc(c.id)}" ${o.crm === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
  const out = isDemo() ? '<div class="empty sm">The DEMO store has no CRM. Create your store to set this up.</div>' : !gm ? '<p class="src">Only the General Manager can change CRM delivery.</p>' :
   `<form class="mini" data-form="crm-out" data-testid="crm-out-form"><div class="cgrid">
     <div><label class="lab" for="co-crm">Your CRM</label><select class="inp" id="co-crm" name="crm">${opts}</select></div>
     <div><label class="lab" for="co-mode">Send approved leads and appointments by</label><select class="inp" id="co-mode" name="mode" data-testid="crm-mode"><option value="off" ${o.mode === 'off' ? 'selected' : ''}>Off</option><option value="webhook" ${o.mode === 'webhook' ? 'selected' : ''}>ADF/XML to a webhook (HTTPS), works now</option><option value="email" ${o.mode === 'email' ? 'selected' : ''}>ADF/XML to the CRM's lead-intake email (OFF until email is configured)</option></select></div>
     <div><label class="lab" for="co-url">CRM webhook URL (HTTPS)</label><input class="inp" id="co-url" name="webhook_url" value="${esc(o.webhook_url || '')}" placeholder="https://your-crm-or-middleware.example/adf" data-testid="crm-webhook"></div>
     <div><label class="lab" for="co-em">Your CRM's ADF lead-intake email</label><input class="inp" id="co-em" name="email_to" value="${esc(o.email_to || '')}" placeholder="from your CRM administrator (see the guide)" data-testid="crm-email"></div>
     <div><label class="lab" for="co-hn">Webhook auth header name (optional)</label><input class="inp" id="co-hn" name="auth_header_name" value="${esc(o.auth_header_name || '')}" placeholder="Authorization or X-Api-Key"></div>
     <div><label class="lab" for="co-hv">Webhook auth header value (write-only)</label><input class="inp" id="co-hv" name="auth_header_value" type="password" autocomplete="off" placeholder="${o.has_auth_secret ? 'saved, encrypted (type to replace)' : ''}" data-secret="1"></div></div>
     <p class="src" data-testid="crm-email-off">Email delivery is <b>${X.email_provider === 'configured' ? 'available on this server but not enabled for CRM delivery yet' : 'OFF'}</b>: no email provider is configured. The ADF/XML is still built and you can preview it; nothing is emailed until Ryder connects a sending account.</p>
     <div class="row wrap"><button class="btn pill primary sm" type="submit" data-testid="crm-out-save">Save CRM delivery</button></div></form>`;
  const items = (X.pushable || []).map(it => `<div class="draft" data-testid="crm-item"><div class="row wrap"><b>${esc(it.title)}</b><span class="pos none">${esc(it.kind)}</span>${it.pushed ? '<span class="pos at">sent to CRM</span>' : ''}<span class="src">${esc(ct(it.approved_at || it.start))}</span></div>
     ${gm ? `<div class="row wrap"><button class="btn pill sm" data-act="crm-push" data-kind="${esc(it.kind)}" data-id="${esc(it.id)}" data-testid="crm-push" ${o.mode && o.mode !== 'off' ? '' : 'disabled title="Choose a delivery method first"'}>Send to CRM as ADF</button><button class="btn pill sm ghost" data-act="crm-adf" data-kind="${esc(it.kind)}" data-id="${esc(it.id)}">Preview ADF/XML</button></div>` : ''}</div>`).join('');
  const log = (X.pushes || []).slice(0, 8).map(p => `<li>${esc(ct(p.at))}: ${esc(p.kind)} ${esc(p.id)} by ${esc(p.mode)} · <b>${esc(p.result || '')}</b> ${esc(p.note || '')}</li>`).join('');
  return `<p class="src" data-testid="crm-note">${X.notes.map(esc).join(' ')} <b>${esc(X.partner_claim)}</b></p>
   <div class="crms">${list}</div>
   <h5 class="sh">Send to your CRM (ADF/XML)</h5>${out}
   ${S.ui.adf ? `<details class="how" open><summary>ADF/XML preview (nothing sent)</summary><div class="hb"><pre class="mono" style="white-space:pre-wrap;font-size:11px;max-height:280px;overflow:auto" data-testid="crm-adf-preview">${esc(S.ui.adf)}</pre></div></details>` : ''}
   <h5 class="sh">Approved leads and confirmed appointments</h5>${items || `<div class="empty sm">${isDemo() ? 'DEMO store: nothing to send.' : 'Nothing approved yet. A lead becomes sendable after a manager approves a reply; an appointment once it is confirmed. Test leads are never sent.'}</div>`}
   ${log ? `<h5 class="sh">Recent CRM deliveries</h5><ul class="pts sm" data-testid="crm-log">${log}</ul>` : ''}`;
}
SUB['crm-out'] = async f => { const b = { crm: f.crm.value, mode: f.mode.value }; ['webhook_url', 'email_to', 'auth_header_name', 'auth_header_value'].forEach(k => { const v = f[k].value.trim(); if (v) b[k] = v; });
  try { await api('dbx', 'crm/outbound', b); f.auth_header_value.value = ''; delete b.auth_header_value; await loadCrmX(true); toast('CRM delivery saved', b.mode === 'email' ? 'Email delivery stays OFF until an email provider is configured.' : 'Secrets are stored encrypted and never shown again.'); repaint(); }
  catch (e) { delete b.auth_header_value; toast('Not saved', errText(e)); } };
ACT['crm-push'] = async el => { el.disabled = true; try { const r = await api('dbx', 'crm/push', { kind: el.dataset.kind, id: el.dataset.id }); await loadCrmX(true); toast(r.ok ? 'Sent to your CRM' : 'Not delivered', r.note || r.result); repaint(); } catch (e) { toast('Not sent', errText(e)); el.disabled = false; } };
ACT['crm-adf'] = async el => { try { const r = await api('dbx', `crm/adf?kind=${encodeURIComponent(el.dataset.kind)}&id=${encodeURIComponent(el.dataset.id)}`); S.ui.adf = r.adf; repaint(); } catch (e) { toast('No preview', errText(e)); } };
function credForm(c, gm) {
  const lo = (S.ui.loginOnly || {})[c.id];
  const flds = lo ? c.login_fields : c.fields;
  if (c.has_credentials) return `<div class="vault" data-testid="cred-saved"><b>Credentials saved, encrypted.</b><span class="src">Saved ${esc(ct(c.saved_at))}${c.login_only ? ' · login-only (consent recorded)' : ''}. Stored encrypted on the server, never shown again and never logged. Only this connector can use them.</span>
    ${Object.keys(c.public_fields || {}).length ? `<span class="src">${Object.entries(c.public_fields).map(([k, v]) => esc(k + ': ' + v)).join(' · ')}</span>` : ''}
    <div class="row wrap">${gm ? `<button class="btn pill sm bad" data-act="revoke" data-id="${esc(c.id)}" data-testid="revoke-${esc(c.id)}">Revoke and delete</button><button class="btn pill sm" data-act="primary" data-id="${esc(c.id)}" ${c.primary ? 'disabled' : ''}>Make primary</button>` : ''}</div></div>`;
  if (!gm) return `<p class="src">${isDemo() ? 'Open your own store to add credentials.' : 'Only the General Manager can add credentials.'}</p>`;
  return `<form class="mini cred" data-form="cred" data-id="${esc(c.id)}" data-testid="cred-form" autocomplete="off">
    ${lo ? `<div class="warn" role="alert" data-testid="login-warning"><b>Login-only access is less safe.</b> Sharing a username and password gives broad access to that system and may break the vendor's terms. Prefer an API key. If you continue, the login is encrypted, used only by this connector, and you can revoke it any time.</div>` : '<p class="src">Prefer an API key or OAuth access token. They can be limited and revoked without changing your password.</p>'}
    ${flds.map(f => `<label class="lab" for="cr-${esc(c.id)}-${esc(f.key)}">${esc(f.label)}</label><input class="inp" id="cr-${esc(c.id)}-${esc(f.key)}" name="${esc(f.key)}" type="${f.secret ? 'password' : 'text'}" autocomplete="${f.secret ? 'new-password' : 'off'}" spellcheck="false" ${f.secret ? 'data-secret="1"' : ''} data-testid="cr-${esc(f.key)}">`).join('')}
    ${lo ? `<label class="chk"><input type="checkbox" name="consent" id="cr-consent-${esc(c.id)}" data-testid="login-consent"> I understand the warning and consent to Dealer Bot storing this login, encrypted, for this connector only.</label>` : ''}
    <div class="row wrap"><button class="btn pill primary sm" type="submit" data-testid="cred-save">Save encrypted</button>${c.auth === 'none' ? '' : `<button class="btn pill sm ghost" type="button" data-act="login-only" data-id="${esc(c.id)}" data-testid="login-only-toggle">${lo ? 'Use an API key instead' : 'I only have a login'}</button>`}</div>
    <p class="src">Encrypted at rest with a server-side key. Write-only: it is never sent back to this page. Isolated to this store.</p></form>`;
}
function intakeTab(C) {
  const i = C.intake, f = C.feed || {};
  return `<p class="src">Every store gets its own lead intake address. Point a lead provider, your website form or your CRM's lead feed at it and leads arrive in Dealer Bot. Nothing is sent back out without a manager approving it.</p>
  ${i ? `<dl class="kv" data-testid="intake-urls"><dt>ADF/XML</dt><dd class="mono sel">${esc(i.adf_url)}</dd><dt>JSON webhook</dt><dd class="mono sel">${esc(i.json_url)}</dd><dt>Forwarded email (parse)</dt><dd class="mono sel">${esc(i.email_url)}</dd>${S.crmx && S.crmx.inbound ? `<dt>Intake email address</dt><dd class="mono sel" data-testid="intake-email">${esc(S.crmx.inbound.email_address || S.crmx.inbound.email_format)}</dd>` : ''}</dl><p class="src">${esc(i.auth)}</p>${S.crmx && S.crmx.inbound ? `<p class="src">${esc(S.crmx.inbound.email_note)} ${esc(S.crmx.inbound.csv)}</p>` : ''}`
   : `<div class="empty sm" data-testid="intake-none"><b>${isDemo() ? 'Available on your own store' : 'Only the General Manager sees the intake addresses'}</b><p>${isDemo() ? 'The DEMO store has no real intake. Create your store in GM setup and each of these appears here.' : 'Ask the GM to share them with your lead providers.'}</p></div>`}
  <div class="kpis k3"><div class="kpi"><span class="k">Leads via feed / webhook</span><b class="v num">${(f.webhook_30d || 0) + (f.email_30d || 0)}</b><span class="s">last 30 days ${tag('ACTUAL')}</span></div><div class="kpi"><span class="k">Leads from CSV</span><b class="v num">${f.csv_total || 0}</b><span class="s">imported ${tag('ACTUAL')}</span></div><div class="kpi"><span class="k">Outbound</span><b class="v">OFF</b><span class="s">email and SMS are off</span></div></div>`;
}
export function connect() {
  const C = S.conn; if (C && !S.crmx && !S.crmxErr && !isDemo() && S.tab === 'intake') kickCrm(); if (!C) return skeleton('Loading connections…'); const t = S.tab || 'wiring';
  const n = C.crm.filter(x => x.status === 'connected').length + (C.website.status === 'ok' && C.website.units ? 1 : 0);
  const body = t === 'wiring' ? wiring(C) : t === 'site' ? siteTab(C) : t === 'crm' ? crmTab(C) : intakeTab(C);
  return `<p class="src">${isDemo() ? '<span class="tg tg-demo">DEMO DATA</span> You are looking at Example Motors. ' : ''}Connect your website, inventory and lead source. Each shows Connected, Needs credentials or Awaiting vendor approval, and what it unlocks. Email and SMS are OFF.</p>
  ${tabsHtml([['wiring', 'Wiring'], ['site', 'Website & inventory'], ['crm', 'CRM & leads', C.crm.length], ['intake', 'Lead intake']], t, 'ctab')}<div class="tabbody">${body}</div>`;
}
ACT.ctab = el => { S.tab = el.dataset.k; repaint(); };
ACT.crm = el => { S.ui.crm = S.ui.crm === el.dataset.id ? null : el.dataset.id; repaint(); };
ACT['login-only'] = el => { S.ui.loginOnly = S.ui.loginOnly || {}; S.ui.loginOnly[el.dataset.id] = !S.ui.loginOnly[el.dataset.id]; repaint(); };
SUB.cred = async f => {
  const id = f.dataset.id, body = {}; const lo = (S.ui.loginOnly || {})[id]; if (lo) body.login_only = true;
  for (const el of f.elements) { if (!el.name) continue; if (el.type === 'checkbox') { if (el.name === 'consent') body.consent = el.checked; continue; } if (el.value.trim() !== '') body[el.name] = el.value; }
  const sec = $$('[data-secret]', f); const btn = $('[type=submit]', f); btn.disabled = true;
  try { await api('dbx', `connect/connector/${encodeURIComponent(id)}`, body); sec.forEach(e => { e.value = ''; }); Object.keys(body).forEach(k => delete body[k]); await wrap('Credentials saved', 'Encrypted on the server. They cannot be read back.'); }
  catch (e) { Object.keys(body).forEach(k => delete body[k]); toast('Not saved', errText(e)); btn.disabled = false; }
};
ACT.revoke = async el => { if (!confirm('Revoke and permanently delete these saved credentials?')) return; try { await api('dbx', `connect/connector/${encodeURIComponent(el.dataset.id)}/revoke`, {}); await wrap('Revoked', 'The credential was deleted from the vault.'); } catch (e) { toast('Not revoked', errText(e)); } };
ACT.primary = async el => { try { await api('dbx', 'connect/primary', { id: el.dataset.id }); await wrap('Primary lead source set'); } catch (e) { toast('Not saved', errText(e)); } };
SUB.sites = async f => { const urls = [0, 1, 2, 3].map(i => f['u' + i].value.trim()).filter(Boolean); try { await api('dbx', 'connect/sites', { urls, feed_url: f.feed_url.value.trim() }); await wrap('Addresses saved', 'Use “Read my website now” to fetch inventory.'); } catch (e) { toast('Not saved', errText(e)); } };
ACT['sync-now'] = async el => { el.disabled = true; try { const r = await api('dbx', 'connect/sync', {}); await wrap(r.already_running ? 'Already reading' : 'Website read queued', r.note); pollJob(); } catch (e) { toast('Not started', errText(e)); el.disabled = false; } };
ACT['feed-now'] = async el => { el.disabled = true; try { const r = await api('dbx', 'connect/feed', {}); await wrap('Feed imported', (r.units ?? '') + ' units'); } catch (e) { toast('Feed import failed', errText(e)); await refresh(true); } };

/* ------------------------------------------------------------------ GM setup */
const SU = () => (S.ui.su = S.ui.su || { csv: {}, res: {}, busy: {}, mode: 'new', err: '' });
const stBadge = ok => ok ? '<span class="pill-s approved">Done</span>' : '<span class="pill-s pending">To do</span>';
const done = k => { const g = S.golive; const i = g && g.items.find(x => x.key === k); return !!(i && i.done); };
function csvCard(kind, title, need, help, cols, optional) {
  const Sx = SU(), c = Sx.csv[kind], res = Sx.res[kind], can = isAcct();
  const prev = c ? (() => { const lines = c.text.split(/\r?\n/).filter(l => l.trim()); return `<p class="src" data-testid="su-prev-${kind}">${esc(c.name || 'pasted text')}: ${Math.max(0, lines.length - 1)} data rows. Columns: <b>${esc((lines[0] || '').slice(0, 160))}</b></p>`; })() : '';
  const out = res ? (res.error ? `<p class="err" role="alert" data-testid="su-err-${kind}">${esc(res.error)}</p>` : `<p class="ok" data-testid="su-ok-${kind}">${esc(res.summary)}</p>${(res.rejected || []).length ? `<details class="how"><summary>${res.rejected.length} row(s) skipped: why</summary><div class="hb"><ul class="pts sm">${res.rejected.slice(0, 8).map(r => `<li>${esc(typeof r === 'string' ? r : ('line ' + r.line + ': ' + r.reason))}</li>`).join('')}</ul></div></details>` : ''}`) : '';
  return `<div class="suc" data-testid="su-card-${kind}"><div class="row wrap"><b>${esc(title)}</b>${optional ? '<span class="pos none">optional</span>' : ''}${stBadge(done(need))}</div><p class="src">${help}</p><p class="src">Columns it understands: ${esc(cols)}</p>
   <input type="file" accept=".csv,text/csv,text/plain" data-ch="file" data-kind="${kind}" aria-label="Choose a ${esc(title)} CSV file" data-testid="su-file-${kind}" ${can ? '' : 'disabled'}>
   <textarea class="inp" rows="3" placeholder="…or paste CSV text here (first row = column names)" data-in="csvtext" data-kind="${kind}" data-testid="su-text-${kind}" ${can ? '' : 'disabled'}>${c && !c.name ? esc(c.text) : ''}</textarea>${prev}
   <div class="row wrap"><button class="btn pill primary sm" data-act="import" data-kind="${kind}" data-testid="su-import-${kind}" ${can && c && !Sx.busy[kind] ? '' : 'disabled'}>${Sx.busy[kind] ? 'Importing…' : 'Import ' + esc(title.toLowerCase())}</button>${can ? '' : '<span class="src">Create your store first (step 1).</span>'}</div>${out}</div>`;
}
function targetsForm(p, pre) {
  const T = (p && p.targets) || {}, sf = (p && p.so_far) || {}, typed = sf.source && sf.source.kind === 'typed', soldLog = sf.source && sf.source.kind === 'sold_log', v = x => x == null ? '' : x;
  return `<form class="mini" data-form="targets" data-testid="${pre}-form"><div class="cgrid">
   <div><label class="lab" for="${pre}-u">Monthly unit target</label><input class="inp" id="${pre}-u" name="units" inputmode="decimal" value="${esc(v(T.set ? T.units : ''))}" data-testid="${pre}-units"></div>
   <div><label class="lab" for="${pre}-g">Monthly gross target ($)</label><input class="inp" id="${pre}-g" name="gross" inputmode="decimal" value="${esc(v(T.set ? T.gross : ''))}" data-testid="${pre}-gross"></div>
   <div><label class="lab" for="${pre}-mu">Units sold so far this month${soldLog ? ' (from your Sold Log)' : ''}</label><input class="inp" id="${pre}-mu" name="mtd_units" inputmode="decimal" value="${esc(v(typed ? sf.units : ''))}" placeholder="${soldLog ? 'using your Sold Log' : 'e.g. 9'}"></div>
   <div><label class="lab" for="${pre}-mg">Gross so far this month ($)</label><input class="inp" id="${pre}-mg" name="mtd_gross" inputmode="decimal" value="${esc(v(typed ? sf.gross : ''))}" placeholder="${soldLog ? 'using your Sold Log' : 'e.g. 21000'}"></div></div>
   <div class="row wrap"><button class="btn pill primary sm" type="submit" data-testid="${pre}-save" ${isAcct() ? '' : 'disabled'}>Save targets</button><span class="src">${tag('USER INPUT')} Typed by you. Stored on your store only.${isAcct() ? '' : ' Create your store to save targets.'}</span></div></form>`;
}
export function paceBlock() {
  const p = S.pace; if (!p) return skeleton('Loading pace…'); const gm = S.ov && (S.ov.role === 'gm' || S.ov.role === 'gsm');
  if (p.state === 'needs_targets') return `<p class="src" data-testid="pace-needs-targets">Enter your monthly unit and gross targets to see where you are against them and what it takes to close the gap. Nothing is assumed for you.</p>${gm ? targetsForm(p, 'pc') : '<div class="empty sm">Only the GM or GSM can set targets.</div>'}`;
  if (p.state === 'needs_mtd') return `<p class="src" data-testid="pace-needs-mtd">Targets: ${p.targets.units} units, ${usd(p.targets.gross)}. To show pace, enter this month's units and gross so far (or import your Sold Log).</p>${gm ? targetsForm(p, 'pc') : ''}`;
  const u = p.units, gr = p.gross, lm = p.lead_math || {}, short = u.gap_at_run_rate > 0.05;
  const bar = (lab, pc) => `<div class="pbar" data-testid="pace-bar-${lab}"><span class="src">${lab === 'units' ? 'Units' : 'Gross'}: <b>${pc}%</b> of target · month ${u.pct_of_month}% elapsed</span><div class="tr"><i style="width:${Math.min(100, pc)}%"></i><em style="left:${Math.min(100, u.pct_of_month)}%" title="Straight-line pace"></em></div></div>`;
  return `<div class="row wrap">${tag(p.targets.tag)}${tag(p.so_far.source && p.so_far.source.tag)}<span class="src">${esc(p.month)} · day ${Math.floor(p.days_elapsed)} of ${p.days_in_month}</span></div>
   <div class="kpis"><div class="kpi"><span class="k">Units</span><b class="v num" data-testid="pace-units">${num(u.sold, 0)} <small>of ${num(u.target, 0)}</small></b></div><div class="kpi"><span class="k">Gross</span><b class="v num" data-testid="pace-gross">${usd(gr.so_far)} <small>of ${usd(gr.target)}</small></b></div></div>
   ${bar('units', u.pct_of_target)}${bar('gross', gr.pct_of_target)}
   <p data-testid="pace-gap"><b>${short ? 'You are behind pace.' : 'You are on or ahead of pace.'}</b> <span class="src">Sales so far (${esc(p.so_far.source.label)}). At today's straight-line rate you would finish near <b>${num(u.run_rate, 1)} units</b> and <b>${usd(gr.run_rate)}</b> ${tag('ESTIMATED')}${short ? `, about ${num(u.gap_at_run_rate, 1)} units and ${usd(gr.gap_at_run_rate)} short` : ''}. A straight-line projection of the days so far, not a forecast.</span></p>
   ${how('The math, visible', `<dl class="kv" data-testid="pace-math"><dt>Units still needed</dt><dd class="num">${num(u.target, 0)} − ${num(u.sold, 0)} = <b>${num(u.remaining, 0)}</b></dd><dt>Days left</dt><dd class="num">${num(p.days_left, 0)}</dd><dt>Units per day needed</dt><dd class="num">${u.per_day_needed != null ? num(u.per_day_needed, 1) : 'n/a'} <span class="src">vs ${num(u.per_day_now, 2)} per day so far</span></dd><dt>Gross still needed</dt><dd class="num">${usd(gr.target)} − ${usd(gr.so_far)} = <b>${usd(gr.remaining)}</b></dd><dt>Gross per remaining unit</dt><dd class="num">${usd(gr.gross_per_remaining_unit)} <span class="src">vs ${usd(gr.avg_gross_per_unit_so_far)} avg so far</span></dd><dt>Leads to fill the gap</dt><dd>${lm.leads_needed_for_remaining != null ? `${num(u.remaining, 0)} units ÷ ${num(lm.close_rate_pct, 1)}% = <b>${num(lm.leads_needed_for_remaining, 0)}</b> workable leads ${tag(lm.close_rate_tag)}` : `<span class="src">${esc(lm.needs || 'Needs your leads and lead-to-sale rate.')}</span>`}</dd></dl><p class="src">Targets and typed numbers are USER INPUT. Sold Log figures are MEASURED (DEMO on the demo store). Projections are ESTIMATED.</p>`)}
   ${gm ? `<details class="how"><summary>Edit targets</summary><div class="hb">${targetsForm(p, 'pc')}</div></details>` : ''}`;
}
export function setup() {
  const Sx = SU(), acct = isAcct(), d = S.ov; if (!d) return skeleton(); const g = S.golive;
  const account = acct ? `<div class="suc" data-testid="su-card-account"><div class="row wrap"><b>1 · Your store</b>${stBadge(true)}</div><p class="src">Signed in to <b>${esc(d.tenant.name)}</b> as ${esc(roleLabel(d.role))}. ${g ? g.done + ' of ' + g.total + ' go-live items done.' : ''}</p><div class="row wrap"><button class="btn pill sm" data-act="goto" data-k="golive">Go-live checklist</button><button class="btn pill sm" data-act="signout" data-testid="su-signout">Sign out</button></div></div>`
   : `<div class="suc" data-testid="su-card-account"><div class="row wrap"><b>1 · ${Sx.mode === 'new' ? 'Create your store' : 'Sign in'}</b><span class="pos none">${Sx.mode === 'new' ? 'new account' : 'sign in'}</span></div>
    <p class="src">This makes a private workspace for your dealership. Your data stays in it. Email and text are OFF: nothing is ever sent without a manager's approval.</p>
    ${Sx.mode === 'new' ? `<form class="mini" data-form="signup" data-testid="su-form" novalidate><div class="cgrid">
      <div><label class="lab" for="su-store">Dealership name</label><input class="inp" id="su-store" name="store_name" autocomplete="organization" data-testid="su-store"></div>
      <div><label class="lab" for="su-web">Dealership website (required)</label><input class="inp" id="su-web" name="website_url" placeholder="https://www.yourdealer.com" data-testid="su-web"></div>
      <div><label class="lab" for="su-brands">Brands you sell (comma separated)</label><input class="inp" id="su-brands" name="brands" placeholder="Chevrolet, Buick"></div>
      <div><label class="lab" for="su-name">Your name</label><input class="inp" id="su-name" name="name" autocomplete="name" data-testid="su-name"></div>
      <div><label class="lab" for="su-email">Work email</label><input class="inp" id="su-email" name="email" type="email" autocomplete="email" data-testid="su-email"></div>
      <div><label class="lab" for="su-pw">Password (10+ characters)</label><input class="inp" id="su-pw" name="password" type="password" autocomplete="new-password" data-testid="su-pw"></div></div>
      <label class="lab">Rival dealers to watch (website, up to 3)</label>${[0, 1, 2].map(i => `<input class="inp" style="margin-bottom:6px" name="rival${i}" placeholder="https://www.rivaldealer.com" aria-label="Rival ${i + 1} website">`).join('')}
      <div class="row wrap"><button class="btn pill primary" type="submit" data-testid="su-create" ${Sx.busy.acct ? 'disabled' : ''}>${Sx.busy.acct ? 'Creating…' : 'Create my store'}</button><button class="btn pill" type="button" data-act="su-mode" data-m="in" data-testid="su-havelogin">I already have an account</button></div><p class="src" id="su-status" role="status" data-testid="su-status">${esc(Sx.err)}</p></form>`
     : `<form class="mini" data-form="login" data-testid="su-login" novalidate><div class="cgrid"><div><label class="lab" for="sl-email">Work email</label><input class="inp" id="sl-email" name="email" type="email" autocomplete="username"></div><div><label class="lab" for="sl-pw">Password</label><input class="inp" id="sl-pw" name="password" type="password" autocomplete="current-password"></div></div>
      <div class="row wrap"><button class="btn pill primary" type="submit" data-testid="sl-go">Sign in</button><button class="btn pill" type="button" data-act="su-mode" data-m="new">Create a new store instead</button></div><p class="src" id="su-status" role="status">${esc(Sx.err)}</p></form>`}
    <p class="src">Just looking? You are in the demo store now (fictional Example Motors, tagged DEMO).</p></div>`;
  return `<p class="src">Self-serve, about 10 minutes. Nothing is invented for you: each step uses your own files and numbers.</p>
  <div class="suGrid" data-testid="su-steps">${account}
   ${csvCard('inventory', '2 · Inventory', 'inventory', 'Upload your inventory export. If your public website already lists your cars, the site read can also fill this in; a file is the reliable route. Unit cost columns are imported too, so margin checks work.', 'VIN, Stock #, Year, Make, Model, Trim, New/Used, Price, MSRP, Mileage, Inventory Date (or Days in Stock), Cost, Photo URL')}
   ${csvCard('leads', '3 · Leads', 'leads', 'Upload recent internet leads. Duplicates are skipped. If your file has no first-response times, response speed shows as unknown instead of a guess.', 'First Name, Last Name, Email, Phone, Lead Source, Lead Date, Vehicle, Comments, First Response Time (optional)')}
   ${csvCard('sold', '4 · Sold Log (sales and gross)', 'sold', 'Your CRM sold-deals export. Powers units and gross so far this month and outcome tracking.', 'VIN, Status (sold/lost), Sold Date, Front Gross, Back Gross, Salesperson, Source', true)}
   <div class="suc" data-testid="su-card-targets"><div class="row wrap"><b>5 · Monthly targets and this month so far</b>${stBadge(done('targets'))}</div><p class="src">Your own numbers. The pace view compares your month with them, with the math.</p><div id="pace">${paceBlock()}</div></div>
   <div class="suc"><div class="row wrap"><b>6 · Connections, costs and finish</b></div><p class="src">Connect your website and lead source, enter unit costs (from the inventory file or one at a time), and enter average gross and lead-to-sale rate in the calculator so leads can be valued.</p><div class="row wrap"><button class="btn pill sm" data-act="goto" data-k="connect">Connect your store</button><button class="btn pill sm" data-act="goto" data-k="calc">Profit calculator</button><button class="btn pill sm" data-act="goto" data-k="golive" data-testid="su-checklist">Go-live checklist</button></div></div></div>`;
}
ACT['su-mode'] = el => { SU().mode = el.dataset.m; SU().err = ''; repaint(); };
INP.csvtext = el => { const k = el.dataset.kind; if (el.value.trim()) SU().csv[k] = { name: '', text: el.value }; else delete SU().csv[k]; const b = $(`[data-testid="su-import-${k}"]`); if (b) b.disabled = !SU().csv[k] || !isAcct(); };
INP.file = async el => { const f = el.files[0], k = el.dataset.kind; if (!f) return; if (f.size > 8e6) { toast('File too large', 'Please keep files under 8 MB.'); return; } SU().csv[k] = { name: f.name, text: await f.text() }; repaint(); };
ACT.import = async el => {
  const k = el.dataset.kind, c = SU().csv[k]; if (!c) return; SU().busy[k] = true; repaint();
  try { let j, sum;
    if (k === 'inventory') { j = await api('engine', 'onboarding/inventory', { csv: c.text }); sum = `${j.units} vehicles loaded (${j.new} new, ${j.used} used), ${j.with_price} with a price, ${j.costs_imported} unit costs. ${j.note || ''}`; }
    else if (k === 'leads') { j = await api('engine', 'onboarding/leads', { csv: c.text }); sum = `${j.created} leads loaded, ${j.duplicates} duplicates skipped. ${j.note || ''}`; }
    else { j = await api('vin', 'outcomes/import?filename=' + encodeURIComponent(c.name || 'sold-log.csv'), c.text, { text: true }); const s = j.stats || {}; sum = `${s.accepted || 0} rows accepted (${s.sold || 0} sold, ${s.lost || 0} lost); ${s.sold_with_gross || 0} sold rows carry gross. Nothing was sent to anyone.`; }
    SU().res[k] = { summary: sum, rejected: j.rejected || [] }; toast('Imported', sum.slice(0, 90)); invalidate();
    await Promise.allSettled([loadOv(true), loadGolive(true), loadPace(true)]);
  } catch (e) { SU().res[k] = { error: e.status === 403 ? 'Sign in to your own store first: uploads are only allowed on your private workspace.' : errText(e) }; }
  SU().busy[k] = false; repaint();
};
SUB.targets = async f => { const b = {}; ['units', 'gross', 'mtd_units', 'mtd_gross'].forEach(k => { const v = f[k].value.replace(/[$,\s]/g, ''); if (v !== '') b[k] = v; });
  if (b.units == null || b.gross == null) { toast('Not saved', 'Enter both a unit target and a gross target.'); return; }
  try { await ensureCsrf(); S.pace = await api('engine', 'targets', b); invalidate('golive', 'plan'); await loadGolive(true); toast('Targets saved', 'Pace now compares your month so far with these targets (USER INPUT).'); repaint(); } catch (e) { toast('Not saved', errText(e)); } };
const switchTo = async (tid, name) => { resetTenant(tid); S.csrfTried = false; toast('Store ready', name); try { localStorage.setItem('dbx.tid', tid); } catch (_) {} await window.__reloadAll(); };
SUB.signup = async f => {
  const sx = SU(), val = n => (f[n] ? f[n].value.trim() : '');
  const rivals = [0, 1, 2].map(i => val('rival' + i)).filter(Boolean).map((u, i) => ({ name: (u.replace(/^https?:\/\/(www\.)?/, '').split(/[\/.]/)[0] || 'Rival ' + (i + 1)), website_url: /^https?:/.test(u) ? u : 'https://' + u }));
  let web = val('website_url'); if (web && !/^https?:/.test(web)) web = 'https://' + web;
  const body = { email: val('email'), name: val('name'), password: f.password.value, store_name: val('store_name'), website_url: web, brands: val('brands').split(',').map(x => x.trim()).filter(Boolean), competitors: rivals, timezone: 'America/Chicago' };
  const st = $('#su-status'); if (!body.store_name || !body.email || !body.name) { sx.err = 'Dealership name, your name and email are needed.'; st.textContent = sx.err; return; }
  sx.busy.acct = true; st.textContent = 'Creating your workspace…'; $('[type=submit]', f).disabled = true;
  try { const r = await fetch('/api/v2/auth/signup', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) }); const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((j.details && j.details.join && j.details.join('; ')) || j.error || 'HTTP ' + r.status);
    S.csrf = j.csrf; S.csrfTried = true; sx.busy.acct = false; sx.err = ''; S.role = 'gm'; resetTenant(j.tenant_id); await window.__reloadAll(); toast('Store created', 'Now upload your inventory and leads. Nothing is sent to anyone.'); repaint();
  } catch (e) { sx.busy.acct = false; sx.err = 'Not created: ' + e.message; repaint(); }
};
SUB.login = async f => {
  const sx = SU();
  try { const r = await fetch('/api/v2/auth/login', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ email: f.email.value.trim(), password: f.password.value }) }); const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((j.details && j.details.join && j.details.join('; ')) || j.error || 'HTTP ' + r.status);
    S.csrf = j.csrf; S.csrfTried = true; const me = await (await fetch('/api/v2/auth/me', { credentials: 'same-origin' })).json(); const t = me.tenant || {}; S.role = 'gm'; resetTenant(t.id); await window.__reloadAll(); sx.err = ''; repaint();
  } catch (e) { sx.err = 'Could not sign in: ' + e.message; repaint(); }
};
ACT.signout = async () => { try { await ensureCsrf(); await api('v2', 'auth/logout', {}); } catch (_) {} S.csrf = null; S.csrfTried = false; resetTenant('example-motors'); toast('Signed out', 'Showing the demo store.'); await window.__reloadAll(); };

/* ------------------------------------------------------------------ go-live */
export function golive() {
  const g = S.golive; if (!g) return skeleton('Loading the checklist…'); const gm = S.ov && (S.ov.role === 'gm' || S.ov.role === 'gsm');
  const target = { account: 'setup', inventory: 'setup', costs: 'setup', leads: 'setup', sold: 'setup', targets: 'setup', assumptions: 'calc', rivals: 'reads' };
  const row = i => `<li class="gl" data-testid="gl-${esc(i.key)}"><span class="ck ${i.done ? 'ok' : ''}" aria-hidden="true">${i.done ? '✓' : ''}</span><div class="grow"><b>${esc(i.title)}</b> ${stBadge(i.done)}<span class="src">${esc(i.how)}</span><span class="src">${esc(i.detail || '')}</span></div>${i.manual ? (gm ? `<button class="btn pill sm" data-act="gl-toggle" data-key="${esc(i.key)}" data-done="${i.done ? '' : '1'}" data-testid="gl-toggle-${esc(i.key)}">${i.done ? 'Undo' : 'Mark done'}</button>` : '') : `<button class="btn pill sm" data-act="goto" data-k="${target[i.key] || 'setup'}">${i.done ? 'Review' : 'Do this'}</button>`}</li>`;
  const auto = g.items.filter(i => !i.manual), man = g.items.filter(i => i.manual);
  return `<div class="row wrap"><span class="tg tg-forecast">EMAIL OFF</span><span class="tg tg-forecast">SMS OFF</span><span class="src">${g.done} of ${g.total} done</span></div>
  <div class="gbar"><i style="width:${Math.round(100 * g.done / g.total)}%"></i></div>
  <p class="src">${esc(g.outbound.note)} Approving in the app records a decision and creates an internal draft only. Turning email or text on is a separate step, done with you, after your approvers and send window are set.</p>
  <h5 class="sh">Data and setup (checked automatically)</h5><ul class="gls" data-testid="gl-auto">${auto.map(row).join('')}</ul>
  <h5 class="sh">Before real customers hear from us (you confirm)</h5><ul class="gls" data-testid="gl-manual">${man.map(row).join('')}</ul>${gm ? '' : '<p class="src">Only the GM or GSM can tick these.</p>'}
  <div class="row wrap" style="margin-top:14px"><button class="btn pill primary" data-act="goto" data-k="plan" data-testid="gl-pilot">Start the 30-day plan</button><button class="btn pill" data-act="goto" data-k="setup">Set up my store</button></div>`;
}
ACT['gl-toggle'] = async el => { try { S.golive = await api('engine', 'golive', { key: el.dataset.key, done: !!el.dataset.done }); repaint(); } catch (e) { toast('Not saved', errText(e)); } };

/* ------------------------------------------------------------------ 30-day plan + pilot request */
export function plan() {
  const P_ = S.plan; if (!P_) return skeleton('Loading the plan…'); const p = P_.plan, now = P_.now, pace = now.pace, gm = S.ov && ['gm', 'gsm'].includes(S.ov.role);
  const b = p && p.baseline;
  const base = b ? `<dl class="kv" data-testid="plan-baseline"><dt>Captured</dt><dd>${esc(ct(b.captured_at))} by ${esc(b.by)}</dd><dt>Monthly targets</dt><dd class="num">${b.targets.units != null ? b.targets.units + ' units · ' + usd(b.targets.gross) + ' ' + tag('USER INPUT') : 'not set'}</dd><dt>So far this month</dt><dd class="num">${b.so_far.units != null ? b.so_far.units + ' units · ' + usd(b.so_far.gross) + ' ' + tag(b.so_far.tag) : 'not available'} <span class="src">${esc(b.so_far.source || '')}</span></dd><dt>Median first reply</dt><dd class="num">${b.response_median_sec != null ? Math.round(b.response_median_sec / 60) + ' min (n=' + b.response_n + ') ' + tag('MEASURED') : 'not enough replies'}</dd><dt>Open opportunities</dt><dd class="num">${b.open_opportunities ?? '–'} · ${usd(b.exposure_estimated)} ${tag('ESTIMATED')}</dd><dt>Units in inventory</dt><dd class="num">${b.units_in_inventory ?? '–'}</dd></dl>`
   : `<div class="empty sm"><b>No baseline yet</b><p>${isAcct() ? 'Start the plan to capture your own numbers as Day 1.' : 'Create your store (GM setup) to start a plan against your own targets. The demo store cannot start one.'}</p></div>`;
  const pz = pace && pace.state === 'ok' ? `<p class="src">Now: ${pace.so_far.units} of ${pace.targets.units} units, ${usd(pace.so_far.gross)} of ${usd(pace.targets.gross)} ${tag(pace.targets.tag)}</p>` : `<p class="src">Enter your monthly unit and gross targets in GM setup so every week is tied to them.</p>`;
  return `<p class="src" data-testid="plan-note">${esc(P_.note)}</p>
  <h5 class="sh">Your baseline (Day 1)</h5>${base}${pz}
  ${!p ? `<div class="row wrap"><button class="btn pill primary" data-act="plan-start" data-testid="plan-start" ${isAcct() && gm ? '' : 'disabled'}>Start my 30-day plan</button>${isAcct() ? '' : '<span class="src">Available on your own store (GM setup).</span>'}</div>` : `<p class="src">Started ${esc(ct(p.started_at))}.</p>`}
  ${P_.weeks.map((w, wi) => `<h5 class="sh">${esc(w.n)}: ${esc(w.title)}</h5><ul class="gls">${w.actions.map((a, ai) => { const k = `w${wi + 1}-${ai}`, dn = p && p.done && p.done[k]; return `<li class="gl"><button class="ck ${dn ? 'ok' : ''}" data-act="plan-check" data-key="${k}" data-done="${dn ? '' : '1'}" ${p && gm ? '' : 'disabled'} aria-label="${dn ? 'Undo' : 'Mark done'}: ${esc(a)}">${dn ? '✓' : ''}</button><div class="grow"><span>${esc(a)}</span>${dn ? `<span class="src">Done ${esc(ct(dn.at))} by ${esc(dn.by)}</span>` : ''}</div></li>`; }).join('')}</ul>`).join('')}
  <h5 class="sh">Proof log: opportunity → action → measured result</h5>${proofMini()}
  <h5 class="sh">Request a 30-day pilot</h5>
  <form class="mini" data-form="pilot" data-testid="pilot-form"><div class="cgrid"><div><label class="lab" for="pr-name">Name</label><input class="inp" id="pr-name" name="name" autocomplete="name" data-testid="pr-name"></div><div><label class="lab" for="pr-store">Dealership</label><input class="inp" id="pr-store" name="dealership" autocomplete="organization" data-testid="pr-store"></div><div><label class="lab" for="pr-email">Email</label><input class="inp" id="pr-email" name="email" type="email" autocomplete="email" data-testid="pr-email"></div><div><label class="lab" for="pr-msg">Anything we should know (optional)</label><input class="inp" id="pr-msg" name="message" data-testid="pr-msg"></div></div>
   <div class="row wrap"><button class="btn pill primary" type="submit" data-testid="pr-submit">Request a pilot</button><span class="src" id="pr-status" role="status" data-testid="pr-status">Saved for follow-up only. Not sent to your CRM, not emailed.</span></div></form>
  ${how('What the 30 days look like', `<ul class="pts sm"><li>Day 0: you sign the pilot and data agreements and name an owner per rooftop.</li><li>Day 1: 30-minute kickoff; approvers, send window, your CRM and vendors.</li><li>Days 1–3: lead providers add Dealer Bot as an extra recipient (or you set one forwarding rule). Inventory loads from your public site; the price sync and rival monitor start.</li><li>Days 3–5: one test lead per source, confirmed end to end.</li><li>Then weekly: approve drafts, work at-risk leads, record results. Compared only with your own prior 60–90 days; no industry benchmarks; nothing is promised.</li></ul>`)}`;
}
function proofMini() {
  const d = S.ov; const rows = d.opps.filter(o => !o.gone && !['New', 'Expired'].includes(o.status));
  if (!rows.length) return '<div class="empty sm" data-testid="plog-empty">Empty until real data exists: nothing has been actioned yet. Every approved action will appear here with the result you record.</div>';
  return `<div class="plog">${rows.slice(0, 12).map(o => `<div class="pl"><b>${esc(o.title)}</b><span class="src">Action: ${esc(o.status)}${o.decision ? ' · ' + esc(o.decision.by || '') : ''} ${esc(o.decision && o.decision.at ? ct(o.decision.at) : '')}</span><span class="num">Result: ${o.result && (o.result.usd != null || o.result.result_usd != null) ? usd(o.result.usd ?? o.result.result_usd) + ' ' + tag('USER INPUT') : 'no result recorded yet'}</span></div>`).join('')}</div><p class="src">Shows what was decided and what a manager recorded afterwards. It never claims an action caused a result.</p>`;
}
ACT['plan-start'] = async el => { el.disabled = true; try { S.plan = await api('dbx', 'plan', {}); S.at.plan = Date.now(); toast('Plan started', 'Your Day 1 baseline was captured.'); repaint(); } catch (e) { toast('Not started', errText(e)); el.disabled = false; } };
ACT['plan-check'] = async el => { try { S.plan = await api('dbx', 'plan', { key: el.dataset.key, done: !!el.dataset.done }); S.at.plan = Date.now(); repaint(); } catch (e) { toast('Not saved', errText(e)); } };
SUB.pilot = async f => { const st = $('#pr-status'); const body = { name: f.name.value, dealership: f.dealership.value, email: f.email.value, message: f.message.value, source: 'app-pilot' };
  try { const r = await fetch('/api/v1/demo-requests', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error((j.details || [j.error || 'failed']).join('; ')); st.textContent = 'Saved. Nothing was emailed or sent; Ryder will follow up personally.'; st.className = 'src ok'; f.reset(); } catch (e) { st.textContent = 'Not saved: ' + e.message; st.className = 'src err'; } };
