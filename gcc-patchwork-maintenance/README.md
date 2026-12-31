# gcc-patchwork-maintenance

Maintenance tasks for the GCC project in [Patchwork](https://patchwork.sourceware.org/project/gcc):
- marking superseded and committed patches
- recording review outcomes
- assigning delegates
- posting Sashiko review results as Patchwork checks

Every state or delegate change is shown to you first and made only after you approve it. The one exception is the Sashiko checks, which are posted without per-patch approval.

## Usage

```
/gcc-patchwork-maintenance
/gcc-patchwork-maintenance committed check
/gcc-patchwork-maintenance delegates
```

Patches are always named by subject and series, never by id alone.

## Patch selection

Every task works on the same set of patches:
- not archived
- in project `project`
- subject matches `subject_terms`
- state in `action_states`
- submitted within `max_age_months`

`scripts/list.py` prints this set.

## Tasks

| # | Task | What it does | Change, after approval |
|---|------|--------------|------------------------|
| 1 | Superseded (run first) | Finds older posts of the same patch from the same submitter | `superseded` |
| 2 | Committed | Checks each diff against `gcc_branch` | `committed` |
| 3 | Replies | Claude reads review threads and judges intent | `accepted` or `changes-requested`, archived |
| 4 | Delegates | Proposes a delegate for patches that have none | set delegate |
| 5 | Sashiko checks | Posts a `sashiko` check with the review result | none needed |

### 1. Superseded

`scripts/superseded.py` finds patches for which a newer post exists from the same submitter, with the same subject once `[...]` prefixes are stripped. The newer post may be in any state. This task runs first, so the committed check only looks at the newest post.

### 2. Committed

First fetches `gcc_repo`. It never pulls or touches the worktree. `scripts/committed.py` then applies each diff against a throwaway index built from `gcc_branch`:

| Verdict | Meaning |
|---------|---------|
| `committed` | Diff applies in reverse |
| `subject` | A commit since the patch date has the same subject (the committed version may differ) |
| `open` | Diff applies forward, no subject match |
| `unknown` | Neither applies, no subject match |

A backport patch that reverse-applies to master is not proof that it is on the release branch.

### 3. Replies

`scripts/replies.py` prints the review discussion of each patch that isn't already accepted, and Claude judges the reviewers' intent:

| Judgment | Meaning |
|----------|---------|
| approved | A reviewer other than the submitter approves for trunk, including conditional OKs, LGTM and Reviewed-by/Acked-by. "OK for trunk?" is a question, not an approval |
| changes requested | A reviewer asks for changes or reports a problem with no later approval, or the submitter says a new version is coming |
| nothing actionable | Anything else |

A later reply outweighs an earlier one. Judged replies are recorded with `--seen`, so later runs show only patches with new replies.

### 4. Delegates

`scripts/delegates.py` proposes a delegate for each patch that has none.
- If the patch was approved, the approver is proposed when they have a Patchwork account.
- Otherwise the first matching bucket in `delegate_buckets` wins. A bucket matches on a `subject` regex, or on a `files` regex against any or all changed files.

### 5. Sashiko checks

`scripts/sashiko_checks.py --post` looks up each patch's Sashiko review by Message-ID and posts a public check that links to the review:

| Sashiko result | Check state |
|----------------|-------------|
| clean | `success` |
| low or medium findings | `warning` |
| high or critical findings | `fail` |

Details:
- **Existing checks:** never touched, so runs are incremental.
- **Pending or unknown reviews:** get no check yet. A later run picks them up.
- **Old patches:** those submitted before `sashiko_since` are skipped.
- **Rate limits:** requests are 2 s apart and back off on HTTP 429.
- **Report only:** without `--post`, nothing is posted.

## Configuration

| Key | Meaning | Example |
|-----|---------|---------|
| `patchwork_url` | Patchwork instance | `https://patchwork.sourceware.org` |
| `project` | Patchwork project link name | `gcc` |
| `subject_terms` | Subject must contain one of these, case-insensitive | `["RISC-V", "RISCV"]` |
| `action_states` | State slugs that still need action | `["new", "under-review", "accepted", "changes-requested"]` |
| `gcc_repo` | GCC clone used for the committed check | `~/test/gcc` |
| `gcc_branch` | Ref that counts as committed | `origin/master` |
| `max_age_months` | Ignore patches older than this | `6` |
| `sashiko_since` | Skip Sashiko lookups for patches submitted before this date | `2026-10-15` |
| `delegate_buckets` | Ordered delegate rules: `name`, `delegate`, optional `subject` and `files` regexes, `files_match` (`any` or `all`) | see `config.json` |
| `token_file` | REST API token, mode 600; needed only for changes | `~/.pwclientrc` |

On this instance, `accepted` means approved but not yet committed. `committed` is a separate state.

## Files

| Path | Purpose |
|------|---------|
| `SKILL.md` | Skill definition and procedure |
| `config.json` | Instance, project, filters, delegate buckets and token location |
| `scripts/list.py` | Prints the selected patches |
| `scripts/superseded.py` | Task 1: finds superseded patches |
| `scripts/committed.py` | Task 2: checks what is already committed |
| `scripts/replies.py` | Task 3: prints review threads for judging |
| `scripts/delegates.py` | Task 4: proposes delegates |
| `scripts/sashiko_checks.py` | Task 5: posts Sashiko checks |
| `scripts/set_state.py` | Sets patch state (`--archive` also archives) |
| `scripts/set_delegate.py` | Sets patch delegate |
| `scripts/pw.py` | Shared Patchwork REST helpers |
