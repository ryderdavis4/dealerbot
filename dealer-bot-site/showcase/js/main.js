import { ICONS, VISUALS, PRICING, APPS, FEATURES, SILHOUETTES, HERO_FALLBACK_SVG } from './content.js';

const $ = (s, r = document) => r.querySelector(s);
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pts = arr => `<ul class="pts">${arr.map(p => `<li>${esc(p)}</li>`).join('')}</ul>`;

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

/* ------------------------------------------------------------------ 1 · hero car + pricing specs */
const hero = $('#pricing'), canvas = $('#stage'), hsLayer = $('#hotspots'), chipsEl = $('#chips');
const spec = $('#spec'), specBody = $('#specBody');
$('#heroFallback').innerHTML = HERO_FALLBACK_SVG;

let carApi = null, HOTSPOTS = [], hsEls = [], specKey = null;

Object.entries(PRICING).forEach(([key, p]) => {
  const b = document.createElement('button');
  b.className = 'chip'; b.dataset.key = key; b.type = 'button';
  b.innerHTML = `${ICONS[p.icon]}<span>${esc(p.chip)}</span>`;
  b.addEventListener('click', e => { e.stopPropagation(); specKey === key ? closeSpec() : openSpec(key); });
  chipsEl.appendChild(b);
});

function openSpec(key, hIndex) {
  const p = PRICING[key]; if (!p) return;
  specKey = key;
  specBody.innerHTML = `<div class="sp-icon">${ICONS[p.icon]}</div><p class="kicker">${esc(p.kicker)}</p><h3 id="specTitle">${esc(p.title)}</h3>
    <p class="body">${esc(p.body)}</p>${VISUALS[key] || ''}${pts(p.points)}`;
  spec.classList.add('open'); spec.setAttribute('aria-hidden', 'false'); hero.classList.add('spec-open');
  spec.dataset.key = key;
  chipsEl.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.key === key));
  hsEls.forEach((el, i) => el.classList.toggle('active', HOTSPOTS[i]?.key === key));
  if (carApi) {
    const idx = hIndex ?? HOTSPOTS.findIndex(h => h.key === key);
    carApi.focus(idx);
  }
}
function closeSpec() {
  if (!specKey) return;
  specKey = null;
  spec.classList.remove('open'); spec.setAttribute('aria-hidden', 'true'); hero.classList.remove('spec-open');
  chipsEl.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
  hsEls.forEach(el => el.classList.remove('active'));
  carApi?.release();
}
$('#specClose').addEventListener('click', closeSpec);

// click (not drag) on empty canvas closes the panel
let downAt = null;
canvas.addEventListener('pointerdown', e => { downAt = [e.clientX, e.clientY]; });
canvas.addEventListener('pointerup', e => { if (downAt && Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) < 5) closeSpec(); downAt = null; });
document.addEventListener('pointerdown', e => {
  if (specKey && !hero.contains(e.target)) closeSpec();
});

function heroFallback() { document.documentElement.classList.add('no-webgl'); window.__showcase.webgl = false; }

