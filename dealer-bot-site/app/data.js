/* Dealer Bot demo: seed data. EVERYTHING HERE IS FICTIONAL: Example Motors, all shoppers, staff,
   emails (@example.com), 555-01xx phones, VIN-like IDs, prices and competitor names. */
(function () {
  const MIN = 60e3, HR = 60 * MIN;
  const COMPETITORS = [
    { id: 'north', name: 'Example North Auto', dist: '6 mi' },
    { id: 'valley', name: 'Example Valley Motors', dist: '11 mi' },
    { id: 'harbor', name: 'Example Harbor Auto', dist: '18 mi' },
  ];
  // [stock, year, model, trim, color, cond, price, compDeltas[north,valley,harbor], mileage]
  const UNITS = [
    ['EX1234', 2026, 'Silverado 1500', 'LT', 'Black', 'New', 52490, [600, -400, 900]],
    ['EX1240', 2026, 'Silverado 1500', 'RST', 'Summit White', 'New', 58995, [-700, 300, -200]],
    ['EX1251', 2026, 'Silverado 1500', 'Custom', 'Radiant Red', 'New', 46880, [450, 800, 250]],
    ['EX2107', 2026, 'Equinox', 'LT', 'Sterling Gray', 'New', 31740, [-750, 200, 350]],
    ['EX2111', 2026, 'Equinox', 'LT', 'Mosaic Black', 'New', 31990, [-500, 150, 600]],
    ['EX2130', 2026, 'Equinox', 'RS', 'Summit White', 'New', 34480, [300, 500, -250]],
    ['EX2202', 2026, 'Equinox EV', 'LT', 'Riptide Blue', 'New', 35100, [200, -300, 400]],
    ['EX3015', 2026, 'Trax', '1RS', 'Cacti Green', 'New', 24890, [150, 400, 300]],
    ['EX3022', 2026, 'Trax', 'LS', 'Summit White', 'New', 21995, [-200, 100, 250]],
    ['EX3110', 2026, 'Trailblazer', 'RS', 'Mosaic Black', 'New', 29640, [350, -150, 500]],
    ['EX3208', 2026, 'Traverse', 'LT', 'Summit White', 'New', 43770, [-300, 650, 200]],
    ['EX4001', 2026, 'Colorado', 'Z71', 'Sterling Gray', 'New', 44250, [500, 300, 700]],
    ['EX4120', 2026, 'Blazer EV', 'RS', 'Iridescent Pearl', 'New', 55995, [-900, -400, 300]],
    ['EX4133', 2026, 'Blazer', 'RS', 'Radiant Red', 'New', 47180, [250, 550, -100]],
    ['EX5010', 2026, 'Tahoe', 'LT', 'Black', 'New', 67995, [800, -500, 1200]],
    ['EX5102', 2026, 'Suburban', 'Premier', 'Dark Ash', 'New', 81450, [600, 900, -300]],
    ['U7781', 2025, 'Tahoe', 'Z71', 'Black', 'Used', 64900, [-1200, 400, 900], 12400],
    ['U7802', 2024, 'Colorado', 'Trail Boss', 'Sand Dune', 'Used', 38900, [700, 1100, -300], 21800],
    ['U7815', 2023, 'Silverado 1500', 'RST', 'Northsky Blue', 'Used', 41500, [-800, 500, 1400], 33100],
    ['U7830', 2022, 'Equinox', 'Premier', 'Mosaic Black', 'Used', 24750, [400, -350, 650], 41250],
  ];
  const inventory = UNITS.map((u, i) => ({
    stock: u[0], year: u[1], make: 'Chevrolet', model: u[2], trim: u[3], color: u[4], cond: u[5], price: u[6], was: null,
    miles: u[8] || 0, vin: 'EXAMPLEVIN' + String(i + 1).padStart(7, '0'),
    comps: { north: u[6] + u[7][0], valley: u[6] + u[7][1], harbor: u[6] + u[7][2] },
  }));

  // leads: minutesAgo is converted to absolute time at seed
  const L = (o) => o;
  const leads = [
    L({ id: 'L101', first: 'Jordan', last: 'Sample', email: 'jordan.sample@example.com', phone: '415-555-0142', source: 'CarGurus', service: 'New Car Inquiry', stock: 'EX1234', ago: 4, status: 'new', unread: true, sms: false, pref: 'evening', lang: 'en', timeframe: 'Within 30 days', trade: '2020 sedan · 48,000 mi', comments: "My lease ends in November and I'd like to move fast. Is the black one still available? Also have a trade." }),
    L({ id: 'L102', first: 'Lucía', last: 'Hernández', email: 'lucia.h@example.com', phone: '415-555-0161', source: 'Facebook', service: 'Lead ad form', stock: 'EX3208', ago: 12, status: 'new', unread: true, sms: true, pref: 'any', lang: 'es', timeframe: 'This month', comments: '¿Tienen la Traverse en blanco? Prefiero hablar en español.' }),
    L({ id: 'L103', first: 'Maya', last: 'Torres', email: 'maya.t@example.com', phone: '415-555-0117', source: 'TrueCar', service: 'Price certificate', stock: 'EX2107', ago: 18, status: 'new', unread: false, sms: true, pref: 'text', lang: 'en', timeframe: 'This week', comments: "What's the out-the-door price? I'd be paying cash." }),
    L({ id: 'L104', first: 'Marcus', last: 'Reed', email: 'marcus.r@example.com', phone: '415-555-0188', source: 'Cars.com', service: 'Check availability', stock: 'EX4001', ago: 26, status: 'new', unread: true, sms: false, pref: 'email', lang: 'en', timeframe: '1–3 months', trade: '2018 pickup · 90,000 mi', comments: 'I have a 2018 pickup with 90k miles to trade. What would it be worth toward the Z71?' }),
    L({ id: 'L105', first: 'Taylor', last: 'Nguyen', email: 'taylor.n@example.com', phone: '415-555-0126', source: 'Website', service: 'Lease inquiry', stock: 'EX2202', ago: 41, status: 'new', unread: true, sms: false, pref: 'email', lang: 'en', timeframe: 'Within 30 days', lease: true, comments: 'Are there any lease specials on the Equinox EV? Looking at 36 months.' }),
    L({ id: 'L106', first: 'Chris', last: 'Patel', email: 'chris.p@example.com', phone: '415-555-0133', source: 'Website', service: 'Contact form', stock: 'U7781', ago: 55, status: 'replied', unread: true, sms: true, pref: 'text', lang: 'en', timeframe: 'This week', comments: 'Is the Tahoe still available? Could I see it Saturday?', sentAfter: 48, reply: 'Saturday morning works. Can I test drive it around 10?' }),
    L({ id: 'L107', first: 'Dana', last: 'Brooks', email: 'dana.b@example.com', phone: '415-555-0152', source: 'Cars.com', service: 'New Car Inquiry', stock: 'EX3015', ago: 70, status: 'sent', unread: false, sms: false, pref: 'email', lang: 'en', timeframe: '1–3 months', comments: "It's a first car for my daughter. Which safety features come standard?", sentAfter: 65 }),
    L({ id: 'L108', first: 'Sam', last: 'Okafor', email: 'sam.o@example.com', phone: '415-555-0174', source: 'Autotrader', service: 'Financing', stock: 'U7802', ago: 85, status: 'staff', unread: false, sms: true, pref: 'phone', lang: 'en', timeframe: 'This month', finance: true, comments: "Need financing. My credit is rebuilding. Is that a problem?", sentAfter: 92 }),
    L({ id: 'L109', first: 'Riley', last: 'Chen', email: 'riley.c@example.com', phone: '415-555-0109', source: 'Facebook', service: 'Lead ad form', stock: 'EX4120', ago: 110, status: 'appointment', unread: false, sms: true, pref: 'text', lang: 'en', timeframe: 'This week', comments: "What's the real-world range in winter? Any EV incentives right now?", sentAfter: 57, reply: 'Thanks! Tomorrow late morning works for a test drive.' }),
    L({ id: 'L110', first: 'Avery', last: 'Johnson', email: 'avery.j@example.com', phone: '415-555-0145', source: 'CarGurus', service: 'Price inquiry', stock: 'U7815', ago: 130, status: 'sent', unread: false, sms: false, pref: 'email', lang: 'en', timeframe: 'This month', comments: 'Would you take $38k for the RST?', sentAfter: 130 }),
    L({ id: 'L111', first: 'Priya', last: 'Shah', email: 'priya.s@example.com', phone: '415-555-0198', source: 'TrueCar', service: 'Price certificate', stock: 'EX3110', ago: 190, status: 'sent', unread: false, sms: true, pref: 'text', lang: 'en', timeframe: 'This week', comments: 'I have a price certificate and want to confirm it matches your price.', sentAfter: 74 }),
    L({ id: 'L112', first: 'Ben', last: 'Carter', email: 'ben.c@example.com', phone: '415-555-0120', source: 'Autotrader', service: 'Check availability', stock: 'U7830', ago: 320, status: 'sent', unread: false, sms: false, pref: 'email', lang: 'en', timeframe: '1–3 months', comments: "Do you deliver? I'm about 60 miles away.", sentAfter: 210 }),
  ];

  // fresh leads for "Simulate new lead" (cycled)
  const incoming = [
    { first: 'Noah', last: 'Kim', email: 'noah.k@example.com', phone: '415-555-0107', source: 'CarGurus', service: 'New Car Inquiry', stock: 'EX1240', sms: true, pref: 'text', lang: 'en', timeframe: 'This week', comments: 'Is the white RST available this weekend? I want to see it in person.' },
    { first: 'Elena', last: 'Ruiz', email: 'elena.r@example.com', phone: '415-555-0191', source: 'Website', service: 'Test drive request', stock: 'EX2130', sms: false, pref: 'email', lang: 'es', timeframe: 'This month', comments: 'Quisiera probar la Equinox RS. ¿Qué horarios tienen el sábado?' },
    { first: 'Owen', last: 'Price', email: 'owen.p@example.com', phone: '415-555-0138', source: 'TrueCar', service: 'Price certificate', stock: 'EX5010', sms: true, pref: 'phone', lang: 'en', timeframe: 'Within 30 days', trade: '2019 SUV · 61,000 mi', comments: 'Have a trade and a price certificate. What payments would look like on 60 months?' , finance: true },
    { first: 'Grace', last: 'Liu', email: 'grace.l@example.com', phone: '415-555-0115', source: 'Autotrader', service: 'Check availability', stock: 'U7815', sms: false, pref: 'evening', lang: 'en', timeframe: 'This week', comments: 'Is the blue Silverado RST still there? Any accident history?' },
    { first: 'Diego', last: 'Morales', email: 'diego.m@example.com', phone: '415-555-0177', source: 'Cars.com', service: 'New Car Inquiry', stock: 'EX3022', sms: true, pref: 'text', lang: 'en', timeframe: 'This month', comments: 'Looking for a cheap commuter. Is the Trax LS the base price shown?' },
    { first: 'Hannah', last: 'Wells', email: 'hannah.w@example.com', phone: '415-555-0164', source: 'Facebook', service: 'Lead ad form', stock: 'EX4133', sms: false, pref: 'email', lang: 'en', timeframe: '1–3 months', lease: true, comments: 'Interested in leasing the red Blazer RS. What would I need to bring?' },
  ];

  const competitorDrops = [
    { id: 'D1', comp: 'valley', stock: 'EX2107', from: 32690, to: 30990, ago: 35 },
    { id: 'D2', comp: 'north', stock: 'EX1240', from: 58995, to: 57995, ago: 95 },
    { id: 'D3', comp: 'harbor', stock: 'U7781', from: 66200, to: 63700, ago: 160 },
  ];

  const reviews = [
    { id: 'R1', author: 'Kelly M.', rating: 5, platform: 'Google (simulated)', ago: 50, text: 'Quick replies, no pressure, and the Equinox was ready when I arrived. Alex walked me through everything.' },
    { id: 'R2', author: 'Tom B.', rating: 2, platform: 'Google (simulated)', ago: 180, text: 'Waited 40 minutes for my service appointment even though I booked ahead.' },
    { id: 'R3', author: 'Rosa G.', rating: 4, platform: 'Facebook (simulated)', ago: 600, text: 'Great price on my Trax. Paperwork took a while but staff were friendly.' },
    { id: 'R4', author: 'Jamal W.', rating: 5, platform: 'Google (simulated)', ago: 1500, text: 'Traded in my old truck and got a fair appraisal. Would buy here again.' },
    { id: 'R5', author: 'Ann P.', rating: 3, platform: 'Google (simulated)', ago: 2900, text: 'Salesperson was nice but I got a lot of follow-up emails.' },
  ];

  window.DB_SEED = { MIN, HR, COMPETITORS, inventory, leads, incoming, competitorDrops, reviews };
})();
