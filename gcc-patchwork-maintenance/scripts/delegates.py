#!/usr/bin/env python3
"""Propose delegates for selected patches that have none.

Buckets come from config delegate_buckets, in order; the first that matches
wins.  A bucket matches when its `subject` regex matches the subject, or its
`files` regex matches any (files_match "any") or every (files_match "all";
ChangeLogs and docs ignored) changed file.  A bucket with neither regex
matches everything (the default).  Regexes are case-insensitive.
Patches that already have a delegate are skipped.  Read-only; prints TSV:
  id bucket delegate reason subject series
"""
import argparse, os, re, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, riscv_patches, series_name, request

ap = argparse.ArgumentParser()
ap.add_argument("--config")
a = ap.parse_args()
cfg = load_config(a.config)
if not cfg.get("delegate_buckets"):
    sys.exit("config: missing delegate_buckets")
BUCKETS = [{**b, "subject": re.compile(b["subject"], re.I) if b.get("subject") else None,
            "files": re.compile(b["files"], re.I) if b.get("files") else None}
           for b in cfg["delegate_buckets"]]
IGNORE = re.compile(r"ChangeLog|\.texi$|^gcc/doc/")

ps = [p for p in riscv_patches(cfg, {"archived": "false",
                                     "state": cfg["action_states"]})
      if not p.get("delegate")]


def match(b, name, files):
    if not b["subject"] and not b["files"]:
        return "default"
    if b["subject"] and b["subject"].search(name):
        return "subject"
    if b["files"]:
        if b.get("files_match") == "all":
            rel = [f for f in files if not IGNORE.search(f)]
            if rel and all(b["files"].search(f) for f in rel):
                return "all files match"
        else:
            hit = [f for f in files if b["files"].search(f)]
            if hit:
                return "files: " + ", ".join(hit)
    return None


def classify(p):
    full, _ = request(cfg, p["url"])
    diff = full.get("diff") or ""
    files = sorted(set(re.findall(r"^\+\+\+ (?:b/)?(\S+)", diff, re.M)) - {"/dev/null"})
    for b in BUCKETS:
        why = match(b, p["name"], files)
        if why:
            return (p["id"], b["name"], b["delegate"], why, p["name"], series_name(p))
    return (p["id"], "none", "-", "no bucket matched", p["name"], series_name(p))


with ThreadPoolExecutor(8) as ex:
    rows = list(ex.map(classify, ps))
for r in sorted(rows, key=lambda r: (r[1], r[5], r[4])):
    print(*r, sep="\t")
print(f"{len(rows)} patches without delegate", file=sys.stderr)
