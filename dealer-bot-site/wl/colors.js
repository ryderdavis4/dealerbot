// Auto brand colors: read the dealer's own website, propose accent / hover / text-on-accent / header colors over the make preset.
// The server does the fetch (public hosts only, timeouts, size caps); this module renders the proposal, lets the manager edit,
// preview and accept it. Every color says where it came from: auto-detected, computed, preset, or USER INPUT.
import { $, $$, esc, fmtTime, api } from '/wl/common.js?v=2';

const ROLES = [['accent', 'Accent', 'Buttons, links, highlights'], ['accent_hover', 'Accent hover', 'Buttons and links on hover'],
  ['accent_text', 'Text on accent', 'Button label color'], ['nav', 'Header / nav', 'Top bar tint']];
const BASIS = { 'auto-detected': ['AUTO-DETECTED', ''], computed: ['COMPUTED', ''], preset: ['PRESET', 'fb'], 'USER INPUT': ['EDITED · USER INPUT', 'user'] };
const HEXOK = v => /^#[0-9a-f]{6}$/i.test(v || '');

export function colorsUI(el, o) {
  // o: { tid, demo, website, storeName, toast, onPreview(vals), onAccepted(brand), current }
  const st = { scan: null, vals: null, orig: null };
  el.innerHTML = `<div class="colorbox" data-testid="autocolors">
    <h3>Auto brand colors <span class="autobadge">Auto-detect</span></h3>
    <p class="sub">${o.demo ? 'DEMO walkthrough: read the bundled fictional Example Motors sample website, or try a real page. Nothing is saved on the DEMO store.'
      : 'Enter your dealership website. Dealer Bot reads that one page and its stylesheets, finds the colors it uses and proposes a palette over your make preset. You review, edit and accept.'}</p>
    ${o.demo ? `<div class="row"><button class="btn accent" type="button" id="acSample">Detect from the DEMO sample website</button><button class="btn" type="button" id="acReal">Try ${esc((o.website || '').replace(/^https?:\/\//, '').replace(/\/$/, ''))} (real page, no brand colors)</button></div>`
      : `<label class="f" for="acUrl">Your website</label><div class="row"><input type="url" id="acUrl" maxlength="300" placeholder="https://www.yourdealership.com" value="${esc(o.website || '')}" autocomplete="url"><button class="btn accent" type="button" id="acGo">Detect colors</button></div>`}
    <div class="src">Public websites only. Private / internal addresses are refused. 8 s timeout, 1.5 MB page cap, up to 4 stylesheets.</div>
    <div id="acOut" aria-live="polite"></div></div>`;
  const out = $('#acOut', el);
  const run = async body => {
    out.innerHTML = '<div class="note"><span class="spin"></span> Reading the page and its stylesheets…</div>';
    $$('button', el).forEach(b => b.disabled = true);
    try { const r = await api(`/api/wl/t/${o.tid}/brand/scan`, { tid: o.tid, method: 'POST', body }); show(r.scan); }
    catch (e) { out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
    finally { $$('button', el).forEach(b => b.disabled = false); }
  };
  if (o.demo) { $('#acSample', el).addEventListener('click', () => run({ source: 'sample' })); $('#acReal', el).addEventListener('click', () => run({ url: o.website })); }
  else $('#acGo', el).addEventListener('click', () => run({ url: $('#acUrl', el).value.trim() }));

  function show(scan) {
    st.scan = scan; st.vals = Object.fromEntries(ROLES.map(([k]) => [k, scan.palette[k].hex])); st.orig = { ...st.vals };
    const head = scan.fallback
      ? `<div class="note warn" data-testid="ac-fallback"><span class="autobadge fb">Preset fallback</span> ${esc(scan.reason)} Proposed: your theme preset (${esc(scan.preset.label)}).</div>`
      : `<div class="note ok" data-testid="ac-detected"><span class="autobadge">Auto-detected</span> From ${esc(scan.page)} · ${fmtTime(scan.fetched_at)} · ${scan.stylesheets_read} stylesheet(s) read${scan.theme_color_meta ? ' · theme-color ' + esc(scan.theme_color_meta) : ''}.</div>`;
    out.innerHTML = `${head}<p class="src">${esc(scan.note)}</p>
      <div class="palette">${ROLES.map(([k, l, d]) => `<div class="pchip" data-k="${k}"><input type="color" aria-label="${esc(l)}" value="${esc(st.vals[k])}"><div><div class="k">${esc(l)}</div><div class="hx" data-role="hx">${esc(st.vals[k])}</div><div class="mt" data-role="basis"></div><div class="src" data-role="srcline"></div><div class="src">${esc(d)}</div></div></div>`).join('')}</div>
      ${scan.candidates.length ? `<div class="src mt">Colors found on the site (most used / most brand-like first). Click one to use it as the accent.</div><div class="cands">${scan.candidates.map(c => `<button type="button" class="cand${c.brandlike ? ' bl' : ''}" data-hex="${esc(c.hex)}" title="${esc(c.hex + ' · ' + c.sources.join('; ') + ' · seen ' + c.count + '×')}" aria-label="Use ${esc(c.hex)}"></button>`).join('')}</div>` : ''}
      <div class="mini" data-testid="ac-preview"><div class="mn" data-role="nav"><span>${esc(o.storeName || 'Your dealership')}</span><span class="grow"></span><span class="src">Header preview</span></div>
        <div class="mb"><span class="pill" data-role="btn">Approve</span><span class="pill" data-role="hov">Approve (hover)</span><a href="#" data-role="link">A link</a><span class="src">on the dark Dealer Bot page</span></div></div>
      ${(scan.warnings || []).map(w => `<div class="note warn">${esc(w)}</div>`).join('')}
      <div class="row mt">${o.demo ? '<button class="btn" type="button" disabled title="The DEMO store never saves">Accept colors (DEMO: preview only)</button>' : '<button class="btn primary" type="button" id="acAccept">Accept these colors</button>'}
        <button class="btn" type="button" id="acReset">Reset to proposal</button></div><div id="acMsg"></div>`;
    $$('.cand', out).forEach(b => b.style.background = b.dataset.hex);
    $$('.cand', out).forEach(b => b.addEventListener('click', () => { st.vals.accent = b.dataset.hex; paint(); }));
    $$('.pchip input', out).forEach(i => i.addEventListener('input', () => { st.vals[i.closest('.pchip').dataset.k] = i.value.toLowerCase(); paint(); }));
    $('[data-role=link]', out).addEventListener('click', e => e.preventDefault());
    $('#acReset', out).addEventListener('click', () => { st.vals = { ...st.orig }; paint(); });
    if ($('#acAccept', out)) $('#acAccept', out).addEventListener('click', async () => {
      try { const r = await api(`/api/wl/t/${o.tid}/brand/colors`, { tid: o.tid, method: 'POST', body: st.vals });
        $('#acMsg', out).innerHTML = `<div class="okmsg">Colors saved${r.brand.site_colors && r.brand.site_colors.edited ? ' (with your edits)' : ''}.</div>`; o.onAccepted && o.onAccepted(r.brand, st.vals); }
      catch (e) { $('#acMsg', out).innerHTML = `<div class="err">${esc(e.message)}</div>`; }
    });
    paint();
  }
  function paint() {
    for (const [k] of ROLES) {
      const c = $(`.pchip[data-k=${k}]`, out), v = st.vals[k], p = st.scan.palette[k], edited = v !== p.hex;
      $('input', c).value = v; $('[data-role=hx]', c).textContent = v;
      const [lab, cls] = BASIS[edited ? 'USER INPUT' : p.basis] || [p.basis.toUpperCase(), ''];
      $('[data-role=basis]', c).innerHTML = `<span class="autobadge ${cls}">${esc(lab)}</span>`;
      $('[data-role=srcline]', c).textContent = edited ? `You changed this (proposed ${p.hex}).` : p.source;
    }
    const v = st.vals;
    $('[data-role=nav]', out).style.background = v.nav;
    const b = $('[data-role=btn]', out); b.style.background = v.accent; b.style.color = v.accent_text;
    const h = $('[data-role=hov]', out); h.style.background = v.accent_hover; h.style.color = v.accent_text;
    $('[data-role=link]', out).style.color = v.accent;
    o.onPreview && o.onPreview({ ...v });
  }
  return st;
}
