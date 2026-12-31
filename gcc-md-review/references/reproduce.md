# Reproducing a finding with a cross compiler

Reading the code is not enough for wrong-code and ICE findings. Try to build a minimized testcase and run it. Not every such issue can be triggered from C, but you must try; say what you tried when it fails.

1. **Get a compiler.** Use the target's cross in the container (`/home/jlaw/build/<target>-mdreview/gcc/`), building it as `references/container.md` describes; ask before building. `run-qemu.sh` (arm, aarch64) and `run-x86.sh` in `/home/jlaw/test/mdreview/scripts/` run tests; for other targets ask the user for a simulator. Keep testcases and dumps in `/home/jlaw/test/mdreview/<target>/`. Do not skip reproduction silently.
2. **Confirm the pattern is formed.** Compile with `-S -dp -fdump-rtl-all` (the `-dp` annotations name the pattern used for each instruction). Check that the pattern under suspicion appears in the dump of the pass that creates it (for example `combine`, `expand` or the split passes) and in the final assembly. If it never appears, the finding is probably latent: say so.
3. **Find the trigger.** For pass-ordering and scheduling bugs, compare the dump just before and just after the suspect pass (for example `split3` versus `sched2`) to see exactly what moved. For ICEs, try `-fchecking` and the relevant `-m` options.
4. **Write the minimal test.**
   - Prefer a self-checking run test: `/* { dg-do run } */`, call `__builtin_abort ()` on failure and finish with `__builtin_exit (0)` on success. Avoid `#include`s.
   - Use `__attribute__ ((noinline, noclone))` on the function under test and globals or other tricks to stop constant folding from removing the case.
   - Choose inputs so the bad code and good code differ. Check each input exercises the bug: a test can pass vacuously (for example, state left over from a previous call hid the problem once).
   - If the test covers several patterns or variants, use a macro to avoid duplicating code, and also run each variant alone to confirm each one fails independently (an early `__builtin_abort ()` can hide the later ones).
   - Use a compile-only test (`dg-do compile` with `scan-assembler`) when no simulator is available or the bug is only visible in the generated code.
   - Keep the test in a scratch directory (such as `/tmp`) unless the user asks to put it in the testsuite. The default flags in the target's `.exp` file (for example `-ansi -pedantic-errors`) apply if it is added there.
5. **Run a control.** Show the test fails with the buggy configuration and passes when the suspect is removed or disabled with a flag (for example `-O0`, or `-fno-schedule-insns2` for a scheduling bug). The control tells you the failure is caused by the suspect and not by the test or the simulator.
6. **Report honestly.** State what was reproduced and what was only inferred (for example, flag semantics taken from a comment and not the hardware manual). A test that passes does not prove the pattern is correct, only that this input did not trigger it; leave the finding as "not reproduced".

Never edit the compiler source (including `.md` files) to try a fix, even in a scratch copy. The deliverable is the finding, the testcase and a described fix.
