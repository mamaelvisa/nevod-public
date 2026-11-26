# -*- coding: utf-8 -*-
"""A closed hour of an hourly curve is not 0.0: who still reads it as zero (T-525, from T-513.1 and T-522).

WHY. The hourly curves of a run hold None for an hour without ticks (weekends, holidays, holes: about 30% of the hours). Reading it as 0.0 dropped the standing basket from the
income of a window that ends on a closed hour, cut underwater episodes in two at every weekend and made a slice that starts after one lose the floating it carries in. It was found
and fixed three times in three files (T-513.1 in t510, T-522 in t508/t354, T-525 in eight more) because every script wrote its own copy of the idiom. The reading now lives in ONE
module, scripts/closed_hours.py (carried, carried_min, sum_sides, hours_of); this audit finds the copies.

WHAT IS CAUGHT in scripts/*.py, in files that mention an hourly curve (hourly_curves, floating_close, floating_min, floating_max, margin_close): the idiom
`X[i] if ... X[i] is not None else 0.0` - an explicit None check of a column element answered with zero. A dict field read with a string key is not a column and is left alone;
a bare `X[i] or 0.0` is not caught (it cannot be told from a dict read by a variable key).

THE VALVE is a comment `closed:ok <reason>` on the same line, a line of the same statement or the line above. It is for the one lawful case: a pure minimum or maximum over the hours
of ONE leg, where a closed hour repeats its live predecessor and the extreme cannot move. A valve without a reason is silence. scripts/closed_hours.py is the home of the reading and
is not scanned.

    python -X utf8 scripts/closed_hour_audit.py
    python -X utf8 scripts/closed_hour_audit.py --quiet      # only the debts
    python -X utf8 scripts/closed_hour_audit.py --self-test
"""
from __future__ import annotations

import argparse
import ast
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: the home of the reading and this audit
HOME = {"closed_hours.py", "closed_hour_audit.py"}
_CURVE = re.compile(r"hourly_curves|floating_close|floating_min|floating_max|margin_close")
_VALVE = re.compile(r"closed:ok\s*\S")


def _is_zero(n) -> bool:
    return isinstance(n, ast.Constant) and not isinstance(n.value, bool) and n.value in (0, 0.0)


def _is_none(n) -> bool:
    return isinstance(n, ast.Constant) and n.value is None


def _column_element(n) -> bool:
    """A subscript that is not a dict field read with a string key."""
    if not isinstance(n, ast.Subscript):
        return False
    sl = n.slice
    return not (isinstance(sl, ast.Constant) and isinstance(sl.value, str))


def _tests_element_not_none(test) -> bool:
    for n in ast.walk(test):
        if (isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], ast.IsNot) and _is_none(n.comparators[0]) and _column_element(n.left)):
            return True
    return False


def scan_text(name: str, text: str) -> list:
    """The debts of one file: [(line, what, source line)]."""
    if os.path.basename(name) in HOME or not _CURVE.search(text):
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines()
    out, seen = [], set()
    for n in ast.walk(tree):
        what = None
        if isinstance(n, ast.IfExp) and _is_zero(n.orelse) and _tests_element_not_none(n.test):
            what = "a closed hour (None) of a column read as 0.0"
        if not what or n.lineno in seen:
            continue
        a, b = n.lineno, getattr(n, "end_lineno", n.lineno)
        near = lines[max(0, a - 2):b]
        if any(_VALVE.search(x) for x in near):
            continue
        seen.add(n.lineno)
        out.append((n.lineno, what, lines[n.lineno - 1].strip()))
    return sorted(out)


def scan(root: str = ROOT) -> dict:
    debts = {}
    for p in sorted(glob.glob(os.path.join(root, "scripts", "*.py"))):
        try:
            text = io.open(p, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        d = scan_text(p, text)
        if d:
            debts[os.path.relpath(p, root).replace(os.sep, "/")] = d
    return debts


def self_test() -> int:
    bad = "def f(hc):\n    fl = hc['floating_close']\n    return [fl[i] if i < len(fl) and fl[i] is not None else 0.0 for i in range(3)]\n"
    got = scan_text("x.py", bad)
    assert len(got) == 1 and got[0][0] == 3, got
    ok = "def f(hc):\n    fl = hc['floating_close']\n    # closed:ok pure minimum over the hours of one leg\n    return [fl[i] if i < len(fl) and fl[i] is not None else 0.0 for i in range(3)]\n"
    assert scan_text("x.py", ok) == []
    same_line = "def f(hc):\n    fl = hc['floating_close']\n    return min(fl[i] if fl[i] is not None else 0.0 for i in range(3))  # closed:ok extreme only\n"
    assert scan_text("x.py", same_line) == []
    no_reason = "def f(hc):\n    fl = hc['floating_close']\n    return [fl[i] if fl[i] is not None else 0.0 for i in range(3)]  # closed:ok\n"
    assert len(scan_text("x.py", no_reason)) == 1                                     # a valve without a reason is silence
    multi = "def f(hc):\n    fl = hc['floating_close']\n    return [\n        fl[i] if fl[i] is not None else 0.0\n        for i in range(3)]\n"
    assert len(scan_text("x.py", multi)) == 1
    field = "def f(r, hc):\n    hc['floating_close']\n    return r['rho'] if r['rho'] is not None else 0.0\n"
    assert scan_text("x.py", field) == []                                              # a dict field with a string key is not a column
    scalar = "def f(liq, hc):\n    hc['floating_close']\n    return liq if liq is not None else 0.0\n"
    assert scan_text("x.py", scalar) == []                                             # a scalar is not a column element
    or_zero = "def f(m, hc):\n    hc['margin_close']\n    return float(m[2] or 0.0)\n"
    assert scan_text("x.py", or_zero) == []                                            # not caught: it cannot be told from a dict read by a variable key
    wrapped = "def f(m, hc):\n    hc['margin_close']\n    return float(m[i] or 0.0) if i < len(m) and m[i] is not None else 0.0\n"
    assert len(scan_text("x.py", wrapped)) == 1
    other = "def f(a):\n    return [a[i] if a[i] is not None else 0.0 for i in range(3)]\n"
    assert scan_text("x.py", other) == []                                              # no hourly curve in the file: not this audit's business
    assert scan_text("closed_hours.py", bad) == []                                     # the home of the reading
    assert scan_text("x.py", "def f(:\n") == []                                        # a file that does not parse is skipped, not a crash
    print("closed_hour_audit self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    debts = scan()
    n = sum(len(v) for v in debts.values())
    if not debts:
        if not a.quiet:
            print("closed hours: no script reads a closed hour of a column as 0.0 (valves counted as answered)")
        return 0
    print("closed hours: %d place(s) in %d script(s) read a closed hour (None) as 0.0 - use scripts/closed_hours.py, or say why not with `closed:ok <reason>`:" % (n, len(debts)))
    for f, items in debts.items():
        for ln, what, src in items:
            print("  %s:%d  %s\n      %s" % (f, ln, what, src[:150]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
