// White-label store workspace: /s/<tenant>/ (or a mapped custom domain). The server decides what this browser may see from the
// credential it sends (store session token or private review key); this page only renders what the API returns.
import { $, $$, esc, fmtTime, creds, api, applyTheme, setLogo, car3d, tag } from '/wl/common.js?v=2';
import { twofaSection, wireTwofa } from '/wl/twofa.js?v=2';
import { colorsUI } from '/wl/colors.js?v=1';
import { inventoryUI } from '/wl/inventory.js?v=1';

const S = { tid: null, me: null, dash: null, tab: 'overview', role: null, cat: 'pricing' };
const m = location.pathname.match(/^\/s\/([a-z0-9][a-z0-9-]{2,47})\/?$/);
S.tid = m ? m[1] : null;
const qs = new URLSearchParams(location.search);
if (S.tid && qs.get('key')) { creds.setKey(S.tid, qs.get('key').slice(0, 200)); qs.delete('key'); history.replaceState(null, '', location.pathname + (qs.toString() ? '?' + qs : '') + location.hash); }
if (S.tid && qs.get('signin') === '1') { qs.delete('signin'); history.replaceState(null, '', location.pathname + location.hash); }

const TABS = [['overview', 'Overview'], ['inbox', 'Approval inbox'], ['workers', 'Bot workers'], ['log', 'Action log'], ['inventory', 'Inventory'], ['connect', 'Connect tools'], ['brand', 'Branding'], ['billing', 'Billing'], ['usage', 'Usage']];
const ADMIN_ONLY = new Set(['brand', 'usage']);
const STATUS_LIGHT = { not_connected: 'off', saved_verifying: 'amber', connected: 'green', needs_attention: 'red' };

function toast(msg, ok = true) { const t = $('#toast'); t.textContent = msg; t.className = 'toast on ' + (ok ? 'ok' : 'bad'); clearTimeout(toast._t); toast._t = setTimeout(() => t.className = 'toast', 4200); }

async function boot() {
  car3d($('#hero'), $('#stage3d'), $('#car3d'));
  let r;
  try { r = await api('/api/wl/resolve' + (S.tid ? '?tid=' + S.tid : ''), { tid: S.tid }); }
  catch (e) {
    if (S.tid && creds.token(S.tid) && e.status === 403) { creds.setToken(S.tid, null); return boot(); }
    $('#sname').textContent = 'Dealer workspace'; $('#heroName').textContent = 'Store not found';
    $('#heroTag').textContent = 'This store page does not exist, or it needs its private access link.'; $('#notfound').classList.remove('hide');
    document.title = 'Store not found'; return;
  }
  S.tid = r.brand.tid; S.role = r.role; paintBrand(r.brand);
  if (r.role === 'public') { $('#gate').classList.remove('hide'); return; }
  await load(); paintTabs(); go(location.hash.slice(1).split('?')[0] || 'overview');
}

function paintBrand(b) {
  applyTheme(b); setLogo($('#logo'), b);
  $('#sname').textContent = b.display_name; $('#sloc').textContent = b.location || '';
  $('#heroName').textContent = b.display_name;
  $('#heroTag').textContent = b.tagline || 'Leads, trades, pricing, appraisals and paperwork, drafted by Dealer Bot and approved by your managers.';
  document.title = b.display_name + ' · Workspace';
  const rb = $('#roleBadge'); rb.hidden = false;
  if (b.demo) { rb.textContent = 'DEMO DATA'; rb.className = 'badge demo'; rb.title = 'Fictional store. Every lead, unit and count is simulated.'; }
  else if (S.role === 'admin' && creds.key(S.tid) && !creds.token(S.tid)) { rb.textContent = 'PRIVATE PILOT'; rb.className = 'badge pilot'; }
  else if (S.role === 'admin') { rb.textContent = 'STORE ADMIN'; rb.className = 'badge'; }
  else rb.hidden = true;
  $('#signOut').hidden = !(creds.token(S.tid) || creds.key(S.tid));
}

