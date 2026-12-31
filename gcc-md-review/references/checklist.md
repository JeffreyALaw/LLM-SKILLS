# GCC machine description bug checklist

Each class gives the rule, why it matters, how to spot it, and when not to flag it. Classes 1-6 come from an experienced GCC maintainer and are the core of this skill. The "Provisional checks" at the end are additions that still need maintainer confirmation.

## Contents

1. Subregs
2. Modifying shared RTL
3. Operand numbering
4. Mode mismatches
5. Semantic equivalence of splits and output templates
6. Pass-dependent state in insn conditions
7. Provisional checks

---

## 1. Subregs

**Rule.** Any `subreg` in a pattern triggers a deeper review of that pattern.

**Why.** SUBREG semantics are subtle and easy to get wrong. What a subreg means depends on the byte offset, whether it is a lowpart, the target's endianness and word layout, whether it is paradoxical (wider than its inner mode, with undefined upper bits), and what the target allows in `TARGET_CAN_CHANGE_MODE_CLASS`. A subreg that is correct on one target configuration is often wrong on another.

**How to spot.**
- `(subreg:M (...) N)` in a pattern, or `gen_rtx_SUBREG`, `simplify_gen_subreg`, `gen_lowpart`, `gen_highpart`, `SUBREG_BYTE` in a C fragment.
- Hardcoded byte offsets (`4`, `8`) that assume one endianness, instead of helpers such as `subreg_lowpart_offset` or `subreg_highpart_offset`.
- On a target that can select big or little endian (check `<target>.h` and `<target>.opt` for `BYTES_BIG_ENDIAN` / `WORDS_BIG_ENDIAN` depending on an option), any pattern with an explicit `(subreg:M ... N)` in its RTL must be conditional on endianness (for example `!BYTES_BIG_ENDIAN` / `WORDS_BIG_ENDIAN` in the insn condition, or separate patterns per endianness). The byte offset selects a different part of the register under each endianness, so an unconditional pattern is wrong for one of them. Report an unconditional one as at least "likely bug".
- Paradoxical subregs whose upper bits the pattern then relies on.
- Subregs of hard registers or of values that may be MEMs.

**Source of truth.** The `subreg` entry in `gcc/doc/rtl.texi` (under `@node Regs and Memory`, from `@findex subreg` to `@findex scratch`) defines the rules. Read it from the tree under review before judging any candidate in this class, and cite the rule you relied on in the finding or dismissal. Key rules it states:
- Supported inner operands are pseudos, MEMs (discouraged; must not be used on targets that schedule; post-reload use "not well understood and should be avoided") and hard registers (discouraged).
- Subregs of subregs are not supported; use `simplify_gen_subreg`.
- Paradoxical (outer mode strictly wider): byte offset is always 0, even on big-endian. As an rvalue the high bits are undefined unless `SUBREG_PROMOTED_VAR_P` (for regs) or `LOAD_EXTEND_OP` (for sub-word MEMs) defines them. As an lvalue the high bits of the source are discarded.
- Normal subregs work on blocks of `REGMODE_NATURAL_SIZE (m2)` bytes (usually `UNITS_PER_WORD`). Storing to a normal subreg changes every block it overlaps and leaves the other blocks alone; storing to one smaller than a block leaves the rest of that block undefined unless wrapped in `strict_low_part` or `zero_extract`.
- The byte offset is in memory order, set by `WORDS_BIG_ENDIAN` and `BYTES_BIG_ENDIAN`; `FLOAT_WORDS_BIG_ENDIAN` does not affect it.
- `MODE_PARTIAL_INT` modes behave like the matching `MODE_INT` mode with undefined bits beyond their precision.
- The same rules apply to hard registers; combinations whose semantics would be wrong must be excluded by `TARGET_CAN_CHANGE_MODE_CLASS`.

**Review depth.** Work out what the subreg selects for both endiannesses, and what it means when the inner value is a hard register versus a pseudo. Then check that the output template and any split agree.

**Report as** "needs human review" unless you can show a concrete wrong-code or ICE scenario, in which case "likely bug".

**Example.**
```
(set (match_operand:SI 0 "register_operand" "=r")
     (subreg:SI (match_operand:DI 1 "register_operand" "r") 4))
```
Byte 4 is the high half on a little-endian target and the low half on a big-endian one. If the output template assumes one, the pattern is wrong on the other.

---

## 2. Modifying shared RTL

**Rule.** Modifying an RTL node that may be shared is a hard bug, every time. For example, changing the value of a CONST_INT node is always wrong.

**Why.** Many RTL nodes are shared. Small CONST_INTs are cached and reused everywhere, and operands matched by a pattern are the same nodes the rest of the compiler is using. Writing into one corrupts every user of it, producing wrong code far from the actual bug.

