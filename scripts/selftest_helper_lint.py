# -*- coding: utf-8 -*-
"""A self-test helper `check(cond, msg)` called with the MESSAGE first tests a non-empty string, which is always true: the whole self-test can no longer fail and prints OK on every check.

Paid for on 07.10.2026 (T-573): the first edition of scripts/t573_judge.py declared `check(cond, what)` by the project's convention and called it as `check("what", cond)` 47 times; the self-test said OK
at 20, 22 and 47 'checks', and only the strict mutation run (scripts/mutation_check.py) showed it - 11 mutants of 68 died, all of them by a crash, none by a failed check. A count of green checks says nothing
until one mutant has shown that a check can go red; this lint closes the cheapest door to that failure for every script in the repository.

WHAT IS FLAGGED. A function (at any depth) whose first two parameters read like (condition, message) - first in {cond, c, ok, flag, condition}, second in {msg, m, what, label, name, message, why, text, desc, title} -
is an assert-style helper; every call of it in the same file whose FIRST argument is a string or an f-string literal is reported. Valve: a `selftest:ok <reason>` comment on the call's line or the line above it
(a reason is required: a bare valve is silence, not an explanation).

    python -X utf8 scripts/selftest_helper_lint.py [--quiet]
    python -X utf8 scripts/selftest_helper_lint.py --self-test
"""
from __future__ import annotations

import argparse
import ast
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COND = {"cond", "c", "ok", "flag", "condition"}
MSG = {"msg", "m", "what", "label", "name", "message", "why", "text", "desc", "title"}
VALVE = re.compile(r"selftest:ok\s+\S")
DIRS = ("scripts", "tests")


