// Shared helpers for the white-label pages. No inline scripts (strict CSP). All text goes through textContent / esc().
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const fmtTime = s => { if (!s) return '—'; const d = new Date(s); return isNaN(d) ? esc(s) : d.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }); };
const TID_RE = /^[a-z0-9][a-z0-9-]{2,47}$/;
export const creds = {
  token(tid) { try { return localStorage.getItem('wl.tok.' + tid); } catch (_) { return null; } },
  setToken(tid, t) { try { t ? localStorage.setItem('wl.tok.' + tid, t) : localStorage.removeItem('wl.tok.' + tid); localStorage.setItem('wl.last', tid); } catch (_) {} },
  key(tid) { try { return sessionStorage.getItem('wl.key.' + tid); } catch (_) { return null; } },
  setKey(tid, k) { try { k ? sessionStorage.setItem('wl.key.' + tid, k) : sessionStorage.removeItem('wl.key.' + tid); } catch (_) {} },
  last() { try { const t = localStorage.getItem('wl.last'); return TID_RE.test(t || '') ? t : null; } catch (_) { return null; } },
};
export async function api(path, { tid, method = 'GET', body, raw, ctype } = {}) {
  const h = {};
  if (tid) { const t = creds.token(tid), k = creds.key(tid); if (t) h['X-DB-Store-Token'] = t; else if (k) h['X-DB-Review'] = k; }
  let data;
  if (raw) { data = raw; h['Content-Type'] = ctype; }
  else if (body !== undefined) { data = JSON.stringify(body); h['Content-Type'] = 'application/json'; }
  const r = await fetch(path, { method, headers: h, body: data, credentials: 'omit', cache: 'no-store' });
  let j = null; try { j = await r.json(); } catch (_) {}
  if (!r.ok) { const e = new Error((j && j.error) || ('HTTP ' + r.status)); e.status = r.status; e.details = j && j.details; throw e; }
  return j;
}
export function applyTheme(b) {
  const s = document.documentElement.style;
  if (b && /^#[0-9a-f]{6}$/i.test(b.primary || '')) s.setProperty('--brand', b.primary);
  if (b && /^#[0-9a-f]{6}$/i.test(b.accent || '')) s.setProperty('--accent', b.accent);
  for (const [k, v] of [['accent_hover', '--accent-hover'], ['accent_text', '--accent-text'], ['nav', '--nav']]) {
    if (b && /^#[0-9a-f]{6}$/i.test(b[k] || '')) s.setProperty(v, b[k]); else if (b && k in b) s.removeProperty(v);
  }
}
export function setLogo(el, b) {
  el.textContent = ''; el.classList.toggle('has', !!(b && b.logo_url));
  if (b && b.logo_url) { const i = document.createElement('img'); i.alt = (b.display_name || 'Store') + ' logo'; i.src = b.logo_url + '?t=' + Date.now(); el.appendChild(i); }
  else { el.append('Your'); el.appendChild(document.createElement('br')); el.append('logo'); }
}
// 3D interactive Dealer Bot car (silver showcase) behind the hero. Falls back silently to the CSS look.
export async function car3d(hero, stage, canvas) {
  try {
    if (/[?&]nogl\b/.test(location.search)) return;
    const t = document.createElement('canvas'); if (!(t.getContext('webgl2') || t.getContext('webgl'))) return;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const mod = await import('/db/js/car.js?v=3p2');
    mod.initCar({ container: stage, canvas, reduced, onFrame() {} });
    stage.classList.add('on'); hero.classList.add('gl');
  } catch (_) {}
}
export function tag(t) { const k = String(t || '').split(' ')[0]; return `<span class="tag ${esc(k)}">${esc(t)}</span>`; }
