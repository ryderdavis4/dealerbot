"""Platform detection + inventory adapters. Numbers are only taken from what the dealer site publishes;
anything missing stays None."""
import re, json, html, base64, datetime, urllib.parse
from .netguard import Fetcher, FetchError, Blocked

VIN_RE = re.compile(r"\b([A-HJ-NPR-Z0-9]{17})\b")

def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")

def money(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("$", "").replace("+", "").strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return v

def detect_platform(html_text):
    h = html_text
    if "dealeron_tagging_data" in h or "cdn.dlron.us" in h or "dealeron.com" in h.lower():
        return "dealeron"
    if "DDC.dataLayer" in h or "ddc-site" in h or "dealer.com" in h.lower() and "/apis/widget/" in h:
        return "dealer.com"
    if "dealerinspire" in h.lower() or "DealerInspire" in h:
        return "dealerinspire"
    return "generic"

# ---------------- DealerOn ----------------
def _decode_pricelib(s):
    out = {}
    if not s:
        return out
    try:
        txt = base64.b64decode(html.unescape(s)).decode("utf-8", "replace")
    except Exception:
        return out
    for kv in txt.split(";"):
        if ":" in kv:
            k, v = kv.rsplit(":", 1)
            out[k.strip()] = money(v)
    return out

def _parse_pricestack(b):
    """From DealerOn price-stack HTML: headline (amount+label), fees, included rebates, conditional offers."""
    res = {"headline_price": None, "headline_label": None, "fees": [], "rebates_included": [], "conditional_offers": [],
           "call_for_price": False}
    if not b:
        return res
    occ = [m.start() for m in re.finditer(r'>\s*SAVINGS\s*<', b, re.I)]
    blk = b
    amts = [html.unescape(x).strip() for x in re.findall(r'class="vehiclePricingHighlightAmount[^"]*"[^>]*>([^<]*)', blk)]
    labs = [html.unescape(x).strip() for x in re.findall(r'class="vehiclePricingHighlightLabel[^"]*"[^>]*>([^<]*)', blk)]
    for a, l in zip(amts, labs):
        if l.upper() != "SAVINGS" and money(a) is not None:
            res["headline_price"], res["headline_label"] = money(a), l
            break
    if "Call For Price" in blk:
        res["call_for_price"] = True
    add = blk.find("Add. Offers")
    seen = set()
    for m in re.finditer(r'class="priceBlockItemRebateLabel[^"]*"[^>]*>(.*?)class="priceBlockItemRebateValue[^"]*"[^>]*>([^<]*)', blk, re.S):
        lab = re.sub(r"<[^>]+>", " ", m.group(1))
        lab = re.sub(r'\s+', " ", html.unescape(lab.split('data-title=')[0])).strip().strip('">').strip()
        # label text is the first text node; fall back to data-title when button-wrapped
        t = re.search(r'>\s*([^<>]{2,160}?)\s*<', ">" + m.group(1))
        if t and t.group(1).strip():
            lab = html.unescape(t.group(1).strip())
        val = money(m.group(2))
        if val is None or not lab:
            continue
        key = (lab, val)
        if key in seen:
            continue
        seen.add(key)
        item = {"name": lab, "amount": val}
        if val > 0:
            res["fees"].append(item)
        elif add != -1 and m.start() > add:
            res["conditional_offers"].append(item)
        else:
            res["rebates_included"].append(item)
    return res

def _dealeron_card(c, base, condition_hint):
    iv = c.get("VehicleImageModel") or {}
    car = iv.get("VehicleImageCarouselModel") or {}
    photos = car.get("PhotoListDetailed") or []
    photo = photos[0]["TargetUrl"] if photos and photos[0].get("TargetUrl") else iv.get("VehiclePhotoSrc")
    if photo:
        photo = urllib.parse.urljoin(base, photo)
    pl = _decode_pricelib(c.get("VehiclePriceLibrary"))
    stakm = ((c.get("WasabiVehiclePricingPanelViewModel") or {}).get("PriceStakViewModel") or {}).get("PriceStakTabsModel") or {}
    stack = _parse_pricestack(stakm.get("BuyContent") or "")
    msrp = money(c.get("VehicleMsrp")) or pl.get("MSRP") or None
    final = pl.get("calc_FINAL PRICE") or pl.get("Price_GM:net_price_with_dealer_fees")
    dealer_price = pl.get("Internet Price") or pl.get("calc_INTERNET PRICE") or None
    if stack["call_for_price"] and not final:
        final = None
    dol = None
    lab = c.get("DaysOnLotLabel")
    if lab:
        m = re.search(r"(\d+)", str(lab))
        dol = int(m.group(1)) if m else None
    cond = (c.get("VehicleCondition") or condition_hint or "").lower() or None
    return {
        "vin": c.get("VehicleVin"), "stock_number": c.get("VehicleStockNumber") or None,
        "condition": cond, "certified": bool(c.get("VehicleCpo")),
        "year": c.get("VehicleYear"), "make": c.get("VehicleMake"), "model": c.get("VehicleModel"),
        "trim": c.get("VehicleTrim") or None, "name": html.unescape(c.get("VehicleName") or ""),
        "body": c.get("VehicleBodyStyle") or None, "exterior_color": c.get("ExteriorColorLabel") or None,
        "interior_color": c.get("InteriorColorLabel") or None, "engine": c.get("VehicleEngine") or None,
        "drivetrain": c.get("VehicleDriveTrain") or None, "mileage": c.get("VehicleMileage"),
        "msrp": msrp or None,
        "dealer_price": dealer_price,
        "advertised_price_with_fees": final or None,
        "advertised_headline_price": stack["headline_price"], "advertised_headline_label": stack["headline_label"],
        "fees_included": stack["fees"], "rebates_included": stack["rebates_included"],
        "conditional_offers": stack["conditional_offers"],
        "conditional_total": pl.get("Conditional"), "call_for_price": stack["call_for_price"] and not final,
        "status": (c.get("VehicleStatusModel") or {}).get("StatusText"), "in_transit": c.get("VehicleInTransit"),
        "days_on_lot": dol, "inventory_date": c.get("VehicleTaggingInventoryDate"),
        "detail_url": c.get("VehicleDetailUrl"), "photo_url": photo,
        "window_sticker_url": _sticker_url(c, base),
    }

_WS_RE = re.compile(r"OpenWindowSticker\('([^']+)'")
def _sticker_url(c, base):
    """The window-sticker (Monroney label) link the listing itself shows, if any. Fetched later, per VIN, by pricing.stickers."""
    for k in ("WindowStickerModel", "WindowStickersModel"):
        ev = (c.get(k) or {}).get("ClickEvent") or ""
        m = _WS_RE.search(ev)
        if m:
            return urllib.parse.urljoin(base, html.unescape(m.group(1)))
    return None

def dealeron_sync(fetch: Fetcher, base, include_used=True, progress=None, log=print):
    units, errors, sources = [], [], []
    kinds = [("new", "/searchnew.aspx")] + ([("used", "/searchused.aspx")] if include_used else [])
    for cond, path in kinds:
        try:
            _, h = fetch.get_text(urllib.parse.urljoin(base, path))
        except (FetchError, Blocked) as e:
            errors.append(f"{cond}: SRP fetch failed: {e}")
            continue
        m = re.search(r'"dealerId":"(\d+)","pageId":(\d+)', h)
        if not m:
            errors.append(f"{cond}: could not find DealerOn dealerId/pageId on {path}")
            continue
        did, pid = m.groups()
        host = urllib.parse.urlsplit(base).netloc
        page, total_pages, ps, got = 1, 1, 96, 0
        while page <= total_pages:
            api = f"{base.rstrip('/')}/api/vhcliaa/vehicle-pages/cosmos/srp/vehicles/{did}/{pid}?host={host}&pn={ps}&pt={page}&displayCardsShown={(page-1)*ps}"
            try:
                d = fetch.get_json(api)
            except (FetchError, ValueError) as e:
                if ps > 24 and ("HTTP 5" in str(e) or "network error" in str(e)):
                    log(f"{cond}: page size {ps} failed ({e}); retrying with 24 per page")
                    ps = 24; page = got // 24 + 1; total_pages = page
                    continue
                errors.append(f"{cond}: inventory API page {page} failed: {e}")
                break
            except Blocked as e:
                errors.append(f"{cond}: blocked: {e}")
                break
            pg = (d.get("Paging") or {}).get("PaginationDataModel") or {}
            total_pages = int(pg.get("TotalPages") or 1)
            for dc in d.get("DisplayCards") or []:
                vc = dc.get("VehicleCard")
                if vc and vc.get("VehicleVin"):
                    u = _dealeron_card(vc, base, cond)
                    u["captured_at"] = now_iso()
                    units.append(u); got += 1
            sources.append(api)
            if progress:
                progress(f"{cond} page {page}/{total_pages}: {len(units)} units so far")
            page += 1
    return units, errors, sources

# ---------------- Generic JSON-LD via sitemap (also used as fallback for Dealer.com / DealerInspire) --------------
def _jsonld_vehicles(h):
    out = []
    for m in re.finditer(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', h, re.S | re.I):
        try:
            d = json.loads(m.group(1).strip())
        except Exception:
            continue
        stack = d if isinstance(d, list) else [d]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x); continue
            if not isinstance(x, dict):
                continue
            if "@graph" in x:
                stack.extend(x["@graph"] if isinstance(x["@graph"], list) else [x["@graph"]])
            t = x.get("@type")
            t = t if isinstance(t, list) else [t]
            if any(tt in ("Car", "Vehicle", "Product", "MotorizedBicycle") for tt in t) and (x.get("vehicleIdentificationNumber") or x.get("vin")):
                out.append(x)
    return out

def generic_sync(fetch: Fetcher, base, max_detail_pages=60, progress=None, log=print, prev_by_url=None):
    units, errors, sources = [], [], []
    urls = []
    try:
        todo = [urllib.parse.urljoin(base, "/sitemap.xml")]
        seen = set()
        while todo and len(seen) < 8:
            sm = todo.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            _, x = fetch.get_text(sm, "application/xml,text/xml")
            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", x)
            for l in locs:
                l = html.unescape(l)
                if l.endswith(".xml") and re.search(r"(inventory|vehicle|new|used)", l, re.I):
                    todo.append(l)
                elif VIN_RE.search(l.upper()) and urllib.parse.urlsplit(l).netloc == urllib.parse.urlsplit(base).netloc:
                    urls.append(l)
    except (FetchError, Blocked) as e:
        errors.append(f"sitemap: {e}")
    urls = list(dict.fromkeys(urls))
    if not urls:
        return units, errors + ["no vehicle detail URLs found in sitemap"], sources
    for i, u in enumerate(urls[:max_detail_pages]):
        try:
            _, h = fetch.get_text(u)
        except (FetchError, Blocked) as e:
            errors.append(f"{u}: {e}")
            if isinstance(e, Blocked):
                break
            continue
        for x in _jsonld_vehicles(h)[:1]:
            off = x.get("offers") or {}
            if isinstance(off, list):
                off = off[0] if off else {}
            brand = x.get("brand")
            brand = brand.get("name") if isinstance(brand, dict) else brand
            img = x.get("image")
            img = img[0] if isinstance(img, list) and img else img
            img = img.get("url") if isinstance(img, dict) else img
            price = money(off.get("price")) if isinstance(off, dict) else None
            units.append({"vin": x.get("vehicleIdentificationNumber") or x.get("vin"), "stock_number": x.get("sku"),
                          "condition": ("used" if "Used" in str(x.get("itemCondition", "")) else "new" if "New" in str(x.get("itemCondition", "")) else None),
                          "year": int(str(x.get("vehicleModelDate"))[:4]) if str(x.get("vehicleModelDate", ""))[:4].isdigit() else None,
                          "make": brand, "model": x.get("model") if isinstance(x.get("model"), str) else None,
                          "trim": x.get("vehicleConfiguration"), "name": x.get("name"), "body": x.get("bodyType"),
                          "exterior_color": x.get("color"), "msrp": None, "dealer_price": None,
                          "advertised_price_with_fees": None, "advertised_headline_price": price or None,
                          "advertised_headline_label": "JSON-LD offers.price", "fees_included": [], "rebates_included": [],
                          "conditional_offers": [], "days_on_lot": None, "detail_url": u, "photo_url": img, "captured_at": now_iso()})
        if progress:
            progress(f"detail {i+1}/{min(len(urls), max_detail_pages)}: {len(units)} units")
    if len(urls) > max_detail_pages:
        errors.append(f"partial: only first {max_detail_pages} of {len(urls)} detail pages fetched (page budget)")
    return units, errors, sources
