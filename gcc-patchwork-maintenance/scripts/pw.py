#!/usr/bin/env python3
"""Shared Patchwork REST helpers for gcc-patchwork-maintenance."""
import json, os, re, sys, urllib.parse, urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = ("patchwork_url", "project", "token_file", "subject_terms", "action_states")


def load_config(path=None):
    path = path or os.path.join(SKILL_DIR, "config.json")
    try:
        cfg = json.load(open(path))
    except FileNotFoundError:
        sys.exit(f"config not found: {path}")
    missing = [k for k in REQUIRED if not cfg.get(k)]
    if missing:
        sys.exit(f"{path}: missing {', '.join(missing)}")
    cfg["patchwork_url"] = cfg["patchwork_url"].rstrip("/")
    return cfg


def token(cfg):
    p = os.path.expanduser(cfg["token_file"])
    try:
        t = open(p).read().strip()
    except FileNotFoundError:
        sys.exit(f"token file not found: {p}")
    if not t:
        sys.exit(f"token file empty: {p}")
    return t


def request(cfg, url, method="GET", data=None, auth=False):
    hdr = {"Accept": "application/json", "User-Agent": "gcc-patchwork-maintenance"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        hdr["Content-Type"] = "application/json"
    if auth:
        hdr["Authorization"] = "Token " + token(cfg)
    req = urllib.request.Request(url, data=body, headers=hdr, method=method)
    with urllib.request.urlopen(req, timeout=120) as r:
        link = r.headers.get("Link", "")
        return json.load(r), link


def paged(cfg, path, params):
    url = f"{cfg['patchwork_url']}/api/{path}/?" + urllib.parse.urlencode(
        {**params, "per_page": 250}, doseq=True)
    while url:
        items, link = request(cfg, url)
        yield from items
        m = re.search(r'<([^>]+)>;\s*rel="next"', link)
        url = m.group(1) if m else None


def subject_re(cfg):
    return re.compile("|".join(re.escape(t) for t in cfg["subject_terms"]), re.I)


def riscv_patches(cfg, extra=None):
    """Patches whose subject matches any subject_terms (case-insensitive).

    Queries the server per term (its q= filter is a case-insensitive
    substring match on the name), unions by id, and re-checks locally."""
    rx = subject_re(cfg)
    extra = dict(extra or {})
    if cfg.get("max_age_months") and "since" not in extra:
        extra["since"] = cutoff(cfg["max_age_months"])
    seen = {}
    for term in cfg["subject_terms"]:
        params = {"project": cfg["project"], "q": term, **extra}
        for p in paged(cfg, "patches", params):
            if p["id"] not in seen and rx.search(p["name"]):
                seen[p["id"]] = p
    return sorted(seen.values(), key=lambda p: p["id"])


def series_name(p):
    s = p.get("series") or []
    return (s[0].get("name") or "no series") if s else "no series"


def cutoff(months):
    """ISO date `months` calendar months before today (day clamped to 28)."""
    import datetime
    d = datetime.date.today()
    m = d.year * 12 + d.month - 1 - int(months)
    return f"{m // 12:04d}-{m % 12 + 1:02d}-{min(d.day, 28):02d}T00:00:00"


def comments(cfg, url):
    out = []
    while url:
        items, link = request(cfg, url)
        out += items
        m = re.search(r'<([^>]+)>;\s*rel="next"', link)
        url = m.group(1) if m else None
    return out


def discussion(cfg, p):
    """Replies to patch p and to its series cover letter, oldest first."""
    urls = [p["comments"]]
    for s in p.get("series") or []:
        if s.get("cover_letter"):
            urls.append(s["cover_letter"]["url"].rstrip("/") + "/comments/")
    cs = [c for u in urls for c in comments(cfg, u)]
    return sorted(cs, key=lambda c: c["date"])


def own_lines(c):
    """Unquoted, non-empty lines of a comment, up to its signature."""
    out = []
    for line in (c.get("content") or "").splitlines():
        if line.strip() in ("--", "-- "):
            break
        if line.lstrip().startswith(">") or not line.strip():
            continue
        if re.match(r"^On .*wrote:\s*$", line.strip()):
            continue
        out.append(line.strip())
    return out
