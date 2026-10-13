// Lead game plan: static explainer panel (front-end only, no data). How Dealer Bot grows leads: posts → leads → replies + follow-ups → appointment, logged to CRM.
// Plan only: no counts, rates, dollars or projected results.
const LOOP = [
  ['Posts bring shoppers in', 'Scheduled posts from your real lot'],
  ['Leads captured', 'Forms, third-party sites, your CRM'],
  ['Replied in minutes + follow-ups', 'Drafted by Dealer Bot, approved by a manager'],
  ['Appointment, logged to CRM', 'Every touch kept on the record'],
];
const BUCKETS = [
  ['HOT', 'Unanswered, 30 min or less'],
  ['AT RISK', 'Unanswered longer than that'],
  ['FOLLOW-UP', 'Answered, then quiet 24 h+'],
  ['REACTIVATION', '14–90 days, no outcome'],
];
const TEMPLATES = ['New-lead reply', 'Test-drive invite', 'Price-drop alert', 'Appointment confirm', 'Appointment reminder', 'Post-visit thank-you', 'Reactivation check-in'];
const FIELDS = ['{first_name}', '{vehicle}', '{advertised_price}', '{salesperson}', '{store_phone}'];
const DAY = [
  ['Morning', '~9:30 AM', 'New and HOT leads first: answer overnight and early-morning leads, then anyone at risk.'],
  ['Midday', '~12:30 PM', 'AT RISK and follow-up: shoppers who went quiet get a fresh, useful next step.'],
  ['Afternoon / evening', '~4:30 PM', 'Follow-up and reactivation, plus price-drop alerts when a car a shopper asked about drops.'],
];
const CADENCE = [
  ['Day 1', 'Answer the question they asked, with the car and a next step.'],
  ['Day 2', 'A quick check-in: one new detail, offer a time to see it.'],
  ['Day 4', 'Something useful: a similar unit, a walkaround, or a trade question.'],
  ['Day 7', 'A test-drive invite with two times that work.'],
  ['Day 14', 'Is this still the car? Offer an alternative if it sold.'],
  ['Day 30', 'A last friendly note, then the lead moves to reactivation.'],
];

const IC = {
  text: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v11H9l-5 4z"/></svg>',
  email: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 6.5 12 13l8.5-6.5"/></svg>',
  call: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2"/></svg>',
  drop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v14M6 12l6 6 6-6"/></svg>',
};
const KL = { text: 'Text', email: 'Email', call: 'Call prompt', drop: 'Price-drop alert' };
const CADS = [
  { k: 'New / HOT lead', s: 'Starts when the lead arrives', steps: [['Day 1', 'text', 'minutes after it arrives'], ['Day 1', 'email'], ['Day 3', 'email'], ['Day 7', 'call'], ['Day 14', 'email'], ['Day 30', 'move', 'move to reactivation']] },
  { k: 'AT RISK', s: 'Unanswered past 30 min', steps: [['Same day', 'text'], ['Same day', 'call'], ['Day 2', 'email'], ['Day 5', 'text']], pause: 2 },
  { k: 'FOLLOW-UP', s: 'Answered, then quiet', steps: [['Day 1', 'email'], ['Day 3', 'text'], ['Day 7', 'call'], ['Day 14', 'email']] },
  { k: 'REACTIVATION', s: '14–90 days, no outcome', steps: [['Start', 'email', 'check-in'], ['+7 days', 'text'], ['+14 days', 'call'], ['Any time', 'drop', 'when a car they asked about drops']] },
];
const VERTS = [
  ['Real estate', 'Listings become posts, buyer and seller inquiries are answered in minutes, showings get booked and logged to the real-estate CRM, and interested buyers hear about price reductions.'],
  ['Powersports, RV and marine dealers', 'The same inventory-to-post loop and lead buckets, built around units on the lot and test rides or walkthroughs.'],
  ['Service and repair shops', 'Service reminders and declined-work follow-ups, cadenced and answered fast, ending in a booked service appointment.'],
  ['Home services', 'Quote requests answered in minutes, then cadenced follow-up that turns quotes into booked jobs.'],
  ['Mortgage and insurance', 'Quote follow-ups on a cadence, with every message held for compliance review before it goes out.'],
];
const e = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const mf = s => e(s).replace(/\{[a-z_]+\}/g, m => `<span class="gp-mf">${m}</span>`);