async function load() {
  const [me, dash] = await Promise.all([api(`/api/wl/t/${S.tid}/me`, { tid: S.tid }), api(`/api/wl/t/${S.tid}/dashboard`, { tid: S.tid })]);
  S.me = me; S.dash = dash; S.role = me.role;
  const meta = $('#heroMeta'); meta.innerHTML = '';
  const chip = (txt, cls) => { const s = document.createElement('span'); s.className = 'badge ' + (cls || ''); s.textContent = txt; meta.appendChild(s); };
  chip(me.bot_mode === 'draft_approval' ? 'BOT ON · DRAFT & APPROVAL MODE' : 'BOT OFF', me.bot_mode === 'draft_approval' ? 'safe' : '');
  chip('SENDING OFF');
  if (S.role === 'admin' && creds.token(S.tid) && me.onboarding && me.onboarding.step !== 'done' && !dash.store.demo) {
    const a = document.createElement('a'); a.className = 'btn primary'; a.href = `/signup/?tid=${S.tid}`; a.textContent = 'Resume onboarding'; meta.appendChild(a);
  }
}

function paintTabs() {
  const nav = $('#tabs'); nav.classList.remove('hide'); nav.innerHTML = '';
  for (const [k, l] of TABS) {
    if (ADMIN_ONLY.has(k) && S.role !== 'admin') continue;
    const b = document.createElement('button'); b.type = 'button'; b.role = 'tab'; b.dataset.k = k; b.textContent = l;
    if (k === 'inbox') { const n = S.dash.pending.length; if (n) { const s = document.createElement('span'); s.className = 'n'; s.textContent = n; b.appendChild(s); } }
    b.addEventListener('click', () => go(k)); nav.appendChild(b);
  }
}

