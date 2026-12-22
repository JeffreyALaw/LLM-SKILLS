#!/usr/bin/env python3
"""Print the review discussion of selected patches for Claude to judge.

For each selected patch not already accepted, prints the replies to the
patch and to its series cover letter, oldest first: author, date, and the
unquoted lines up to the signature.  No judgment here.

By default only patches with a reply not yet judged are printed (all their
replies, new ones marked [new]).  After judging, record them with
--seen <id>...; --all ignores what was judged before.
Judged reply Message-IDs: ~/.cache/gcc-patchwork-maintenance/replies.json.

Usage: replies.py [--config FILE] [--all] [id...]
       replies.py [--config FILE] --seen <id>...
"""
import argparse, json, os, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, riscv_patches, series_name, request, discussion, own_lines

CACHE = os.path.expanduser("~/.cache/gcc-patchwork-maintenance/replies.json")
MAX_LINES = 60   # per reply


def load():
    try:
        return json.load(open(CACHE))
    except (OSError, ValueError):
        return {}


def save(c):
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE + ".tmp", "w") as f:
        json.dump(c, f)
    os.replace(CACHE + ".tmp", CACHE)


ap = argparse.ArgumentParser()
ap.add_argument("--config")
ap.add_argument("--all", action="store_true", help="print every patch with replies, judged or not")
ap.add_argument("--seen", action="store_true", help="record the given patches' current replies as judged")
ap.add_argument("ids", nargs="*", type=int, help="limit to these patch ids")
a = ap.parse_args()
cfg = load_config(a.config)
cache = load()

if a.seen:
    if not a.ids:
        sys.exit("--seen needs patch ids")
    for i in a.ids:
        p, _ = request(cfg, f"{cfg['patchwork_url']}/api/patches/{i}/")
        cache[str(i)] = sorted({c["msgid"] for c in discussion(cfg, p)})
    save(cache)
    print(f"{len(a.ids)} patches recorded as judged", file=sys.stderr)
    sys.exit()

states = [s for s in cfg["action_states"] if s != "accepted"]
ps = riscv_patches(cfg, {"archived": "false", "state": states})
if a.ids:
    ps = [p for p in ps if p["id"] in set(a.ids)]

with ThreadPoolExecutor(8) as ex:
    threads = list(ex.map(lambda p: (p, discussion(cfg, p)), ps))

shown = 0
for p, cs in threads:
    seen = set(cache.get(str(p["id"]), []))
    if not cs or (not a.all and all(c["msgid"] in seen for c in cs)):
        continue
    shown += 1
    print(f"=== {p['id']} | {p['state']} | {p['name']} | series: {series_name(p)} | "
          f"submitter: {p['submitter']['name']}")
    for c in cs:
        who = c["submitter"]["name"] or c["submitter"]["email"]
        tag = " (submitter)" if c["submitter"]["id"] == p["submitter"]["id"] else ""
        new = "" if c["msgid"] in seen else " [new]"
        lines = own_lines(c)
        print(f"--- {who}{tag} {c['date'][:16]}{new}")
        print("\n".join(lines[:MAX_LINES]) + ("\n[...]" if len(lines) > MAX_LINES else ""))
print(f"{shown} patches with replies to judge of {len(ps)} checked", file=sys.stderr)
