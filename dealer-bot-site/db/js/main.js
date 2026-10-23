import { ICONS, VISUALS, PRICING, APPS, FEATURES, SILHOUETTES, HERO_FALLBACK_SVG } from './content.js';
import { S, ACT, INP, SUB, wire, setRepaint, $ as $q, $$, esc as esc2, toast, api, isDemo, loadOv, invalidate, resetTenant, skeleton, errBox, tag } from './core.js?v=3p2';
import * as PR from './pricing.js?v=3p2';
import * as PL from './pillars.js?v=os1';
import * as PN from './panels.js?v=3p2';
import * as ST from './setup.js?v=3p2';
import * as GP from './gameplan.js?v=gp3';

const $ = (s, r = document) => r.querySelector(s);
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pts = arr => `<ul class="pts">${arr.map(p => `<li>${esc(p)}</li>`).join('')}</ul>`;
const FMAP = { lead: 'crm', queue: 'pricing', follow: 'crm', appt: 'crm', crm: 'onboarding' };

// Spring easing (damped harmonic oscillator sampled into CSS linear()).
function spring({ stiffness = 190, damping = 21, mass = 1 } = {}) {
  let x = 0, v = 0, t = 0; const dt = 1 / 240, s = [0];
  while (t < 3) { const f = -stiffness * (x - 1) - damping * v; v += (f / mass) * dt; x += v * dt; t += dt; s.push(x); if (Math.abs(x - 1) < 5e-4 && Math.abs(v) < 5e-3) break; }
  const n = 56, out = [];
  for (let i = 0; i <= n; i++) out.push(s[Math.round((i / n) * (s.length - 1))].toFixed(4));
  const ok = CSS.supports('animation-timing-function', 'linear(0, 1)');
  return { easing: ok ? `linear(${out.join(', ')})` : 'cubic-bezier(.2,1.2,.3,1)', duration: reduced ? 1 : Math.round(t * 1000) };
}
const SPRING = spring();
const SPRING_SOFT = spring({ stiffness: 150, damping: 20 });
const EASE_IN = { easing: 'cubic-bezier(.4,0,.2,1)', duration: reduced ? 1 : 380 };

window.__showcase = { ready: false };

