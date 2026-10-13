/* Dealer Bot demo: simulated state, seeding and actions. */
(() => {
'use strict';
const D = window.DBX; const { S, MIN, HR, DAY, uid, now, inWindow, nextOpen, fmtTime, genDraft, genFollowup, genPriceDrop, genReviewReply, CAPTION_T, vehName, money } = D;
const MANAGER_ONLY = ['price-match', 'price-drop', 'social', 'review'];

function seedState(t) {
  const n = now(); const inv = D.sampleInventory(t);
  const stockMap = {}; S.inventory.forEach((u, i) => stockMap[u.stock] = inv[i % inv.length].stock);
  const st = { v: 2, _off: D.meta.clockOffset || 0, createdAt: n, inventory: inv, leads: [], queue: [], appts: [], posts: [], reviews: [], drops: [], events: [],
    stats: { created: 0, approvedAsIs: 0, edited: 0, rejected: 0, sent: 0, held: 0 }, incomingIdx: 0, seq: 200 };
  D.st = st;
  for (const s of S.leads) {
    const l = { ...s, stock: stockMap[s.stock], receivedAt: n - s.ago * MIN, history: [], cadence: [], messages: [], firstResponseAt: null, sold: false };
    delete l.ago;
    l.history.push({ t: l.receivedAt, k: 'lead', title: `Lead received · ${l.source}`, sub: l.service });
    l.history.push({ t: l.receivedAt + 1000, k: 'auto', title: 'CRM auto-response', sub: 'your existing template' });
    if (s.sentAfter) {
      const at = l.receivedAt + s.sentAfter * 1000; l.firstResponseAt = at;
      l.history.push({ t: at - 15000, k: 'draft', title: 'Personal reply drafted', sub: 'Dealer Bot' });
      l.history.push({ t: at, k: 'sent', title: `Email sent · ${D.dur(s.sentAfter)} after lead`, sub: 'approved by Morgan Lee' });
      l.history.push({ t: at, k: 'sms', title: l.sms ? 'SMS sent' : 'SMS held', sub: l.sms ? 'consent documented' : 'no documented text consent' });
      l.cadence = makeCadence(l.receivedAt, at);
      st.stats.sent++; st.stats.created++; if (l.id === 'L110') st.stats.edited++; else st.stats.approvedAsIs++;
    }
    if (s.reply) { const rt = l.firstResponseAt + 9 * MIN; l.messages.push({ t: rt, dir: 'in', text: s.reply }); l.history.push({ t: rt, k: 'in', title: 'Customer replied', sub: '“' + s.reply + '”' }); stopCadence(l, 'customer replied'); }
    if (s.status === 'staff') { l.history.push({ t: l.firstResponseAt + 20 * MIN, k: 'staff', title: 'Staff handling', sub: 'marked by Jamie Cole' }); stopCadence(l, 'staff takeover'); }
    delete l.sentAfter; delete l.reply;
    st.leads.push(l);
    if (l.status === 'new') addReplyDraft(l, true);
  }
  // seeded follow-up Day 1 draft for a lead that went quiet
  const dana = st.leads.find(l => l.id === 'L107'); if (dana) { const tch = dana.cadence.find(c => c.day === 1); if (tch) { tch.status = 'drafted'; addQueue({ type: 'followup', leadId: dana.id, day: 1, ...genFollowup(dana, 1) }, true); } }
  // appointments
  const riley = st.leads.find(l => l.id === 'L109'); const tmr = new Date(n + DAY); tmr.setHours(11, 0, 0, 0);
  st.appts.push({ id: 'A1', leadId: riley.id, start: tmr.getTime(), status: 'confirmed', reminder: 'scheduled' });
  riley.history.push({ t: riley.firstResponseAt + 15 * MIN, k: 'appt', title: 'Test drive booked', sub: D.fmtDT(tmr.getTime()) });
  const priya = st.leads.find(l => l.id === 'L111'); const d2 = new Date(n + 2 * DAY); d2.setHours(16, 0, 0, 0);
  st.appts.push({ id: 'A2', leadId: priya.id, start: d2.getTime(), status: 'pending', reminder: 'not yet' });
  // competitor drops (fictional, demo tenant only; live tenants use real matches)
  if (D.isDemo()) st.drops = S.competitorDrops.map(d => ({ ...d, stock: stockMap[d.stock], t: n - d.ago * MIN, status: 'open' }));
  if (D.isDemo()) { const d = st.drops[0]; queuePriceMatch(d, true); }
  // social: one scheduled, one pending approval
  const u1 = inv[3], u2 = inv[0]; const p1 = new Date(n + 2 * DAY); p1.setHours(12, 0, 0, 0); const p2 = new Date(n + 3 * DAY); p2.setHours(17, 0, 0, 0);
  st.posts.push({ id: 'P1', stock: u1.stock, platform: 'Instagram', caption: CAPTION_T[0](u1), at: p1.getTime(), status: 'scheduled' });
  const p2o = { id: 'P2', stock: u2.stock, platform: 'Facebook', caption: CAPTION_T[1](u2), at: p2.getTime(), status: 'pending' }; st.posts.push(p2o);
  addQueue({ type: 'social', postId: 'P2', title: `Facebook post · ${vehName(u2)}`, body: p2o.caption }, true);
  st.reviews = S.reviews.map(r => ({ ...r, t: n - r.ago * MIN, status: 'new', reply: null }));
  const r2 = st.reviews.find(r => r.id === 'R2'); r2.status = 'drafted'; addQueue({ type: 'review', reviewId: 'R2', title: `Review reply · ${r2.author} · ${r2.rating}★`, body: genReviewReply(r2) }, true);
  return st;
}
function makeCadence(recv, sentAt) {
  const d0 = new Date(recv); const at = k => { const d = new Date(d0); d.setDate(d.getDate() + k); d.setHours(10, 0, 0, 0); return d.getTime(); };
  return [{ day: 0, label: 'Day 0: first response', due: sentAt, status: 'sent' }, { day: 1, label: 'Day 1', due: at(1), status: 'scheduled' },
    { day: 3, label: 'Day 3', due: at(3), status: 'scheduled' }, { day: 7, label: 'Day 7', due: at(7), status: 'scheduled' }];
}
function stopCadence(l, why) { for (const c of l.cadence) if (c.status === 'scheduled' || c.status === 'drafted') { c.status = 'stopped'; c.why = why; }
  D.st.queue.forEach(q => { if (q.leadId === l.id && q.type === 'followup' && q.status === 'pending') q.status = 'cancelled'; }); }
function addQueue(o, silent) {
  const st = D.st; const q = Object.assign({ id: 'Q' + (++st.seq), createdAt: now(), status: 'pending', edited: false, channel: 'email' }, o);
  if (!q.title) { const l = D.leadOf(q.leadId); q.title = ({ reply: 'First reply', followup: `Day ${q.day} follow-up`, 'price-drop': 'Price-drop alert', 'price-match': 'Price-match decision' }[q.type] || q.type) + (l ? ` · ${l.first} ${l.last}` : ''); }
  q.orig = q.body; st.queue.unshift(q); st.stats.created++; return q;
}
function addReplyDraft(l, silent) {
  const tone = l.lang === 'es' ? 'spanish' : 'friendly'; const g = genDraft(l, tone, 0);
  l.status = 'drafted'; if (!l.history.some(h => h.k === 'draft')) l.history.push({ t: now(), k: 'draft', title: 'Personal reply drafted', sub: 'Dealer Bot · waiting for approval' });
  return addQueue({ type: 'reply', leadId: l.id, tone, variant: 0, ...g }, silent);
}
function queuePriceMatch(d, silent) {
  const u = D.unitOf(d.stock); const c = S.COMPETITORS.find(x => x.id === d.comp) || { name: d.compName || 'Competitor' };
  d.status = 'queued';
  return addQueue({ type: 'price-match', dropId: d.id, stock: d.stock, matchPrice: d.to, title: `Price-match decision · ${vehName(u)}`,
    body: `${c.name} now advertises a comparable ${u.model} ${u.trim} at ${money(d.to)} (yours: ${money(u.price)}).\nApprove to match at ${money(d.to)} on stock ${u.stock} and draft price-drop alerts to interested shoppers.\nThe competitor's price is never quoted to customers. The final price is your manager's decision.` }, silent);
}
const canApprove = q => D.meta.role === 'manager' || !MANAGER_ONLY.includes(q.type);
const customerFacing = q => ['reply', 'followup', 'price-drop', 'reminder'].includes(q.type);

/* approve: customer messages respect the send window; returns 'sent' | 'scheduled' */
function approve(q) {
  const st = D.st; if (q.status !== 'pending') return q.status;
  if (q.body !== q.orig) q.edited = true;
  q.approvedAt = now(); q.approvedBy = D.meta.role === 'manager' ? 'Morgan Lee' : 'Jamie Cole';
  if (q.edited) st.stats.edited++; else st.stats.approvedAsIs++;
  if (customerFacing(q) && !inWindow(now())) { q.status = 'scheduled'; q.scheduledFor = nextOpen(now()); st.stats.held++;
    const l = D.leadOf(q.leadId); if (l) l.history.push({ t: now(), k: 'hold', title: `Approved · scheduled ${fmtTime(q.scheduledFor)}`, sub: 'held for the 9:00 a.m.–8:00 p.m. send window' });
    return 'scheduled'; }
  applySend(q); return 'sent';
}
function applySend(q) {
  const st = D.st; const t = now(); q.status = 'sent'; q.sentAt = t; st.stats.sent++;
  const l = D.leadOf(q.leadId);
  if (q.type === 'reply' && l) {
    const first = !l.firstResponseAt; if (first) l.firstResponseAt = t;
    const rs = (t - l.receivedAt) / 1000; q.responseSec = rs;
    l.history.push({ t, k: 'sent', title: `Email sent${first ? ' · ' + D.dur(rs) + ' after lead' : ''}`, sub: `approved by ${q.approvedBy}` });
    l.history.push({ t, k: 'sms', title: l.sms ? 'SMS sent' : 'SMS held', sub: l.sms ? 'consent documented' : 'no documented text consent' });
    if (!['replied', 'appointment', 'staff', 'sold'].includes(l.status)) l.status = 'sent';
    if (!l.cadence.length) l.cadence = makeCadence(l.receivedAt, t);
    st.events.push({ t, k: 'answered', leadId: l.id, sec: rs });
  } else if (q.type === 'followup' && l) {
    const c = l.cadence.find(c => c.day === q.day); if (c) { c.status = 'sent'; c.sentAt = t; }
    l.history.push({ t, k: 'sent', title: `Day ${q.day} follow-up sent`, sub: `approved by ${q.approvedBy}` });
  } else if (q.type === 'price-drop' && l) {
    l.history.push({ t, k: 'sent', title: 'Price-drop alert sent', sub: q.subject });
  } else if (q.type === 'reminder' && l) {
    const a = st.appts.find(a => a.id === q.apptId); if (a) a.reminder = 'sent';
    l.history.push({ t, k: 'sent', title: 'Appointment reminder sent', sub: q.subject });
  } else if (q.type === 'price-match' && q.live) {
    q.result = D.applyLiveMatch(q);
  } else if (q.type === 'price-match') {
    const u = D.unitOf(q.stock); const d = st.drops.find(d => d.id === q.dropId); if (d) d.status = 'matched';
    const r = reprice(u, q.matchPrice, true); q.result = r;
  } else if (q.type === 'social') {
    const p = st.posts.find(p => p.id === q.postId); if (p) { p.status = 'scheduled'; p.caption = q.body; }
  } else if (q.type === 'review') {
    const r = st.reviews.find(r => r.id === q.reviewId); if (r) { r.status = 'replied'; r.reply = q.body; }
  }
}
function reject(q) { if (q.status !== 'pending') return; q.status = 'rejected'; D.st.stats.rejected++;
  const l = D.leadOf(q.leadId); if (l) { l.history.push({ t: now(), k: 'rej', title: 'Draft rejected', sub: q.title });
    if (q.type === 'reply' && l.status === 'drafted') l.status = 'new'; }
  if (q.type === 'price-match') { const d = D.st.drops.find(d => d.id === q.dropId); if (d) d.status = 'open'; }
  if (q.type === 'social') { const p = D.st.posts.find(p => p.id === q.postId); if (p) p.status = 'rejected'; }
  if (q.type === 'review') { const r = D.st.reviews.find(r => r.id === q.reviewId); if (r) r.status = 'new'; }
}
/* reprice a unit; lower price -> price-drop drafts for matching shoppers */
function reprice(u, newP, viaMatch) {
  const st = D.st; const old = u.price; u.was = old; u.price = Math.round(newP); let drafts = 0;
  if (newP < old) {
    const matches = st.leads.filter(l => { const lu = D.unitOf(l.stock); return lu && lu.model === u.model && !['sold', 'staff', 'optout'].includes(l.status); });
    for (const l of matches) { addQueue({ type: 'price-drop', leadId: l.id, stock: u.stock, ...genPriceDrop(l, u, old, u.price) }); drafts++; }
  }
  st.events.push({ t: now(), k: 'reprice', stock: u.stock, from: old, to: u.price, viaMatch });
  return { drafts, old, now: u.price };
}
function simulateLead() {
  const st = D.st; const src = S.incoming[st.incomingIdx % S.incoming.length]; st.incomingIdx++;
  const inv = st.inventory; const idx = S.inventory.findIndex(u => u.stock === src.stock);
  const stock = D.isDemo() || (T0brand() === 'Chevrolet') ? src.stock : inv[(idx < 0 ? st.incomingIdx : idx) % inv.length].stock;
  const l = { ...src, id: 'L' + (++st.seq), stock, receivedAt: now(), status: 'new', unread: true, drafting: true, draftAt: now() + 2200, history: [], cadence: [], messages: [], firstResponseAt: null };
  if (st.incomingIdx > S.incoming.length) l.email = l.email.replace('@', st.incomingIdx + '@');
  l.history.push({ t: l.receivedAt, k: 'lead', title: `Lead received · ${l.source}`, sub: l.service });
  l.history.push({ t: l.receivedAt + 1000, k: 'auto', title: 'CRM auto-response', sub: 'your existing template' });
  st.leads.unshift(l); return l;
}
const T0brand = () => (D.T.brands && D.T.brands[0]) || 'Chevrolet';
function customerReply(l) {
  const u = D.unitOf(l.stock); const text = l.lang === 'es' ? '¡Gracias! ¿Puedo hacer una prueba de manejo el sábado por la mañana?' : `Thanks! Saturday morning works. Can I test drive the ${u ? u.model : 'vehicle'} around 10?`;
  const t = now(); l.messages.push({ t, dir: 'in', text }); l.history.push({ t, k: 'in', title: 'Customer replied', sub: '“' + text + '”' });
  l.status = 'replied'; l.unread = true; stopCadence(l, 'customer replied'); st_event('reply', l);
}
function st_event(k, l) { D.st.events.push({ t: now(), k, leadId: l && l.id }); }
function book(l, start) {
  const st = D.st; const ex = st.appts.find(a => a.leadId === l.id && a.status !== 'cancelled');
  if (ex) { ex.start = start; ex.status = 'confirmed'; ex.reminder = 'scheduled'; l.history.push({ t: now(), k: 'appt', title: 'Test drive rescheduled', sub: D.fmtDT(start) }); return ex; }
  const a = { id: 'A' + (++st.seq), leadId: l.id, start, status: 'confirmed', reminder: 'scheduled' }; st.appts.push(a);
  l.status = 'appointment'; stopCadence(l, 'appointment set'); l.history.push({ t: now(), k: 'appt', title: 'Test drive booked', sub: D.fmtDT(start) }); st_event('appt', l); return a;
}
/* background: finish drafting new leads, send held messages when the window opens */
function tick() {
  const st = D.st; if (!st) return false; let changed = false; const t = now();
  for (const l of st.leads) if (l.drafting && t >= l.draftAt) { l.drafting = false; addReplyDraft(l); changed = 'draft:' + l.id; }
  for (const q of st.queue) if (q.status === 'scheduled' && t >= q.scheduledFor && inWindow(t)) { applySend(q); changed = changed || 'sent'; }
  return changed;
}
Object.assign(D, { seedState, addQueue, addReplyDraft, queuePriceMatch, approve, reject, applySend, reprice, simulateLead, customerReply, book, tick, canApprove, customerFacing, stopCadence, MANAGER_ONLY, makeCadence });
})();
