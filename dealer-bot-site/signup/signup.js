// Self-serve dealer onboarding. Every step is saved server-side for this store only (resume later from any browser by signing in).
import { $, $$, esc, fmtTime, creds, api, applyTheme, setLogo, car3d } from '/wl/common.js?v=2';
import { twofaSection, wireTwofa } from '/wl/twofa.js?v=2';
import { colorsUI } from '/wl/colors.js?v=1';
import { inventoryUI } from '/wl/inventory.js?v=1';

const STEPS = [['signup', 'Sign up'], ['brand', 'Brand'], ['inventory', 'Inventory'], ['vinsolutions', 'VinSolutions'], ['vauto', 'vAuto'], ['dms', 'DMS'], ['authorize', 'Authorize'], ['finish', 'Go live']];
const CHIP = { not_connected: ['off', 'Not connected'], saved_verifying: ['amber', 'Saved – verifying'], connected: ['green', 'Connected'], needs_attention: ['red', 'Needs attention'] };
const DEMO_TID = 'example-motors', DEMO_STEPS = new Set(['brand', 'inventory']);
const S = { demo: false, tid: null, me: null, step: 'signup', presets: [], presetNote: '', roles: [], catalog: [], logoFile: null, draft: { name: '', loc: '', primary: '#c7c9ce', accent: '#4f8cff', preset: 'neutral' } };
const toast = (msg, ok = true) => { const t = $('#toast'); t.textContent = msg; t.className = 'toast on ' + (ok ? 'ok' : 'bad'); clearTimeout(toast._t); toast._t = setTimeout(() => t.className = 'toast', 4800); };
const tapi = (p, o = {}) => api(`/api/wl/t/${S.tid}/${p}`, { tid: S.tid, ...o });