/* ------------------------------------------------------------------ product panels (each one is a hotspot and a pill) */
const P = {
  pricing: { icon: 'tag', chip: 'Price matching', kicker: 'Price matching', title: 'Pricing, precisely.', w: 'xxl',
    body: "Each of your cars against the cheapest same-brand rival car whose window sticker matches it option for option. Rows read left to right: your price, the rival and the gap, the verdict and the suggested move, which waits for a manager.",
    load: async () => { await Promise.allSettled([PR.load(), PL.loadPlug()]); if (!S.an) await PR.load(); }, render: () => PL.connStrip('pricing') + PR.render() },
  crm: { icon: 'crm', chip: 'CRM hookup', kicker: 'CRM', title: 'Leads in. Appointments back to your CRM.', w: 'xl',
    body: 'Four steps: pick your CRM, connect leads by webhook or CSV, work them as HOT, AT RISK, FOLLOW-UP and REACTIVATION, and schedule appointments that go back to your CRM as ADF/XML.',
    load: () => PL.loadCrm(), render: () => PL.crm() },
  posts: { icon: 'posts', chip: 'Scheduled posts', kicker: 'Scheduled posting', title: 'Your lot, on a schedule.', w: 'xl',
    body: 'Drafts from your real inventory on a cadence you set. A manager approves; approved posts wait in Ready to publish. Social accounts are not connected, so nothing is posted by Dealer Bot.',
    load: () => PL.loadPostsPanel(), render: () => PL.posts() },
  onboarding: { icon: 'schedule', chip: 'Start: connect', kicker: 'Start', title: 'Connect your store in four steps.', w: 'xl',
    body: 'Your website, then VinSolutions, Tekion and vAuto. Each card shows its real state and a Test connection button. Logins are encrypted and write-only.',
    load: () => PL.loadOnboarding(), render: () => PL.onboarding() },
  approvals: { icon: 'manager', chip: 'Manager approval', kicker: 'Human in the loop', title: 'No price talk without a manager.', w: 'lg',
    body: "Anything that changes a price or mentions one lands in a manager's queue first. Approve it, modify it, or reject it. Nothing is sent on its own.",
    load: async () => { await Promise.allSettled([loadOv(), PR.load()]); }, render: () => PN.approvals() },
  money: { icon: 'insights', chip: 'Where the money is', kicker: 'Money engine', title: 'Show me where the money is.', w: 'xl',
    body: 'Every open opportunity with a formula, ranked. Dollars are exposure and estimates, never profit and never a promise.',
    load: () => loadOv(), render: () => PN.money() },
  leads: { icon: 'lead', chip: 'Leads and inbox', kicker: 'Lead response', title: 'Every lead. Answered in minutes.', w: 'lg',
    body: 'Hot, at-risk, follow-up and reactivation leads, with a drafted reply held for approval. A lead only counts as answered when a reply was really sent.',
    load: () => loadOv(), render: () => PN.leads() },
  gameplan: { icon: 'follow', chip: 'Lead game plan', kicker: 'How Dealer Bot grows your leads', title: 'Lead game plan.', w: 'lg', static: true,
    body: 'Scheduled posts bring shoppers in. Fast replies and follow-ups turn them into appointments. The CRM keeps the record.',
    load: () => Promise.resolve(), render: () => GP.render() },
  inventory: { icon: 'posts', chip: 'Inventory', kicker: 'Your lot', title: 'Every car, its age and its gap.', w: 'lg',
    body: 'Units with age from your site’s inventory date, the rival gap, and a class (liquidate, accelerate, market, protect gross) where the rules apply.',
    load: async () => { await Promise.allSettled([loadOv(), import('./core.js?v=3p2').then(m => m.loadInv()), PR.load()]); }, render: () => PN.inventory() },
  agents: { icon: 'manager', chip: 'The 13 specialists', kicker: 'Specialist team', title: 'Thirteen specialists. One owner each.', w: 'lg',
    body: 'Each specialist watches specific data, finds one kind of opportunity and hands it to a human owner. None acts on its own.',
    load: () => loadOv(), render: () => PN.agents() },
  calc: { icon: 'calendar', chip: 'Profit calculator', kicker: 'Your numbers', title: 'Test it on your own numbers.', w: 'lg',
    body: 'Enter your leads, rates and gross. Every box starts empty, nothing is assumed, and nothing leaves your browser.',
    load: () => loadOv(), render: () => PN.calc(), after: () => PN.calcRefresh() },
  proof: { icon: 'queue', chip: 'Proof log', kicker: 'Proof', title: 'Run it now. Keep the log.', w: 'lg',
    body: 'Five profit levers, each run on real data with a before/after on your own numbers. Results appear only when they really happened.',
    load: async () => { await Promise.allSettled([loadOv(), import('./core.js?v=3p2').then(m => m.loadMoney())]); }, render: () => PN.proof() },
  connect: { icon: 'crm', chip: 'Connection details', kicker: 'Connection details', title: 'Wire in your store.', w: 'lg',
    body: 'Website and inventory, your CRM or lead source, and what each one unlocks. Credentials are encrypted and write-only.',
    load: () => ST.loadConnect(), render: () => ST.connect() },
  setup: { icon: 'schedule', chip: 'Set up my store', kicker: 'GM setup', title: 'Targets, files, and pace.', w: 'lg',
    body: 'Create your store, upload inventory, leads and a Sold Log, and set monthly targets. Pace against target shows the math.',
    load: async () => { await Promise.allSettled([loadOv(), ST.refresh()]); }, render: () => ST.setup() },
  plan: { icon: 'calendar', chip: '30-day plan', kicker: '30-day plan and pilot', title: 'Thirty days, against your targets.', w: 'lg',
    body: 'A baseline from your own data on Day 1, weekly actions tied to your monthly unit and gross targets, and a proof log. Nothing is promised.',
    load: async () => { await Promise.allSettled([loadOv(), import('./core.js?v=3p2').then(m => m.loadPlan()), import('./core.js?v=3p2').then(m => m.loadPace())]); }, render: () => ST.plan() },
  golive: { icon: 'queue', chip: 'Go-live checklist', kicker: 'Go live', title: 'Before real customers hear from us.', w: 'lg', nochip: true,
    body: 'Automatic data checks plus the items you confirm. Email and text stay off until you approve them.',
    load: async () => { await Promise.allSettled([loadOv(), import('./core.js?v=3p2').then(m => m.loadGolive())]); }, render: () => ST.golive() },
};
const PRIMARY = ['pricing', 'crm', 'posts'];
const ALIAS = { reads: 'pricing', match: 'pricing', drops: 'pricing', start: 'onboarding', price: 'pricing' };
const canon = k => ALIAS[k] || k;
const hero = $('#hero'), canvas = $('#stage'), hsLayer = $('#hotspots'), chipsEl = $('#chips');
const spec = $('#spec'), specBody = $('#specBody');
$('#heroFallback').innerHTML = HERO_FALLBACK_SVG;
let carApi = null, HOTSPOTS = [], hsEls = [], specKey = null, panelTok = 0;

