---
name: gcc-md-review
description: Review GCC machine description files (gcc/config/<target>/*.md) for bugs: audit a backend's .md files, or review a patch that changes them. Use when the user asks to review, audit or find bugs in define_insn, define_expand, define_split, define_insn_and_split, define_peephole2, predicates, constraints or iterators. Not for patches that don't touch .md files.
---

# GCC machine description review

Find real bugs in GCC machine descriptions. Two modes share one body of knowledge:

- **Audit**: proactively hunt for bugs in an existing backend.
- **Patch review**: review a proposed change to a backend's `.md` files.

The main failure mode in both is false positives. A maintainer who gets thirty plausible-sounding non-bugs stops reading, and then misses the three real ones. Prefer a short list of findings you can defend with a concrete failure scenario over a long list of suspicions.

## Before reviewing

1. Work in the container: read `references/container.md` and follow its "Each review" steps (create the container first if it is missing). Paths to GCC sources below are in its tree, `/home/jlaw/src/gcc`.
2. Decide the mode. A diff or patch file means patch review. A file, directory, or backend name means audit.
3. Gather context beyond the file under review. Judging modes, subregs, and predicates correctly needs:
   - the other `.md` files the target includes (`predicates.md`, `constraints.md`, iterator and attribute files)
   - the C helpers that fragments call (usually `<target>.cc` and `<target>-protos.h`)
   - target macros that affect semantics (`<target>.h`: endianness, word size, mode-change rules)
   - the "Structure Sharing Assumptions" section of `gcc/doc/rtl.texi` (`@node Sharing`), read in full from the tree being reviewed. It is the definitive set of rules for which RTL is shared; judge every sharing and in-place modification question against it (checklist class 2).
   - the `subreg` entry of `gcc/doc/rtl.texi` (under `@node Regs and Memory`, from `@findex subreg` up to `@findex scratch`), read in full from the tree being reviewed. It is the definitive set of rules for subreg validity and meaning; judge every subreg candidate against it (checklist class 1).
   
   If these aren't available, say which conclusions depend on them and lower your confidence accordingly.
4. Run the mechanical pass (see below) before reading patterns yourself.

## Mechanical pass

`scripts/md_lint.py` parses `.md` files and reports candidates for the checks that don't need judgment: operand numbering gaps in matching RTL, `subreg` occurrences, in-place mutation of RTL in C fragments, and pass-dependent state in conditions.

```bash
docker exec <c> bash -lc 'cd /home/jlaw/src/gcc && python3 -I /home/jlaw/test/mdreview/scripts/md_lint.py gcc/config/<target>/'
docker exec <c> bash -lc 'cd /home/jlaw/src/gcc && python3 -I /home/jlaw/test/mdreview/scripts/md_lint.py file1.md file2.md'
```

Lint output is a list of **candidates**, not findings. For example, an assignment through `XEXP (...)` is only a bug if the node wasn't freshly built in that fragment. Read each flagged pattern and decide. The script can't see mode mismatches or semantic differences between a pattern and its output, so those need your own reading.

## Review procedure

1. Read `references/checklist.md` in full. It defines each bug class, why it matters, how to spot it, and when not to flag it.
2. Walk the patterns one at a time. For each, apply the checklist. Patterns containing `subreg`, splitters (`define_split`, `define_insn_and_split`), and expanders with C fragments deserve the most time, because that's where the subtle bugs live.
3. For every candidate finding, **construct the failure scenario**: which RTL input, which target configuration, or which later pass triggers the problem, and what goes wrong (wrong code, ICE, rejected valid insn). If you can't build a scenario, either downgrade it to "needs human review" or drop it.
4. For every finding that is a likely code generation bug (wrong code) or likely to trigger an ICE or assertion, **try to reproduce it with a cross compiler** and a minimized testcase, following `references/reproduce.md`.
5. Report using the format below, and mail every finding, with or without a testcase (see "Mailing findings").

## Reporting format

One entry per issue:

```
<file>:<line>  pattern "<name>"
Class:      <checklist class>
Severity:   hard bug | likely bug | needs human review
Problem:    <what is wrong, in one or two sentences>
Scenario:   <concrete way it goes wrong>
Fix:        <minimal suggested change, if clear>
Reproducer: <minimized testcase and result, or why none was possible / not reproduced>
```

Include the testcase text for confirmed reproductions, together with the command line and the observed result (for example the failing and passing variants).

Severity meanings:

- **hard bug**: a class the checklist marks as always wrong (for example, mutating a shared RTL node), and the pattern clearly does it. Also use it for a bug you reproduced with a testcase.
- **likely bug**: matches a bug class and you have a plausible scenario, but you depend on context you couldn't fully verify.
- **needs human review**: suspicious or subtle (typically subregs), with no scenario you can fully construct.

Some checklist classes cap the severity lower; those caps override these definitions.

If the same mistake repeats across many patterns, report it once with the list of locations rather than as many separate entries.

State what you did not review. If you only covered some files or patterns, say so; never imply full coverage you didn't achieve. If you find nothing, say that plainly and list what you checked.

## Mailing findings

Mail one plain-text report per finding, without asking first. This includes findings you could not reproduce or build a testcase for: mail those too, once you have tried. Use the shared IMAP script; folder and login come from `config.json` (`mail_folder` is `md-bugs`):

```bash
python3 -I ~/.claude/skills/gcc-common/imap-append.py \
  --config <this skill's directory>/config.json \
  --from-name gcc-md-review "<subject>" <body-file>
```

- Subject: `[gcc-md-review] <target> <file>:<line> "<pattern>": <class> (<severity>)`
- Body: the report entry above, then the testcase, command line and observed result (failing and control runs). For a finding with no reproducer, include the testcases and flags you tried and why they did not trigger it, or why no testcase was possible.
- Write the body file to a scratch directory, not the GCC tree.
- Append only: never edit or delete delivered mail; corrections are new messages.
- Exit 75 means the report is queued in `~/.local/share/gcc-md-review/outbox`; run with `--flush` later and tell the user if it keeps failing. `--check` tests the login and folder.
- If `config.json` lacks a mail key, the script names it: tell the user, don't guess values.

## Audit mode

- Work file by file, and say which files and how many patterns you covered.
- Order the report by severity, then by confidence.
- Don't propose style cleanups or mass rewrites. This mode is for finding bugs.

## Patch review mode

- Review what the patch changes and what it interacts with: neighboring patterns it overlaps or duplicates, iterators and attributes it uses, and predicates and constraints it relies on.
- Check whether the patch adds or updates a test that would catch the bug it fixes or the feature it adds.
- Comment on specific hunks. Keep comments short and direct.
- If the review will be posted to a mailing list, use plain text with no markdown formatting.
- Don't say "looks good" unless you checked and found nothing; say what you checked.