async function boot() {
  car3d($('#hero'), $('#stage3d'), $('#car3d'));
  const [pr, ro, cat] = await Promise.all([api('/api/wl/presets'), api('/api/wl/roles'), api('/api/wl/connect-catalog')]);
  S.presets = pr.presets; S.presetNote = pr.note; S.roles = ro.roles; S.catalog = cat.tools; S.authText = cat.authorization_text;
  if (new URLSearchParams(location.search).get('demo') === DEMO_TID) {      // read-only DEMO walkthrough of the new steps; nothing is saved
    S.demo = true; S.tid = DEMO_TID; await loadMe();
    addEventListener('hashchange', () => { const h = (location.hash.match(/^#step-([a-z]+)/) || [])[1]; if (DEMO_STEPS.has(h) && h !== S.step) show(h); });
    const w = (location.hash.match(/^#step-([a-z]+)/) || [])[1]; return show(DEMO_STEPS.has(w) ? w : 'brand');
  }
  const q = new URLSearchParams(location.search).get('tid'), want = (location.hash.match(/^#step-([a-z]+)/) || [])[1];
  const tid = /^[a-z0-9][a-z0-9-]{2,47}$/.test(q || '') ? q : creds.last();
  if (tid && creds.token(tid)) {
    S.tid = tid;
    try { await loadMe(); return show(want && STEPS.some(s => s[0] === want) ? want : (S.me.onboarding.step === 'done' ? 'finish' : S.me.onboarding.step)); }
    catch (e) { creds.setToken(tid, null); S.tid = null; }
  }
  show(q ? 'signin' : 'signup');
}

async function loadMe() {
  S.me = await tapi('me'); const b = S.me.brand;
  S.draft = { name: b.display_name, loc: b.location, primary: b.primary, accent: b.accent, preset: b.preset, tagline: b.tagline, logo_url: b.logo_url,
    accent_hover: b.accent_hover || null, accent_text: b.accent_text || null, nav: b.nav || null };
  paintPreview();
}

async function saveStep(step, done) { if (S.tid && !S.demo) try { await tapi('onboarding', { method: 'POST', body: { step, done: done ? [done] : [] } }); } catch (_) {} }

function paintProgress() {
  const i = Math.max(0, STEPS.findIndex(s => s[0] === S.step)), doneSet = new Set((S.me && S.me.onboarding && S.me.onboarding.done) || []);
  $('#bar').style.width = (S.me && S.me.bot_mode === 'draft_approval' ? 100 : Math.round(i / (STEPS.length - 1) * 100)) + '%';
  $('#stepper').innerHTML = STEPS.map(([k, l], j) => `<li class="${k === S.step ? 'cur' : ''} ${doneSet.has(k) ? 'done' : ''}"><button type="button" data-s="${k}"${S.tid && k !== 'signup' && (!S.demo || DEMO_STEPS.has(k)) ? '' : ' disabled'}>${j + 1}. ${esc(l)}</button></li>`).join('');
  $$('#stepper button').forEach(b => b.addEventListener('click', () => show(b.dataset.s)));
}

function paintPreview() {
  const d = S.draft; applyTheme(d);
  const top = $('.pv-top'); if (top) top.style.background = d.nav ? d.nav : '';
  const btn = $('#pvBtn'); if (btn) { btn.style.background = d.accent; btn.style.color = d.accent_text || ''; }
  const hov = $('#pvHov'); if (hov) { hov.style.background = d.accent_hover || d.accent; hov.style.color = d.accent_text || ''; }
  $('#pvName').textContent = d.name || 'Your dealership'; $('#pvH').textContent = d.name || 'Your dealership'; $('#pvLoc').textContent = d.loc || '';
  const lg = $('#pvLogo');
  if (S.logoFile) { lg.textContent = ''; lg.classList.add('has'); const im = document.createElement('img'); im.alt = 'Logo preview'; im.src = URL.createObjectURL(S.logoFile); lg.appendChild(im); }
  else setLogo(lg, d.logo_url ? { logo_url: d.logo_url, display_name: d.name } : null);
  const tools = S.me && S.me.connections ? S.me.connections.tools : S.catalog.map(t => ({ ...t, status: 'not_connected' }));
  $('#pvConns').innerHTML = tools.map(t => `<div><span class="light ${CHIP[t.status][0] === 'off' ? 'off' : CHIP[t.status][0]}"></span>${esc(t.name)}<span class="grow"></span><span class="src">${esc(CHIP[t.status][1])}</span></div>`).join('');
}

function show(step) {
  S.step = step === 'signin' ? 'signup' : step; paintProgress();
  const c = $('#stepCard'); c.classList.remove('enter'); void c.offsetWidth; c.classList.add('enter');
  if (S.demo && !DEMO_STEPS.has(step) && step !== 'demo_end') step = 'demo_end';
  const c0 = $('#stepCard'); ({ signin, signup, brand, inventory: inventoryStep, vinsolutions: tool, vauto: tool, dms: tool, authorize, finish, demo_end: demoEnd })[step](step);
  if (S.demo) { c0.insertAdjacentHTML('afterbegin', '<div class="demo-banner" data-testid="demo-banner"><b>DEMO walkthrough</b> on the fictional Example Motors store (DEMO DATA). Nothing you do here is saved. <a href="/signup/">Create your own store</a></div>'); history.replaceState(null, '', `/signup/?demo=${DEMO_TID}#step-${step}`); }
  else if (step !== 'signup' && step !== 'signin') history.replaceState(null, '', `/signup/?tid=${S.tid}#step-${step}`);
  window.scrollTo({ top: Math.min(window.scrollY, $('.onb-main').offsetTop - 70), behavior: 'smooth' });
}

const field = (id, label, type = 'text', extra = '') => `<label class="f" for="${id}">${esc(label)}</label><input type="${type}" id="${id}" ${extra}>`;
const navrow = (back, nextLabel, nextId = 'next') => `<div class="navrow">${back ? `<button class="btn" type="button" id="back">Back</button>` : '<span></span>'}<div class="row"><button class="btn" type="button" id="later">Save &amp; finish later</button><button class="btn primary" type="button" id="${nextId}">${esc(nextLabel)}</button></div></div>`;
function wireNav(backTo) {
  if ($('#back')) $('#back').addEventListener('click', () => show(backTo));
  if ($('#later')) $('#later').addEventListener('click', async () => { await saveStep(S.step); toast('Saved. Sign in any time from /signup/ to pick up where you left off.'); });
}

function signin() {
  $('#stepCard').innerHTML = `<h2>Sign in to resume</h2><p class="sub">Use the GM email and password you set up your store with.</p>
    ${field('liEmail', 'Email', 'email', 'autocomplete="username"')}${field('liPw', 'Password', 'password', 'autocomplete="current-password"')}
    <div class="navrow"><button class="btn" id="toNew" type="button">Create a new store instead</button><button class="btn primary" id="liGo" type="button">Sign in</button></div><div class="err" id="liErr"></div>`;
  $('#toNew').addEventListener('click', () => show('signup'));
  $('#liGo').addEventListener('click', async () => {
    try { const r = await api('/api/wl/login', { method: 'POST', body: { email: $('#liEmail').value, password: $('#liPw').value } });
      creds.setToken(r.tid, r.store_token); S.tid = r.tid; await loadMe(); show(S.me.onboarding.step === 'done' ? 'finish' : S.me.onboarding.step);
    } catch (e) { $('#liErr').textContent = e.message; }
  });
}

function signup() {
  if (S.tid) return brand();
  $('#stepCard').innerHTML = `<h2>1 · Create your store</h2><p class="sub">This creates your dealership's own isolated workspace. Its data, logins and logs are kept separate from every other store.</p>
    ${field('suName', 'Dealership name', 'text', 'maxlength="120" autocomplete="organization" placeholder="e.g. Main Street Chevrolet"')}
    ${field('suAddr', 'Rooftop address', 'text', 'maxlength="200" autocomplete="street-address" placeholder="Street, city, state"')}
    <label class="f" for="suMake">Main make you sell (sets your theme preset)</label><select id="suMake">${S.presets.map(p => `<option value="${esc(p.id)}">${esc(p.label)}</option>`).join('')}</select>
    <div class="two">${'<div>' + field('suGm', 'GM name', 'text', 'maxlength="120" autocomplete="name"') + '</div><div>' + field('suEmail', 'GM email', 'email', 'autocomplete="email"') + '</div>'}</div>
    <div class="two"><div>${field('suPw', 'Password (10+ characters)', 'password', 'autocomplete="new-password" minlength="10"')}</div><div><label class="f" for="suRole">Your role</label><select id="suRole">${S.roles.map(r => `<option>${esc(r)}</option>`).join('')}</select></div></div>
    <div class="two"><div>${field('suWeb', 'Dealership website (optional)', 'url', 'placeholder="https://www.yourstore.com/"')}</div><div>${field('suFeed', 'Inventory feed URL (optional)', 'url', 'placeholder="https://…/inventory.xml"')}</div></div>
    <div class="note">Nothing is read from your website or feed until your store is verified. Text, email and calling all start OFF.</div>
    <div class="navrow"><button class="btn" id="toSignin" type="button">I already started</button><button class="btn primary" id="suGo" type="button">Create my store</button></div><div class="err" id="suErr"></div>`;
  const live = () => { S.draft.name = $('#suName').value; S.draft.loc = $('#suAddr').value; const p = S.presets.find(x => x.id === $('#suMake').value); Object.assign(S.draft, { primary: p.primary, accent: p.accent, preset: p.id }); paintPreview(); };
  ['suName', 'suAddr', 'suMake'].forEach(i => $('#' + i).addEventListener('input', live));
  $('#toSignin').addEventListener('click', () => show('signin'));
  $('#suGo').addEventListener('click', async () => {
    const body = { dealership_name: $('#suName').value, rooftop_address: $('#suAddr').value, preset: $('#suMake').value, gm_name: $('#suGm').value, gm_email: $('#suEmail').value, password: $('#suPw').value, role: $('#suRole').value };
    if ($('#suWeb').value.trim()) body.website_url = $('#suWeb').value.trim(); if ($('#suFeed').value.trim()) body.inventory_feed_url = $('#suFeed').value.trim();
    $('#suGo').disabled = true;
    try { const r = await api('/api/wl/signup', { method: 'POST', body }); creds.setToken(r.tid, r.store_token); S.tid = r.tid; await loadMe(); toast('Store created. Your workspace is private to your store.'); show('brand'); }
    catch (e) { $('#suErr').innerHTML = esc(e.message); $('#suGo').disabled = false; }
  });
}

function brand() {
  const d = S.draft;
  $('#stepCard').innerHTML = `<h2>2 · Brand your store page</h2><p class="sub">Your page shows your dealership's name and logo, with only a small "Powered by Dealer Bot" footer. ${esc(S.presetNote)}</p>
    <label class="f">Theme preset</label><div class="presets">${S.presets.map(p => `<button type="button" data-p="${esc(p.id)}" aria-pressed="${p.id === d.preset}"><span class="dot" data-c="${esc(p.accent)}"></span>${esc(p.label)}</button>`).join('')}</div>
    ${field('brName', 'Display name', 'text', `maxlength="120" value="${esc(d.name)}"`)}${field('brLoc', 'Location line', 'text', `maxlength="80" value="${esc(d.loc)}"`)}
    ${field('brTag', 'Tagline (optional)', 'text', `maxlength="120" value="${esc(d.tagline || '')}"`)}
    <div class="row mt"><label class="f" for="brPri">Base</label><input type="color" id="brPri" value="${esc(d.primary)}"><label class="f" for="brAcc">Accent (buttons, links)</label><input type="color" id="brAcc" value="${esc(d.accent)}"></div>
    <label class="f" for="brLogo">Your dealership logo (PNG, JPEG or WebP, up to 300 KB). Do not upload manufacturer logos.</label><input type="file" id="brLogo" accept="image/png,image/jpeg,image/webp">
    <div id="brAuto"></div>
    ${S.demo ? '<div class="navrow"><span></span><button class="btn primary" type="button" id="next">Continue to Inventory</button></div>' : navrow(false, 'Save brand & continue')}<div class="err" id="brErr"></div>`;
  $$('.dot').forEach(x => x.style.background = x.dataset.c);
  colorsUI($('#brAuto'), { tid: S.tid, demo: S.demo, website: S.me.website_url || (S.demo ? 'https://www.example.com/' : ''), storeName: d.name, toast,
    onPreview: v => { Object.assign(S.draft, v); $('#brAcc').value = v.accent; paintPreview(); },
    onAccepted: (b, v) => { Object.assign(S.draft, v); $('#brAcc').value = v.accent; paintPreview(); toast('Colors accepted for your store.'); } });
  const live = () => { Object.assign(S.draft, { name: $('#brName').value, loc: $('#brLoc').value, tagline: $('#brTag').value, primary: $('#brPri').value, accent: $('#brAcc').value }); paintPreview(); };
  ['brName', 'brLoc', 'brTag', 'brPri', 'brAcc'].forEach(i => $('#' + i).addEventListener('input', live));
  $$('.presets button').forEach(b => b.addEventListener('click', () => { const p = S.presets.find(x => x.id === b.dataset.p); S.draft.preset = p.id; Object.assign(S.draft, { accent_hover: null, accent_text: null, nav: null }); $('#brPri').value = p.primary; $('#brAcc').value = p.accent; $$('.presets button').forEach(x => x.setAttribute('aria-pressed', x === b)); live(); }));
  $('#brLogo').addEventListener('change', e => { const f = e.target.files[0]; if (f && f.size > 300 * 1024) { toast('Logo is larger than 300 KB', false); e.target.value = ''; return; } S.logoFile = f || null; paintPreview(); });
  wireNav();
  $('#next').addEventListener('click', async () => {
    if (S.demo) return show('inventory');
    try {
      if (S.logoFile) await tapi('logo', { method: 'POST', raw: await S.logoFile.arrayBuffer(), ctype: S.logoFile.type });
      await tapi('brand', { method: 'POST', body: { display_name: $('#brName').value, location: $('#brLoc').value, tagline: $('#brTag').value, preset: S.draft.preset, primary: $('#brPri').value, accent: $('#brAcc').value } });
      S.logoFile = null; await saveStep('inventory', 'brand'); await loadMe(); show('inventory');
    } catch (e) { $('#brErr').textContent = e.message; }
  });
}

function inventoryStep() {
  const n = STEPS.findIndex(s => s[0] === 'inventory') + 1;
  $('#stepCard').innerHTML = `<h2>${n} · Import your inventory</h2><p class="sub">Optional, and you can redo it any time from your store page. A read-only copy lets the bot work from your real units (labeled ACTUAL).</p>
    <div id="invBox"></div>${S.demo ? '<div class="navrow"><button class="btn" type="button" id="back">Back</button><button class="btn primary" type="button" id="next">Finish the DEMO walkthrough</button></div>' : navrow(true, 'Continue')}`;
  api(`/api/wl/t/${S.tid}/inventory`, { tid: S.tid }).catch(() => ({})).then(cur => inventoryUI($('#invBox'), { tid: S.tid, demo: S.demo, toast, current: cur && cur.import }));
  $('#back').addEventListener('click', () => show('brand'));
  if (!S.demo) wireNav('brand');
  $('#next').addEventListener('click', async () => { if (S.demo) return show('demo_end'); await saveStep('vinsolutions', 'inventory'); await loadMe(); show('vinsolutions'); });
}

function demoEnd() {
  $('#stepCard').innerHTML = `<h2>That's the DEMO walkthrough</h2><p class="sub">On your own store, accepted colors are saved to your page and the imported inventory is stored for your store only, as a read-only copy. Connecting VinSolutions, vAuto and your DMS, the authorization and go-live happen next.</p>
    <div class="row"><a class="btn primary" href="/signup/">Create your store</a><a class="btn" href="/s/${DEMO_TID}/">Open the DEMO store page</a><button class="btn" type="button" id="back">Back to Inventory</button></div>`;
  $('#back').addEventListener('click', () => show('inventory'));
}

const NEXT = { vinsolutions: 'vauto', vauto: 'dms', dms: 'authorize' }, PREV = { vinsolutions: 'inventory', vauto: 'vinsolutions', dms: 'vauto' };
function tool(id) {
  const t = S.me.connections.tools.find(x => x.id === id), n = STEPS.findIndex(s => s[0] === id) + 1, [cls, txt] = CHIP[t.status];
  $('#stepCard').innerHTML = `<div class="row"><h2>${n} · Connect ${esc(t.name)}</h2><span class="grow"></span><span class="chip ${cls}" data-testid="chip-${esc(id)}"><span class="light ${cls}"></span>${esc(txt)}</span></div>
    <p class="sub">${esc(t.kind)} · used for ${esc(t.used_for.join(', '))}. Who usually does it: ${esc(t.who)}</p>
    <h3>What access is needed</h3><p class="sub">${esc(t.access)}</p>
    <h3>Steps</h3><ol class="how">${t.steps.map(s => `<li>${esc(s)}</li>`).join('')}</ol>
    <h3 class="mt2">What Dealer Bot will do</h3><ul class="will">${t.bot_will.map(s => `<li>${esc(s)}</li>`).join('')}</ul>
    <details class="tips"><summary>Dedicated user, least privilege, two-factor sign-in</summary><ul class="will">${t.tips.map(s => `<li>${esc(s)}</li>`).join('')}</ul><p class="src">What Dealer Bot needs: ${esc(t.needs)}</p></details>
    ${t.providers ? `<label class="f" for="tProv">Your DMS</label><select id="tProv"><option value="">Choose…</option>${t.providers.map(p => `<option value="${esc(p.id)}"${p.id === t.provider ? ' selected' : ''}>${esc(p.name)}</option>`).join('')}</select><input type="text" id="tProvOther" class="mt hide" maxlength="60" placeholder="Name of your DMS" value="${esc(t.provider_other || '')}"><div class="src" id="tProvNote"></div>` : ''}
    <div class="two">${t.fields.map(f => `<div>${field('f_' + f.key, f.label, f.secret ? 'password' : 'text', `autocomplete="${f.secret ? 'new-password' : 'off'}" maxlength="300" ${t.saved_fields.includes(f.key) ? 'placeholder="saved (hidden) – type to replace"' : ''}`)}</div>`).join('')}</div>
    <div class="src">Stored encrypted with your store's own key. Never shown again, never logged. ${esc(t.partner_claim)}</div>
    <div class="row mt"><button class="btn primary" id="tSave" type="button">Save login (encrypted)</button><button class="btn" id="tTest" type="button"${t.status === 'not_connected' ? ' disabled' : ''}>Test connection</button>${t.status !== 'not_connected' ? '<button class="btn danger" id="tDel" type="button">Remove</button>' : ''}</div>
    <div id="tMsg">${t.last_test ? `<div class="note ${t.last_test.ok ? '' : 'warn'}">${esc(t.last_test.message)} <span class="src">(${fmtTime(t.last_test.at)})</span></div>` : ''}</div>
    ${twofaSection(t)}
    ${navrow(true, t.status === 'not_connected' ? 'Skip for now' : 'Continue')}`;
  const prov = $('#tProv');
  if (prov) { const upd = () => { $('#tProvOther').classList.toggle('hide', prov.value !== 'other'); $('#tProvNote').textContent = (t.provider_notes || {})[prov.value] || ''; }; prov.addEventListener('change', upd); upd(); }
  wireNav(PREV[id]);
  wireTwofa(t, { tid: S.tid, toast, onChange: async () => { await loadMe(); tool(id); } });
  $('#tSave').addEventListener('click', async () => {
    const fields = {}; t.fields.forEach(f => { const v = $('#f_' + f.key).value; if (v) fields[f.key] = v; });
    const body = { fields }; if (prov) { body.provider = prov.value; body.provider_other = $('#tProvOther').value; }
    try { await tapi(`connections/${id}`, { method: 'POST', body }); t.fields.forEach(f => $('#f_' + f.key).value = ''); await loadMe(); toast('Saved and encrypted. Status: Saved – verifying.'); tool(id); }
    catch (e) { $('#tMsg').innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  });
  $('#tTest').addEventListener('click', async () => {
    $('#tTest').disabled = true; $('#tMsg').innerHTML = '<div class="src">Running dry-run check…</div>';
    try { const r = await tapi(`connections/${id}/test`, { method: 'POST', body: {} }); await loadMe(); tool(id); toast(r.test.ok ? 'Dry-run check passed. Verification pending.' : 'Needs attention.', r.test.ok); }
    catch (e) { $('#tMsg').innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  });
  if ($('#tDel')) $('#tDel').addEventListener('click', async () => { if (!confirm(`Remove the saved ${t.name} login?`)) return; await tapi(`connections/${id}/remove`, { method: 'POST', body: {} }); await loadMe(); tool(id); toast('Removed.'); });
  $('#next').addEventListener('click', async () => { await saveStep(NEXT[id], id); await loadMe(); show(NEXT[id]); });
}

function authorize() {
  const a = S.me.connections.authorization, name = S.me.brand.display_name;
  $('#stepCard').innerHTML = `<h2>${STEPS.findIndex(s => s[0] === 'authorize') + 1} · Authorize Dealer Bot</h2><p class="sub">Required before the bot turns on. Signed for <b>${esc(name)}</b>.</p>
    ${a ? `<div class="note ok" data-testid="auth-signed">Signed by ${esc(a.signer_name)} (${esc(a.signer_title)}) on ${fmtTime(a.signed_at)}.</div>` : ''}
    <div class="authtext">${esc(S.authText)}</div>
    <div class="two">${'<div>' + field('auName', 'Your full name', 'text', 'maxlength="80" autocomplete="name"') + '</div><div>' + field('auTitle', 'Your title', 'text', 'maxlength="80" placeholder="General Manager"') + '</div>'}</div>
    ${field('auSig', 'Type your full name as your signature', 'text', 'maxlength="80"')}
    <label class="cb"><input type="checkbox" id="auA"> I am authorized to grant Dealer Bot access to the accounts connected for this dealership, on the dealership's behalf.</label>
    <label class="cb"><input type="checkbox" id="auB"> I understand Draft &amp; Approval mode: every action is a draft, and nothing is sent, changed, bought or submitted until a named manager approves it.</label>
    ${navrow(true, a ? 'Continue' : 'Sign & continue')}<div class="err" id="auErr"></div>`;
  wireNav('dms');
  $('#next').addEventListener('click', async () => {
    if (a && !$('#auName').value) { await saveStep('finish', 'authorize'); await loadMe(); return show('finish'); }
    try { await tapi('authorize', { method: 'POST', body: { signer_name: $('#auName').value, signer_title: $('#auTitle').value, signature: $('#auSig').value, accept_access: $('#auA').checked, accept_approval_mode: $('#auB').checked } });
      await saveStep('finish', 'authorize'); await loadMe(); toast('Authorization signed.'); show('finish'); }
    catch (e) { $('#auErr').textContent = e.message; }
  });
}

function finish() {
  const me = S.me, tools = me.connections.tools, on = me.bot_mode === 'draft_approval', a = me.connections.authorization;
  $('#stepCard').innerHTML = on ? `<p class="donebig">You're live.</p><p class="sub">The bot is ON in Draft &amp; Approval mode. It drafts work into your approval inbox; nothing is sent or executed until a manager approves. Automation toggles stay OFF until you turn them on.</p>
      <div class="row"><a class="btn primary" href="/s/${esc(S.tid)}/#inbox">Open approval inbox</a><a class="btn" href="/s/${esc(S.tid)}/">Open your store page</a></div>`
    : `<h2>${STEPS.length} · Turn the bot on</h2><p class="sub">Review, then turn the bot on in Draft &amp; Approval mode.</p>`;
  $('#stepCard').innerHTML += `<div class="tablewrap mt2"><table><tbody>
      ${tools.map(t => `<tr><td><span class="light ${CHIP[t.status][0]}"></span> ${esc(t.name)}</td><td>${esc(CHIP[t.status][1])}</td><td><button class="btn" type="button" data-go="${esc(t.id)}">Edit</button></td></tr>`).join('')}
      <tr><td>Authorization</td><td>${a ? 'Signed by ' + esc(a.signer_name) : 'Not signed'}</td><td><button class="btn" type="button" data-go="authorize">${a ? 'View' : 'Sign'}</button></td></tr>
      <tr><td>Outbound text / email / calling</td><td>OFF</td><td></td></tr>
      <tr><td>Automation (all categories)</td><td>OFF by default</td><td></td></tr>
      <tr><td>Billing</td><td>${esc(me.billing.message || me.billing.mode)}</td><td></td></tr></tbody></table></div>
    <h3 class="mt2">Add-ons</h3><div class="grid">${me.addons.map(x => `<div class="card addons"><b>${esc(x.name)}</b><div class="src">${esc(x.status_text)}. ${esc(x.note)}</div></div>`).join('')}</div>
    ${on ? '' : `<div class="navrow"><button class="btn" type="button" id="back">Back</button><button class="btn primary" type="button" id="goLive"${a ? '' : ' disabled'}>Turn on Draft &amp; Approval mode</button></div><div class="err" id="glErr">${a ? '' : 'Sign the authorization first.'}</div>`}`;
  $$('[data-go]').forEach(b => b.addEventListener('click', () => show(b.dataset.go)));
  if ($('#back')) $('#back').addEventListener('click', () => show('authorize'));
  if ($('#goLive')) $('#goLive').addEventListener('click', async () => {
    try { const r = await tapi('golive', { method: 'POST', body: {} }); await loadMe(); finish(); paintProgress();
      const nd = r.jobs.reduce((s, j) => s + ((j.drafts || []).length), 0); toast(nd ? `${nd} draft(s) are waiting in your approval inbox.` : 'Bot is on. Drafts appear in the approval inbox as data arrives.'); }
    catch (e) { $('#glErr').textContent = e.message; }
  });
}

$('#haveAcct').addEventListener('click', () => show('signin'));
window.__onb = S;
boot();
