# -*- coding: utf-8 -*-
"""Enforcer of the CLAUDE.md rule "no unverified 'broker never rejects this'
assumption": every UNVERIFIED mark in ENGINE_PARITY.md must name the task that
owns its verification (T-NNN in the same table row or section head), so an
unverified gap is a tracked debt and not a shrug.

Prints one line per UNVERIFIED mention: line number, the task named (or NONE),
and the nearest date in the row/section. Exit 1 when a mark carries no task -
preflight runs it softly (a warning), the way the champion-passport status is
run: the point is that the list is visible every commit, not that commits stop.

    python -X utf8 scripts/parity_unverified_audit.py
    python -X utf8 scripts/parity_unverified_audit.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARITY = os.path.join(ROOT, "ENGINE_PARITY.md")
_TASK = re.compile(r"\bT-\d{3}\b|\bT\d{2,3}\b|task #\d+")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4}")


def scan(text: str) -> list:
    """[(line_no, kind, task, date, excerpt)] for every line mentioning UNVERIFIED.
    A table row is judged by itself; a section head ("### ...") by its head
    plus the next 12 lines (the paragraph that explains it)."""
    lines = text.splitlines()
    # the enclosing "### ..." section of every line: a prose mention inherits
    # the task its section head (plus the explaining paragraph) names
    heads = [i for i, ln in enumerate(lines) if ln.startswith("#")]

    def section_scope(i: int) -> str:
        prev = [h for h in heads if h <= i]
        if not prev:
            return ""
        h = prev[-1]
        return "\n".join(lines[h:h + 13])
    out = []
    for i, ln in enumerate(lines):
        if "UNVERIFIED" not in ln.upper():
            continue
        if ln.lstrip().startswith("|"):
            kind, scope = "row", ln
        elif ln.lstrip().startswith("#"):
            kind, scope = "section", "\n".join(lines[i:i + 13])
        else:
            kind, scope = "prose", "\n".join(lines[max(0, i - 2):i + 3]) + "\n" + section_scope(i)
        task = _TASK.search(scope)
        date = _DATE.search(scope)
        out.append((i + 1, kind, task.group(0) if task else None, date.group(0) if date else None,
                    ln.strip()[:110]))
    return out


def render(rows: list) -> str:
    L = ["АУДИТ UNVERIFIED В ENGINE_PARITY: отметка -> задача -> дата (правило CLAUDE.md о допущениях брокера)"]
    bad = 0
    for no, kind, task, date, ex in rows:
        flag = "ok  " if task else "НЕТ ЗАДАЧИ"
        bad += 0 if task else 1
        L.append("  %-10s :%-4d %-7s %-8s %-10s %s" % (flag, no, kind, task or "-", date or "-", ex))
    L.append("отметок %d, без задачи %d" % (len(rows), bad))
    if bad:
        L.append("ЧИТАТЬ ТАК: непроверенное допущение без задачи - это забытый долг, а не 'безобидно'; назвать T-NNN в той же строке или разделе.")
    return "\n".join(L)


def self_test() -> int:
    sample = ("| Server refuses X | **UNVERIFIED, documented** | see T-180 |\n"
              "| Other thing | UNVERIFIED | nobody |\n"
              "### 8.4 Cross-leg gating - UNVERIFIED, not\n"
              "text text 2026-08-19 T-105 owns it\n"
              "more prose: this stays UNVERIFIED until a log\n")
    rows = scan(sample)
    assert len(rows) == 4
    assert rows[0][2] == "T-180" and rows[1][2] is None and rows[2][2] == "T-105" and rows[2][3] == "2026-08-19"
    assert rows[3][1] == "prose" and rows[3][2] == "T-105"      # inherited from the section head
    txt = render(rows)
    assert "без задачи 1" in txt and "НЕТ ЗАДАЧИ" in txt
    print("самопроверка parity_unverified_audit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = scan(io.open(PARITY, encoding="utf-8").read())
    bad = sum(1 for r in rows if not r[2])
    txt = render(rows)
    if not a.quiet or bad:
        print(txt)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
