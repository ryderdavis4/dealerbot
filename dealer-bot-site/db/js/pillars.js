// Dealer Bot · CRM hookup, scheduled posting, onboarding + connections (incl. "sign in as the dealer"). Every number comes from the server.
import { S, ACT, INP, SUB, $, esc, usd, ct, ago, tag, toast, api, errText, isDemo, isAcct, isReview, invalidate, loadOv, loadAn, repaint, how, skeleton } from './core.js?v=3p2';
import { bdc, loadBdc } from './bdc.js?v=os1';

const PILLAR = { pricing: 'Price matching', crm: 'CRM', posts: 'Scheduled posts' };
const ON = s => !!s && (s.startsWith('connected') || s === 'signed_in');
const role = () => (S.ov && S.ov.role) || S.role;
const isMgr = () => ['gm', 'gsm', 'sales_mgr', 'used_mgr', 'internet_mgr'].includes(role());
const gmOnly = () => isAcct() && role() === 'gm';
const cleanName = n => String(n || '').replace(/ \(fictional\)$/, '');

export async function loadPlug(force) { if (S.plug && !force && Date.now() - (S.at.plug || 0) < 15000) return S.plug; try { S.plug = await api('dbx', 'connections'); S.at.plug = Date.now(); S.plugErr = null; } catch (e) { S.plugErr = e; } return S.plug; }
export async function loadOp(force) { if (S.op && !force && Date.now() - (S.at.op || 0) < 8000) return S.op; try { S.op = await api('dbx', 'operator'); S.at.op = Date.now(); } catch (e) { S.opErr = e; } return S.op; }
async function loadCrmx(force) { if (S.crmx && !force) return S.crmx; try { S.crmx = await api('dbx', 'crm'); } catch (e) { S.crmxErr = e; } return S.crmx; }
async function loadLeads(force) { if (S.cl && !force && Date.now() - (S.at.cl || 0) < 15000) return S.cl; try { S.cl = await api('dbx', 'crm/leads'); S.at.cl = Date.now(); S.clErr = null; } catch (e) { S.clErr = e; } return S.cl; }
async function loadPosts(force) { try { S.posts = await api('dbx', 'posts'); S.postsErr = null; } catch (e) { S.postsErr = e; } return S.posts; }
export const resetPillars = () => { ['plug', 'op', 'crmx', 'cl', 'posts', 'pp', 'sites', 'bdc'].forEach(k => { S[k] = null; S.at[k] = 0; }); };

/* ------------------------------------------------------------------ connections strip (shown on every pillar) */
export function connStrip(pillar) {
  const P = S.plug; if (!P) return '';
  const ids = (P.feeds && P.feeds[pillar]) || [];
  const chips = P.plugins.filter(p => ids.includes(p.id)).map(p => `<span class="cchip ${ON(p.state) ? 'on' : ''}" title="${esc(p.kind)}"><i></i>${esc(p.name)}: ${esc(p.label)}</span>`).join('');
  return `<div class="cstrip" data-testid="conn-strip-${pillar}"><span class="src"><b>Feeds ${esc(PILLAR[pillar])}:</b></span>${chips}
   <span class="src">${P.demo ? 'DEMO now → ACTUAL once your store is connected.' : (ids.some(i => ON((P.plugins.find(p => p.id === i) || {}).state)) ? 'ACTUAL data from the connections marked on.' : 'Not connected yet: nothing here is invented.')} <button class="lnk" data-open="onboarding">Connections</button></span></div>`;
}