def lint_source(src: str, rel: str = "<source>") -> list:
    """[(line, helper name)] of the calls in `src` that hand a string literal to the CONDITION slot of an assert-style helper defined in the same source; [] for source that does not parse."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return []
    lines = src.splitlines()
    helpers = {node.name for node in ast.walk(tree)
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and len(node.args.args) >= 2 and node.args.args[0].arg in COND and node.args.args[1].arg in MSG}
    hits = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in helpers and node.args):
            continue
        first = node.args[0]
        if not ((isinstance(first, ast.Constant) and isinstance(first.value, str)) or isinstance(first, ast.JoinedStr)):
            continue
        near = " ".join(lines[max(0, node.lineno - 2):node.lineno])
        if VALVE.search(near):
            continue
        hits.append((node.lineno, node.func.id))
    return sorted(hits)


def scan(root: str = ROOT, dirs=DIRS) -> list:
    """['path:line  helper(...)'] over every .py under the directories."""
    out = []
    for sub in dirs:
        for dp, dn, fn in os.walk(os.path.join(root, sub)):
            dn[:] = [d for d in dn if d not in ("__pycache__", ".git")]
            for f in sorted(fn):
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dp, f)
                try:
                    with io.open(p, encoding="utf-8") as fh:
                        src = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue
                for line, name in lint_source(src):
                    out.append("%s:%d  %s(<a string where the condition belongs>, ...)" % (os.path.relpath(p, root).replace("\\", "/"), line, name))
    return out


def self_test() -> int:
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)
    good = "def self_test():\n    def check(cond, msg):\n        pass\n    check(1 == 1, 'fine')\n"
    check(lint_source(good) == [], "a helper called condition-first is clean")
    wrong = "def self_test():\n    def check(cond, msg):\n        pass\n    check('the message', 1 == 1)\n"
    check(lint_source(wrong) == [(4, "check")], "the message in the condition slot is reported with its line and the helper name")
    check(lint_source("def f():\n    def check(cond, msg):\n        pass\n    check(f'{1} is one', True)\n") == [(4, "check")], "an f-string in the condition slot is reported")
    reversed_helper = "def self_test():\n    def check(what, cond):\n        pass\n    check('the message', 1 == 1)\n"
    check(lint_source(reversed_helper) == [], "a helper declared message-first and called message-first is consistent, not reported")
    for name in ("ok", "chk", "expect"):
        src = "def %s(cond, what):\n    pass\n%s('x', True)\n" % (name, name)
        check(lint_source(src) == [(3, name)], "a helper is recognised by its PARAMETERS, whatever its name (%s)" % name)
    check(lint_source("def check(x, y):\n    pass\ncheck('x', True)\n") == [], "a function whose parameters are not (condition, message) is not an assert-style helper")
    check(lint_source("def check(c, m):\n    pass\ncheck('x', True)\n") == [(3, "check")], "the short parameter names c and m are recognised")
    check(lint_source("def check(cond):\n    pass\ncheck('x')\n") == [], "a one-parameter function is not an assert-style helper")
    check(lint_source("def check(value, msg):\n    pass\ncheck('a', 1)\n") == [], "a function whose first parameter is not a condition name is not a helper")
    check(lint_source("def check(cond, y):\n    pass\ncheck('a', 1)\n") == [], "a function whose second parameter is not a message name is not a helper")
    check(lint_source("def check(cond, msg):\n    pass\ncheck(1, 'x')\ncheck(True, 'y')\ncheck(None, 'z')\n") == [], "numbers, booleans and None in the condition slot are not strings")
    check(lint_source("def check(cond, msg):\n    pass\ncheck(some_flag, 'x')\ncheck(x == 'a', 'b')\ncheck(not bad, 'c')\n") == [], "names and comparisons in the condition slot are clean")
    check(lint_source("def check(cond, msg):\n    pass\ncheck('x', True)  # selftest:ok a deliberately constant check\n") == [], "the valve with a reason on the line silences it")
    check(lint_source("def check(cond, msg):\n    pass\n# selftest:ok the line above counts too\ncheck('x', True)\n") == [], "the valve on the line above silences it")
    check(lint_source("def check(cond, msg):\n    pass\ncheck('x', True)  # selftest:ok\n") == [(3, "check")], "a valve without a reason is silence, not an explanation: still reported")
    check(lint_source("def broken(:\n") == [], "source that does not parse gives no hits and no crash")
    check(lint_source("check('x', True)\n") == [], "a call with no helper in the file is not ours to judge")
    two = "def a():\n    def check(cond, msg):\n        pass\n    check('x', 1)\n    check('y', 2)\n"
    check(lint_source(two) == [(4, "check"), (5, "check")], "every offending call is listed, in line order")
    # the walk over the repository layout: scripts/ and tests/ only, .py only, no __pycache__, paths relative with forward slashes
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        for rel, body in (("scripts/a.py", wrong), ("tests/b.py", wrong), ("scripts/clean.py", good), ("scripts/__pycache__/c.py", wrong), ("scripts/d.txt", wrong), ("docs/e.py", wrong)):
            os.makedirs(os.path.dirname(os.path.join(td, rel)), exist_ok=True)
            with io.open(os.path.join(td, rel), "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
        got = scan(td)
        check(len(got) == 2 and got[0].startswith("scripts/a.py:4  check(") and got[1].startswith("tests/b.py:4  check("),
              "scan() reports the offending calls of scripts/ and tests/ (relative paths, forward slashes), ignoring clean files, __pycache__, non-.py files and other directories")
    # the exit code is what the gate reads: 1 with hits (and they are printed), 0 without
    import contextlib
    saved = globals()["scan"]
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            globals()["scan"] = lambda: ["scripts/x.py:1  check(...)"]
            rc_hit = main([])
            globals()["scan"] = lambda: []
            rc_clean = main(["--quiet"])
        check(rc_hit == 1 and "scripts/x.py:1" in buf.getvalue(), "main() exits 1 when the scan finds something, and prints it")
        check(rc_clean == 0, "main() exits 0 when the scan is clean")
    finally:
        globals()["scan"] = saved
    print("selftest_helper_lint self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    hits = scan()
    if hits:
        print("ПОМОЩНИК ПРОВЕРКИ ВЫЗВАН СООБЩЕНИЕМ ВПЕРЁД (условие - строка, всегда истинная; самопроверка не может упасть): %d вызовов" % len(hits))
        for h in hits[:60]:
            print("  " + h)
        print("лечение: условие первым, сообщение вторым (или клапан `selftest:ok <причина>` на строке вызова)")
        return 1
    if not a.quiet:
        print("ЧИСТО: помощников проверки, вызванных строкой на месте условия, не найдено")
    return 0


if __name__ == "__main__":
    sys.exit(main())
