// Dealer Bot · 24/7 BDC / CRM integration dashboard. Every number comes from the server with its label (DEMO DATA / ACTUAL / UNVERIFIED).
// Nothing here sends anything: approvals only move a draft to "approved"; with no provider connected it waits.
import { S, ACT, esc, ct, ago, tag, toast, api, errText, isDemo, isReview, repaint, how } from './core.js?v=3p2';

export async function loadBdc(force) {
  if (S.bdc && !force && Date.now() - (S.at.bdc || 0) < 15000) return S.bdc;
  try { S.bdc = await api('dbx', 'bdc/dashboard'); S.at.bdc = Date.now(); S.bdcErr = null; } catch (e) { S.bdcErr = e; }
  return S.bdc;
}
const can = p => !!(S.bdc && (S.bdc.permissions || []).includes(p));
const live = () => S.bdc && S.bdc.mode === 'account';
const TABS = [['overview', 'Overview'], ['queue', 'Lead queue'], ['approvals', 'Approvals'], ['automation', 'Automation'], ['timeline', '24/7 timeline'], ['integrations', 'Integrations']];
const pill = (t, cls = '') => `<span class="pill-s ${cls}">${esc(t)}</span>`;
const state = s => s === 'connected' ? pill('Connected', 'approved') : pill(s === 'not_connected' || !s ? 'Not connected' : s);
const roLabel = () => isDemo() ? 'DEMO store is read-only: sign in to your own store to act' : 'Your role cannot do this';
const btn = (act, id, label, perm, extra = '') => live() && can(perm) ? `<button class="btn pill sm ${extra}" data-act="${act}" data-id="${esc(id)}">${esc(label)}</button>` : `<button class="btn pill sm ${extra}" disabled title="${esc(roLabel())}">${esc(label)}</button>`;

