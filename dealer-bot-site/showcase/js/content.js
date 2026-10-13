// Copy + line-art icons. No prices, stats, or customer numbers anywhere.
const svg = (inner, vb = '0 0 24 24') => `<svg viewBox="${vb}" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;

export const ICONS = {
  tag: svg('<path d="M3 12.2V4.5A1.5 1.5 0 0 1 4.5 3h7.7l8.5 8.5a1.5 1.5 0 0 1 0 2.1l-7 7a1.5 1.5 0 0 1-2.1 0z"/><circle cx="8" cy="8" r="1.5"/>'),
  scales: svg('<path d="M12 4v16M7.5 20h9M5 7h14"/><circle cx="12" cy="4" r="1"/><path d="M5 7l-2.6 6a2.6 2.6 0 0 0 5.2 0z"/><path d="M19 7l-2.6 6a2.6 2.6 0 0 0 5.2 0z"/>'),
  drop: svg('<path d="M3 6.5l6 6 4-4 7.5 7.5"/><path d="M20.5 11v5h-5"/>'),
  manager: svg('<circle cx="10" cy="7.8" r="3.4"/><path d="M3.5 20c.8-3.6 3.4-5.6 6.5-5.6 1.4 0 2.7.4 3.8 1.1"/><path d="M15 18.2l2 2 4-4.6"/>'),
  lead: svg('<path d="M4 5h16a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 20 17h-9.5L6 20.5V17H4a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 4 5z"/><path d="M12.8 7.8l-2.6 3.4h3.4l-2.6 3.4"/>'),
  follow: svg('<path d="M20 12a8 8 0 0 1-13.7 5.6"/><path d="M4 12a8 8 0 0 1 13.7-5.6"/><path d="M17.9 3v3.7h-3.7"/><path d="M6.1 21v-3.7h3.7"/><rect x="8.6" y="9.6" width="6.8" height="4.8" rx=".8"/><path d="M8.8 10.1l3.2 2.3 3.2-2.3"/>'),
  queue: svg('<rect x="4" y="7.5" width="16" height="13" rx="2.2"/><path d="M6.5 4.8h11M9 2.5h6"/><path d="M8.6 14.2l2.4 2.4 4.6-4.9"/>'),
  calendar: svg('<rect x="3.5" y="5" width="17" height="15.5" rx="2.4"/><path d="M3.5 9.5h17M8 3v4M16 3v4"/><path d="M7 17.2l.9-1.9c.2-.4.6-.7 1.1-.7h6c.5 0 .9.3 1.1.7l.9 1.9v1H7z"/><path d="M8.6 18.2v.6M15.4 18.2v.6"/>'),
  crm: svg('<ellipse cx="11" cy="5.5" rx="7" ry="2.5"/><path d="M4 5.5v6c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-6"/><path d="M4 11.5v6c0 1.4 3.1 2.5 7 2.5"/><path d="M15 18h6m0 0l-2.2-2.2M21 18l-2.2 2.2"/>'),
  posts: svg('<rect x="3.5" y="3.5" width="17" height="17" rx="3.2"/><circle cx="9" cy="9" r="1.8"/><path d="M20.5 15.5l-5-5-10 10"/>'),
  reels: svg('<rect x="3.5" y="3.5" width="17" height="17" rx="4"/><path d="M3.5 8.5h17M8 3.5l2.4 5M13.6 3.5l2.4 5"/><path d="M10.4 12v5.2l4.4-2.6z"/>'),
  reviews: svg('<path d="M12 3.8l2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 16.1l-4.8 2.6.9-5.4-3.9-3.8 5.4-.8z"/>'),
  ads: svg('<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>'),
  schedule: svg('<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 9.5h17M8 3v4M16 3v4M7.5 13h2M11 13h2M14.5 13h2M7.5 16.5h2M11 16.5h2"/>'),
  insights: svg('<path d="M4 20V4M4 20h16"/><path d="M8 16.5v-4M12 16.5v-8M16 16.5v-6M20 16.5V7"/>'),
  close: svg('<path d="M6 6l12 12M18 6L6 18"/>'),
  plus: svg('<path d="M12 5v14M5 12h14"/>'),
  back: svg('<path d="M15 5l-7 7 7 7"/>'),
  signal: svg('<path d="M4 18v-2M8.5 18v-5M13 18v-8M17.5 18V6.5" stroke-width="2.2"/>'),
  wifi: svg('<path d="M3.5 9.5a12 12 0 0 1 17 0M6.5 12.8a7.5 7.5 0 0 1 11 0M9.5 16a3 3 0 0 1 5 0" stroke-width="1.8"/>'),
  battery: svg('<rect x="2.5" y="7" width="17" height="10" rx="2.6" stroke-width="1.3"/><rect x="4.4" y="8.9" width="11.5" height="6.2" rx="1.2" fill="currentColor" stroke="none"/><path d="M21.3 10.5v3" stroke-width="1.8"/>'),
};

// Small monochrome UI illustrations (no real figures).
const bars = (n, y0 = 0) => Array.from({ length: n }, (_, i) => `<rect x="0" y="${y0 + i * 16}" width="${[82, 64, 74, 52, 68][i % 5]}%" height="6" rx="3" fill="rgba(255,255,255,${i ? .16 : .38})"/>`).join('');
export const VISUALS = {
  reads: `<div class="viz viz-flow"><div class="vcard"><span class="ex">Example</span><small>Your website</small><div class="vt">Vehicle listing</div><div class="vprice"><em>Advertised price</em><i></i></div></div><div class="varrow">${svg('<path d="M4 12h15m0 0l-5-5m5 5l-5 5"/>')}</div><div class="vcard vchat"><small>Dealer Bot reply</small><p>Same number the shopper sees on your site.</p><div class="vprice"><i></i></div></div></div>`,
  match: `<div class="viz viz-match"><span class="ex">Example</span><div class="vrow"><b>Chevy</b><span>vs</span><b>Chevy</b></div><div class="vrow"><b>Cadillac</b><span>vs</span><b>Cadillac</b></div><div class="vrow off"><b>Chevy</b><span>vs</span><b>Other brand</b><em>skipped</em></div></div>`,
  drop: `<div class="viz viz-drop"><span class="ex">Example</span><svg viewBox="0 0 300 90" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M10 26 H120 L150 58 H290" stroke="rgba(255,255,255,.9)"/><circle cx="150" cy="58" r="5" fill="#000"/><path d="M150 70v12" stroke-dasharray="2 3" stroke="rgba(255,255,255,.4)"/></svg><div class="vnote">Price moved → follow-up drafted for review</div></div>`,
  approval: `<div class="viz viz-queue"><div class="qrow"><i></i><span>Price reply · drafted</span><b>Approve</b></div><div class="qrow"><i></i><span>Price-match suggestion</span><b>Approve</b></div><div class="qrow dim"><i></i><span>Waiting on manager</span><b>Hold</b></div></div>`,
};

