/* Dealer Bot live app (part 2: signed-out screens). */
(() => {
'use strict';
const { esc, chip } = window.DB;
const BRANDS = ['Chevrolet', 'Buick', 'GMC', 'Cadillac', 'Ford', 'Toyota', 'Honda', 'Nissan', 'Hyundai', 'Kia', 'Subaru', 'Mazda', 'Volkswagen', 'BMW', 'Mercedes-Benz', 'Audi', 'Lexus', 'Jeep', 'Ram', 'Dodge'];
const TZS = [['America/Los_Angeles', 'Pacific'], ['America/Denver', 'Mountain'], ['America/Phoenix', 'Arizona'], ['America/Chicago', 'Central'], ['America/New_York', 'Eastern'], ['America/Anchorage', 'Alaska'], ['Pacific/Honolulu', 'Hawaii']];
const W = { step: 1, name: '', email: '', pw: '', store: '', url: '', brands: [], other: '', tz: 'America/Los_Angeles', comps: [{ name: '', url: '' }], err: '' };
const topbar = () => `<div class="topl"><a class="wordmark" href="../../"><span class="wdot"></span>Dealer Bot</a><span class="simlabel">Live workspace · <a href="../" style="text-decoration:underline">see the simulated demo</a></span></div>`;
function loginView(err = '') {
  return `<div class="login">${topbar()}<form class="login-card" data-form="login" data-testid="login-form"><p class="h-eyebrow" style="margin:0 0 8px">Your dealership workspace</p><h1>Sign in</h1><p class="dim" style="margin:0 0 20px">Use the email and password you created for your dealership.</p>
    <div class="field"><label class="lab" for="lg-email">Work email</label><input class="inp" id="lg-email" name="email" type="email" autocomplete="username" required data-testid="login-email"></div>
    <div class="field"><label class="lab" for="lg-pw">Password</label><input class="inp" id="lg-pw" name="password" type="password" autocomplete="current-password" required data-testid="login-password"></div>
    ${err ? `<div class="err" data-testid="form-error">${esc(err)}</div>` : ''}
    <button class="btn" type="submit" data-testid="signin-btn">Sign in</button>
    <a class="btn ghost" href="#/signup" data-testid="go-signup" style="width:100%;min-height:46px;margin-top:10px">Create a dealership account</a>
    <p class="tiny" style="text-align:center;margin:16px 0 0">Every message needs your manager's approval before it goes out.</p></form></div>`;
}
function signupView() {
  const s = W.step; const bs = [...new Set([...BRANDS, ...W.brands])];
  const steps = `<div class="wiz-steps">${[1, 2, 3].map(i => `<i class="${i <= s ? 'on' : ''}"></i>`).join('')}</div>`; let body = '';
  if (s === 1) body = `<h1>Create your account</h1><p class="dim" style="margin:0 0 18px">You'll be the manager. You can invite salespeople later.</p>
    <div class="field"><label class="lab" for="su-name">Your name</label><input class="inp" id="su-name" data-in="name" value="${esc(W.name)}" autocomplete="name" data-testid="su-name"></div>
    <div class="field"><label class="lab" for="su-email">Work email</label><input class="inp" id="su-email" data-in="email" type="email" value="${esc(W.email)}" autocomplete="username" data-testid="su-email"></div>
    <div class="field"><label class="lab" for="su-pw">Password (10+ characters)</label><input class="inp" id="su-pw" data-in="pw" type="password" value="${esc(W.pw)}" autocomplete="new-password" data-testid="su-password"></div>`;
  if (s === 2) body = `<h1>Your dealership</h1><p class="dim" style="margin:0 0 18px">We read your public website to pull your inventory and advertised prices. No logins needed.</p>
    <div class="field"><label class="lab" for="su-store">Store name</label><input class="inp" id="su-store" data-in="store" value="${esc(W.store)}" data-testid="su-store"></div>
    <div class="field"><label class="lab" for="su-url">Website</label><input class="inp" id="su-url" data-in="url" value="${esc(W.url)}" placeholder="https://www.yourstore.com" inputmode="url" data-testid="su-url"></div>
    <div class="field"><span class="lab">Brands you sell</span><div class="pill-row">${bs.map(b => `<button type="button" class="fbtn ${W.brands.includes(b) ? 'on' : ''}" data-a="su-brand" data-b="${esc(b)}" data-testid="su-brand">${esc(b)}</button>`).join('')}</div>
      <input class="inp" style="margin-top:8px" data-in="other" value="${esc(W.other)}" placeholder="Other brands (comma separated)"></div>
    <div class="field"><label class="lab" for="su-tz">Time zone (for the 9 AM to 8 PM send window)</label><select class="inp" id="su-tz" data-in="tz">${TZS.map(([v, l]) => `<option value="${v}" ${W.tz === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>`;
  if (s === 3) body = `<h1>Who do you compete with?</h1><p class="dim" style="margin:0 0 18px">Add up to 5 nearby stores. Same-brand dealers give the cleanest price comparisons. We only read their public advertised prices.</p>
    ${W.comps.map((c, i) => `<div class="card pad" style="margin-bottom:10px"><div class="row"><b>Competitor ${i + 1}</b><span class="grow"></span>${W.comps.length > 1 ? `<button type="button" class="btn ghost sm" style="width:auto;min-height:32px" data-a="su-comp-del" data-i="${i}">Remove</button>` : ''}</div>
      <label class="lab" style="margin-top:10px">Name</label><input class="inp" data-in="cname" data-i="${i}" value="${esc(c.name)}" data-testid="su-comp-name">
      <label class="lab" style="margin-top:10px">Website</label><input class="inp" data-in="curl" data-i="${i}" value="${esc(c.url)}" placeholder="https://www.competitor.com" inputmode="url" data-testid="su-comp-url"></div>`).join('')}
    ${W.comps.length < 5 ? '<button type="button" class="btn ghost sm" style="width:auto;min-height:32px" data-a="su-comp-add" data-testid="su-comp-add">+ Add another competitor</button>' : ''}`;
  return `<div class="login" style="align-items:flex-start">${topbar()}<form class="login-card" style="max-width:600px" data-form="signup" data-testid="signup-form"><p class="h-eyebrow" style="margin:0 0 8px">Get started · step ${s} of 3</p>${steps}${body}
    ${W.err ? `<div class="err" data-testid="form-error">${esc(W.err)}</div>` : ''}
    <div class="row" style="margin-top:14px">${s > 1 ? '<button type="button" class="btn ghost" data-a="su-back" style="width:auto;margin:0">Back</button>' : '<a class="btn ghost" href="#/login" style="width:auto;margin:0">I have an account</a>'}<span class="grow"></span>
    <button class="btn" type="submit" style="width:auto;min-width:200px;margin:0" data-testid="su-next">${s < 3 ? 'Continue' : 'Create account and read my inventory'}</button></div></form></div>`;
}
function joinView(tok, err = '') {
  return `<div class="login">${topbar()}<form class="login-card" data-form="join" data-tok="${esc(tok)}"><p class="h-eyebrow" style="margin:0 0 8px">Team invite</p><h1>Join your dealership</h1><p class="dim" style="margin:0 0 18px">Choose your name and a password. If you already have a Dealer Bot account, enter its password.</p>
    <div class="field"><label class="lab">Your name</label><input class="inp" name="name" autocomplete="name" required></div><div class="field"><label class="lab">Password</label><input class="inp" name="password" type="password" autocomplete="new-password" required></div>
    ${err ? `<div class="err">${esc(err)}</div>` : ''}<button class="btn" type="submit">Join</button></form></div>`;
}
Object.assign(window.DB, { W, TZS, loginView, signupView, joinView });
})();