const ORDER = [...PRIMARY, ...Object.keys(P).filter(k => !PRIMARY.includes(k))];
ORDER.forEach(key => { const p = P[key];
  if (p.nochip || key === 'onboarding') return;
  const b = document.createElement('button');
  b.className = 'chip' + (PRIMARY.includes(key) ? '' : ' minor'); b.dataset.key = key; b.type = 'button';
  b.innerHTML = `${ICONS[p.icon]}<span>${esc(p.chip)}</span>`;
  b.addEventListener('click', e => { e.stopPropagation(); specKey === key ? closeSpec() : openSpec(key); });
  chipsEl.appendChild(b);
  if (key === PRIMARY[PRIMARY.length - 1]) { const m = document.createElement('button'); m.className = 'chip morechip'; m.type = 'button'; m.dataset.testid = 'chip-more'; m.setAttribute('aria-expanded', 'false'); m.innerHTML = '<span>More</span>';
    m.addEventListener('click', e => { e.stopPropagation(); const o = chipsEl.classList.toggle('more-open'); m.setAttribute('aria-expanded', String(o)); m.querySelector('span').textContent = o ? 'Less' : 'More'; }); chipsEl.appendChild(m); }
});

const pnav = () => `<div class="pnav" role="tablist" aria-label="Product areas">${ORDER.map(k => [k, P[k]]).filter(([, p]) => !p.nochip).map(([k, p]) => `<button class="pn${specKey === k ? ' on' : ''}" role="tab" aria-selected="${specKey === k}" data-act="panel" data-k="${k}">${esc(p.chip)}</button>`).join('')}</div>`;
function paint(keepScroll) {
  if (!specKey) return; const p = P[specKey];
  const sc = specBody.scrollTop; const ae = document.activeElement; let sel = null, pos = null;
  if (ae && specBody.contains(ae) && (ae.id || ae.dataset.in) && ae.selectionStart != null) { sel = ae.id ? '#' + CSS.escape(ae.id) : `[data-in="${ae.dataset.in}"]`; pos = ae.selectionStart; }
  let inner;
  try { inner = p.render(); } catch (e) { console.error(e); inner = errBox(e, 'reload'); }
  const head = `<div class="ph"><div class="sp-icon">${ICONS[p.icon]}</div><div><p class="kicker">${esc(p.kicker)}${isDemoNow() && !p.static ? ' · <span class="tg tg-demo">DEMO DATA</span>' : ''}${S.review && S.ov && S.ov.tenant && S.ov.tenant.review && !p.static ? ' · <span class="tg tg-actual">PRIVATE REVIEW · ' + esc(S.ov.tenant.name) + '</span>' : ''}</p><h3 id="specTitle">${esc(p.title)}</h3></div></div><p class="body">${esc(p.body)}</p>`;
  specBody.innerHTML = pnav() + head + `<div class="pbody" data-panel="${specKey}">${inner}</div>`;
  spec.dataset.key = specKey;
  if (keepScroll) specBody.scrollTop = sc;
  if (sel) { const el = $(sel, specBody); if (el) { el.focus({ preventScroll: true }); try { el.setSelectionRange(pos, pos); } catch (_) {} } }
  if (p.after) p.after();
  const on = specBody.querySelector('.pn.on'); if (on && !keepScroll) on.scrollIntoView({ inline: 'center', block: 'nearest' });
}
const isDemoNow = () => S.tid === 'example-motors' || !!(S.ov && S.ov.tenant && S.ov.tenant.demo);
setRepaint(() => paint(true));