function metrics(B) {
  if (!B.metrics.length) return '';
  return `<div class="bdc-kpis" data-testid="bdc-metrics">${B.metrics.map(m => `<div class="kpi"><div class="src">${esc(m.label)}</div><b class="bdc-v">${m.value == null ? '–' : esc(m.unit === 'minutes' && m.value >= 120 ? (m.value / 60).toFixed(1) + ' h' : m.value + (m.unit === 'seconds' ? ' s' : m.unit === 'minutes' ? ' min' : ''))}</b>${tag(m.tag)}
    ${how('How this is calculated', `<p class="src"><b>Source:</b> ${esc(m.source)}<br><b>Calculation:</b> ${esc(m.calc)}<br><b>As of:</b> ${esc(ct(m.at))}</p>`)}</div>`).join('')}</div>`;
}
function killSwitch(B) {
  const k = B.kill_switch || {};
  return `<div class="bdc-kill ${k.on ? 'on' : ''}" data-testid="bdc-kill"><div><b>Kill switch: ${k.on ? 'ON: all automation and sending stopped' : 'off'}</b>
    <span class="src">${k.on ? esc((k.global ? 'Global (server env). ' : '') + (k.reason || '') + (k.at ? ' · ' + ct(k.at) : '') + (k.by ? ' · by ' + k.by : '')) : 'One tap stops every rule, cadence step and send for this store. Drafts stay saved.'}</span></div>
    ${B.mode === 'review' ? '' : k.on ? btn('bdc-kill', '0', 'Release', 'killswitch.release') : btn('bdc-kill', '1', 'Stop everything', 'killswitch.engage', 'bad')}</div>`;
}
function lifecycle(B) {
  return `<div class="bdc-life" data-testid="bdc-lifecycle">${B.lifecycle.map(l => `<button class="bdc-lc${S.ui.bdcLc === l.key ? ' on' : ''}" data-act="bdc-lc" data-id="${esc(l.key)}"><span>${esc(l.label)}</span><b>${l.count == null ? '–' : l.count}</b></button>`).join('')}</div>`;
}
function overview(B) {
  const conn = B.crm_connections.map(c => `<div class="bdc-row"><b>${esc(c.name)}</b>${state(c.state)}<span class="src">${esc(c.adapter || '')}</span></div>`).join('');
  const comms = Object.values(B.comms.providers).map(p => `<div class="bdc-row"><b>${esc(p.provider === 'sendgrid' ? 'SendGrid email' : p.provider === 'twilio_sms' ? 'Twilio SMS' : p.provider === 'twilio_voice' ? 'Twilio voice' : p.provider)}</b>${state(p.state)}</div>`).join('');
  return `${killSwitch(B)}${metrics(B)}
    <h5 class="sh">Leads by status ${tag(B.tag)}</h5>${lifecycle(B)}
    <div class="bdc-2"><div><h5 class="sh">CRM connections</h5>${conn}</div><div><h5 class="sh">Email · SMS · voice</h5>${comms}<p class="src">${esc(B.comms.note)}</p></div></div>
    ${B.missing && B.missing.length ? `<div class="bdc-miss" role="note"><b>What is not set up yet</b><ul class="pts">${B.missing.map(m => `<li>${esc(m)}</li>`).join('')}</ul></div>` : ''}
    <p class="src"><b>AI drafting:</b> ${esc(B.agent.note)} ${esc(B.agent.rules || '')}</p>`;
}
function queue(B) {
  const f = S.ui.bdcLc; const ls = B.leads.filter(l => !f || l.status === f);
  if (B.mode === 'review') return `<div class="empty sm">CRM not connected: no leads to show for this store, real or invented.</div>`;
  return `${lifecycle(B)}<p class="src">${f ? `Showing ${esc((B.lifecycle.find(x => x.key === f) || {}).label || f)} · <button class="lnk" data-act="bdc-lc" data-id="">show all</button>` : 'Sorted: At Risk first, then Hot, then New, then by priority.'} Priority is a deterministic 0–100 score; open a lead to see every point.</p>
    <div class="bdc-list" data-testid="bdc-queue">${ls.map(l => `<div class="draft" data-testid="bdc-lead"><div class="row wrap"><b>${esc(l.name)}</b>${pill(l.status_label)}<span class="pill-s">P${l.priority ?? '–'}</span>${tag(B.tag)}${l.consent && l.consent.opted_out ? pill('Opted out') : ''}${l.escalation ? pill('Escalated') : ''}</div>
      <p class="src">${esc(l.source || '')} · ${esc(l.vehicle || 'no unit named')} · in ${esc(ct(l.created_at))} (${esc(ago(l.created_at))}) · ${esc(l.assigned_to || 'unassigned')}${l.last_contact_at ? ' · last contact ' + esc(ago(l.last_contact_at)) : ''}</p>
      ${l.next_action ? `<p class="bdc-next"><b>Next:</b> ${esc(l.next_action)}</p>` : ''}${l.escalation ? `<p class="src">Escalation: ${esc(l.escalation)}</p>` : ''}
      ${how('Why this priority', `<ul class="pts sm">${(l.priority_reasons || []).map(r => `<li>${esc(r)}</li>`).join('')}</ul>`)}</div>`).join('') || '<div class="empty sm">No leads in this status.</div>'}</div>`;
}
function approvals(B) {
  if (B.mode === 'review') return `<div class="empty sm">Nothing to approve: CRM not connected for this store.</div>`;
  const ap = B.approvals;
  return `<p class="src">Every customer message is a draft until a manager approves it. Approved messages still wait: no email/SMS provider is connected, so nothing is delivered. ${tag(B.tag)}</p>
    <div class="bdc-list" data-testid="bdc-approvals">${ap.map(d => `<div class="draft" data-testid="bdc-approval"><div class="row wrap"><b>${esc(d.lead)}</b>${pill(d.kind.replace('_', ' '))}${pill(d.channel.toUpperCase())}${pill(d.status === 'held_consent' ? 'Held: consent' : d.status, d.status === 'pending' ? 'pending' : d.status === 'approved' ? 'approved' : '')}<span class="src">drafted ${esc(ago(d.created_at))} · ${esc(d.drafter || '')}</span></div>
      ${d.subject ? `<p><b>${esc(d.subject)}</b></p>` : ''}<p class="bdc-body">${esc(d.body)}</p>
      ${d.facts && d.facts.unit ? `<p class="src">Facts used: ${esc(d.facts.unit)} (inventory read ${esc(ct(d.facts.inventory_captured_at))})</p>` : ''}
      ${d.hold_reason ? `<p class="src">Held: ${esc(d.hold_reason)}</p>` : ''}${d.delivery_note ? `<p class="src">${esc(d.delivery_note)}</p>` : ''}${d.escalation ? `<p class="src">Escalated: ${esc(d.escalation)}</p>` : ''}
      ${d.status === 'pending' ? `<div class="row wrap">${btn('bdc-approve', d.id, 'Approve', 'approvals.decide', 'primary')}${btn('bdc-reject', d.id, 'Reject', 'approvals.decide', 'ghost')}</div>` : ''}</div>`).join('') || '<div class="empty sm">No drafts waiting.</div>'}</div>`;
}
function automation(B) {
  const rules = B.rules.map(r => `<div class="draft" data-testid="bdc-rule"><div class="row wrap"><b>${esc(r.name)}</b>${pill(r.status, r.status === 'Active' ? 'approved' : '')}</div>
    <p class="src">Trigger: ${esc(r.trigger)} · actions: ${esc(r.actions.join(' → '))} · max ${r.rate_per_hour}/h · ${r.max_attempts} attempts${r.last_run ? ' · last run ' + esc(r.last_run.status) : ' · never run'}</p>
    <div class="row wrap">${['Active', 'Testing', 'Paused'].filter(s => s !== r.status).map(s => btn('bdc-rule', r.id + '|' + s, s === 'Testing' ? 'Test (dry run)' : s === 'Active' ? 'Activate' : 'Pause', 'automation.manage', 'ghost')).join('')}</div></div>`).join('');
  const runs = B.runs.map(x => `<div class="bdc-run" data-testid="bdc-run"><span class="pill-s ${x.status === 'succeeded' ? 'approved' : ''}">${esc(x.status)}${x.dry_run ? ' · dry run' : ''}</span><span>${esc(x.event)} · attempt ${x.attempt}</span><span class="src">${esc(ct(new Date(x.started_at * 1000).toISOString()))}${x.error ? ' · ' + esc(x.error) : ''}</span></div>`).join('');
  const tiers = B.tiers.categories.map(c => `<tr><th scope="row">${esc(c.label)}</th>${Object.keys(B.tiers.tier_labels).map(t => `<td>${c.tiers[t] ? '●' : '○'}</td>`).join('')}</tr>`).join('');
  return `<h5 class="sh">Rules <i class="cnt">${B.rules.length}</i></h5>${rules || '<div class="empty sm">No rules for this store yet.</div>'}
    <p class="src">Statuses: Draft · Testing (dry run, drafts nothing) · Active · Paused · Failed (set automatically after 3 failures in a row). Every event has an idempotency key, so a retry never drafts twice.</p>
    <h5 class="sh">Run history <i class="cnt">${B.runs.length}</i></h5><div class="bdc-runs">${runs || '<div class="empty sm">No runs yet.</div>'}</div>
    <h5 class="sh">Permission tiers</h5><div class="tblwrap"><table class="tbl bdc-tiers"><thead><tr><th>Category</th>${Object.values(B.tiers.tier_labels).map(l => `<th>${esc(l)}</th>`).join('')}</tr></thead><tbody>${tiers}</tbody></table></div>
    <p class="src">Only AI drafting is on. Auto-send tiers stay off and the server refuses them until a provider is connected; rule-based auto-send is refused outright for now.</p>
    ${B.caps ? `<p class="src">Loop caps: at most ${B.caps.cadence_max_touches} cadence touches per lead (days ${esc(B.caps.cadence_days.join(', '))}), ≥${B.caps.cadence_min_gap_hours} h apart, ${B.caps.tenant_drafts_per_day} drafts/day per store. A customer reply pauses the cadence.</p>` : ''}`;
}
function timeline(B) {
  if (!B.timeline.length) return `<div class="empty sm">${B.mode === 'review' ? 'CRM not connected: no activity to show.' : 'No activity yet.'}</div>`;
  return `<p class="src">What Dealer Bot did around the clock (from the audit log, store time). ☾ = outside showroom hours. ${tag(B.tag)}</p>
    <ol class="bdc-tl" data-testid="bdc-timeline">${B.timeline.map(e => `<li class="${e.after_hours ? 'ah' : ''}"><span class="t">${e.after_hours ? '☾ ' : ''}${esc(e.local)}</span><span>${esc(e.text)}</span></li>`).join('')}</ol>`;
}
function integrations(B) {
  const v = B.crm_connections.map(c => `<details class="how" data-testid="bdc-vendor"><summary>${esc(c.name)} · ${esc(c.label)}</summary><div class="hb">
    <dl class="kv"><dt>Status</dt><dd>${state(c.state)} ${esc(c.adapter || '')}</dd><dt>API</dt><dd>${esc(c.api || '')}</dd><dt>Lead feed</dt><dd>${esc(c.feed || '')}</dd><dt>Real auth method</dt><dd>${esc(c.auth || '')}</dd><dt>Works today</dt><dd>${esc(c.today || '')}</dd></dl>
    <b>Vendor prerequisites</b><ul class="pts sm">${(c.prereqs || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
    <b>Setup checklist</b><ol class="pts sm">${(c.checklist || []).map(x => `<li>${esc(x)}</li>`).join('')}</ol>
    <p class="src">Sources: ${(c.sources || []).map(esc).join(' · ')}</p></div></details>`).join('');
  const fm = B.field_mappings || {};
  const adf = (fm.adf || []).map(m => `<tr><td class="mono">${esc(m.dealerbot)}</td><td class="mono">${esc(m.crm)}</td><td>${tag(m.tag.split(' (')[0])}</td></tr>`).join('');
  const sync = B.sync_history.map(x => `<div class="bdc-run"><span class="pill-s ${x.ok ? 'approved' : ''}">${x.ok ? 'ok' : 'errors'}</span><span>${esc(x.direction)} · ${esc(x.system)} · ${x.count} ${esc(x.kind)}</span><span class="src">${esc(ct(x.at))}</span></div>`).join('');
  const errs = B.errors.map(e => `<div class="draft" data-testid="bdc-error"><b>${esc(e.where)}</b> <span class="src">${esc(ct(e.at))}</span><p class="src">${esc(e.error)}</p><p class="bdc-next"><b>Fix:</b> ${esc(e.fix)}</p></div>`).join('');
  const prq = Object.entries(B.comms.prereqs || {}).map(([k, a]) => `<li><b>${esc(k)}</b><ul class="pts sm">${a.map(x => `<li>${esc(x)}</li>`).join('')}</ul></li>`).join('');
  return `<p class="src">No CRM vendor API is connected. Each adapter is an UNVERIFIED mock until a real end-to-end test passes. Dealer Bot is not a certified integration with any of these vendors.</p>${v}
    <h5 class="sh">Field mapping: ADF/XML (works today)</h5><div class="tblwrap"><table class="tbl"><thead><tr><th>Dealer Bot</th><th>ADF/XML</th><th>Label</th></tr></thead><tbody>${adf}</tbody></table></div>
    <p class="src">Vendor API field mapping: ${tag((fm.api || {}).tag)} ${esc((fm.api || {}).note || '')}</p>
    <h5 class="sh">Sync history <i class="cnt">${B.sync_history.length}</i></h5><div class="bdc-runs">${sync || '<div class="empty sm">No syncs yet.</div>'}</div>
    <h5 class="sh">Errors to fix <i class="cnt">${B.errors.length}</i></h5>${errs || '<div class="empty sm">No errors.</div>'}
    <h5 class="sh">Email · SMS · voice: what is needed before anything can send</h5><ul class="pts sm">${prq}</ul>`;
}
export function bdc() {
  const B = S.bdc;
  if (!B) return S.bdcErr ? `<div class="empty" role="alert"><b>Could not load the 24/7 BDC dashboard</b><p>${esc(errText(S.bdcErr))}</p></div>` : '';
  const t = S.ui.bdcTab || 'overview';
  const body = { overview, queue, approvals, automation, timeline, integrations }[t] || overview;
  const head = B.mode === 'review' ? `<p class="src"><b>CRM not connected.</b> ${esc(B.note || '')}</p>` : B.mode === 'demo' ? `<p class="src">${tag('DEMO DATA')} A fictional store run through the real engine: leads, drafts and runs below are invented examples. Nothing was sent to anyone.</p>` : `<p class="src">${tag('ACTUAL')} Your store${B.role_label ? ' · you are ' + esc(B.role_label) : ''}.</p>`;
  return `<section class="bdc" data-testid="bdc-dashboard"><div class="row wrap"><h4 class="bdc-h">24/7 AI BDC</h4><span class="src">Draft &amp; approval mode · sending OFF · updated ${esc(ct(B.generated_at))}</span></div>${head}
    <div class="tabs" role="tablist">${TABS.map(([k, l]) => `<button class="tab${t === k ? ' on' : ''}" role="tab" aria-selected="${t === k}" data-act="bdc-tab" data-k="${k}" data-testid="bdc-tab-${k}">${esc(l)}${k === 'approvals' && B.approvals.length ? `<i>${B.approvals.filter(a => a.status !== 'approved').length}</i>` : ''}</button>`).join('')}</div>
    <div class="bdc-body-wrap">${body(B)}</div></section>`;
}
const after = async (t, s) => { await loadBdc(true); if (t) toast(t, s); repaint(); };
ACT['bdc-tab'] = el => { S.ui.bdcTab = el.dataset.k; repaint(); };
ACT['bdc-lc'] = el => { S.ui.bdcLc = el.dataset.id || null; S.ui.bdcTab = 'queue'; repaint(); };
ACT['bdc-approve'] = async el => { el.disabled = true; try { await api('v2', `bdc/approvals/${el.dataset.id}/approve`, {}); await after('Approved', 'It waits until a provider is connected: nothing is sent yet.'); } catch (e) { toast('Not approved', errText(e)); el.disabled = false; } };
ACT['bdc-reject'] = async el => { try { await api('v2', `bdc/approvals/${el.dataset.id}/reject`, {}); await after('Rejected'); } catch (e) { toast('Not rejected', errText(e)); } };
ACT['bdc-rule'] = async el => { const [id, st] = el.dataset.id.split('|'); try { await api('v2', `bdc/rules/${id}/status`, { status: st }); await after('Rule ' + st); } catch (e) { toast('Not changed', errText(e)); } };
ACT['bdc-kill'] = async el => { const on = el.dataset.id === '1'; let reason = ''; if (on) { reason = prompt('Why are you stopping all automation? (saved in the audit log)') || ''; if (!reason.trim()) return; }
  try { await api('v2', 'bdc/kill', { on, reason }); await after(on ? 'Everything stopped' : 'Kill switch released'); } catch (e) { toast('Not changed', errText(e)); } };
