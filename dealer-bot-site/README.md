# Dealer Bot marketing site (static, offline)

Serve: `python3 -m http.server 8088 --bind 127.0.0.1 --directory /workspace/dealer-bot-site` → http://127.0.0.1:8088/

- `index.html`: semantic page (hero, features, team, how it works, demo form, footer), with an importmap mapping `three` to `vendor/three.module.js`.
- `css/styles.css`: all styles, including the reduced-motion fallback and mobile layout.
- `js/main.js`: reveals, card tilt, FLIP/spring panel, team flip cards, demo form (localStorage; TODO POST /api/v1/demo-requests), lazy hero init.
- `js/hero.js`: three.js studio scene (procedural coupe). Lazy-loaded after first paint, DPR capped at 2, pauses when offscreen, when the tab is hidden, or under the panel.
- `js/demos.js`: six interactive mini-demos plus the connected flow (price match → approval queue → sent → book test drive).
- `data/rival_prices.json`: same-brand rival advertised prices (ACTUAL, public dealer sites) (synced from /workspace/dealer-bot-data by `tools/sync_rival_prices.sh`). If there are no rows, the table falls back to values labelled Example.
- `vendor/`: three.js r186 (`three.module.js`, `three.core.js`, addons RoomEnvironment + BufferGeometryUtils), MIT license.

Recording hooks (data-testid): card-{lead,price,drop,follow,approve,convert}, panel-close,
simulate-lead-btn, lead-approve-send-btn, filter-above-btn, price-match-btn (data-row), price-match-confirm, open-queue-link,
queue-card, approve-btn, edit-btn/save-btn, reject-btn, queue-counter, customer-replied-btn, book-slot, booking-confirmation,
calendar-entry, reminder-status, markdown-btn, followup-day-{0,1,3,7}, followup-replied-btn, reset-btn, demo-submit.

## Polish pass (Sep 29, 2026)
- `index.html` + `css/styles.css` + `css/demos.css`: pinned scroll story (hero + 4 chapters) over one sticky WebGL stage; static stacked layout when reduced-motion / ≤2 cores / no WebGL / `?static=1` (`?story=1` forces the pinned mode).
- `js/keyframes.js`: camera/car keyframes for the story. `js/hero.js`: scene (no own loop; `update(t, dt)` + `render()` are driven by `js/main.js`). Adaptive quality: drops DPR, then the floor reflection, if frames are slow.
- `assets/fonts/inter-subset.woff2`: copy of the app font so the site type matches /app/.
- `app/polish.css`: additive override layer for /app/ (one `<link>` in app/index.html).
- Checks: `tools/checks/polish-verify.mjs` (functional), `polish-shots.mjs` (screenshots → previews/polish-*.png), `polish-layout.mjs` (copy fits viewport at 7 sizes), `polish-app-pricing.mjs`.

## For GMs (Sep 29, 2026)
- `gm/` (index, calculator, pilot + PDFs): built by `/workspace/dealer-bot-sales-kit/build/gm/build_gm.py` (pages) and `build_pdf.py` (PDFs) from `content.py`. Real data is read from `data/rival_prices.json` and `data/inventory/*.json` at build time; re-run to refresh. Calculator saves to localStorage only; request form never sends (no live endpoint yet). Verify: `python3 /workspace/gm-work/verify.py http://127.0.0.1:8088 previews`.
