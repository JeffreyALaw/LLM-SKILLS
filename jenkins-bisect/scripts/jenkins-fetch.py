#!/usr/bin/env python3
"""Fetch Jenkins job config, cloud Docker image, MANIFEST diff, and failure logs."""
import argparse
import base64
import gzip
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(SKILL_DIR, "config.json")


def load_config(path):
    try:
        with open(path) as f:
            cfg = json.load(f)
    except FileNotFoundError:
        sys.exit(f"{path}: missing; create config.json for this skill")
    missing = [k for k in ("jenkins_url", "jenkins_user", "jenkins_token_file") if k not in cfg]
    if missing:
        sys.exit(f"{path}: missing key(s): {', '.join(missing)}")
    cfg.setdefault("default_cloud", "Docker Swarm")
    cfg["jenkins_url"] = cfg["jenkins_url"].rstrip("/")
    cfg["jenkins_token_file"] = os.path.expanduser(cfg["jenkins_token_file"])
    return cfg


class JenkinsClient:
    def __init__(self, url, user, token_file):
        self.url = url.rstrip("/")
        with open(token_file) as f:
            token = f.read().strip()
        auth = base64.b64encode(f"{user}:{token}".encode()).decode()
        self.headers = {"Authorization": f"Basic {auth}"}

    def get_bytes(self, path, timeout=30):
        full_url = f"{self.url}/{path.lstrip('/')}"
        req = urllib.request.Request(full_url, headers=self.headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def get_text(self, path, timeout=30):
        b = self.get_bytes(path, timeout=timeout)
        return None if b is None else b.decode("utf-8", errors="replace")

    def get_json(self, path, timeout=30):
        t = self.get_text(path, timeout=timeout)
        return None if t is None else json.loads(t)


def list_jobs(jc, failing_only=False):
    data = jc.get_json(
        "api/json?tree=jobs[name,color,lastCompletedBuild[number,result],lastSuccessfulBuild[number]]"
    )
    jobs = data.get("jobs", [])
    out = []
    for j in jobs:
        color = j.get("color", "")
        if failing_only and not color.startswith("red"):
            continue
        lcb = j.get("lastCompletedBuild") or {}
        lsb = j.get("lastSuccessfulBuild") or {}
        out.append({
            "name": j["name"],
            "color": color,
            "last_completed": lcb.get("number"),
            "last_result": lcb.get("result"),
            "last_success": lsb.get("number"),
        })
    return out


def parse_job_config(xml_text):
    root = ET.fromstring(xml_text)
    assigned = (root.findtext("assignedNode") or "").strip()
    shells = []
    for sh in root.findall(".//hudson.tasks.Shell/command"):
        if sh.text:
            shells.append(sh.text.strip())
    return {"assigned_node": assigned, "shell_commands": shells}


def resolve_cloud_image(jc, label, default_cloud):
    if not label:
        return None
    clouds_html = jc.get_text("manage/cloud/") or ""
    cloud_paths = sorted(set(re.findall(r'href="(/manage/cloud/[^"]+/configure)"', clouds_html)))
    if not cloud_paths:
        cloud_paths = [f"/manage/cloud/{urllib.parse.quote(default_cloud)}/configure"]

    for cpath in cloud_paths:
        page = jc.get_text(cpath)
        if not page:
            continue
        blocks = re.split(r'(?=name="_\.label")', page)[1:]
        for b in blocks:
            def get_field(field):
                m = re.search(rf'name="_\.{field}"[^>]*value="([^"]*)"', b)
                if m:
                    return html.unescape(m.group(1))
                m = re.search(rf'name="_\.{field}"[^>]*>([^<]*)</textarea>', b)
                if m:
                    return html.unescape(m.group(1))
                return ""

            lbl = get_field("label").strip()
            if lbl == label:
                binds = [x.strip() for x in get_field("hostBinds").splitlines() if x.strip()]
                return {
                    "cloud": urllib.parse.unquote(cpath.split("/manage/cloud/")[1].split("/configure")[0]),
                    "label": lbl,
                    "image": get_field("image").strip(),
                    "working_dir": get_field("workingDir").strip(),
                    "host_binds": binds,
                }
    return None


def find_good_bad_builds(jc, job, bad_num=None, good_num=None):
    data = jc.get_json(f"job/{urllib.parse.quote(job)}/api/json?tree=builds[number,result,timestamp]")
    builds = sorted(data.get("builds", []), key=lambda x: x["number"], reverse=True)
    completed = [b for b in builds if b.get("result") is not None]

    if bad_num is None:
        # Find the first failure of the current failing streak (narrowest range)
        failing = [b for b in completed if b["result"] != "SUCCESS"]
        if not failing:
            return None, None
        # Walk backwards from most recent completed build while failing
        streak = []
        for b in completed:
            if b["result"] != "SUCCESS":
                streak.append(b)
            else:
                break
        if streak:
            bad_num = streak[-1]["number"]
        else:
            bad_num = failing[0]["number"]

    if good_num is None:
        for b in completed:
            if b["number"] < bad_num and b["result"] == "SUCCESS":
                good_num = b["number"]
                break

    return good_num, bad_num


def parse_manifest(text):
    res = {}
    if not text:
        return res
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            res[parts[0]] = parts[1]
    return res


def fetch_build_log(jc, job, build_num):
    qjob = urllib.parse.quote(job)
    raw = jc.get_bytes(f"job/{qjob}/{build_num}/artifact/log", timeout=60)
    if raw is not None:
        return raw.decode("utf-8", errors="replace")
    raw_gz = jc.get_bytes(f"job/{qjob}/{build_num}/artifact/log.gz", timeout=60)
    if raw_gz is not None:
        return gzip.decompress(raw_gz).decode("utf-8", errors="replace")
    return None


def parse_compare_tests(console_text):
    """Extract regression sections from GCC contrib/compare_tests output."""
    if not console_text:
        return []
    sec_re = re.compile(
        r"^(Tests that now fail, but worked before|New tests that FAIL)\s*\((\d+)\s+tests?\):"
    )
    sections = []
    cur = None
    for raw in console_text.splitlines():
        line = raw.strip()
        m = sec_re.match(line)
        if m:
            cur = {"section": m.group(1), "count": int(m.group(2)), "tests": []}
            sections.append(cur)
            continue
        if cur is not None:
            if not line:
                if cur["tests"]:
                    cur = None
                continue
            if line.startswith(("#", "Tests that ", "New tests ", "Old tests ", "Build step ")):
                cur = None
                continue
            cur["tests"].append(line)
    return sections


def extract_failure_summary(console_text, log_text):
    phases = []
    diffs = []
    has_differences = False
    if console_text:
        for line in console_text.splitlines():
            if re.match(r"^(Building|Testing)\s+", line) and not line.startswith("Building remotely"):
                phases.append(line.strip())
            if "## Differences found" in line:
                has_differences = True
            if line.startswith("## ") or line.startswith("# ") or "FAIL:" in line:
                diffs.append(line.strip())

    regressions = parse_compare_tests(console_text)

    errors = []
    if log_text:
        pat = re.compile(r"(internal compiler error:|fatal error:|\berror:|make(?:\[\d+\])?: \*\*\* )")
        for i, line in enumerate(log_text.splitlines(), 1):
            if pat.search(line):
                errors.append(f"L{i}: {line}")

    last_phase = phases[-1] if phases else None
    if has_differences or regressions or (last_phase and last_phase.startswith("Testing ")):
        kind = "testsuite_regression"
    elif errors:
        kind = "build_failure"
    else:
        kind = "unknown"

    return {
        "kind": kind,
        "phases": phases,
        "last_phase": last_phase,
        "regressions": regressions,
        "error_lines": errors[-25:],
        "console_diffs": diffs[-30:],
    }


def main():
    ap = argparse.ArgumentParser(description="Fetch Jenkins failure metadata for bisection.")
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--list", action="store_true", help="List all jobs")
    ap.add_argument("--failing", action="store_true", help="List failing jobs")
    ap.add_argument("--job", help="Jenkins job name to inspect")
    ap.add_argument("--bad", type=int, help="Bad build number (default: first failure of current streak)")
    ap.add_argument("--good", type=int, help="Good build number (default: last SUCCESS before bad)")
    ap.add_argument("--save-dir", help="Save MANIFESTs, console.txt, log.txt, summary.json to this dir")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    args = ap.parse_args()

    cfg = load_config(args.config)
    jc = JenkinsClient(cfg["jenkins_url"], cfg["jenkins_user"], cfg["jenkins_token_file"])

    if args.list or args.failing:
        jobs = list_jobs(jc, failing_only=args.failing)
        if args.json:
            print(json.dumps(jobs, indent=2))
        else:
            for j in jobs:
                print(
                    f"{j['name']:28s} {j['color']:12s} "
                    f"last={j['last_completed']}({j['last_result']}) last_ok={j['last_success']}"
                )
        return

    if not args.job:
        ap.error("Specify --job <name>, --list, or --failing")

    qjob = urllib.parse.quote(args.job)
    cfg_xml = jc.get_text(f"job/{qjob}/config.xml")
    if not cfg_xml:
        sys.exit(f"Job not found: {args.job}")
    job_cfg = parse_job_config(cfg_xml)
    cloud = resolve_cloud_image(jc, job_cfg["assigned_node"], cfg["default_cloud"])
    good_num, bad_num = find_good_bad_builds(jc, args.job, args.bad, args.good)

    manifest_good_txt = jc.get_text(f"job/{qjob}/{good_num}/artifact/MANIFEST") if good_num else None
    manifest_bad_txt = jc.get_text(f"job/{qjob}/{bad_num}/artifact/MANIFEST") if bad_num else None
    mg = parse_manifest(manifest_good_txt)
    mb = parse_manifest(manifest_bad_txt)

    manifest_diff = {}
    for repo in sorted(set(mg) | set(mb)):
        gsha, bsha = mg.get(repo), mb.get(repo)
        manifest_diff[repo] = {"good": gsha, "bad": bsha, "changed": gsha != bsha}

    console_txt = jc.get_text(f"job/{qjob}/{bad_num}/consoleText") if bad_num else None
    log_txt = fetch_build_log(jc, args.job, bad_num) if bad_num else None
    failure = extract_failure_summary(console_txt, log_txt)

    summary = {
        "job": args.job,
        "jenkins_url": f"{cfg['jenkins_url']}/job/{args.job}/",
        "assigned_node": job_cfg["assigned_node"],
        "shell_commands": job_cfg["shell_commands"],
        "cloud": cloud,
        "good_build": good_num,
        "bad_build": bad_num,
        "manifest_diff": manifest_diff,
        "failure": failure,
    }

    if args.save_dir:
        os.makedirs(args.save_dir, exist_ok=True)
        if manifest_good_txt:
            with open(os.path.join(args.save_dir, "MANIFEST.good"), "w") as f:
                f.write(manifest_good_txt)
        if manifest_bad_txt:
            with open(os.path.join(args.save_dir, "MANIFEST.bad"), "w") as f:
                f.write(manifest_bad_txt)
        if console_txt:
            with open(os.path.join(args.save_dir, "console.txt"), "w") as f:
                f.write(console_txt)
        if log_txt:
            with open(os.path.join(args.save_dir, "log.txt"), "w") as f:
                f.write(log_txt)
        with open(os.path.join(args.save_dir, "summary.json"), "w") as f:
            json.dump(summary, f, indent=2)

    if args.json:
        print(json.dumps(summary, indent=2))
        return

    print(f"Job:       {summary['job']} ({summary['jenkins_url']})")
    print(f"Label:     {summary['assigned_node']}")
    if cloud:
        print(f"Image:     {cloud['image']} (cloud: {cloud['cloud']}, wd: {cloud['working_dir']})")
    print(f"Builds:    good=#{good_num} -> bad=#{bad_num}")
    if job_cfg["shell_commands"]:
        print("Commands:")
        for cmd in job_cfg["shell_commands"]:
            for line in cmd.splitlines():
                print(f"  {line}")
    print("MANIFEST diff:")
    for repo, d in manifest_diff.items():
        mark = "*" if d["changed"] else " "
        g = (d["good"] or "none")[:12]
        b = (d["bad"] or "none")[:12]
        print(f"  {mark} {repo:15s} {g} -> {b}")
    print(f"Kind:      {failure['kind']}")
    if failure["last_phase"]:
        print(f"Phase:     {' -> '.join(failure['phases'])}")
    if failure["kind"] == "testsuite_regression":
        if failure["regressions"]:
            for sec in failure["regressions"]:
                print(f"{sec['section']} ({sec['count']}):")
                for t in sec["tests"][:40]:
                    print(f"  {t}")
                if len(sec["tests"]) > 40:
                    print(f"  ... (+{len(sec['tests']) - 40} more)")
        elif failure["console_diffs"]:
            print("Console diffs (tail):")
            for line in failure["console_diffs"][-20:]:
                print(f"  {line}")
    elif failure["error_lines"]:
        print("Errors (tail):")
        for line in failure["error_lines"][-15:]:
            print(f"  {line}")
    elif failure["console_diffs"]:
        print("Console diffs (tail):")
        for line in failure["console_diffs"][-15:]:
            print(f"  {line}")


if __name__ == "__main__":
    main()
