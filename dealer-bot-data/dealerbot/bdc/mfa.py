"""TOTP (RFC 6238, SHA-1, 6 digits, 30 s) multi-factor sign-in, stdlib only. The shared secret is encrypted at rest with the
server key (AES-256-GCM, same key as the credential vault; AAD binds it to the user). Codes cannot be replayed (last step kept)."""
import base64, hmac, hashlib, struct, secrets, os, time, urllib.parse
from .. import db, config

STEP, DIGITS, WINDOW = 30, 6, 1

def _aes():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from ..dbx import vault
    return AESGCM(vault._key())

def _enc(uid, raw):
    n = os.urandom(12)
    return base64.b64encode(n + _aes().encrypt(n, raw, ("mfa:" + uid).encode())).decode()

def _dec(uid, s):
    b = base64.b64decode(s)
    return _aes().decrypt(b[:12], b[12:], ("mfa:" + uid).encode())

def totp(secret_raw, at=None, step_offset=0):
    ctr = int((at if at is not None else config.now()) // STEP) + step_offset
    h = hmac.new(secret_raw, struct.pack(">Q", ctr), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    code = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(code).zfill(DIGITS), ctr

def begin(uid, email, issuer="Dealer Bot"):
    raw = secrets.token_bytes(20)
    db.run("INSERT INTO mfa(user_id,secret_enc,enabled,created_at) VALUES(?,?,0,?) ON CONFLICT(user_id) DO UPDATE SET secret_enc=excluded.secret_enc, enabled=0, created_at=excluded.created_at, last_step=0",
           (uid, _enc(uid, raw), config.now()))
    b32 = base64.b32encode(raw).decode().rstrip("=")
    uri = "otpauth://totp/" + urllib.parse.quote(f"{issuer}:{email}") + "?" + urllib.parse.urlencode({"secret": b32, "issuer": issuer, "digits": DIGITS, "period": STEP})
    return {"secret": b32, "otpauth_uri": uri, "note": "Shown once. Add it to an authenticator app, then confirm with a 6-digit code."}

def _check(uid, code, row):
    code = str(code or "").strip()
    if not (len(code) == DIGITS and code.isdigit()):
        return False
    raw = _dec(uid, row["secret_enc"])
    for off in range(-WINDOW, WINDOW + 1):
        want, ctr = totp(raw, step_offset=off)
        if hmac.compare_digest(want, code) and ctr > (row["last_step"] or 0):
            db.run("UPDATE mfa SET last_step=? WHERE user_id=?", (ctr, uid))
            return True
    return False

def confirm(uid, code):
    r = db.one("SELECT * FROM mfa WHERE user_id=?", (uid,))
    if not r or not _check(uid, code, r):
        return False
    db.run("UPDATE mfa SET enabled=1, enabled_at=? WHERE user_id=?", (config.now(), uid))
    return True

def enabled(uid):
    r = db.one("SELECT enabled FROM mfa WHERE user_id=?", (uid,))
    return bool(r and r["enabled"])

def verify(uid, code):
    r = db.one("SELECT * FROM mfa WHERE user_id=? AND enabled=1", (uid,))
    return bool(r) and _check(uid, code, r)

def disable(uid):
    db.run("DELETE FROM mfa WHERE user_id=?", (uid,))