/* ------------------------------------------------------------------ CRM hookup (4 steps) */
export async function loadCrm(force) { await Promise.allSettled([loadOv(force), loadPlug(force), loadCrmx(force), loadLeads(force), loadOp(force), loadBdc(force)]); }
const LSTATES = ['HOT', 'AT RISK', 'FOLLOW-UP', 'REACTIVATION'];
const step = (n, title, done, body, cur) => `<section class="step ${done ? 'done' : ''} ${cur ? 'cur' : ''}" data-testid="step-${n}"><div class="step-h"><span class="step-n">${done ? '✓' : n}</span><b>${esc(title)}</b></div><div class="step-b">${body}</div></section>`;
export function crm() {
  const X = S.crmx, L = S.cl, P = S.plug;
  if (!X || !L) return (S.crmxErr || S.clErr) ? `<div class="empty" role="alert"><b>Could not load the CRM hookup</b><p>${esc(errText(S.crmxErr || S.clErr))}</p></div>` : skeleton('Loading CRM hookup…');
  const o = X.outbound || {}; const saved = !!(o.crm && (o.saved_at || isDemo())); const pick = S.ui.crmPick || (saved && o.crm) || 'vinsolutions';
  const cur = X.crms.find(c => c.id === pick) || X.crms[0]; const plug = P && P.plugins.find(p => p.id === pick);
  const demo = isDemo(), gm = X.can_manage && !demo;
  // step 1
  const s1 = `<div class="row wrap">${X.crms.map(c => `<button class="chipbtn${c.id === pick ? ' on' : ''}" data-act="crm-pick" data-id="${esc(c.id)}" aria-pressed="${c.id === pick}" data-testid="crm-pick-${esc(c.id)}">${c.id === pick ? '● ' : ''}${esc(c.name)}</button>`).join('')}</div>
    <p class="src">${esc(cur.status_label)}${plug ? ' · ' + esc(plug.label) : ''}. ${esc(X.partner_claim)}</p>
    ${gm ? `<div class="row wrap"><button class="btn pill sm" data-act="crm-save-pick" data-id="${esc(pick)}" data-testid="crm-save-pick" ${o.crm === pick ? 'disabled' : ''}>${o.crm === pick ? 'Saved as your CRM' : 'Save as my CRM'}</button></div>` : `<p class="src">${demo ? 'DEMO store: pick one to see its setup guide. Create your store to save it.' : 'Only the General Manager saves the CRM choice.'}</p>`}
    ${how(`Where to find it in ${cur.name}`, `<ol class="pts sm">${cur.steps.map(x => `<li>${esc(x)}</li>`).join('')}</ol>`)}`;
  // step 2
  const inb = X.inbound; const isPlug = plug && ['vinsolutions', 'tekion'].includes(plug.id);
  const s2 = `<p class="src">Leads come in by an ADF/XML webhook (or your CRM's lead-forwarding email) or by a CSV export you upload. ${esc(X.notes[0])}</p>
    ${inb ? `<dl class="kv" data-testid="crm-intake"><dt>ADF/XML webhook</dt><dd class="mono sel">${esc(inb.adf_url || '')}</dd><dt>Intake email</dt><dd class="mono sel">${esc(inb.email_address || inb.email_format || '')}</dd><dt>Auth</dt><dd>${esc(inb.auth || '')}</dd></dl>` : `<p class="src">${demo ? 'The DEMO store has no real intake address. Create your store and its webhook URL appears here.' : 'Only the General Manager sees the intake address.'}</p>`}
    <div class="row wrap">${isPlug && gm ? `<button class="btn pill sm" data-act="plug-enable" data-id="${esc(plug.id)}" data-on="${plug.enabled ? '0' : '1'}" data-testid="crm-enable">${plug.enabled ? 'Turn off ' + esc(plug.name) + ' feed' : 'Use ' + esc(plug.name) + ' ADF feed'}</button><button class="btn pill sm" data-act="plug-test" data-id="${esc(plug.id)}" data-testid="crm-test">Test connection</button>` : ''}
      <button class="btn pill sm ghost" data-open="setup">Upload a lead CSV (GM setup)</button></div>
    ${plug && plug.test ? `<p class="src" data-testid="crm-test-result">Last test: ${esc(plug.test.ok ? 'a test lead arrived' : 'failed')} ${esc(ct(plug.test.at))}. Test leads are never sent anywhere.</p>` : ''}
    ${isPlug && !gm ? `<p class="src">${demo ? 'Test connection works on your own store.' : 'Only the GM or GSM can test or switch the feed.'}</p>` : ''}`;
  // step 3
  const groups = LSTATES.map(st => { const ls = L.leads.filter(l => l.state === st);
    return `<div class="lgroup" data-testid="lead-group"><h6>${esc(st)} <i class="cnt">${ls.length}</i> <span class="src" style="display:inline;letter-spacing:0">${esc((L.states || {})[st] || '')}</span></h6>
      ${ls.slice(0, 6).map(l => `<div class="draft" data-testid="lead-row"><div class="row wrap"><b>${esc(l.name)}</b>${tag(l.tag)}<span class="src">${esc(l.source || '')} · ${esc(l.vehicle || '')} · in ${esc(ct(l.received_at))} (${esc(ago(l.received_at))})</span></div>
        <div class="row wrap">${l.next ? `<span class="pill-s">Next: ${esc(l.next.type)} ${esc(ct(l.next.start))}</span>` : ''}<button class="btn pill sm" data-act="lead-sched" data-id="${esc(l.id)}" data-testid="lead-schedule">Schedule</button></div></div>`).join('') || '<p class="src">None right now.</p>'}
      ${ls.length > 6 ? `<p class="src">+${ls.length - 6} more in this group.</p>` : ''}</div>`; }).join('');
  const s3 = `<p class="src">${L.total} leads · source: ${esc(L.source || (demo ? 'DEMO leads (fictional)' : 'your feed / CSV'))}. A lead counts as answered only when a reply was really sent.</p>${groups}`;
  // step 4
  const sl = S.ui.schedLead ? L.leads.find(l => l.id === S.ui.schedLead) : null;
  const signed = (S.op && S.op.platforms || []).filter(p => ['vinsolutions', 'tekion'].includes(p.platform) && p.status === 'signed_in');
  const up = L.upcoming || [];
  const s4 = `<form class="mini" data-form="sched" data-testid="sched-form"><div class="cgrid">
     <div><label class="lab" for="sc-lead">Lead</label><select class="inp" id="sc-lead" name="lead">${L.leads.filter(l => LSTATES.includes(l.state) || l.id === S.ui.schedLead).slice(0, 120).map(l => `<option value="${esc(l.id)}" ${sl && sl.id === l.id ? 'selected' : ''}>${esc(l.name)} · ${esc(l.state)} · ${esc(l.vehicle || '')}</option>`).join('')}</select></div>
     <div><label class="lab" for="sc-type">Type</label><select class="inp" id="sc-type" name="type"><option value="appointment">Appointment</option><option value="followup">Follow-up (internal reminder)</option></select></div>
     <div><label class="lab" for="sc-when">When (${esc(L.timezone || 'store time')})</label><input class="inp" id="sc-when" name="when" type="datetime-local" data-testid="sched-when"></div>
     <div><label class="lab" for="sc-note">Note</label><input class="inp" id="sc-note" name="note" maxlength="300" placeholder="e.g. test drive, trade appraisal"></div></div>
     <label class="chk"><input type="checkbox" name="crm" checked> Send it to my CRM as ADF/XML (only if ADF delivery is set up; currently <b>${esc(o.mode || 'off')}</b>)</label>
     ${signed.map(p => `<label class="chk"><input type="checkbox" name="op_${esc(p.platform)}"> Also enter it in ${esc(p.name)} while signed in (waits for a manager's approval; a screenshot is kept)</label>`).join('')}
     <div class="row wrap"><button class="btn pill primary sm" type="submit" data-testid="sched-save">Schedule</button><span class="src">${esc(L.note)}</span></div></form>
    <p class="src">Outbound ADF delivery: <b>${esc(o.mode || 'off')}</b>${o.webhook_url ? ' to ' + esc(o.webhook_url) : ''}. Email delivery stays OFF. <button class="lnk" data-act="crm-out-open">Set up ADF delivery</button></p>
    <h5 class="sh">Scheduled <i class="cnt">${up.length}</i></h5>
    ${up.map(s => `<div class="draft" data-testid="sched-row"><div class="row wrap"><b>${esc(s.type === 'appointment' ? 'Appointment' : 'Follow-up')}: ${esc(s.lead_name)}</b>${tag(s.tag)}<span class="src">${esc(ct(s.start))} · ${esc(s.vehicle || '')}</span></div>
      <p class="src">CRM: ${s.crm ? esc(s.crm.note || s.crm.result || '') : 'not sent'}</p>
      <div class="row wrap">${!demo && isMgr() ? `<button class="btn pill sm" data-act="sched-push" data-id="${esc(s.id)}">Send to CRM as ADF</button><button class="btn pill sm ghost" data-act="sched-adf" data-id="${esc(s.id)}">Preview ADF/XML</button>` : ''}<button class="btn pill sm bad" data-act="sched-cancel" data-id="${esc(s.id)}">Cancel</button></div></div>`).join('') || '<div class="empty sm">Nothing scheduled yet.</div>'}
    ${S.ui.adf ? `<details class="how" open><summary>ADF/XML preview (nothing sent)</summary><div class="hb"><pre class="mono" style="white-space:pre-wrap;font-size:11px;max-height:260px;overflow:auto">${esc(S.ui.adf)}</pre></div></details>` : ''}`;
  const adfOn = o.mode && o.mode !== 'off';
  return connStrip('crm') + (isReview() ? `<div class="review-note" role="note" data-testid="review-crm-note"><b>Private review view: CRM not connected</b><span class="src">Dealer Bot is not signed in to ${esc((S.ov && S.ov.tenant && S.ov.tenant.name) || 'this store')}'s CRM, so no leads, appointments or response times are shown here, real or invented.</span></div>` : '') + bdc() + `<h4 class="bdc-h" style="margin-top:22px">CRM hookup: 4 steps</h4><p class="src"><b>${esc((P && P.rule) || 'Dealer Bot runs it; your managers approve what matters.')}</b> Nothing is sent to a shopper from here; email and SMS are OFF.</p><div class="steps">
    ${step(1, 'Pick your CRM', saved, s1, !saved)}
    ${step(2, 'Connect leads in: webhook or CSV', plug && ON(plug.state), s2)}
    ${step(3, 'Leads arrive: HOT · AT RISK · FOLLOW-UP · REACTIVATION', L.total > 0, s3)}
    ${step(4, 'Schedule, then send to your CRM as ADF', adfOn && up.length > 0, s4)}</div>`;
}
const crmAfter = async (t, s) => { await loadCrm(true); if (t) toast(t, s); repaint(); };
ACT['crm-pick'] = el => { S.ui.crmPick = el.dataset.id; repaint(); };
ACT['crm-save-pick'] = async el => { const o = (S.crmx && S.crmx.outbound) || {}; try { await api('dbx', 'crm/outbound', { crm: el.dataset.id, mode: o.mode || 'off' }); S.crmx = null; await crmAfter('Saved as your CRM', 'Delivery mode unchanged.'); } catch (e) { toast('Not saved', errText(e)); } };
ACT['plug-enable'] = async el => { try { await api('dbx', `connections/${el.dataset.id}/enable`, { on: el.dataset.on === '1' }); S.plug = null; await crmAfter(el.dataset.on === '1' ? 'Feed on' : 'Feed off'); } catch (e) { toast('Not changed', errText(e)); } };
ACT['plug-test'] = async el => { el.disabled = true; try { const r = await api('dbx', `connections/${el.dataset.id}/test`, {}); S.plug = r.connections || null; await crmAfter('Test connection passed', r.note || 'A sample ADF test lead arrived through your webhook. Test leads are never sent anywhere.'); } catch (e) { toast('Test failed', errText(e)); el.disabled = false; } };
ACT['lead-sched'] = el => { S.ui.schedLead = el.dataset.id; repaint(); setTimeout(() => { const f = $('[data-testid=sched-form]'); if (f) f.scrollIntoView({ block: 'center' }); const w = $('#sc-when'); if (w) w.focus(); }, 0); };
SUB.sched = async f => { if (!f.when.value) { toast('Pick a date and time'); return; } const b = { lead_id: f.lead.value, type: f.type.value, when: f.when.value, note: f.note.value, send_to_crm: f.crm.checked };
  try { const r = await api('dbx', 'crm/schedule', b); let extra = '';
    for (const p of ['vinsolutions', 'tekion']) if (f['op_' + p] && f['op_' + p].checked) { try { await api('dbx', `operator/${p}/write`, { action: 'schedule_appointment', params: { lead_ref: b.lead_id, lead_name: r.schedule.lead_name, when: b.when, type: b.type, note: b.note } }); extra += ` ${p}: waiting for approval.`; } catch (e) { extra += ` ${p}: ${errText(e)}`; } }
    S.ui.schedLead = null; await crmAfter('Scheduled', ((r.crm && r.crm.note) || 'Saved in Dealer Bot.') + extra); } catch (e) { toast('Not scheduled', errText(e)); } };
ACT['sched-push'] = async el => { try { const r = await api('dbx', `crm/schedule/${el.dataset.id}/push`, {}); await crmAfter(r.ok ? 'Sent to your CRM' : 'Not sent', r.note); } catch (e) { toast('Not sent', errText(e)); } };
ACT['sched-cancel'] = async el => { try { const r = await api('dbx', `crm/schedule/${el.dataset.id}/cancel`, {}); await crmAfter('Cancelled', r.note); } catch (e) { toast('Not cancelled', errText(e)); } };
ACT['sched-adf'] = async el => { try { const r = await api('dbx', `crm/adf?kind=schedule&id=${encodeURIComponent(el.dataset.id)}`); S.ui.adf = r.adf; repaint(); } catch (e) { toast('No preview', errText(e)); } };
ACT['crm-out-open'] = () => { S.tab = 'crm'; ACT.goto({ dataset: { k: 'connect' } }); };

/* ------------------------------------------------------------------ Scheduled posting */
export async function loadPostsPanel(force) { await Promise.allSettled([loadOv(force), loadPlug(force), loadPosts(true), loadAn(force)]); }
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
function exportReady(fmt) {
  const R = ((S.posts && S.posts.posts) || []).filter(p => p.status === 'ready'); if (!R.length) { toast('Nothing ready to export'); return; }
  const q = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const body = fmt === 'csv' ? ['when,channels,stock,vehicle,price,price_tag,price_read_at,caption,approved_by,status'].concat(R.map(p => [p.when, p.channels.join('|'), p.unit.stock, p.unit.name, p.unit.price, p.unit.price_tag, p.unit.price_captured_at, p.caption, p.approved_by, 'not published (export)'].map(q).join(','))).join('\n')
    : R.map(p => `${p.when} · ${p.channels.join(', ')}\n${p.caption}\n(approved by ${p.approved_by || ''}; not published by Dealer Bot)`).join('\n\n---\n\n');
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([body], { type: fmt === 'csv' ? 'text/csv' : 'text/plain' })); a.download = `dealer-bot-ready-to-publish.${fmt}`; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  toast('Exported', `${R.length} approved post(s). Nothing was published.`);
}
export function posts() {
  const D = S.posts; if (!D) return S.postsErr ? `<div class="empty" role="alert"><b>Could not load posts</b><p>${esc(errText(S.postsErr))}</p></div>` : skeleton('Loading posts…');
  const cad = D.cadence, all = D.posts || [], now = Date.now() / 1000;
  const drafts = all.filter(p => p.status === 'draft'), ready = all.filter(p => p.status === 'ready');
  const units = ((S.an && S.an.rows) || []).filter(r => r.price);
  const chk = (n, v, on) => `<label class="chk" style="margin:4px 12px 4px 0;display:inline-flex"><input type="checkbox" name="${n}" value="${esc(v[0])}" ${on ? 'checked' : ''}> ${esc(v[1])}</label>`;
  const ch = D.channels;
  const days = []; const t0 = new Date(); t0.setHours(0, 0, 0, 0);
  for (let i = 0; i < 14; i++) { const d = new Date(t0.getTime() + i * 86400e3); const ps = all.filter(p => { const w = new Date(p.when_ts * 1000); return w.toDateString() === d.toDateString(); }); days.push({ d, ps }); }
  const prow = p => `<div class="draft" data-testid="post-row"><div class="row wrap"><b>Stock ${esc(p.unit.stock || '–')} · ${esc(p.unit.name)}</b><span class="pill-s ${p.status === 'ready' ? 'approved' : p.status === 'draft' ? 'pending' : ''}">${esc(D.statuses[p.status] || p.status)}</span><span class="src">${esc(ct(p.when))} · ${esc(p.channels.map(c => (ch.find(x => x.id === c) || {}).name || c).join(', '))}</span></div>
    <p class="src" style="white-space:pre-line">${esc(p.caption)}</p><p class="src">Price ${usd(p.unit.price)} ${tag(p.unit.price_tag)} read ${esc(ct(p.unit.price_captured_at))}. ${esc(p.unit.price_note || '')} ${esc((p.publish && p.publish.note) || '')}</p>
    <div class="row wrap">${p.status === 'draft' && D.can_approve ? `<button class="btn pill primary sm" data-act="post-act" data-id="${esc(p.id)}" data-a="approve" data-testid="post-approve">Approve</button>` : ''}${p.status !== 'rejected' ? `<button class="btn pill sm" data-act="post-edit" data-id="${esc(p.id)}">Modify</button>` : ''}${p.status === 'draft' && D.can_approve ? `<button class="btn pill sm bad" data-act="post-act" data-id="${esc(p.id)}" data-a="reject">Reject</button>` : ''}${p.status === 'ready' ? `<button class="btn pill sm ghost" data-act="post-copy" data-id="${esc(p.id)}">Copy caption</button>` : ''}</div></div>`;
  return connStrip('posts') + `<p class="src"><b>${esc(D.note)}</b> ${D.demo ? tag('DEMO') + ' Captions use the DEMO store’s simulated cars and prices.' : ''}</p>
   <h5 class="sh">Channels</h5><div class="row wrap" data-testid="post-channels">${ch.map(c => `<span class="cchip"><i></i>${esc(c.name)}: ${esc(c.label)}</span>`).join('')}</div>
   <h5 class="sh">Cadence</h5>
   ${cad ? `<div class="draft" data-testid="cadence"><div class="row wrap"><b>${esc(cad.summary)}</b><span class="pill-s ${cad.approved_at ? 'approved' : 'pending'}">${cad.approved_at ? 'Approved by ' + esc(cad.approved_by) : 'Waiting for manager approval'}</span><span class="pill-s">${cad.active ? 'active' : 'paused'}</span></div><p class="src">Picks ${esc({ newest: 'the newest arrivals', aged: 'the oldest units', below_market: 'units at or below market (exact sticker matches)' }[cad.pick] || cad.pick)}. Drafts are created 14 days ahead. ${cad.approved_at ? 'Approved cadence posts go to Ready to publish.' : 'Approve the cadence once, or each post on its own.'}</p>
     <div class="row wrap">${!cad.approved_at && D.can_approve ? '<button class="btn pill primary sm" data-act="cad-act" data-a="approve" data-testid="cad-approve">Approve cadence</button>' : ''}<button class="btn pill sm" data-act="cad-act" data-a="${cad.active ? 'pause' : 'resume'}">${cad.active ? 'Pause' : 'Resume'}</button><button class="btn pill sm bad" data-act="cad-act" data-a="stop">Stop</button></div></div>` : ''}
   <form class="mini" data-form="cadence" data-testid="cadence-form"><div class="cgrid"><div><label class="lab" for="cd-mode">How often</label><select class="inp" id="cd-mode" name="mode"><option value="daily">Daily</option><option value="weekly" ${cad && cad.mode === 'weekly' ? 'selected' : ''}>Chosen days each week</option></select></div>
     <div><label class="lab" for="cd-time">Time</label><input class="inp" id="cd-time" name="time" type="time" value="${esc((cad && cad.time) || '10:00')}"></div>
     <div><label class="lab" for="cd-pick">Which cars</label><select class="inp" id="cd-pick" name="pick">${[['newest', 'Newest arrivals'], ['aged', 'Oldest units first'], ['below_market', 'At or below market first']].map(([v, l]) => `<option value="${v}" ${cad && cad.pick === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div></div>
     <div><span class="lab">Days (weekly)</span>${DAYS.map((d, i) => chk('day', [i, d], cad ? cad.days.includes(i) : i < 5)).join('')}</div>
     <div><span class="lab">Channels</span>${ch.map(c => chk('ch', [c.id, c.name], cad ? cad.channels.includes(c.id) : c.id !== 'x')).join('')}</div>
     <div class="row wrap"><button class="btn pill sm primary" type="submit" data-testid="cadence-save">${cad ? 'Replace cadence' : 'Save cadence'}</button><span class="src">Creates drafts only. Nothing is posted.</span></div></form>
   <h5 class="sh">Draft one post</h5>
   <form class="mini" data-form="post" data-testid="post-form"><div class="cgrid"><div><label class="lab" for="pd-vin">Car</label><select class="inp" id="pd-vin" name="vin">${units.slice(0, 200).map(r => `<option value="${esc(r.vin)}">Stock ${esc(r.stock)} · ${esc(r.name)} · ${usd(r.price)}</option>`).join('')}</select></div>
     <div><label class="lab" for="pd-when">When</label><input class="inp" id="pd-when" name="when" type="datetime-local"></div></div>
     <div><span class="lab">Channels</span>${ch.map(c => chk('ch', [c.id, c.name], c.id === 'facebook')).join('')}</div>
     <label class="lab" for="pd-cap">Caption (optional: leave empty for a factual caption from the listing)</label><textarea class="inp" id="pd-cap" name="caption" rows="3" style="height:auto;padding:10px"></textarea>
     <div class="row wrap"><button class="btn pill sm" type="submit" data-testid="post-draft">Create draft</button></div></form>
   <h5 class="sh">Calendar · next 14 days</h5><div class="cal" data-testid="post-calendar">${days.map(({ d, ps }) => `<div class="d"><b>${d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}</b>${ps.map(p => `<span class="p ${p.status}" title="${esc(p.unit.name)}">${new Date(p.when_ts * 1000).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })} · Stock ${esc(p.unit.stock || '')}</span>`).join('')}</div>`).join('')}</div>
   <h5 class="sh">Waiting for approval <i class="cnt">${drafts.length}</i></h5>${drafts.filter(p => p.when_ts > now - 86400).slice(0, 10).map(prow).join('') || '<div class="empty sm">No drafts waiting.</div>'}
   <h5 class="sh">Ready to publish <i class="cnt">${ready.length}</i></h5>
   <div class="row wrap"><button class="btn pill sm" data-act="post-export" data-f="csv" data-testid="post-export" ${ready.length ? '' : 'disabled'}>Export CSV</button><button class="btn pill sm" data-act="post-export" data-f="txt" ${ready.length ? '' : 'disabled'}>Export text</button><span class="src">Publishing is not connected, so approved posts are exported or copied by you. Dealer Bot never marks anything as posted.</span></div>
   ${ready.slice(0, 10).map(prow).join('') || '<div class="empty sm">Nothing approved yet.</div>'}`;
}
const postAfter = async (t, s) => { await loadPosts(true); if (t) toast(t, s); repaint(); };
SUB.cadence = async f => { const b = { mode: f.mode.value, time: f.time.value, pick: f.pick.value, days: [...f.querySelectorAll('[name=day]:checked')].map(x => +x.value), channels: [...f.querySelectorAll('[name=ch]:checked')].map(x => x.value) };
  try { S.posts = await api('dbx', 'posts/cadence', b); await postAfter('Cadence saved', 'Drafts were created for the next 14 days. Nothing was posted.'); } catch (e) { toast('Not saved', errText(e)); } };
ACT['cad-act'] = async el => { if (el.dataset.a === 'stop' && !confirm('Stop the cadence and remove its unapproved future drafts?')) return; try { S.posts = await api('dbx', `posts/cadence/${el.dataset.a}`, {}); await postAfter('Cadence ' + el.dataset.a + (el.dataset.a === 'stop' ? 'ped' : el.dataset.a.endsWith('e') ? 'd' : 'ed')); } catch (e) { toast('Not changed', errText(e)); } };
SUB.post = async f => { const b = { vin: f.vin.value, channels: [...f.querySelectorAll('[name=ch]:checked')].map(x => x.value), caption: f.caption.value }; if (f.when.value) b.when = f.when.value;
  try { await api('dbx', 'posts/draft', b); await postAfter('Draft created', 'Waiting for a manager. Nothing was posted.'); } catch (e) { toast('Not created', errText(e)); } };
ACT['post-act'] = async el => { try { const r = await api('dbx', `posts/${el.dataset.id}/${el.dataset.a}`, {}); await postAfter(el.dataset.a === 'approve' ? 'Approved: Ready to publish' : 'Rejected', r.note); } catch (e) { toast('Not saved', errText(e)); } };
ACT['post-edit'] = async el => { const p = S.posts.posts.find(x => x.id === el.dataset.id); const cap = prompt('Edit the caption (an approved post goes back to approval):', p.caption); if (cap == null) return; try { await api('dbx', `posts/${p.id}/edit`, { caption: cap }); await postAfter('Caption updated', 'It needs a manager approval again.'); } catch (e) { toast('Not saved', errText(e)); } };
ACT['post-copy'] = async el => { const p = S.posts.posts.find(x => x.id === el.dataset.id); try { await navigator.clipboard.writeText(p.caption); toast('Caption copied', 'Paste it into the channel yourself. Nothing was posted.'); } catch (_) { toast('Copy not allowed by the browser', 'Use Export instead.'); } };
ACT['post-export'] = el => exportReady(el.dataset.f);

/* ------------------------------------------------------------------ Onboarding: website, VinSolutions, Tekion, vAuto → You're connected */
export async function loadOnboarding(force) { await Promise.allSettled([loadOv(force), loadPlug(force), loadOp(force), api('dbx', 'connect/sites').then(r => { S.sites = r; }).catch(() => {})]); }
const OPST = { signed_in: 'at', saved_unverified: 'none', needs_code: 'above', needs_person: 'above', login_failed: 'above', signing_in: 'none', not_connected: 'none', demo: 'none' };
function opCard(o, P) {
  if (!o) return '';
  const can = P.can_manage_logins, demo = P.demo;
  const task = (P.tasks || []).find(t => t.platform === o.platform && t.kind === 'mfa');
  const cap = (P.tasks || []).find(t => t.platform === o.platform && t.kind !== 'mfa');
  const saved = o.saved && o.status !== 'not_connected';
  return `<div class="vault" data-testid="op-${esc(o.platform)}"><div class="row wrap"><b>Sign in as the dealer</b><span class="pos ${OPST[o.status] || 'none'}" data-testid="op-status-${esc(o.platform)}">${esc(o.label)}</span>${o.map_verified ? '' : '<span class="pill-s">adapter: mock-proven, unverified on the real site</span>'}</div>
   <p class="src">Dealer Bot opens ${esc(o.name)} in its own secure browser with a login you give it, reads what you schedule, and asks a manager before it changes anything. ${esc(o.map_note || '')}</p>
   ${saved ? `<p class="src">Login ${esc(o.saved)}${o.saved_by ? ' by ' + esc(o.saved_by) : ''}${o.user_hint ? ' · user ' + esc(o.user_hint) : ''}${o.staff_user ? ' · staff seat: ' + esc(o.staff_user) : ''}. The password is encrypted and never shown again.</p>` : ''}
   ${task ? `<form class="row wrap" data-form="mfa" data-id="${esc(task.id)}" data-testid="mfa-form"><span class="pos above">Needs your code</span><span class="src">${esc(task.message || 'Enter the code the vendor just sent to the dealership.')}</span><input class="inp" name="code" inputmode="numeric" autocomplete="one-time-code" style="width:130px" aria-label="Sign-in code" data-testid="mfa-code"><button class="btn pill primary sm" type="submit" data-testid="mfa-submit">Send code</button></form>` : ''}
   ${cap ? `<p class="warn">Needs a person: ${esc(cap.message || 'the site showed a captcha. Dealer Bot never solves or bypasses captchas. Sign in once yourself, then press Verify.')}</p>` : ''}
   ${demo ? '<p class="src">DEMO store: logins can be saved only on your own store.</p>' : !can ? '<p class="src">Only the General Manager (owner) can add, replace or delete this login.</p>' : `
   <form class="mini cred" data-form="opcred" data-p="${esc(o.platform)}" autocomplete="off" data-testid="opcred-${esc(o.platform)}"><div class="cgrid">
     <div><label class="lab" for="oc-${o.platform}-u">Username</label><input class="inp" id="oc-${o.platform}-u" name="username" autocomplete="off" spellcheck="false" data-testid="oc-user"></div>
     <div><label class="lab" for="oc-${o.platform}-p">Password</label><input class="inp" id="oc-${o.platform}-p" name="password" type="password" autocomplete="new-password" data-secret="1" data-testid="oc-pass"></div>
     <div><label class="lab" for="oc-${o.platform}-s">Dedicated Dealer Bot seat (staff name)</label><input class="inp" id="oc-${o.platform}-s" name="staff_user" placeholder="e.g. Dealer Bot (BDC)"></div>
     <div><label class="lab" for="oc-${o.platform}-l">Login page</label><input class="inp" id="oc-${o.platform}-l" name="login_url" placeholder="${esc(o.default_login_url || 'https://')}" value="${esc(o.login_url || '')}" data-testid="oc-url"></div></div>
     <label class="chk"><input type="checkbox" name="consent" data-testid="oc-consent"> ${esc(P.consent_text)}</label>
     <p class="src">${esc(P.terms_note)}</p>
     <div class="row wrap"><button class="btn pill primary sm" type="submit" data-testid="oc-save">${saved ? 'Replace login' : 'Save login (encrypted)'}</button></div></form>`}
   ${saved && !demo ? `<div class="row wrap">${['gm', 'gsm'].includes(role()) ? `<button class="btn pill sm" data-act="op-run" data-p="${esc(o.platform)}" data-a="verify" data-testid="op-verify-${esc(o.platform)}">Test connection (sign in)</button>${o.platform === 'vauto' || o.platform === 'website_admin' ? '' : `<button class="btn pill sm" data-act="op-run" data-p="${esc(o.platform)}" data-a="read-leads">Read leads now</button>`}<button class="btn pill sm" data-act="op-run" data-p="${esc(o.platform)}" data-a="read-inventory">Read inventory now</button>
     <label class="src" style="display:inline-flex;gap:6px;align-items:center">Scheduled reads <select class="inp sm" style="width:auto" data-ch="op-sched" data-p="${esc(o.platform)}">${[0, 6, 12, 24].map(h => `<option value="${h}" ${o.read_every_hours === h ? 'selected' : ''}>${h ? 'every ' + h + ' h' : 'off'}</option>`).join('')}</select></label>` : ''}
     ${can ? `<button class="btn pill sm bad" data-act="op-disc" data-p="${esc(o.platform)}">Disconnect and delete login</button>` : ''}</div>
     ${o.last_verified ? `<p class="src">Last verified ${esc(ct(o.last_verified))}.</p>` : ''}${Object.keys(o.last_read || {}).length ? `<p class="src">Last reads: ${Object.entries(o.last_read).map(([k, v]) => esc(k + ' ' + (v && v.at ? ct(v.at) : '') + (v && v.count != null ? ' (' + v.count + ')' : ''))).join(' · ')}</p>` : ''}` : ''}</div>`;
}
function plugStep(n, p, P, extra) {
  const op = (P.op || []).find(o => o.platform === (p.id === 'website' ? 'website_admin' : p.id));
  return step(n, `${p.name} · ${p.kind}`, ON(p.state), `<div class="row wrap"><span class="pos ${ON(p.state) ? 'at' : 'none'}" data-testid="plug-state-${esc(p.id)}">${esc(p.label)}</span><span class="src">Feeds: ${p.feeds.map(f => esc(PILLAR[f] || f)).join(', ')} · ${P.demo ? 'DEMO now → ACTUAL once connected' : ON(p.state) ? 'ACTUAL' : 'nothing shown until connected'}</span></div>
    ${extra}${p.api ? `<p class="src">${esc(p.api.label)}</p>` : ''}${op && p.id !== 'website' ? opCard(op, P) : ''}`);
}
function rivalsMini(gm) {
  const sv = S.sites; if (!sv || !sv.rivals) return '';
  return `<p class="src"><b style="display:inline">Same-brand rival sites (${sv.rivals.length} of ${sv.max_rivals}):</b> ${sv.rivals.map(r => `${esc(cleanName(r.name))} (${esc(r.status === 'ok' ? (r.units ?? 0) + ' units read' : String(r.status || '').replace(/_/g, ' '))})`).join(', ') || 'none yet. Price matching needs at least one.'}</p>
   ${gm && sv.rivals.length < sv.max_rivals ? `<form class="row wrap" data-form="ob-rival"><input class="inp" name="url" placeholder="https://www.rivaldealer.com" style="max-width:260px" data-testid="ob-rival-url"><input class="inp" name="name" placeholder="Rival name (optional)" style="max-width:200px" data-testid="ob-rival-name"><button class="btn pill sm" type="submit" data-testid="ob-rival-add">Add rival</button></form>` : ''}`;
}
export function onboarding() {
  const C = S.plug, O = S.op; if (!C) return S.plugErr ? `<div class="empty" role="alert"><b>Could not load connections</b><p>${esc(errText(S.plugErr))}</p></div>` : skeleton('Loading connections…');
  const P = { ...(O || {}), op: (O && O.platforms) || [], demo: C.demo };
  const by = id => C.plugins.find(p => p.id === id); const w = by('website'), vs = by('vinsolutions'), tk = by('tekion'), va = by('vauto');
  const gm = C.can_manage && !C.demo;
  const webExtra = C.demo ? `<p class="src">The DEMO store reads simulated, fictional dealer sites. <button class="btn pill sm primary" data-open="setup" data-testid="ob-create">Create your store</button></p>` :
    `<p class="src">${w.units ? `${w.units} units (${w.with_price} priced) · last read ${esc(ct(w.last_read))} · next about ${esc(ct(w.next_read))}` : 'No units read yet.'} ${esc(w.how || '')}</p>${(w.reasons || []).length ? `<ul class="pts sm">${w.reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
     ${rivalsMini(gm)}
     ${gm ? `<form class="row wrap" data-form="ob-site"><input class="inp" name="url" placeholder="https://www.yourdealer.com" value="${esc(w.url || '')}" style="max-width:320px" data-testid="ob-site-url"><button class="btn pill sm" type="submit" data-testid="ob-site-save">Save</button><button class="btn pill sm" type="button" data-act="ob-read" data-testid="ob-site-read" ${w.reading ? 'disabled' : ''}>${w.reading ? 'Reading…' : 'Test connection (read my site)'}</button></form>` : '<p class="src">Only the GM or GSM can change the website.</p>'}`;
  const adf = p => C.demo ? '<p class="src">Lead feed (ADF/XML): set up on your own store.</p>' : `<p class="src">Lead feed (ADF/XML): ${p.enabled ? 'on' : 'off'}${p.real_adf_30d ? ` · ${p.real_adf_30d} real leads in 30 days, last ${esc(ct(p.last_adf_at))}` : ''}${p.test ? ` · last test ${p.test.ok ? 'passed' : 'failed'} ${esc(ct(p.test.at))}` : ''}. Outbound: ${esc((p.outbound && p.outbound.label) || 'off')}.</p>
     ${gm ? `<div class="row wrap"><button class="btn pill sm" data-act="plug-enable" data-id="${esc(p.id)}" data-on="${p.enabled ? '0' : '1'}" data-testid="ob-enable-${esc(p.id)}">${p.enabled ? 'Turn feed off' : 'Use the ADF lead feed'}</button><button class="btn pill sm" data-act="plug-test" data-id="${esc(p.id)}" data-testid="ob-test-${esc(p.id)}">Test connection (sample ADF lead)</button></div>` : ''}`;
  const vaExtra = `<p class="src">${esc(va.how)}</p>${va.last_import ? `<p class="src" data-testid="vauto-last">Last import ${esc(ct(va.last_import.at))}: ${esc(va.last_import.rows ?? '')} rows · ${esc(va.last_import.matched ?? '')} matched${va.last_import.via ? ' · ' + esc(va.last_import.via) : ''}</p>` : ''}
    ${gm ? `<form class="row wrap" data-form="vauto"><input type="file" name="f" accept=".csv,text/csv" data-testid="vauto-file"><button class="btn pill sm" type="submit" data-testid="vauto-import">Import CSV (test connection)</button></form>` : ''}<p class="src">${esc(va.feed_note)}</p>`;
  const conn = C.plugins.filter(p => ON(p.state));
  const allDone = conn.length >= 1;
  const sec = `<section class="secpanel" data-testid="security-panel"><h5 class="sh" style="margin-top:0">Security &amp; vendor terms</h5><ul class="pts sm">
     <li>Logins are encrypted in a server-side vault (AES-256-GCM) and never sent back to any browser after saving. Only the GM (owner) can add, replace or delete one.</li>
     <li>Every use of a login is audit-logged: who, which system, what, when.</li>
     <li>Dealer Bot signs in from its own headless browser. If the vendor asks for a code, the task shows here as “Needs your code” for a manager; the code is used once and never stored. Captchas are never solved or bypassed: they become “Needs a person”.</li>
     <li>READ actions (inventory, leads) can be scheduled. WRITE actions inside a vendor system always wait in the manager approval queue and are audit-logged with a screenshot.</li>
     <li><span>Sending to shoppers through a CRM is <b>${O && O.allow_customer_sends ? 'ON (each send still needs approval)' : 'OFF'}</b>. Email and SMS from Dealer Bot are OFF.</span></li>
     <li>${esc((O && O.terms_note) || '')}</li>
     <li><span>${O && O.real_signin_enabled ? 'Real vendor sign-in is enabled on this server.' : '<b>Real vendor sign-in is switched off on this server.</b> The adapters are proven only against local mock vendor sites; they are unverified on the real VinSolutions, Tekion and vAuto sites until a dealer account is used.'}</span></li></ul>
     ${O && O.can_manage_logins ? `<label class="chk"><input type="checkbox" data-ch="op-sends" ${O.allow_customer_sends ? 'checked' : ''}> Allow shopper follow-ups through a signed-in CRM (each one still needs a manager's approval)</label>` : ''}
     ${(O && O.audit || []).length ? how('Audit log (latest)', `<ul class="pts sm" data-testid="op-audit">${O.audit.slice(0, 15).map(a => `<li>${esc(ct(a.at))} · ${esc(a.who || '')} · ${esc(a.platform || '')} · ${esc(a.action || '')} ${esc(a.result || '')}</li>`).join('')}</ul>`) : ''}</section>`;
  const writes = (O && O.writes || []);
  const wq = writes.length ? `<h5 class="sh">Actions inside vendor systems <i class="cnt">${writes.filter(x => x.status === 'pending_approval').length}</i></h5>${writes.slice(0, 12).map(x => `<div class="draft" data-testid="op-write"><div class="row wrap"><b>${esc(x.label)} · ${esc(x.platform)}</b><span class="pill-s">${esc(x.status.replace(/_/g, ' '))}</span><span class="src">requested by ${esc(x.requested_by)} ${esc(ct(x.requested_at))}</span></div>
     <p class="src">${esc(Object.entries(x.params || {}).map(([k, v]) => k + ': ' + v).join(' · '))}</p>
     <div class="row wrap">${x.status === 'pending_approval' && O.can_approve ? `<button class="btn pill primary sm" data-act="op-write" data-id="${esc(x.id)}" data-d="approve" data-testid="op-write-approve">Approve and run</button><button class="btn pill sm bad" data-act="op-write" data-id="${esc(x.id)}" data-d="reject">Reject</button>` : ''}${x.shot ? `<button class="btn pill sm ghost" data-act="op-shot" data-id="${esc(x.id)}">View screenshot</button>` : ''}</div>
     ${S.ui.shot && S.ui.shot.id === x.id ? `<img alt="Screenshot after the action" src="data:image/png;base64,${S.ui.shot.b64}" style="max-width:100%;border-radius:10px;margin-top:8px">` : ''}</div>`).join('')}` : '';
  return `<p class="src"><b>${esc(C.rule)}</b></p><div class="steps">
    ${plugStep(1, w, P, webExtra)}
    ${plugStep(2, vs, P, adf(vs))}
    ${plugStep(3, tk, P, adf(tk))}
    ${plugStep(4, va, P, vaExtra)}
    <section class="step ${allDone ? 'done cur' : ''}" data-testid="ob-summary"><div class="step-h"><span class="step-n">${allDone ? '✓' : '5'}</span><b>${allDone ? "You're connected" : 'Not connected yet'}</b></div>
     ${C.plugins.map(p => `<p class="src">${ON(p.state) ? '✓' : '○'} <b style="display:inline">${esc(p.name)}</b>: ${esc(p.label)} → feeds ${p.feeds.map(f => esc(PILLAR[f] || f)).join(', ')}</p>`).join('')}
     <p class="src">${C.demo ? 'This is the DEMO store: every connection is simulated. Create your store to connect real systems.' : allDone ? 'Labels switch from DEMO to ACTUAL wherever a connection is on. Everything else stays “not connected”.' : 'Connect at least your website to start.'}</p>
     <div class="row wrap"><button class="btn pill sm" data-open="pricing">Price matching</button><button class="btn pill sm" data-open="crm">CRM</button><button class="btn pill sm" data-open="posts">Scheduled posts</button><button class="btn pill sm ghost" data-open="connect">Connection details</button></div></section></div>
    ${wq}${sec}<p class="src">${esc(C.trademark)}</p>`;
}
const obAfter = async (t, s) => { invalidate('conn', 'ov', 'an'); await loadOnboarding(true); if (t) toast(t, s); repaint(); };
SUB['ob-site'] = async f => { const u = f.url.value.trim(); if (!u) { toast('Type your website address'); return; } try { await api('dbx', 'connect/sites', { urls: [u], feed_url: '' }); await obAfter('Website saved', 'Press “Test connection” to read it.'); } catch (e) { toast('Not saved', errText(e)); } };
SUB['ob-rival'] = async f => { const b = { website_url: f.url.value.trim() }; if (f.name.value.trim()) b.name = f.name.value.trim(); if (!b.website_url) { toast('Type the rival website'); return; } try { const r = await api('dbx', 'connect/rivals', b); await obAfter('Rival added', 'It is read with your site when you press Test connection.'); } catch (e) { toast('Not added', errText(e)); } };
let obTimer = null;
ACT['ob-read'] = async el => { el.disabled = true; try { const r = await api('dbx', 'connect/sync', {}); await obAfter(r.already_running ? 'Already reading' : 'Website read started', r.note); clearTimeout(obTimer); const poll = n => { obTimer = setTimeout(async () => { await loadPlug(true); try { S.sites = await api('dbx', 'connect/sites'); } catch (_) {} quietRepaint(); const w = S.plug && S.plug.plugins.find(p => p.id === 'website'); if (w && w.reading && n < 120) poll(n + 1); }, 5000); }; poll(0); } catch (e) { toast('Not started', errText(e)); el.disabled = false; } };
SUB.vauto = async f => { const file = f.f.files[0]; if (!file) { toast('Choose your vAuto CSV export'); return; } const csv = await file.text(); try { const r = await api('dbx', 'connections/vauto/import', { csv }, { ms: 60000 }); await obAfter('vAuto file imported', r.note); } catch (e) { toast('Import failed', errText(e)); } };
SUB.opcred = async f => { const p = f.dataset.p; const b = { username: f.username.value.trim(), password: f.password.value, staff_user: f.staff_user.value.trim(), login_url: f.login_url.value.trim(), consent: f.consent.checked };
  f.password.value = '';
  try { await api('dbx', `operator/${p}/credentials`, b); await obAfter('Login saved, encrypted', 'It will not be shown again. Press “Test connection” to sign in.'); } catch (e) { toast('Not saved', errText(e)); } };
let opTimer = null;
/* Polling never repaints over something the person is typing or a file they picked (an MFA code, a password, a vAuto CSV). */
const editing = () => { const b = document.getElementById('specBody'); if (!b) return false; const a = document.activeElement;
  if (a && b.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) && !a.dataset.in) return true;
  return [...b.querySelectorAll('form input, form textarea')].some(i => i.type === 'file' ? !!(i.files && i.files.length) : (i.type === 'checkbox' || i.type === 'radio') ? false : i.value !== i.defaultValue); };
const quietRepaint = () => { if (S.panel === 'onboarding' && !editing()) repaint(); };
const pollOp = (n = 0) => { clearTimeout(opTimer); opTimer = setTimeout(async () => { await loadOp(true); await loadPlug(true); quietRepaint(); const busy = (S.op.jobs || []).some(j => ['queued', 'running', 'waiting_code'].includes(j.status)); if ((busy || (S.panel === 'onboarding' && editing())) && n < 90) pollOp(n + 1); }, 2500); };
ACT['op-run'] = async el => { el.disabled = true; try { const r = await api('dbx', `operator/${el.dataset.p}/${el.dataset.a}`, {}); toast('Started', r.note); pollOp(); } catch (e) { toast('Not started', errText(e)); } await obAfter(); };
INP['op-sched'] = async el => { try { await api('dbx', `operator/${el.dataset.p}/schedule`, { hours: +el.value }); await obAfter('Read schedule saved', 'Only reads are scheduled. Changes inside the system always need approval.'); } catch (e) { toast('Not saved', errText(e)); } };
INP['op-sends'] = async el => { try { await api('dbx', 'operator/settings/customer-sends', { on: el.checked }); await obAfter(el.checked ? 'Allowed, with approval per send' : 'Shopper sends OFF'); } catch (e) { toast('Not changed', errText(e)); el.checked = !el.checked; } };
ACT['op-disc'] = async el => { if (!confirm('Disconnect and permanently delete this login from the vault?')) return; try { await api('dbx', `operator/${el.dataset.p}/disconnect`, {}); await obAfter('Disconnected', 'The login was deleted from the vault.'); } catch (e) { toast('Not changed', errText(e)); } };
SUB.mfa = async f => { try { await api('dbx', `operator/tasks/${f.dataset.id}`, { code: f.code.value.trim() }); f.code.value = ''; toast('Code sent', 'Used once for this sign-in and not stored.'); pollOp(); } catch (e) { toast('Code not accepted', errText(e)); } };
ACT['op-write'] = async el => { try { await api('dbx', `operator/writes/${el.dataset.id}`, { decision: el.dataset.d }); toast(el.dataset.d === 'approve' ? 'Approved: running' : 'Rejected', el.dataset.d === 'approve' ? 'A screenshot is saved when it finishes.' : ''); pollOp(); await obAfter(); } catch (e) { toast('Not saved', errText(e)); } };
ACT['op-shot'] = async el => { try { const r = await api('dbx', `operator/writes/${el.dataset.id}/shot`); S.ui.shot = { id: el.dataset.id, b64: r.png_b64 }; repaint(); } catch (e) { toast('No screenshot', errText(e)); } };