**Source of truth.** The "Structure Sharing Assumptions" section of `gcc/doc/rtl.texi` (`@node Sharing`) defines which objects are shared (for example `const_int`, `symbol_ref`, each pseudo's `reg`, `mem`s for static variables and stack slots) and when sharing is allowed (freely during initial RTL generation, until `unshare_all_rtl`; temporarily inside combine). Read it from the tree under review before judging any candidate in this class, and cite the rule you relied on in the finding or dismissal. Because expanders run during initial RTL generation, an expander must never assume its operands are unshared. Decide by the rules, not by current behavior: do not dismiss a candidate because the callers you looked at happen to pass fresh RTL. Caller behavior is not a guarantee, so a survey of callers can only go in the Reproducer line (to explain why no testcase triggers the bug), never in the reason for dismissing it.

**How to spot.** In C fragments (expanders, splitters, output code), look for a write *through* an existing node:
- `INTVAL (x) = ...`, `INTVAL (x) += ...`, `XINT (x, n) = ...`
- `XEXP (x, n) = ...`, `XVECEXP (x, i, j) = ...`
- `SUBREG_REG (x) = ...`, `SET_DEST (x) = ...`, `SET_SRC (x) = ...`
- `PUT_MODE (x, ...)`, `PUT_CODE (x, ...)`, `SET_REGNO (x, ...)`

**Not a bug.** Assigning a new rtx to an operand slot replaces a pointer and does not touch the old node:
```
operands[2] = GEN_INT (INTVAL (operands[2]) + 1);   /* fine */
```
Writing into a node that this same fragment just built (for example with `gen_rtx_PLUS`) is also fine. Only flag writes through nodes that came from the matched operands, from `operands[]` before reassignment, or from anywhere you can't show is freshly allocated.

**Example.**
```
{
  INTVAL (operands[2]) += 1;      /* BUG: operands[2] may be a shared CONST_INT */
}
```

---

## 3. Operand numbering

**Rule.** In the *matching* RTL, operands are numbered contiguously starting at 0, with no skipped numbers.

**Scope.** The rule applies to the RTL a pattern matches: the pattern of a `define_insn`, `define_insn_and_split`, or `define_expand`, and the input pattern of a `define_split` or `define_peephole2`. It does **not** apply to the RTL that a split or peephole generates. Operands used only in split output (for example `match_dup 8` and `match_dup 9`, set in the C preparation fragment) may be numbered without regard to gaps.

**Why.** Operand numbers index the `operands[]` array and tie together `match_operand`, `match_scratch`, `match_operator`, and friends. A skipped number in the matching RTL leaves an unset slot that later code or generated code may read.

**How to spot.** Collect every number used by `match_operand`, `match_scratch`, `match_operator`, `match_parallel`, `match_dup`, `match_op_dup`, and `match_par_dup` in the matching RTL only. Check that the set is `0..N` with nothing missing. `md_lint.py` does this. For `define_expand`, it downgrades a gap to "review" when a C fragment assigns that `operands[k]`, since an expander's operands may be built in C.

**Example.** A `define_insn` using `match_operand 0`, `match_operand 1`, and `match_operand 3` skips 2. Not a bug: a `define_insn_and_split` whose matching pattern uses 0..6 and whose split output uses `match_dup 8` and `match_dup 9`, because the gap is in the split output only.

---

## 4. Mismatched modes

**Rule.** With few exceptions, the mode of an operator must match the mode of its operands.

**Exceptions.**
- `subreg` (inner and outer modes differ by design)
- zero and sign extension
- the shift count of shifts and rotates, and the position and width operands of bit extraction and insertion

**Also naturally different (don't flag).** Other operators whose operands inherently have different modes: `truncate`, `float_extend`, `float_truncate`, `float`, `fix` and their unsigned variants; comparison operators, whose result mode is a condition mode or flag register mode rather than the operand mode; `if_then_else`'s condition versus its arms; the address inside a `mem` versus the `mem`'s mode; vector operations such as `vec_select` and `vec_duplicate`; constants with `VOIDmode`.

**Why.** A mode mismatch means the pattern describes something the compiler will either never match, or will match incorrectly, because other passes reason about operator semantics using these modes.

**How to spot.** For every operator, compare its mode to the modes written on its operands (explicit mode on `match_operand`, and implicit mode from nested operators). In iterator-based patterns, mentally expand the iterator and check each instance.

**Example.**
```
(plus:SI (match_operand:HI 1 "register_operand" "r")
         (match_operand:SI 2 "register_operand" "r"))
```

**Watch for.** A `match_operand` with no mode inside an operator that has one. This is usually acceptable only if the predicate restricts it to a mode-less constant such as `const_int_operand`; if the predicate accepts registers, it is a real gap.

---

## 5. Semantic equivalence of splits and output templates

**Rule.** The input RTL pattern defines specific semantics, and everything generated from it must preserve them.

- The RTL emitted by a `define_split` or `define_insn_and_split` must have the same semantics as the input pattern.
- The assembly emitted by a `define_insn` or `define_insn_and_split` must have the same semantics as the RTL pattern, expressed in the target's assembly.

**Why.** This is the contract between a pattern and its implementation. If the output differs from the RTL, the compiler optimizes based on the RTL and the machine does something else, silently producing wrong code.

**How to check.**
1. State the semantics of the input pattern: what it computes, what it clobbers, and which condition codes or flags it sets or leaves alone.
2. Do the same for the split RTL (including values built in the C preparation fragment) or the assembly template, for each constraint alternative.
3. Compare. Look especially at: constants computed in C fragments (dropped or duplicated bits, wrong sign handling, wrong masking), operand order, whether flags or other registers are modified that the original pattern doesn't declare as clobbered, and whether early-clobber and overlap between inputs and outputs are handled when one insn becomes two.
4. For templates with multiple alternatives (`@` or `*` forms), check each alternative against the constraint for that alternative.

**Example.** A split of `reg = reg + CONST` into two additions where one addition uses `(c & 0x7f)` instead of `(c & 0xff)` loses bit 7 of the constant.

---

## 6. Pass-dependent state in insn conditions

**Rule.** Insn conditions and predicates must never depend on pass-dependent state, such as nonzero bits.

**Why.** Recognition must be a pure function of the RTL and the fixed target configuration. If an insn is recognized under information that exists only at one point in the compilation (nonzero-bits tracking, value-range info, dataflow info), it can become unrecognizable later when that information changes, producing "insn does not satisfy its constraints" or unrecognizable-insn ICEs.

**How to spot.** In the condition string of `define_insn`, `define_expand`, and the insn condition of `define_insn_and_split`, and in predicate and constraint bodies, look for `nonzero_bits`, `num_sign_bit_copies`, `get_range_info`, `get_nonzero_bits`, `reg_stat`, `df_*` queries, or reads of state that earlier passes populate.

**Allowed.** `reload_completed`, `reload_in_progress` and `lra_in_progress` are fine in any insn condition, both the recognition condition and the split condition. Do not report them.

**Careful with.** Other pass flags such as `can_create_pseudo_p ()` and `epilogue_completed` are a common idiom in the *split* condition of `define_insn_and_split`. They are more suspicious in the recognition condition itself. Report those only as "needs human review" with a note on what could change between recognition and re-recognition.

**Example.**
```
(define_insn "*and_small"
  [...]
  "nonzero_bits (operands[1], SImode) < 256"
  ...)
```

---

## 7. Provisional checks

These come from general GCC knowledge, not from the maintainer's list. Use them to find candidates; do not report them at "hard bug".

- **Constraint and predicate agreement.** A predicate that accepts operands no constraint alternative can handle can cause reload or LRA failures. Check that every operand a predicate accepts is satisfiable by some alternative.
- **Constraint alternative counts.** All operands in an insn should have the same number of alternatives, and attributes such as `enabled` and `length` should line up with them.
- **Early clobber.** An output written before all inputs are consumed (especially when one pattern emits several instructions) needs `&` on its constraint.
- **Output overwritten before inputs are consumed (expanders and splits).** In a `define_expand` or split that emits several insns, verify that no output operand is written before every input has been fully read. Outputs can be the same register as, or overlap, an input unless the pattern forbids it. The docs do not say callers must prevent this; the `make_safe_from` example in the Expander Definitions section of `md.texi` implies the expander protects itself. Typical bug: `operands[0] = f (operands[1], operands[2])` followed by a later insn that reads `operands[1]` or `operands[2]` again (for example a divmod expander computing the quotient into `operands[0]`, then the remainder from `operands[1]`). Fix: compute into a fresh pseudo and move to the output last. Do not dismiss this because the callers you looked at happen to pass fresh temporaries.
- **Undeclared side effects.** An output template that changes condition codes or other registers the RTL pattern doesn't declare as clobbered.
- **Sharing in emitted RTL.** The same non-shareable rtx appearing in two places in generated RTL (rather than using `copy_rtx`) is related to class 2, and also can trip unsharing checks.
- **Expander control flow.** `DONE` and `FAIL` used correctly, and an expander that emits a different pattern than the one it names.
- **Iterator expansion.** An iterator instance that produces an invalid or never-valid pattern (for example, a mode combination the target lacks).
- **Hardcoded target assumptions.** Endianness or word-size assumptions in C fragments that the rest of the backend handles generically.
