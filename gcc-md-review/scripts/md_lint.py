#!/usr/bin/env python3
"""md_lint.py - mechanical first pass over GCC machine description (.md) files.

Reports CANDIDATES, not findings. Checks:
  gap        operand numbers skipped in the matching RTL (0..N);
             split/peephole output RTL is not checked
  subreg     patterns (or C fragments) involving subregs, which need depth review
  mutation   C fragments that write through an existing RTL node
  passstate  pass-dependent state referenced in conditions / predicates

Scans define_insn, define_expand, define_split, define_insn_and_split and
define_peephole2, plus predicate and constraint definitions. define_subst and
define_cond_exec are not scanned.

Usage: md_lint.py [--json] PATH [PATH ...]    (files or directories;
directories are searched recursively for *.md)
"""
import bisect
import json
import os
import re
import sys

DEFINE_FORMS = {
    "define_insn", "define_expand", "define_split",
    "define_insn_and_split", "define_peephole2",
}
PRED_FORMS = {
    "define_predicate", "define_special_predicate", "define_constraint",
    "define_memory_constraint", "define_address_constraint",
    "define_register_constraint",
}
MATCH_HEADS = {
    "match_operand", "match_scratch", "match_operator", "match_parallel",
    "match_dup", "match_op_dup", "match_par_dup",
}

# Index of the *matching* RTL inside each form's element list. Operand
# numbering is only checked there, not in split / peephole output RTL.
MATCH_SECTION = {
    "define_insn": 2, "define_insn_and_split": 2, "define_expand": 2,
    "define_split": 1, "define_peephole2": 1,
}

# Index of the recognition condition inside each form's element list
# (0 = form name symbol).
COND_INDEX = {
    "define_insn": 3, "define_expand": 3, "define_insn_and_split": 3,
    "define_split": 2, "define_peephole2": 2,
}
SPLIT_COND_INDEX = {"define_insn_and_split": 4}

STRONG_STATE = re.compile(
    r"\b(nonzero_bits|get_nonzero_bits|num_sign_bit_copies|get_range_info|"
    r"reg_stat|df_[a-z_]+|current_pass)\b")
# reload_completed, reload_in_progress and lra_in_progress are allowed in
# any insn condition, so they are not listed here.
WEAK_STATE = re.compile(
    r"\b(can_create_pseudo_p|epilogue_completed)\b")

SUBREG_C = re.compile(
    r"\b(gen_rtx_SUBREG|simplify_gen_subreg|gen_lowpart|gen_highpart|"
    r"SUBREG_BYTE|subreg_lowpart_offset|subreg_highpart_offset)\b")

LVALUE_MACROS = (
    "INTVAL", "UINTVAL", "XINT", "XWINT", "XEXP", "XVECEXP", "XVEC", "XSTR",
    "SUBREG_REG", "SUBREG_BYTE", "SET_DEST", "SET_SRC")
LVALUE_RE = re.compile(r"\b(" + "|".join(LVALUE_MACROS) + r")\s*\(")
ASSIGN_AFTER = re.compile(r"\s*((<<|>>|[-+*/%|&^])?=(?!=)|\+\+|--)")
CALL_MUTATORS = re.compile(r"\b(PUT_MODE|PUT_CODE|SET_REGNO)\s*\(")
OPERANDS_REF = re.compile(r"operands\s*\[\s*(\d+)\s*\]")


class Node:
    __slots__ = ("kind", "val", "line")

    def __init__(self, kind, val, line):
        self.kind, self.val, self.line = kind, val, line

    @property
    def items(self):
        """Children of a list/vec node (stored in val)."""
        return self.val if self.kind in ("list", "vec") else []