export const PRICING = {
  reads: { icon: 'tag', chip: 'Live price reads', kicker: 'Advertised price', title: 'Reads your price. Live.',
    body: "Dealer Bot reads the advertised price straight from the dealership's own website, so every reply quotes the same number the shopper is already looking at.",
    points: ["Pulled from your own listings", 'No retyping, no stale sheets', 'The number your site shows is the number it uses'] },
  match: { icon: 'scales', chip: 'Same-brand price match', kicker: 'Price-match intelligence', title: 'Chevy vs Chevy. Cadillac vs Cadillac.',
    body: 'When a shopper brings up another offer, Dealer Bot compares like for like: same brand, comparable vehicle. Then it suggests how your team could respond.',
    points: ['Same-make comparisons only', 'Suggestions, never automatic promises', 'Your manager signs off first'] },
  drop: { icon: 'drop', chip: 'Price-drop follow-ups', kicker: 'Follow-up triggers', title: 'A price drop is a reason to reach out.',
    body: 'When the price moves on a vehicle a shopper asked about, Dealer Bot drafts a timely, personal follow-up so the conversation picks right back up.',
    points: ['Triggered by changes on your own site', 'Written fresh for each shopper', 'Queued for approval before it sends'] },
  approval: { icon: 'manager', chip: 'Manager approval', kicker: 'Human in the loop', title: 'No price talk without a manager.',
    body: "Anything that mentions price lands in a manager's queue first. Approve it, edit it, or hold it. Nothing about price goes out on its own.",
    points: ['One-tap approve or edit', 'Hold anything that needs a call', 'Your desk stays in control'] },
};

