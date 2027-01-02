---
name: gcc-bug-scan
description: Scan GCC Bugzilla for bugs created or changed (new comments, retitled) since the last run that affect the user's main port (RISC-V), other ports they follow (h8, v850, mn103, hppa, m68k), or are blamed on a commit they authored; print a summary list of links and titles, CC the user and tag the bugs. Account, ports, author and GCC tree come from config.json in the skill directory. Use when the user asks to scan, check or triage new GCC bugs, or runs /gcc-bug-scan.
---

# GCC bug scan

Report GCC bugs changed since the last run that affect the main target, affect one of the other targets, or are blamed on a commit authored by the user.

## Configuration

Everything specific to the user is in `config.json` next to this file (`--config FILE` overrides it). Read it before the first step; names in `<>` below are its keys.

| Key | Meaning | Default |
|---|---|---|
| `bugzilla_login` | The user's Bugzilla account, added to CC | required |
| `main_target` | `name` and `pattern` (regex) of the port whose bugs are also tagged | required |
| `author_emails` | Addresses that identify the user's commits | required |
| `author_name` | Regex that also identifies the user's commits, by author name | none |
| `other_targets` | Port name -> regex; these bugs get CC only | none |
| `tag` | Personal Bugzilla tag for main target bugs | `weekly` |
| `bugzilla_url` | Bugzilla base URL | `https://gcc.gnu.org/bugzilla` |
| `api_key_file` | Bugzilla API key, mode 600, kept out of git | `~/.config/gcc-bugzilla-apikey` |
| `gcc_repo` | GCC clone whose `origin` is upstream, used to resolve commits | `~/src/gcc` |
| `anon_fetch_url` | Anonymous URL of the same repo, for unattended runs | needed for unattended runs |
| `closed_statuses` | Bugs in these statuses are never reported | `RESOLVED`, `VERIFIED`, `CLOSED` |
| `first_run_days` | How far back the first run looks | `7` |
| `exclude_file` | Bug ids to ignore | `~/.config/gcc-bug-scan/exclude` |
| `state_file` | Time of the last run | `~/.local/state/gcc-bug-scan/last-run` |
| `report_dir`, `mbox` | Where `run-daily.sh` writes and delivers reports | needed for unattended runs |

If `config.json` is missing or lacks a required key, the script stops and names it: tell the user, and don't guess values.

## Steps

1. **Update the repo used to resolve hashes.** Run `git -C <gcc_repo> fetch origin`. Only fetch: never pull, merge, checkout or reset in that tree. If the fetch fails (for example because the SSH key isn't loaded in the agent), tell the user and stop.

   **Unattended (scheduled) runs** don't have the SSH key, so instead fetch anonymously over HTTPS into the same refs:
   `git -C <gcc_repo> fetch -q --tags <anon_fetch_url> '+refs/heads/*:refs/remotes/origin/*'`
   In an unattended run, don't ask questions; do every step and put problems in the report.

2. **Collect activity.** Run `python3 -I ~/.claude/skills/gcc-bug-scan/scripts/bugscan.py`, which prints JSON. It:
   - lists gcc bugs whose `last_change_time` is after the last run (`first_run_days` back on the first run; `--since <ISO>` overrides);
   - for each, fetches comments added since then and summary changes, and skips bugs whose only changes are other fields (CC, status, etc.);
   - keeps bugs whose summary, Target field, new comments or summary changes match `main_target` (`main_target_snippets`) or one of `other_targets` (`other_target_snippets`), or cite a commit by the user (`author_commits`). Commits are cited as a plain SHA or `rNN-NNNN[-gHASH]`; only the commits actually cited are looked up, and a bare `rNN-NNNN` is converted with `<gcc_repo>/contrib/git-undescr.sh`, never by walking history.

   Bugs listed in `<exclude_file>` (one id per line, `#` comments) are dropped before anything else and are never reported or updated. Bugs whose current status is in `closed_statuses` are dropped the same way: a closed bug is never reported, and a reopened one is reported again. When the user asks to exclude a bug, add a line there with a short comment and the date.

   The script authenticates with the user's Bugzilla API key from `<api_key_file>` (or `$GCC_BUGZILLA_API_KEY`). If it reports a missing key or an HTML/Anubis response, tell the user and stop. Never try to get around Anubis.

3. **Judge the candidates.** For each match with `main_target_snippets`, read the snippets (and the summary/target) and decide whether the bug actually involves that port. Drop incidental mentions, e.g. a long list of targets where it is one of many unaffected ones, or the pattern matching inside an unrelated word. When unsure, keep it. Judge `other_target_snippets` the same way: keep a bug only if it's reported against or actually affects that port, not if the port merely appears in a list.

   For `author_commits`, read each commit's `contexts` (the text around every citation) and keep the match only if the commit is cited as the **triggering event**: the bug is blamed on it ("since rNN-NNNN", "started with", "bisected to", "caused by", "first bad commit"). Drop it when the commit is only the version tested ("still present on trunk (<hash>)", "gcc version 17.0.0 ... (<hash>)", `--with-pkgversion=`), a bisect endpoint or the good revision just before the blamed one, or the commit that fixes the bug. When the context is ambiguous, keep it. A bug dropped here can still be kept for its target.

4. **Report** a summary list, nothing more. The headings come from `main_target` and `other_targets`; with the current config:

   ```
   **RISC-V**
   - [PR 127503](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=127503) RISC-V bootstrap bug found using --with-cpu

   **Your commits**
   - [PR 123456](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=123456) <title>

   **Other ports (h8, v850, mn103, hppa, m68k)**
   - [PR 123457](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=123457) <title> (m68k)
   ```

   Use the current title. A bug matching more than one category goes in each. If a section is empty, write "none". Put one line at the end giving the time window scanned.

5. **Update the bugs.** Using the judged lists from step 3:
   - CC the user (`<bugzilla_login>`) on every bug in any list (main target, "Your commits", or other ports).
   - Add the personal tag `<tag>` to every bug in the main target list only. Other-port bugs get CC only, no tag.

   Run `python3 -I ~/.claude/skills/gcc-bug-scan/scripts/bugscan.py --cc <ids...> --tag <ids...>`. It checks each bug's reporter, CC list and tags first; it doesn't CC the user on bugs they reported, and skips anything already present, then prints one line per bug (e.g. `PR 129226: added to CC, tagged weekly`). Report those lines briefly after the summary list. If an update fails, say which and don't advance the state.

6. **Advance the state** only after the report has been printed and the updates are done: `python3 -I ~/.claude/skills/gcc-bug-scan/scripts/bugscan.py --commit-state <now>`, where `<now>` is the `now` value from step 2's JSON. If anything failed, don't advance it, so the next run covers the same window again.
