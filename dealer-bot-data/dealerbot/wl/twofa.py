"""Sign-in codes (2FA), saved per store and per tool. Dealer Bot never bypasses or turns off a vendor's two-step verification.

  trusted_device  (recommended for the pilot) - the bot signs in once, a manager types the code that one time and the bot ticks
                  "remember this device". A new code is needed only when the vendor's session expires; the manager is asked in
                  the approval inbox. Nothing is stored here beyond the choice (and who receives the code).
  bot_totp        - a dedicated, limited-access Dealer Bot user whose 2-step verification uses an authenticator app. The store's
                  admin pastes the authenticator setup key (TOTP secret). It is encrypted with the same per-store, per-tool
                  AES-256-GCM vault as the logins (crypto.put, slot "<tool>_totp"), is never returned, shown or logged, and is
                  used today ONLY to show a test code so the admin can confirm the key was pasted correctly. No live login uses it.
  vendor_access   - official vendor access (long term). Not available yet; no partnership is claimed.

TOTP is RFC 6238 (HOTP, RFC 4226, over a 30-second time counter), standard library only."""
import base64, hashlib, hmac, re, struct, time
from . import store, crypto

METHODS = {
    "trusted_device": {
        "title": "Stay signed in on a trusted device", "badge": "Recommended for the pilot",
        "body": "The bot signs in once, a manager enters the code that one time, and the bot ticks \u2018remember this device\u2019. "
                "It needs a code again only when the session expires (often every few weeks), and the manager is notified in the approval inbox.",
        "available": True},
    "bot_totp": {
        "title": "Dedicated bot user with an authenticator app", "badge": None,
        "body": "Your store's admin creates a limited-access Dealer Bot user. When setting up its 2-step verification, paste the "
                "authenticator setup key (TOTP secret) below. It is stored encrypted with your store's own key and is never shown or logged.",
        "note": "Requires approval from your store's IT or account admin and must follow the vendor's terms.",
        "available": True},
    "vendor_access": {
        "title": "Official vendor access", "badge": "Long term",
        "body": "Cox Automotive partner program for VinSolutions/vAuto, or your DMS provider's program: direct connection, no codes.",
        "status": "Not available yet", "available": False},
}
ORDER = ["trusted_device", "bot_totp", "vendor_access"]
NEVER = "Dealer Bot never bypasses or turns off a vendor's two-step verification. No live sign-in is attempted today."
B32 = re.compile(r"^[A-Z2-7]+=*$")
PERIOD, DIGITS = 30, 6

class TErr(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

# ---------------- RFC 4226 / RFC 6238 ----------------
def hotp(key, counter, digits=DIGITS, digest=hashlib.sha1):
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)

def totp(key, t=None, digits=DIGITS, period=PERIOD, digest=hashlib.sha1, t0=0):
    t = time.time() if t is None else t
    return hotp(key, int((int(t) - t0) // period), digits, digest)

def seconds_left(t=None, period=PERIOD):
    t = time.time() if t is None else t
    return period - int(t) % period

def decode_secret(s):
    """Authenticator setup keys are base32 (often shown in groups with spaces). Returns the raw key bytes or raises TErr."""
    if not isinstance(s, str):
        raise TErr(400, "Paste the setup key as text.")
    s = re.sub(r"[\s-]", "", s).upper()
    if not s or len(s) > 128 or not B32.match(s):
        raise TErr(400, "That doesn't look like an authenticator setup key (letters A-Z and digits 2-7).")
    s = s.rstrip("=")
    try:
        key = base64.b32decode(s + "=" * (-len(s) % 8))
    except Exception:
        raise TErr(400, "That doesn't look like an authenticator setup key.")
    if len(key) < 10:
        raise TErr(400, "That setup key is too short. Copy the whole key shown by the vendor.")
    return s, key

# ---------------- per-store, per-tool settings ----------------
def _slot(cid): return cid + "_totp"

def options():
    return [{"id": k, **METHODS[k]} for k in ORDER]

def state(tid, cid):
    s = (store.read(tid, "twofa.json", {}) or {}).get(cid) or {}
    m = s.get("method") if s.get("method") in METHODS else None
    return {"method": m, "method_title": METHODS[m]["title"] if m else None, "code_contact": s.get("code_contact") or "",
            "key_saved": crypto.has(tid, _slot(cid)), "key_saved_at": s.get("key_saved_at") if crypto.has(tid, _slot(cid)) else None,
            "updated_at": s.get("updated_at"), "updated_by": s.get("updated_by"), "never": NEVER}

def save(tid, cid, body, actor):
    m = body.get("method")
    if m not in METHODS:
        raise TErr(400, "Pick one of the three sign-in code options.")
    if not METHODS[m]["available"]:
        raise TErr(409, "Official vendor access is not available yet. Pick another option for now.")
    if set(body) - {"method", "totp_secret", "code_contact"}:
        raise TErr(400, "unknown fields")
    contact = (body.get("code_contact") or "").strip()
    if contact and (len(contact) > 80 or not re.match(r"^[\w .,&'()/+@#-]+$", contact, re.U)):
        raise TErr(400, "Who gets the code: up to 80 plain characters")
    sec = body.get("totp_secret")
    key_saved_at = None
    if m == "bot_totp" and sec not in (None, ""):
        norm, _ = decode_secret(sec)
        crypto.put(tid, _slot(cid), {"secret": norm})
        key_saved_at = store.now_iso()
    elif m == "bot_totp" and not crypto.has(tid, _slot(cid)):
        raise TErr(400, "Paste the authenticator setup key for the Dealer Bot user.")
    with store.lock(tid):
        d = store.read(tid, "twofa.json", {}) or {}
        prev = d.get(cid) or {}
        d[cid] = {"method": m, "code_contact": contact, "updated_at": store.now_iso(), "updated_by": actor,
                  "key_saved_at": key_saved_at or prev.get("key_saved_at")}
        store.write(tid, "twofa.json", d)
    return state(tid, cid)

def remove_key(tid, cid):
    crypto.delete(tid, _slot(cid))
    with store.lock(tid):
        d = store.read(tid, "twofa.json", {}) or {}
        if cid in d:
            d[cid]["key_saved_at"] = None
            if d[cid].get("method") == "bot_totp": d[cid]["method"] = None
            store.write(tid, "twofa.json", d)

def remove_all(tid, cid):
    crypto.delete(tid, _slot(cid))
    with store.lock(tid):
        d = store.read(tid, "twofa.json", {}) or {}
        if d.pop(cid, None) is not None: store.write(tid, "twofa.json", d)

def test_code(tid, cid, t=None):
    """Only the current 6-digit code and the seconds left: never the key. Used to compare with the vendor's setup screen /
    the admin's authenticator app. Not used for any sign-in."""
    try:
        e = crypto.open_(tid, _slot(cid))
    except Exception:
        e = None
    if not e or not e.get("secret"):
        raise TErr(404, "No authenticator key saved for this tool yet.")
    _, key = decode_secret(e["secret"])
    t = time.time() if t is None else t
    return {"code": totp(key, t), "seconds_left": seconds_left(t), "period": PERIOD,
            "note": "Compare with the code on the vendor's setup screen or your authenticator app. Dealer Bot did not sign in anywhere."}
