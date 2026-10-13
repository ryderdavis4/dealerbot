// Dealer Bot — interactive mini-demos shown inside the expanded feature panels.
// All data is EXAMPLE / SIMULATED with fictional names, except the one real price noted in REAL_TRAX.
const LABEL = '<p class="mini__label">Example · simulated · names fictional</p>';
// The only real price on the site (read from the dealer's website on Sep 28, 2026).
const REAL_TRAX = { vehicle: '2026 Chevy Trax LS', dealer: 'A nearby Chevrolet dealer', msrp: '$23,790', advertised: '$22,532', readOn: 'Sep 28, 2026' };

// Navigation hook supplied by main.js so demos can open each other's panels (connected flow).
let nav = { open: () => {} };
export function initDemos(hooks) { nav = { ...nav, ...hooks }; }

// Shared state for the connected flow: price match → approval queue → sent → book test drive.
const flow = { drafts: null, booking: null, lastAdded: null, matched: new Set() };

// Tomorrow's date, used for the test-drive slots.
function tomorrow() { const d = new Date(); d.setDate(d.getDate() + 1); return d; }
const fmtDay = (d, o) => d.toLocaleDateString('en-US', o);

const timers = new Set();
const later = (fn, ms) => { const id = setTimeout(() => { timers.delete(id); fn(); }, ms); timers.add(id); return id; };
export function clearDemoTimers() { timers.forEach(clearTimeout); timers.clear(); }
const $ = (s, el) => el.querySelector(s);
const $$ = (s, el) => [...el.querySelectorAll(s)];
const reduce = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const T = (ms) => (reduce() ? 0 : ms);
const money = (n) => '$' + n.toLocaleString('en-US');

