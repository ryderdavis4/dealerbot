"""Inbound-email lead poller (STUB you can point at a mailbox).

Reads UNSEEN messages from an IMAP inbox and forwards each raw message to the tenant's
/api/v2/intake/{key}/email endpoint, which parses ADF attachments / labeled lead emails.
Messages are only marked as seen after the server accepted them. Sends nothing.

Env: DEALERBOT_MAIL_POLL_HOST, _PORT (993), _USER, _PASSWORD, _FOLDER (INBOX), _INTERVAL (60),
     DEALERBOT_MAIL_POLL_INTAKE_URL (full URL incl. key, e.g. http://127.0.0.1:8088/api/v2/intake/<key>/email),
     DEALERBOT_MAIL_POLL_SECRET (that dealership's intake secret).
One poller process per dealership mailbox, OR catch-all mode (DEALERBOT_MAIL_POLL_MODE=catchall): one mailbox receives mail for
<store key>@DEALERBOT_INTAKE_EMAIL_DOMAIN and each message is routed in-process to the store whose key is in the recipients
(must run on the app host, same data dir). INTAKE_URL/SECRET are not needed in catch-all mode.
"""
import imaplib, os, time, sys, json, urllib.request

def env(k, d=None): return os.environ.get("DEALERBOT_MAIL_POLL_" + k, d)

def poll_once():
    host, user, pw = env("HOST"), env("USER"), env("PASSWORD")
    url, secret = env("INTAKE_URL"), env("SECRET")
    catchall = env("MODE", "") == "catchall"
    if catchall:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from dealerbot import db as _db
        from dealerbot.crm import service as _crm
        _db.connect()
    if not (host and user and pw and (catchall or (url and secret))):
        raise SystemExit("mail poller not configured (HOST/USER/PASSWORD/INTAKE_URL/SECRET)")
    n = 0
    M = imaplib.IMAP4_SSL(host, int(env("PORT", "993")))
    try:
        M.login(user, pw); M.select(env("FOLDER", "INBOX"))
        typ, data = M.search(None, "UNSEEN")
        for num in (data[0].split() if typ == "OK" else []):
            typ, msg = M.fetch(num, "(BODY.PEEK[])")
            raw = msg[0][1]
            if catchall:
                try:
                    res = _crm.route_inbound_email(raw)
                    print(json.dumps({"event": "mailpoll_routed", "result": res.get("result"), "tenant": res.get("tenant")}), flush=True)
                    M.store(num, "+FLAGS", "\\Seen"); n += 1
                except Exception as e:
                    print(json.dumps({"event": "mailpoll_route_failed", "error": type(e).__name__}), flush=True)
                continue
            req = urllib.request.Request(url, data=raw, method="POST", headers={"Content-Type": "message/rfc822", "X-Lead-Secret": secret})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    r.read()
                M.store(num, "+FLAGS", "\\Seen"); n += 1
            except Exception as e:
                print(json.dumps({"event": "mailpoll_forward_failed", "error": str(e)[:200]}), flush=True)
    finally:
        try: M.logout()
        except Exception: pass
    return n

if __name__ == "__main__":
    while True:
        try:
            n = poll_once(); print(json.dumps({"event": "mailpoll", "forwarded": n}), flush=True)
        except SystemExit as e:
            sys.exit(str(e))
        except Exception as e:
            print(json.dumps({"event": "mailpoll_error", "error": str(e)[:200]}), flush=True)
        time.sleep(int(env("INTERVAL", "60")))
