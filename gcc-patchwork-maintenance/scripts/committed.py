#!/usr/bin/env python3
"""Check which selected patches are already in gcc_branch of gcc_repo.

Never touches the repo's worktree or index: applies against a throwaway
index built from gcc_branch.  Does not fetch; fetch first.

Verdicts (TSV: id verdict state date subject series commits)
  commits: 'hash subject' joined by ' | '; for committed with no subject
  match, the commit since the patch date touching its files with the
  closest subject:
  committed  diff applies in reverse to gcc_branch
  subject    a gcc_branch commit since the patch date has the same subject
  open       diff applies forward, no subject match
  unknown    neither applies, no subject match (conflicts or empty diff)
"""
import argparse, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, riscv_patches, series_name, request

ap = argparse.ArgumentParser()
ap.add_argument("--config")
ap.add_argument("--state", action="append")
ap.add_argument("ids", nargs="*", type=int, help="limit to these patch ids")
a = ap.parse_args()
cfg = load_config(a.config)
for k in ("gcc_repo", "gcc_branch"):
    if not cfg.get(k):
        sys.exit(f"config: missing {k}")
repo = os.path.expanduser(cfg["gcc_repo"])
branch = cfg["gcc_branch"]

ps = riscv_patches(cfg, {"archived": "false",
                         "state": a.state or cfg["action_states"]})
if a.ids:
    ps = [p for p in ps if p["id"] in set(a.ids)]


def norm(s):
    s = re.sub(r"^(\s*\[[^\]]*\])+\s*", "", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(".").lower()
    return s


# No --since: git stops walking at the first commit with a skewed date.
log = subprocess.run(["git", "-C", repo, "log", "--format=%h %cs %s", branch],
                     capture_output=True, text=True, check=True).stdout
oldest = min((p["date"][:10] for p in ps), default="2000-01-01")
subj = {}
for line in log.splitlines():
    h, d, s = line.split(" ", 2)
    if d < oldest:
        continue
    subj.setdefault(norm(s), []).append((d, h))

tmp = tempfile.mkdtemp(prefix="pwm-")
env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
subprocess.run(["git", "-C", repo, "read-tree", branch], env=env, check=True)


def applies(diff, reverse):
    cmd = ["git", "-C", repo, "apply", "--cached", "--check"]
    if reverse:
        cmd.append("--reverse")
    return subprocess.run(cmd, input=diff, env=env, text=True,
                          capture_output=True).returncode == 0


def guess_commit(p, diff):
    """Commit on branch since the patch date touching its files, closest subject."""
    import difflib
    files = sorted(set(re.findall(r"^\+\+\+ (?:b/)?(\S+)", diff, re.M)) - {"/dev/null"})
    if not files:
        return []
    out = subprocess.run(["git", "-C", repo, "log", "--format=%h %cs %s", branch,
                          "--", *files], capture_output=True, text=True).stdout
    best, score = None, 0.0
    want = norm(p["name"])
    for line in out.splitlines():
        h, d, s = line.split(" ", 2)
        if d < p["date"][:10]:
            break
        r = difflib.SequenceMatcher(None, want, norm(s)).ratio()
        if r > score:
            best, score = h, r
    return [best] if best else []


def subject_of(h):
    return subprocess.run(["git", "-C", repo, "log", "-1", "--format=%s", h],
                          capture_output=True, text=True).stdout.strip()


def check(p):
    full, _ = request(cfg, p["url"])
    diff = full.get("diff") or ""
    hits = [h for d, h in subj.get(norm(p["name"]), []) if d >= p["date"][:10]]
    if diff and applies(diff, True):
        v = "committed"
        if not hits:
            hits = guess_commit(p, diff)
    elif hits:
        v = "subject"
    elif diff and applies(diff, False):
        v = "open"
    else:
        v = "unknown"
    return (p["id"], v, p["state"], p["date"][:10], p["name"], series_name(p),
            " | ".join(f"{h} {subject_of(h)}" for h in hits))


with ThreadPoolExecutor(8) as ex:
    rows = list(ex.map(check, ps))
for r in rows:
    print(*r, sep="\t")
counts = {}
for r in rows:
    counts[r[1]] = counts.get(r[1], 0) + 1
print(" ".join(f"{k}={v}" for k, v in sorted(counts.items())), file=sys.stderr)
subprocess.run(["rm", "-rf", tmp])
