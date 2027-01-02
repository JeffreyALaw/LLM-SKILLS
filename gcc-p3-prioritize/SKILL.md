---
name: gcc-p3-prioritize
description: Query and classify open P3 regressions for the GCC release under development (set in config.json) in GCC Bugzilla into P1, P2, P4, or P5 based on GCC bug management policy and that release's criteria. Use when prioritizing P3 regressions or running triage batches.
---

# GCC P3 Regression Prioritization

The user is a GCC expert: keep output terse. Never modify Bugzilla unless explicitly asked.

Scope: **open P3 regressions for GCC N** only (all inputs are regressions), where N is `release` in `config.json`. Below, N is that number and N-1 the previous release.

## Configuration

Everything specific to the user is in `config.json` next to this file (scripts take `--config FILE` to override it). Read it before the first run of a session.

| Key | Meaning | Default |
|---|---|---|
| `release` | GCC release under development (N) | required |
| `bugzilla_url` | Bugzilla base URL | `https://gcc.gnu.org/bugzilla` |
| `api_key_file` | Bugzilla API key, mode 600; skipped if the file is absent | `~/.config/gcc-bugzilla-apikey` |
| `user`, `imap_host` | IMAP login and server (IMAPS), for mailing reports | required for mail |
| `imap_port` | | 993 |
| `password_file` | File holding the IMAP password, mode 600, kept out of git | required for mail |
| `mail_folder` | IMAP folder reports are appended to; created if missing | `gcc-p3-prioritize` |
| `mail_to` | Address shown in the reports' `To:` | `user` |

If `config.json` is missing or lacks `release`, or lacks a mail key when mailing is asked for, the scripts stop and name what is missing: tell the user, and don't guess values.

## 1. Querying Bugzilla

Use the Bugzilla REST API (`<bugzilla_url>/rest/bug`). If `api_key_file` exists, pass its contents via the `X-BUGZILLA-API-KEY` header.

Default query parameters:
- `priority=P3`
- `bug_status`: `UNCONFIRMED`, `NEW`, `ASSIGNED`, `WAITING`, `REOPENED`
- `short_desc=N Regression]` with `short_desc_type=substring` (case-insensitive; matches both `[N Regression]` and `[N-3/N-2/N-1/N Regression]`)
- `include_fields=id,summary,component,target_milestone,severity,priority,status,keywords,cf_known_to_fail,cf_known_to_work,creation_time,last_change_time,target,host,build`
- Page with `limit=` / `offset=`, default `order=bug_id DESC`.

Always fetch comments (`/rest/bug/<id>/comment`) for each PR in the batch. Keywords and target fields are often incomplete; inspect comments to verify:
- Actual bug class (`wrong-code`, `ice-on-valid-code`, `rejects-valid`, `ice-checking`, `error-recovery`, `missed-optimization`, etc.)
- Whether an ICE only triggers with `--enable-checking`
- Target architecture and options, and whether the root cause is target-specific or generic (`middle-end`, `tree-optimization`, `rtl-optimization`, frontends)
- **New in GCC N or older**: whether the regression was already present in a prior release (regression marker lists an older version, e.g. `[N-1/N Regression]`; `cf_known_to_fail` names a released version; or a bisect/comment puts the cause before the GCC N-1 branch point). The filing date is irrelevant: a bug introduced in an older release is not new, however recently it was filed
- **Testcase provenance**: whether the testcase looks like real / natural user code vs. fuzzer-generated or contrived/synthetic edge cases
- **Duplicates**: check comments for `has been marked as a duplicate of this bug` — multiple reports indicate higher real-world frequency

## 2. Classification Rules

Follow the shared rules in [../gcc-common/p3-rules.md](../gcc-common/p3-rules.md)
(read it before classifying a batch).

## 3. Output Format

- **Default: batch and mail, no questions.** Analyze every PR the query returns, then mail the reports (section 4: one per PR, except one shared report for multi-release P2s) without asking the user to confirm each one. Every report contains the PR link, the recommended priority with its rationale, and the click-to-apply update link. Reply at the end with counts per priority, plus any PRs that couldn't be judged or mailed.
- **Interactive triage (only when the user asks for it):** walk through PRs one at a time, waiting for `"next"`. Show the header `<k>/<total> — [PR <id>](<bugzilla_url>/show_bug.cgi?id=<id>)`, summary, status / component / milestone, keywords, known to work / fail, concise details, testcase provenance, and **Proposed:** priority + 1-sentence rationale.
- **Batch summary table (when requested):** `PR | Summary | Branches | Target / Tier | Category | Proposed | Rationale`.

## 4. Mailing Reports & Update Links

Write the verdicts to a JSONL file and run `python3 <this skill's directory>/scripts/send-reports.py <verdicts.jsonl>` (format in its docstring; `--dry-run` previews). It builds the links and does everything below.

- **Multi-release P2s (user, 2027-01-02):** all PRs going P3 -> P2 whose summary marks more than one release (`[16/17 Regression]`) go into **one report with one update link** that changes them all (`process_bug.cgi?id_<pr>=1&...&priority=P2`). That link has no `delta_ts`, so no mid-air collision check.
- **Everything else:** one report per PR, as described below.

To deliver a single plain-text email by hand: `python3 ../gcc-common/imap-append.py --config config.json --from-name gcc-p3-prioritize "<subject>" <body-file>` (from this skill's directory; `--flush` and `--check` take the same two options). Append only: never edit or delete delivered mail; corrections are new messages. Exit 75 means the report is queued in `~/.local/share/gcc-p3-prioritize/outbox`: run `--flush` later, and tell the user if it keeps failing. `--check` tests the login and folder.

- **Update link:** `python3 ../gcc-common/bz-link.py --config config.json --url-only --set <pr> priority=<P1|P2|P4|P5>`, run right before writing each report (it re-fetches `last_change_time` for `delta_ts`). Except for the shared multi-release P2 report, one link per PR; never `buglist.cgi?...&tweak=1`. Clicking it opens Bugzilla's *"Suspicious Action"* confirmation page and changes nothing until the user presses *"Yes, Confirm Changes"*; `delta_ts` catches mid-air collisions.
- **Subject:** `[gcc-p3-prioritize] PR <id> -> <P1|P2|P4|P5>: <exact PR summary>` (always copy summary from Bugzilla API output, never from memory).
- **Body:**
  - `PR <id>: <bugzilla_url>/show_bug.cgi?id=<id>`
  - `Priority: P3 -> <P1|P2|P4|P5>`
  - `Update link:` followed by the `gcc-common/bz-link.py` URL on its own line
  - `Summary`, `Status / Component / Target Milestone / Severity`, `Keywords`, `Known to work / Known to fail`
  - `Testcase provenance`, `Details`, `Rationale`
