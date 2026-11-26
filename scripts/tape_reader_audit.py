# -*- coding: utf-8 -*-
"""T-570: EVERY reader of a live bot's tape goes through scripts/tape_files.py.

WHY. Since T-570 the tape of a bot is a LIST of files: the finished days sit under `tape/` and the active day stays `ticks.bin`. A script that opens `ticks.bin` alone reads ONE DAY and says
nothing: a replay, a twin or a regime study built on it is wrong without a single error. The cure is one module that knows the layout (scripts/tape_files.py) and a check that nobody walks around it.

WHAT IS CAUGHT in scripts/*.py (not the tests, which write synthetic tapes): a string constant that IS a tape name - exactly `ticks.bin` or a path ending in `/ticks.bin` - in a file that does not import
tape_files. Docstrings, comments and provenance strings that merely MENTION the name are not constants of that shape. The home of the layout (tape_files.py) and this audit are exempt.

THE VALVE is a comment `tape:ok <reason>` on the same or the previous line (a script that writes a fixture, a tool that really wants the active file only); a valve without a reason is silence.

    python -X utf8 scripts/tape_reader_audit.py [--quiet]
    python -X utf8 scripts/tape_reader_audit.py --self-test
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
HOME = {"tape_files.py", "tape_reader_audit.py", "tape_pack.py"}
_VALVE = re.compile(r"tape:ok\s*\S")


def _is_tape_name(value) -> bool:
    return isinstance(value, str) and (value == "ticks.bin" or value.endswith("/ticks.bin") or value.endswith("\\ticks.bin"))


def _imports_tape_files(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any("tape_files" in (a.name or "") for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if "tape_files" in (node.module or "") or any("tape_files" in (a.name or "") for a in node.names):
                return True
    return False


def scan_text(name: str, text: str) -> list:
    """Debts of one file: [(line, the constant, the line's text)]."""
    if os.path.basename(name) in HOME:
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    if _imports_tape_files(tree):
        return []
    lines = text.splitlines()

    def valved(lineno: int) -> bool:
        near = lines[max(0, lineno - 2): lineno + 1]
        return any(_VALVE.search(x) for x in near)

    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and _is_tape_name(node.value):
            ln = getattr(node, "lineno", 0)
            if not valved(ln):
                out.append((ln, node.value, lines[ln - 1].strip() if 0 < ln <= len(lines) else ""))
    return sorted(set(out))


def scan(root: str = ROOT) -> dict:
    debts = {}
    for p in sorted(glob.glob(os.path.join(root, "scripts", "*.py"))):
        with io.open(p, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        found = scan_text(p, text)
        if found:
            debts[os.path.relpath(p, root).replace("\\", "/")] = found
    return debts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true", help="print debts only")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    debts = scan()
    for f, rows in debts.items():
        for ln, const, text in rows:
            print("%s:%d  names the tape %r without scripts/tape_files.py: %s" % (f, ln, const, text[:140]))
    if debts:
        print("\n%d file(s) read a bot's tape around the layout module (T-570): a reader of ticks.bin alone reads ONE DAY after the rotation and says nothing. "
              "Read through scripts/tape_files.py, or put `# tape:ok <reason>` on the line." % len(debts))
        return 1
    if not a.quiet:
        print("tape readers: every script that names ticks.bin goes through tape_files (or carries a reasoned valve)")
    return 0


def self_test() -> int:
    n_bad = 0

    def check(cond, what):
        nonlocal n_bad
        if not cond:
            n_bad += 1
            print("FAIL:", what)

    direct = 'import os\nsd = "x"\ntape = os.path.join(sd, "ticks.bin")\n'
    check(len(scan_text("scripts/a.py", direct)) == 1, "a direct open of ticks.bin without the module is a debt")
    check(scan_text("scripts/a.py", "from scripts import tape_files\n" + direct) == [], "the same file with the import is clean")
    check(scan_text("scripts/a.py", "import tape_files as TF\n" + direct) == [], "the import as an alias counts")
    check(scan_text("scripts/a.py", "from scripts.tape_files import load_state\n" + direct) == [], "a from-import of a name counts")
    check(scan_text("scripts/a.py", 'p = "C:/MT5Live/bot_state/ticks.bin"\n') != [], "a path that ends in /ticks.bin is a debt")
    check(scan_text("scripts/a.py", 'p = "C:\\\\MT5Live\\\\bot_state\\\\ticks.bin"\n') != [], "a Windows path that ends in a backslash and ticks.bin is a debt")
    check(scan_text("scripts/a.py", '"""reads ticks.bin of the bot"""\nx = "provenance: wal.jsonl, ticks.bin, journal.jsonl"\n') == [], "a docstring and a provenance string that merely mention the name are not debts")
    check(scan_text("scripts/a.py", 'p = join(sd, "ticks.bin")  # tape:ok writes a fixture\n') == [], "a valve with a reason on the same line is clean")
    check(scan_text("scripts/a.py", '# tape:ok the active file only, on purpose\np = join(sd, "ticks.bin")\n') == [], "a valve with a reason on the previous line is clean")
    check(len(scan_text("scripts/a.py", 'p = join(sd, "ticks.bin")  # tape:ok\n')) == 1, "a valve without a reason is silence")
    check(scan_text("scripts/tape_files.py", direct) == [], "the home of the layout is exempt")
    check(scan_text("scripts/tape_reader_audit.py", direct) == [], "the audit itself is exempt")
    check(scan_text("scripts/a.py", "def broken(:\n") == [], "a file that does not parse is not this audit's business")
    live = scan()
    check(isinstance(live, dict), "the live scan runs")
    print("tape_reader_audit self-test: %s" % ("OK" if not n_bad else "%d FAILED" % n_bad))
    return 1 if n_bad else 0


if __name__ == "__main__":
    sys.exit(main())
