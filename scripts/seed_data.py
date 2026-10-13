#!/usr/bin/env python3
"""First-boot seed: copy the bundled tenant data (seed/tenants) into $DEALERBOT_DATA_DIR on the persistent disk.
Idempotent: a tenant directory that already exists on the disk is never overwritten, and a marker file records the seed."""
import os, shutil, sys, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "seed", "tenants")
DATA = os.environ.get("DEALERBOT_DATA_DIR")
if not DATA:
    sys.exit("seed_data: DEALERBOT_DATA_DIR is not set; refusing to guess a data location")
dst_root = os.environ.get("DEALERBOT_TENANTS_DIR") or os.path.join(DATA, "tenants")
for d in (dst_root, os.path.join(DATA, "data"), os.path.join(DATA, "state")):
    os.makedirs(d, exist_ok=True)
copied = []
for name in sorted(os.listdir(SRC)):
    s, d = os.path.join(SRC, name), os.path.join(dst_root, name)
    if os.path.exists(d):
        continue
    (shutil.copytree if os.path.isdir(s) else shutil.copy2)(s, d)
    copied.append(name)
marker = os.path.join(DATA, ".seeded")
if copied or not os.path.exists(marker):
    with open(marker, "a") as f:
        f.write(f"{datetime.datetime.now().isoformat()} copied={','.join(copied) or '-'}\n")
print(f"seed_data: data dir {DATA}; copied {copied or 'nothing (already seeded)'}")