async function openSpec(key, hIndex) {
  if (key === 'drops') S.tab = 'moves';
  key = canon(key);
  const p = P[key]; if (!p) return;
  const same = specKey === key;
  specKey = key; const tok = ++panelTok;
  spec.classList.add('open'); spec.setAttribute('aria-hidden', 'false'); hero.classList.add('spec-open');
  spec.dataset.w = p.w || 'lg';
  chipsEl.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.key === key));
  hsEls.forEach((el, i) => el.classList.toggle('active', canon(HOTSPOTS[i]?.key) === key));
  if (carApi) { const idx = hIndex ?? HOTSPOTS.findIndex(h => h.key === key); carApi.focus(idx, p.w === 'xxl' ? 3.0 : p.w === 'xl' ? 2.6 : 2.1); }
  S.tab = key === 'connect' ? (S.tab && ['wiring', 'site', 'crm', 'intake'].includes(S.tab) ? S.tab : 'wiring') : key === 'pricing' ? (S.tab && ['drafts', 'moves', 'rivals', 'alerts'].includes(S.tab) ? S.tab : 'drafts') : null;
  if (key !== 'pricing') S.ui.unit = null;
  specBody.scrollTop = 0;
  S.panel = key;
  if (!(S.ov || key === 'calc' || p.static)) { specBody.innerHTML = pnav() + `<div class="ph"><div class="sp-icon">${ICONS[p.icon]}</div><div><p class="kicker">${esc(p.kicker)}</p><h3 id="specTitle">${esc(p.title)}</h3></div></div>` + skeleton('Loading…'); }
  else paint(false);
  try { await p.load(); } catch (e) { if (tok === panelTok) { specBody.innerHTML = pnav() + `<div class="ph"><div class="sp-icon">${ICONS[p.icon]}</div><div><h3 id="specTitle">${esc(p.title)}</h3></div></div>` + errBox(e, 'reload'); } return; }
  if (tok === panelTok && specKey === key) { paint(false); updateChrome(); }
}
function closeSpec() {
  if (!specKey) return;
  specKey = null; S.panel = null; panelTok++;
  spec.classList.remove('open'); spec.setAttribute('aria-hidden', 'true'); hero.classList.remove('spec-open');
  chipsEl.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
  hsEls.forEach(el => el.classList.remove('active'));
  carApi?.release();
}
window.__openPanel = k => { k = canon(k); if (hero.getBoundingClientRect().top < -200 || hero.getBoundingClientRect().bottom < 200) hero.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth' }); openSpec(k); };
ACT.panel = el => { S.ui.opp = null; openSpec(el.dataset.k); };
ACT.goto = el => { S.ui.opp = null; openSpec(el.dataset.k); };
ACT.reload = () => { invalidate(); openSpec(specKey); };
$('#specClose').addEventListener('click', closeSpec);
// Wheel inside an open slide-over scrolls only the panel: never the page behind it, never closes it.
// A nested scroller (e.g. a wide table) that can still move in that direction keeps the wheel; otherwise it goes to the panel body.
spec.addEventListener('wheel', e => {
  if (!spec.classList.contains('open') || e.ctrlKey) return;
  const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * specBody.clientHeight : e.deltaY;
  for (let n = e.target; n && n !== specBody && n !== spec; n = n.parentElement) {
    const cs = getComputedStyle(n);
    if (/(auto|scroll)/.test(cs.overflowY) && n.scrollHeight > n.clientHeight + 1 &&
        ((dy < 0 && n.scrollTop > 0) || (dy > 0 && n.scrollTop + n.clientHeight < n.scrollHeight - 1))) return;
  }
  e.preventDefault(); e.stopPropagation();
  specBody.scrollTop += dy;
}, { passive: false });

window.__reloadAll = async () => { invalidate(); PL.resetPillars(); S.ui = {}; await Promise.allSettled([loadOv(true)]); updateChrome(); if (specKey) { const k = specKey; specKey = null; openSpec(k); } };

/* chrome: demo badge, role selector, theme */
const roleSel = $('#roleSel');
function updateChrome() {
  const demo = isDemoNow();
  $('#demoBadge').hidden = !demo;
  const rv = !!(S.review && S.ov && S.ov.tenant && S.ov.tenant.review); let rb = $('#reviewBadge');
  if (rv && !rb) { rb = document.createElement('span'); rb.id = 'reviewBadge'; rb.className = 'review-badge'; rb.dataset.testid = 'review-badge'; $('#demoBadge').after(rb); }
  if (rb) { rb.hidden = !rv; if (rv) { rb.textContent = 'PRIVATE REVIEW · ' + S.ov.tenant.name; rb.title = (S.ov.tenant.review_label || 'Private review view') + ': real store data, not the public demo. Opened only by its own link.'; } }
  const rp = $('#rolePick'); const roles = S.ov && S.ov.roles;
  rp.hidden = !(demo && roles);
  if (roles && !roleSel.options.length) { Object.entries(roles).forEach(([k, r]) => roleSel.add(new Option(r.label, k))); }
  if (roles) roleSel.value = S.ov.role || S.role;
}
roleSel.addEventListener('change', async () => { S.role = roleSel.value; PL.resetPillars(); try { localStorage.setItem('dbx.role', S.role); } catch (_) {} invalidate(); S.ui.opp = null; S.ui.decide = null; try { await loadOv(true); } catch (_) {} updateChrome(); if (specKey) { paint(true); try { await P[specKey].load(); paint(true); } catch (_) {} } toast('Viewing as ' + roleSel.options[roleSel.selectedIndex].text, 'Permissions follow the server\'s role table.'); });
const themeBtn = $('#themeBtn');
function setTheme(light) { document.documentElement.classList.toggle('light', light); themeBtn.setAttribute('aria-pressed', String(light)); themeBtn.setAttribute('aria-label', light ? 'Switch to dark mode' : 'Switch to light mode'); try { localStorage.setItem('dbx.theme', light ? 'light' : 'dark'); } catch (_) {} }
themeBtn.addEventListener('click', () => setTheme(!document.documentElement.classList.contains('light')));
try { const t = localStorage.getItem('dbx.theme'); if (t === 'light' || (!t && matchMedia('(prefers-color-scheme: light)').matches && /[?&]light\b/.test(location.search))) setTheme(true); } catch (_) {}
if (/[?&]light\b/.test(location.search)) setTheme(true);

// chart tooltip
document.addEventListener('mouseover', e => { const p = e.target.closest && e.target.closest('.pt'); if (p) { const t = p.closest('.chart').querySelector('.chart-tip'); t.textContent = p.dataset.tip; } });
document.addEventListener('focusin', e => { const p = e.target.closest && e.target.closest('.pt'); if (p) { const t = p.closest('.chart').querySelector('.chart-tip'); t.textContent = p.dataset.tip; } });
document.addEventListener('click', e => { const o = e.target.closest && e.target.closest('[data-open]'); if (o) { e.preventDefault(); const k = canon(o.dataset.open); if (P[k]) { if (o.closest('.nav') && history.replaceState) history.replaceState(null, '', '#' + k); window.__openPanel(k); } return; } const s = e.target.closest && e.target.closest('[data-open-panel]'); if (s) { closeSheetNow(); window.__openPanel(s.dataset.openPanel); } });
wire(document);
// keyboard activate table rows
document.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('tr[data-act]')) { e.preventDefault(); e.target.click(); } });

