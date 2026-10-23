#!/usr/bin/env python3
"""First-boot seed: copy the bundled tenant data (seed/tenants) into $DEALERBOT_DATA_DIR on the persistent disk.
Idempotent: a new tenant directory is copied whole. An existing one is refreshed only when the bundled seed changed
(seed stamp = SHA-256 of the seed files); then only the files shipped in the seed are overwritten and anything else on the
disk (jobs, drafts, approvals) is kept. Parsed window-sticker records (seed/sticker_cache) are added if missing, never overwritten."""
import os, shutil, sys, datetime, hashlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "seed", "tenants")
DATA = os.environ.get("DEALERBOT_DATA_DIR")
if not DATA:
    sys.exit("seed_data: DEALERBOT_DATA_DIR is not set; refusing to guess a data location")
dst_root = os.environ.get("DEALERBOT_TENANTS_DIR") or os.path.join(DATA, "tenants")
for d in (dst_root, os.path.join(DATA, "data"), os.path.join(DATA, "state")):
    os.makedirs(d, exist_ok=True)
def files(top):
    return sorted(os.path.relpath(os.path.join(r, f), top) for r, _, fs in os.walk(top) for f in fs if f != ".seed_stamp")
def stamp(top):
    h = hashlib.sha256()
    for rel in files(top):
        h.update(rel.encode()); h.update(open(os.path.join(top, rel), "rb").read())
    return h.hexdigest()
copied = []
for name in sorted(os.listdir(SRC)):
    s, d = os.path.join(SRC, name), os.path.join(dst_root, name)
    if not os.path.isdir(s):
        continue
    st, sp = stamp(s), os.path.join(d, ".seed_stamp")
    if os.path.exists(d) and os.path.exists(sp) and open(sp).read().strip() == st:
        continue
    for rel in files(s):
        os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
        shutil.copy2(os.path.join(s, rel), os.path.join(d, rel))
    open(sp, "w").write(st)
    copied.append(name)
sc_src = os.path.join(ROOT, "seed", "sticker_cache")
sc_dst = os.environ.get("DEALERBOT_STICKER_CACHE") or os.path.join(DATA, "sticker_cache")
if os.path.isdir(sc_src):
    os.makedirs(sc_dst, exist_ok=True)
    n = 0
    for f in os.listdir(sc_src):
        if not os.path.exists(os.path.join(sc_dst, f)):
            shutil.copy2(os.path.join(sc_src, f), os.path.join(sc_dst, f)); n += 1
    print(f"seed_data: sticker records added {n}")
marker = os.path.join(DATA, ".seeded")
if copied or not os.path.exists(marker):
    with open(marker, "a") as f:
        f.write(f"{datetime.datetime.now().isoformat()} copied={','.join(copied) or '-'}\n")
print(f"seed_data: data dir {DATA}; copied {copied or 'nothing (already seeded)'}")
