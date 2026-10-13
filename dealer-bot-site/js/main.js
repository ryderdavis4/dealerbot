// Dealer Bot — site interactions (no dependencies). three.js is loaded lazily by hero.js.
import { DEMOS, clearDemoTimers, initDemos, loadRivalPrices } from './demos.js';
import { sample } from './keyframes.js';

const root = document.documentElement;
root.classList.add('js');

const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)');
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

/* ---------------- Spring easing (CSS linear()) ---------------- */
function springEasing({ stiffness = 170, damping = 19, mass = 1 } = {}) {
  const dt = 1 / 120, pts = [];
  let x = 0, v = 0, t = 0;
  while (t < 2.5) {
    const a = (-stiffness * (x - 1) - damping * v) / mass;
    v += a * dt; x += v * dt; t += dt;
    pts.push(x);
    if (t > 0.3 && Math.abs(x - 1) < 0.001 && Math.abs(v) < 0.01) break;
  }
  const step = Math.max(1, Math.floor(pts.length / 48));
  const sampled = pts.filter((_, i) => i % step === 0).map(p => +p.toFixed(4));
  sampled.push(1);
  return { easing: `linear(0, ${sampled.join(', ')})`, duration: Math.round(t * 1000) };
}
const supportsLinear = CSS.supports('animation-timing-function', 'linear(0, 1)');
const SPRING = supportsLinear ? springEasing() : { easing: 'cubic-bezier(.2, 1.1, .3, 1)', duration: 650 };

/* ---------------- Scroll reveals ---------------- */
function initReveals() {
  const els = $$('.reveal');
  // stagger siblings in grids
  $$('.cards > li, .steps > li, .team > li').forEach((el) => {
    const idx = [...el.parentElement.children].indexOf(el);
    el.style.setProperty('--d', `${Math.min(idx, 8) * 70}ms`);
  });
  if (!('IntersectionObserver' in window) || reduceMotion.matches) {
    els.forEach(el => el.classList.add('is-in'));
    return;
  }
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (e.isIntersecting) { e.target.classList.add('is-in'); io.unobserve(e.target); }
    }
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 });
  els.forEach(el => io.observe(el));
}

/* ---------------- 3D tilt ---------------- */
function attachTilt(el, target = el, max = 10) {
  if (!finePointer.matches || reduceMotion.matches) return;
  let raf = 0;
  el.addEventListener('pointerenter', () => el.classList.add('is-tracking'));
  el.addEventListener('pointermove', (e) => {
    const r = el.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      target.style.setProperty('--ry', `${((px - 0.5) * 2 * max).toFixed(2)}deg`);
      target.style.setProperty('--rx', `${((0.5 - py) * 2 * max).toFixed(2)}deg`);
      target.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
      target.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
    });
  });
  el.addEventListener('pointerleave', () => {
    cancelAnimationFrame(raf);
    el.classList.remove('is-tracking');
    target.style.setProperty('--rx', '0deg');
    target.style.setProperty('--ry', '0deg');
  });
}

/* ---------------- Feature cards → expanded panel ---------------- */
const CARD_DETAILS = {
  lead: {
    title: 'Instant lead response',
    lede: 'The first dealer to answer usually gets the conversation. Dealer Bot replies to every new lead in moments, at 2 p.m. or 2 a.m.',
  },
  price: {
    title: 'Competitor price tracking',
    lede: 'Chevy vs Chevy. Cadillac vs Cadillac. Competitor Intel compares your units against comparable listings at same-brand dealers nearby.',
  },
  drop: {
    title: 'Price-drop alerts',
    lede: 'When you lower a price, the shoppers who asked about that vehicle, or one like it, hear about it first.',
  },
  follow: {
    title: 'Automated follow-up',
    lede: 'Most leads need more than one touch. Dealer Bot keeps the conversation going without anyone having to remember to.',
  },
  approve: {
    title: 'Approval queue',
    lede: 'You stay in control. Nothing leaves the building without your say.',
  },
  convert: {
    title: 'Conversion bot',
    lede: 'The closer of the team. When a lead is engaged, the Conversion bot turns interest into a booked appointment.',
  },
};

