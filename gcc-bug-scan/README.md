# gcc-bug-scan

Scans GCC Bugzilla for open bugs that were filed, retitled or commented on since the last run, and lists the ones that matter to you:
- bugs that affect your main port
- bugs that affect other ports you follow
- bugs blamed on a commit you authored

It then adds you to CC on those bugs, and adds a personal tag to the main port's bugs. These Bugzilla changes are made without asking.

## Usage

| Mode | When | Example |
|------|------|---------|
| Interactive | Scan everything since the last run | `/gcc-bug-scan` |
| Unattended | Daily, from a timer; the report is delivered to a local mail folder | `scripts/run-daily.sh` |

It prints a list of links and titles per category, the time window scanned, and one line per bug updated.

## How it works

1. **Fetch:** runs `git -C <gcc_repo> fetch origin`, so cited commits can be looked up. It never pulls, merges, checks out or resets that tree. Unattended runs fetch from `anon_fetch_url`, which needs no SSH key.
2. **Collect:** `scripts/bugscan.py` lists the bugs changed since the last run, reads their new comments and title changes, and prints the candidates as JSON.
3. **Judge:** Claude reads the matching text and drops incidental mentions (rules below).
4. **Report:** prints the list.
5. **Update:** `bugscan.py --cc <ids> --tag <ids>` adds the CCs and tags, skipping any already set.
6. **Advance:** the last-run time moves forward only if everything succeeded, so a failed run's window is scanned again.

The script queries Bugzilla for each bug in turn, at 2 to 3 seconds per bug. A scan of 909 bugs took about 35 minutes.

## Rules

| Case | Result |
|------|--------|
| Affects `main_target` | reported, CC, tagged |
| Affects one of `other_targets` | reported, CC |
| Blamed on your commit ("since", "bisected to", "caused by") | reported, CC |
| Your commit is only the version tested, a bisect endpoint, or the fix | dropped |
| The port is only mentioned in passing, e.g. in a list of targets | dropped |
| Ambiguous | kept |
| Only other fields changed (CC, status, ...) | skipped |
| Status in `closed_statuses` | skipped; reported again if reopened |
| Listed in `exclude_file` | never reported or updated |

You aren't added to CC on bugs you reported.

## Configuration

| Key | Meaning | Default |
|-----|---------|---------|
| `bugzilla_login` | Your Bugzilla account, added to CC | required |
| `main_target` | `name` and `pattern` of your main port | required |
| `author_emails` | Addresses that identify your commits | required |
| `author_name` | Regex that also identifies your commits, by author name | none |
| `other_targets` | Port name and regex for each other port | none |
| `tag` | Personal tag for main port bugs | `weekly` |
| `bugzilla_url` | Bugzilla base URL | `https://gcc.gnu.org/bugzilla` |
| `api_key_file` | Bugzilla API key, mode 600 | `~/.config/gcc-bugzilla-apikey` |
| `gcc_repo` | GCC clone whose `origin` is upstream | `~/src/gcc` |
| `anon_fetch_url` | Anonymous URL of the same repo | needed for unattended runs |
| `closed_statuses` | Statuses that are never reported | `RESOLVED`, `VERIFIED`, `CLOSED` |
| `first_run_days` | How far back the first run looks | `7` |
| `exclude_file` | Bug ids to ignore, one per line, `#` for comments | `~/.config/gcc-bug-scan/exclude` |
| `state_file` | Time of the last run | `~/.local/state/gcc-bug-scan/last-run` |
| `report_dir` | Where unattended runs write reports and errors | needed for unattended runs |
| `mbox` | mbox file that unattended reports are appended to | needed for unattended runs |

Patterns are case-insensitive Python regexes. `$GCC_BUGZILLA_API_KEY` overrides `api_key_file`.

## Unattended runs

Run `scripts/run-daily.sh` from a systemd user timer or cron. Claude Code must be installed as `~/.local/bin/claude` and logged in. If a run fails, a message marked `FAILED` is delivered instead of the report.

`scripts/to-mbox.py` is written for Thunderbird's Local Folders: after appending, it deletes the folder's `.msf` index so that Thunderbird rebuilds it.

## Files

| Path | Purpose |
|------|---------|
| `SKILL.md` | Skill definition and procedure |
| `config.json` | Account, ports, author, GCC tree and report settings |
| `scripts/bugscan.py` | Collects candidates, updates bugs, records the last run (`--since`, `--cc`, `--tag`, `--commit-state`, `--config`) |
| `scripts/run-daily.sh` | Unattended run |
| `scripts/to-mbox.py` | Delivers an unattended report as mail |
| `../gcc-common/config.py` | Shared config loader |