export function render() {
  const loop = LOOP.map(([t, s], i) => `<li class="gp-step"><span class="gp-n">${i + 1}</span><b>${e(t)}</b><span class="gp-s">${e(s)}</span></li>`).join('<li class="gp-arrow" aria-hidden="true"></li>');
  return `<div class="gp" data-testid="gameplan">
  <ol class="gp-loop" aria-label="The lead-growth loop">${loop}</ol>
  <div class="gp-guard" data-testid="gp-guard">
    <p><b>Email and text are off until your store connects its sending accounts. Nothing sends without manager approval.</b></p>
    <ul class="gp-rules"><li>Text only shoppers who opted in.</li><li>Honor STOP right away.</li><li>Texts only 8 AM – 9 PM, shopper’s local time.</li><li>Every touch is logged back to the CRM.</li></ul>
  </div>

  <section class="gp-sec" data-testid="gp-sec-1">
    <div class="gp-h"><span class="gp-num">1</span><h4>Answer every lead in minutes.</h4></div>
    <p class="gp-p">Leads arrive from your website forms, third-party sites and your CRM, as ADF (the auto-industry lead format) or a CSV. They land in Leads, sorted so the team always knows what is next:</p>
    <div class="gp-buckets">${BUCKETS.map(([k, s]) => `<div class="gp-b"><span class="tg">${e(k)}</span><span class="src">${e(s)}</span></div>`).join('')}</div>
    <ul class="pts sm">
      <li>Dealer Bot drafts a personal reply grounded in your real inventory and the price on your own site.</li>
      <li>Anything that mentions a price waits for a manager.</li>
      <li>Work HOT first, then AT RISK.</li>
    </ul>
    <div class="row wrap gp-cta"><button class="btn pill primary sm" type="button" data-act="goto" data-k="leads" data-testid="gp-open-leads">Open Leads and inbox</button></div>
  </section>

  <section class="gp-sec" data-testid="gp-sec-2">
    <div class="gp-h"><span class="gp-num">2</span><h4>Reusable email templates.</h4></div>
    <p class="gp-p">Build a small library once, use it every day:</p>
    <div class="gp-pills">${TEMPLATES.map(t => `<span class="gp-pill">${e(t)}</span>`).join('')}</div>
    <p class="gp-p">Each template has merge fields: ${FIELDS.map(f => `<span class="gp-mf">${e(f)}</span>`).join(' ')}. Dealer Bot fills them from the lead and your inventory, and personalizes each one so no shopper gets the identical line twice. Managers approve a template once; anything about price still goes through approval.</p>
    <div class="gp-tpls">
      <article class="gp-tpl"><div class="gp-tpl-h"><b>New-lead reply</b><span class="tg">Example</span></div>
        <p class="gp-subj">Subject: ${mf('{vehicle} is here. When can you see it?')}</p>
        <p>${mf('Hi {first_name}, thanks for asking about the {vehicle}. It is on our lot today, listed at {advertised_price} on our site. Want me to set it aside for a test drive? — {salesperson}, {store_phone}')}</p></article>
      <article class="gp-tpl"><div class="gp-tpl-h"><b>Appointment reminder</b><span class="tg">Example</span></div>
        <p class="gp-subj">Subject: ${mf('See you soon, {first_name}')}</p>
        <p>${mf('Hi {first_name}, just a reminder about your visit to see the {vehicle}. I will have it pulled up front and ready. If anything changes, call or text me at {store_phone}. — {salesperson}')}</p></article>
    </div>
  </section>

  <section class="gp-sec" data-testid="gp-sec-3">
    <div class="gp-h"><span class="gp-num">3</span><h4>Daily touch plan: 3 texts, 3 emails, plus follow-ups.</h4><span class="tg gp-plan">PLAN · adjustable</span></div>
    <p class="gp-p">“3 a day” is your store’s planned daily outbound touches: a plan the GM can adjust, not a result.</p>
    <ol class="gp-tl">${DAY.map(([w, t, s]) => `<li><span class="gp-dot"></span><div class="gp-tl-h"><b>${e(w)}</b><span class="gp-time">${e(t)} · text + email</span></div><p>${e(s)}</p></li>`).join('')}</ol>
    <h5 class="sh">Follow-up email cadence <span class="src">for a lead that doesn’t respond</span></h5>
    <ol class="gp-cad">${CADENCE.map(([d, s]) => `<li><b>${e(d)}</b><span>${e(s)}</span></li>`).join('')}</ol>
    <p class="src">Each follow-up is written fresh from the conversation so far, never a copy of the last one. Replies stop the cadence and go back to a person.</p>
  </section>
  <section class="gp-sec" data-testid="gp-sec-4">
    <div class="gp-h"><span class="gp-num">4</span><h4>Scheduled lead cadences.</h4><span class="tg gp-plan">PLAN · adjustable</span></div>
    <p class="gp-p">One outreach schedule per lead stage. Steps fire automatically on schedule.</p>
    <div class="gp-legend">${['text', 'email', 'call'].map(k => `<span class="gp-ch gp-${k}">${IC[k]}${KL[k]}</span>`).join('')}</div>
    <div class="gp-cads">${CADS.map(c => `<div class="gp-cadrow"><div class="gp-cadk"><span class="tg">${e(c.k)}</span><span class="src">${e(c.s)}</span></div>
      <ol class="gp-steps">${c.steps.map(([d, k, n], i) => {
        const paused = c.pause != null && i >= c.pause;
        const chip = c.pause === i ? `<li class="gp-paused" data-testid="gp-paused"><span class="gp-pz"></span>Paused · lead replied</li>` : '';
        const body = k === 'move' ? `<span class="gp-ch gp-move">→ Reactivation</span>` : `<span class="gp-ch gp-${k}">${IC[k]}${KL[k]}</span>`;
        return `${chip}<li class="gp-st${paused ? ' off' : ''}"><b>${e(d)}</b>${body}${n && k !== 'move' ? `<span class="gp-note">${e(n)}</span>` : ''}</li>`;
      }).join('')}</ol></div>`).join('')}</div>
    <ul class="pts sm gp-rulelist">
      <li>The cadence pauses the moment the lead replies, books, or opts out, so nobody gets double-messaged.</li>
      <li>Only one cadence runs per lead at a time.</li>
      <li>A call prompt is a task on the rep’s call list with talking points, not an automated call.</li>
      <li>Every step is written fresh from the conversation and logged to the CRM.</li>
    </ul>
    <div class="gp-guard sm"><p><b>Cadences run once your store connects its sending accounts and a manager approves the cadence. Anything that mentions price still waits for a manager.</b></p></div>
  </section>

  <section class="gp-sec gp-next" data-testid="gp-sec-5">
    <p class="gp-kick">Where Dealer Bot goes next</p>
    <div class="gp-h"><h4>Beyond dealerships.</h4><span class="tg gp-plan">CONCEPT</span></div>
    <p class="gp-p">The same loop could work anywhere people shop, ask, and book: posts bring people in → answer in minutes → cadenced follow-up → appointment → logged to the CRM. This is a concept, not a product today. Dealerships come first.</p>
    <div class="gp-verts">${VERTS.map(([t, s]) => `<article class="gp-vert"><b>${e(t)}</b><p>${e(s)}</p></article>`).join('')}</div>
  </section>
</div>`;
}
