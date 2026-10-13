"""Local MOCK of a VinSolutions-like API for tests. Not VinSolutions. Paths are OUR ASSUMPTIONS (real ones are partner-gated).
Implements: POST /oauth/token (client_credentials), POST /leads/{id}/notes, GET /leads?since=. Requires `api_key` header + Bearer token.
Binds 127.0.0.1 on an ephemeral port. Records calls for assertions."""
import json, threading, http.server, urllib.parse


class MockVinSolutions:
    def __init__(self, client_id="mock-client", client_secret="mock-secret", api_key="mock-key"):
        self.creds = (client_id, client_secret, api_key)
        self.notes, self.calls, self.tokens = [], [], set()
        self.leads = [{"leadId": "V-1001", "status": "Sold", "soldDate": "2026-09-20T00:00:00-05:00", "customer": {"email": "mock1@example.com"}, "gross": 2500}]
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def _auth(self):
                ok = self.headers.get("api_key") == outer.creds[2] and (self.headers.get("Authorization") or "").replace("Bearer ", "") in outer.tokens
                if not ok:
                    self._send(401, {"error": "unauthorized"})
                return ok

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0); raw = self.rfile.read(n).decode()
                outer.calls.append(("POST", self.path))
                if self.path == "/oauth/token":
                    f = urllib.parse.parse_qs(raw)
                    if f.get("client_id") == [outer.creds[0]] and f.get("client_secret") == [outer.creds[1]] and f.get("grant_type") == ["client_credentials"]:
                        t = "tok-%d" % (len(outer.tokens) + 1); outer.tokens.add(t); return self._send(200, {"access_token": t, "token_type": "Bearer", "expires_in": 3600})
                    return self._send(400, {"error": "invalid_client"})
                if not self._auth():
                    return
                if self.path.startswith("/leads/") and self.path.endswith("/notes"):
                    body = json.loads(raw or "{}"); outer.notes.append({"lead": self.path.split("/")[2], **body}); return self._send(201, {"ok": True, "id": len(outer.notes)})
                self._send(404, {"error": "not found"})

            def do_GET(self):
                outer.calls.append(("GET", self.path))
                if not self._auth():
                    return
                if self.path.startswith("/leads"):
                    return self._send(200, {"leads": outer.leads})
                self._send(404, {"error": "not found"})
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def env(self):
        return {"VIN_CLIENT_ID": self.creds[0], "VIN_CLIENT_SECRET": self.creds[1], "VIN_API_KEY": self.creds[2]}

    def close(self):
        self.httpd.shutdown(); self.httpd.server_close()
