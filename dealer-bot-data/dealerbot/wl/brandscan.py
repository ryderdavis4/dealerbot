"""Auto-detected brand colors for onboarding. Reads the dealer's OWN website (one HTML page + up to 4 stylesheets, through
safefetch: public hosts only, timeouts, size caps), collects the colors it actually uses (theme-color meta, CSS custom
properties, frequent colors in CSS) and proposes an accent / hover / text-on-accent / header palette on top of the make preset.
Nothing is invented: every proposed color is either found on the page (with where it was found) or computed from one that was
(labeled 'computed'), or comes from the preset (labeled 'preset'). On any failure the preset is proposed instead."""
import re, html, colorsys, urllib.parse, os
from . import safefetch, presets, store

MAX_HTML, MAX_CSS, MAX_SHEETS = 1_500_000, 600_000, 4
NOTE = ("Auto-detected from the colors your website's own HTML and CSS use. Detection can pick the wrong color: check the preview, "
        "edit anything, then accept. Nothing is copied except color values.")
DEFAULT_NAV = "#0b0b0d"

HEX_RE = re.compile(r"(?<![\w&])#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-fA-F\w])")
RGB_RE = re.compile(r"rgba?\(\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*(?:[,/]\s*([\d.]+%?)\s*)?\)", re.I)
VAR_RE = re.compile(r"(--[A-Za-z0-9_-]{1,60})\s*:\s*([^;{}]{1,120})")
TAG_RE = lambda name: re.compile(r"<%s\b([^>]*)>" % name, re.I)
ATTR_RE = re.compile(r"""([a-zA-Z_:-]+)\s*=\s*("([^"]*)"|'([^']*)'|([^\s>]+))""")
STYLE_BLOCK = re.compile(r"<style\b[^>]*>(.*?)</style>", re.I | re.S)
STYLE_ATTR = re.compile(r"""\sstyle\s*=\s*("([^"]*)"|'([^']*)')""", re.I)
BRAND_WORDS = ("primary", "brand", "accent", "main", "theme", "key")
ACTION_WORDS = ("button", "btn", "cta", "link", "action")
NAV_WORDS = ("nav", "header", "topbar", "masthead", "menu")
THEME_META = ("theme-color", "msapplication-tilecolor", "msapplication-navbutton-color", "apple-mobile-web-app-status-bar-style")

def attrs(s):
    out = {}
    for m in ATTR_RE.finditer(s or ""):
        out[m.group(1).lower()] = html.unescape(m.group(3) if m.group(3) is not None else m.group(4) if m.group(4) is not None else m.group(5) or "")
    return out

def norm_hex(v):
    v = (v or "").strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return "#" + ("".join(c * 2 for c in h) if len(h) == 3 else h)
    m = RGB_RE.fullmatch(v)
    if m:
        a = m.group(4)
        if a is not None:
            af = float(a[:-1]) / 100 if a.endswith("%") else float(a)
            if af < 0.5: return None
        r, g, b = (int(m.group(i)) for i in (1, 2, 3))
        if max(r, g, b) > 255: return None
        return "#%02x%02x%02x" % (r, g, b)
    return None

def rgb(hx): return tuple(int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5))
def hls(hx): return colorsys.rgb_to_hls(*rgb(hx))
def from_hls(h, l, s): return "#%02x%02x%02x" % tuple(round(max(0, min(1, c)) * 255) for c in colorsys.hls_to_rgb(h, l, s))

def lum(hx):
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb(hx)); return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True); return round((la + 0.05) / (lb + 0.05), 2)

def is_brandlike(hx):
    h, l, s = hls(hx); return s >= 0.25 and 0.12 <= l <= 0.85

def hover_of(hx):
    h, l, s = hls(hx); return from_hls(h, l - 0.08 if l >= 0.2 else l + 0.1, s)

def text_on(hx):
    w, k = contrast(hx, "#ffffff"), contrast(hx, "#111111")
    return ("#ffffff", w) if w >= k else ("#111111", k)

class Bag:
    def __init__(self): self.c = {}
    def add(self, hx, src, score=1.0, var=None):
        if not hx: return
        e = self.c.setdefault(hx, {"hex": hx, "count": 0, "score": 0.0, "sources": [], "vars": []})
        e["count"] += 1; e["score"] += score
        if src not in e["sources"] and len(e["sources"]) < 4: e["sources"].append(src)
        if var and var not in e["vars"] and len(e["vars"]) < 4: e["vars"].append(var)

