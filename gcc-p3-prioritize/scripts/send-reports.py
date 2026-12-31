#!/usr/bin/env python3
"""Mail one report per verdict and record it in run/sent.txt.

Usage: send-reports.py [--config FILE] [--dry-run] <verdicts.jsonl>

Each line: {"pr": 123, "prio": "P2", "details": "...", "provenance": "...",
            "rationale": "..."}
For each PR not yet in sent.txt: re-fetch the bug (summary, fields,
last_change_time), skip it if its priority is no longer P3, build the
click-to-apply link, write the report and queue it with imap-append.py.
Flushes once at the end; exit 75 if anything is left in the outbox.
"""
import argparse
import importlib.util
import json
import os
import sys
import tempfile
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
from fetch import RUN, get  # noqa: E402

# Load gcc-common's module directly: the local imap-append.py is a CLI
# wrapper that runs as soon as it is loaded.
spec = importlib.util.spec_from_file_location(
    "gcc_common_imap_append",
    os.path.join(os.path.dirname(os.path.dirname(HERE)), "gcc-common", "imap-append.py"))
imap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imap)
FROM = "gcc-p3-prioritize"
STATE = os.path.expanduser(f"~/.local/share/{FROM}")
OUTBOX, SENT = os.path.join(STATE, "outbox"), os.path.join(STATE, "sent")


def body(c, b, v, link):
    url = f"{c['bugzilla_url']}/show_bug.cgi?id={b['id']}"
    return "\n".join([
        f"PR {b['id']}: {url}",
        f"Priority: {b['priority']} -> {v['prio']}",
        "Update link:",
        link,
        "",
        f"Summary: {b['summary']}",
        f"Status / Component / Target Milestone / Severity: {b['status']} / {b['component']}"
        f" / {b['target_milestone']} / {b['severity']}",
        f"Keywords: {', '.join(b['keywords']) or '-'}",
        f"Known to work / Known to fail: {b['cf_known_to_work'] or '-'} / {b['cf_known_to_fail'] or '-'}",
        "",
        f"Testcase provenance: {v['provenance']}",
        "",
        f"Details: {v['details']}",
        "",
        f"Rationale: {v['rationale']}",
        "",
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=config.DEFAULT)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("verdicts")
    a = ap.parse_args()
    c = config.load(a.config, need_mail=not a.dry_run)
    sentf = os.path.join(RUN, "sent.txt")
    sent = set(open(sentf).read().split()) if os.path.exists(sentf) else set()
    n = 0
    for line in open(a.verdicts):
        if not line.strip():
            continue
        v = json.loads(line)
        if v["prio"] not in ("P1", "P2", "P4", "P5"):
            sys.exit(f"PR {v['pr']}: bad prio {v['prio']}")
        if str(v["pr"]) in sent:
            continue
        b = get(c, f"bug/{v['pr']}?include_fields=id,summary,component,target_milestone,"
                   "severity,priority,status,keywords,cf_known_to_fail,cf_known_to_work,"
                   "last_change_time")["bugs"][0]
        if b["priority"] != "P3":
            print(f"skip {b['id']}: now {b['priority']}")
            continue
        delta = b["last_change_time"].replace("T", " ").replace("Z", " +0000")
        link = f"{c['bugzilla_url']}/process_bug.cgi?" + urllib.parse.urlencode(
            {"id": b["id"], "delta_ts": delta, "priority": v["prio"]},
            quote_via=urllib.parse.quote, safe="")
        subject = f"[gcc-p3-prioritize] PR {b['id']} -> {v['prio']}: {b['summary']}"
        text = body(c, b, v, link)
        if a.dry_run:
            print(f"Subject: {subject}\n{text}")
            continue
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as f:
            f.write(text)
        imap.queue(c, subject, f.name, FROM, OUTBOX)
        os.unlink(f.name)
        with open(sentf, "a") as f:
            f.write(f"{b['id']}\n")
        sent.add(str(b["id"]))
        n += 1
    print(f"queued {n}")
    if not a.dry_run:
        return imap.flush(c, OUTBOX, SENT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
