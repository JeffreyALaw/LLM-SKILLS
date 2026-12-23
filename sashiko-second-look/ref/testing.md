# Working through findings

This is the core of the skill. For every real finding, the goal is a
**testcase that shows the problem Sashiko describes**, and a verdict.

Take **one finding at a time**, and one path at a time: a single finding can
list several routes to the same failure.

1. Summarize it briefly in your own words. Say what you verified by reading
   source and what you only infer.
2. Write a testcase that triggers it. Start with plain C or C++; use a GIMPLE
   FE (`-fgimple`) or RTL FE (`__RTL`) test when source can't reach the path.
   Start with the target of the bug the patch fixes. Corner cases matter,
   even contrived ones.
3. Build and run a compiler as needed (per `build_policy`, `ref/container.md`)
   and use dumps (`-fdump-tree-<pass>`, `-fdump-rtl-<pass>`, `-details`) to
   steer the testcase toward the path: confirm the patched code is reached
   with the input the finding needs.
4. Show the testcase. Run it before claiming it works. Don't call a path
   impossible or moot until a test or the verifier settles it.
5. Test the **patched** compiler first. Don't build an unpatched one up
   front.
6. To see whether it is pre-existing: save `gcc/cc1` as `cc1.patched`, `git
   apply -R --index` the patch, rerun `make all-gcc` in the same build tree,
   and rerun the test. Both compilers are then available.
7. Run **all** of the patch's testcases without the patch (the control) and
   with it. Have the control before trusting a negative result.
8. Every table of results has an **expected** column (hand-computed for the
   sample inputs), next to the unpatched and patched outputs.
9. Classify the finding:
   - **new/regression**: the testcase fails with the patch and passes
     without it.
   - **pre-existing**: it fails the same way without the patch.
   - **undecided**: no testcase triggers it yet, or the result is ambiguous.
     Say what was tried and what blocks it.

"Pre-existing" on one target does not settle others: a change of mode or type
can be a new regression where the old choice happened to work.

## Techniques

- Link failures: compare call sites with definitions in the `-S` output; no
  binutils needed.
- The GIMPLE FE's `startwith` doesn't skip IPA, so it can't isolate a late
  pass from IPA.
- The GIMPLE FE has no case ranges; use `_Literal (type) N` labels.
- A test for a GIMPLE verifier hole is a `dg-error` GIMPLE FE test (the FE
  runs the verifier and reports errors, see `gimplefe-error-*.c`: error on the
  closing brace, plus `dg-message "" "" { target *-*-* } 0`). A run test of
  the resulting miscompile is only a stopgap.

## Target flags

- riscv64 CRC tests: `-march=rv64gcbv_zbc_zicond` (enables clmul).