def parse(text):
    """Parse md text into a list of top-level Nodes."""
    n = len(text)
    pos = 0
    line_starts = [0] + [m.end() for m in re.finditer("\n", text)]
    sym_re = re.compile(r'[^\s()\[\]"{;]+')

    def line_of(p):
        return bisect.bisect_right(line_starts, p)

    def skip_ws():
        nonlocal pos
        while pos < n:
            c = text[pos]
            if c.isspace():
                pos += 1
            elif c == ";":
                while pos < n and text[pos] != "\n":
                    pos += 1
            else:
                break

    def read_string():
        nonlocal pos
        start = pos
        pos += 1
        while pos < n and text[pos] != '"':
            pos += 2 if text[pos] == "\\" else 1
        pos += 1
        return text[start + 1:pos - 1]

    def read_brace():
        nonlocal pos
        start, depth = pos, 0
        while pos < n:
            c = text[pos]
            if c == "{":
                depth += 1
                pos += 1
            elif c == "}":
                depth -= 1
                pos += 1
                if depth == 0:
                    break
            elif c in "\"'":
                q = c
                pos += 1
                while pos < n and text[pos] != q:
                    pos += 2 if text[pos] == "\\" else 1
                pos += 1
            elif text.startswith("/*", pos):
                e = text.find("*/", pos + 2)
                pos = n if e < 0 else e + 2
            elif text.startswith("//", pos):
                while pos < n and text[pos] != "\n":
                    pos += 1
            else:
                pos += 1
        return text[start + 1:pos - 1]

    def read_node():
        nonlocal pos
        skip_ws()
        if pos >= n:
            return None
        c, ln = text[pos], line_of(pos)
        if c in "([":
            close = ")" if c == "(" else "]"
            pos += 1
            items = []
            while True:
                skip_ws()
                if pos >= n:
                    break
                if text[pos] == close:
                    pos += 1
                    break
                if text[pos] in ")]":
                    pos += 1
                    continue
                node = read_node()
                if node is None:
                    break
                items.append(node)
            return Node("list" if c == "(" else "vec", items, ln)
        if c == '"':
            return Node("str", read_string(), ln)
        if c == "{":
            return Node("brace", read_brace(), ln)
        m = sym_re.match(text, pos)
        if not m:
            pos += 1
            return Node("sym", "", ln)
        pos = m.end()
        return Node("sym", m.group(), ln)

    out = []
    while True:
        node = read_node()
        if node is None:
            break
        out.append(node)
    return out


def walk(node):
    yield node
    if node.kind in ("list", "vec"):
        for it in node.items:
            yield from walk(it)


def head_of(node):
    if node.kind == "list" and node.items and node.items[0].kind == "sym":
        return node.items[0].val
    return None


def text_nodes(node):
    return [x for x in walk(node) if x.kind in ("str", "brace")]


def c_text(node):
    return "\n".join(x.val for x in text_nodes(node))


def form_name(form, head):
    if len(form.items) > 1 and form.items[1].kind == "str" and form.items[1].val:
        return form.items[1].val
    return "<unnamed %s>" % head


def operand_numbers(form, head):
    """Operand numbers used in the matching RTL only."""
    idx = MATCH_SECTION.get(head)
    if idx is None or idx >= len(form.items):
        return set()
    nums = set()
    for x in walk(form.items[idx]):
        h = head_of(x)
        if h and h.split(":")[0] in MATCH_HEADS and len(x.items) > 1:
            a = x.items[1]
            if a.kind == "sym" and a.val.isdigit():
                nums.add(int(a.val))
    return nums


def find_mutations(code):
    """Yield (offset, description) for writes through existing RTL nodes."""
    for m in LVALUE_RE.finditer(code):
        i = m.end()
        depth = 1
        while i < len(code) and depth:
            if code[i] == "(":
                depth += 1
            elif code[i] == ")":
                depth -= 1
            i += 1
        if depth == 0 and ASSIGN_AFTER.match(code, i):
            stmt = code[m.start():i + 12].split("\n")[0].strip()
            yield m.start(), "write through %s: `%s`" % (m.group(1), stmt)
    for m in CALL_MUTATORS.finditer(code):
        yield m.start(), "call to %s modifies an existing node" % m.group(1)