// click (not drag) on empty canvas closes the panel
let downAt = null;
canvas.addEventListener('pointerdown', e => { downAt = [e.clientX, e.clientY]; });
canvas.addEventListener('pointerup', e => { if (downAt && Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) < 5) closeSpec(); downAt = null; });
document.addEventListener('pointerdown', e => { if (specKey && !hero.contains(e.target) && !e.target.closest('.nav,.toast,.sheet,.scrim')) closeSpec(); });

function heroFallback() { document.documentElement.classList.add('no-webgl'); window.__showcase.webgl = false; }

(async () => {
  try {
    const t = document.createElement('canvas');
    if (/[?&](nogl|2d=1)\b/.test(location.search)) throw new Error('static preview requested');
    if (!(t.getContext('webgl2') || t.getContext('webgl'))) throw new Error('webgl unavailable');
    const mod = await import('./car.js?v=3p2');
    HOTSPOTS = mod.HOTSPOTS;
    hsEls = HOTSPOTS.map((h, i) => {
      const b = document.createElement('button');
      b.className = 'hotspot hidden'; b.type = 'button'; b.dataset.key = h.key; b.dataset.index = i;
      const lab = h.label || P[canon(h.key)].chip;
      b.setAttribute('aria-label', lab);
      b.innerHTML = `<span class="hs-label">${esc(lab)}</span>`;
      b.addEventListener('click', e => { e.stopPropagation(); if (h.tile) { PR.pf().tile = h.tile; S.ui.unit = null; } if (h.tab) S.tab = h.tab; openSpec(h.key, i); if (specKey === canon(h.key)) setTimeout(() => paint(true), 0); });
      hsLayer.appendChild(b); return b;
    });
    carApi = mod.initCar({
      container: hero, canvas, reduced,
      onFrame(hs) {
        // while a panel is open, hide any point that would sit under it (the glass panel would show it through the text)
        let sr = null; if (specKey) { const r = spec.getBoundingClientRect(), hr = hero.getBoundingClientRect(); sr = { l: r.left - hr.left - 18, r: r.right - hr.left + 18, t: r.top - hr.top - 18, b: r.bottom - hr.top + 18 }; }
        for (let i = 0; i < hs.length; i++) {
          const el = hsEls[i], h = hs[i];
          const under = sr && h.sx > sr.l && h.sx < sr.r && h.sy > sr.t && h.sy < sr.b;
          el.style.transform = `translate(${h.sx.toFixed(1)}px, ${h.sy.toFixed(1)}px)`;
          el.style.opacity = under ? '0' : h.vis.toFixed(3);
          el.classList.toggle('hidden', under || h.vis < 0.08);
        }
      },
    });
    window.__showcase.webgl = true;
    window.__showcase.car = carApi;
  } catch (err) { heroFallback(); }
})();

