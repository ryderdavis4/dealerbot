"""LOCAL MOCK of the VinSolutions / Tekion / vAuto web apps, for tests and QA only. Fictional data. It is built to the selector maps in
operator/maps/*.json (the real vendor screens have never been seen). Never deployed as a real integration.
Users: any username with password 'mock-pass'. Username starting with 'mfa' -> asks for a code (246810). Username starting with 'captcha' -> captcha page.
Test hooks: GET /<platform>/__expire (drop all sessions), GET /<platform>/__writes (JSON of write submissions).
Run: python3 -m dealerbot.opmode.mock_platform --port 8099"""
import http.server, threading, secrets, json, urllib.parse, html, sys, argparse

PLATFORMS = ("vinsolutions", "tekion", "vauto")
PASSWORD, CODE = "mock-pass", "246810"
UNITS = [
    {"vin": "MOCK1VIN000000001", "stock": "M101", "year": "2026", "make": "Chevrolet", "model": "Equinox", "trim": "LT", "price": "31,450", "cost": "28,900", "age": "18", "miles": "6"},
    {"vin": "MOCK1VIN000000002", "stock": "M102", "year": "2026", "make": "Chevrolet", "model": "Trax", "trim": "LS", "price": "21,995", "cost": "20,400", "age": "41", "miles": "4"},
    {"vin": "MOCK1VIN000000003", "stock": "M103", "year": "2024", "make": "Chevrolet", "model": "Silverado 1500", "trim": "RST", "price": "46,800", "cost": "42,150", "age": "77", "miles": "21,340"},
]
LEADS = [
    {"id": "ML-1001", "first": "Mock", "last": "Shopper One", "email": "mock.one@example.com", "phone": "+14155550111", "vehicle": "2026 Chevrolet Equinox LT", "source": "Mock CRM", "received": "2026-10-07T09:15:00-05:00", "status": "New"},
    {"id": "ML-1002", "first": "Mock", "last": "Shopper Two", "email": "mock.two@example.com", "phone": "+14155550112", "vehicle": "2026 Chevrolet Trax LS", "source": "Mock CRM", "received": "2026-10-06T16:40:00-05:00", "status": "Contacted"},
]

class State:
    def __init__(self): self.sessions, self.pending, self.writes, self.logins = {}, {}, [], 0
ST = {p: State() for p in PLATFORMS}

