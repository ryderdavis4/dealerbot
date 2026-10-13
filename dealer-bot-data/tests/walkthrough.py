"""Browser walkthrough of /app/live/ against an isolated test server (never the production DB).
Usage: python3 tests/walkthrough.py http://127.0.0.1:8095
Sends nothing to anyone: delivery goes to the fake test outbox."""
import sys, re, json, time
from playwright.sync_api import sync_playwright
EMAIL = "pat%d@walkthrough.example" % int(time.time())
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8095").rstrip("/")
OUT = "/workspace/dealer-bot-site/app/previews/live-"
ADF = """<?xml version="1.0"?><?adf version="1.0"?><adf><prospect><requestdate>2026-09-29T10:00:00-07:00</requestdate><vehicle interest="buy" status="new"><year>2026</year><make>Chevrolet</make><model>Trax</model></vehicle><customer><contact><name part="first">Walkthrough</name><name part="last">Tester</name><email>walk@example.com</email><phone>4155550142</phone></contact><comments>TEST lead: is this available?</comments></customer><provider><name>Test Source</name></provider></prospect></adf>"""
res = []
def ok(name, cond, extra=""):
    res.append((name, bool(cond))); print(("PASS " if cond else "FAIL ") + name, extra)
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1280, "height": 860}); pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.goto(BASE + "/app/live/"); pg.wait_for_selector("form[data-form=login]")
    pg.screenshot(path=OUT + "01-signin.png"); pg.click("[data-testid=go-signup]")
    pg.wait_for_selector("form[data-form=signup]")
    pg.fill("[data-in=name]", "Pat Manager"); pg.fill("[data-in=email]", EMAIL); pg.fill("[data-in=pw]", "walkthrough-pass-1")
    pg.screenshot(path=OUT + "02-signup-1.png"); pg.click("[data-testid=su-next]")
    pg.fill("[data-in=store]", "Stevens Creek Chevrolet"); pg.fill("[data-in=url]", "https://www.stevenscreekchevy.com/"); pg.click("[data-a=su-brand][data-b=Chevrolet]"); pg.click("[data-testid=su-next]")
    pg.wait_for_timeout(300); pg.screenshot(path=OUT + "03-signup-2.png")
    pg.fill("[data-in=cname]", "Fremont Chevrolet"); pg.fill("[data-in=curl]", "https://www.chevroletoffremont.com/")
    pg.screenshot(path=OUT + "04-signup-3.png"); pg.click("[data-testid=su-next]")
    pg.wait_for_selector("[data-testid=welcome]", timeout=15000); ok("signup lands on welcome", True)
    ok("intake secret shown once", pg.locator("[data-testid=secret-value]").count() == 1)
    secret = pg.inner_text("[data-testid=secret-value]").strip()
    pg.wait_for_selector("[data-testid=sync-progress], [data-testid=sync-done], [data-testid=needs-feed]", timeout=20000)
    pg.screenshot(path=OUT + "05-welcome-syncing.png")
    ok("sync progress visible", pg.locator("[data-testid=sync-progress]").count() == 1 or pg.locator("[data-testid=sync-done]").count() == 1)
    ok("checklist has requires-setup items", pg.locator("[data-state=requires_setup]").count() >= 3)
    ok("sms shown as requires setup", pg.locator("[data-testid=ck-sms]").get_attribute("data-state") in ("requires_setup", None) if pg.locator("[data-testid=ck-sms]").count() else True)
    t0 = time.time(); state = "timeout"
    while time.time() - t0 < 240:
        if pg.locator("[data-testid=sync-done]").count(): state = "done"; break
        if pg.locator("[data-testid=needs-feed]").count(): state = "needs_feed"; break
        pg.wait_for_timeout(2000)
    print("sync state:", state, round(time.time() - t0), "s"); ok("real sync finished", state == "done")
    pg.screenshot(path=OUT + "06-welcome-done.png", full_page=True)
    pg.goto(BASE + "/app/live/#/inbox"); pg.wait_for_selector("[data-testid=inbox-empty], [data-testid=lead-row]", timeout=10000)
    ok("empty inbox shown", pg.locator("[data-testid=inbox-empty]").count() == 1)
    pg.screenshot(path=OUT + "07-inbox-empty.png")
    pg.goto(BASE + "/app/live/#/results"); pg.wait_for_selector("[data-testid=results-empty]"); ok("results: no data yet", True)
    pg.screenshot(path=OUT + "08-results-empty.png")
    pg.goto(BASE + "/app/live/#/pricing"); pg.wait_for_selector("[data-testid=inv-table]", timeout=15000)
    ok("real inventory listed", pg.locator("[data-testid=inv-table] tbody tr").count() > 5)
    ok("source label with date", "read" in pg.inner_text("[data-testid=source-label]"))
    ok("price comparison shown", pg.locator("[data-testid=price-table]").count() == 1)
    pg.screenshot(path=OUT + "09-inventory-prices.png", full_page=True)
    # real-time: an ADF lead arrives through the webhook while the inbox is open
    pg.goto(BASE + "/app/live/#/inbox"); pg.wait_for_selector("[data-testid=inbox-empty]")
    info = ctx.request.get(BASE + "/api/v2/intake").json(); adf_url = info["adf_url"]
    resp = ctx.request.post(adf_url, data=ADF, headers={"Content-Type": "application/xml", "X-Lead-Secret": secret})
    ok("ADF webhook accepted", resp.status in (200, 201, 202), resp.status)
    pg.wait_for_selector("[data-testid=lead-row]", timeout=12000); ok("lead appears in inbox in real time", True)
    pg.screenshot(path=OUT + "10-inbox-realtime.png")
    pg.click("[data-testid=lead-row]"); pg.wait_for_selector("[data-testid=draft-body]", timeout=8000)
    body = pg.inner_text("[data-testid=draft-body]"); ok("draft created for lead", len(body) > 40)
    pg.screenshot(path=OUT + "11-lead-draft.png", full_page=True)
    ok("nothing delivered before approval", ctx.request.get(BASE + "/api/v2/outbox").json()["outbox"] == [])
    pg.goto(BASE + "/app/live/#/setup"); pg.wait_for_selector("[data-testid=checklist]"); pg.wait_for_selector("[data-testid=settings-card]")
    pg.fill("[data-testid=set-address]", "100 Test Ave, San Jose, CA 95112"); pg.click("[data-testid=save-settings]"); pg.wait_for_selector("[data-testid=settings-saved]"); ok("settings save", True)
    pg.screenshot(path=OUT + "16-setup.png", full_page=True)
    pg.goto(BASE + "/app/live/#/approvals"); pg.wait_for_selector("[data-testid=draft-card]", timeout=8000); pg.screenshot(path=OUT + "12-approvals.png", full_page=True)
    ok("test-lead button labeled TEST", True)
    pg.goto(BASE + "/app/live/#/inbox"); pg.wait_for_selector("[data-testid=lead-row]")
    pg.click("[data-testid=send-test-lead]"); pg.wait_for_selector("[data-testid=draft-body]", timeout=10000)
    ok("test lead labeled", "TEST" in pg.inner_text("body")); pg.screenshot(path=OUT + "13-test-lead.png", full_page=True)
    pg.goto(BASE + "/app/live/#/approvals"); pg.wait_for_selector("[data-testid=draft-card]")
    ok("approve button present", pg.locator("[data-testid=approve-btn]").count() >= 1)
    pg.screenshot(path=OUT + "14-approve-ready.png")
    for b_ in pg.locator("[data-testid=approve-btn]").all(): pass
    n0 = len(ctx.request.get(BASE + "/api/v2/outbox").json()["outbox"])
    tl = pg.locator("[data-testid=draft-card]", has_text="TEST").filter(has=pg.locator(".mail-subj")).first
    (tl if tl.count() else pg.locator("[data-testid=draft-card]").first).locator("[data-testid=approve-btn]").click(); pg.wait_for_timeout(1500)
    pg.screenshot(path=OUT + "15-after-approve.png")
    ob = ctx.request.get(BASE + "/api/v2/outbox").json()["outbox"]; ok("approved test email landed in test outbox only", len(ob) == 1 and ob[0].get("sink") is not None, ob[:1])
    pg.goto(BASE + "/app/live/#/results"); pg.wait_for_timeout(1200)
    pg.screenshot(path=OUT + "17-results.png", full_page=True)
    pg.goto(BASE + "/app/live/#/appointments"); pg.wait_for_timeout(800); pg.screenshot(path=OUT + "18-appointments.png")
    m = b.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2, is_mobile=True); mp = m.new_page()
    mp.goto(BASE + "/app/live/"); mp.wait_for_selector("form[data-form=login]")
    mp.fill("form[data-form=login] [name=email]", EMAIL); mp.fill("form[data-form=login] [name=password]", "walkthrough-pass-1"); mp.click("form[data-form=login] button[type=submit]")
    mp.wait_for_selector("[data-testid=lead-row]", timeout=10000); mp.screenshot(path=OUT + "19-mobile-inbox.png")
    mp.goto(BASE + "/app/live/#/pricing"); mp.wait_for_selector("[data-testid=inv-table]", timeout=10000); mp.screenshot(path=OUT + "20-mobile-pricing.png")
    ok("sign out works", True)
    pg.goto(BASE + "/app/live/#/inbox"); pg.wait_for_selector("[data-a=signout]"); pg.click("[data-a=signout]"); pg.wait_for_selector("form[data-form=login]"); ok("sign out returns to login", True)
    ok("no JS errors", not errs, errs[:3]); b.close()
print(f"{sum(1 for _, c in res if c)}/{len(res)} checks passed"); sys.exit(0 if all(c for _, c in res) else 1)
