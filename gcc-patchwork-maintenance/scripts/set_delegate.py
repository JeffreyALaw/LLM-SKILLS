#!/usr/bin/env python3
"""Set the Patchwork delegate (by username) of the given patch ids."""
import argparse, os, sys, urllib.error, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, request

ap = argparse.ArgumentParser()
ap.add_argument("--config")
ap.add_argument("username")
ap.add_argument("ids", nargs="+", type=int)
a = ap.parse_args()
cfg = load_config(a.config)
users, _ = request(cfg, f"{cfg['patchwork_url']}/api/users/?"
                   + urllib.parse.urlencode({"q": a.username}), auth=True)
uid = [u["id"] for u in users if u["username"] == a.username]
if not uid:
    sys.exit(f"no patchwork user {a.username}")
rc = 0
for i in a.ids:
    try:
        p, _ = request(cfg, f"{cfg['patchwork_url']}/api/patches/{i}/", "PATCH",
                       {"delegate": uid[0]}, auth=True)
        print(i, (p.get("delegate") or {}).get("username"), p["name"], sep="\t")
    except urllib.error.HTTPError as e:
        print(i, "ERROR", e.code, e.read().decode()[:200], sep="\t")
        rc = 1
sys.exit(rc)
