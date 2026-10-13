# Dealer Bot API (v1)

Base URL: the site origin, e.g. `https://fingers-engineers-bush-football.trycloudflare.com` (the tunnel URL can change) or `http://127.0.0.1:8088`.
All static site files are served as before. Every API response is JSON (`Content-Type: application/json`, `Cache-Control: no-store`).
Errors look like `{"error": "message"}`, and validation errors like `{"error": "validation failed", "details": ["..."]}`.

## Tenancy and access
- A **tenant** is one dealership (the "own" store) plus 0–5 **competitor** stores whose public prices get compared.
- New tenant ids are unguessable (`t_` + 24 hex chars). **Anyone who has the id can read that tenant's data, so treat the id as a secret link.** Seeded demo tenants use readable slugs: `stevens-creek-chevrolet` and `stevens-creek-cadillac`.
- `GET /api/tenants` lists **only public (seeded) tenants**. Tenants created through the API are never listed.

## Endpoints

### `GET /api/health`
`{"ok": true, "time": "...", "queue": 0}`

### `GET /api/tenants`
```json
{"tenants": [ TenantView, ... ]}
```

### `GET /api/tenants/{id}` → `TenantView`
```json
{
  "id": "stevens-creek-chevrolet",
  "store_name": "Stevens Creek Chevrolet",
  "website_url": "https://www.stevenscreekchevy.com/",
  "brands": ["Chevrolet"],
  "platform": "dealeron",              // auto-detected: dealeron | dealer.com | dealerinspire | generic | null (not synced yet)
  "created_at": "2026-09-28T21:04:56-05:00",
  "competitors": [{"id": "fremont-chevrolet", "name": "Fremont Chevrolet", "website_url": "https://www.chevroletoffremont.com/", "brands": ["Chevrolet"], "platform": "dealeron"}],
  "status": {
    "status": "ok",                    // never_synced | ok | partial | needs_feed | blocked | error
    "last_run_started": "...", "last_run_finished": "...",
    "matched_models": 40, "priced_pairs": 35,
    "stores": {"own": {"status": "ok", "platform": "dealeron", "counts": {"total": 250, "new": 187, "used": 63, "with_price": 240},
                        "changes": {"new": 3, "changed": 5, "unchanged": 242, "removed": 1}, "captured_at": "...", "errors": []},
               "fremont-chevrolet": {...}},
    "last_job_id": "j_..."           // only on API-created tenants
  }
}
```

### `POST /api/tenants`
Request (`Content-Type: application/json`, max 16 KB, unknown fields are rejected):
```json
{
  "store_name": "Example Motors",
  "website_url": "https://www.examplemotors.com",
  "brands": ["Chevrolet"],
  "competitors": [{"name": "Rival Chevrolet", "website_url": "https://www.rivalchevy.com", "brands": ["Chevrolet"]}]
}
```
Rules: `store_name` 1–120 chars; `brands` up to 10 strings of ≤40 chars; `competitors` up to 5 (`brands` is optional and defaults to the tenant's).
URLs must be `http`/`https` on port 80/443 with a public hostname: no IP literals, no localhost/.local/.internal, and the hostname must resolve only to public IPs.
Response `202`:
```json
{"id": "t_3f9c...", "job_id": "j_a1b2...", "status_url": "/api/jobs/j_a1b2...", "tenant_url": "/api/tenants/t_3f9c..."}
```
Other responses: `400` validation, `411` Content-Length missing, `413` body too large, `415` wrong content type, `429` rate limit (3 new tenants per IP per hour, 30 per hour globally), `503` queue full.

### `GET /api/jobs/{job_id}`
```json
{
  "job_id": "j_...", "tenant_id": "t_...",
  "status": "queued",        // queued | running | done | needs_feed | error
  "progress": {"stores_total": 2, "stores_done": 1, "detail": ["Example Motors: new page 1/2: 96 units so far"]},
  "counts": {"own": {"status": "ok", "units": 180, "priced": 170, "platform": "dealeron", "errors": []},
             "rival-chevrolet": {...}, "matched_models": 30, "priced_pairs": 25},
  "message": "synced; 25 priced model/trim matches",
  "created_at": "...", "started_at": "...", "finished_at": "..."
}
```
`needs_feed` means no supported public inventory source was found on the dealer's site (the message names the detected platform), so the dealer needs to provide a feed. Poll every 2–5 s. A DealerOn store usually takes 30–90 s (the crawl delay is set by the dealer's robots.txt, commonly 10 s per request).

