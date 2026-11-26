# -*- coding: utf-8 -*-
"""Operator-level mutants for scripts/mutation_check.py (T-583 first wave).

WHY THIS FILE EXISTS. Three instruments of 11.10 (t581_sieve_control, t582_roll_arms,
t581_arm_kpi) each got a throw-away mutant generator in a scratch directory, and the
same code was about to be copied a fourth and a fifth time. A generator that lives in
a scratch directory is manual work; this is the same generator as a tool.

WHAT IT MAKES. One token changed per mutant, only inside the PRODUCTION functions of a
script: every top-level function (a decorator line belongs to it) except `self_test` and
helpers named `_st_*`; never in a string, a docstring or a comment (tokenize decides
what a token is), never in the module-level constants, never in a class body. A mutant
is a triple (label, old line, new line) in the format of `mutation_check.py --mutants`:
the harness wants an anchor line that occurs EXACTLY ONCE in the file, so a line that
occurs twice is skipped, and so is a token that spans several lines.

OPERATORS. comparison swap (>= > <= < == !=), arithmetic swap (+ - * / //), and/or,
True/False, `not` removed, `is`/`is not`, an integer plus one, a float doubled (zero
becomes 1.0). A unary minus or plus is not swapped (it would only flip a sign that the
self-test may legitimately not see); `is not` and `not in` are not split into tokens.

USAGE.
    python -X utf8 scripts/mutant_ops_gen.py --script scripts/t585_multiplicity.py --out <file>
    python -X utf8 scripts/mutation_check.py --script scripts/t585_multiplicity.py --mutants <file>
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import io
import os
import sys
import tempfile
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SWAP = {">=": ">", ">": ">=", "<=": "<", "<": "<=", "==": "!=", "!=": "==",
        "+": "-", "-": "+", "*": "/", "/": "*", "//": "/"}
NAMES = {"and": "or", "or": "and", "True": "False", "False": "True"}
# an operator token that ends an operand: a following + or - is BINARY
OPERAND_END_OPS = (")", "]", "}")
# a keyword after which an operand is expected: a following + or - is UNARY
KEYWORDS_BEFORE_OPERAND = ("return", "and", "or", "not", "in", "is", "if", "else", "elif",
                           "yield", "lambda", "assert", "while", "for", "await")


def is_unary_position(prev) -> bool:
    """True when a + or - after the token `prev` is a sign, not an operation."""
    if prev is None:
        return True
    if prev.type in (tokenize.NUMBER, tokenize.STRING):
        return False
    if prev.type == tokenize.NAME:
        return prev.string in KEYWORDS_BEFORE_OPERAND
    if prev.type == tokenize.OP:
        return prev.string not in OPERAND_END_OPS
    return True                                        # NEWLINE, NL, INDENT, DEDENT: a line starts here


def production_regions(src: str) -> list[tuple[int, int]]:
    """Zero-based [start, end) line ranges of the top-level functions that count as production code."""
    tree = ast.parse(src)
    out = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name == "self_test" or node.name.startswith("_st_"):
            continue
        first = min([node.lineno] + [d.lineno for d in node.decorator_list])
        out.append((first - 1, node.end_lineno))
    return out


def mutants_for(src: str) -> list[tuple[str, str, str]]:
    """All operator mutants of `src` as (label, old line, new line)."""
    lines = src.split("\n")
    regions = production_regions(src)
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    out: list[tuple[str, str, str]] = []
    per_line: dict[int, int] = {}
    for i, tok in enumerate(toks):
        ttype, text, (r0, c0), (r1, c1), _line = tok
        ln = r0 - 1
        if r0 != r1 or not any(a <= ln < b for a, b in regions):
            continue
        repl = None
        prev = toks[i - 1] if i else None
        nxt = toks[i + 1]                         # a token of a function body is never the last one (ENDMARKER follows)
        if ttype == tokenize.OP and text in SWAP:
            if text in ("+", "-") and is_unary_position(prev):
                continue
            repl = SWAP[text]
        elif ttype == tokenize.NAME and text in NAMES:
            repl = NAMES[text]
        elif ttype == tokenize.NAME and text == "not":
            if prev is not None and prev.type == tokenize.NAME and prev.string == "is":
                continue                                # `is not`: handled through `is`
            if nxt is not None and nxt.type == tokenize.NAME and nxt.string == "in":
                continue                                # `not in` would need two tokens
            repl = ""
        elif ttype == tokenize.NAME and text == "is":
            if nxt is not None and nxt.type == tokenize.NAME and nxt.string == "not":
                continue
            repl = "is not"
        elif ttype == tokenize.NUMBER:
            try:
                v = int(text)
                repl = str(v + 1)
            except ValueError:
                try:
                    v = float(text)
                    repl = repr(v * 2.0) if v != 0.0 else "1.0"
                except ValueError:
                    continue
        if repl is None:
            continue
        line = lines[ln]
        if not line.strip() or src.count(line) != 1:
            continue
        new = line[:c0] + repl + line[c1:]
        if new == line:
            continue
        per_line[ln] = per_line.get(ln, 0) + 1
        out.append(("op%d-%d" % (ln + 1, per_line[ln]), line, new))
    return out


def render(muts: list[tuple[str, str, str]]) -> str:
    return "M = [\n" + "".join(" %r,\n" % (m,) for m in muts) + "]\n"


SAMPLE = "\n".join([
    '"""Doc with a >= b and True inside."""',                 # 1
    'LIMIT = 5',                                              # 2
    'def f(a, b=3):',                                         # 3  mutable token on the def line
    '    k = a + 1',                                          # 4  mutable tokens on the FIRST body line
    '    """doc: a >= b"""',                                  # 5
    '    # comment: a >= b',                                  # 6
    '    if a >= b and not a == 3:',                          # 7
    '        return a + b * 2',                               # 8
    '    z = (a) - b',                                        # 9  binary minus after a closing paren
    '    v = [-1, -b]',                                       # 10 unary minus after [ and after ,
    '    w = a * -b',                                         # 11 unary minus after *
    '    h = 0.5',                                            # 12
    '    h = 0.0',                                            # 13
    '    return -b',                                          # 14 unary minus after return (LAST line of f)
    'X = 7',                                                  # 15 module level right after a function
    'def g(x, y):',                                           # 16
    '    t = x + 1',                                          # 17 occurs twice: no anchor
    '    t = x + 1',                                          # 18
    '    q = x is not None',                                  # 19
    '    r = x not in y',                                     # 20
    '    return x is None',                                   # 21
    '@deco(3)',                                               # 22 a decorator belongs to its function
    'def k():',                                               # 23
    '    return 1',                                           # 24
    'LIMIT2 = 9',                                             # 25 constant right above a def
    'def self_test():',                                       # 26
    '    assert 1 > 0',                                       # 27
    '    return 0',                                           # 28
    'def _st_helper(q):',                                     # 29
    '    return q > 2',                                       # 30
    '',
])

EXPECT = [   # (label, new line) in token order; 19 mutants on 12 lines
    ("op3-1", "def f(a, b=4):"),
    ("op4-1", "    k = a - 1"), ("op4-2", "    k = a + 2"),
    ("op7-1", "    if a > b and not a == 3:"), ("op7-2", "    if a >= b or not a == 3:"),
    ("op7-3", "    if a >= b and  a == 3:"), ("op7-4", "    if a >= b and not a != 3:"),
    ("op7-5", "    if a >= b and not a == 4:"),
    ("op8-1", "        return a - b * 2"), ("op8-2", "        return a + b / 2"),
    ("op8-3", "        return a + b * 3"),
    ("op9-1", "    z = (a) + b"),
    ("op10-1", "    v = [-2, -b]"),
    ("op11-1", "    w = a / -b"),
    ("op12-1", "    h = 1.0"),
    ("op13-1", "    h = 1.0"),
    ("op21-1", "    return x is not None"),
    ("op22-1", "@deco(4)"),
    ("op24-1", "    return 2"),
]


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    ms = mutants_for(SAMPLE)
    got = [(m[0], m[2]) for m in ms]
    check(got == EXPECT, "mutants of the sample differ from the expectation:\n  got    %r\n  wanted %r" % (got, EXPECT))
    # every mutant is one text replacement of a unique anchor and still compiles; no label repeats
    for label, old, new in ms:
        check(SAMPLE.count(old) == 1, "anchor of %s is not unique" % label)
        try:
            ast.parse(SAMPLE.replace(old, new, 1))
        except SyntaxError as exc:
            check(False, "%s does not compile: %s" % (label, exc))
    check(len({m[0] for m in ms}) == len(ms), "labels repeat")
    # the unary-position rule on its own: a sign after an operator, a keyword or a line start; an operation after an operand
    def first_tok_before(src_text, marker):
        toks = list(tokenize.generate_tokens(io.StringIO(src_text).readline))
        for j, t in enumerate(toks):
            if t.type == tokenize.OP and t.string == marker and j:
                return toks[j - 1]
        return None
    check(is_unary_position(first_tok_before("x = 1 * -2\n", "-")), "sign after * must be unary")
    check(not is_unary_position(first_tok_before("x = (1) - 2\n", "-")), "minus after ) must be binary")
    check(not is_unary_position(first_tok_before("x = a - 2\n", "-")), "minus after a name must be binary")
    check(not is_unary_position(first_tok_before("x = 1 - 2\n", "-")), "minus after a number must be binary")
    check(is_unary_position(first_tok_before("def f():\n    return -2\n", "-")), "sign after return must be unary")
    check(is_unary_position(None), "no previous token means unary")
    check(is_unary_position(first_tok_before("x = 1\n-2\n", "-")), "a sign at the start of a line must be unary")
    # the rendered file reads back as the harness reads it
    ns: dict = {}
    exec(render(ms), ns)                                          # noqa: S102 - our own text
    check(ns["M"] == ms, "render does not round-trip")
    # the command line, through a temporary file
    with tempfile.TemporaryDirectory() as tmp:
        src_path = os.path.join(tmp, "sample_script.py")
        out_path = os.path.join(tmp, "mutants.py")
        with io.open(src_path, "w", encoding="utf-8", newline="") as f:
            f.write(SAMPLE)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--script", src_path, "--out", out_path])
        check(rc == 0, "main returned %r" % (rc,))
        check(buf.getvalue().startswith("19 "), "main prints the mutant count first: %r" % buf.getvalue())
        check("в 12 строках" in buf.getvalue(), "main prints the number of distinct lines: %r" % buf.getvalue())
        with io.open(out_path, encoding="utf-8") as f:
            check(f.read() == render(ms), "the written file is not render(mutants)")
        for partial in ([], ["--script", src_path], ["--out", out_path + ".x"]):
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    main(partial)
                check(False, "main with %r must exit with an error" % (partial,))
            except SystemExit as exc:
                check(exc.code == 2, "main with %r exits with 2, not %r" % (partial, exc.code))
    # the real thing: this very file yields mutants, and none sits in its own self-test
    me = io.open(os.path.abspath(__file__), encoding="utf-8").read().replace("\r\n", "\n")
    mm = mutants_for(me)
    check(len(mm) > 20, "too few mutants for the generator itself: %d" % len(mm))
    lines_me = me.split("\n")
    st_lo = next(i for i, l in enumerate(lines_me) if l.startswith("def self_test("))
    st_hi = next(i for i in range(st_lo + 1, len(lines_me)) if lines_me[i].startswith("def main("))
    st_block = set(lines_me[st_lo:st_hi])
    check(not any(m[1] in st_block for m in mm), "a mutant sits inside self_test")
    if bad:
        for b in bad:
            print("СБОЙ САМОПРОВЕРКИ:", b)
        return 1
    print("самопроверка mutant_ops_gen: ok (%d мутантов в образце, %d в самом файле)" % (len(ms), len(mm)))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Operator-level mutants for scripts/mutation_check.py")
    ap.add_argument("--script", help="path of the script (repository-relative)")
    ap.add_argument("--out", help="file to write the mutants into (M = [(label, old, new), ...])")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.script or not a.out:
        ap.error("--script and --out are required")
    path = a.script if os.path.isabs(a.script) else os.path.join(ROOT, a.script)
    with io.open(path, encoding="utf-8") as f:
        src = f.read().replace("\r\n", "\n")
    ms = mutants_for(src)
    with io.open(a.out, "w", encoding="utf-8", newline="") as f:
        f.write(render(ms))
    print("%d мутантов в %d строках -> %s" % (len(ms), len({m[1] for m in ms}), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
