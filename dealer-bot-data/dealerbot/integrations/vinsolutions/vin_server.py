#!/usr/bin/env python3
"""Standalone test/preview server for the VinSolutions integration (default port 8096). Reuses the Dealer Bot static+API Handler
and adds /api/vin/*. Does not modify server.py, does not touch ports 8088-8093.
    DEALERBOT_VIN_PORT=8096 DEALERBOT_VIN_DATA=/tmp/vin-data python3 -m dealerbot.integrations.vinsolutions.vin_server
"""
import os, sys, functools, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from dealerbot import server as base
from dealerbot.integrations.vinsolutions import api

PORT = int(os.environ.get("DEALERBOT_VIN_PORT", "8096"))


class VinHandler(base.Handler):
    def _vin(self, method):
        u = urllib.parse.urlsplit(self.path)
        if not u.path.startswith("/api/vin/"):
            return False
        body = b""
        if method == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            if n > api.MAX_UPLOAD + 1000:
                self.err(413, "too large"); return True
            body = self.rfile.read(n)
        code, hdrs, raw = api.handle(method, u.path, urllib.parse.parse_qs(u.query), self.headers, body)
        self.send_response(code)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        return True

    def do_GET(self):
        if not self._vin("GET"):
            super().do_GET()

    def do_POST(self):
        if not self._vin("POST"):
            super().do_POST()


if __name__ == "__main__":
    handler = functools.partial(VinHandler, directory=base.SITE)
    httpd = base.Server((base.BIND, PORT), handler)
    base.log(f"Dealer Bot + VinSolutions integration (MOCK ONLY) on http://{base.BIND}:{PORT}")
    httpd.serve_forever()
