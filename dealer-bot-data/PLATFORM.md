# Dealer Bot platform: what's live, what needs you, known gaps
Updated 2026-09-29. Live workspace: `/app/live/`. The original demo at `/app/` ("Example Motors", simulated and labeled) is unchanged.

## Live now (works for real, tested)
- **Accounts**: sign up / sign in, hashed passwords, secure session cookies, CSRF + same-origin checks, login lockout, roles (manager / salesperson), invite links, per-dealership data isolation, audit log. SQLite at `data/dealerbot.db`.
- **Lead intake**: per-dealership ADF/XML and JSON webhooks with a secret (shown once, rotatable), inbound-email parser endpoint (`/api/v2/intake/{key}/email`) and an IMAP poller stub (`dealerbot/mailpoll.py`). Leads appear in the inbox within seconds. "Send a test lead" is labeled TEST, goes only to a test outbox, and is excluded from all metrics.
- **Drafting + approval**: deterministic template drafter using only real synced inventory/price (with capture time). Optional LLM drafter if `DEALERBOT_LLM_API_KEY` is set (untested with a real key; falls back to templates). Manager-only approval; 9 AM-8 PM store-time window (can be narrowed, never widened); texts held without documented consent; STOP = opt-out; a changed price/status forces redraft; approvals expire after 24h; follow-ups (Day 1/3/7) are drafted, never auto-sent.
- **Delivery providers** (SMTP / Resend / SendGrid, Twilio SMS): built, **OFF**. Real sending needs credentials AND `DEALERBOT_SENDING_ENABLED=1`. Until then the UI says "requires setup" and approved messages are recorded as "approved, not delivered". Test leads can never reach a real provider.
- **Onboarding**: store name, website, brands, competitors -> tenant -> inventory/price sync job with progress -> real inventory table and competitor price comparison, each labeled with source and read date. Re-read on demand and every 6 hours. Setup checklist shows connected vs requires setup.
- **Results**: computed only from the dealership's real activity; "No data yet" until there is some. No sold, gross or ROI numbers.
- **Ops**: `./start_all.sh`, `./backup.sh`, `/api/v2/health`, JSON logs, rate limiting, input validation, Dockerfile + compose + Caddy, `DEPLOY.md`.

## Needs credentials or decisions from Ryder
Domain and host; email provider + sending domain (SPF/DKIM/DMARC); Twilio account + 10DLC registration; each store's postal address (required in every email); optional LLM key; mailbox for inbound leads; lead-source hookups per store; CRM/DMS access for sold/gross; social/Google Business access; terms/privacy pages; confirm "no auto-send, ever".

## Known gaps
- Social posting and Google Business: not built. CRM/DMS write-back and sold/gross: not built.
- IMAP poller is a stub (one mailbox per process, untested against a real mailbox). Email parser's vehicle matching is basic.
- No inbound SMS webhook (Twilio STOP replies not wired); replies are logged by hand or arrive by email intake.
- No password reset or email verification (nothing sends email yet). Invites are copyable links.
- Rate limiter is in-memory, and SQLite is single-node: run one instance.
- Email-domain verification is a manual confirmation checkbox.
- Docker files not built on this box (no Docker here). LLM drafter untested with a real key.
- The public URL is a temporary tunnel; session cookies are only `Secure` over HTTPS.
- Competitor sites are read only from public pages, rate-limited; some sites may block or need a feed (the app says so instead of guessing).

## Tests
`cd /workspace/dealer-bot-data && python3 -m unittest tests.test_platform` (40 tests: auth, isolation, intake, approval rule, window/consent/stop rules, metrics, checklist).
Browser walkthrough: `python3 tests/walkthrough.py http://127.0.0.1:<test port>` against an isolated server; screenshots in `/workspace/dealer-bot-site/app/previews/live-*.png`.