export const APPS = [
  { key: 'posts', label: 'Posts', title: 'Inventory posts.', body: 'Vehicles on your lot become polished, on-brand posts, drafted from your live inventory and lined up for approval.', points: ['Drafted from real inventory', 'Your voice, your branding', 'Approved before anything posts'] },
  { key: 'reels', label: 'Reels', title: 'Walkaround reels.', body: 'Short vertical videos of fresh arrivals, cut and captioned for the feeds your shoppers scroll every day.', points: ['Vertical, feed-ready formats', 'Captions written for each vehicle', 'Reviewed by your team first'] },
  { key: 'reviews', label: 'Reviews', title: 'Review replies.', body: 'Every review gets a thoughtful, on-brand reply, drafted for your team to approve and send.', points: ['Warm replies to praise', 'Careful replies to concerns', 'Nothing sends without you'] },
  { key: 'ads', label: 'Local Ads', title: 'Local ads.', body: 'Put the vehicles on your lot in front of shoppers nearby, with ad creative drafted straight from your inventory.', points: ['Built around your actual lot', 'Aimed at your local market', 'Creative you approve'] },
  { key: 'schedule', label: 'Calendar', title: 'Content calendar.', body: 'See every scheduled post in one place. Drag things around, fill the gaps, and keep a steady rhythm across channels.', points: ['One view for every channel', 'Easy to rearrange', 'Always know what goes out next'] },
  { key: 'insights', label: 'Insights', title: 'Insights, in plain English.', body: "See what's working across your channels, which posts pulled shoppers in, and what to post next. No spreadsheets required.", points: ['Plain-language summaries', 'What worked, and why', 'Ideas for what to post next'] },
];

export const FEATURES = [
  { key: 'lead', icon: 'lead', kicker: 'Lead response', title: 'Every lead. Answered in minutes.', short: 'A thoughtful, personal reply while the shopper is still thinking about the car.',
    body: 'New internet leads get a real answer in minutes, not hours. Dealer Bot reads the question, knows your inventory, and replies like your best salesperson would, while the shopper is still on your site.',
    points: ['Replies that answer the actual question', 'Grounded in your real inventory', 'Hands off to your team whenever you want'], wide: true },
  { key: 'queue', icon: 'queue', kicker: 'Approval queue', title: 'A human approves what matters.', short: 'Your team sees the drafts that count before they go out.',
    body: 'Sensitive replies, especially anything about price, wait in a clean approval queue. Approve with a tap, edit in place, or take the conversation over yourself.',
    points: ['One queue for the whole team', 'Approve, edit, or take over', 'Clear view of what is waiting'] },
  { key: 'follow', icon: 'follow', kicker: 'Follow-ups', title: 'Follow-ups that never repeat.', short: 'Every touch is written fresh from the conversation so far.',
    body: 'No copy-paste cadences and no sending the same line twice. Each follow-up picks up where the last conversation left off, so shoppers hear from a person, not a template.',
    points: ['Written from the conversation history', 'Never the same message twice', 'Timed to feel natural'] },
  { key: 'appt', icon: 'calendar', kicker: 'Appointments', title: 'Booked. Through sold.', short: 'From first reply to appointment, and all the way to the deal.',
    body: 'Dealer Bot moves the conversation toward a showroom visit, books the appointment, and keeps things warm until the deal is done.',
    points: ['Suggests times that work', 'Confirms and reminds', 'Stays with the shopper through sold'] },
  { key: 'crm', icon: 'crm', kicker: 'CRM logging', title: 'Logged back to your CRM.', short: 'Every message and appointment, right where your team already works.',
    body: 'Conversations, appointments, and notes are written back to the CRM your team already lives in, so nobody has to copy anything by hand.',
    points: ['Conversations saved automatically', 'Appointments where you expect them', 'No double entry'] },
];

