#!/usr/bin/env python3
"""Fetch the open P3 regressions for GCC <release> and write one compact
digest per PR, for the model to read.

Usage: fetch.py [--config FILE] [--limit N]

Writes ~/.local/share/gcc-p3-prioritize/run/list.json (query result) and
run/<pr>.txt (fields + trimmed comments), and prints the PR ids, newest
first, that are not yet in run/sent.txt.  Existing digests are refetched only
if the PR changed since (last_change_time).
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMMON = os.path.join(os.path.dirname(ROOT), "gcc-common")
sys.path.insert(0, COMMON)
import config  # noqa: E402

CONFIG = os.path.join(ROOT, "config.json")

RUN = os.path.expanduser("~/.local/share/gcc-p3-prioritize/run")
FIELDS = ("id,summary,component,target_milestone,severity,priority,status,keywords,"
          "cf_known_to_fail,cf_known_to_work,creation_time,last_change_time,"
          "target,host,build,dupe_of")
FIRST, OTHER, MAXC = 3000, 700, 25


def get(c, path):
    h = {"User-Agent": "gcc-p3-prioritize"}
    k = config.api_key(c)
    if k:
        h["X-BUGZILLA-API-KEY"] = k
    for attempt in range(4):
        try:
            req = urllib.request.Request(f"{c['bugzilla_url']}/rest/{path}", headers=h)
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            if attempt == 3:
                raise
            print(f"retry {path}: {e}", file=sys.stderr)
            time.sleep(10 * 2 ** attempt)


def trim(text, n):
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    return text if len(text) <= n else text[:n] + " [...]"


def digest(c, b):
    cs = get(c, f"bug/{b['id']}/comment")["bugs"][str(b["id"])]["comments"]
    out = [f"PR {b['id']}: {b['summary']}",
           f"status={b['status']} component={b['component']} milestone={b['target_milestone']} "
           f"severity={b['severity']} filed={b['creation_time'][:10]}",
           f"keywords={','.join(b['keywords'])}",
           f"known_to_work={b['cf_known_to_work']} known_to_fail={b['cf_known_to_fail']}",
           f"target={b.get('target', '')} host={b.get('host', '')}"]
    dups = [x["text"] for x in cs if "marked as a duplicate of this bug" in x["text"]]
    out.append(f"duplicates={len(dups)}")
    shown = cs if len(cs) <= MAXC else cs[:3] + cs[-(MAXC - 3):]
    if len(shown) < len(cs):
        out.append(f"({len(cs) - len(shown)} middle comments omitted)")
    for x in shown:
        n = FIRST if x["count"] == 0 else OTHER
        out.append(f"--- c#{x['count']} {x['creator'].split('@')[0]} {x['time'][:10]}\n"
                   + trim(x["text"], n))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--limit", type=int, default=1000)
    a = ap.parse_args()
    c = config.load(a.config, required=("release",))
    os.makedirs(RUN, exist_ok=True)
    q = [("priority", "P3")] + [("bug_status", s) for s in
                                 ("UNCONFIRMED", "NEW", "ASSIGNED", "WAITING", "REOPENED")]
    q += [("short_desc", f"{c['release']} Regression]"), ("short_desc_type", "substring"),
          ("include_fields", FIELDS), ("order", "bug_id DESC"), ("limit", str(a.limit))]
    bugs = get(c, "bug?" + urllib.parse.urlencode(q))["bugs"]
    with open(os.path.join(RUN, "list.json"), "w") as f:
        json.dump(bugs, f)
    sent = set()
    if os.path.exists(os.path.join(RUN, "sent.txt")):
        sent = set(open(os.path.join(RUN, "sent.txt")).read().split())
    todo = []
    for b in bugs:
        if str(b["id"]) in sent:
            continue
        p = os.path.join(RUN, f"{b['id']}.txt")
        stamp = os.path.join(RUN, f"{b['id']}.stamp")
        if not (os.path.exists(p) and os.path.exists(stamp)
                and open(stamp).read() == b["last_change_time"]):
            with open(p, "w") as f:
                f.write(digest(c, b))
            with open(stamp, "w") as f:
                f.write(b["last_change_time"])
        todo.append(b["id"])
    print(f"{len(bugs)} PRs, {len(todo)} not yet mailed; digests in {RUN}")
    print(" ".join(map(str, todo)))


if __name__ == "__main__":
    main()
