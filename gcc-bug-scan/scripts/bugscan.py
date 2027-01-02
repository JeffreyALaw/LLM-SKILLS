#!/usr/bin/env python3
"""Collect GCC Bugzilla activity since the last run, for the gcc-bug-scan skill.

Prints JSON describing every gcc bug changed since the last run that mentions
the main target or one of the other targets, or references a commit by the
configured author.  The model then judges the candidates and formats the
summary list.  Settings come from config.json in the skill directory.

The last-run timestamp is NOT advanced here; pass --commit-state <iso-time>
after the report has been produced.
"""
import argparse, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "gcc-common"))
import config

PATH_KEYS = ("gcc_repo", "exclude_file", "state_file")


def load_config(path):
    """Read config.json into the module settings below."""
    global CFG, BZ, BZ_LOGIN, TAG, REPO, UNDESCR, STATE, EXCLUDE_FILE, CLOSED_STATUSES
    global AUTHOR_RE, AUTHOR_EMAILS, MAIN_RE, OTHER_TARGETS
    c = config.load(path, required=("bugzilla_login", "author_emails", "main_target"), extra_defaults={
        "tag": "weekly", "gcc_repo": "~/src/gcc", "other_targets": {}, "author_name": None,
        "closed_statuses": ["RESOLVED", "VERIFIED", "CLOSED"], "first_run_days": 7,
        "exclude_file": "~/.config/gcc-bug-scan/exclude",
        "state_file": "~/.local/state/gcc-bug-scan/last-run"})
    for k in PATH_KEYS:
        c[k] = os.path.expanduser(c[k])
    CFG = c
    BZ, BZ_LOGIN, TAG = c["bugzilla_url"], c["bugzilla_login"], c["tag"]
    REPO, STATE, EXCLUDE_FILE = c["gcc_repo"], c["state_file"], c["exclude_file"]
    UNDESCR = os.path.join(REPO, "contrib", "git-undescr.sh")
    CLOSED_STATUSES = set(c["closed_statuses"])
    try:
        AUTHOR_RE = re.compile(c["author_name"], re.I) if c["author_name"] else None
        MAIN_RE = re.compile(c["main_target"]["pattern"], re.I)
        OTHER_TARGETS = {t: re.compile(rx, re.I) for t, rx in c["other_targets"].items()}
    except re.error as e:
        sys.exit(f"{path}: bad pattern {e.pattern!r}: {e}")
    AUTHOR_EMAILS = {e.lower() for e in c["author_emails"]}


def load_excludes():
    """Bug ids to ignore entirely: one per line, '#' starts a comment."""
    ids = set()
    if os.path.exists(EXCLUDE_FILE):
        for line in open(EXCLUDE_FILE):
            tok = line.split("#", 1)[0].strip()
            if tok.isdigit():
                ids.add(int(tok))
    return ids


def by_author(c):
    return bool(AUTHOR_RE and AUTHOR_RE.search(c["author"])) or c["email"].lower() in AUTHOR_EMAILS


REV_RE = re.compile(r"\br(\d+)-(\d+)(?:-g([0-9a-f]{7,40}))?\b")
SHA_RE = re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{8,40}\b")


def api_key():
    k = os.environ.get("GCC_BUGZILLA_API_KEY") or config.api_key(CFG)
    if not k:
        sys.exit(f"No API key: put it in {CFG['api_key_file']} (chmod 600) or $GCC_BUGZILLA_API_KEY")
    return k


