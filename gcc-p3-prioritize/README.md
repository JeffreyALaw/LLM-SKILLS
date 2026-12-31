# gcc-p3-prioritize

Classifies open P3 regressions for the GCC release under development as P1, P2, P4 or P5. It follows GCC's bug management policy and that release's criteria, and mails one report per PR with a link that applies the change in one click.

It never modifies Bugzilla itself. Every change goes through the link, which needs the user to confirm it.

## Usage

| Mode | When | Example |
|------|------|---------|
| Batch (default) | Classify everything the query returns and mail each report | `/gcc-p3-prioritize` |
| Interactive | Walk through PRs one at a time, waiting for `next` | `/gcc-p3-prioritize interactively` |
| Summary table | On request, a table of all proposals | `/gcc-p3-prioritize with a summary table` |

At the end of a batch run, it replies with counts per priority, plus any PRs it couldn't judge or mail.

## How it works

1. **Configuration:** reads `config.json`. The release number N is the `release` key.
2. **Query:** `scripts/fetch.py` uses the Bugzilla REST API to find open P3 bugs whose summary contains `N Regression]`. It writes one digest per PR, with the bug's fields and trimmed comments, and lists the PRs not yet mailed.
3. **Read:** `scripts/show.py` prints the digests in short form. It drops release-retarget boilerplate and shortens commit-bot comments.
4. **Verify from comments:** keywords and target fields are often incomplete, so the comments are checked for:
   - the real bug class
   - checking-only ICEs
   - the target, and whether the root cause is target-specific or generic
   - whether the bug is new in GCC N
   - where the testcase came from
   - duplicates
5. **Classify:** applies the shared rules in [`gcc-common/p3-rules.md`](../gcc-common/p3-rules.md) (steps below).
6. **Mail:** `scripts/send-reports.py` re-fetches each bug and skips it if it is no longer P3. It then builds the update link, mails one report per PR, and records each one in `run/sent.txt`.

## Classification rules

The rules are evaluated in order. The full text is in [`gcc-common/p3-rules.md`](../gcc-common/p3-rules.md).

| Step | Rule | Result |
|------|------|--------|
| 1 | Not visible in release builds: `error-recovery`, or a benign checking-only ICE | P4 |
| 1 | Selective scheduling or Graphite only | P4 |
| 1 | Exception: a checking ICE that signals real IR or memory corruption | go to step 3 |
| 2 | Tertiary-target-specific, important class | P4 |
| 2 | Tertiary-target-specific, minor class or fuzzer-found | P5 |
| 2 | Seen on a tertiary target but a generic bug | go to step 3 |
| 3 | New in GCC N: wrong-code, rejects-valid, ICE on valid code, or build failure on a primary or generic target | P1 |
| 3 | New in GCC N: bootstrap or `libstdc++` build failure on a secondary target | P1 |
| 3 | Already in a prior release; niche, contrived or fuzzer ICEs; accepts-invalid, missed-optimization, diagnostic, compile-time or memory hogs; OpenMP/OpenACC | P2 |
| 3 | Non-C/C++ languages: never P1 | max P2 |
| 3 | Has duplicates | up one tier, within the caps |
| 4 | Filed more than 7 years ago | down one tier |

A bug is "new in GCC N" only if no prior release fails. That is judged from the regression marker, `cf_known_to_fail`, or bisection. The filing date doesn't count.

Platform tiers come from `https://gcc.gnu.org/gcc-N/criteria.html`.

## Report format

Subject: `[gcc-p3-prioritize] PR <id> -> <P1|P2|P4|P5>: <exact PR summary>`

Body fields:
- PR link
- `Priority: P3 -> Pn`
- update link
- Summary
- Status / Component / Target Milestone / Severity
- Keywords
- Known to work / Known to fail
- Testcase provenance
- Details
- Rationale

## Update links

`scripts/bz-link.py <pr> <P1|P2|P4|P5>` builds one link per PR. Opening it shows Bugzilla's "Suspicious Action" page, and nothing changes until you press "Yes, Confirm Changes". The link includes `delta_ts`, so Bugzilla catches mid-air collisions.

## Mailing

Reports are appended to the IMAP folder named by `mail_folder` in `config.json`, using `scripts/imap-append.py`, a wrapper around `gcc-common/imap-append.py`.

Exit code 75 means the report was queued in `~/.local/share/gcc-p3-prioritize/outbox`. Send the queue later with `--flush`. `--check` tests the login and folder.

## Configuration

| Key | Meaning | Default |
|-----|---------|---------|
| `release` | GCC release under development (N) | required |
| `bugzilla_url` | Bugzilla base URL | `https://gcc.gnu.org/bugzilla` |
| `api_key_file` | Bugzilla API key, mode 600 | `~/.config/gcc-bugzilla-apikey` |
| `user`, `imap_host` | IMAP login and server | required for mail |
| `imap_port` | IMAP port | `993` |
| `password_file` | IMAP password file, mode 600 | required for mail |
| `mail_folder` | Folder that reports are appended to | `gcc-p3-prioritize` |
| `mail_to` | Address in the reports' `To:` header | `user` |

## Files

| Path | Purpose |
|------|---------|
| `SKILL.md` | Skill definition and procedure |
| `config.json` | Release, Bugzilla and mail settings |
| `scripts/fetch.py` | Queries Bugzilla and writes per-PR digests |
| `scripts/show.py` | Prints digests in short form |
| `scripts/send-reports.py` | Mails one report per verdict and records it as sent |
| `scripts/bz-link.py` | Builds a click-to-apply priority link |
| `scripts/imap-append.py` | Wrapper around the shared IMAP script |
| `scripts/config.py` | Config loader |
| `../gcc-common/p3-rules.md` | Classification rules, shared with `bug-triage` |
