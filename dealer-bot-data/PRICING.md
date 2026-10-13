# Dealer Bot competitor pricing

Works for any tenant that has synced inventory plus one or more competitors (`tenants/<id>/config.json` -> `competitors`). No store is hardcoded.
Nothing here sends anything. All drafts stop in an approval queue.

## Files
- `dealerbot/pricing/analysis.py` matching, gaps, ranking, recommendations, guardrails, margin
- `dealerbot/pricing/settings.py` dealer rules (validated; cost-related defaults are empty)
- `dealerbot/pricing/events.py` price-change detection from sync snapshots and `price_history`
- `dealerbot/pricing/briefing.py` daily top actions + 72 h triggers (competitor drop / own price change)
- `dealerbot/pricing/actions.py` drafts, approval queue, audit trail, value log
- `dealerbot/pricing/leads_src.py` read-only access to platform leads (if any)
- `dealerbot/pricing/store.py` file state under `pricing_state/<tenant>/`
- `dealerbot/pricing/api.py` HTTP routes (`/api/pricing/<tenant>/...`)
- `dealerbot/pricing/watch.py` background watcher (change ingest, stale alert, catch-up sync)
- `dealerbot/pricing/serve_test.py` staging server (`python3 dealerbot/pricing/serve_test.py 8097`)
- `dealerbot/server.py` one additive hook that routes `/api/pricing/` to `api.py` (backup `/tmp/server.py.pre-pricing`)
- App: `/workspace/dealer-bot-site/app/pricing2.js`, `pricing2.css`, plus 2 lines in `index.html`
- Tests: `tests/test_pricing.py` (44 unittest cases), `app/tests/pricing_shots.py` (Playwright, makes `app/previews/pricing-*.png`)

## Endpoints (`GET` unless noted)
`analysis`, `briefing`, `events?days=7`, `sync`, `settings` (GET/POST), `costs` (POST), `costs/import` (POST CSV: `vin,cost,floor,holdback`), `actions`, `actions/create` (POST), `actions/<id>/approve|reject|edit` (POST), `audit`, `value`, `value/<id>/outcome` (POST), `leads`, `triggers/done` (POST).
Account tenants need the platform session, CSRF token and manager role. Public seeded tenants use a per-browser sandbox.

## Matching
- New: same year/make/model/trim. Equal MSRP = "like-for-like" (high confidence). Different MSRP: gap shown, marked equipment-adjusted (medium/low). A package code in parentheses is stripped only as a looser key, and flagged.
- Used/CPO: year/make/model/trim plus mileage band (0-5k, 5-15k, 15-30k, 30-50k, 50-75k, 75-100k, 100k+). Always labeled looser. CPO mismatch and far mileage lower confidence.
- Flags: engine/body difference, price above MSRP, "Call for price" (excluded from comparison), different non-conditional rebates (excluded, named), conditional offers (military, etc.) differing by $500+, in-transit and courtesy units.
- Price = advertised price from the dealer's public site. It is not the deal price or out-the-door price.

## Recommendations (defaults, all editable in Costs & rules)
- Tolerance: max($200, 0.5%). Gap over 3% of price = split the difference; smaller gap = match. Aged 90+ days prefers match and is never raised.
- Raise only when we are at least $500 lower, taking 50% of the room. Largest single drop 5%.
- Floors: per-unit floor, % of MSRP, or cost + minimum gross. A floor blocks or limits the move and says so.
- Low-confidence matches say "review first".
- Margin appears only from an entered cost, or from an explicit holdback/assumption the dealer set (labeled "assumed"). Otherwise gap only.

## Actions and value tracking
Draft kinds: internal reprice suggestion, price-match reply to open leads on the unit, follow-up to past leads. Lead drafts wait for the reprice draft to be approved. Opted-out leads are skipped. Approve/reject/edit are audited. Approval does not send and does not change the dealer's website.
Value log: an accepted price change is logged. Outcomes come only from real records (platform sold leads or a manual entry that names who entered it). Empty state otherwise. No projected lift is computed.

## Sync and alerts
- `sync/sync_loop.sh` runs `sync_inventory.py --all --public-only` every 6 hours. Requests go through `netguard`: robots.txt honored, crawl delay at least the site's `Crawl-delay` (10 s on all 4 sites, minimum 3 s enforced), request cap per store.
- `watch.py` ingests new snapshots (about 60 s), logs a stale alert after 14 h, and runs a catch-up sync after 7 h if the loop missed (lock file + 30 min cooldown).
- Change events ignore moves under max($200, 0.5%) as noise (many $122 moves are a fee line). An empty read is never treated as units being removed.
- Run watcher: `nohup python3 -m dealerbot.pricing.watch >> logs/pricing_watch.log 2>&1 &` (from this folder; `--once`, `--dry-run-catchup` available).

## Enable on the live server (8088)
Code is in place but only loads on restart (`./restart_server.sh`). Coordinate with the accounts/lead-intake work before restarting.

## Tests
`python3 -m unittest tests.test_pricing` and `python3 app/tests/pricing_shots.py` (staging server on 8097 must be up).

## Limits and risks
- Site terms of use were not reviewed; robots/crawl-delay are followed but terms may still restrict automated reads. Review before scaling.
- The sync sends a browser-style User-Agent; consider an identifiable one with a contact address.
- Photos are hot-linked from dealer CDNs.
- Prices are only as fresh as the last sync; every screen shows the read time.
- Used matching is looser and often finds nothing.
- No unit costs yet, so no margin figures until entered.
