/* Dealer Bot · For GMs. Everything here runs in the browser. Calculator inputs are saved to localStorage only; nothing is sent anywhere. */
(function () {
  'use strict';
  var KEY = 'dealerbot.gm.calc.v1';
  var REQ_KEY = 'dealerbot.demoRequests'; // same local store the main-site demo form uses
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  /* ---------- reveal on scroll ---------- */
  var els = $$('.reveal-gm');
  if ('IntersectionObserver' in window && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('is-in'); io.unobserve(e.target); } }); }, { rootMargin: '0px 0px -8% 0px', threshold: 0.04 });
    els.forEach(function (e) { io.observe(e); });
  } else els.forEach(function (e) { e.classList.add('is-in'); });

  /* ---------- helpers ---------- */
  function parse(v) { // "1,200" "$4,500" "12%" -> number or null
    if (v == null) return null; var s = String(v).replace(/[$,%\s]/g, ''); if (s === '') return null;
    if (!/^-?\d*\.?\d+$/.test(s)) return NaN; return parseFloat(s);
  }
  function usd(n) { var r = Math.round(n); return (r < 0 ? '\u2212$' : '$') + Math.abs(r).toLocaleString('en-US'); }
  function num(n, d) { return (Math.round(n * Math.pow(10, d || 1)) / Math.pow(10, d || 1)).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: d || 1 }); }
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch (e) { return null; } }
  function save(o) { try { localStorage.setItem(KEY, JSON.stringify(o)); return true; } catch (e) { return false; } }

  /* ---------- calculator ---------- */
  var form = $('#calc-form');
  if (form) {
    var IDS = ['leads', 'resp', 'appt', 'show', 'close', 'gross', 'price'];
    var RULES = { leads: [0, 1e6, 'Enter monthly leads (0 or more).'], appt: [0, 100, 'Enter a percent from 0 to 100.'], show: [0, 100, 'Enter a percent from 0 to 100.'], close: [0, 100, 'Enter a percent from 0 to 100.'], gross: [0, 1e6, 'Enter dollars (0 or more).'], price: [0, 1e7, 'Enter dollars (0 or more).'], resp: [0, 1e5, 'Enter minutes (0 or more).'] };
    var savedNote = $('#saved');
    var state = { in: {}, scen: {} };

    function readAll() {
      var s = { in: {}, scen: {} };
      IDS.forEach(function (id) { s.in[id] = $('#' + id).value; });
      $$('[data-scen]').forEach(function (i) { var k = i.dataset.scen; (s.scen[k] = s.scen[k] || {})[i.dataset.field] = i.value; });
      return s;
    }
    function validate(id, showErr) {
      var el = $('#' + id), err = $('#' + id + '-e'), v = parse(el.value), bad = false, msg = '';
      if (el.value.trim() !== '') { var r = RULES[id]; if (isNaN(v) || v < r[0] || v > r[1]) { bad = true; msg = r[2]; } }
      el.setAttribute('aria-invalid', bad ? 'true' : 'false');
      err.hidden = !bad || !showErr; err.textContent = bad && showErr ? msg : '';
      return bad ? NaN : v;
    }
    function baseline() {
      var v = {}; var ok = true;
      ['leads', 'appt', 'show', 'close', 'gross'].forEach(function (id) { v[id] = validate(id, true); if (v[id] == null || isNaN(v[id])) ok = false; });
      v.price = validate('price', true); v.resp = validate('resp', true);
      return ok ? v : null;
    }
    function chain(leads, a, s, c, g) { var appts = leads * a / 100, shows = appts * s / 100, deals = shows * c / 100; return { appts: appts, shows: shows, deals: deals, gross: deals * g }; }
    function clampPct(x) { return Math.min(100, Math.max(0, x)); }

    function render() {
      var b = baseline();
      var out = $('#out-main'), empty = $('#out-empty');
      var rows = $$('[data-row]');
      if (!b) {
        out.hidden = true; empty.hidden = false;
        $('#scen-empty').hidden = false; $('#scen-note').textContent = '';
        rows.forEach(function (r) { $$('[data-out]', r).forEach(function (c) { c.textContent = '\u2013'; c.className = 'num'; }); });
        return;
      }
      empty.hidden = true; out.hidden = false;
      var base = chain(b.leads, b.appt, b.show, b.close, b.gross);
      var hasPrice = b.price != null && !isNaN(b.price) && b.price > 0;
      var be = $('#be-val'), exp = $('#be-exp');
      if (!hasPrice) { be.textContent = '\u2013'; exp.textContent = 'Add a monthly price above (any number you want to test) to see how many extra deals per month cover it.'; }
      else if (b.gross <= 0) { be.textContent = '\u2013'; exp.textContent = 'Average gross must be above $0 to compute break-even.'; }
      else {
        var n = b.price / b.gross;
        be.textContent = num(n, 2) + (Math.abs(n - 1) < 0.005 ? ' extra deal' : ' extra deals');
        var extraAppts = (b.show > 0 && b.close > 0) ? n / ((b.show / 100) * (b.close / 100)) : null;
        exp.textContent = 'At ' + usd(b.gross) + ' average gross, ' + usd(b.price) + ' a month is covered by ' + num(n, 2) + ' extra deal' + (Math.abs(n - 1) < 0.005 ? '' : 's') + ' a month.' +
          (extraAppts != null ? ' At your current show and close rates that is about ' + num(extraAppts, 1) + ' extra appointments a month.' : '');
      }
      var kv = $('#kv-base');
      var rowsH = [['Appointments set / month', num(base.appts, 1)], ['Shows / month', num(base.shows, 1)], ['Deals / month (your baseline)', num(base.deals, 1)], ['Gross / month (your baseline)', usd(base.gross)]];
      if (hasPrice) {
        rowsH.push(['Dealer Bot price / month (your input)', usd(b.price)]);
        if (base.deals > 0 && b.gross > 0) rowsH.push(['Break-even as a share of your current deals', num(100 * (b.price / b.gross) / base.deals, 1) + '%']);
        if (base.appts > 0) rowsH.push(['Price per baseline appointment', usd(b.price / base.appts)]);
      }
      if (b.resp != null && !isNaN(b.resp)) rowsH.push(['Current avg response time (your input, not used in math)', num(b.resp, 1) + ' min']);
      kv.innerHTML = rowsH.map(function (r) { return '<dt>' + r[0] + '</dt><dd>' + r[1] + '</dd>'; }).join('');
      $('#formula').innerHTML = 'Your math: <code>' + num(b.leads, 0) + ' leads \u00d7 ' + b.appt + '% \u00d7 ' + b.show + '% \u00d7 ' + b.close + '% = ' + num(base.deals, 2) + ' deals</code>; <code>\u00d7 ' + usd(b.gross) + ' = ' + usd(base.gross) + '</code>' + (hasPrice && b.gross > 0 ? '; <code>' + usd(b.price) + ' \u00f7 ' + usd(b.gross) + ' = ' + num(b.price / b.gross, 2) + ' deals</code>' : '') + '. Counts gross only, ignoring other costs (for example commissions). Your inputs, not a forecast.';

      // scenarios: only the deltas the GM typed
      var any = false;
      $('#net-h').textContent = hasPrice ? 'Extra gross minus price' : 'Extra gross';
      rows.forEach(function (r) {
        var k = r.dataset.row, d = {}, typed = false, bad = false;
        ['appt', 'show', 'close'].forEach(function (f) {
          var inp = $('#s-' + k + '-' + f), t = inp.value.trim(), v = parse(t);
          if (t === '') { d[f] = 0; inp.setAttribute('aria-invalid', 'false'); return; }
          if (isNaN(v) || v < -100 || v > 100) { bad = true; inp.setAttribute('aria-invalid', 'true'); return; }
          inp.setAttribute('aria-invalid', 'false'); d[f] = v; typed = true;
        });
        var cells = {}; $$('[data-out]', r).forEach(function (c) { cells[c.dataset.out] = c; c.className = 'num'; });
        if (bad || !typed) { Object.keys(cells).forEach(function (kk) { cells[kk].textContent = bad ? 'check inputs' : '\u2013'; }); return; }
        any = true;
        var s = chain(b.leads, clampPct(b.appt + d.appt), clampPct(b.show + d.show), clampPct(b.close + d.close), b.gross);
        var xd = s.deals - base.deals, xg = s.gross - base.gross;
        cells.appts.textContent = num(s.appts, 1); cells.deals.textContent = num(s.deals, 1);
        cells.xdeals.textContent = (xd >= 0 ? '+' : '\u2212') + num(Math.abs(xd), 2);
        cells.xgross.textContent = usd(xg);
        if (hasPrice) { var nt = xg - b.price; cells.net.textContent = usd(nt); cells.net.className = 'num ' + (nt >= 0 ? 'pos-up' : 'pos-down'); }
        else { cells.net.textContent = usd(xg); }
      });
      $('#scen-empty').hidden = any;
      $('#scen-note').textContent = any ? 'Each row applies only the percentage-point changes you typed to your own baseline (rates are held between 0% and 100%). These are your assumptions, not results from any dealership, and not a forecast.' : '';
    }

    function persist() {
      state = readAll(); var ok = save(state);
      savedNote.textContent = ok ? 'Saved in this browser only. Nothing is sent anywhere.' : 'Could not save (private mode?). Your numbers still work on this page.';
    }
    function onInput() { persist(); render(); }
    $$('input', form).forEach(function (i) { i.addEventListener('input', onInput); });
    $$('[data-scen]').forEach(function (i) { i.addEventListener('input', onInput); });
    $$('input', form).forEach(function (i) { i.addEventListener('blur', function () { if (i.id) validate(i.id, true); }); });

    var saved = load();
    if (saved) {
      IDS.forEach(function (id) { if (saved.in && saved.in[id] != null) $('#' + id).value = saved.in[id]; });
      $$('[data-scen]').forEach(function (i) { var s = saved.scen && saved.scen[i.dataset.scen]; if (s && s[i.dataset.field] != null) i.value = s[i.dataset.field]; });
      savedNote.textContent = 'Restored from this browser. Nothing is sent anywhere.';
    }
    $('#btn-clear').addEventListener('click', function () {
      try { localStorage.removeItem(KEY); } catch (e) {}
      IDS.forEach(function (id) { $('#' + id).value = ''; $('#' + id).setAttribute('aria-invalid', 'false'); $('#' + id + '-e').hidden = true; });
      $$('[data-scen]').forEach(function (i) { i.value = ''; });
      savedNote.textContent = 'Cleared. Nothing is stored in this browser.'; render();
    });
    $('#btn-copy').addEventListener('click', function () {
      var b = baseline(); if (!b) { savedNote.textContent = 'Fill in the first five boxes to copy a summary.'; return; }
      var base = chain(b.leads, b.appt, b.show, b.close, b.gross), hp = b.price > 0;
      var t = 'My store\u2019s numbers (my inputs, not a forecast)\nLeads/month: ' + b.leads + '; appointment set ' + b.appt + '%; show ' + b.show + '%; close ' + b.close + '%; avg front+back gross ' + usd(b.gross) + '\nBaseline deals/month: ' + num(base.deals, 2) + '; gross/month: ' + usd(base.gross) + (hp && b.gross > 0 ? '\nDealer Bot price tested: ' + usd(b.price) + '/month; break-even: ' + num(b.price / b.gross, 2) + ' extra deals/month' : '');
      var done = function () { savedNote.textContent = 'Summary copied to your clipboard.'; };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, function () { savedNote.textContent = 'Copy blocked by the browser.'; });
      else { var ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); done(); } catch (e) {} ta.remove(); }
      window.__lastCopy = t;
    });
    render();
  }

  /* ---------- pilot page: worksheet from saved calculator ---------- */
  var sheet = $('#gng-sheet');
  if (sheet) {
    var sv = load();
    if (sv && sv.in) {
      var g = function (k) { return parse(sv.in[k]); };
      var L = g('leads'), a = g('appt'), sh = g('show'), c = g('close'), gr = g('gross'), pr = g('price');
      if ([L, a, sh, c, gr].every(function (x) { return x != null && !isNaN(x); })) {
        var deals = L * a / 100 * sh / 100 * c / 100;
        var h = '<p style="margin:0 0 8px;color:#c7c7cc;font-size:14.5px">From your saved numbers (this browser only):</p><ul class="list" style="margin:0">' +
          '<li><b>Baseline</b>' + num(deals, 1) + ' deals/month; ' + num(L * a / 100, 1) + ' appointments/month; ' + usd(deals * gr) + ' gross/month</li>';
        if (pr > 0 && gr > 0) h += '<li><b>Money test threshold</b>Measured extra gross of at least ' + usd(pr) + '/month, which is ' + num(pr / gr, 2) + ' extra deals at your average gross</li>';
        else h += '<li><b>Money test threshold</b>Add a monthly price in the calculator to set it</li>';
        h += '</ul><p class="src" style="margin-top:10px">Your inputs, not a forecast. The pilot replaces them with measured numbers.</p>';
        sheet.innerHTML = h;
      }
    }
  }

  /* ---------- request-a-pilot form (never sends anything) ---------- */
  var rf = $('#pilot-form');
  if (rf) {
    var err = $('#r-err'), st = $('#r-status');
    var re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    rf.addEventListener('submit', function (e) {
      e.preventDefault();
      var d = {}; ['name', 'dealership', 'email', 'phone', 'message'].forEach(function (n) { d[n] = (rf.elements[n].value || '').trim(); });
      var probs = [];
      ['name', 'dealership'].forEach(function (n) { var bad = !d[n]; rf.elements[n].setAttribute('aria-invalid', bad ? 'true' : 'false'); if (bad) probs.push(n === 'name' ? 'your name' : 'your dealership'); });
      var eb = !re.test(d.email); rf.elements.email.setAttribute('aria-invalid', eb ? 'true' : 'false'); if (eb) probs.push('a valid email');
      if (probs.length) { err.textContent = 'Please add ' + probs.join(', ').replace(/, ([^,]*)$/, ' and $1') + '.'; err.hidden = false; var f = rf.querySelector('[aria-invalid="true"]'); if (f) f.focus(); return; }
      err.hidden = true;
      var rec = { name: d.name, dealership: d.dealership, email: d.email, phone: d.phone, message: d.message, submittedAt: new Date().toISOString(), source: 'gm-pilot-page', requestType: 'pilot' };
      var body = 'Hi Ryder,\n\nI\u2019d like to request a 30-day Dealer Bot pilot.\n\nName: ' + d.name + '\nDealership: ' + d.dealership + '\nEmail: ' + d.email + (d.phone ? '\nPhone: ' + d.phone : '') + (d.message ? '\n\n' + d.message : '');
      if ($('#r-incl').checked) {
        var sv2 = load();
        if (sv2 && sv2.in) { body += '\n\nMy calculator inputs (my own numbers, not a forecast): leads/month ' + (sv2.in.leads || '-') + '; appointment set ' + (sv2.in.appt || '-') + '%; show ' + (sv2.in.show || '-') + '%; close ' + (sv2.in.close || '-') + '%; avg front+back gross $' + (sv2.in.gross || '-') + '.'; rec.calculatorInputs = sv2.in; }
        else body += '\n\n(No calculator numbers were saved in this browser.)';
      }
      var stored = false;
      try { var list = JSON.parse(localStorage.getItem(REQ_KEY) || '[]'); list.push(rec); localStorage.setItem(REQ_KEY, JSON.stringify(list)); stored = true; } catch (x) {}
      var mailto = 'mailto:?subject=' + encodeURIComponent('Dealer Bot pilot request \u2013 ' + d.dealership) + '&body=' + encodeURIComponent(body);
      st.hidden = false; st.className = 'status warnbox';
      var pl = { name: d.name, dealership: d.dealership, email: d.email, message: (d.message || '') + (rec.calculatorInputs ? '\n[calculator inputs shared: ' + JSON.stringify(rec.calculatorInputs) + ']' : ''), source: 'gm-pilot-page' };
      fetch('../api/v1/demo-requests', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(pl) }).then(function (r) {
        if (!r.ok) throw new Error('http ' + r.status);
        st.className = 'status'; st.innerHTML = '<b>Request saved.</b> Ryder will follow up personally. Nothing was emailed automatically. You can also <a href="../app/#/os/setup" style="text-decoration:underline">set up your store now</a> or <a href="../app/#/os/golive" style="text-decoration:underline">see the go-live checklist</a>.';
      }).catch(function () {
        st.innerHTML = '<b>Could not reach the server, so nothing was sent.</b> ' + (stored ? 'Your request is saved in this browser. ' : '') + 'To email it yourself: <a href="' + mailto + '" data-testid="r-mailto" style="text-decoration:underline">open an email draft</a>.';
      });
      rf.hidden = true; st.focus();
    });
  }
})();