function go(k) {
  if (!TABS.some(t => t[0] === k) || (ADMIN_ONLY.has(k) && S.role !== 'admin')) k = 'overview';
  S.tab = k; history.replaceState(null, '', '#' + k);
  $$('#tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.k === k));
  $$('section.panel').forEach(p => p.classList.toggle('on', p.id === 'p-' + k));
  ({ overview, inbox, workers, log, inventory, connect, brand, billing, usage })[k]();
}

async function refresh() { await load(); paintTabs(); go(S.tab); }

const card = c => `<div class="card count" data-testid="count-${esc(c.key)}"><div class="l">${esc(c.label)}</div><div class="v">${c.value === null || c.value === undefined ? '—' : esc(c.value)}</div>${tag(c.tag)}<div class="src">${esc(c.source)}${c.as_of ? ' · ' + fmtTime(c.as_of) : ''}${c.note ? '<br>' + esc(c.note) : ''}</div></div>`;
const light = st => `<span class="light ${STATUS_LIGHT[st] || 'off'}" aria-hidden="true"></span>`;

function overview() {
  const d = S.dash, p = $('#p-overview');
  const pilotLink = (S.role === 'admin' && creds.key(S.tid) && !creds.token(S.tid)) ? `<a class="btn" href="/?store=${esc(S.tid)}&key=${encodeURIComponent(creds.key(S.tid))}&open=pricing" rel="noreferrer">Open price matching (pilot)</a>` : '';
  p.innerHTML = `<h2>Overview</h2><p class="sub">${esc(d.data_note)}</p>
    <div class="note ok" data-testid="safety">${esc(d.safety.mode)} Live automation: ${esc(d.safety.live_automation)}</div>
    <div class="grid">${d.counts.map(card).join('')}</div>
    <h2 class="mt2">Connections</h2><div class="grid">${d.connections.map(c => `<div class="card"><div class="row">${light(c.status)}<b>${esc(c.name)}</b></div><div class="l mt">${esc(c.status_text)}</div></div>`).join('')}</div>
    <h2 class="mt2">Add-ons</h2><div class="grid addons">${(d.addons || []).map(a => `<div class="card"><b>${esc(a.name)}</b><div class="l mt">${esc(a.status_text)}</div><div class="src">${esc(a.note)}</div></div>`).join('')}</div>
    <div class="row mt2">${pilotLink}<button class="btn" type="button" id="goInbox">Open approval inbox (${d.pending.length})</button></div>`;
  $('#goInbox').addEventListener('click', () => go('inbox'));
}

function draftCard(d) {
  const canAct = d.status === 'pending' && (S.role === 'admin' || S.role === 'demo');
  return `<div class="card draft" data-testid="draft" data-id="${esc(d.id)}">
    <div class="row"><span class="st ${esc(d.status)}">${esc(d.status.toUpperCase())}</span><b>${esc(d.title)}</b><span class="grow"></span>${tag(d.data_label)}</div>
    <div class="src">${esc(d.agent)} · ${esc(d.system)} · ${esc(d.adapter)} · drafted ${fmtTime(d.created_at)} · to: ${esc(d.to || '—')} · data: ${esc(d.data_source || '')}</div>
    ${d.context ? `<div class="src">Context: ${esc(d.context)}</div>` : ''}
    <pre data-role="body">${esc(d.body)}</pre>
    ${d.decided_by ? `<div class="src">${esc(d.status)} by <b>${esc(d.decided_by)}</b> · ${fmtTime(d.decided_at)}${d.edited ? ' · edited by a manager' : ''}</div>` : ''}
    ${d.status === 'approved' ? `<div class="note warn">${esc(d.execution.reason)}</div>` : ''}
    ${canAct ? `<div class="editbox hide"><textarea aria-label="Edit draft">${esc(d.body)}</textarea>${d.payload && 'proposed_price' in d.payload ? '<label class="f">Proposed new price (USER INPUT)</label><input type="number" min="0" step="1" data-role="price">' : ''}${d.payload && 'acv' in d.payload ? '<label class="f">ACV / offer (USER INPUT)</label><input type="number" min="0" step="1" data-role="acv">' : ''}<div class="row mt"><button class="btn" data-act="save" type="button">Save edit</button></div></div>
      <div class="row mt"><input type="text" data-role="approver" placeholder="Approving manager's name" aria-label="Approving manager's name" maxlength="80" class="approver">
      <button class="btn primary" data-act="approve" type="button">Approve</button><button class="btn" data-act="edit" type="button">Edit</button><button class="btn danger" data-act="reject" type="button">Reject</button></div>` : ''}
  </div>`;
}

async function inbox() {
  const p = $('#p-inbox');
  const all = (await api(`/api/wl/t/${S.tid}/approvals`, { tid: S.tid })).drafts;
  const pend = all.filter(d => d.status === 'pending'), done = all.filter(d => d.status !== 'pending').slice(0, 40);
  p.innerHTML = `<h2>Approval inbox</h2><p class="sub">Every bot action lands here as a draft. Approving records who approved it; in safe mode nothing is sent, changed or submitted.</p>
    ${pend.length ? pend.map(draftCard).join('') : '<div class="note">No drafts waiting. Run a bot worker to create some.</div>'}
    ${done.length ? '<h2 class="mt2">Decided</h2>' + done.map(draftCard).join('') : ''}`;
  $$('[data-testid=draft]', p).forEach(el => {
    const id = el.dataset.id, by = () => ($('[data-role=approver]', el) || {}).value || '';
    el.addEventListener('click', async e => {
      const act = e.target.dataset && e.target.dataset.act; if (!act) return;
      try {
        if (act === 'edit') { $('.editbox', el).classList.toggle('hide'); return; }
        if (act === 'save') {
          const edits = { body: $('textarea', el).value }; const pr = $('[data-role=price]', el), acv = $('[data-role=acv]', el);
          if (pr && pr.value !== '') edits.payload = { proposed_price: Number(pr.value) }; if (acv && acv.value !== '') edits.payload = { acv: Number(acv.value) };
          await api(`/api/wl/t/${S.tid}/approvals/${id}/edit`, { tid: S.tid, method: 'POST', body: { edits } }); toast('Edit saved. Still waiting for approval.'); return refresh();
        }
        if (!by().trim()) { toast("Type the approving manager's name first.", false); $('[data-role=approver]', el).focus(); return; }
        await api(`/api/wl/t/${S.tid}/approvals/${id}/${act}`, { tid: S.tid, method: 'POST', body: { approver: by() } });
        toast(act === 'approve' ? 'Approved. Safe mode: recorded, not executed.' : 'Rejected.'); refresh();
      } catch (err) { toast(err.message, false); }
    });
  });
}

const FORMS = {
  leads: [['customer_name', 'Customer name'], ['contact', 'Email or phone'], ['vehicle_interest', 'Stock # or VIN (optional)'], ['last_note', 'Last note from the CRM (optional)']],
  dealer_trades: [['partner_dealer', 'Partner dealer'], ['vehicle', 'Vehicle (stock # / VIN / description)'], ['notes', 'Notes (optional)']],
  pricing: [['stock_number', 'Stock # or VIN (optional: blank = 5 oldest units)']],
  appraisal: [['vin', 'VIN (17 characters)'], ['mileage', 'Mileage', 'number'], ['source', 'Source (trade-in, auction, ...)'], ['condition', 'Condition notes']],
  paperwork: [['customer_name', 'Customer name'], ['deal_number', 'Deal # (optional)'], ['to', 'Send to (email)'], ['documents', 'Documents (comma-separated)']],
};
function workers() {
  const p = $('#p-workers'), cats = S.dash.categories, auto = S.dash.settings.automation, canRun = S.role === 'admin' || S.role === 'demo';
  p.innerHTML = `<h2>Bot workers</h2><p class="sub">Dry-run adapter only: workers read this store's own data and write drafts. They never log in to VinSolutions, vAuto or a DMS.</p>
    <div class="two"><div class="card"><h3>Run a worker now</h3>
      <label class="f" for="wcat">Job type</label><select id="wcat">${Object.entries(cats).map(([k, c]) => `<option value="${esc(k)}"${k === S.cat ? ' selected' : ''}>${esc(c.name)} (${esc(c.system)})</option>`).join('')}</select>
      <div id="wform"></div><div class="row mt"><button class="btn primary" id="wrun" type="button"${canRun ? '' : ' disabled'}>Create draft(s)</button></div><div id="wmsg"></div></div>
    <div class="card"><h3>Automation</h3><p class="sub">Off by default. When on, the category may queue its own dry-run jobs (at most once a day). Output is still drafts that wait for approval.</p>
      ${Object.entries(cats).map(([k, c]) => `<div class="toggle"><div><b>${esc(c.name)}</b><div class="src">${esc(c.what)} · ${esc(c.system)}</div></div><label class="sw"><input type="checkbox" data-cat="${esc(k)}"${auto[k] ? ' checked' : ''}${S.role === 'admin' ? '' : ' disabled'} aria-label="${esc(c.name)} automation"><span></span></label></div>`).join('')}
    </div></div>
    <h2 class="mt2">Recent jobs</h2><div class="tablewrap"><table><thead><tr><th>Time</th><th>Job</th><th>Status</th><th>Trigger</th><th>Message</th></tr></thead><tbody id="jobsBody"></tbody></table></div>`;
  const form = () => { S.cat = $('#wcat').value; $('#wform').innerHTML = FORMS[S.cat].map(([k, l, t]) => `<label class="f">${esc(l)}</label><input type="${t || 'text'}" data-k="${k}" maxlength="400">`).join(''); };
  $('#wcat').addEventListener('change', form); form();
  $('#wrun').addEventListener('click', async () => {
    const input = {}; $$('#wform input').forEach(i => { if (i.value.trim() !== '') input[i.dataset.k] = i.type === 'number' ? Number(i.value) : i.dataset.k === 'documents' ? i.value.split(',').map(s => s.trim()).filter(Boolean) : i.value.trim(); });
    try { const r = await api(`/api/wl/t/${S.tid}/jobs`, { tid: S.tid, method: 'POST', body: { category: S.cat, input } });
      const j = r.job; $('#wmsg').innerHTML = j.status === 'drafts_ready' ? `<div class="okmsg">${j.drafts.length} draft(s) added to the approval inbox.</div>` : `<div class="err">${esc(j.message || j.status)}</div>`; await load(); paintTabs(); $$('#tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.k === 'workers')); jobsTable();
    } catch (e) { $('#wmsg').innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  });
  $$('[data-cat]', p).forEach(i => i.addEventListener('change', async () => {
    try { await api(`/api/wl/t/${S.tid}/automation`, { tid: S.tid, method: 'POST', body: { automation: { [i.dataset.cat]: i.checked } } }); toast(`${cats[i.dataset.cat].name} automation ${i.checked ? 'ON (drafts only)' : 'OFF'}`); }
    catch (e) { i.checked = !i.checked; toast(e.message, false); }
  }));
  jobsTable();
}
async function jobsTable() {
  const js = (await api(`/api/wl/t/${S.tid}/jobs`, { tid: S.tid })).jobs.slice(0, 30);
  $('#jobsBody').innerHTML = js.map(j => `<tr><td>${fmtTime(j.created_at)}</td><td>${esc(j.agent)}</td><td><span class="st ${esc(j.status)}">${esc(j.status.replace('_', ' '))}</span></td><td>${esc(j.trigger)}</td><td>${esc(j.message || (j.drafts ? j.drafts.length + ' draft(s)' : ''))}</td></tr>`).join('') || '<tr><td colspan="5">No jobs yet.</td></tr>';
}

function log() {
  const a = S.dash.actions;
  $('#p-log').innerHTML = `<h2>Action log</h2><p class="sub">Everything the bot did or proposed for this store and who approved it. ${tag('MEASURED')} Source: this store's action log. Newest first.</p>
    <div class="tablewrap"><table data-testid="action-log"><thead><tr><th>Time</th><th>Agent</th><th>Action</th><th>Status</th><th>By</th><th>Approved by</th></tr></thead>
    <tbody>${a.map(x => `<tr><td>${fmtTime(x.at)}</td><td>${esc(x.agent)}</td><td>${esc((x.action || '').replace(/_/g, ' '))}${x.title ? '<div class="src">' + esc(x.title) + '</div>' : ''}${x.reason ? '<div class="src">' + esc(x.reason) + '</div>' : ''}</td><td><span class="st ${esc(x.status)}">${esc(String(x.status).replace(/_/g, ' '))}</span></td><td>${esc(x.actor)}</td><td>${esc(x.approved_by || x.rejected_by || '—')}</td></tr>`).join('') || '<tr><td colspan="6">Nothing yet.</td></tr>'}</tbody></table></div>`;
}

async function inventory() {
  const p = $('#p-inventory'), demo = S.role !== 'admin';
  p.innerHTML = `<h2>Inventory</h2><p class="sub">${demo ? 'DEMO DATA: the fictional Example Motors store. Try the import with the DEMO sample file; nothing is saved here.' : 'Your imported inventory, stored for this store only. Re-import any time.'}</p>
    ${demo ? `<div class="note">Want the step-by-step version? <a href="/signup/?demo=${esc(S.tid)}#step-inventory">Open the DEMO onboarding walkthrough</a>.</div>` : ''}<div id="invBox"></div>
    <div id="invTable"></div>`;
  let cur = null; try { cur = (await api(`/api/wl/t/${S.tid}/inventory`, { tid: S.tid })).import; } catch (_) {}
  const table = s => {
    if (!s || !s.units || !s.units.length) { $('#invTable').innerHTML = ''; return; }
    $('#invTable').innerHTML = `<h2 class="mt2">Imported vehicles ${tag(s.label)}</h2><div class="src">Showing ${s.units.length} of ${s.counts.imported}. Prices exactly as in your file. Never changed by Dealer Bot.</div>
      <div class="tablewrap mt"><table data-testid="inv-units"><thead><tr><th>VIN</th><th>Stock #</th><th>Year</th><th>Make</th><th>Model</th><th>Trim</th><th>Price</th><th>Miles</th><th>Status</th></tr></thead><tbody>
      ${s.units.map(u => `<tr><td class="mono">${esc(u.vin)}</td><td>${esc(u.stock_number || '—')}</td><td>${u.year}</td><td>${esc(u.make)}</td><td>${esc(u.model)}</td><td>${esc(u.trim || '—')}</td><td>${u.price === null ? 'not listed' : '$' + Number(u.price).toLocaleString('en-US')}</td><td>${u.miles === null ? '—' : Number(u.miles).toLocaleString('en-US')}</td><td>${esc(u.status || '—')}</td></tr>`).join('')}</tbody></table></div>`;
  };
  inventoryUI($('#invBox'), { tid: S.tid, demo, toast, current: cur, onImported: async () => { const r = await api(`/api/wl/t/${S.tid}/inventory`, { tid: S.tid }); table(r.import); S.dash = await api(`/api/wl/t/${S.tid}/dashboard`, { tid: S.tid }); } });
  table(cur);
}

function connect() {
  const p = $('#p-connect'), tools = S.me.connections ? S.me.connections.tools : null;
  if (!tools) { p.innerHTML = `<h2>Connect tools</h2><div class="grid">${S.dash.connections.map(c => `<div class="card"><div class="row">${light(c.status)}<b>${esc(c.name)}</b></div><div class="l mt">${esc(c.status_text)}</div></div>`).join('')}</div><div class="note">The DEMO store cannot store credentials. Create your own store to connect tools.</div><a class="btn primary mt" href="/signup/">Create your store</a>`; return; }
  p.innerHTML = `<h2>Connect tools</h2><p class="sub">Status lights are real: they only turn green after the Dealer Bot team verifies access with your store. Saving or testing never logs in.</p>
    <div class="grid">${tools.map(t => `<div class="card" data-testid="conn-${esc(t.id)}"><div class="row">${light(t.status)}<b>${esc(t.name)}</b><span class="grow"></span><span class="st">${esc(t.status_text)}</span></div>
      <div class="src">${esc(t.kind)} · used for ${esc(t.used_for.join(', '))}</div>${t.saved_at ? `<div class="src">Saved ${fmtTime(t.saved_at)} · fields: ${esc(t.saved_fields.join(', '))}${t.provider ? ' · ' + esc(t.provider_other || t.provider) : ''}</div>` : ''}
      ${t.last_test ? `<div class="src">Last check (${esc(t.last_test.kind)}): ${esc(t.last_test.message)}</div>` : ''}${t.twofa && t.twofa.method ? `<div class="src">Sign-in codes: ${esc(t.twofa.method_title)}${t.twofa.key_saved ? ' · authenticator key saved (hidden)' : ''}</div>` : '<div class="src">Sign-in codes: not chosen yet</div>'}<div class="src">${esc(t.partner_claim)}</div></div>`).join('')}</div>
    <h2 class="mt2">Sign-in codes (2FA)</h2><p class="sub">Choose, per tool, how sign-in codes are handled. Saved for this store only. Dealer Bot never bypasses or turns off two-step verification.</p>
    ${tools.map(t => twofaSection(t, { compact: true })).join('')}
    <div class="note">${S.me.connections.authorization ? `Authorization signed by ${esc(S.me.connections.authorization.signer_name)} (${esc(S.me.connections.authorization.signer_title)}) on ${fmtTime(S.me.connections.authorization.signed_at)}.` : 'Authorization not signed yet.'}</div>
    <a class="btn primary" href="/signup/?tid=${esc(S.tid)}#step-vinsolutions">Change connections</a>`;
  tools.forEach(t => wireTwofa(t, { tid: S.tid, toast, onChange: async () => { await load(); connect(); } }));
}

function brand() {
  const b = S.dash.store, p = $('#p-brand');
  p.innerHTML = `<h2>Branding</h2><p class="sub">${esc(b.theme_note)}</p>
    <div class="two"><div class="card"><label class="f">Display name</label><input type="text" id="bName" maxlength="120" value="${esc(b.display_name)}">
      <label class="f">Location</label><input type="text" id="bLoc" maxlength="80" value="${esc(b.location)}">
      <label class="f">Tagline</label><input type="text" id="bTag" maxlength="120" value="${esc(b.tagline)}">
      <div class="row mt"><label class="f">Base</label><input type="color" id="bPri" value="${esc(b.primary)}"><label class="f">Accent</label><input type="color" id="bAcc" value="${esc(b.accent)}"></div>
      <label class="f">Logo (PNG, JPEG or WebP, up to 300 KB)</label><input type="file" id="bLogo" accept="image/png,image/jpeg,image/webp">
      <div class="row mt"><button class="btn primary" id="bSave" type="button">Save branding</button></div><div id="bAuto"></div></div>
    <div class="card"><h3>Addresses</h3><div class="src">Path: ${esc(location.origin + b.path)}</div><div class="src">Subdomain: ${esc(b.subdomain || 'ready when a Dealer Bot domain is set (DEALERBOT_DOMAIN)')}</div><div class="src">Custom domains: ${esc((b.domains || []).join(', ') || 'none yet')}</div>
    ${b.site_colors ? `<h3 class="mt2">${b.site_colors.auto_detected === false ? 'Colors chosen by a manager' : "Colors from the store's own website"} ${b.site_colors.auto_detected ? '<span class="autobadge">Auto-detected</span>' : ''}${b.site_colors.active === false ? ' <span class="autobadge fb">Replaced by a preset / manual accent</span>' : ''}</h3><div class="src">Read from ${esc(b.site_colors.page)} at ${fmtTime(b.site_colors.fetched_at)}. ${esc(b.site_colors.note)}${b.site_colors.accepted_by ? ' Accepted by ' + esc(b.site_colors.accepted_by) + ' · ' + fmtTime(b.site_colors.accepted_at) + '.' : ''}</div><table class="mt"><tbody>${b.site_colors.colors.map(c => `<tr><td><span class="swatch" data-hex="${esc(c.hex)}"></span> ${esc(c.hex)}</td><td>${esc(c.role)}<div class="src">${esc(c.source)}</div></td></tr>`).join('')}</tbody></table>` : ''}</div></div>`;
  $$('.swatch', p).forEach(s => s.style.background = s.dataset.hex);
  colorsUI($('#bAuto'), { tid: S.tid, demo: false, website: (S.dash.website || {}).website_url || '', storeName: b.display_name, toast,
    onPreview: v => { applyTheme({ ...b, ...v }); $('#bAcc').value = v.accent; },
    onAccepted: async br => { paintBrand(br); await refresh(); toast('Colors accepted.'); } });
  $('#bSave').addEventListener('click', async () => {
    try {
      const f = $('#bLogo').files[0];
      if (f) { if (f.size > 300 * 1024) throw new Error('Logo is larger than 300 KB'); await api(`/api/wl/t/${S.tid}/logo`, { tid: S.tid, method: 'POST', raw: await f.arrayBuffer(), ctype: f.type }); }
      const r = await api(`/api/wl/t/${S.tid}/brand`, { tid: S.tid, method: 'POST', body: { display_name: $('#bName').value, location: $('#bLoc').value, tagline: $('#bTag').value, primary: $('#bPri').value, accent: $('#bAcc').value } });
      paintBrand(r.brand); toast('Branding saved.'); refresh();
    } catch (e) { toast(e.message, false); }
  });
}

function billing() {
  const b = S.dash.billing;
  $('#p-billing').innerHTML = `<h2>Billing</h2><div class="note ${b.message ? 'warn' : ''}" data-testid="billing-status">${esc(b.message || ('Billing configured (' + b.mode + ' mode).'))}</div>
    <div class="card"><b>${esc(b.plan.name)}</b><div class="mt">${tag(b.plan.price_tag)} ${esc(b.plan.price_label)}</div><div class="src">Includes: ${esc(b.plan.includes.join(' · '))}</div><div class="src">Subscription: ${esc(b.subscription.status)}</div></div>`;
}

async function usage() {
  const u = await api(`/api/wl/t/${S.tid}/usage`, { tid: S.tid });
  $('#p-usage').innerHTML = `<h2>Usage</h2><p class="sub">${tag(u.label)} ${esc(u.source)}. ${esc(u.note)}</p>
    <div class="grid"><div class="card"><div class="l">Page views</div><div class="v">${u.page_views}</div>${tag('MEASURED')}<div class="src">since ${fmtTime(u.first_at)}</div></div><div class="card"><div class="l">API calls</div><div class="v">${u.api_calls}</div>${tag('MEASURED')}<div class="src">since ${fmtTime(u.first_at)}</div></div></div>
    <div class="tablewrap mt2"><table><thead><tr><th>Time</th><th>Kind</th><th>Request</th><th>Status</th><th>Auth</th></tr></thead><tbody>${u.recent.map(r => `<tr><td>${fmtTime(r.at)}</td><td>${esc(r.kind)}</td><td class="mono">${esc(r.method)} ${esc(r.path)}</td><td>${esc(r.status)}</td><td>${esc(r.auth)}</td></tr>`).join('')}</tbody></table></div>`;
}

$('#tokGo').addEventListener('click', async () => {
  try { const r = await api('/api/wl/login', { method: 'POST', body: { email: $('#liEmail').value, password: $('#liPw').value } });
    if (r.tid !== S.tid) { creds.setToken(r.tid, r.store_token); location.href = r.page; return; }
    creds.setToken(S.tid, r.store_token); location.reload();
  } catch (e) { $('#tokErr').textContent = e.message; }
});
$('#signOut').addEventListener('click', async () => {
  try { if (creds.token(S.tid)) await api('/api/wl/logout', { tid: S.tid, method: 'POST', body: {} }); } catch (_) {}
  creds.setToken(S.tid, null); creds.setKey(S.tid, null); location.href = location.pathname;
});
window.__wl = S;
boot();
