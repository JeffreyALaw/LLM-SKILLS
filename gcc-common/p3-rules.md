# GCC Regression Prioritization Rules (P1–P5)

Shared classification rules used by `gcc-p3-prioritize` and `bug-triage` (Stage 2a).
Let **N** be the GCC release under development (`release` in `config.json`), and **N-1** the previous release.

Reference: [management.html](https://gcc.gnu.org/bugs/management.html), [describekeywords.cgi](https://gcc.gnu.org/bugzilla/describekeywords.cgi), GCC N release criteria (`https://gcc.gnu.org/gcc-N/criteria.html`).

Evaluate in order:

## Step 1: Release-build visibility & niche optional passes → **P4** (with IR-corruption exception)
Assign **P4** if users will not see the regression in release builds **and** it does not indicate latent miscompilation/corruption, OR if it is specific to **selective scheduling** (`-fselective-scheduling*`, `sel-sched`) or **Graphite** (`-fgraphite*`, `-floop-nest-optimize`, `-floop-parallelize-all`):
- `error-recovery` (`ice-on-invalid-code` after a sensible error message; replaced by `"confused by earlier errors, bailing out"` in release builds)
- `ice-checking` or `rtl-checking` (ICE only with checking enabled) **only when the check is benign** (e.g. over-strict assertion, profile/debug metadata check, or harmless invariant).
- **Selective scheduling / Graphite** regressions → **P4**.
- **Exception — do NOT auto-demote `ice-checking` to P4** when the failure signals genuine internal IR/compiler corruption or memory-safety bugs that can cause silent `wrong-code` or crashes in release builds (e.g., `verify_ssa` dominance violations, unshared-tree/operand-sharing corruption, **dangling pointers / use-after-free / out-of-bounds / memory or GC corruption**, CFG corruption, or comments/commits noting miscompilation). Classify those under Step 3 (**P1** or **P2**).

## Step 2: Target platform tier
The lists below are from the GCC 17 criteria page. For another N, take them from `gcc-N/criteria.html` instead.
- **Primary**: `aarch64-none-linux-gnu`, `arm-linux-gnueabi`, `i686-pc-linux-gnu`, `powerpc64-unknown-linux-gnu`, `powerpc64le-unknown-linux-gnu`, `sparc-sun-solaris2.11`, `x86_64-pc-linux-gnu`, `x86_64-unknown-freebsd`
- **Secondary**: `aarch64-elf`, `i686-apple-darwin`, `x86_64-pc-cygwin`, `i686-w64-mingw32`, `x86_64-w64-mingw32`, `s390x-linux-gnu`, `mips64-linux-gnu`
- **Tertiary**: everything else (e.g., RISC-V, Alpha, AVR, MSP430, LoongArch, etc.)

If the bug is **target-specific** to a **tertiary** target (backend/target code, e.g. Alpha BWX, RISC-V RVV costing):
- Important (`wrong-code`, `rejects-valid`, `ice-on-valid-code`, `bootstrap`/`build`, `assemble-failure`, `link-failure`, and real performance / `missed-optimization` regressions) → **P4**
- Minor only (bogus/minor `diagnostic`, pure `testsuite-fail` / test-infrastructure issues, `documentation`, trivial `accepts-invalid` / `wrong-debug` / cosmetic issues, or **fuzzer/LLM-discovered bugs unlikely to affect real user code**) → **P5**

If a bug was observed on a tertiary target **but looks like a generic compiler bug** (`middle-end`, `tree-optimization`, `rtl-optimization`, frontends — e.g. bisected to a generic pass commit), do **not** demote it to P4/P5; classify it under Step 3 as a generic/primary-platform bug.

## Step 3: New-in-N, provenance & impact (Generic / Primary / Secondary targets)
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

## Step 4: Age demotion (applied last, to every result)
- **Old bugs** (maintainer decision, 2026-12-22): if `creation_time` is more than 7 years before today, demote one tier: **P1 → P2**, **P2 → P4**, **P4 → P5** (P5 stays P5). Filed long ago with no meaningful action means it is not very important. Apply after Steps 1-3 and the duplicates bump, and say "age: filed YYYY-MM-DD" in the rationale.