### `GET /api/tenants/{id}/inventory[?condition=new|used]`
### `GET /api/tenants/{id}/competitors/{cid}[?condition=new|used]`
### `GET /api/tenants/{id}/competitors` → `{"competitors": [...]}`
StoreDoc:
```json
{
  "store": {"name": "...", "website_url": "...", "platform": "dealeron"},
  "captured_at": "2026-09-28T21:06:06-05:00", "status": "ok", "stale": false,
  "counts": {"total": 253, "new": 190, "used": 63, "with_price": 230},
  "changes": {"new": 0, "changed": 4, "unchanged": 249, "removed": 2},
  "errors": [], "requests_made": 7, "duration_s": 61.8,
  "units": [Unit, ...]
}
```
Unit (every number is exactly what the dealer's site publishes; `null` means it wasn't published):
```json
{
  "vin": "KL77LHEP5TC169361", "stock_number": "TC169361", "condition": "new", "certified": false,
  "year": 2026, "make": "Chevrolet", "model": "Trax", "trim": "LT", "name": "2026 Chevrolet Trax LT",
  "body": "SUV", "exterior_color": "Apex Red", "interior_color": "...", "engine": "...", "drivetrain": null, "mileage": 6,
  "msrp": 25590.0,
  "dealer_price": 22019.0,                     // dealer's own price before fees/rebates, if published
  "advertised_price_with_fees": 21641.0,       // final price in the price stack incl. doc/EVR fees + non-conditional rebates
  "advertised_headline_price": 21519.0,        // the big number shown on the listing
  "advertised_headline_label": "Net Purchase Price",
  "fees_included": [{"name": "Documentation Processing Charge", "amount": 85.0}],
  "rebates_included": [{"name": "Bonus Cash", "amount": -500.0}],
  "conditional_offers": [{"name": "GM Military Offer", "amount": -500.0}],   // NOT included in the prices above
  "conditional_total": 1500.0, "call_for_price": false,
  "status": "In Stock", "in_transit": false,
  "days_on_lot": null,                          // only when the site shows it
  "inventory_date": "2026/05/06",               // dealer's inventory date, when published
  "detail_url": "https://...", "photo_url": "https://.../1.jpg",
  "captured_at": "2026-09-28T21:05:37-05:00",
  "first_seen_at": "...", "last_changed_at": "...",
  "price_history": [{"at": "...", "msrp": ..., "advertised_price_with_fees": ..., "...": "..."}]   // previous values, last 20 changes
}
```
If a sync fails, the previous good StoreDoc is kept with `"stale": true` and `"last_attempt": {"at", "status", "errors"}`.

### `GET /api/tenants/{id}/matches`
```json
{
  "tenant": "stevens-creek-chevrolet", "generated_at": "...",
  "competitors": [{
    "competitor_id": "fremont-chevrolet", "own_store": "...", "competitor_store": "...", "condition": "new",
    "gap_definition": "competitor price - own price (negative = competitor is cheaper)",
    "matched_models": 40, "priced_pairs": 35, "competitor_lower_count": 12, "own_lower_count": 20,
    "pairs": [{
      "year": 2026, "make": "Chevrolet", "model": "Trax", "trim": "LT",
      "own_units": 10, "competitor_units": 5, "own_priced_units": 10, "competitor_priced_units": 5,
      "price_basis": "advertised_price_with_fees",   // or advertised_headline_price when a side lacks the with-fees price; null if unpriced
      "own": UnitSummary, "competitor": UnitSummary,  // the lowest-priced unit on each side
      "gap": 1589.0, "msrp_gap": 695.0,
      "like_for_like": false                          // true only when both MSRPs are published and equal
    }]
  }]
}
```
Matching key: same condition (new), year, make, model and trim (case-insensitive).

## Legacy files (seeded tenants, used by the site)
`/data/inventory/{stevens_creek_chevrolet,fremont_chevrolet,stevens_creek_cadillac,fremont_cadillac}.json` (StoreDoc), `/data/inventory/matches.json` (`{"pairs": [matches for each seeded competitor + own/competitor file names]}`) and `/data/inventory/status.json` are refreshed after every sync (every 6 h).

## Crawling and safety guarantees
Outbound fetches only go to public IPs. Every redirect hop is re-validated and the connection is pinned to the validated IP (no DNS-rebinding). robots.txt is obeyed, including Crawl-delay (at least 3 s, shared across processes per host). Each store is capped at 120 requests per sync, responses at 40 MB, 2 sync jobs run at once and the queue holds 20. Fetched content is only parsed as data, never executed. No shell is ever invoked with user input.

## Pricing API
See `PRICING.md` (`/api/pricing/<tenant>/...`, served by `dealerbot/pricing/api.py`).
