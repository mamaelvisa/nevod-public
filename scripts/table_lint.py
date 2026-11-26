# -*- coding: utf-8 -*-
"""Lint: a script that prints an income/floor verdict must do it through
scripts/verdict_table.py (T-216 п.3, 05.09).

Three prose rules about verdict tables (paired count, numerator/denominator
decomposition, trade column) and two more from T-213 (both window-edge
extremes, age of the open basket) collapsed into one helper. This lint is
what keeps the next report script from re-implementing a subset: any file
under scripts/ that prints the words «доход/пол» and does not import
verdict_table is listed. Soft in preflight - it names the file, the human
decides; the valve is a comment `table:ok` in the file (a table that is
deliberately something else, e.g. a per-year decomposition).

Usage:
    python -X utf8 scripts/table_lint.py            # list
    python -X utf8 scripts/table_lint.py --strict   # exit 1 if any
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEEDLE = "доход/пол"


def offenders() -> list:
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "scripts", "*.py"))):
        base = os.path.basename(p)
        if base in ("verdict_table.py", "table_lint.py", "edge_columns.py"):
            continue
        try:
            txt = io.open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if NEEDLE not in txt:
            continue
        if "table:ok" in txt or "verdict_table" in txt:
            continue
        # a docstring mention is not a table: require the needle inside a print/format line
        lines = [l for l in txt.splitlines() if NEEDLE in l and ("print(" in l or "%" in l or "format(" in l or "f\"" in l or "f'" in l)]
        if lines:
            out.append((os.path.relpath(p, ROOT), len(lines)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    off = offenders()
    if not off:
        print("[table_lint] все таблицы доход/пол идут через verdict_table (или помечены table:ok)")
        return 0
    print("[table_lint] печатают «доход/пол» мимо verdict_table (T-216):")
    for rel, n in off:
        print("  %-40s %d строк" % (rel, n))
    print("  лечение: from verdict_table import render, или комментарий table:ok с причиной")
    return 1 if a.strict else 0


if __name__ == "__main__":
    sys.exit(main())
