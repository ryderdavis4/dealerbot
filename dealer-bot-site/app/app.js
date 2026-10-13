/* Dealer Bot interactive demo app. Vanilla JS, no network dependencies except the optional same-origin /api backend.
   Simulated data is fictional. Real public price data (when a tenant has it) is always shown with source and capture time. */
(() => {
'use strict';
const S = window.DB_SEED, MIN = S.MIN, HR = S.HR, DAY = 24 * HR;
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = n => (n == null || isNaN(n)) ? '–' : (n < 0 ? '−' : '') + '$' + Math.abs(Math.round(n)).toLocaleString('en-US');
const uid = p => p + Math.random().toString(36).slice(2, 8);
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const load = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };
const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { console.warn('storage', e); } };
const PREFIX = 'dealerbot:v2:';
const META_KEY = PREFIX + 'meta';
const DEMO_ID = 'example-motors';

let meta = load(META_KEY) || {};
meta = Object.assign({ user: null, role: 'manager', tenantId: null, clockOffset: 0, localTenants: [], queueSel: [] }, meta);
const saveMeta = () => save(META_KEY, meta);
let tenants = [];          // tenant configs (demo + api/fallback + local)
let T = null;              // current tenant config
let st = null;             // current tenant simulated state
let live = { status: 'idle', data: null, error: null }; // real public pricing data for current tenant
const saveSt = () => { if (T) save(PREFIX + 'state:' + T.id, st); };

/* ---------------- time ---------------- */
const now = () => Date.now() + (meta.clockOffset || 0);
const hourOf = t => new Date(t).getHours() + new Date(t).getMinutes() / 60;
const WINDOW = { open: 9, close: 20 }; // pilot guide default send window 9:00 a.m.–8:00 p.m.
const inWindow = t => { const h = hourOf(t); return h >= WINDOW.open && h < WINDOW.close; };
function nextOpen(t) { const d = new Date(t); if (hourOf(t) >= WINDOW.close) d.setDate(d.getDate() + 1); d.setHours(WINDOW.open, 0, 0, 0); return d.getTime(); }
const fmtTime = t => new Date(t).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
const fmtDay = t => new Date(t).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
const fmtDT = t => { const d = new Date(t), n = new Date(now()); const same = d.toDateString() === n.toDateString();
  const tm = new Date(n.getTime() + DAY).toDateString() === d.toDateString(); return (same ? 'Today' : tm ? 'Tomorrow' : fmtDay(t)) + ' ' + fmtTime(t); };
function ago(t) { const s = Math.max(0, (now() - t) / 1000); if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + 'm ago'; if (s < 86400) return Math.floor(s / 3600) + 'h ago'; return Math.floor(s / 86400) + 'd ago'; }
function dur(sec) { sec = Math.round(sec); if (sec < 60) return sec + ' s'; if (sec < 3600) return Math.floor(sec / 60) + ' m ' + String(sec % 60).padStart(2, '0') + ' s'; const h = Math.floor(sec / 3600); return h + ' h ' + Math.floor((sec % 3600) / 60) + ' m'; }
const median = a => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const pct = (a, p) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.ceil(p * s.length) - 1)]; };

/* ---------------- tenant-aware sample inventory ---------------- */
const BRAND_SAMPLES = {
  Cadillac: [['LYRIQ', 'Luxury', 60900], ['LYRIQ', 'Sport', 62400], ['OPTIQ', 'Luxury', 55400], ['XT4', 'Premium Luxury', 44800], ['XT5', 'Sport', 53900], ['XT6', 'Premium Luxury', 58700], ['CT5', 'V-Series', 52300], ['Escalade', 'Premium Luxury', 99800], ['VISTIQ', 'Luxury', 79900], ['Escalade IQ', 'Sport', 127000]],
};
function sampleInventory(t) {
  const brand = (t.brands && t.brands[0]) || 'Chevrolet';
  if (brand === 'Chevrolet' || !t.brands || !t.brands.length) return S.inventory.map(u => ({ ...u, comps: { ...u.comps } }));
  const list = BRAND_SAMPLES[brand] || [['Sedan', 'Base', 28900], ['SUV', 'Premium', 41900], ['Truck', 'Sport', 47900], ['Crossover', 'Touring', 35900], ['EV', 'Long Range', 49900]];
  const colors = ['Black', 'White', 'Silver', 'Gray', 'Blue', 'Red'];
  return Array.from({ length: 20 }, (_, i) => { const [m, tr, p] = list[i % list.length]; const price = p + (i >= list.length ? 900 : 0);
    const d = [((i * 37) % 13 - 6) * 110, ((i * 53) % 11 - 5) * 140, ((i * 29) % 9 - 4) * 160];
    return { stock: 'EX' + (6000 + i), year: 2026 + (i % 3 === 0 ? 1 : 0), make: brand, model: m, trim: tr, color: colors[i % 6], cond: 'New', price, was: null, miles: 0,
      vin: 'EXAMPLEVIN' + String(i + 101).padStart(7, '0'), comps: { north: price + d[0], valley: price + d[1], harbor: price + d[2] } }; });
}
const vehName = u => u ? `${u.year} ${u.model} ${u.trim}` : 'Vehicle';
const unitOf = stock => st.inventory.find(u => u.stock === stock);
const leadOf = id => st.leads.find(l => l.id === id);
const isDemo = () => T && T.id === DEMO_ID;
const storeName = () => T ? T.name : 'Example Motors';
const rep = () => ({ name: 'Alex Rivera', title: 'Internet Sales', phone: '415-555-0100' });
const signature = (es) => es
  ? `${rep().name} · Ventas por Internet, ${storeName()} · ${rep().phone}\n${T.address || '[Dirección postal de la tienda]'} · Si prefiere no recibir estos correos, responda "cancelar".`
  : `${rep().name} · ${rep().title}, ${storeName()} · ${rep().phone}\n${T.address || '[Store postal address]'} · Prefer not to receive these emails? Reply "unsubscribe".`;

