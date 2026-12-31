# gcc-md-review

Finds bugs in GCC machine description (`.md`) files.

## Usage

| Mode | Input | Example |
|------|-------|---------|
| Audit | file, directory or backend name | `/gcc-md-review mn10300.md from the mn10300 port` |
| Patch review | diff or patch file | `/gcc-md-review path/to/patch.diff` |

In patch review mode, the skill reviews the changed hunks and the patterns they interact with, and checks whether the patch adds a test.

## How it works

1. **Container:** runs in the `gcc-mdreview` Docker container, using the GCC tree at `/home/jlaw/src/gcc`. See `references/container.md`.
2. **Context:** reads the target's other `.md` files, `<target>.cc`, `<target>.h` and `<target>-protos.h`. It also reads the "Structure Sharing Assumptions" section and the `subreg` entry of `gcc/doc/rtl.texi`, which it treats as the definitive rules.
3. **Lint:** `scripts/md_lint.py` lists candidates: operand numbering gaps, subreg uses, in-place RTL mutation, and pass-dependent state in conditions.
4. **Manual review:** checks each pattern against `references/checklist.md` (classes below).
5. **Failure scenario:** every candidate needs a concrete way it goes wrong. Without one, it is downgraded or dropped.
6. **Reproduction:** tries likely wrong-code or ICE findings with a cross compiler and a minimized testcase. See `references/reproduce.md`.
7. **Report and mail:** reports every finding and mails it, whether or not it was reproduced.

## Checklist classes

| # | Class |
|---|-------|
| 1 | Subregs |
| 2 | Modifying shared RTL |
| 3 | Operand numbering |
| 4 | Mode mismatches |
| 5 | Semantic equivalence of splits and output templates |
| 6 | Pass-dependent state in insn conditions |
| 7 | Provisional checks (early clobber, constraint/predicate agreement, undeclared side effects, etc.) |

## Severity

| Severity | Meaning |
|----------|---------|
| hard bug | Always-wrong class clearly present, or reproduced with a testcase |
| likely bug | Plausible scenario, but depends on unverified context |
| needs human review | Suspicious or subtle, no complete scenario |

## Report format

Each finding has these fields: file and line, pattern name, Class, Severity, Problem, Scenario, Fix, and Reproducer.

## Mailing

Each finding is mailed as one plain-text report to the `md-bugs` IMAP folder, using `gcc-common/imap-append.py`.

Subject: `[gcc-md-review] <target> <file>:<line> "<pattern>": <class> (<severity>)`

```bash
python3 -I ~/.claude/skills/gcc-common/imap-append.py \
  --config <skill-dir>/config.json \
  --from-name gcc-md-review "<subject>" <body-file>
```

Exit code 75 means the report was queued in `~/.local/share/gcc-md-review/outbox`. Send the queue later with `--flush`. `--check` tests the login and folder.

## Key rules

- False positives are the main failure mode. Lint output is a list of candidates, not findings.
- Sharing and subreg questions are judged by `rtl.texi`, never by how current callers behave.
- `reload_completed`, `reload_in_progress` and `lra_in_progress` are allowed in insn conditions.
- On targets that can select endianness, a pattern with an explicit `(subreg … N)` must be conditional on endianness.
- GCC sources are never edited.
- Reports state what was not reviewed.

## Files

| Path | Purpose |
|------|---------|
| `SKILL.md` | Skill definition and procedure |
| `config.json` | Mail folder and login settings |
| `references/checklist.md` | Bug classes and when not to flag them |
| `references/container.md` | Container setup and per-review steps |
| `references/reproduce.md` | Cross-compiler reproduction steps |
| `scripts/md_lint.py` | Mechanical candidate finder |

