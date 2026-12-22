#!/usr/bin/env python3
"""Sort patch series in the gcc folder by Sashiko result.

A reviewed series with no findings goes to gcc/sashiko-clean; one with findings
goes to gcc/sashiko-<highest severity> (critical, high, medium, low).  The whole
series (cover letter, patches, replies) moves together.  Messages Sashiko doesn't
know, or hasn't finished reviewing, stay put.

Before any of that, threads whose patches only touch areas in OUTSIDE, and
patches already committed to trunk, go to gcc/to-be-deleted.

Settings (account, folders, GCC tree, areas) come from config.json in the
skill directory; the IMAP password stays in the file it names, outside git.

Usage: sort.py [--dry-run] [--filter-only] [--config FILE] [--src FOLDER] [--prefix PREFIX]
"""
import argparse, subprocess, email, email.policy, email.utils, imaplib, json, os, re, sys, time
import urllib.error, urllib.parse, urllib.request

CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")
API = "https://gcc.sashiko.dev/api/patchset"
LIST = "https://gcc.sashiko.dev/api/patchsets"
MAX_PAGE = 20   # the list refuses (403) past 2000 entries
MSGID_RE = re.compile(r"<([^<>\s]+)>")


CACHE = os.path.expanduser("~/.cache/sashiko-sort/cache.json")
NOT_FOUND_TTL = 86400   # recheck Message-IDs Sashiko didn't know after a day


def load_cache():
    try:
        c = json.load(open(CACHE))
    except (OSError, ValueError):
        c = {}
    c.setdefault("mids", {})
    c.setdefault("series", {})
    return c


def save_cache(cache, series=None):
    if series:
        for sid, v in series.items():
            if v["verdict"] in FINAL:
                cache["series"][str(sid)] = v
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    tmp = CACHE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cache, f)
    os.replace(tmp, CACHE)


def patchset(msgid):
    return get(API + "?" + urllib.parse.urlencode({"id": msgid}))


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sashiko-sort"})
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
            print(f"HTTP {e.code}, waiting {wait}s", file=sys.stderr, flush=True)
            time.sleep(wait)
    raise RuntimeError("Sashiko kept rate-limiting; try later")


def list_since(oldest):
    """Patchset summaries (with findings counts) from newest back to `oldest` (epoch)."""
    out, page = {}, 1
    while True:
        d = get(f"{LIST}?per_page=100&page={page}")
        for it in d["items"]:
            out[it["id"]] = it
        if not d["items"] or d["items"][-1]["date"] < oldest - 86400:
            return out
        if page == MAX_PAGE:  # deeper pages are 403; older series fall back to per-message lookups
            return out
        page += 1
        time.sleep(2)


SEVERITIES = ("critical", "high", "medium", "low")   # highest first
FINAL = ("clean",) + SEVERITIES


def verdict(it):
    """'clean', the highest finding severity, or 'pending:<status>'."""
    if it["status"] != "Reviewed":   # unfinished: a later patch could still raise the severity
        return f"pending:{it['status']}"
    for sev in SEVERITIES:
        if it.get(f"findings_{sev}"):
            return sev
    return "clean"


def counts(ps):
    """findings_<severity> counts from a full /api/patchset response."""
    c = {f"findings_{sev}": 0 for sev in SEVERITIES}
    for r in ps["reviews"]:
        for f in (json.loads(r["output"]).get("findings") or []) if r.get("output") else []:
            sev = str(f.get("severity", "")).lower()
            c[f"findings_{sev if sev in SEVERITIES else 'critical'}"] += 1  # unknown severity: keep it visible
    return c


TAG_RE = re.compile(r"^\s*(patch\s+ping\s*:?\s*|(re|fwd?|ping(\^\d+)?)\s*:\s*|\[[^\]]*\]\s*)*", re.I)


def norm(subject):
    """Subject without Re:/PING/[PATCH ...]/[RISC-V] prefixes, trailing period or case."""
    return re.sub(r"\s+", " ", TAG_RE.sub("", subject)).strip().rstrip(".").lower()


def trunk_subjects():
    """normalized subject -> 'hash subject' for origin/master commits within the commit window."""
    out = subprocess.run(["git", "-C", CFG["gcc_repo"], "log", "origin/master", f"--since={CFG['commit_window']}",
                          "--format=%h %s"], capture_output=True, text=True, check=True).stdout
    commits = {}
    for line in out.splitlines():
        h, subj = line.split(" ", 1)
        commits.setdefault(norm(subj), f"{h} {subj}")
    return commits


