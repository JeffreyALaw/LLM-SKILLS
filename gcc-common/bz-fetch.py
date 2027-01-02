#!/usr/bin/env python3
"""Fetch GCC Bugzilla PRs or run a Bugzilla query.

Usage:
  bz-fetch.py <pr>...                   compact fields, comment 0 (ALL=1 for all), attachments
  bz-fetch.py --query [--status S ...] [--since ISO] [--after-id N] [--limit N] [--order O] [--ids-only]
  bz-fetch.py --config FILE ...

Env vars (backwards-compatible with dead-bugs/scripts/fetch.sh):
  ALL=1    show all comments (commit-bot, quoted lines, long backtraces trimmed)
  REST=1   show only comments 1 and up, no fields (after a plain fetch)
  C0=1     show only comment 0 (default)
  CACHE=1  use cached JSON in CACHE_DIR (~/.cache/gcc-common/bz by default)
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import config  # noqa: E402

FIELDS = (
    "id,summary,status,resolution,priority,severity,target_milestone,component,"
    "assigned_to,keywords,cf_gcctarget,cf_known_to_fail,cf_known_to_work,"
    "see_also,depends_on,blocks,creation_time,last_change_time"
)


def make_client(cfg_path=None):
    if cfg_path and os.path.exists(cfg_path):
        c = config.load(cfg_path)
        bz_url = c["bugzilla_url"]
        key = config.api_key(c)
    else:
        bz_url = os.environ.get("GCC_BUGZILLA_URL", "https://gcc.gnu.org/bugzilla").rstrip("/")
        kp = os.path.expanduser("~/.config/gcc-bugzilla-apikey")
        key = open(kp).read().strip() if os.path.exists(kp) else None

    def get(path, params=None):
        q = list(params or [])
        headers = {"User-Agent": "gcc-common"}
        if key:
            headers["X-BUGZILLA-API-KEY"] = key
            q.append(("api_key", key))
        qs = ("?" + urllib.parse.urlencode(q)) if q else ""
        url = f"{bz_url}/rest/{path}{qs}"
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=60) as f:
                    return json.loads(f.read())
            except Exception as e:  # noqa: BLE001
                if attempt == 3:
                    raise
                print(f"retry {path}: {e}", file=sys.stderr)
                time.sleep(10 * 2 ** attempt)

    return get


def trim(t, strip_quotes=False):
    if "branch has been updated by" in t[:200]:
        t = re.split(
            r"(?m)^\s*(?:(?:for\s+)?\S*ChangeLog:?\s*$|\d{4}-\d\d-\d\d\s+\S.*<.+@.+>|Diff:\s*$)",
            t,
        )[0]
        t = re.sub(r"(?m)^(https://gcc\.gnu\.org/g:|Author:|Date:).*\n", "", t)
    lines = t.splitlines()
    out = []
    bt_run = 0
    for l in lines:
        if strip_quotes and (l.startswith(">") or re.match(r"^\(In reply to .* from comment #\d+\)$", l)):
            continue
        if re.match(r"^\s*(?:inlined from|required from|from /)", l):
            bt_run += 1
            if bt_run <= 4:
                out.append(l)
            continue
        if bt_run > 4:
            out.append(f"    [... {bt_run - 4} inline/template frames omitted ...]")
        bt_run = 0
        out.append(l)
    if bt_run > 4:
        out.append(f"    [... {bt_run - 4} inline/template frames omitted ...]")
    t = "\n".join(out)
    return re.sub(r"\n\s*\n(\s*\n)+", "\n\n", t).strip()


def load_pr(get, pr, use_cache=False, cache_dir=None):
    cache_dir = cache_dir or os.path.expanduser(os.environ.get("BZ_CACHE_DIR", "~/.cache/gcc-common/bz"))
    os.makedirs(cache_dir, exist_ok=True)
    cp = os.path.join(cache_dir, f"{pr}.json")
    if use_cache and os.path.exists(cp):
        with open(cp) as f:
            return json.load(f)
    b = get(f"bug/{pr}", [("include_fields", FIELDS)])["bugs"][0]
    atts = list(get(f"bug/{pr}/attachment", [("exclude_fields", "data")])["bugs"].values())[0]
    comments = list(get(f"bug/{pr}/comment")["bugs"].values())[0]["comments"]
    data = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "bug": b,
        "attachments": atts,
        "comments": comments,
    }
    tmp = cp + f".{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, cp)
    return data


def show_comment(c, strip_quotes):
    att = f" [att {c['attachment_id']}]" if c.get("attachment_id") else ""
    print(f"\n# {c['count']} {c['creator'].split('@')[0]} {c['time'][:10]}{att}")
    txt = trim(c["text"], strip_quotes=strip_quotes)
    if len(txt) > 2500:
        print(txt[:2500] + f"\n[... truncated {len(txt) - 2500} chars ...]")
    else:
        print(txt)


def show_pr(get, pr, show_all=False, use_cache=False, rest=False):
    data = load_pr(get, pr, use_cache=use_cache)
    b, atts, comments = data["bug"], data["attachments"], data["comments"]
    if rest:
        print(f"=== PR {pr} comments 1-{len(comments) - 1} ===" if len(comments) > 1 else f"=== PR {pr}: comment 0 only ===")
        for c in comments[1:]:
            show_comment(c, True)
        return
    tgt = b.get("cf_gcctarget") or "-"
    kw = ",".join(b.get("keywords") or []) or "-"
    ktf = b.get("cf_known_to_fail") or "-"
    ktw = b.get("cf_known_to_work") or "-"
    res = f"/{b['resolution']}" if b.get("resolution") else ""
    print(f"=== PR {pr} [{b['status']}{res}|{b['component']}|{tgt}] kw={kw} ktf={ktf} ktw={ktw} created={b['creation_time'][:10]} ===")
    print(f"SUMMARY: {b['summary']}")
    extras = []
    for k in ("see_also", "depends_on", "blocks"):
        v = b.get(k)
        if v:
            extras.append(f"{k}={','.join(map(str, v))}")
    if extras:
        print("LINKS: " + " ".join(extras))
    for a in atts:
        obs = " obsolete" if a.get("is_obsolete") else ""
        print(f"ATT {a['id']} {a['file_name']} {a['content_type']} {a['size']}{obs}")

    shown = comments if show_all else comments[:1]
    for c in shown:
        show_comment(c, show_all and c["count"] > 0)
    if not show_all and len(comments) > 1:
        print(f"\n(+{len(comments) - 1} more comments: REST=1 or --rest; everything: ALL=1 or --all)")


def run_query(get, args):
    q = [("product", "gcc")]
    statuses = args.status or ["UNCONFIRMED"]
    for s in statuses:
        q.append(("bug_status", s))
    if args.since:
        q.append(("creation_time", args.since))
    if args.component:
        for comp in args.component:
            q.append(("component", comp))
    if args.keyword:
        q.append(("keywords", " ".join(args.keyword)))
        q.append(("keywords_type", "anywords"))
    q += [
        ("include_fields", "id,summary,status,component,creation_time,last_change_time"),
        ("order", args.order),
        ("limit", str(args.limit)),
        ("offset", str(args.offset)),
    ]
    bugs = get("bug", q)["bugs"]
    if args.after_id:
        bugs = [b for b in bugs if int(b["id"]) > args.after_id]
    if args.ids_only:
        print(" ".join(str(b["id"]) for b in bugs))
    else:
        for b in bugs:
            print(f"{b['id']}\t{b['creation_time'][:10]}\t{b['status']}\t{b['component']}\t{b['summary']}")


def main():
    ap = argparse.ArgumentParser(description="Fetch GCC Bugzilla PRs or run a query.")
    ap.add_argument("--config", help="Optional skill config.json")
    ap.add_argument("--all", action="store_true", help="Show all comments")
    ap.add_argument("--rest", action="store_true", help="Show only comments 1 and up")
    ap.add_argument("--cache", action="store_true", help="Use cached JSON")
    ap.add_argument("--query", action="store_true", help="Run a Bugzilla search instead of showing PRs")
    ap.add_argument("--status", action="append", help="Bug status filter (repeatable; default UNCONFIRMED)")
    ap.add_argument("--component", action="append", help="Component filter (repeatable)")
    ap.add_argument("--keyword", action="append", help="Keyword filter (repeatable)")
    ap.add_argument("--since", help="Only bugs created at/after ISO timestamp (e.g. 2026-12-20T00:00:00Z)")
    ap.add_argument("--after-id", type=int, help="Only bugs with id > N")
    ap.add_argument("--order", default="bug_id ASC", help="Sort order (default: %(default)s)")
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--ids-only", action="store_true", help="Print space-separated PR IDs only")
    ap.add_argument("prs", nargs="*")
    a = ap.parse_args()

    get = make_client(a.config)
    if a.query:
        run_query(get, a)
        return
    if not a.prs:
        ap.error("need <pr>... or --query")
    show_all = a.all or (bool(os.environ.get("ALL")) and not os.environ.get("C0"))
    rest = a.rest or (bool(os.environ.get("REST")) and not show_all and not os.environ.get("C0"))
    use_cache = a.cache or bool(os.environ.get("CACHE"))
    for pr in a.prs:
        show_pr(get, pr, show_all=show_all, use_cache=use_cache, rest=rest)


if __name__ == "__main__":
    main()