function countTo(el, from, to, ms = 700) {
  if (reduce()) { el.textContent = money(to); return; }
  const t0 = performance.now();
  const step = (now) => {
    const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = money(Math.round(from + (to - from) * e));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* 1) Instant lead response */
function lead(root) {
  root.innerHTML = `${LABEL}
    <div class="mini__bar"><button class="dbtn" data-act="lead" data-testid="simulate-lead-btn">Simulate a new lead</button><button class="dbtn dbtn--ghost" data-act="reset" data-testid="reset-btn" hidden>Reset</button></div>
    <div class="mini__stage" data-stage aria-live="polite"><p class="mini__empty">Inbox is quiet. Click “Simulate a new lead”.</p></div>
    <p class="mini__foot">Trax LS pricing is real: ${REAL_TRAX.dealer}'s advertised price, read from the dealer's site on ${REAL_TRAX.readOn}. The lead, names, and timing are example data.</p>`;
  const stage = $('[data-stage]', root), btn = $('[data-act=lead]', root), reset = $('[data-act=reset]', root);
  btn.addEventListener('click', () => {
    btn.disabled = true; reset.hidden = false;
    stage.innerHTML = `
      <article class="msg msg--lead pop">
        <header><span class="tag">New lead</span><span class="msg__meta">9:02 PM · Website form</span></header>
        <p class="msg__who">Jordan Reyes</p>
        <p>Hi, is the ${REAL_TRAX.vehicle} still available? Could I see it Saturday morning?</p>
      </article>
      <div class="typing pop" data-typing><span class="bot-chip">Dealer Bot</span> drafting reply <i></i><i></i><i></i></div>`;
    later(() => {
      $('[data-typing]', stage).remove();
      stage.insertAdjacentHTML('beforeend', `
        <article class="msg msg--bot pop" data-draft>
          <header><span class="tag tag--draft">Draft · needs approval</span><span class="msg__meta">9:02 PM</span></header>
          <p>Hi Jordan, thanks for reaching out! Yes, the ${REAL_TRAX.vehicle} is available. It's advertised at <strong>${REAL_TRAX.advertised}</strong> (MSRP ${REAL_TRAX.msrp}). Saturday morning works. Would 10:00 or 11:30 AM be better for a test drive?</p>
          <div class="msg__actions"><button class="dbtn" data-act="send" data-testid="lead-approve-send-btn">Approve &amp; send</button></div>
        </article>`);
      $('[data-act=send]', stage).addEventListener('click', (e) => {
        const d = $('[data-draft]', stage);
        e.currentTarget.replaceWith(Object.assign(document.createElement('span'), { className: 'status status--ok pop', textContent: 'Sent · 0:38 after lead' }));
        $('.tag', d).textContent = 'Sent'; $('.tag', d).className = 'tag tag--sent';
        d.classList.add('is-sent');
      });
    }, T(1400));
  });
  reset.addEventListener('click', () => { clearDemoTimers(); lead(root); });
}

/* 2) Competitor price tracking: Stevens Creek vs Fremont, same brand only */
// Example fallback, used until data/rival_prices.json has real rows. Never shown under real dealer names.
const EXAMPLE_ROWS = [
  { id: 'eq', brand: 'Chevrolet', model: '2026 Chevy Equinox LT', a: 31995, b: 31450 },
  { id: 'si', brand: 'Chevrolet', model: '2026 Chevy Silverado 1500 LT', a: 52870, b: 53400 },
  { id: 'tv', brand: 'Chevrolet', model: '2025 Chevy Traverse LT', a: 44250, b: 43180 },
  { id: 'xt', brand: 'Cadillac', model: '2026 Cadillac XT5 Premium Luxury', a: 49990, b: 48875 },
  { id: 'ly', brand: 'Cadillac', model: '2026 Cadillac Lyriq Tech', a: 58590, b: 58990 },
];
let priceData = null; // { real, captured, aName, bName, rows }

const toNum = (v) => { if (v == null) return null; if (typeof v === 'object') v = v.advertised ?? v.advertised_price ?? v.price ?? v.sale_price ?? v.internet_price ?? null;
  if (v == null) return null; const n = typeof v === 'number' ? v : parseFloat(String(v).replace(/[^0-9.]/g, '')); return Number.isFinite(n) && n > 1000 ? Math.round(n) : null; };
const brandOf = (r, model) => r.brand || r.make || (/cadillac/i.test(model) ? 'Cadillac' : /chev/i.test(model) ? 'Chevrolet' : '');
const pick = (o, re) => { const k = Object.keys(o).find(k => re.test(k)); return k ? o[k] : undefined; };

// Accepts several reasonable shapes: paired rows ({model, stevens_creek, fremont}) or flat listings ({dealer, model, price}).
function normalizeRivalData(json) {
  const list = Array.isArray(json) ? json : (json.rows || json.pairs || json.comparisons || json.items || json.prices || json.vehicles || json.data || []);
  const captured = Array.isArray(json) ? null : (json.captured_at_pt || json.captured_at || json.capturedAt || json.captured || json.fetched_at || json.generated_at || json.as_of || json.timestamp || null);
  const rows = [];
  const flat = list.filter(r => r && (r.dealer || r.store) && (r.price != null || r.advertised != null || r.advertised_price != null));
  if (flat.length) {
    const groups = new Map();
    for (const r of flat) {
      const model = r.model || r.vehicle || r.name || r.title; if (!model) continue;
      const key = (r.pair || r.match_key || model).toString().toLowerCase();
      const g = groups.get(key) || { model, brand: brandOf(r, model) };
      const d = String(r.dealer || r.store);
      if (/stevens/i.test(d)) { g.a = toNum(r.advertised ?? r.advertised_price ?? r.price); g.aUrl = r.url; }
      else if (/fremont/i.test(d)) { g.b = toNum(r.advertised ?? r.advertised_price ?? r.price); g.bUrl = r.url; }
      groups.set(key, g);
    }
    groups.forEach(g => rows.push(g));
  } else {
    for (const r of list) {
      if (!r) continue;
      const model = (r.year && r.model) ? [r.year, r.brand || r.make, r.model, r.trim].filter(Boolean).join(' ')
        : (r.model || r.vehicle || r.name || r.title);
      const sa = pick(r, /stevens/i), sb = pick(r, /fremont/i);
      const a = toNum(sa), b = toNum(sb);
      if (model && (a || b)) rows.push({ model, brand: brandOf(r, model), a, b, aUrl: sa?.url, bUrl: sb?.url, aDealer: sa?.dealer, bDealer: sb?.dealer,
        exact: r.difference_msrp === 0 || (sa?.msrp && sa?.msrp === sb?.msrp) });
    }
  }
  const good = rows.filter(r => r.a && r.b && r.brand);
  good.forEach((r, i) => { r.id = 'r' + i; });
  good.sort((x, y) => x.brand.localeCompare(y.brand) * -1); // Chevrolet first, then Cadillac; file order within brand (stable sort)
  return { rows: good, captured };
}

function fmtCaptured(c) {
  if (!c) return 'time not recorded';
  const m = String(c).match(/^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)(?::\d\d)?\s*PT$/); // already Pacific
  if (m) {
    const [, y, mo, da, h, mi] = m.map(Number);
    const mon = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][mo - 1];
    return `${mon} ${da}, ${y}, ${((h + 11) % 12) + 1}:${String(mi).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'} PT`;
  }
  let d;
  if (/^\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?$/.test(c)) d = new Date(c.replace(' ', 'T') + '-05:00'); // no zone: box-local (Central, CDT)
  else d = new Date(c);
  if (isNaN(d)) return String(c);
  return d.toLocaleString('en-US', { timeZone: 'America/Los_Angeles', month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' PT';
}

export async function loadRivalPrices() {
  if (priceData) return priceData;
  try {
    const res = await fetch('data/rival_prices.json', { cache: 'no-store' });
    if (res.ok) {
      const json = await res.json();
      const n = normalizeRivalData(json);
      if (n.rows.length) {
        const notes = Array.isArray(json.notes) ? json.notes.join(' ') : '';
        priceData = { real: true, captured: fmtCaptured(n.captured), aName: 'Stevens Creek', bName: 'Fremont', rows: n.rows,
          source: 'Advertised prices incl. dealer fees, read from each dealer\u2019s public site Sep 28, 2026, ~8:45 PM CT. Conditional rebates excluded. Trims matched by name; equipment can differ.' };
        return priceData;
      }
    }
  } catch { /* fall through to example data */ }
  priceData = { real: false, aName: 'Your store (example)', bName: 'Nearby same-brand dealer (example)', rows: EXAMPLE_ROWS };
  return priceData;
}

function matchDraft(r, data) {
  const shopper = 'Taylor R.';
  // The more expensive store is "your store" for the match.
  const aName = r.aDealer || data.aName, bName = r.bDealer || data.bName;
  const yoursIsA = r.a >= r.b;
  const store = yoursIsA ? aName : bName, rival = yoursIsA ? bName : aName;
  const from = Math.max(r.a, r.b), to = Math.min(r.a, r.b);
  return {
    id: 'pm-' + r.id, kind: 'pricematch', vehicle: r.model, shopper,
    to: `${store} manager → ${shopper}`, type: 'Price match · manager approval',
    text: `${store}: match ${rival}'s ${r.model} at ${money(to)} (currently ${money(from)}, −${money(from - to)}). If approved, ${shopper} (viewed this unit) gets: “Good news, the ${r.model} you looked at is now ${money(to)}. Want to take it for a drive?”`,
  };
}

async function price(root) {
  root.innerHTML = `${LABEL}<p class="mini__empty">Loading prices…</p>`;
  const data = await loadRivalPrices();
  if (!root.isConnected) return;
  const cell = (v, url) => url && /^https:\/\//.test(url) ? `<a class="plink" href="${url}" target="_blank" rel="noopener">${money(v)}</a>` : money(v);
  const filterLabel = data.real ? 'Show gaps of $1,000+' : 'Show units priced above market';
  const brandLabel = (r) => data.real && r.aDealer && r.bDealer ? `${r.aDealer} vs ${r.bDealer}` : (/cadillac/i.test(r.brand) ? 'Cadillac vs Cadillac' : 'Chevy vs Chevy');
  let lastBrand = '';
  const body = data.rows.map(r => {
    const d = r.a - r.b, head = r.brand !== lastBrand ? `<tr class="ptable__group"><th colspan="5" scope="colgroup">${brandLabel(r)}</th></tr>` : '';
    lastBrand = r.brand;
    const done = flow.matched.has('pm-' + r.id);
    const cheaper = d > 0 ? 'b' : d < 0 ? 'a' : '';
    const flag = (side) => cheaper === side ? ' is-cheaper' : '';
    const gap = data.real
      ? (d === 0 ? 'Same price' : `${money(Math.abs(d))} <span class="gap__who">${d > 0 ? data.bName : data.aName} lower</span>`)
      : `${d > 0 ? '+' : d < 0 ? '−' : ''}${money(Math.abs(d))}`;
    const big = data.real ? Math.abs(d) >= 1000 : d > 0;
    return `${head}<tr data-id="${r.id}" class="${big ? 'is-above' : ''}">
      <td><span class="ptable__name">${r.model}</span>${r.exact ? '<span class="exact" data-testid="exact-match">Exact match (same MSRP)</span>' : ''}</td>
      <td data-label="${data.aName}" class="pcell${flag('a')}">${cell(r.a, r.aUrl)}</td><td data-label="${data.bName}" class="pcell${flag('b')}">${cell(r.b, r.bUrl)}</td>
      <td class="gap ${data.real ? '' : d > 0 ? 'up' : 'down'}">${gap}</td>
      <td><button class="dbtn dbtn--sm${done ? '' : ' dbtn--ghost'}" data-testid="price-match-btn" data-row="${r.id}" ${done ? 'disabled' : ''}>${done ? 'Added ✓' : 'Send price-match draft'}</button></td></tr>`;
  }).join('');
  const label = data.real ? '<p class="mini__label">Prices real · shoppers &amp; messages: Example · simulated</p>' : LABEL;
  root.innerHTML = `${label}
    <div class="mini__bar mini__bar--between"><p class="source ${data.real ? 'source--real' : ''}" data-testid="price-source">${data.real
      ? data.source
      : 'Example values, not real prices. Live Stevens Creek vs Fremont prices will appear here once captured.'}</p>
      <button class="dbtn dbtn--sm dbtn--ghost" data-act="filter" data-testid="filter-above-btn" aria-pressed="false">${filterLabel}</button></div>
    <div class="table-wrap"><table class="ptable">
      <thead><tr><th scope="col">Vehicle</th><th scope="col">${data.aName}</th><th scope="col">${data.bName}</th><th scope="col">${data.real ? 'Gap' : 'Diff'}</th><th scope="col"><span class="sr-only">Action</span></th></tr></thead>
      <tbody>${body}</tbody></table></div>
    <div class="flow-confirm" data-confirm aria-live="polite"></div>
    ${data.real ? '<p class="mini__foot">Lower advertised price per row is highlighted. Shopper names and messages in the flow are Example · simulated.</p>' : ''}
    <p class="mini__foot">Same-brand comparisons only. Competitor prices are for your managers and are never shown to shoppers; every price change is a manager decision.</p>`;
  const filter = $('[data-act=filter]', root), table = $('.ptable', root), confirm = $('[data-confirm]', root);
  filter.addEventListener('click', () => {
    const on = filter.getAttribute('aria-pressed') !== 'true';
    filter.setAttribute('aria-pressed', String(on)); table.classList.toggle('is-filtered', on);
    filter.textContent = on ? 'Show all units' : filterLabel;
  });
  $$('[data-testid=price-match-btn]', root).forEach(btn => btn.addEventListener('click', () => {
    const r = data.rows.find(x => x.id === btn.dataset.row);
    const draft = matchDraft(r, data);
    const q = queueState();
    if (!q.some(x => x.id === draft.id)) q.unshift({ ...draft, status: 'pending' });
    flow.matched.add(draft.id); flow.lastAdded = draft.id;
    btn.textContent = 'Added ✓'; btn.disabled = true; btn.classList.remove('dbtn--ghost');
    $$('tr.is-selected', table).forEach(x => x.classList.remove('is-selected'));
    btn.closest('tr').classList.add('is-selected');
    confirm.innerHTML = `<p class="status status--ok pop" data-testid="price-match-confirm">Price-match draft for the ${r.model} added to approval queue</p>
      <button class="link-btn pop" data-testid="open-queue-link">Added to approval queue → Open queue</button>`;
    $('[data-testid=open-queue-link]', confirm).addEventListener('click', () => nav.open('approve'));
  }));
}

/* 3) Price-drop alerts */
const SHOPPERS = [
  { name: 'Maya T.', seen: 'Viewed 3× this week', consent: ['SMS', 'Email'], channel: 'Text', quiet: false },
  { name: 'Chris P.', seen: 'Saved it to favorites', consent: ['Email'], channel: 'Email', quiet: false },
  { name: 'Dana K.', seen: 'Asked about it last week', consent: ['SMS'], channel: 'Text', quiet: true },
];
function drop(root) {
  const base = 29480, cut = 400;
  root.innerHTML = `${LABEL}
    <div class="unit">
      <div><p class="unit__name">2025 Chevy Equinox LT <span class="ptable__stock">EX-1187</span></p><p class="mini__hint">Example unit · local time 9:40 PM</p></div>
      <p class="unit__price"><s data-old hidden>${money(base)}</s> <span data-price>${money(base)}</span></p>
    </div>
    <div class="mini__bar"><button class="dbtn" data-act="drop" data-testid="markdown-btn">Mark down $400</button><button class="dbtn dbtn--ghost" data-act="reset" data-testid="reset-btn" hidden>Reset</button></div>
    <ul class="shoppers" data-list aria-live="polite">${SHOPPERS.map((s, i) => `
      <li class="shopper" data-i="${i}">
        <span class="avatar" aria-hidden="true">${s.name[0]}</span>
        <span class="shopper__body"><span class="shopper__name">${s.name}</span><span class="mini__hint">${s.seen}</span>
          <span class="badges">${s.consent.map(c => `<span class="badge">✓ ${c} consent</span>`).join('')}${s.quiet ? '<span class="badge badge--quiet">Quiet hours</span>' : ''}</span></span>
        <span class="shopper__state" data-state>Waiting</span>
      </li>`).join('')}</ul>
    <p class="mini__foot">Drafts are queued for your approval, never auto-sent. Channels follow each shopper's consent; quiet hours hold texts until morning.</p>`;
  const btn = $('[data-act=drop]', root), reset = $('[data-act=reset]', root);
  btn.addEventListener('click', () => {
    btn.disabled = true; reset.hidden = false;
    $('[data-old]', root).hidden = false;
    countTo($('[data-price]', root), base, base - cut);
    $$('.shopper', root).forEach((li, i) => later(() => {
      const s = SHOPPERS[i];
      li.classList.add('is-active');
      $('[data-state]', li).innerHTML = s.quiet
        ? `<span class="status status--wait">${s.channel} draft queued · holds until 9:00 AM</span>`
        : `<span class="status status--ok">${s.channel} draft queued for approval</span>`;
    }, T(700 + i * 550)));
  });
  reset.addEventListener('click', () => { clearDemoTimers(); drop(root); });
}

/* 4) Automated follow-up */
const TOUCHES = [
  { day: 0, angle: 'Answer + availability', ch: 'Email', text: 'Hi Alex, the 2026 Equinox LT you asked about is on the lot in Mosaic Black. Happy to send a walkaround video, or hold it for a test drive. What works?' },
  { day: 1, angle: 'Helpful comparison', ch: 'Text', text: 'Quick one, Alex: a lot of shoppers compare the Equinox LT with the RS. Want the 3 differences that matter most? I can text them over.' },
  { day: 3, angle: 'Trade-in angle', ch: 'Email', text: 'If you have a vehicle to trade, we can give you an estimate before you visit so there are no surprises. Just reply with the year, make, and mileage.' },
  { day: 7, angle: 'Low-pressure check-in', ch: 'Text', text: 'Hi Alex, no pressure at all. Should I keep you posted on Equinox availability, or pause for now? Either is completely fine.' },
];
function follow(root) {
  root.innerHTML = `${LABEL}
    <div class="lead-line"><span class="avatar" aria-hidden="true">A</span><span><span class="shopper__name">Alex M.</span> <span class="mini__hint">· cold lead · asked about a 2026 Chevy Equinox, no reply yet</span></span></div>
    <ol class="timeline" role="list">${TOUCHES.map((t, i) => `
      <li><button class="tl-day" data-i="${i}" data-testid="followup-day-${t.day}" aria-pressed="false"><span class="tl-day__dot" aria-hidden="true"></span><span class="tl-day__label">Day ${t.day}</span><span class="tl-day__angle">${t.angle}</span></button></li>`).join('')}</ol>
    <div class="mini__stage mini__stage--short" data-msg aria-live="polite"><p class="mini__empty">Click a day to preview that touch.</p></div>
    <div class="mini__bar"><button class="dbtn" data-act="reply" data-testid="followup-replied-btn">Customer replied</button><button class="dbtn dbtn--ghost" data-act="reset" data-testid="reset-btn" hidden>Reset</button></div>
    <p class="mini__foot">Each touch takes a different angle and is queued for approval. The sequence stops the moment the customer replies.</p>`;
  const msg = $('[data-msg]', root), days = $$('.tl-day', root), reply = $('[data-act=reply]', root), reset = $('[data-act=reset]', root);
  let stopped = false;
  const show = (i) => {
    days.forEach((d, j) => { d.setAttribute('aria-pressed', String(j === i)); if (j <= i && !d.classList.contains('is-stopped')) d.classList.add('is-done'); });
    const t = TOUCHES[i];
    msg.innerHTML = days[i].classList.contains('is-stopped')
      ? `<div class="pop"><p class="status status--wait">Day ${t.day} cancelled · the customer replied, so a salesperson takes it from here.</p></div>`
      : `<article class="msg msg--bot pop"><header><span class="tag tag--draft">Day ${t.day} · ${t.ch} · ${t.angle}</span></header><p>${t.text}</p></article>`;
  };
  days.forEach((d, i) => d.addEventListener('click', () => show(i)));
  reply.addEventListener('click', () => {
    if (stopped) return; stopped = true; reply.disabled = true; reset.hidden = false;
    const cur = Math.max(0, days.findIndex(d => d.getAttribute('aria-pressed') === 'true'));
    days.forEach((d, j) => { if (j > cur) { d.classList.remove('is-done'); d.classList.add('is-stopped'); d.querySelector('.tl-day__angle').textContent = 'Stopped'; } });
    msg.innerHTML = `<div class="pop"><article class="msg msg--lead"><header><span class="tag">Customer reply</span></header><p>“Thanks! Can I come by Thursday after work?”</p></article>
      <p class="status status--ok">Sequence stopped · handed to your sales team with the full thread</p></div>`;
  });
  reset.addEventListener('click', () => follow(root));
}

/* 5) Approval queue (state persists while the page is open, so the connected flow carries over) */
const DRAFTS = [
  { id: 'd1', to: 'Jordan R.', type: 'Lead reply · Text', text: 'Saturday at 10:00 AM works! I\u2019ll have the Trax LS pulled up front for you.' },
  { id: 'd2', to: 'Maya T.', type: 'Price drop · Text', text: 'Good news: the Equinox LT you viewed just came down $400. Want me to hold it for a test drive?' },
  { id: 'd3', to: 'Chris P.', type: 'Follow-up · Email', text: 'Hi Chris, following up on the Silverado. I can send a quick walkaround video if that helps.' },
  { id: 'd4', to: 'Sam L.', type: 'Service-to-sales · Email', text: 'Hi Sam, while your vehicle is in for service, want a no-obligation trade-in estimate?' },
];
function queueState() { if (!flow.drafts) flow.drafts = DRAFTS.map(d => ({ ...d, status: 'pending' })); return flow.drafts; }

function approve(root) {
  const q = queueState();
  const pending = q.filter(d => d.status === 'pending'), sent = q.filter(d => d.status === 'sent');
  const sentItem = (d) => `<li class="sent-item${d.kind === 'pricematch' ? ' sent-item--flow' : ''} pop" data-id="${d.id}"><span class="status status--ok">Sent</span> <strong>${d.to}</strong> <span class="mini__hint">${d.text.slice(0, 60)}…</span>
      ${d.kind === 'pricematch' ? `<button class="dbtn dbtn--sm" data-testid="customer-replied-btn" data-id="${d.id}">Customer replied → Book test drive</button>` : ''}</li>`;
  root.innerHTML = `${LABEL}
    <div class="mini__bar mini__bar--between"><p class="counter" aria-live="polite" data-testid="queue-counter"><strong data-left></strong> to review · <strong data-sent></strong> sent · <strong data-rej></strong> rejected</p><button class="dbtn dbtn--sm dbtn--ghost" data-act="reset" data-testid="reset-btn">Reset</button></div>
    <div class="queue">
      <ul class="queue__list" data-list role="list">${pending.map(d => `
        <li class="qcard${d.kind === 'pricematch' ? ' qcard--flow' : ''}${d.id === flow.lastAdded ? ' is-new' : ''}" data-id="${d.id}" data-testid="queue-card">
          <header><span class="shopper__name">${d.to}</span><span class="mini__hint">${d.type}</span></header>
          <p class="qcard__text">${d.text}</p>
          <div class="qcard__actions"><button class="dbtn dbtn--sm" data-act="ok" data-testid="approve-btn">Approve</button><button class="dbtn dbtn--sm dbtn--ghost" data-act="edit" data-testid="edit-btn">Edit</button><button class="dbtn dbtn--sm dbtn--ghost" data-act="no" data-testid="reject-btn">Reject</button></div>
        </li>`).join('')}${pending.length ? '' : '<li class="queue__done">All caught up for today.</li>'}</ul>
      <div class="queue__sent"><p class="queue__head">Sent</p><ul role="list" data-sentlist>${sent.length ? sent.map(sentItem).join('') : '<li class="mini__empty" data-none>Nothing sent yet.</li>'}</ul></div>
    </div>`;
  flow.lastAdded = null;
  const sentList = $('[data-sentlist]', root);
  const upd = () => {
    $('[data-left]', root).textContent = q.filter(d => d.status === 'pending').length;
    $('[data-sent]', root).textContent = q.filter(d => d.status === 'sent').length;
    $('[data-rej]', root).textContent = q.filter(d => d.status === 'rejected').length;
    if (!q.some(d => d.status === 'pending') && !$('.queue__done', root)) $('[data-list]', root).insertAdjacentHTML('beforeend', '<li class="queue__done pop">All caught up for today.</li>');
  };
  const wireReplied = (scope) => $$('[data-testid=customer-replied-btn]', scope).forEach(b => b.addEventListener('click', () => {
    const d = q.find(x => x.id === b.dataset.id);
    flow.booking = { shopper: d.shopper, vehicle: d.vehicle };
    nav.open('convert');
  }));
  upd(); wireReplied(root);
  $$('.qcard', root).forEach(card => {
    const d = q.find(x => x.id === card.dataset.id);
    card.addEventListener('click', (e) => {
      const b = e.target.closest('button'); if (!b) return;
      const act = b.dataset.act;
      if (act === 'ok') {
        const ta = $('.qcard__edit', card); if (ta) d.text = ta.value.trim() || d.text;
        d.status = 'sent'; card.classList.add('is-leaving'); $$('button', card).forEach(x => { x.disabled = true; });
        later(() => {
          card.remove(); $('[data-none]', root)?.remove();
          sentList.insertAdjacentHTML('afterbegin', sentItem(d));
          wireReplied(sentList.firstElementChild);
          upd();
        }, T(420));
      } else if (act === 'no') {
        d.status = 'rejected'; card.classList.add('is-rejected'); $$('button', card).forEach(x => { x.disabled = true; });
        later(() => { card.remove(); upd(); }, T(520));
      } else if (act === 'edit') {
        const text = $('.qcard__text', card);
        const ta = Object.assign(document.createElement('textarea'), { className: 'qcard__edit', value: d.text, rows: 3 });
        ta.setAttribute('aria-label', `Edit message to ${d.to}`);
        text.replaceWith(ta); ta.focus();
        b.textContent = 'Save'; b.dataset.act = 'save'; b.dataset.testid = 'save-btn';
      } else if (act === 'save') {
        const ta = $('.qcard__edit', card);
        d.text = ta.value.trim() || d.text;
        ta.replaceWith(Object.assign(document.createElement('p'), { className: 'qcard__text', textContent: d.text }));
        b.textContent = 'Edit'; b.dataset.act = 'edit'; b.dataset.testid = 'edit-btn';
        card.classList.add('is-edited');
      }
    });
  });
  $('[data-act=reset]', root).addEventListener('click', () => { clearDemoTimers(); flow.drafts = null; flow.matched.clear(); flow.booking = null; approve(root); });
}

/* 6) Conversion bot: offers three slots tomorrow */
function convert(root) {
  const ctx = flow.booking || { shopper: 'Taylor R.', vehicle: '2026 Chevy Equinox LT' };
  const first = ctx.shopper.split(' ')[0];
  const t = tomorrow();
  const dayShort = fmtDay(t, { weekday: 'short' }), dateLong = fmtDay(t, { weekday: 'short', month: 'short', day: 'numeric' });
  const slots = ['10:00 AM', '1:30 PM', '5:15 PM'];
  root.innerHTML = `${LABEL}
    ${flow.booking ? `<p class="status status--ok flow-ctx">Continued from the approval queue · ${ctx.vehicle}</p>` : ''}
    <div class="chat" data-chat aria-live="polite">
      <div class="bubble bubble--them pop">${flow.booking ? 'Oh nice, is it still available? Could I test drive it?' : `Sounds great. When could I come see the ${ctx.vehicle}?`}</div>
      <div class="bubble bubble--bot pop">It is! Happy to set that up, ${first}. Here are three open times tomorrow, ${dateLong}:</div>
      <div class="slots pop">${slots.map((s, i) => `<button class="dbtn dbtn--ghost dbtn--sm" data-slot="${i}" data-testid="book-slot">Tomorrow ${s}</button>`).join('')}</div>
    </div>
    <div class="mini__bar"><button class="dbtn dbtn--ghost dbtn--sm" data-act="reset" data-testid="reset-btn" hidden>Reset</button></div>`;
  const chat = $('[data-chat]', root), reset = $('[data-act=reset]', root);
  $$('[data-slot]', root).forEach(b => b.addEventListener('click', () => {
    const time = slots[+b.dataset.slot];
    $$('[data-slot]', root).forEach(x => { x.disabled = true; x.classList.toggle('is-picked', x === b); });
    reset.hidden = false;
    chat.insertAdjacentHTML('beforeend', `<div class="bubble bubble--them pop">Tomorrow at ${time} works.</div><div class="typing pop" data-typing><span class="bot-chip">Conversion bot</span><i></i><i></i><i></i></div>`);
    later(() => {
      $('[data-typing]', chat)?.remove();
      chat.insertAdjacentHTML('beforeend', `
        <div class="bubble bubble--bot pop">You're booked, ${first}! See you tomorrow at ${time}. I'll text a reminder that morning.</div>
        <div class="booked pop" data-testid="booking-confirmation">
          <div class="cal" aria-hidden="true"><span class="cal__day">${dayShort.toUpperCase()}</span><span class="cal__date">${t.getDate()}</span></div>
          <div class="booked__body"><p class="booked__title">Booked · Test drive · tomorrow ${time}</p><p class="mini__hint">${ctx.vehicle} · ${ctx.shopper} · ${dateLong}, ${time}</p>
            <p class="booked__row"><span class="status status--ok" data-testid="calendar-entry">Calendar: ${dayShort} ${time} · Test drive, ${ctx.shopper}</span><span class="status status--ok" data-testid="reminder-status">Reminder scheduled · ${dayShort} 8:00 AM</span></p></div>
        </div>`);
    }, T(1000));
  }));
  reset.addEventListener('click', () => { clearDemoTimers(); convert(root); });
}

export const DEMOS = { lead, price, drop, follow, approve, convert };
