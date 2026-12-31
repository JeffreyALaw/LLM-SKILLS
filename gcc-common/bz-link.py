#!/usr/bin/env python3
"""Print a click-to-apply Bugzilla process_bug.cgi link.
Runs on the host; only reads Bugzilla, never modifies it.

Usage:
  bz-link.py [--config FILE] [--url-only] --set <pr> field=value ...
  bz-link.py [--config FILE] <pr> <fixing-commit> [<target>]

--set builds a link for any change:
  bug_status=NEW, bug_status=RESOLVED resolution=WONTFIX|INVALID|FIXED,
  priority=P1|P2|P4|P5, cf_known_to_work+=17.0, cf_known_to_fail+=17.0,
  target_milestone=..., keywords+=..., component=..., short_desc=...,
  comment=...  Prints old -> new, then the link (or just the link with --url-only).

The link is a tokenless process_bug.cgi GET: Bugzilla shows its "Suspicious
Action" confirmation page and changes nothing until the user presses "Yes,
Confirm Changes". delta_ts catches mid-air collisions.
"""
import datetime
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import config  # noqa: E402

MARK = re.compile(r"\[([\d./]+) (Regres+ion)\]", re.I)


class BzContext:
    def __init__(self, cfg_path=None):
        if cfg_path and os.path.exists(cfg_path):
            c = config.load(cfg_path)
            self.bz = c["bugzilla_url"]
            self.key = config.api_key(c)
            self.container = c.get("container") or os.environ.get("GCC_CONTAINER") or os.environ.get("DEADBUGS_CONTAINER", "gcc-deadbugs")
            self.work_dir = c.get("work_dir") or os.environ.get("GCC_WORK_DIR", "/home/jlaw/test/deadbugs")
        else:
            self.bz = os.environ.get("GCC_BUGZILLA_URL", "https://gcc.gnu.org/bugzilla").rstrip("/")
            kp = os.path.expanduser("~/.config/gcc-bugzilla-apikey")
            self.key = open(kp).read().strip() if os.path.exists(kp) else None
            self.container = os.environ.get("GCC_CONTAINER") or os.environ.get("DEADBUGS_CONTAINER", "gcc-deadbugs")
            self.work_dir = os.environ.get("GCC_WORK_DIR", "/home/jlaw/test/deadbugs")
        self.git = "git -C /home/jlaw/src/gcc"

    def headers(self):
        h = {"User-Agent": "gcc-common"}
        if self.key:
            h["X-BUGZILLA-API-KEY"] = self.key
        return h

    def sh(self, cmd):
        p = subprocess.run(["docker", "exec", self.container, "bash", "-c", cmd],
                           capture_output=True, text=True, errors="replace")
        return p.returncode, p.stdout.strip()

    def bug(self, pr):
        fields = ("summary,status,resolution,priority,component,target_milestone,"
                  "last_change_time,cf_gcctarget,cf_known_to_work,cf_known_to_fail,keywords")
        req = urllib.request.Request(
            f"{self.bz}/rest/bug/{pr}?include_fields={fields}",
            headers=self.headers(),
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["bugs"][0]

    def active_milestones(self):
        req = urllib.request.Request(
            f"{self.bz}/rest/product/gcc?include_fields=milestones",
            headers=self.headers(),
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            return {m["name"] for m in json.load(r)["products"][0]["milestones"] if m["is_active"]}

    def active_components(self, ttl_days=7):
        cache = os.path.expanduser("~/.cache/gcc-common/components.json")
        try:
            if os.path.exists(cache):
                age = datetime.datetime.now().timestamp() - os.path.getmtime(cache)
                if age < ttl_days * 86400:
                    return set(json.load(open(cache)))
        except OSError:
            pass
        req = urllib.request.Request(
            f"{self.bz}/rest/product/gcc?include_fields=components",
            headers=self.headers(),
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            comps = sorted(c["name"] for c in json.load(r)["products"][0]["components"] if c.get("is_active", True))
        try:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, "w") as f:
                json.dump(comps, f)
        except OSError:
            pass
        return set(comps)

    def branches(self):
        """major -> ref of the release branches still open (daily DATESTAMP bumps)."""
        out = {}
        for ref in self.sh(f"{self.git} for-each-ref --format='%(refname:short)' 'refs/remotes/origin/releases/gcc-*'")[1].split():
            m = re.search(r"gcc-(\d+)$", ref)
            st, stamp = self.sh(f"{self.git} show {ref}:gcc/DATESTAMP")
            if m and st == 0:
                age = datetime.date.today() - datetime.datetime.strptime(stamp, "%Y%m%d").date()
                if age.days <= 30:
                    out[int(m[1])] = ref
        return out

    def version(self, ref):
        return self.sh(f"{self.git} show {ref}:gcc/BASE-VER")[1]

    def use_archived_cmd(self):
        return (f"if [ -x {self.work_dir}/scripts/use-archived.sh ]; then "
                f"UA={self.work_dir}/scripts/use-archived.sh; "
                f"else UA={self.work_dir}/use-archived.sh; fi")

    def probe_branch(self, pr, target, major, ref):
        """(rc, version, note) from the newest archived compiler of a release branch.
        rc: 0=works, 1=fails, None=untested/error."""
        # Archive is <host>/<target>/<rev>; pick the container's host triple.
        d = self.sh(f"ls -d /home/jlaw/gcc-archive/$(uname -m)-*/{target} 2>/dev/null | head -1")[1]
        if not d:
            return None, None, f"{major}: no archived release-branch compiler, not tested"
        for e in self.sh(f"ls {d} 2>/dev/null | grep '^r{major}-' | grep -v tmp | sort -rV")[1].split()[:5]:
            h = self.sh(f"sed -n 's/^hash: //p' {d}/{e}/META")[1]
            if not h or self.sh(f"{self.git} merge-base --is-ancestor {h} {ref}")[0] \
                    or self.sh(f"{self.git} show {h}:gcc/DEV-PHASE")[1] == "experimental" \
                    or self.version(h).endswith(".0.0"):
                continue
            o = f"/tmp/bzlink-{pr}-{major}"
            self.sh(f"rm -rf {o}; {self.use_archived_cmd()}; $UA {d}/{e} {o}")
            st = self.sh(f"timeout 300 {self.work_dir}/{pr}/check.sh {o}")[0]
            self.sh(f"rm -rf {o}")
            ver = self.version(h)
            if st == 1:
                return 1, ver, f"{major}: fails with {e} ({ver})"
            if st == 0:
                return 0, ver, f"{major}: works with {e} ({ver})"
            return None, None, f"{major}: testcase could not be checked with {e} (rc={st})"
        return None, None, f"{major}: no archived release-branch compiler, not tested"

    def failing(self, pr, target, major, ref):
        """(version, note) from the newest archived compiler of a release branch."""
        st, ver, note = self.probe_branch(pr, target, major, ref)
        if st == 1:
            return ver, note
        if st == 0:
            return None, note + ", marker may be wrong"
        return None, note

    def backport(self, full, ref, opened):
        seen, todo = {full}, [full]
        while todo:
            h = todo.pop()
            for r in [ref] + [x for x in opened.values() if x != ref]:
                for n in self.sh(f"{self.git} log --format=%H --grep='cherry picked from commit {h}' {r}")[1].split():
                    if r == ref:
                        return n
                    if n not in seen:
                        seen.add(n)
                        todo.append(n)
        return None

    def descr(self, h):
        d = self.sh(f"cd /home/jlaw/src/gcc && contrib/git-descr.sh {h}")[1]
        return d if re.fullmatch(r"r\d+-\d+-g[0-9a-f]+", d) else h


def milestone_of(ver):
    parts = [int(x) for x in ver.split(".")[:3]]
    major, minor = parts[0], parts[1]
    patch = parts[2] if len(parts) > 2 else 0
    if minor == 0:
        return f"{major}.0"
    return f"{major}.{minor + 1}" if patch >= 1 else f"{major}.{minor}"


def vkey(v):
    return [int(x) if x.isdigit() else 0 for x in v.split(".")]


def link(ctx, pr, commit, target=None):
    """(url or None, list of description lines) for a FIXED report."""
    st, full = ctx.sh(f"{ctx.git} rev-parse --verify -q {shlex.quote(commit)}^{{commit}}")
    if st:
        return None, [f"unknown commit {commit}"]
    if ctx.sh(f"{ctx.git} merge-base --is-ancestor {full} origin/master")[0]:
        return None, [f"{commit} is not on trunk"]
    b = ctx.bug(pr)
    if b["resolution"]:
        return None, [f"already {b['status']} {b['resolution']}"]
    trunk = int(ctx.version("origin/master").split(".")[0])
    m = MARK.search(b["summary"])
    marker = m[1].split("/") if m else []
    opened = ctx.branches()
    full_ver = ctx.version(full)
    full_major = int(full_ver.split(".")[0])
    work = [f"{trunk}.0"]
    if full_major < trunk:
        work.append(f"{full_major}.1.0" if full_major >= 5
                    else ".".join(full_ver.split(".")[:2]) + ".0")
    fail, left, notes = [], [], []
    fixed_ms = [milestone_of(full_ver)]
    for tok in marker:
        major = int(tok.split(".")[0])
        if major == trunk or major not in opened:
            continue
        if ctx.sh(f"{ctx.git} merge-base --is-ancestor {full} {opened[major]}")[0] == 0:
            work.append(f"{major}.1.0")
            fixed_ms.append(f"{major}.0")
            notes.append(f"{major}: has the commit since before {major}.1")
            continue
        back = ctx.backport(full, opened[major], opened)
        if back:
            work.append(ctx.version(opened[major]))
            fixed_ms.append(milestone_of(ctx.version(back)))
            notes.append(f"{major}: backported as {ctx.descr(back)}")
            continue
        left.append(tok)
        v, note = ctx.failing(pr, target, major, opened[major]) if target else (None, f"{major}: not tested")
        fail += [v] if v else []
        notes.append(note)

    def merge(old, new, drop=()):
        vals = [v for v in re.split(r"[,\s]+", old or "") if v]
        vals = [v for v in vals if v not in drop] + [v for v in new if v not in vals]
        return ", ".join(sorted(dict.fromkeys(vals), key=vkey))

    q = {"id": pr, "delta_ts": b["last_change_time"].replace("T", " ").replace("Z", " +0000")}
    milestones = ctx.active_milestones()
    cur_tm = b.get("target_milestone") or "---"
    tm = None
    if left:
        new = b["summary"].replace(m[0], f"[{'/'.join(left)} {m[2]}]", 1)
        if new != b["summary"]:
            q["short_desc"] = new
        if b["status"] == "UNCONFIRMED":
            q["bug_status"] = "NEW"
        q["comment"] = f"Resolved-By: {ctx.descr(full)}.  Adjusting regression markers."
        left_majors = {int(t.split(".")[0]) for t in left}
        cur_major = int(cur_tm.split(".")[0]) if re.match(r"^\d+\.", cur_tm) else None
        if cur_major not in left_majors:
            cand = milestone_of(ctx.version(opened[max(left_majors)]))
            if cand in milestones:
                tm = cand
    else:
        q.update(bug_status="RESOLVED", resolution="FIXED", comment=f"Resolved-By: {ctx.descr(full)}")
        valid = [x for x in sorted(set(fixed_ms), key=vkey) if x in milestones]
        if valid:
            tm = valid[0]
    if tm and tm != cur_tm:
        q["target_milestone"] = tm
    what = []
    if "short_desc" in q:
        what.append(f"Marker:        {m[0]} -> [{'/'.join(left)} {m[2]}]")
    if "bug_status" in q:
        what.append(f"Status:        {b['status']} -> {q['bug_status']} {q.get('resolution', '')}".rstrip())
    if "target_milestone" in q:
        what.append(f"Milestone:     {cur_tm} -> {q['target_milestone']}")
    for f, label, val in (
            ("cf_known_to_work", "Known to work:", merge(b["cf_known_to_work"], work)),
            ("cf_known_to_fail", "Known to fail:", merge(b["cf_known_to_fail"], fail, work))):
        if val != (b[f] or ""):
            q[f] = val
            what.append(f"{label} {b[f] or '(empty)'} -> {val or '(empty)'}")
    what.append(f"Comment:       {q['comment']}")
    url = f"{ctx.bz}/process_bug.cgi?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote, safe="")
    return url, what + [f"({n})" for n in notes]


def set_link(ctx, pr, *assigns):
    b = ctx.bug(pr)
    q = {"id": pr, "delta_ts": b["last_change_time"].replace("T", " ").replace("Z", " +0000")}
    what = []
    for a in assigns:
        f, op, v = re.match(r"^(\w+)(\+?=)(.*)$", a, re.S).groups()
        if f == "comment":
            q[f] = v
            continue
        if f == "keywords":
            q["keywords_action"] = "add" if op == "+=" else "set"
            q[f] = v
            what.append(f"Keywords:      {'add ' if op == '+=' else ''}{v}")
            continue
        old = b.get(f, "") if f != "bug_status" else b["status"]
        old = old or ""
        if op == "+=":
            vals = [x for x in re.split(r"[,\s]+", old) if x]
            v = ", ".join(sorted(dict.fromkeys(vals + [x for x in re.split(r"[,\s]+", v) if x]), key=vkey))
        q[f] = v
        what.append(f"{f}: {old or '(empty)'} -> {v or '(empty)'}")
    if "comment" in q:
        what.append(f"Comment:       {q['comment']}")
    url = f"{ctx.bz}/process_bug.cgi?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote, safe="")
    return url, what


def triage_link(ctx, pr, intro_commit, target, priority=None, component=None, comment=None):
    """(url or None, list of description lines) for a confirmed bug-triage regression.
    Probes archived compilers on open release branches + the branch prior to
    intro_commit to populate cf_known_to_work and cf_known_to_fail."""
    st, full = ctx.sh(f"{ctx.git} rev-parse --verify -q {shlex.quote(intro_commit)}^{{commit}}")
    if st:
        return None, [f"unknown commit {intro_commit}"]
    b = ctx.bug(pr)
    trunk = int(ctx.version("origin/master").split(".")[0])
    trunk_rev = ctx.descr("origin/master")
    intro_descr = ctx.descr(full)
    intro_ver = ctx.version(full)
    intro_major = int(intro_ver.split(".")[0])
    opened = ctx.branches()

    to_probe = dict(opened)
    for m_ver in range(max(4, intro_major - 1), trunk):
        if m_ver not in to_probe:
            ref = f"origin/releases/gcc-{m_ver}"
            if ctx.sh(f"{ctx.git} rev-parse --verify -q {ref}")[0] == 0:
                to_probe[m_ver] = ref

    work, fail, notes = [], [f"{trunk}.0"], []
    open_fail_majors = []
    for major in sorted(to_probe):
        rc, ver, note = ctx.probe_branch(pr, target, major, to_probe[major])
        if rc == 0 and ver:
            work.append(ver)
        elif rc == 1 and ver:
            fail.append(ver)
            if major in opened:
                open_fail_majors.append(major)
        elif major in opened:
            # No archived compiler for this target/branch: infer from git ancestry/backport
            if (ctx.sh(f"{ctx.git} merge-base --is-ancestor {full} {opened[major]}")[0] == 0
                    or ctx.backport(full, opened[major], opened)):
                open_fail_majors.append(major)
                note += " (inferred in marker from intro commit)"
        notes.append(note)

    def merge(old, new, drop=()):
        vals = [v for v in re.split(r"[,\s]+", old or "") if v]
        vals = [v for v in vals if v not in drop] + [v for v in new if v not in vals]
        return ", ".join(sorted(dict.fromkeys(vals), key=vkey))

    q = {"id": pr, "delta_ts": b["last_change_time"].replace("T", " ").replace("Z", " +0000")}
    what = []
    # Stage 2c: regression marker in summary (only open release branches + trunk).
    reg_majors = sorted(set(open_fail_majors + [trunk]))
    new_marker = f"[{'/'.join(str(x) for x in reg_majors)} Regression]"
    m = MARK.search(b["summary"])
    if m:
        cur_majors = sorted({int(t.split(".")[0]) for t in m[1].split("/") if t.split(".")[0].isdigit()})
        if cur_majors != reg_majors:
            q["short_desc"] = b["summary"].replace(m[0], new_marker, 1)
            what.append(f"Marker:        {m[0]} -> {new_marker}")
    else:
        q["short_desc"] = f"{new_marker} {b['summary']}"
        what.append(f"Marker:        (none) -> {new_marker}")
    if b["status"] == "UNCONFIRMED":
        q["bug_status"] = "NEW"
        what.append(f"Status:        {b['status']} -> NEW")
    if not (b.get("cf_gcctarget") or "").strip():
        q["cf_gcctarget"] = target
        what.append(f"Target:        (empty) -> {target}")
    if priority and priority != b.get("priority"):
        q["priority"] = priority
        what.append(f"Priority:      {b.get('priority') or '(empty)'} -> {priority}")
    if component and component != b.get("component"):
        valid = ctx.active_components()
        if component not in valid:
            return None, [f"unknown Bugzilla component {component!r}"]
        q["component"] = component
        what.append(f"Component:     {b.get('component') or '(empty)'} -> {component}")
    for f, label, new_vals, drop_vals in (
            ("cf_known_to_work", "Known to work:", work, fail),
            ("cf_known_to_fail", "Known to fail:", fail, work)):
        val = merge(b.get(f), new_vals, drop_vals)
        if val != (b.get(f) or ""):
            q[f] = val
            what.append(f"{label} {b.get(f) or '(empty)'} -> {val or '(empty)'}")
    q["comment"] = comment or f"Confirmed on trunk ({trunk_rev}). Verified regression introduced by {intro_descr}."
    what.append(f"Comment:       {q['comment']}")
    url = f"{ctx.bz}/process_bug.cgi?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote, safe="")
    return url, what + [f"({n})" for n in notes]


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    cfg_path = None
    url_only = False
    priority = None
    component = None
    comment = None
    while args and args[0] in ("--config", "--url-only", "--priority", "--component", "--comment"):
        if args[0] == "--config":
            cfg_path = args[1]
            args = args[2:]
        elif args[0] == "--url-only":
            url_only = True
            args = args[1:]
        elif args[0] == "--priority":
            priority = args[1]
            args = args[2:]
        elif args[0] == "--component":
            component = args[1]
            args = args[2:]
        elif args[0] == "--comment":
            comment = args[1]
            args = args[2:]

    ctx = BzContext(cfg_path)
    if args[:1] == ["--triage"] and len(args) == 4:
        u, lines = triage_link(ctx, args[1], args[2], args[3],
                               priority=priority, component=component, comment=comment)
        print((u or "NO LINK") if url_only else "\n".join([*lines, u or "NO LINK"]))
        return 0 if u else 1
    if args[:1] == ["--set"] and len(args) > 2:
        u, lines = set_link(ctx, *args[1:])
        print(u if url_only else "\n".join([*lines, u]))
        return 0
    if len(args) not in (2, 3):
        sys.exit(__doc__)
    u, lines = link(ctx, *args)
    print((u or "NO LINK") if url_only else "\n".join([*lines, u or "NO LINK"]))
    return 0 if u else 1


if __name__ == "__main__":
    sys.exit(main())
