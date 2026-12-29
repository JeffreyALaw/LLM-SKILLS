---
name: gcc-patchwork-maintenance
description: Maintenance tasks on the GCC project in Patchwork (patchwork.sourceware.org/project/gcc). Instance, project and token location come from config.json in the skill directory. Use when the user asks to clean up, update or maintain GCC patches in Patchwork.
---

# gcc-patchwork-maintenance

## Configuration

Everything specific to the user is in `config.json` next to this file (scripts take `--config FILE` to override it). Read it before the first run of a session.

| Key | Meaning | Example |
|---|---|---|
| `patchwork_url` | Patchwork instance | `https://patchwork.sourceware.org` |
| `project` | Patchwork project link name | `gcc` |
| `subject_terms` | Only patches whose subject contains one of these, case-insensitive | `["RISC-V", "RISCV"]` |
| `action_states` | Only patches in these state slugs (still need action) | `["new", "under-review", "accepted", "changes-requested"]` |
| `gcc_repo` | GCC clone used to check what is committed | `~/test/gcc` |
| `gcc_branch` | Ref that counts as committed | `origin/master` |
| `max_age_months` | Ignore patches submitted longer ago than this; older ones are not worth the time | `6` |
| `sashiko_since` | Task 5 skips patches submitted before this date (Sashiko went online then) | `2026-10-15` |
| `delegate_buckets` | Ordered delegate buckets: `name`, `delegate` (Patchwork username), optional case-insensitive `subject` and `files` regexes, `files_match` `any` or `all`; a bucket with no regex is the default | see config.json |
| `token_file` | REST API token, mode 600, bare token on one line; needed only for changes, reads are anonymous | `~/.pwclientrc` |

If `config.json` is missing or lacks a key, the scripts stop and name what is missing: tell the user, and don't guess values.

Never print the token or the token file's contents. Send it only as `Authorization: Token <token>` to `patchwork_url`.

## Reporting

