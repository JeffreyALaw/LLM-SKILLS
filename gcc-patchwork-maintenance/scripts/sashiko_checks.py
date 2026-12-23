#!/usr/bin/env python3
"""Add a Sashiko check (context "sashiko") to selected patches that have none.

For each selected patch (list.py's selection) with no "sashiko" check yet,
looks up its Sashiko patchset by the patch's own Message-ID (one request per
patch) and posts the verdict as a check linking the review:
  clean -> success, low/medium -> warning, high/critical -> fail.
Existing sashiko checks are never touched.  Reviews not finished yet and
patches Sashiko doesn't know get no check; a later run picks them up.
Patches submitted before config sashiko_since (Sashiko went online then)
are skipped without a lookup.

Prints TSV: id action state description subject series, action one of
post (posted, or would be without --post), has (already has a sashiko
check), pending (review not finished), unknown (not in Sashiko).

Usage: sashiko_checks.py [--post] [--config FILE] [id...]
"""
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, riscv_patches, series_name, request

API = "https://gcc.sashiko.dev/api/patchset"
VIEW = "https://gcc.sashiko.dev/#/patchset/"
SPACING = 2              # seconds between Sashiko requests; it rate-limits hard
SEVERITIES = ("critical", "high", "medium", "low")
STATE = {"clean": "success", "low": "warning", "medium": "warning",
         "high": "fail", "critical": "fail"}
CONTEXT = "sashiko"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "gcc-patchwork-maintenance"})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code != 429:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 5 * 2 ** attempt
            print(f"Sashiko HTTP 429, waiting {wait}s", file=sys.stderr, flush=True)
            time.sleep(wait)
    raise RuntimeError("Sashiko kept rate-limiting; try later")


def summary(status, counts, root):
    """(verdict, description, root msgid) from a Sashiko status and findings counts."""
    if status != "Reviewed":
        return "pending", f"Sashiko review {status.lower()}", root
    found = [f"{counts.get('findings_' + s, 0)} {s}" for s in SEVERITIES if counts.get("findings_" + s)]
    v = next((s for s in SEVERITIES if counts.get("findings_" + s)), "clean")
    return v, ("findings: " + ", ".join(found)) if found else "no findings", root


def lookup(mid):
    """(verdict, description, root msgid), or None if Sashiko doesn't know mid."""
    time.sleep(SPACING)
    ps = get(API + "?" + urllib.parse.urlencode({"id": mid}))
    v = None
    if ps:
        counts = {"findings_" + s: 0 for s in SEVERITIES}
        for r in ps.get("reviews") or []:
            for f in (json.loads(r["output"]).get("findings") or []) if r.get("output") else []:
                sev = str(f.get("severity", "")).lower()
                counts["findings_" + (sev if sev in SEVERITIES else "critical")] += 1
        v = summary(ps["status"], counts, ps["message_id"])
    return v


def bare(msgid):
    return msgid.strip().strip("<>")


ap = argparse.ArgumentParser()
ap.add_argument("--config")
ap.add_argument("--post", action="store_true", help="post the checks (default: report only)")
ap.add_argument("ids", nargs="*", type=int, help="limit to these patch ids")
a = ap.parse_args()
cfg = load_config(a.config)
ps = riscv_patches(cfg, {"archived": "false", "state": cfg["action_states"]})
if a.ids:
    ps = [p for p in ps if p["id"] in set(a.ids)]
since = cfg.get("sashiko_since")
if not since:
    sys.exit("config: missing sashiko_since")
ps = [p for p in ps if p["date"][:10] >= since]
if not ps:
    sys.exit("no patches selected")

counts = {}
for p in ps:
    checks, _ = request(cfg, p["checks"])
    if any(c.get("context") == CONTEXT for c in checks):
        action, state, desc = "has", "", ""
    else:
        v = lookup(bare(p["msgid"]))
        action, state, desc = "unknown", "", ""
        if v and v[0] == "pending":
            action, desc = "pending", v[1]
        elif v:
            verdict, desc, root = v
            action, state = "post", STATE[verdict]
            if a.post:
                request(cfg, p["checks"], method="POST", auth=True, data={
                    "state": state, "context": CONTEXT, "description": desc,
                    "target_url": VIEW + urllib.parse.quote(root, safe="@.+-_=")})
    counts[action] = counts.get(action, 0) + 1
    print(p["id"], action, state, desc, p["name"], series_name(p), sep="\t", flush=True)
print(", ".join(f"{n} {k}" for k, n in sorted(counts.items())) + (" (posted)" if a.post else " (dry run)"),
      file=sys.stderr)
