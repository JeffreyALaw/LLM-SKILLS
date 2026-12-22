#!/usr/bin/env python3
"""Find selected patches that a newer post of the same patch subsumes.

Same patch = same submitter and same subject once [...] prefixes
(version, N/M, RFC, PATCH...) are stripped.  The newer post may be in any
state (e.g. already committed).  Read-only; prints TSV:
  old_id old_subject old_series -> new_id new_state new_subject new_series
"""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, riscv_patches, series_name

ap = argparse.ArgumentParser()
ap.add_argument("--config")
a = ap.parse_args()
cfg = load_config(a.config)


def norm(s):
    s = re.sub(r"^(\s*\[[^\]]*\])+\s*", "", s)
    s = re.sub(r"^(v\d+\s*)", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip().rstrip(".").lower()


everything = riscv_patches(cfg, {})          # all states, age window applies
groups = {}
for p in everything:
    groups.setdefault((p["submitter"]["id"], norm(p["name"])), []).append(p)

act = set(cfg["action_states"])
n = 0
for g in groups.values():
    if len(g) < 2:
        continue
    g.sort(key=lambda p: (p["date"], p["id"]))
    newest = g[-1]
    for p in g[:-1]:
        if p["state"] in act and not p["archived"]:
            print(p["id"], p["name"], series_name(p), "->", newest["id"],
                  newest["state"], newest["name"], series_name(newest), sep="\t")
            n += 1
print(f"{n} superseded candidates", file=sys.stderr)