// Side-view line-art silhouettes for the showroom band (viewBox 0 0 240 90, ground y = 72).
const wheels = (a, b, r = 12) => `<circle cx="${a}" cy="66" r="${r}"/><circle cx="${a}" cy="66" r="${r * 0.45}"/><circle cx="${b}" cy="66" r="${r}"/><circle cx="${b}" cy="66" r="${r * 0.45}"/>`;
export const SILHOUETTES = [
  { label: 'Sedan', path: `<path d="M16 66 L16 58 Q18 50 34 48 L72 44 Q92 28 118 26 Q148 25 170 42 L206 47 Q222 50 224 60 L224 66 L199 66 A17 17 0 0 0 165 66 L75 66 A17 17 0 0 0 41 66 Z"/><path d="M80 44 L96 33 Q108 30 120 30 L146 31 Q154 34 162 42 Z"/><path d="M121 30 L121 43"/>${wheels(58, 182)}` },
  { label: 'SUV', path: `<path d="M14 66 L14 42 Q14 34 22 30 L40 20 Q46 17 54 17 L150 17 Q160 17 168 24 L184 38 L212 42 Q226 45 226 56 L226 66 L203 66 A18 18 0 0 0 167 66 L77 66 A18 18 0 0 0 41 66 Z"/><path d="M40 36 L50 23 L96 23 L96 36 Z M102 23 L148 23 Q156 23 162 28 L172 36 L102 36 Z"/>${wheels(59, 185, 13)}` },
  { label: 'Pickup', path: `<path d="M12 66 L12 42 L92 42 L92 24 Q92 18 98 18 L142 18 Q150 18 156 26 L168 40 L212 44 Q228 47 228 58 L228 66 L205 66 A18 18 0 0 0 169 66 L81 66 A18 18 0 0 0 45 66 Z"/><path d="M100 24 L140 24 Q146 24 150 30 L158 40 L100 40 Z"/><path d="M92 42 L92 60"/>${wheels(63, 187, 13)}` },
  { label: 'Coupe', path: `<path d="M14 64 Q14 57 28 55 L62 52 Q96 32 126 31 Q150 31 172 46 L212 51 Q226 54 226 62 L226 66 L203 66 A17 17 0 0 0 169 66 L73 66 A17 17 0 0 0 39 66 L14 66 Z"/><path d="M74 51 Q98 37 124 36 Q144 36 160 47 Z"/>${wheels(56, 186)}` },
  { label: 'Crossover', path: `<path d="M14 66 L14 50 Q16 42 30 38 L54 34 L76 22 Q82 19 90 19 L152 19 Q162 19 170 26 L186 40 L212 44 Q226 47 226 57 L226 66 L202 66 A17 17 0 0 0 168 66 L76 66 A17 17 0 0 0 42 66 Z"/><path d="M62 36 L80 25 L122 25 L122 37 Z M128 25 L150 25 Q158 25 164 30 L174 38 L128 38 Z"/>${wheels(59, 185, 12.5)}` },
];

export const HERO_FALLBACK_SVG = `<svg viewBox="0 0 480 160" fill="none" stroke="rgba(255,255,255,.9)" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M22 118 Q20 104 34 98 L96 84 Q150 50 206 46 L262 46 Q300 50 330 70 L420 82 Q452 88 458 104 L460 118 L412 118 A30 30 0 0 0 352 118 L150 118 A30 30 0 0 0 90 118 Z"/><path d="M160 80 Q196 56 236 54 L262 54 Q288 58 306 72 Z"/><circle cx="120" cy="118" r="24"/><circle cx="120" cy="118" r="12"/><circle cx="382" cy="118" r="25"/><circle cx="382" cy="118" r="12"/><path d="M430 90 L452 94" stroke="#fff" stroke-width="2.4"/><path d="M40 140 H440" stroke="rgba(255,255,255,.18)"/></svg>`;
