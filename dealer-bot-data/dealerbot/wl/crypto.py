"""Per-tenant credential encryption. Each tenant gets its OWN AES-256-GCM key, derived with HKDF-SHA256 from the server
master key (DEALERBOT_SECRET_KEY, or the generated key file) and the tenant id. Ciphertext is also bound to (tenant, connector)
via AAD, and stored only in that tenant's directory (secrets.json, mode 600). A ciphertext copied to another tenant, or opened
with another tenant's key, fails authentication. Plaintext is never returned by any API and never logged."""
import json, base64, secrets, time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from . import store

def _master():
    from ..dbx import vault          # reuses the existing master-key handling (env key or generated key file)
    return vault._key()

def tenant_key(tid):
    store.tdir(tid)                 # validates the id
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"dealerbot-wl-tenant-key-v1",
                info=b"tenant:" + tid.encode()).derive(_master())

def _aad(tid, cid):
    return f"dealerbot-wl:{tid}:{cid}".encode()

def put(tid, cid, fields):
    nonce = secrets.token_bytes(12)
    ct = AESGCM(tenant_key(tid)).encrypt(nonce, json.dumps(fields).encode(), _aad(tid, cid))
    with store.lock(tid):
        d = store.read(tid, "secrets.json", {}) or {}
        d[cid] = {"v": 1, "kdf": "hkdf-sha256(tenant)", "n": base64.b64encode(nonce).decode(), "c": base64.b64encode(ct).decode(), "at": time.time()}
        store.write(tid, "secrets.json", d)

def has(tid, cid):
    return cid in (store.read(tid, "secrets.json", {}) or {})

def delete(tid, cid):
    with store.lock(tid):
        d = store.read(tid, "secrets.json", {}) or {}
        ok = d.pop(cid, None) is not None
        store.write(tid, "secrets.json", d)
    return ok

def open_(tid, cid):
    """Decrypt. Used only by a live adapter (none is built yet) and by tests. Raises on tamper / wrong tenant."""
    e = (store.read(tid, "secrets.json", {}) or {}).get(cid)
    if not e:
        return None
    pt = AESGCM(tenant_key(tid)).decrypt(base64.b64decode(e["n"]), base64.b64decode(e["c"]), _aad(tid, cid))
    return json.loads(pt.decode())
