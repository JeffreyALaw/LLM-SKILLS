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

Reference: [management.html](https://gcc.gnu.org/bugs/management.html), [describekeywords.cgi](https://gcc.gnu.org/bugzilla/describekeywords.cgi), GCC N release criteria (`https://gcc.gnu.org/gcc-N/criteria.html`).

Evaluate in order:

### Step 1: Release-build visibility & niche optional passes → **P4** (with IR-corruption exception)
Assign **P4** if users will not see the regression in release builds **and** it does not indicate latent miscompilation/corruption, OR if it is specific to **selective scheduling** (`-fselective-scheduling*`, `sel-sched`) or **Graphite** (`-fgraphite*`, `-floop-nest-optimize`, `-floop-parallelize-all`):
- `error-recovery` (`ice-on-invalid-code` after a sensible error message; replaced by `"confused by earlier errors, bailing out"` in release builds)
- `ice-checking` or `rtl-checking` (ICE only with checking enabled) **only when the check is benign** (e.g. over-strict assertion, profile/debug metadata check, or harmless invariant).
- **Selective scheduling / Graphite** regressions → **P4**.
- **Exception — do NOT auto-demote `ice-checking` to P4** when the failure signals genuine internal IR/compiler corruption or memory-safety bugs that can cause silent `wrong-code` or crashes in release builds (e.g., `verify_ssa` dominance violations, unshared-tree/operand-sharing corruption, **dangling pointers / use-after-free / out-of-bounds / memory or GC corruption**, CFG corruption, or comments/commits noting miscompilation). Classify those under Step 3 (**P1** or **P2**).

### Step 2: Target platform tier
The lists below are from the GCC 17 criteria page. For another N, take them from `gcc-N/criteria.html` instead.
- **Primary**: `aarch64-none-linux-gnu`, `arm-linux-gnueabi`, `i686-pc-linux-gnu`, `powerpc64-unknown-linux-gnu`, `powerpc64le-unknown-linux-gnu`, `sparc-sun-solaris2.11`, `x86_64-pc-linux-gnu`, `x86_64-unknown-freebsd`
- **Secondary**: `aarch64-elf`, `i686-apple-darwin`, `x86_64-pc-cygwin`, `i686-w64-mingw32`, `x86_64-w64-mingw32`, `s390x-linux-gnu`, `mips64-linux-gnu`
- **Tertiary**: everything else (e.g., RISC-V, Alpha, AVR, MSP430, LoongArch, etc.)

If the bug is **target-specific** to a **tertiary** target (backend/target code, e.g. Alpha BWX, RISC-V RVV costing):
- Important (`wrong-code`, `rejects-valid`, `ice-on-valid-code`, `bootstrap`/`build`, `assemble-failure`, `link-failure`, and real performance / `missed-optimization` regressions) → **P4**
- Minor only (bogus/minor `diagnostic`, pure `testsuite-fail` / test-infrastructure issues, `documentation`, trivial `accepts-invalid` / `wrong-debug` / cosmetic issues, or **fuzzer/LLM-discovered bugs unlikely to affect real user code**) → **P5**

If a bug was observed on a tertiary target **but looks like a generic compiler bug** (`middle-end`, `tree-optimization`, `rtl-optimization`, frontends — e.g. bisected to a generic pass commit), do **not** demote it to P4/P5; classify it under Step 3 as a generic/primary-platform bug.

### Step 3: New-in-N, provenance & impact (Generic / Primary / Secondary targets)
- **New-bugs-only rule** (maintainer decision, 2026-12-22): only regressions **new in GCC N** can be **P1**. If the bug was already present in any prior release (a regression marker naming an older version, `cf_known_to_fail` naming a released version, or bisected to before the GCC N-1 branch point), it cannot be **P1**; cap at **P2**. The filing date does not matter. If the marker says `[N Regression]` but comments or known-to-fail show an older release fails, it is not new.
- **P1** (release blocker — only regressions new in GCC N):
  - `wrong-code`, `rejects-valid`, `ice-on-valid-code`, `bootstrap`/`build` failure, `assemble-failure`, or `link-failure` on a **primary** platform (or generic pass) without substantial mitigating factors (especially C, C++, `libstdc++`, and real/natural user code at standard `-O2`/`-O3`).
  - Bootstrap or `libstdc++` build failure on a **secondary** platform.
- **P2** (important, non-blocking):
  - Any regression already present in a prior release.
  - ICEs on niche constructs (e.g. `setjmp`/abnormal edges) or fuzzer/contrived edge cases, or API/intrinsic issues already present in prior releases.
  - `accepts-invalid`, `ice-on-invalid-code` (without `error-recovery`), `missed-optimization`, `diagnostic`, `wrong-debug`, `compile-time-hog`, `memory-hog`, **OpenMP / OpenACC / `libgomp`** regressions (important, but generally non-blocking), non-C/C++ frontends, or non-bootstrap secondary-target regressions.
  - *Caveat*: Flag severe real-world `missed-optimization` / `compile-time-hog` / `memory-hog` regressions as borderline P1/P2 for release-manager judgment.
- **Non-C/C++ language cap:** Bugs specific to non-C/C++ languages (`modula2`, `algol68`, `ada`, `rust`, `d`, `go`, `cobol`, `fortran`, `objc`/`objc++` and their runtime libraries) are **never P1** (even with duplicates or build failures) — cap at **P2** (or **P4** if tertiary/benign checking).
- **Duplicates bump:** If a PR has duplicates (`Bug N has been marked as a duplicate of this bug`), it is hitting users more frequently in the wild — bump priority up a tier (**P4 → P2**, or **P2 → P1** when eligible and not capped by the new-bugs-only, tertiary-only, or non-C/C++ language rules).

### Step 4: Age demotion (applied last, to every result)
- **Old bugs** (maintainer decision, 2026-12-22): if `creation_time` is more than 7 years before today, demote one tier: **P1 → P2**, **P2 → P4**, **P4 → P5** (P5 stays P5). Filed long ago with no meaningful action means it is not very important. Apply after Steps 1-3 and the duplicates bump, and say "age: filed YYYY-MM-DD" in the rationale.

## 3. Output Format

- **Default: batch and mail, no questions.** Analyze every PR the query returns, then mail one report per PR (section 4) without asking the user to confirm each one. Every report contains the PR link, the recommended priority with its rationale, and the click-to-apply update link. Reply at the end with counts per priority, plus any PRs that couldn't be judged or mailed.
- **Interactive triage (only when the user asks for it):** walk through PRs one at a time, waiting for `"next"`. Show the header `<k>/<total> — [PR <id>](<bugzilla_url>/show_bug.cgi?id=<id>)`, summary, status / component / milestone, keywords, known to work / fail, concise details, testcase provenance, and **Proposed:** priority + 1-sentence rationale.
- **Batch summary table (when requested):** `PR | Summary | Branches | Target / Tier | Category | Proposed | Rationale`.

## 4. Mailing Reports & Update Links

Deliver one plain-text email per PR with `python3 -I <this skill's directory>/scripts/imap-append.py "<subject>" <body-file>`. Append only: never edit or delete delivered mail; corrections are new messages. Exit 75 means the report is queued in `~/.local/share/gcc-p3-prioritize/outbox`: run `--flush` later, and tell the user if it keeps failing. `--check` tests the login and folder.

- **Update link:** `python3 -I <this skill's directory>/scripts/bz-link.py <pr> <P1|P2|P4|P5>`, run right before writing each report (it re-fetches `last_change_time` for `delta_ts`). Always one link per PR, never `buglist.cgi?...&tweak=1`. Clicking it opens Bugzilla's *"Suspicious Action"* confirmation page and changes nothing until the user presses *"Yes, Confirm Changes"*; `delta_ts` catches mid-air collisions.
- **Subject:** `[gcc-p3-prioritize] PR <id> -> <P1|P2|P4|P5>: <exact PR summary>` (always copy summary from Bugzilla API output, never from memory).
- **Body:**
  - `PR <id>: <bugzilla_url>/show_bug.cgi?id=<id>`
  - `Priority: P3 -> <P1|P2|P4|P5>`
  - `Update link:` followed by the `bz-link.py` URL on its own line
  - `Summary`, `Status / Component / Target Milestone / Severity`, `Keywords`, `Known to work / Known to fail`
  - `Testcase provenance`, `Details`, `Rationale`