// boot: load the store so the badge and role picker are right, then honor ?open=
(async () => {
  // private review view of a real store: ?store=<id>&key=<review key>. Opened only by that link; never saved as this browser's default store.
  const qs0 = new URLSearchParams(location.search), rvStore = qs0.get('store'), rvKey = qs0.get('key');
  if (rvStore && rvKey && /^[a-z0-9][a-z0-9_-]{2,63}$/.test(rvStore) && rvStore !== 'example-motors') { S.tid = rvStore; S.review = rvKey.slice(0, 200); S.role = 'gm'; }
  else { try { const t = localStorage.getItem('dbx.tid'); const q = qs0.get('tenant'); if (q === 'example-motors' || !q) { if (t && t !== 'example-motors') S.tid = t; } } catch (_) {} }
  try { await loadOv(); } catch (_) { if (S.review) { S.review = null; S.reviewFailed = true; } if (S.tid !== 'example-motors') { resetTenant('example-motors'); try { await loadOv(); } catch (_) {} } }
  updateChrome();
  if (S.reviewFailed) toast('This private review link is not valid', 'Showing the fictional DEMO store instead.');
  const q0 = new URLSearchParams(location.search).get('open'); const q = (q0 && canon(q0)) || hashPanel();
  if (q && P[q]) setTimeout(() => openSpec(q), 400);
})();
// deep links: ?open=key, #open=key, or #key for a panel key that is not a page section (e.g. #gameplan)
function hashPanel() { const h = location.hash.slice(1); const m = h.match(/^open=([a-z]+)$/) || h.match(/^([a-z]+)$/); const k = m && canon(m[1]); return k && P[k] && (m[0].startsWith('open=') || !document.getElementById(m[1])) ? k : null; }
window.addEventListener('hashchange', () => { const k = hashPanel(); if (k && specKey !== k) window.__openPanel(k); });
window.__ALIAS = ALIAS;
window.__P = P;

/* ------------------------------------------------------------------ 2 · phone */
const phone = $('#phone'), screenEl = $('#screen'), home = $('#home'), appEl = $('#app'), appsEl = $('#apps'), social = $('#social');
$('#status').innerHTML = `<span class="sb-l"></span>${ICONS.signal}${ICONS.wifi}${ICONS.battery}`;
APPS.forEach(a => {
  const b = document.createElement('button');
  b.className = 'appicon'; b.type = 'button'; b.dataset.key = a.key;
  b.innerHTML = `<span class="ai">${ICONS[a.key]}</span><span>${esc(a.label)}</span>`;
  b.addEventListener('click', e => { e.stopPropagation(); openApp(a, b); });
  appsEl.appendChild(b);
});
let appOpen = null, appAnim = null;
function iconRect(btn) {
  const ai = btn.querySelector('.ai');
  return { x: home.offsetLeft + ai.offsetLeft, y: home.offsetTop + ai.offsetTop, w: ai.offsetWidth, h: ai.offsetHeight };
}
function appFrom(r) {
  const W = screenEl.clientWidth, H = screenEl.clientHeight;
  const sx = r.w / W, sy = r.h / H;
  return { transform: `translate(${r.x}px, ${r.y}px) scale(${sx}, ${sy})`, borderRadius: `${17 / sx}px / ${17 / sy}px` };
}
function openApp(a, btn) {
  if (appOpen) return;
  const r = iconRect(btn);
  appOpen = { a, btn, r };
  appEl.innerHTML = `<div class="app-inner"><button class="app-back" type="button" aria-label="Back to home">${ICONS.back}Home</button>
    <div class="app-hero">${ICONS[a.key]}</div><h4>${esc(a.title)}</h4><p>${esc(a.body)}</p>${pts(a.points)}
    <div class="tagline-s">Drafted by Dealer Bot · approved by your team</div></div>`;
  appEl.querySelector('.app-back').addEventListener('click', e => { e.stopPropagation(); closeApp(); });
  appEl.dataset.key = a.key;
  appEl.classList.add('open'); appEl.setAttribute('aria-hidden', 'false');
  home.classList.add('dimmed');
  appAnim?.cancel();
  appAnim = appEl.animate([appFrom(r), { transform: 'translate(0,0) scale(1,1)', borderRadius: '46px' }], { ...SPRING, fill: 'both' });
  setTimeout(() => appEl.classList.add('content'), reduced ? 0 : 90);
  setTimeout(() => appEl.querySelector('.app-back')?.focus({ preventScroll: true }), 200);
}
function closeApp() {
  if (!appOpen) return;
  const { r, btn } = appOpen; appOpen = null;
  appEl.classList.remove('content');
  home.classList.remove('dimmed');
  appAnim?.cancel();
  appAnim = appEl.animate([{ transform: 'translate(0,0) scale(1,1)', borderRadius: '46px' }, appFrom(r)], { ...EASE_IN, fill: 'both' });
  appAnim.onfinish = () => { appEl.classList.remove('open'); appEl.setAttribute('aria-hidden', 'true'); appAnim.cancel(); appAnim = null; };
  btn.focus({ preventScroll: true });
}
document.addEventListener('pointerdown', e => { if (appOpen && !phone.contains(e.target)) closeApp(); });