PATCH_RE = re.compile(rb"^(diff --git |--- a/|\+\+\+ b/|Index: )", re.M)


def list_folders(M, prefix):
    typ, data = M.list('""', f'"{prefix}*"')
    names = [re.search(rb'(?:"([^"]+)"|(\S+))\s*$', l) for l in data if l]
    return [(n.group(1) or n.group(2)).decode() for n in names if n]


def folder_mids(M, folder):
    if M.select(f'"{folder}"', readonly=True)[0] != "OK":
        return []
    typ, data = M.uid("SEARCH", None, "ALL")
    uids = data[0].split()
    mids = []
    for i in range(0, len(uids), 500):
        typ, data = M.uid("FETCH", b",".join(uids[i:i + 500]), "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
        mids += [x for it in data if isinstance(it, tuple) for x in MSGID_RE.findall(it[1].decode(errors="replace"))]
    return mids


def has_patch(M, uid):
    """Whether the message body (any MIME part, attachments included) carries a diff."""
    typ, data = M.uid("FETCH", uid, "(BODY.PEEK[])")
    raw = next((it[1] for it in data if isinstance(it, tuple)), b"")
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)
    for part in msg.walk():
        body = part.get_payload(decode=True)
        if body and PATCH_RE.search(body):
            return True
    return False


# Areas outside the user's interest, from config.json.  A patch is outside if it
# touches at least one OUTSIDE file and everything else it touches is NEUTRAL.
# No outside_paths: nothing is outside, and the area filter does nothing.
CFG = {}
TRASH = OUTSIDE = None
TAGS, TAG_ALONE = set(), set()


def load_config(path):
    global TRASH, OUTSIDE, TAGS, TAG_ALONE
    try:
        c = json.load(open(path))
    except OSError as e:
        sys.exit(f"cannot read {path}: {e.strerror}")
    except ValueError as e:
        sys.exit(f"{path}: {e}")
    missing = [k for k in ("user", "imap_host", "password_file") if not c.get(k)]
    if missing:
        sys.exit(f"{path}: set {', '.join(missing)}")
    c.setdefault("imap_port", 993)
    c.setdefault("source_folder", "gcc")
    c.setdefault("sashiko_prefix", "gcc/sashiko-")
    c.setdefault("trash_folder", "gcc/to-be-deleted")
    c.setdefault("follow_folders", [])
    c.setdefault("gcc_repo", "~/src/gcc")
    c.setdefault("commit_window", "1 week ago")
    for k in ("password_file", "gcc_repo"):
        c[k] = os.path.expanduser(c[k])
    ports = "(?:" + "|".join(map(re.escape, c.get("outside_ports", []))) + ")"
    paths = [p.replace("{ports}", ports) for p in c.get("outside_paths", [])]
    CFG.update(c)
    TRASH = c["trash_folder"]
    OUTSIDE = re.compile("|".join(paths)) if paths else None
    TAGS = {t.lower() for t in c.get("outside_tags", [])}
    TAG_ALONE = {t.lower() for t in c.get("outside_tags_alone", [])}


NEUTRAL = re.compile(r"(?:.*/)?ChangeLog[^/]*$|(?:gcc/)?doc/|(?:gcc/)?testsuite/c-c\+\+-common/")

GIT_RE = re.compile(r"^diff --git (\S+) (\S+)", re.M)
UNI_RE = re.compile(r"^--- (\S+).*\n\+\+\+ (\S+)", re.M)
HUNK_RE = re.compile(r"^@@ -\d", re.M)


def touched(raw):
    """Files a message's diffs touch; [] if it has no diff, None if the files can't be told."""
    paths, hunk = set(), False
    for part in email.message_from_bytes(raw, policy=email.policy.compat32).walk():
        if part.get_content_type() == "text/html":   # duplicates the text part, with markup glued to the paths
            continue
        body = (part.get_payload(decode=True) or b"").decode(errors="replace")
        hunk = hunk or bool(HUNK_RE.search(body))
        for pair in GIT_RE.findall(body) + UNI_RE.findall(body):
            for f in pair:
                if f != "/dev/null":
                    paths.add(re.sub(r"^[ab]/|\.(?:jj|orig)$", "", f))
    return None if hunk and not paths else sorted(paths)


def outside(paths):
    if OUTSIDE is None:
        return False
    return any(OUTSIDE.match(f) for f in paths) and all(OUTSIDE.match(f) or NEUTRAL.match(f) for f in paths)


# Subject tags for the outside areas (outside_tags) are used only for replies
# whose original is gone; any one of outside_tags_alone puts a patch outside
# whatever files it touches.
TAG_NOISE = re.compile(r"v?\d+|testsuite|modules|coroutines|concepts|contracts|reflection")