function initPanel() {
  const layer = $('#panel-layer'), panel = $('#panel'), content = $('#panel-content');
  let origin = null, anim = null, closing = false;

  const render = (card) => {
    const d = CARD_DETAILS[card.dataset.card];
    clearDemoTimers();
    const iconEl = $(`.card[data-card="${card.dataset.card}"] .icon`);
    const icon = iconEl ? iconEl.outerHTML : '';
    content.innerHTML = `<div class="panel__inner">${icon}
      <h3 id="panel-title">${d.title}</h3>
      <p class="panel__lede">${d.lede}</p>
      <section class="mini" aria-label="Interactive example: ${d.title}" data-demo data-testid="demo-${card.dataset.card}"></section>
      <div class="panel__cta"><a class="btn" href="#demo" data-close-nav>Book a demo</a>
      <span class="placeholder">Try the example above: it runs on simulated data for a fictional store.</span></div></div>`;
    DEMOS[card.dataset.card]?.($('[data-demo]', content));
    panel.dataset.open = card.dataset.card;
  };

  const open = (card) => {
    if (!CARD_DETAILS[card.dataset.card]) return;
    if (!layer.hidden && !closing) return swap(card);
    origin = card;
    render(card);
    layer.hidden = false;
    document.body.classList.add('panel-open');
    window.dispatchEvent(new CustomEvent('dealerbot:panel', { detail: true }));
    // FLIP: start at the card's rect, spring to the panel's natural rect
    const from = card.getBoundingClientRect();
    const to = panel.getBoundingClientRect();
    card.style.visibility = 'hidden';
    requestAnimationFrame(() => layer.classList.add('is-open'));
    if (!reduceMotion.matches) {
      const sx = from.width / to.width, sy = from.height / to.height;
      anim?.cancel();
      anim = panel.animate([
        { transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${sx}, ${sy})`, borderRadius: '22px' },
        { transform: 'none', borderRadius: '28px' },
      ], { duration: SPRING.duration, easing: SPRING.easing });
    }
    $('.panel__close', panel).focus({ preventScroll: true });
  };

  // Switch the open panel to another card (used by the connected mini-demo flow).
  const swap = (card) => {
    if (origin) origin.style.visibility = '';
    origin = card; card.style.visibility = 'hidden';
    render(card);
    panel.scrollTop = 0;
    $('.panel__inner', content).style.transition = 'none';
    if (!reduceMotion.matches) {
      anim?.cancel();
      anim = panel.animate([
        { transform: 'translateY(18px) scale(.97)', opacity: 0.4 },
        { transform: 'none', opacity: 1 },
      ], { duration: SPRING.duration, easing: SPRING.easing });
    }
    $('.panel__close', panel).focus({ preventScroll: true });
  };
  initDemos({ open: (key) => { const c = $(`.card[data-card="${key}"]`); if (c) open(c); } });
  loadRivalPrices(); // warm the price data so the table renders instantly

  const close = () => {
    if (layer.hidden || closing) return;
    closing = true;
    layer.classList.remove('is-open');
    clearDemoTimers();
    const done = () => {
      layer.hidden = true; closing = false;
      document.body.classList.remove('panel-open');
      window.dispatchEvent(new CustomEvent('dealerbot:panel', { detail: false }));
      if (origin) { origin.style.visibility = ''; origin.focus({ preventScroll: true }); }
    };
    if (reduceMotion.matches || !origin) return done();
    const from = panel.getBoundingClientRect();
    const to = origin.getBoundingClientRect();
    anim?.cancel();
    anim = panel.animate([
      { transform: 'none', opacity: 1 },
      { transform: `translate(${to.left - from.left}px, ${to.top - from.top}px) scale(${to.width / from.width}, ${to.height / from.height})`, opacity: 0.6 },
    ], { duration: 380, easing: 'cubic-bezier(.4, 0, .2, 1)', fill: 'forwards' });
    anim.onfinish = () => { anim.cancel(); done(); };
  };

  $$('.card').forEach(card => attachTilt(card, card, 9));
  $$('[data-card]').forEach(card => card.addEventListener('click', () => open(card)));
  layer.addEventListener('click', (e) => {
    if (e.target.closest('[data-close]')) close();
    if (e.target.closest('[data-close-nav]')) close();
  });
  document.addEventListener('keydown', (e) => {
    if (layer.hidden) return;
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    if (e.key === 'Tab') { // simple focus trap
      const f = $$('a[href], button:not([disabled]), textarea, [tabindex="0"]', panel).filter(el => el.offsetParent !== null);
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
}

/* ---------------- Team ---------------- */
const TEAM = [
  ['Customer Psychology', 'CP', 'Reads intent and hesitation in each conversation to shape the right next message.'],
  ['Marketing', 'Mk', 'Plans campaigns around your inventory, incentives, and the season.'],
  ['CMO', 'CM', 'Sets strategy and priorities for the whole team, and keeps everyone pointed at appointments.'],
  ['Competitor Intel', 'CI', 'Watches same-brand competitors: Chevy vs Chevy, Cadillac vs Cadillac.'],
  ['Search Engine', 'SE', 'Keeps your inventory and pages discoverable when shoppers search.'],
  ['Outbound Sales', 'OS', 'Reaches back out to aged leads and past customers at the right moment.'],
  ['Content Strategy', 'CS', 'Decides what to publish, where, and when.'],
  ['Copywriting', 'Cw', 'Writes the emails, texts, and listing copy in your dealership\u2019s voice.'],
  ['Creative Director', 'CD', 'Keeps visuals and tone consistent with your brand.'],
  ['Social Media', 'SM', 'Drafts and schedules posts for your social channels.'],
  ['Distributor', 'Di', 'Delivers every approved message to the right channel at the right time.'],
  ['Analytics', 'An', 'Tracks what\u2019s working and reports it in plain language.'],
  ['CRO', 'CR', 'Tests and improves the pages and messages that turn visitors into leads.'],
  ['Conversion', '\u2713', 'The closer. Turns engaged leads into booked appointments.', true],
];

function initTeam() {
  const grid = $('#team-grid');
  grid.innerHTML = TEAM.map(([role, mono, desc, closer]) => `
    <li class="reveal${closer ? ' is-closer' : ''}">
      <button class="member${closer ? ' member--closer' : ''}" type="button" aria-pressed="false" aria-label="${role}${closer ? ' bot' : ' specialist'}: show details">
        <span class="member__inner">
          <span class="member__face member__face--front">
            <span class="member__mono" aria-hidden="true">${mono}</span>
            <span><span class="member__role">${role}</span><span class="member__kind">${closer ? 'Conversion bot · the closer' : 'AI specialist'}</span>${closer ? `<span class="member__lede">Every specialist feeds this one: engaged leads become booked appointments.</span>` : ''}</span>
          </span>
          <span class="member__face member__face--back">
            <span class="member__desc">${desc}</span>
            <span class="member__hint" aria-hidden="true">Tap to flip back</span>
          </span>
        </span>
      </button>
    </li>`).join('');
  $$('.member', grid).forEach(btn => {
    attachTilt(btn, btn.querySelector('.member__inner'), 12);
    btn.addEventListener('click', () => {
      const on = btn.getAttribute('aria-pressed') !== 'true';
      btn.setAttribute('aria-pressed', String(on));
      btn.setAttribute('aria-label', `${btn.querySelector('.member__role').textContent}: ${on ? 'hide' : 'show'} details`);
    });
  });
}

/* ---------------- Demo form ---------------- */
const STORAGE_KEY = 'dealerbot.demoRequests';
function initForm() {
  const form = $('#demo-form'), err = $('#form-error'), ok = $('#form-success');
  const emailRe = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form).entries());
    for (const k in data) data[k] = String(data[k]).trim();
    const problems = [];
    const mark = (name, bad) => form.elements[name].setAttribute('aria-invalid', bad ? 'true' : 'false');
    mark('name', !data.name); if (!data.name) problems.push('your name');
    mark('dealership', !data.dealership); if (!data.dealership) problems.push('your dealership');
    const emailBad = !emailRe.test(data.email); mark('email', emailBad); if (emailBad) problems.push('a valid email');
    if (problems.length) {
      err.textContent = `Please add ${problems.join(', ').replace(/, ([^,]*)$/, ' and $1')}.`;
      err.hidden = false;
      form.querySelector('[aria-invalid="true"]')?.focus();
      return;
    }
    err.hidden = true;

    const record = { ...data, submittedAt: new Date().toISOString(), source: 'marketing-site' };
    // Stored on the server (store-only: nothing is emailed). Local copy kept as a fallback.
    let saved = false;
    try {
      const r = await fetch('api/v1/demo-requests', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: data.name, dealership: data.dealership, email: data.email, message: data.message || '', source: 'marketing-site' }) });
      saved = r.ok;
    } catch { /* offline: fall back to the local copy below */ }
    try {
      const list = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
      list.push(record);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
    } catch { /* storage unavailable (private mode) — still show success */ }

    $('#success-name').textContent = data.name ? `, ${data.name.split(' ')[0]}` : '';
    const sp = ok.querySelector('p'); if (sp && saved) sp.innerHTML = 'Thanks<span id="success-name">' + (data.name ? ', ' + escHtml(data.name.split(' ')[0]) : '') + '</span>. Your request is saved and Ryder will follow up personally. Nothing was emailed automatically.';
    form.hidden = true; ok.hidden = false; ok.focus();
  });
  $('#form-reset').addEventListener('click', () => {
    form.reset(); ok.hidden = true; form.hidden = false;
    $$('[aria-invalid]', form).forEach(i => i.removeAttribute('aria-invalid'));
    form.elements.name.focus();
  });
}

/* ---------------- Utilities ---------------- */
const clamp01 = (v) => Math.min(1, Math.max(0, v));
const smooth01 = (v) => { v = clamp01(v); return v * v * (3 - 2 * v); };
const escHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ---------------- Story: one pinned 3D stage, scroll-scrubbed chapters ---------------- */
const story = { hero: null, t: 0, target: 0, covered: false, visible: true, raf: 0, last: 0 };

function initStory() {
  const el = $('#story'), pin = $('.story__pin', el), chapters = $$('.chapter', el);
  const rail = $('[data-rail]'), progressBar = $('.nav__progress');
  const N = chapters.length, LAST = N - 1;
  const on = () => root.classList.contains('story-on');
  const HOLD = 0.6;                       // extra scroll after the last chapter (matches CSS: 514svh = 100 + (4 + .6) * 90)
  let step = 1, top = 0, docMax = 1;
  const measure = () => {
    const vh = window.innerHeight;
    step = Math.max(1, (el.offsetHeight - pin.offsetHeight) / (LAST + HOLD));
    top = el.getBoundingClientRect().top + window.scrollY;
    docMax = Math.max(1, document.documentElement.scrollHeight - vh);
  };

  // chapter rail (also the keyboard route to every chapter)
  rail.innerHTML = chapters.map((c, i) => `<button type="button" class="rail__dot" data-i="${i}" aria-label="${escHtml(c.dataset.label)}"><span></span></button>`).join('');
  const dots = $$('.rail__dot', rail);
  const goto = (i) => {
    if (!on()) { chapters[i].scrollIntoView({ behavior: reduceMotion.matches ? 'auto' : 'smooth', block: 'start' }); return; }
    measure();
    window.scrollTo({ top: top + i * step + 1, behavior: reduceMotion.matches ? 'auto' : 'smooth' });
  };
  rail.addEventListener('click', (e) => { const b = e.target.closest('.rail__dot'); if (b) goto(+b.dataset.i); });
  $$('[data-story-go]').forEach(a => a.addEventListener('click', (e) => { e.preventDefault(); goto(+a.dataset.storyGo); }));
  // keyboard: focusing something inside an off-screen chapter scrolls the story to it
  el.addEventListener('focusin', (e) => {
    if (!on()) return;
    const ch = e.target.closest('.chapter'); if (!ch) return;
    const i = chapters.indexOf(ch);
    if (Math.abs(story.t - i) > 0.35) { measure(); window.scrollTo({ top: top + i * step + 1, behavior: 'auto' }); }
  });

  const cache = new Array(N).fill(null);
  function applyChapters(t) {
    if (!on()) return;
    for (let i = 0; i < N; i++) {
      const d = t - i;
      const c = chapters[i];
      if (Math.abs(d) > 1.05) { if (cache[i] !== 'off') { c.style.setProperty('--o', '0'); c.dataset.off = ''; cache[i] = 'off'; } continue; }
      const fin = i === 0 ? 1 : smooth01((d + 0.62) / 0.34);
      const fout = i === LAST ? 1 : 1 - smooth01((d - 0.3) / 0.34);
      const o = fin * fout;
      c.style.setProperty('--cd', (Math.max(-1, Math.min(1, d))).toFixed(3));
      c.style.setProperty('--o', o.toFixed(3));
      if (o < 0.06) c.dataset.off = ''; else delete c.dataset.off;
      cache[i] = 'on';
    }
    const active = Math.round(Math.min(LAST, Math.max(0, t)));
    dots.forEach((b, i) => { if (i === active) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
    rail.classList.toggle('is-light', false);
    el.style.setProperty('--t', t.toFixed(3));
    el.style.setProperty('--ho', String(1 - smooth01(t / 0.6)));
  }

  function frame(now) {
    story.raf = 0;
    const dt = Math.min(0.05, Math.max(0.001, (now - story.last) / 1000)); story.last = now;
    const y = window.scrollY;
    if (progressBar) progressBar.style.transform = `scaleX(${clamp01(y / docMax).toFixed(4)})`;
    if (on()) {
      story.target = Math.min(LAST, Math.max(0, (y - top) / step));
      const k = 1 - Math.exp(-dt * 7.5);                     // critically-damped-ish follow: smooth easing on every scroll
      story.t += (story.target - story.t) * k;
      if (Math.abs(story.target - story.t) < 0.0004) story.t = story.target;
      applyChapters(story.t);
      if (story.hero && story.visible && !story.covered && !document.hidden) { story.hero.update(story.t, dt); story.hero.render(); }
    }
    miscScroll(y);
    // keep animating while the story is on screen (idle motion) or still easing
    if (on() && story.visible && !story.covered && !document.hidden) story.raf = requestAnimationFrame(frame);
  }
  const kick = () => { if (!story.raf) { story.last = performance.now(); story.raf = requestAnimationFrame(frame); } };
  story.kick = kick;

  const onScrollOrResize = () => kick();
  window.addEventListener('scroll', onScrollOrResize, { passive: true });
  window.addEventListener('resize', () => { measure(); kick(); }, { passive: true });
  document.addEventListener('visibilitychange', kick);
  window.addEventListener('dealerbot:panel', (e) => { story.covered = !!e.detail; kick(); });
  new IntersectionObserver(([e]) => { story.visible = e.isIntersecting; kick(); }, { rootMargin: '10% 0px 10% 0px' }).observe(el);
  if ('ResizeObserver' in window) new ResizeObserver(() => { measure(); kick(); }).observe(document.body);
  measure();
  story.t = story.target = on() ? Math.min(LAST, Math.max(0, (window.scrollY - top) / step)) : 0;
  applyChapters(story.t);
  kick();
  story.measure = measure;
}

/* ---------------- Scroll-linked bits outside the story (statement words, step line, nav spy) ---------------- */
const progressEls = [];
function miscScroll() {
  const vh = window.innerHeight;
  for (const p of progressEls) {
    const r = p.el.getBoundingClientRect();
    if (r.bottom < -50 || r.top > vh + 50) continue;
    const v = clamp01((vh * p.from - r.top) / (vh * (p.from - p.to) + r.height * p.h));
    p.el.style.setProperty('--sp', v.toFixed(3));
  }
}
function initProgress() {
  const add = (sel, from, to, h) => { const el = $(sel); if (el) progressEls.push({ el, from, to, h }); };
  add('.statement', 0.9, 0.35, 0.3);
  add('.steps', 0.85, 0.4, 0.4);
}
function initSpy() {
  const links = new Map($$('[data-spy]').map(a => [a.dataset.spy, a]));
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const a = links.get(e.target.id); if (!a) continue;
      if (e.isIntersecting) { links.forEach(l => l.removeAttribute('aria-current')); a.setAttribute('aria-current', 'true'); }
      else a.removeAttribute('aria-current');
    }
  }, { rootMargin: '-45% 0px -50% 0px' });
  links.forEach((_, id) => { const s = document.getElementById(id); if (s) io.observe(s); });
}

/* ---------------- Magnetic buttons (fine pointer only) ---------------- */
function initMagnetic() {
  if (!finePointer.matches || reduceMotion.matches) return;
  $$('.chapter .btn, .hero__ctas .btn, .demo .btn').forEach((b) => {
    b.addEventListener('pointermove', (e) => {
      const r = b.getBoundingClientRect();
      const x = (e.clientX - (r.left + r.width / 2)) / r.width, y = (e.clientY - (r.top + r.height / 2)) / r.height;
      b.style.translate = `${(x * 8).toFixed(1)}px ${(y * 6).toFixed(1)}px`;
    });
    b.addEventListener('pointerleave', () => { b.style.translate = ''; });
  });
}

/* ---------------- Real price card in the price chapter ---------------- */
async function initPriceCard() {
  const box = $('[data-price-card]'); if (!box) return;
  let data; try { data = await loadRivalPrices(); } catch { return; }
  if (!data || !data.rows || !data.rows.length) return;
  const money = (n) => '$' + Number(n).toLocaleString('en-US');
  const rows = [...data.rows].sort((x, y) => Math.abs(y.a - y.b) - Math.abs(x.a - x.b)).slice(0, 3);
  const line = rows.map((r) => {
    const d = r.a - r.b, lowerName = d > 0 ? data.bName : data.aName;
    return `<li class="prow">
      <span class="prow__name">${escHtml(r.model)}</span>
      <span class="prow__p${d < 0 ? ' is-low' : ''}"><small>${escHtml(data.aName)}</small>${money(r.a)}</span>
      <span class="prow__p${d > 0 ? ' is-low' : ''}"><small>${escHtml(data.bName)}</small>${money(r.b)}</span>
      <span class="prow__gap">${d === 0 ? 'Same price' : `${escHtml(lowerName)} ${money(Math.abs(d))} lower`}</span></li>`;
  }).join('');
  box.innerHTML = `<p class="pcard__head" data-testid="story-price-label"><i aria-hidden="true"></i>${data.real ? 'Real advertised prices' : 'Example · simulated'}<span> · ${escHtml(data.captured || '')}</span></p>
    <ul class="pcard__rows">${line}</ul>
    <p class="pcard__foot">${data.real
      ? `Read from each dealer’s public site, ${escHtml(data.captured)}. Fee-inclusive; conditional rebates excluded; equipment can differ. The ${rows.length} largest gaps of ${data.rows.length} pairs.`
      : 'Example values, not real prices.'}</p>`;
  box.hidden = false;
}

/* ---------------- Hero (lazy WebGL) ---------------- */
function toStatic(reason) {
  root.classList.remove('story-on'); root.classList.add('story-static');
  if (reason) console.info('[story] static layout:', reason);
  story.hero = null; story.kick?.();
}
function initHero() {
  const canvas = $('#hero-canvas'), stage = $('.story__stage');
  if (!root.classList.contains('story-on')) return;      // static layout: CSS/SVG car only
  const hasGL = (() => { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch { return false; } })();
  if (!hasGL) return toStatic('no WebGL');
  const start = () => import('./hero.js')
    .then(m => { story.hero = m.createHero({ canvas, stage, onReady: () => { root.classList.add('is-3d'); story.kick?.(); }, onLost: () => { root.classList.remove('is-3d'); toStatic('webgl context lost'); } }); story.kick?.(); })
    .catch(err => { console.warn('[hero] WebGL disabled, using static layout:', err); toStatic('init failed'); });
  const idle = window.requestIdleCallback || ((cb) => setTimeout(cb, 120));
  requestAnimationFrame(() => requestAnimationFrame(() => idle(start, { timeout: 800 })));
}

// In the static layout, chapters reveal on scroll like the rest of the page.
if (!root.classList.contains('story-on')) $$('.chapter:not(.hero) .chapter__copy > *').forEach(n => n.classList.add('reveal'));

$('#year').textContent = new Date().getFullYear();
initTeam();     // render team first so its cards get reveal + tilt
initReveals();
initPanel();
initForm();
initStory();
initProgress();
initSpy();
initMagnetic();
initPriceCard();
initHero();