def lint_form(path, form, head, results):
    name = form_name(form, head)

    def add(kind, severity, line, msg):
        results.append({"file": path, "line": line, "pattern": name,
                        "check": kind, "severity": severity, "message": msg})

    # operand numbering
    nums = operand_numbers(form, head)
    if nums:
        mx = max(nums)
        c_refs = {int(k) for k in OPERANDS_REF.findall(c_text(form))}
        for k in range(mx + 1):
            if k in nums:
                continue
            if head == "define_expand" and k in c_refs:
                add("gap", "review", form.line,
                    "operand %d not in the expander template but used in a "
                    "C fragment (check it is set before use)" % k)
            else:
                add("gap", "candidate", form.line,
                    "operand number %d is skipped in the matching RTL "
                    "(uses 0..%d)" % (k, mx))

    # subregs
    rtl_subregs = [x for x in walk(form)
                   if (head_of(x) or "").split(":")[0] == "subreg"]
    if rtl_subregs:
        add("subreg", "review", rtl_subregs[0].line,
            "pattern contains %d subreg(s); needs depth review"
            % len(rtl_subregs))
    code = c_text(form)
    cm = SUBREG_C.search(code)
    if cm:
        add("subreg", "review", form.line,
            "C fragment uses subreg helper `%s`; check offsets and "
            "endianness" % cm.group(1))

    # mutation of existing nodes (C fragments only)
    for tn in text_nodes(form):
        for off, desc in find_mutations(tn.val):
            ln = tn.line + tn.val.count("\n", 0, off)
            add("mutation", "candidate", ln,
                desc + " (bug unless the node was freshly built here)")

    # pass-dependent state in conditions
    for idx_map, allow_weak in ((COND_INDEX, False), (SPLIT_COND_INDEX, True)):
        idx = idx_map.get(head)
        if idx is None or idx >= len(form.items):
            continue
        node = form.items[idx]
        if node.kind not in ("str", "brace"):
            continue
        for m in STRONG_STATE.finditer(node.val):
            add("passstate", "candidate", node.line,
                "condition references pass-dependent state `%s`" % m.group(1))
        # These are normal in split conditions, so only report them for
        # the recognition condition.
        if not allow_weak:
            for m in WEAK_STATE.finditer(node.val):
                add("passstate", "review", node.line,
                    "recognition condition references `%s` (common idiom, "
                    "but check re-recognition behavior)" % m.group(1))


def lint_pred(path, form, head, results):
    name = form_name(form, head)
    code = c_text(form)
    for m in STRONG_STATE.finditer(code):
        results.append({
            "file": path, "line": form.line, "pattern": name,
            "check": "passstate", "severity": "candidate",
            "message": "predicate/constraint references pass-dependent "
                       "state `%s`" % m.group(1)})


def lint_file(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    results = []
    count = 0
    for form in parse(text):
        head = head_of(form)
        if head in DEFINE_FORMS:
            count += 1
            lint_form(path, form, head, results)
        elif head in PRED_FORMS:
            lint_pred(path, form, head, results)
    return count, results


def collect_paths(args):
    paths = []
    for a in args:
        if os.path.isdir(a):
            for root, _, files in os.walk(a):
                paths.extend(os.path.join(root, f)
                             for f in sorted(files) if f.endswith(".md"))
        else:
            paths.append(a)
    return paths


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    as_json = "--json" in argv
    paths = collect_paths([a for a in argv if a != "--json"])
    all_results, total = [], 0
    for p in paths:
        try:
            cnt, res = lint_file(p)
        except OSError as e:
            print("error: %s: %s" % (p, e), file=sys.stderr)
            continue
        total += cnt
        all_results.extend(res)
    if as_json:
        print(json.dumps({"patterns_scanned": total,
                          "files": len(paths), "results": all_results},
                         indent=2))
        return 0
    order = {"candidate": 0, "review": 1}
    all_results.sort(key=lambda r: (order.get(r["severity"], 2),
                                    r["file"], r["line"]))
    for r in all_results:
        print('%s:%d: [%s/%s] "%s": %s' % (
            r["file"], r["line"], r["check"], r["severity"],
            r["pattern"], r["message"]))
    print("\nscanned %d pattern(s) in %d file(s); %d candidate(s)"
          % (total, len(paths), len(all_results)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