def outside_tags(subject):
    """The subject's tags ('c++, v2:', 'i386/testsuite:', 'fortran/12345 -') if all are in TAGS, else [].

    The [PATCH vN n/m] part is ignored."""
    head = re.match(r"(.*?)(?::| - )", norm(subject))
    tags = [t for t in re.split(r"[,/&\s]+", head.group(1)) if t and not TAG_NOISE.fullmatch(t)] if head else []
    return tags if tags and all(t in TAGS for t in tags) else []


def outside_reply(subject):
    """A patchless mail whose tags are all in TAGS.

    Some mailers drop Re: and the threading headers, so without a Re: anything
    not marked [PATCH] counts as a reply; a lone [PATCH 0/n] cover letter doesn't."""
    prefix = TAG_RE.match(subject).group(0)
    reply = re.search(r"\bre\s*:", prefix, re.I) or not re.search(r"\[[^\]]*patch", prefix, re.I)
    return bool(reply and outside_tags(subject))


def by_tag(subject):
    """Mail tagged OpenMP or mingw (and nothing inside the user's areas).

    Outside whatever files it touches: OpenMP patches routinely reach into the C
    front end, gimplify.cc, tree.def, etc."""
    return bool(TAG_ALONE & set(outside_tags(subject)))


def needs_diff(subject):
    """A [PATCH] mail that isn't a reply or cover letter; with no diff found, don't judge it."""
    return bool(re.match(r"\s*\[[^\]]*patch", subject, re.I)) and not re.search(r"\b0+/\d+", subject)


