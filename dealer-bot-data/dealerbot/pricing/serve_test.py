#!/usr/bin/env python3
"""Test/staging server: the normal Dealer Bot server + the pricing API mounted, on its own port (default 8095) and with the
scheduler/sync workers disabled by default. Does not touch the live servers. Usage: python3 dealerbot/pricing/serve_test.py [port]"""
import os, sys
os.environ.setdefault("DEALERBOT_SCHEDULER", "0")
os.environ.setdefault("DEALERBOT_SYNC_DISABLED", "1")
import tempfile   # isolate job state so starting this server never marks the live server's running jobs as failed
os.environ.setdefault("DEALERBOT_JOBS_DIR", tempfile.mkdtemp(prefix="pricing-test-jobs-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
port = sys.argv[1] if len(sys.argv) > 1 else "8095"
os.environ["DEALERBOT_PORT"] = port
from dealerbot import server
from dealerbot.pricing import api as papi
_get, _post = server.Handler.do_GET, server.Handler.do_POST
def do_GET(self):
    import urllib.parse
    u = urllib.parse.urlsplit(self.path)
    if papi.handle(self, "GET", u.path, urllib.parse.parse_qs(u.query)):
        return
    return _get(self)
def do_POST(self):
    import urllib.parse
    u = urllib.parse.urlsplit(self.path)
    if papi.handle(self, "POST", u.path, urllib.parse.parse_qs(u.query)):
        return
    return _post(self)
server.Handler.do_GET, server.Handler.do_POST = do_GET, do_POST
if __name__ == "__main__":
    server.main()