(async () => {
  try {
    const t = document.createElement('canvas');
    if (/[?&]nogl\b/.test(location.search)) throw new Error('static preview requested');
    if (!(t.getContext('webgl2') || t.getContext('webgl'))) throw new Error('webgl unavailable');
    const mod = await import('./car.js');
    HOTSPOTS = mod.HOTSPOTS;
    hsEls = HOTSPOTS.map((h, i) => {
      const b = document.createElement('button');
      b.className = 'hotspot hidden'; b.type = 'button'; b.dataset.key = h.key; b.dataset.index = i;
      b.setAttribute('aria-label', PRICING[h.key].chip);
      b.innerHTML = `<span class="hs-label">${esc(PRICING[h.key].chip)}</span>`;
      b.addEventListener('click', e => { e.stopPropagation(); openSpec(h.key, i); });
      hsLayer.appendChild(b); return b;
    });
    carApi = mod.initCar({
      container: hero, canvas, reduced,
      onFrame(hs) {
        for (let i = 0; i < hs.length; i++) {
          const el = hsEls[i], h = hs[i];
          el.style.transform = `translate(${h.sx.toFixed(1)}px, ${h.sy.toFixed(1)}px)`;
          el.style.opacity = h.vis.toFixed(3);
          el.classList.toggle('hidden', h.vis < 0.08);
        }
      },
    });
    window.__showcase.webgl = true;
    window.__showcase.car = carApi;
  } catch (err) {
    heroFallback();
  }
})();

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
    <p class="body">${esc(f.body)}</p>${pts(f.points)}</div><div class="sh-art">${ICONS[f.icon]}</div></div>`;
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

/* ------------------------------------------------------------------ 5 · build band (real data from progress.json) */
const METRICS = [
  { key: 'pieces_built', label: 'Pieces built', scale: 120 },
  { key: 'refinements', label: 'Refinements', scale: 220 },
  { key: 'checks_run', label: 'Checks run', scale: 70 },
  { key: 'steps', label: 'Steps taken', scale: 900 },
];
const RR = 64, CIRC = 2 * Math.PI * RR;
const ringsEl = $('#rings');
const ringState = METRICS.map(m => {
  const d = document.createElement('div'); d.className = 'ring'; d.dataset.key = m.key;
  d.innerHTML = `<svg viewBox="0 0 150 150"><circle class="tick" cx="75" cy="75" r="73" fill="none" stroke-width="3" stroke-dasharray="0.8 6.84"/>
    <circle class="track" cx="75" cy="75" r="${RR}" fill="none" stroke-width="1.5"/>
    <circle class="arc" cx="75" cy="75" r="${RR}" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-dasharray="${CIRC.toFixed(2)}" stroke-dashoffset="${CIRC.toFixed(2)}"/></svg>
    <div class="num">–</div><div class="lbl">${esc(m.label)}</div>`;
  ringsEl.appendChild(d);
  return { m, el: d, num: d.querySelector('.num'), arc: d.querySelector('.arc'), shown: 0, target: null, raf: 0 };
});
let buildVisible = false, lastData = null;
function tweenCount(rs, to) {
  cancelAnimationFrame(rs.raf);
  const from = rs.shown, t0 = performance.now(), dur = reduced || !buildVisible ? 0 : 1600;
  const step = now => {
    const k = dur ? Math.min(1, (now - t0) / dur) : 1, e = 1 - Math.pow(1 - k, 3);
    rs.shown = from + (to - from) * e;
    rs.num.textContent = Math.round(rs.shown).toLocaleString('en-US');
    if (k < 1) rs.raf = requestAnimationFrame(step);
  };
  rs.raf = requestAnimationFrame(step);
}
function applyProgress(d) {
  lastData = d; window.__showcase.progress = d;
  const complete = d.status === 'complete';
  ringState.forEach(rs => {
    const v = Number(d[rs.m.key]) || 0; rs.target = v;
    if (!buildVisible) return;
    const f = complete ? 1 : 1 - Math.exp(-v / rs.m.scale);
    rs.arc.style.strokeDashoffset = (CIRC * (1 - Math.max(0.02, f))).toFixed(2);
    tweenCount(rs, v);
  });
  const sl = $('#statusLine');
  sl.className = `status-line ${d.status}`;
  $('#statusText').textContent = { building: 'Building live', paused: 'Paused', complete: 'Complete' }[d.status] || 'Building';
  $('#updated').textContent = d.updated_at ? `Updated ${d.updated_at}` : '';
}
async function fetchProgress() {
  try {
    const r = await fetch(`progress.json?t=${Date.now()}`, { cache: 'no-store' });
    if (!r.ok) return;
    applyProgress(await r.json());
  } catch (_) { /* keep last values */ }
}
new IntersectionObserver(es => {
  if (es[0].isIntersecting && !buildVisible) { buildVisible = true; if (lastData) applyProgress(lastData); }
}, { threshold: 0.25 }).observe($('#build'));
fetchProgress(); setInterval(fetchProgress, 20000);

/* ------------------------------------------------------------------ reveals */
const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { const t = e.target; t.classList.add('in'); io.unobserve(t); if (t.classList.contains('reveal-card')) setTimeout(() => { t.style.transitionDelay = ''; }, 1400); } }), { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
document.querySelectorAll('.reveal, .reveal-card').forEach(el => reduced ? el.classList.add('in') : io.observe(el));
window.__showcase.ready = true;
