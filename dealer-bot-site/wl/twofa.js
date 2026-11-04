// "Sign-in codes (2FA)" section, shared by the onboarding tool steps (/signup/) and the store's Connect tools page.
// The authenticator setup key is write-only: it is sent once over HTTPS, encrypted server-side with this store's own key and
// never returned. "Test code" returns only the current 6-digit code and the seconds left.
import { $, $$, esc, fmtTime, api } from '/wl/common.js?v=2';

const PFX = id => 'tf-' + id;
export function twofaSection(t, { compact = false } = {}) {
  const s = t.twofa || {}, opts = t.twofa_options || [], p = PFX(t.id), cur = s.method || '';
  const radio = o => {
    const dis = !o.available, on = cur === o.id;
    return `<label class="tf-opt${on ? ' on' : ''}${dis ? ' dis' : ''}" data-testid="tf-opt-${esc(o.id)}">
      <input type="radio" name="${p}-m" value="${esc(o.id)}"${on ? ' checked' : ''}${dis ? ' disabled' : ''}>
      <span class="tf-dot" aria-hidden="true"></span>
      <span class="tf-body"><span class="tf-title">${esc(o.title)}${o.badge ? ` <span class="tf-badge${o.id === 'trusted_device' ? ' rec' : ''}">${esc(o.badge)}</span>` : ''}${o.status ? ` <span class="chip off tf-status">${esc(o.status)}</span>` : ''}</span>
      <span class="tf-desc">${esc(o.body)}</span>${o.note ? `<span class="tf-note">${esc(o.note)}</span>` : ''}</span></label>`;
  };
  const sum = s.method ? `<span class="chip green" data-testid="tf-chip-${esc(t.id)}"><span class="light green"></span>${esc(s.method_title)}</span>` : `<span class="chip off" data-testid="tf-chip-${esc(t.id)}"><span class="light off"></span>Not chosen yet</span>`;
  return `<section class="tf${compact ? ' compact' : ''}" id="${p}" data-testid="twofa-${esc(t.id)}">
    <div class="row"><h3 class="tf-h">${compact ? esc(t.name) + ' · ' : ''}Sign-in codes (2FA)</h3><span class="grow"></span>${sum}</div>
    <p class="sub tf-sub">If ${esc(t.name)} asks for a code when signing in, pick how your store wants to handle it. ${esc(t.twofa_never || s.never || '')}</p>
    <div class="tf-opts" role="radiogroup" aria-label="Sign-in codes for ${esc(t.name)}">${opts.map(radio).join('')}</div>
    <div class="tf-more" data-for="trusted_device">
      <label class="f" for="${p}-who">Who gets the code (optional)</label><input type="text" id="${p}-who" maxlength="80" placeholder="e.g. Pat Lee, BDC Manager" value="${esc(s.code_contact || '')}">
    </div>
    <div class="tf-more" data-for="bot_totp">
      <label class="f" for="${p}-key">Authenticator setup key (TOTP secret)</label>
      <input type="password" id="${p}-key" class="mono" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="160" data-testid="tf-key-${esc(t.id)}"
        placeholder="${s.key_saved ? 'saved (hidden) – paste to replace' : 'e.g. JBSW Y3DP EHPK 3PXP'}">
      <div class="src">${s.key_saved ? `Key saved ${fmtTime(s.key_saved_at)}. ` : ''}Encrypted with your store's own key, for ${esc(t.name)} only. Never shown again, never logged. Not used for any sign-in yet.</div>
      <div class="row mt"><button class="btn" type="button" id="${p}-test"${s.key_saved ? '' : ' disabled'} data-testid="tf-test-${esc(t.id)}">Test code</button>${s.key_saved ? `<button class="btn danger" type="button" id="${p}-rm">Remove key</button>` : ''}</div>
      <div class="tf-code hide" id="${p}-code" data-testid="tf-code-${esc(t.id)}" aria-live="polite"></div>
    </div>
    <div class="row mt"><button class="btn primary" type="button" id="${p}-save" data-testid="tf-save-${esc(t.id)}">Save sign-in code option</button>${s.updated_at ? `<span class="src">Saved ${fmtTime(s.updated_at)}${s.updated_by ? ' by ' + esc(s.updated_by) : ''}</span>` : ''}</div>
    <div id="${p}-msg"></div>
  </section>`;
}

let timers = {};
export function wireTwofa(t, { tid, onChange, toast }) {
  const p = PFX(t.id), root = $('#' + p); if (!root) return;
  const call = (path, body) => api(`/api/wl/t/${tid}/connections/${t.id}/twofa${path}`, { tid, method: 'POST', body: body || {} });
  const msg = (h) => { $('#' + p + '-msg').innerHTML = h; };
  const sync = () => {
    const v = (root.querySelector('input[type=radio]:checked') || {}).value;
    $$('.tf-opt', root).forEach(l => l.classList.toggle('on', l.querySelector('input').checked));
    $$('.tf-more', root).forEach(d => d.classList.toggle('open', d.dataset.for === v));
  };
  $$('input[type=radio]', root).forEach(r => r.addEventListener('change', sync)); sync();
  $('#' + p + '-save').addEventListener('click', async () => {
    const m = (root.querySelector('input[type=radio]:checked') || {}).value;
    if (!m) return msg('<div class="err">Pick one of the options first.</div>');
    const body = { method: m }, key = $('#' + p + '-key'), who = $('#' + p + '-who');
    if (m === 'bot_totp' && key.value) body.totp_secret = key.value;
    if (m === 'trusted_device' && who.value) body.code_contact = who.value;
    try { await call('', body); key.value = ''; toast && toast(m === 'bot_totp' ? 'Saved. Setup key encrypted for this tool only.' : 'Sign-in code option saved.'); onChange && onChange(); }
    catch (e) { key.value = ''; msg(`<div class="err">${esc(e.message)}</div>`); }
  });
  const tb = $('#' + p + '-test');
  if (tb) tb.addEventListener('click', async () => {
    tb.disabled = true;
    try {
      const r = (await call('/test')).test, box = $('#' + p + '-code'), until = Date.now() + r.seconds_left * 1000;
      clearInterval(timers[p]);
      const paint = () => {
        const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
        if (!left) { clearInterval(timers[p]); box.classList.add('hide'); box.innerHTML = ''; tb.disabled = false; return; }
        box.innerHTML = `<div class="tf-digits" data-testid="tf-digits">${esc(r.code.slice(0, 3))}<i></i>${esc(r.code.slice(3))}</div>
          <div class="tf-left"><div class="tf-ring"></div><span data-testid="tf-left">${left}s left</span></div>
          <div class="src tf-cmp">${esc(r.note)}</div>`;
        box.querySelector('.tf-ring').style.setProperty('--p', (left / r.period * 100).toFixed(1));
      };
      box.classList.remove('hide'); paint(); timers[p] = setInterval(paint, 500);
    } catch (e) { tb.disabled = false; msg(`<div class="err">${esc(e.message)}</div>`); }
  });
  const rm = $('#' + p + '-rm');
  if (rm) rm.addEventListener('click', async () => { if (!confirm(`Remove the saved authenticator key for ${t.name}?`)) return; await call('/remove_key'); toast && toast('Authenticator key removed.'); onChange && onChange(); });
}