Patch ids mean nothing to the user. Always name a patch by its subject and its series name (the series' cover-letter title, or "no series" if there is none); never by id alone. Group patches of one series under the series name. Ids may appear only in script output and files.

## Patch selection

Every task works only on non-archived patches submitted within the last `max_age_months`, in project `project` whose subject matches `subject_terms` and whose state is in `action_states`. `scripts/list.py` prints them as TSV (`id state date subject series`) with the count on stderr; `--state SLUG` (repeatable) and `--all` (include archived) override the defaults. Shared helpers are in `scripts/pw.py`.

State slugs on this instance: new, under-review, accepted, rejected, rfc, not-applicable, changes-requested, failed-ci, superseded, deferred, committed, dropped, dco-or-assignment-missing. Here "accepted" means approved but not yet committed; "committed" is a separate state.

## Changing state

`scripts/set_state.py [--archive] <state-slug> <id>...` prints the new state and archived flag per patch, and `scripts/set_delegate.py <username> <id>...` prints the new delegate per patch. Change only patches the user has approved. Exception: task 5 posts Sashiko checks without per-patch approval.

## Tasks

### 1. Superseded check (run first)

Older posts of a patch must be marked Superseded before the committed check, so the committed check only looks at the newest post. `scripts/superseded.py` (read-only) finds action-state patches for which a newer post exists from the same submitter with the same subject after `[...]` prefixes are stripped. The newer post may be in any state, including committed. It prints each old patch with the newer one.

Then show the user every subsumed patch, each with the patch that subsumed it, by subject and series (and the newer patch's state):

- **<old subject>** (series "<old series>") → subsumed by **<new subject>** (series "<new series>"), <new state>

Then ask whether to mark the subsumed patches Superseded. Mark only after they say yes, with `scripts/set_state.py superseded <id>...`, and only the ones they approve.

### 2. Committed check

First `git -C <gcc_repo> fetch origin` (never pull, never touch the worktree). If ssh is refused, fetch anonymously instead: `git fetch https://gcc.gnu.org/git/gcc.git master:refs/remotes/origin/master`. Then run `scripts/committed.py` (optional patch ids limit it). It applies each patch's diff against a throwaway index built from `gcc_branch` and prints TSV `id verdict state date subject series commits`:

- `committed`: diff applies in reverse to `gcc_branch`
- `subject`: a `gcc_branch` commit dated on or after the patch has the same subject, ignoring `[...]` prefixes
- `open`: diff applies forward and no subject matches
- `unknown`: neither applies (conflicts or an empty diff) and no subject matches

Then show the user the patches with verdict `committed`, each with the commit that has it, by subject and series:

- **<patch subject>** (series "<series>") → <short hash> "<commit subject>"

Show `subject` verdicts as a separate list in the same form, marked as subject matches only (the diff did not reverse-apply, so the committed version may differ). Do not show `open` or `unknown` ones unless asked.

Then ask whether to mark them Committed. Mark only after they say yes, with `scripts/set_state.py committed <id>...`, and only the ones they approve.

A backport patch (`[13-backport]` and similar) that applies in reverse to master is not proof it is on the release branch.

### 3. Replies check

Run after the committed check. `scripts/replies.py` (read-only) prints the discussion of each selected patch not already accepted: replies to the patch and to its series cover letter, oldest first, each with author (marked `(submitter)` for the patch author), date and the unquoted lines up to the signature. By default it prints only patches with a reply not yet judged (all their replies, new ones marked `[new]`); `--all` prints every patch with replies.

Read each thread and judge the reviewers' intent (user, 2026-12-22: Claude judges intent, no regexes):

- **approved**: a reviewer (not the submitter) approves the patch for trunk, however worded ("So OK for the trunk, but ...", "OK with that change", "LGTM", Reviewed-by/Acked-by). "OK for trunk?" from anyone is a question, not an approval. A conditional OK ("OK with the nit fixed") still counts as approved.
- **changes requested**: a reviewer asks for changes or a new version, or reports a problem (breaks the build, regressions, wrong code), with no later approval; the submitter saying a new version is coming counts too.
- **nothing actionable**: anything else (questions, discussion, pings).

A later reply outweighs an earlier one. Show the user the approved patches, then the changes-requested ones, by subject and series, each with the reviewer and the deciding line:

- **<patch subject>** (series "<series>"): <reviewer>: "<line>"

Then ask whether to mark them: approved → `scripts/set_state.py --archive accepted <id>...` (also archived so we focus on patches that need reviewer attention; user, 2026-12-28); changes requested → `scripts/set_state.py --archive changes-requested <id>...` (also archived so they drop out of later runs; skip patches already in changes-requested). Mark only after they say yes, and only the ones they approve. After the user has decided, record every printed patch as judged with `scripts/replies.py --seen <id>...`, so later runs show only patches with new replies.

### 4. Delegates

`scripts/delegates.py` (read-only) proposes a delegate for each selected patch that has none. Only patches with no delegate are evaluated: patches that already have one are not looked at, reported or changed. If someone has approved the patch (e.g. in Task 3), propose the approver as the delegate if they have a Patchwork account, overriding the bucket match (user, 2026-12-28). Otherwise, buckets come from `delegate_buckets`, in order, first match wins. A bucket matches when its `subject` regex matches the subject, or its `files` regex matches any changed file (`files_match: any`) or every changed file, ChangeLogs and docs ignored (`files_match: all`). Current buckets:

- **ascalon** → bergner: Ascalon cost model (subject mentions ascalon, or touches `tt-ascalon*`)
- **abi** → kitoc: multilib or ABI
- **vector** → rdapp: strictly vector
- **scalar** → JeffreyALaw: everything else

It prints TSV `id bucket delegate reason subject series`. Show the user the proposed changes grouped by delegate, each patch by subject and series with the reason:

- **<delegate>**: **<patch subject>** (series "<series>"), <reason>

Then ask for OK. Set only after they say yes, with `scripts/set_delegate.py <username> <id>...`, and only the ones they approve, with any bucket changes they ask for.

### 5. Sashiko checks

`scripts/sashiko_checks.py --post` adds a public Patchwork check with context `sashiko` to every selected patch that has none yet (user, 2026-12-22: public checks are fine; no per-patch approval needed). Patches submitted before `sashiko_since` are skipped without a lookup (user, 2026-12-23: Sashiko went online mid-October). Patches that already have a `sashiko` check are never touched, so runs after the first are incremental. It looks up the Sashiko patchset by the patch's own Message-ID, one request per patch without a check (runs are daily or weekly, so this stays small), and posts:

- clean → `success`, "no findings"
- low or medium → `warning`, high or critical → `fail`, with "findings: <n> <severity>, ..."
- the check links `https://gcc.sashiko.dev/#/patchset/<root Message-ID>`

Reviews not finished yet (`pending`) and patches Sashiko doesn't know (`unknown`) get no check; a later run picks them up. Missing some is fine. Sashiko rate-limits hard: requests are 2 s apart with backoff on 429; don't shorten that. Without `--post` it only reports.

It prints TSV `id action state description subject series` (action `post`, `has`, `pending`, `unknown`) and counts on stderr. Report to the user only the counts and the posted patches, by subject and series, with state:

- **<patch subject>** (series "<series>"): <state>, <description>