def threads(msgs, skip):
    """uids grouped by Message-ID / In-Reply-To / References."""
    up = {}

    def root(x):
        while up.setdefault(x, x) != x:
            up[x] = up[up[x]]
            x = up[x]
        return x

    for uid, m in msgs.items():
        if uid not in skip:
            for x in m["refs"] | {m["mid"]} - {None}:
                up[root(x)] = root("uid " + uid)
    out = {}
    for uid in msgs:
        if uid not in skip:
            out.setdefault(root("uid " + uid), []).append(uid)
    return list(out.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=CONFIG, help="default: %(default)s")
    ap.add_argument("--filter-only", action="store_true",
                    help="only file outside-area and committed mail to trash_folder; no Sashiko lookups")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--src", help="source folder; default: source_folder in the config")
    ap.add_argument("--prefix",
                    help="destination is <prefix>clean or <prefix><highest severity>; "
                         "default: sashiko_prefix in the config")
    a = ap.parse_args()
    load_config(a.config)
    a.src = a.src or CFG["source_folder"]
    a.prefix = a.prefix or CFG["sashiko_prefix"]

    def connect(readonly):
        M = imaplib.IMAP4_SSL(CFG["imap_host"], CFG["imap_port"])
        pw = open(CFG["password_file"]).read().strip()
        if CFG["imap_host"] == "imap.gmail.com":
            pw = pw.replace(" ", "")   # Gmail shows app passwords in groups of four
        M.login(CFG["user"], pw)
        typ, data = M.select(f'"{a.src}"', readonly=readonly)
        if typ != "OK":
            sys.exit(f"cannot select {a.src}")
        return M, M.untagged_responses.get("UIDVALIDITY", [None])[0]

    M, uidvalidity = connect(True)

    # Start over: put everything already sorted back into the source folder,
    # so every series is re-judged against Sashiko's current verdict.  Not on
    # --dry-run (moves nothing) or --filter-only (would not sort them back).
    if not a.dry_run and not a.filter_only:
        for f in sorted(list_folders(M, a.prefix)):
            if f == a.src or M.select(f'"{f}"')[0] != "OK":
                continue
            us = M.uid("SEARCH", None, "ALL")[1][0].split()
            if us:
                typ, resp = M.uid("MOVE", b",".join(us).decode(), f'"{a.src}"')
                if typ != "OK":
                    sys.exit(f"MOVE {f} -> {a.src} failed: {resp}")
                print(f"returned {len(us)} from {f} to {a.src}")
        M.select(f'"{a.src}"', readonly=True)
        uidvalidity = M.untagged_responses.get("UIDVALIDITY", [None])[0]

    typ, data = M.uid("SEARCH", None, "ALL")
    uids = data[0].split()

    # Headers only; BODY.PEEK leaves \Seen alone.
    msgs = {}
    for i in range(0, len(uids), 200):
        chunk = b",".join(uids[i:i + 200])
        typ, data = M.uid("FETCH", chunk,
                          "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES SUBJECT DATE)])")
        for item in data:
            if not isinstance(item, tuple):
                continue
            uid = re.search(rb"UID (\d+)", item[0]).group(1).decode()
            h = email.message_from_bytes(item[1], policy=email.policy.compat32)
            ids = lambda f: MSGID_RE.findall(str(h.get(f, "")))
            mid = (ids("Message-ID") or [None])[0]
            msgs[uid] = {"mid": mid, "refs": set(ids("In-Reply-To") + ids("References")),
                         # nearest ancestor first
                         "parents": ids("In-Reply-To") + ids("References")[::-1],
                         "subject": re.sub(r"\s+", " ", str(h.get("Subject", ""))),
                         "date": email.utils.parsedate_to_datetime(h["Date"]).timestamp() if h["Date"] else None}

    # Replies without a patch whose original sits in a follow folder, a sashiko
    # folder or TRASH follow the original; they need no Sashiko lookup.
    home = {}   # Message-ID -> folder holding it
    for f in CFG["follow_folders"] + sorted(list_folders(M, a.prefix)) + list_folders(M, TRASH):
        if f != a.src:
            for mid in folder_mids(M, f):
                home.setdefault(mid, f)
    M.select(f'"{a.src}"', readonly=True)
    follow = {}   # uid -> destination folder
    for uid, m in msgs.items():
        dst = next((home[p] for p in m["parents"] if p in home), None)
        if dst and not has_patch(M, uid):
            follow[uid] = dst

    # Outside-area threads, decided from the diffs alone.  A thread with any patch
    # inside, or that can't be judged, or that continues one filed elsewhere, is kept.
    files = {}
    todo = [u for u in msgs if u not in follow]
    for i in range(0, len(todo), 50):
        typ, data = M.uid("FETCH", ",".join(todo[i:i + 50]), "(UID BODY.PEEK[])")
        for item in data:
            if isinstance(item, tuple):
                files[re.search(rb"UID (\d+)", item[0]).group(1).decode()] = touched(item[1])
    drop = []   # threads to file in TRASH
    for us in threads(msgs, follow):
        rest = [u for u in us if not by_tag(msgs[u]["subject"])]   # OpenMP/mingw mail is outside by its tag alone
        if any(files.get(u) is None or (not files[u] and needs_diff(msgs[u]["subject"])) for u in rest):
            continue
        if any(home.get(r, TRASH) != TRASH for u in us for r in msgs[u]["refs"]):
            continue
        patches = [files[u] for u in rest if files[u]]
        # With no other patch, an OpenMP/mingw patch's thread goes whole; else judge the rest by tag.
        if all(map(outside, patches)) if patches or any(files.get(u) for u in us) \
           else all(outside_reply(msgs[u]["subject"]) for u in rest):
            drop.append(us)
    # Patchless followups to mail already in TRASH go there in this phase too.
    late = [u for u, dst in follow.items() if dst == TRASH]
    for u in late:
        del follow[u]
    dropped = {u for us in drop for u in us} | set(late)

    M.logout()  # the Sashiko phase can outlast Gmail's idle timeout

    def move_all(move):
        if not move or a.dry_run:
            return
        M, uv = connect(False)
        if uv != uidvalidity:
            sys.exit(f"{a.src} UIDVALIDITY changed during the run; nothing moved")
        if TRASH in move and not list_folders(M, TRASH):
            typ, resp = M.create(f'"{TRASH}"')
            if typ != "OK":
                sys.exit(f"cannot create {TRASH}: {resp}")
        for dst, us in sorted(move.items()):
            typ, resp = M.uid("MOVE", ",".join(us), f'"{dst}"')
            if typ != "OK":
                sys.exit(f"MOVE to {dst} failed: {resp}")
            print(f"moved {len(us)} to {dst}", flush=True)
        M.logout()

    for us in drop:
        print(f"outside    {len(us):>3} msg  {msgs[us[0]]['subject']}")
    for u in late:
        print(f"followup     1 msg  {msgs[u]['subject']}")
    print(f"{len(dropped)} of {len(msgs)} messages outside -> {TRASH}", flush=True)

    # Patches already on origin/master (same subject as a commit) go to TRASH with
    # their replies; a thread whose patches are all on trunk goes whole.
    commits = trunk_subjects()
    committed = {uid: commits[norm(m["subject"])] for uid, m in msgs.items()
                 if uid not in dropped and uid not in follow
                 and not m["subject"].lower().startswith("re:") and norm(m["subject"]) in commits}
    on_trunk = set(committed)
    patch_uid = {msgs[u]["mid"]: u for u in msgs if files.get(u) or u in committed}
    for us in threads(msgs, set(follow) | dropped):
        if not committed.keys() & set(us):
            continue
        # files is None when a diff couldn't be read: treat it as a patch not on trunk
        if all(u in committed for u in us if files.get(u) != []):
            on_trunk |= set(us)
            continue
        for u in us:
            near = next((patch_uid[r] for r in msgs[u]["parents"] if r in patch_uid), None)
            if files.get(u) == [] and near in committed:
                on_trunk.add(u)
    print(f"{len(on_trunk)} messages apparently committed -> {TRASH}:")
    for uid in sorted(on_trunk, key=int):
        print(f"  {msgs[uid]['subject']}" + (f"\n      -> {committed[uid]}" if uid in committed else ""))
    sys.stdout.flush()
    dropped |= on_trunk
    move_all({TRASH: sorted(dropped, key=int)} if dropped else {})
    if a.filter_only:
        return
    for u in dropped:
        del msgs[u]

    oldest = min((m["date"] for m in msgs.values() if m["date"]), default=time.time())
    # Series roots (cover letter or first patch) and verdicts from the bulk list;
    # threaded series map through References without any per-message lookup.
    summaries = list_since(oldest)
    cache = load_cache()
    # Fresh list data wins; cached verdicts fill in series older than the list window.
    series = {int(k): v for k, v in cache["series"].items()}
    series.update({sid: {"subject": it["subject"], "verdict": verdict(it)} for sid, it in summaries.items()})
    by_mid = {mid: e["sid"] for mid, e in cache["mids"].items() if e["sid"] is not None}
    by_mid.update({it["message_id"]: sid for sid, it in summaries.items()})

    def find(m):
        return by_mid.get(m["mid"]) or next((by_mid[r] for r in m["refs"] if r in by_mid), None)

    def stale(sid):
        """A series known only from the cache whose review wasn't final."""
        return sid not in summaries and series.get(sid, {}).get("verdict") not in FINAL

    # Unthreaded patches: ask Sashiko which series each belongs to (rate-limited).
    # Known Message-IDs come from the cache; a 404 is rechecked after NOT_FOUND_TTL.
    now = time.time()
    try:
        for uid, m in msgs.items():
            if uid in follow:
                continue
            sid = find(m)
            if (sid is not None and not stale(sid)) or not m["mid"] \
               or m["subject"].lower().startswith("re:") or "patch" not in m["subject"].lower():
                continue
            e = cache["mids"].get(m["mid"])
            if sid is None and e and e["sid"] is None and now - e["t"] < NOT_FOUND_TTL:
                continue
            time.sleep(2)
            ps = patchset(m["mid"])
            if ps is None:
                cache["mids"][m["mid"]] = {"sid": None, "t": now}
                save_cache(cache)
                continue
            if ps["id"] not in summaries:   # older than the list window
                series[ps["id"]] = {"subject": ps["subject"],
                                    "verdict": verdict({**counts(ps), "status": ps["status"]})}
            for x in {ps["message_id"]} | {p["message_id"] for p in ps["patches"]}:
                by_mid[x] = ps["id"]
                cache["mids"][x] = {"sid": ps["id"], "t": now}
            save_cache(cache, series)
    except RuntimeError as err:
        print(f"{err}; unresolved mails stay where they are", file=sys.stderr)

    # Remember every final verdict (clean or a severity) for series this folder uses.
    save_cache(cache, series)

    groups = {}
    for uid, m in msgs.items():
        if uid in follow:
            continue
        sid = find(m)
        if sid is not None:
            groups.setdefault(sid, []).append(uid)
    series = {sid: series[sid] for sid in groups}

    move = {}
    for uid, dst in follow.items():
        move.setdefault(dst, []).append(uid)
    for sid, us in groups.items():
        if series[sid]["verdict"] in FINAL:
            move.setdefault(a.prefix + series[sid]["verdict"], []).extend(us)
    for uid, dst in sorted(follow.items(), key=lambda x: int(x[0])):
        print(f"reply      -> {dst}  {msgs[uid]['subject']}")
    for sid, s in sorted(series.items()):
        print(f"{s['verdict']:<10} {len(groups[sid]):>3} msg  patchset {sid}  {s['subject']}")
    for dst, us in sorted(move.items()):
        print(f"{len(us):>3} {'would move' if a.dry_run else 'moving'} to {dst}")
    print(f"{sum(map(len, move.values()))} of {len(msgs)} messages")
    move_all(move)


if __name__ == "__main__":
    main()
