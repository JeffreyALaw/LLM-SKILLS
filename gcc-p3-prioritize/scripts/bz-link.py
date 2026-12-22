#!/usr/bin/env python3
"""Print a click-to-apply Bugzilla link that sets one PR's priority.

Usage: bz-link.py [--config FILE] <pr> <P1|P2|P4|P5>

Re-fetches last_change_time right before building the link, so its
delta_ts catches mid-air collisions.  The link is a tokenless
process_bug.cgi GET: Bugzilla shows its "Suspicious Action" page and
changes nothing until the user presses "Yes, Confirm Changes".
Bugzilla URL and API key file come from config.json in the skill directory.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Build a priority update link.")
    ap.add_argument("--config", default=config.DEFAULT, help="default: %(default)s")
    ap.add_argument("pr", type=int)
    ap.add_argument("priority", choices=["P1", "P2", "P4", "P5"])
    a = ap.parse_args()
    c = config.load(a.config)
    headers = {"User-Agent": "gcc-p3-prioritize"}
    key = config.api_key(c)
    if key:
        headers["X-BUGZILLA-API-KEY"] = key
    req = urllib.request.Request(
        f"{c['bugzilla_url']}/rest/bug/{a.pr}?include_fields=id,last_change_time",
        headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        bug = json.load(r)["bugs"][0]
    delta_ts = bug["last_change_time"].replace("T", " ").replace("Z", " +0000")
    q = {"id": a.pr, "delta_ts": delta_ts, "priority": a.priority}
    print(f"{c['bugzilla_url']}/process_bug.cgi?"
          + urllib.parse.urlencode(q, quote_via=urllib.parse.quote, safe=""))


if __name__ == "__main__":
    main()