// phone tilts toward the cursor
if (!reduced) {
  social.addEventListener('pointermove', e => {
    const r = phone.getBoundingClientRect();
    const dx = (e.clientX - (r.left + r.width / 2)) / (window.innerWidth / 2);
    const dy = (e.clientY - (r.top + r.height / 2)) / (window.innerHeight / 2);
    phone.style.setProperty('--ry', `${(dx * 14).toFixed(2)}deg`);
    phone.style.setProperty('--rx', `${(-dy * 9).toFixed(2)}deg`);
    phone.style.setProperty('--ga', `${(135 + dx * 60).toFixed(0)}deg`);
  });
  social.addEventListener('pointerleave', () => { phone.style.removeProperty('--ry'); phone.style.removeProperty('--rx'); phone.style.removeProperty('--ga'); });
}

/* ------------------------------------------------------------------ 3 · product cards + sheet */
const bento = $('#bento'), sheet = $('#sheet'), sheetBody = $('#sheetBody'), scrim = $('#scrim');
FEATURES.forEach((f, i) => {
  const c = document.createElement('article');
  c.className = `card reveal-card${f.wide ? ' wide' : ''}`; c.tabIndex = 0; c.dataset.key = f.key;
  c.setAttribute('role', 'button'); c.setAttribute('aria-label', `${f.title} Open details`);
  c.style.transitionDelay = `${i * 70}ms`;
  c.innerHTML = `<div class="c-art">${ICONS[f.icon]}</div><div class="c-icon">${ICONS[f.icon]}</div><p class="c-k">${esc(f.kicker)}</p><h3>${esc(f.title)}</h3><p class="c-s">${esc(f.short)}</p><span class="c-plus">${ICONS.plus}</span>`;
  if (!reduced) {
    c.addEventListener('pointermove', e => {
      const r = c.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
      c.classList.add('tilting');
      c.style.setProperty('--ry', `${((px - 0.5) * 12).toFixed(2)}deg`);
      c.style.setProperty('--rx', `${((0.5 - py) * 10).toFixed(2)}deg`);
      c.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
      c.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
    });
    c.addEventListener('pointerleave', () => { c.classList.remove('tilting'); c.style.removeProperty('--rx'); c.style.removeProperty('--ry'); });
  }
  c.addEventListener('click', () => openSheet(f, c));
  c.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openSheet(f, c); } });
  bento.appendChild(c);
});
let sheetOpen = null, sheetAnim = null;
function sheetFrom(cr, fr) {
  const sx = cr.width / fr.width, sy = cr.height / fr.height, dx = cr.left - fr.left, dy = cr.top - fr.top;
  return { transform: `translate(${dx}px, ${dy}px) translate(-50%, -50%) scale(${sx}, ${sy})`, borderRadius: `${30 / sx}px / ${30 / sy}px`, opacity: 0.6 };
}
function openSheet(f, card) {
  if (sheetOpen) return;
  sheetBody.innerHTML = `<div class="sh-grid"><div><div class="c-icon">${ICONS[f.icon]}</div><p class="kicker">${esc(f.kicker)}</p><h3>${esc(f.title)}</h3>
    <p class="body">${esc(f.body)}</p>${pts(f.points)}${FMAP[f.key] ? `<p style="margin-top:22px"><button class="chip" data-open-panel="${FMAP[f.key]}" type="button"><span>Open it in the product</span></button></p>` : ''}</div><div class="sh-art">${ICONS[f.icon]}</div></div>`;
  sheet.dataset.key = f.key;
  sheet.classList.add('open'); sheet.setAttribute('aria-hidden', 'false');
  scrim.classList.add('open');
  const cr = card.getBoundingClientRect(), fr = sheet.getBoundingClientRect();
  sheetOpen = { card, cr };
  card.style.opacity = '0';
  sheetAnim?.cancel();
  sheetAnim = sheet.animate([sheetFrom(cr, fr), { transform: 'translate(0,0) translate(-50%, -50%) scale(1,1)', borderRadius: '34px', opacity: 1 }], { ...SPRING_SOFT, fill: 'both' });
  setTimeout(() => sheet.classList.add('content'), reduced ? 0 : 60);
  document.body.style.overflow = 'hidden';
  $('#sheetClose').focus({ preventScroll: true });
}
function closeSheet() {
  if (!sheetOpen) return;
  const { card } = sheetOpen; sheetOpen = null;
  const cr = card.getBoundingClientRect(), fr = sheet.getBoundingClientRect();
  sheet.classList.remove('content'); scrim.classList.remove('open');
  sheetAnim?.cancel();
  sheetAnim = sheet.animate([{ transform: 'translate(0,0) translate(-50%, -50%) scale(1,1)', borderRadius: '34px', opacity: 1 }, sheetFrom(cr, fr)], { ...EASE_IN, fill: 'both' });
  sheetAnim.onfinish = () => { sheet.classList.remove('open'); sheet.setAttribute('aria-hidden', 'true'); card.style.opacity = ''; sheetAnim.cancel(); sheetAnim = null; };
  document.body.style.overflow = '';
  card.focus({ preventScroll: true });
}
$('#sheetClose').addEventListener('click', closeSheet);
scrim.addEventListener('click', closeSheet);