def get(path, params, key):
    # Bugzilla ignores the X-BUGZILLA-API-KEY header here (only Anubis honors it), so also pass api_key.
    url = f"{BZ}/rest/{path}?{urllib.parse.urlencode(dict(params, api_key=key), doseq=True)}"
    req = urllib.request.Request(url, headers={"X-BUGZILLA-API-KEY": key, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
            if body.lstrip().startswith(b"<"):
                sys.exit("Bugzilla returned HTML (Anubis challenge?) instead of JSON; stopping.")
            return json.loads(body)
        except urllib.error.URLError:
            if attempt == 2:
                raise
            time.sleep(5)


def put(path, payload, key):
    payload = dict(payload, api_key=key)  # see get(): the header alone doesn't authenticate
    req = urllib.request.Request(f"{BZ}/rest/{path}", data=json.dumps(payload).encode(), method="PUT",
                                 headers={"X-BUGZILLA-API-KEY": key, "Accept": "application/json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"Update {path} failed: HTTP {e.code}: {e.read()[:300].decode(errors='replace')}")
    if body.lstrip().startswith(b"<"):
        sys.exit("Bugzilla returned HTML (Anubis challenge?) instead of JSON; stopping.")
    return json.loads(body)


def add_tag(bid, key):
    """Bugzilla 5.0 has no REST route for personal tags; use JSON-RPC Bug.update_tags."""
    payload = {"method": "Bug.update_tags", "id": 1,
               "params": [{"api_key": key, "ids": [bid], "tags": {"add": [TAG]}}]}
    req = urllib.request.Request(f"{BZ}/jsonrpc.cgi", data=json.dumps(payload).encode(), method="POST",
                                 headers={"X-BUGZILLA-API-KEY": key, "Accept": "application/json",
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    if body.lstrip().startswith(b"<"):
        sys.exit("Bugzilla returned HTML (Anubis challenge?) instead of JSON; stopping.")
    res = json.loads(body)
    if res.get("error"):
        sys.exit(f"Tagging PR {bid} failed: {res['error']}")


def apply_updates(cc_ids, tag_ids, key):
    """Add BZ_LOGIN to CC on cc_ids and the personal TAG on tag_ids, skipping no-ops."""
    excl = load_excludes()
    for bid in sorted((set(cc_ids) | set(tag_ids)) & excl):
        print(f"PR {bid}: excluded, not updated", flush=True)
    cc_ids = [i for i in cc_ids if i not in excl]
    tag_ids = [i for i in tag_ids if i not in excl]
    ids = sorted(set(cc_ids) | set(tag_ids))
    if not ids:
        print("nothing to update")
        return
    cur = {b["id"]: b for b in get("bug", {"id": ",".join(map(str, ids)), "include_fields": "id,cc,tags,creator"}, key)["bugs"]}
    for bid in ids:
        b = cur.get(bid, {})
        done = []
        if bid in cc_ids:
            if b.get("creator") == BZ_LOGIN:
                done.append("reporter, no CC needed")
            elif BZ_LOGIN in b.get("cc", []):
                done.append("already CC'd")
            else:
                put(f"bug/{bid}", {"ids": [bid], "cc": {"add": [BZ_LOGIN]}}, key)
                done.append("added to CC")
        if bid in tag_ids:
            if TAG in b.get("tags", []):
                done.append(f"already tagged {TAG}")
            else:
                add_tag(bid, key)
                done.append(f"tagged {TAG}")
        print(f"PR {bid}: " + ", ".join(done), flush=True)


def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True)


def resolve_rev(rev):
    """Resolve one rNN-NNNN id to a hash with GCC's contrib/git-undescr.sh."""
    r = subprocess.run(["sh", UNDESCR, rev], cwd=REPO, capture_output=True, text=True)
    h = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else ""
    return h if re.fullmatch(r"[0-9a-f]{40}", h) else None


def commit_info(ref):
    r = git("log", "-1", "--format=%H%x09%an%x09%ae%x09%s", f"{ref}^{{commit}}", "--")
    if r.returncode or not r.stdout.strip():
        return None
    h, an, ae, s = r.stdout.strip().split("\t", 3)
    return {"hash": h, "author": an, "email": ae, "subject": s}


def find_commits(text, width=200):
    """Commits cited in text, each with the text around every citation (the model
    judges from it whether the commit is blamed or merely the version tested)."""
    found = {}

    def add(ref, m):
        ci = commit_info(ref) if ref else None
        if ci:
            c = found.setdefault(ci["hash"], dict(ci, cited_as=m.group(0), contexts=[]))
            ctx = " ".join(text[max(0, m.start() - width):m.end() + width].split())
            if ctx not in c["contexts"]:
                c["contexts"].append(ctx)

    for m in REV_RE.finditer(text):
        add(m.group(3) or resolve_rev(m.group(0)), m)
    for m in SHA_RE.finditer(text):
        add(m.group(0), m)
    return list(found.values())


def snippets(text, rx, width=120, limit=4):
    out = []
    for m in rx.finditer(text):
        a, b = max(0, m.start() - width), min(len(text), m.end() + width)
        out.append(" ".join(text[a:b].split()))
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="ISO time to scan from (default: last run, else first_run_days ago)")
    ap.add_argument("--commit-state", metavar="ISO", help="record ISO as the last-run time and exit")
    ap.add_argument("--cc", type=int, nargs="*", default=[], help="bug ids to add bugzilla_login to CC on")
    ap.add_argument("--tag", type=int, nargs="*", default=[], help="bug ids to add the personal tag to")
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"), help="default: %(default)s")
    a = ap.parse_args()
    load_config(a.config)

    if a.cc or a.tag:
        apply_updates(a.cc, a.tag, api_key())
        return

    if a.commit_state:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        open(STATE, "w").write(a.commit_state + "\n")
        print(f"last-run set to {a.commit_state}")
        return

    key = api_key()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    since = a.since or (open(STATE).read().strip() if os.path.exists(STATE)
                        else (datetime.now(timezone.utc) - timedelta(days=CFG["first_run_days"])).strftime("%Y-%m-%dT%H:%M:%SZ"))

    bugs = get("bug", {"product": "gcc", "last_change_time": since,
                       "include_fields": "id,summary,status,resolution,component,cf_gcctarget,creation_time,last_change_time"},
               key)["bugs"]
    excl = load_excludes()
    skipped = [b["id"] for b in bugs if b["id"] in excl]
    bugs = [b for b in bugs if b["id"] not in excl]
    closed = [b["id"] for b in bugs if b["status"] in CLOSED_STATUSES]
    bugs = [b for b in bugs if b["status"] not in CLOSED_STATUSES]

    print(f"{len(bugs)} open bugs changed since {since}" + (f" ({len(skipped)} excluded)" if skipped else "")
          + (f" ({len(closed)} closed, skipped)" if closed else ""),
          file=sys.stderr, flush=True)
    results = []
    for i, b in enumerate(bugs, 1):
        bid = b["id"]
        print(f"[{i}/{len(bugs)}] PR {bid}  (matches so far: {len(results)})", file=sys.stderr, flush=True)
        is_new = b["creation_time"] >= since
        comments = get(f"bug/{bid}/comment", {"new_since": since}, key)["bugs"][str(bid)]["comments"]
        hist = get(f"bug/{bid}/history", {"new_since": since}, key)["bugs"][0]["history"]
        summary_changes = [c for h in hist for c in h["changes"] if c["field_name"] == "short_desc"]
        if not comments and not summary_changes and not is_new:
            continue  # only field changes (CC, status, ...) we don't care about
        text = "\n".join([b["summary"], b.get("cf_gcctarget") or ""] +
                         [c["text"] for c in comments] +
                         [c["removed"] + " " + c["added"] for c in summary_changes])
        main_hits = snippets(text, MAIN_RE)
        own = [c for c in find_commits(text) if by_author(c)]
        others = {t: s for t, rx in OTHER_TARGETS.items() if (s := snippets(text, rx, limit=2))}
        if not main_hits and not own and not others:
            continue
        results.append({
            "id": bid, "url": f"{BZ}/show_bug.cgi?id={bid}", "summary": b["summary"],
            "status": b["status"] + (f"/{b['resolution']}" if b["resolution"] else ""),
            "component": b["component"], "target": b.get("cf_gcctarget"), "new_bug": is_new,
            "summary_changes": [{"from": c["removed"], "to": c["added"]} for c in summary_changes],
            "main_target_snippets": main_hits, "author_commits": own, "other_target_snippets": others,
        })
        time.sleep(0.2)

    json.dump({"since": since, "now": now, "bugs_changed": len(bugs), "matches": results}, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