def scan_css(css, where, bag, varmap):
    css = re.sub(r"/\*.*?\*/", " ", css or "", flags=re.S)
    for m in VAR_RE.finditer(css):
        name, val = m.group(1).lower(), m.group(2).strip()
        varmap.setdefault(name, val)
    for name, val in list(varmap.items()):
        ref = re.fullmatch(r"var\(\s*(--[a-z0-9_-]+)\s*(?:,[^)]*)?\)", val.lower())
        if ref and ref.group(1) in varmap: val = varmap[ref.group(1)]
        hx = norm_hex(val)
        if not hx: continue
        bonus = 45 if any(w in name for w in BRAND_WORDS) else 25 if any(w in name for w in ACTION_WORDS) else 0
        if "secondary" in name: bonus = 15
        bag.add(hx, f"CSS variable {name} in {where}", 3 + bonus, var=name)
    varmap.clear()
    for m in HEX_RE.finditer(css): bag.add(norm_hex(m.group(0)), f"used in {where}")
    for m in RGB_RE.finditer(css): bag.add(norm_hex(m.group(0)), f"used in {where}")

def analyze(page_html, sheets, page_url):
    """sheets: list of (url, css_text). Pure function (no network): returns candidates + found theme color."""
    bag, theme = Bag(), None
    for m in TAG_RE("meta").finditer(page_html):
        a = attrs(m.group(1))
        if (a.get("name") or "").lower() in THEME_META:
            hx = norm_hex(a.get("content"))
            if hx:
                bag.add(hx, f'<meta name="{a["name"].lower()}"> on the page', 60); theme = theme or hx
    vm = {}
    for i, m in enumerate(STYLE_BLOCK.finditer(page_html)):
        scan_css(m.group(1), "the page's inline <style>", bag, vm)
    for m in STYLE_ATTR.finditer(page_html):
        scan_css(html.unescape(m.group(2) or m.group(3) or ""), "inline style attributes", bag, vm)
    for u, css in sheets:
        scan_css(css, "stylesheet " + (urllib.parse.urlsplit(u).path.rsplit("/", 1)[-1] or u)[:60], bag, vm)
    cands = sorted(bag.c.values(), key=lambda e: (-(e["score"] + min(e["count"], 60)), e["hex"]))
    for e in cands:
        h, l, s = hls(e["hex"]); e["brandlike"] = is_brandlike(e["hex"]); e["lightness"] = round(l, 2); e["saturation"] = round(s, 2)
        e["rank"] = round(e["score"] + min(e["count"], 60), 1)
    return cands, theme

def stylesheet_links(page_html, base):
    out = []
    for m in TAG_RE("link").finditer(page_html):
        a = attrs(m.group(1))
        if "stylesheet" in (a.get("rel") or "").lower() and a.get("href"):
            u = urllib.parse.urljoin(base, a["href"].strip())
            if u.startswith(("http://", "https://")) and u not in out: out.append(u)
    # stylesheets on the dealer's own host first
    host = urllib.parse.urlsplit(base).hostname
    out.sort(key=lambda u: 0 if urllib.parse.urlsplit(u).hostname == host else 1)
    return out[:MAX_SHEETS]