/* ---------------- draft generation (local templates, personalized from lead fields) ---------------- */
function slots() { // two suggested times: 2 days out 5:30 PM, next Saturday 10:00 AM
  const n = new Date(now()); const a = new Date(n); a.setDate(n.getDate() + 2); a.setHours(17, 30, 0, 0);
  const b = new Date(n); b.setDate(n.getDate() + ((6 - n.getDay() + 7) % 7 || 7)); b.setHours(10, 0, 0, 0);
  if (b.toDateString() === a.toDateString()) b.setDate(b.getDate() + 7);
  const en = d => d.toLocaleDateString('en-US', { weekday: 'long' }) + ' at ' + fmtTime(d);
  const es = d => ['el domingo', 'el lunes', 'el martes', 'el miércoles', 'el jueves', 'el viernes', 'el sábado'][d.getDay()] + ' a las ' + d.toLocaleTimeString('es-US', { hour: 'numeric', minute: '2-digit' });
  return { a: en(a), b: en(b), aEs: es(a), bEs: es(b) };
}
function cues(l) {
  const c = (l.comments || '').toLowerCase(); const out = [];
  if (/lease (ends|is ending|wraps|is up)|lease ends/.test(c)) out.push('leaseEnd'); else if (l.lease || /leas/.test(c)) out.push('lease'); if (l.trade || /trade/.test(c)) out.push('trade');
  if (l.finance || /financ|credit|payment/.test(c)) out.push('finance'); if (/cash|out-the-door|otd/.test(c)) out.push('cash');
  if (/available|still|there\?/.test(c)) out.push('availability'); if (/saturday|weekend|see it|test drive|probar/.test(c)) out.push('visit');
  if (/deliver|miles away/.test(c)) out.push('delivery'); if (/safety/.test(c)) out.push('safety'); if (/range|ev|incentive/.test(c)) out.push('ev');
  if (/\$\d|take \$/.test(c)) out.push('offer'); if (l.pref === 'evening') out.push('evening'); if (/certificate/.test(c)) out.push('certificate');
  return out;
}
const CUE_LABEL = { leaseEnd: 'Lease ending soon', lease: 'Wants to lease', trade: 'Has a trade', finance: 'Financing question', cash: 'Paying cash', availability: 'Asked if available', visit: 'Wants to visit', delivery: 'Asked about delivery', safety: 'Safety question', ev: 'EV question', offer: 'Made an offer', evening: 'Prefers evenings', certificate: 'Has price certificate' };
function genDraft(l, tone = 'friendly', variant = 0) {
  const u = unitOf(l.stock); const v = vehName(u); const color = u ? u.color.toLowerCase() : ''; const cs = cues(l); const s = slots();
  if (tone === 'spanish') {
    const lines = [`Hola ${l.first}:`,
      [`Gracias por su interés en la ${v} ${u ? 'color ' + color : ''} (stock ${l.stock}). Nos aparece disponible en inventario hoy.`, `Gracias por escribirnos sobre la ${v} (stock ${l.stock}). Le confirmo que está en inventario hoy.`][variant % 2]];
    if (cs.includes('trade')) lines.push('Si trae su vehículo actual, le hacemos una tasación para darle números reales en lugar de estimados.');
    if (cs.includes('finance')) lines.push('Nuestro equipo de financiamiento puede explicarle opciones sin compromiso.');
    if (cs.includes('lease')) lines.push('Con gusto le preparamos opciones de arrendamiento (lease) con los términos que prefiera.');
    lines.push(`¿Le funciona ${s.aEs} o ${s.bEs} para verla y hacer una prueba de manejo? También puede responder con el horario que le quede mejor.`, signature(true));
    return { tone, variant, subject: [`Su ${u ? u.model + ' ' + u.trim : 'vehículo'} está disponible`, `${u ? u.model : 'Vehículo'}: horarios para una prueba de manejo`][variant % 2], body: lines.filter(Boolean).join('\n\n'),
      sms: `Hola ${l.first}, soy ${rep().name.split(' ')[0]} de ${storeName()}. La ${u ? u.model + ' ' + u.trim : 'unidad'} (${l.stock}) está disponible. ¿Le funciona ${s.aEs} o ${s.bEs}? Responda STOP para no recibir mensajes.` };
  }
  if (tone === 'concise') {
    const cue = cs.includes('trade') ? 'Bring your trade and we can appraise it on the spot.' : cs.includes('finance') ? 'We can go over financing options when you visit.' : cs.includes('cash') ? "I'll have an out-the-door breakdown ready." : cs.includes('lease') ? "I'll bring current lease options." : 'Happy to answer anything else.';
    return { tone, variant, subject: [`${u ? u.model + ' ' + u.trim : 'Your vehicle'}: in stock`, `Quick answer on the ${u ? u.model : 'vehicle'}`][variant % 2],
      body: `Hi ${l.first}, the ${v} (stock ${l.stock}) is in stock. ${cue} Could you come by ${s.a} or ${s.b}?\n\n${signature(false)}`,
      sms: `Hi ${l.first}, it's ${rep().name.split(' ')[0]} at ${storeName()}. The ${u ? u.model + ' ' + u.trim : 'vehicle'} (${l.stock}) is in stock. ${s.a} or ${s.b}? Reply STOP to opt out.` };
  }
  const openers = [
    `Thanks for reaching out about the ${v}${color ? ' in ' + color : ''} (stock ${l.stock}).${cs.includes('availability') ? " Good news: it's showing in stock as of today." : ''}`,
    `Great choice on the ${v}${color ? ' in ' + color : ''}. I just checked, and stock ${l.stock} is on our lot today.`,
    `Thanks for your note about the ${v}. I'm ${rep().name.split(' ')[0]}, and I'll be your contact at ${storeName()}. Stock ${l.stock} is available right now.`];
  const lines = [`Hi ${l.first},`, openers[variant % 3]];
  if (cs.includes('leaseEnd')) lines.push('Since your current lease is ending soon, you have a comfortable window to decide without rushing.');
  if (cs.includes('lease')) lines.push("Since you're looking at leasing, I can put a few term options side by side so you can compare.");
  if (cs.includes('trade')) lines.push('Getting your trade appraised early lets us give you real numbers instead of estimates.');
  if (cs.includes('finance')) lines.push('Our finance team works with a range of credit situations and can walk you through options with no pressure.');
  if (cs.includes('cash')) lines.push("I'll put together a clear out-the-door breakdown so there are no surprises.");
  if (cs.includes('safety')) lines.push("I'll send over the standard safety feature list for this trim so you can review it.");
  if (cs.includes('ev')) lines.push("I'll send the official range figures and point you to the current published incentives so you can check eligibility.");
  if (cs.includes('delivery')) lines.push("We can talk about delivery options. Let me know your ZIP code and I'll check with my manager.");
  if (cs.includes('offer')) lines.push("Thanks for the number. My manager reviews all offers personally, and I'll come back to you with a straight answer.");
  if (cs.includes('certificate')) lines.push("Bring your certificate and we'll confirm it against our current advertised price.");
  const ask = [`Would ${s.a} or ${s.b} work for a quick look${cs.includes('trade') ? ' and a trade appraisal' : ''}?`, `Could I hold ${s.a} or ${s.b} for a test drive?`, `If it helps, I can set the vehicle aside for ${s.a} or ${s.b}.`][variant % 3];
  lines.push(ask + (cs.includes('evening') ? ' If evenings are easier by phone, just reply with a good time.' : ''), signature(false));
  const subj = [`The ${u ? (color + ' ' + u.model + ' ' + u.trim).trim() : 'vehicle'} you asked about`, `Your ${u ? u.model + ' ' + u.trim : 'vehicle'}: in stock and ready to see`, `Next steps on the ${u ? u.model : 'vehicle'}`][variant % 3];
  return { tone, variant, subject: subj.charAt(0).toUpperCase() + subj.slice(1), body: lines.filter(Boolean).join('\n\n'),
    sms: `Hi ${l.first}, it's ${rep().name.split(' ')[0]} at ${storeName()}. The ${u ? u.model + ' ' + u.trim : 'vehicle'} (${l.stock}) you asked about is in stock. Want a quick look ${s.a} or ${s.b}? Reply STOP to opt out.` };
}
const TOUCH_INFO = { 1: 'A different angle: photos or a walkaround offer', 3: 'Useful information: trade-in appraisal, current advertised offer, or financing/lease next steps', 7: 'A low-pressure check-in with an easy way to opt out or pick a better time' };
function genFollowup(l, day) {
  const u = unitOf(l.stock), v = vehName(u);
  const b = { 1: `Hi ${l.first},\n\nFollowing up on the ${v} (stock ${l.stock}). I can send a short walkaround video so you can see it up close before you visit.\n\nWould that help?`,
    3: `Hi ${l.first},\n\nA quick, useful note on the ${v}: we can appraise a trade-in in about 20 minutes, and I can walk you through financing or lease next steps whenever you're ready.\n\nWant me to set that up?`,
    7: `Hi ${l.first},\n\nJust checking in. Are you still shopping for the ${v}, or should we pause for now? If another time is better, reply with a date and I'll follow up then.` }[day];
  const subj = { 1: `A walkaround of the ${u ? u.model : 'vehicle'}`, 3: `Trade-in and next steps for the ${u ? u.model : 'vehicle'}`, 7: 'Still shopping, or should we pause?' }[day];
  return { subject: subj, body: b + '\n\n' + signature(false), sms: null };
}
function genPriceDrop(l, u, oldP, newP) {
  return { subject: `Price update on the ${u.model} ${u.trim}`, body: `Hi ${l.first},\n\nQuick update: the ${vehName(u)} (stock ${u.stock}) you asked about is now advertised at ${money(newP)} at ${storeName()} (was ${money(oldP)}).\n\nWant me to hold time for a test drive?\n\n${signature(false)}`,
    sms: `Hi ${l.first}, the ${u.model} ${u.trim} (${u.stock}) you asked about is now ${money(newP)} at ${storeName()}. Want to see it? Reply STOP to opt out.` };
}
function genReviewReply(r) {
  const f = r.author.split(' ')[0];
  if (r.rating >= 4) return `Thank you, ${f}! We're glad the visit went smoothly. We'll share your note with the team. — ${storeName()}`;
  if (r.rating === 3) return `Thanks for the honest feedback, ${f}. We've noted it and adjusted how often we follow up. If there's anything else we can do, please reach out. — ${storeName()}`;
  return `${f}, we're sorry about the wait. That's not the experience we want for anyone. Our service manager would like to make it right. Please reply here or call us so we can follow up personally. — ${storeName()}`;
}
const CAPTION_T = [
  u => `Just landed: ${vehName(u)} in ${u.color}. ${u.cond === 'Used' ? (u.miles || 0).toLocaleString() + ' miles. ' : ''}Advertised at ${money(u.price)}.\nCome see it at ${storeName()}. Stock ${u.stock}.\n#${u.make.replace(/\s/g, '')} #${u.model.replace(/\s/g, '')} #CarShopping`,
  u => `Weekend test drive? The ${u.model} ${u.trim} is ready for you.\n${money(u.price)} advertised · stock ${u.stock} · ${storeName()}\nDM us or tap to book a time.`,
  u => `${u.color} ${u.model} ${u.trim}. Clean, sharp, and ready to go.\nAsk for stock ${u.stock} at ${storeName()}.\nPrice ${money(u.price)} (plus tax, title, license).`,
];

window.DBX = { S, $, $$, esc, money, uid, clamp, load, save, PREFIX, META_KEY, DEMO_ID, MIN, HR, DAY, now, inWindow, nextOpen, fmtTime, fmtDay, fmtDT, ago, dur, median, pct,
  sampleInventory, vehName, genDraft, genFollowup, genPriceDrop, genReviewReply, CAPTION_T, cues, CUE_LABEL, TOUCH_INFO, WINDOW,
  get meta() { return meta; }, set meta(v) { meta = v; }, saveMeta, get tenants() { return tenants; }, set tenants(v) { tenants = v; },
  get T() { return T; }, set T(v) { T = v; }, get st() { return st; }, set st(v) { st = v; }, saveSt, get live() { return live; }, set live(v) { live = v; },
  unitOf, leadOf, isDemo, storeName, rep };
})();