document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (sheetOpen) closeSheet(); else if (appOpen) closeApp(); else if (specKey) closeSpec();
});

/* ------------------------------------------------------------------ 4 · showroom band */
const rail = $('#rail'), stage3d = $('#stage3d');
SILHOUETTES.forEach((s, i) => {
  const o = i - (SILHOUETTES.length - 1) / 2;
  const p = document.createElement('div');
  p.className = 'panel'; p.tabIndex = 0;
  p.style.setProperty('--z', `${Math.abs(o) * 46}px`);
  p.style.setProperty('--pry', `${-o * 11}deg`);
  const art = `<svg viewBox="0 0 240 90" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">${s.path}</svg>`;
  p.innerHTML = `<div class="spot"></div><div class="lamp"></div><div class="pool"></div><div class="car">${art}</div><div class="car refl">${art}</div><div class="p-label">${esc(s.label)}</div>`;
  p.addEventListener('click', () => { rail.querySelectorAll('.panel').forEach(x => x !== p && x.classList.remove('lit')); p.classList.toggle('lit'); });
  rail.appendChild(p);
});
if (!reduced) {
  stage3d.addEventListener('pointermove', e => {
    const r = stage3d.getBoundingClientRect();
    const mx = (e.clientX - r.left) / r.width - 0.5, my = (e.clientY - r.top) / r.height - 0.5;
    rail.style.setProperty('--rry', `${(mx * 10).toFixed(2)}deg`);
    rail.style.setProperty('--rrx', `${(6 - my * 6).toFixed(2)}deg`);
  });
  stage3d.addEventListener('pointerleave', () => { rail.style.removeProperty('--rry'); rail.style.removeProperty('--rrx'); });
}


/* ------------------------------------------------------------------ reveals */
const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { const t = e.target; t.classList.add('in'); io.unobserve(t); if (t.classList.contains('reveal-card')) setTimeout(() => { t.style.transitionDelay = ''; }, 1400); } }), { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
document.querySelectorAll('.reveal, .reveal-card').forEach(el => reduced ? el.classList.add('in') : io.observe(el));
function closeSheetNow() { if (typeof closeSheet === 'function') closeSheet(); }
window.__showcase.ready = true;