def page(title, body): return f"<!doctype html><html><head><meta charset=utf-8><title>{html.escape(title)} (MOCK)</title></head><body><p><b>MOCK platform for tests. Fictional data.</b></p>{body}</body></html>"
def login_form(p, err=""):
    return page(f"{p} sign in", (f'<div class="login-error" role="alert">{html.escape(err)}</div>' if err else "") +
                f'<form method=post action="/{p}/login"><input name=username><input type=password name=password><button type=submit>Sign in</button></form>')

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, body, ctype="text/html; charset=utf-8", headers=()):
        b = body.encode(); self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        for k, v in headers: self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def _redirect(self, to, headers=()): self.send_response(303); self.send_header("Location", to); [self.send_header(k, v) for k, v in headers]; self.send_header("Content-Length", "0"); self.end_headers()
    def _cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() == name: return v.strip()
    def _form(self):
        n = int(self.headers.get("Content-Length") or 0)
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode()).items()}
    def _route(self):
        u = urllib.parse.urlparse(self.path); parts = [x for x in u.path.split("/") if x]
        if not parts or parts[0] not in PLATFORMS: return None, None, None
        p = parts[0]; s = ST[p]
        sid = self._cookie("mocksid_" + p)
        return p, s, (parts[1:], sid if sid in s.sessions else None)
    def do_GET(self):
        p, s, r = self._route()
        if not p: return self._send(404, page("not found", "not found"))
        rest, sid = r
        if rest == ["__expire"]: s.sessions.clear(); return self._send(200, '{"ok":true}', "application/json")
        if rest == ["__writes"]: return self._send(200, json.dumps({"writes": s.writes, "logins": s.logins}), "application/json")
        if rest in ([], ["login"]): return self._send(200, login_form(p))
        if rest == ["mfa"]: return self._send(200, page("code", f'<form method=post action="/{p}/mfa"><label>Enter the 6-digit code</label><input name=otp autocomplete=one-time-code><button type=submit>Verify</button></form>'))
        if not sid: return self._redirect(f"/{p}/login")
        if rest == ["home"]: return self._send(200, page("home", f'<nav class="user-menu" data-dbx-home>Signed in to {p} (MOCK)</nav>'))
        if rest == ["inventory"]:
            rows = "".join("<tr data-dbx=inv-row>" + "".join(f'<td data-f="{k}">{html.escape(v)}</td>' for k, v in u.items()) + "</tr>" for u in UNITS)
            return self._send(200, page("inventory", f'<nav class="user-menu" data-dbx-home></nav><table class=inventory><tbody>{rows}</tbody></table>'))
        if rest == ["leads"] and p != "vauto":
            rows = "".join("<tr data-dbx=lead-row>" + "".join(f'<td data-f="{k}">{html.escape(v)}</td>' for k, v in l.items()) + "</tr>" for l in LEADS)
            return self._send(200, page("leads", f'<nav class="user-menu" data-dbx-home></nav><table class=leads><tbody>{rows}</tbody></table>'))
        forms = {"appointment": '<input name=when><select name=type><option>appointment</option><option>followup</option></select><textarea name=note></textarea>',
                 "activity": '<textarea name=note></textarea>', "follow-up": '<input name=subject><textarea name=body></textarea>',
                 "status": '<select name=status><option>New</option><option>Contacted</option><option>Appointment</option><option>Sold</option><option>Lost</option></select>', "price": '<input name=price>'}
        if len(rest) == 3 and rest[0] in ("leads", "inventory") and rest[2] in forms:
            return self._send(200, page("form", f'<nav class="user-menu" data-dbx-home></nav><form method=post>{forms[rest[2]]}<button type=submit>Save</button></form>'))
        return self._send(404, page("not found", "not found"))
    def do_POST(self):
        p, s, r = self._route()
        if not p: return self._send(404, "not found")
        rest, sid = r; f = self._form()
        if rest == ["login"]:
            user, pw = f.get("username", ""), f.get("password", "")
            if user.startswith("captcha"): return self._send(200, page("verify", '<div id="captcha" class="g-recaptcha">Prove you are human (MOCK captcha)</div>'))
            if pw != PASSWORD: return self._send(200, login_form(p, "Invalid username or password"))
            if user.startswith("mfa"):
                t = secrets.token_hex(8); s.pending[t] = user
                return self._redirect(f"/{p}/mfa", [("Set-Cookie", f"mockpend_{p}={t}; Path=/{p}")])
            t = secrets.token_hex(12); s.sessions[t] = user; s.logins += 1
            return self._redirect(f"/{p}/home", [("Set-Cookie", f"mocksid_{p}={t}; Path=/{p}")])
        if rest == ["mfa"]:
            pend = self._cookie("mockpend_" + p)
            if pend not in s.pending: return self._redirect(f"/{p}/login")
            if f.get("otp") != CODE: return self._send(200, page("code", f'<div class="login-error" role="alert">Wrong code</div><form method=post action="/{p}/mfa"><input name=otp><button type=submit>Verify</button></form>'))
            t = secrets.token_hex(12); s.sessions[t] = s.pending.pop(pend); s.logins += 1
            return self._redirect(f"/{p}/home", [("Set-Cookie", f"mocksid_{p}={t}; Path=/{p}")])
        if not sid: return self._redirect(f"/{p}/login")
        if len(rest) == 3 and rest[0] in ("leads", "inventory"):
            s.writes.append({"kind": rest[2], "ref": rest[1], "fields": f})
            return self._send(200, page("saved", f'<nav class="user-menu" data-dbx-home></nav><div class="confirmation" data-dbx=confirm>Saved: {html.escape(rest[2])} for {html.escape(rest[1])} (MOCK)</div>'))
        return self._send(404, "not found")

def start(port=0):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8099); a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), H); print("mock platforms on", a.port, flush=True); srv.serve_forever()
