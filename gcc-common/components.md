# GCC Bugzilla Component Mapping

Authoritative mapping from compiler subsystem / pass / source area to GCC
Bugzilla `component` name. Use exact names below.

## Compiler Pipeline & Optimizers

| Area / Evidence | Component |
|---|---|
| GIMPLE / tree-SSA optimizers (`tree-ssa-*`, `tree-vect-*`, `tree-vrp*`, `gimple-range*`, `match.pd` / `forwprop` / `fre` / `pre` / `sccvn` / `dom` / `sra` / `dce` / `dse` / `slp` / `ivopts` / `loop-*`, `-fdump-tree-*` after `gimplify`) | `tree-optimization` |
| Inter-procedural optimizations, inlining, callgraph, symtab, IPA-CP, IPA-SRA, IPA-modref, devirt (`ipa-*`, `cgraph*`, `symtab*`) | `ipa` |
| LTO streaming / WPA / ltrans / lto-wrapper (`lto*`, `-flto` specific) | `lto` |
| Generic middle-end: `fold-const*`, `gimplify*`, `expr.cc`, `expmed.cc`, `optabs.cc`, `builtins.cc`, `calls.cc`, `stmt.cc`, `cfgexpand.cc` (`expand` pass), generic OpenMP/OpenACC lowering (`omp-*`) | `middle-end` |
| RTL optimizers: `combine.cc`, `cse.cc`, `gcse.cc`, `fwprop.cc`, `cprop.cc`, `ira*`, `lra*`, `reload*`, `postreload*`, `regrename.cc`, `sched-*`, `haifa-sched.cc`, `sel-sched*`, `dse.cc`, `dce.cc`, `ext-dce.cc`, `ree.cc`, `loop-invariant.cc`, `loop-iv.cc`, `cfgcleanup.cc`, `ifcvt.cc`, `simplify-rtx.cc` (`-fdump-rtl-*` after `expand`) | `rtl-optimization` |
| Target backend (`gcc/config/<arch>/*`, `.md` patterns, target hooks, costing, ABI/calling convention, target intrinsics/builtins, target-specific assembly) | `target` |
| Debug info generation (`dwarf2*`, `dbxout*`, `btfout*`, `ctfout*`, `var-tracking.cc`, `readelf -w` issues) | `debug` |
| Profiling / coverage (`gcov*`, `profile*`, `value-prof*`, `auto-profile.cc`, `-fprofile-*`, `--coverage`) | `gcov-profile` |
| Static analyzer (`gcc/analyzer/*`, `-fanalyzer`) | `analyzer` |
| Shared diagnostics infrastructure (`gcc/diagnostics/*`, SARIF, fix-it hints, caret/location formatting) | `diagnostics` |
| Compiler driver (`gcc.cc`, specs, option forwarding) | `driver` |
| Precompiled headers (`c-pch.cc`, `ggc-*` PCH save/restore) | `pch` |
| Plugin infrastructure (`plugin.cc`) | `plugins` |
| Preprocessor (`libcpp/*`, macro expansion, `#include`) | `preprocessor` |
| Bootstrap-only failure (stage2/stage3 comparison or bootstrap build break) | `bootstrap` |

## Frontends

`c`, `c++`, `fortran`, `ada`, `d`, `go`, `objc`, `objc++`, `modula2`, `rust`, `cobol`, `algol68`, `jit`

## Runtime Libraries & Tools

| Library / Area | Component |
|---|---|
| `libstdc++-v3/*` | `libstdc++` |
| `libgcc/*`, `libatomic/*` | `libgcc` |
| `libgomp/*` (OpenMP/OpenACC runtime) | `libgomp` |
| `libgfortran/*` | `libfortran` |
| `libsanitizer/*` (`-fsanitize=address,thread,undefined,...`) | `sanitizer` |
| `libbacktrace/*` | `libbacktrace` |
| `libffi/*` | `libffi` |
| `libitm/*` | `libitm` |
| `libobjc/*` | `libobjc` |
| `libquadmath/*` | `libquadmath` |
| `libiberty/cp-demangle.c` etc. | `demangler` |
| `gcc/testsuite/*` test/harness bug (not compiler bug) | `testsuite` |

## Disambiguation Rules

- **Target commit exposing a generic pass bug** (e.g., an `.md` pattern triggers
  a bug in `combine.cc` or `lra`): file under the **pass** (`rtl-optimization`),
  not `target`.
- **Generic pass failing due to a bogus target hook / `.md` pattern / ABI**:
  file under `target`.
- **ICE in `expand` (`cfgexpand.cc`, `expr.cc`, `optabs.cc`)**: `middle-end`
  (unless caused by a bad target expander in `gcc/config/<arch>/*` → `target`).
- **Wrong-code or ICE introduced in a GIMPLE pass**: `tree-optimization`
  (or `ipa` if in an IPA pass).
