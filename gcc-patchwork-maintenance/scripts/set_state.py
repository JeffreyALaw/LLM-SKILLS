#!/usr/bin/env python3
"""Set the Patchwork state of the given patch ids (needs token_file)."""
import argparse, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, request

ap = argparse.ArgumentParser()
ap.add_argument("--config")
ap.add_argument("state", help="state slug, e.g. committed, superseded")
ap.add_argument("--archive", action="store_true", help="also archive the patch")
ap.add_argument("ids", nargs="+", type=int)
a = ap.parse_args()
cfg = load_config(a.config)
rc = 0
for i in a.ids:
    url = f"{cfg['patchwork_url']}/api/patches/{i}/"
    try:
        data = {"state": a.state}
        if a.archive:
            data["archived"] = True
        p, _ = request(cfg, url, "PATCH", data, auth=True)
        print(i, p["state"], "archived" if p["archived"] else "-", p["name"], sep="\t")
    except urllib.error.HTTPError as e:
        print(i, "ERROR", e.code, e.read().decode()[:200], sep="\t")
        rc = 1
sys.exit(rc)