def palette(cands, preset):
    found = lambda e, role: {"hex": e["hex"], "basis": "auto-detected", "source": "; ".join(e["sources"][:2]) + (f" · seen {e['count']}× in total" if e["count"] > 1 else "")}
    acc = next((e for e in cands if e["brandlike"]), None)
    warnings = []
    if acc:
        accent = found(acc, "accent")
    else:
        accent = {"hex": preset["accent"], "basis": "preset", "source": f"theme preset: {preset['label']} (no brand-like color found on the site)"}
    ah = hover_of(accent["hex"])
    hover = {"hex": ah, "basis": "computed", "source": f"computed: {accent['hex']} made slightly darker for hover"}
    hov_found = next((e for e in cands if e["hex"] != accent["hex"] and any(w in v for v in e["vars"] for w in ("hover", "dark", "active"))
                      and e["brandlike"] and abs(hls(e["hex"])[0] - hls(accent["hex"])[0]) < 0.06), None) if acc else None
    if hov_found: hover = found(hov_found, "accent_hover")
    tx, ratio = text_on(accent["hex"])
    text = {"hex": tx, "basis": "computed", "source": f"computed for readability on the accent (contrast {ratio}:1)"}
    nav_e = next((e for e in cands if any(w in v for v in e["vars"] for w in NAV_WORDS) and e["lightness"] <= 0.3), None) or \
            next((e for e in cands if e["lightness"] <= 0.22 and e["count"] >= 3 and e["hex"] not in ("#000000",)), None)
    nav = found(nav_e, "nav") if nav_e else {"hex": DEFAULT_NAV, "basis": "preset", "source": "Dealer Bot dark header (no dark header color found on the site)"}
    if contrast(accent["hex"], "#000000") < 3:
        warnings.append(f"The accent {accent['hex']} is dark against this page's black background (contrast {contrast(accent['hex'], '#000000')}:1). Links may be hard to read; consider a lighter shade.")
    if ratio < 4.5:
        warnings.append(f"Button text on the accent only reaches {ratio}:1 contrast (4.5:1 is the usual target).")
    return {"accent": accent, "accent_hover": hover, "accent_text": text, "nav": nav}, warnings

def fallback(preset, reason, page=None):
    pal, warn = palette([], preset)
    return {"ok": False, "fallback": True, "reason": reason, "page": page, "fetched_at": store.now_iso(), "palette": pal, "warnings": warn,
            "candidates": [], "stylesheets_read": 0, "preset": preset, "note": "Could not auto-detect colors, so the theme preset is proposed. " + NOTE}

def result(page_html, sheets, final_url, preset, source_label=None, errors=()):
    cands, theme = analyze(page_html, sheets, final_url)
    if not any(e["brandlike"] for e in cands):
        r = fallback(preset, "No brand-like color found on the page (only white / grey / black).", source_label or final_url)
        r["candidates"] = cands[:12]; r["stylesheets_read"] = len(sheets); return r
    pal, warn = palette(cands, preset)
    return {"ok": True, "fallback": False, "reason": None, "page": source_label or final_url, "fetched_at": store.now_iso(), "palette": pal,
            "warnings": warn + [f"Skipped a stylesheet: {e}" for e in errors][:4], "candidates": cands[:12], "stylesheets_read": len(sheets),
            "theme_color_meta": theme, "preset": preset, "note": NOTE}

def scan(url, preset_id="neutral", fetch=None):
    """Network scan through safefetch (or an injected fetch for tests). Never raises for site problems: returns the preset fallback."""
    fetch = fetch or safefetch.fetch
    preset = presets.BY_ID.get(preset_id) or presets.BY_ID["neutral"]
    try:
        final, ctype, body = fetch(url, max_bytes=MAX_HTML)
    except safefetch.Blocked as e:
        return fallback(preset, f"That address is not allowed: {e}.", url)
    except safefetch.FetchError as e:
        return fallback(preset, f"Could not read the website: {e}.", url)
    if ctype and "html" not in ctype and "xml" not in ctype and "text" not in ctype:
        return fallback(preset, f"The address did not return a web page ({ctype.split(';')[0]}).", final)
    page = body.decode("utf-8", "replace")
    sheets, errs = [], []
    for u in stylesheet_links(page, final):
        try:
            _, _, css = fetch(u, max_bytes=MAX_CSS, accept="text/css,*/*;q=0.1")
            sheets.append((u, css.decode("utf-8", "replace")))
        except safefetch.FetchError as e:
            errs.append(f"{urllib.parse.urlsplit(u).path.rsplit('/', 1)[-1][:40]}: {e}")
    return result(page, sheets, final, preset, errors=errs)

SAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples", "example-motors-site.html")
def scan_sample(preset_id):
    preset = presets.BY_ID.get(preset_id) or presets.BY_ID["neutral"]
    with open(SAMPLE, encoding="utf-8") as f: page = f.read()
    r = result(page, [], "about:demo", preset, source_label="DEMO sample website (fictional Example Motors page bundled with Dealer Bot)")
    r["demo"] = True; return r
