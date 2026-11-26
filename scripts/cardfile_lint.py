# -*- coding: utf-8 -*-
"""Lint: a script that lists catalog cards must do it through
python_bridge/catalog/cardfile.py (T-231, 06.09.2026).

Cards may be ``*.json`` or ``*.json.gz``; a script that globs ``*.json`` in a
catalog directory sees an EMPTY catalog after compression - zero cards, no
error, the silent-stall class. 139 scripts held that idiom on the day the
compressor landed; the living ones were patched, the historical ones are
left as they are and this lint keeps the next one from being written.
Preflight runs it with --staged (only the files of the coming commit), so the
backlog does not shout at every commit. Valve: a comment ``cards:ok`` in the
file (a script whose *.json are not cards - state files, reports).

T-525 (dw-12 D-F7): a file that merely MENTIONS cardfile used to be skipped
whole, so a half-converted script kept its blind ``glob(... "*.json")`` and
nobody saw it (news_pause_sweep, t211_skim_sweep, t346_carry_shift). The second
detector reads the SYNTAX: a glob call with a ``*...json`` pattern whose own
expression does not also name ``.json.gz`` (or call card_paths) is blind to
compressed cards, whatever else the file imports. Left alone: registry files (``*.cert.json``),
report files (a path with a ``reports`` part), a statement followed within three lines by a
``.json.gz`` enumeration of its own, and a line that carries the valve ``cards:ok``.

    python -X utf8 scripts/cardfile_lint.py            # all of scripts/
    python -X utf8 scripts/cardfile_lint.py --staged --strict
"""
import argparse
import glob
import io
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_WORDS = ("run_catalog", "catalog", "cards_dir", "cat_dir", "card", "join(cat,", "a.cards", "base_card", "card_path", "champion_card")
IDIOMS = ('"*.json"', "'*.json'", '.endswith(".json")', ".endswith('.json')", '_{rid}.json', '.json"))', 'json.load(')


def suspicious_lines(txt: str) -> list:
    out = []
    for i, ln in enumerate(txt.splitlines(), 1):
        s = ln.strip()
        if s.startswith("#") or not any(w in ln for w in IDIOMS):
            continue
        if not any(w in ln for w in CATALOG_WORDS):
            continue
        out.append((i, s[:110]))
    return out


def blind_globs(txt: str) -> list:
    """[(line, source)] of glob calls that enumerate ``*.json`` cards and cannot see ``*.json.gz``: the call carries a string pattern with a star that ends in
    ``.json`` (not ``.cert.json``), and the expression it sits in names neither ``.json.gz`` nor card_paths."""
    import ast
    try:
        tree = ast.parse(txt)
    except SyntaxError:
        return []
    parent = {}
    for node in ast.walk(tree):
        for ch in ast.iter_child_nodes(node):
            parent[ch] = node
    out, seen = [], set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
        if name not in ("glob", "iglob"):
            continue
        pats = [c.value for a in list(node.args) + [k.value for k in node.keywords] for c in ast.walk(a)
                if isinstance(c, ast.Constant) and isinstance(c.value, str) and "*" in c.value and c.value.endswith(".json") and not c.value.endswith(".cert.json")]
        if not pats:
            continue
        expr = node
        while expr in parent and not isinstance(parent[expr], ast.stmt):
            expr = parent[expr]
        seg = ast.get_source_segment(txt, expr) or ""
        if ".json.gz" in seg or "card_paths" in seg or node.lineno in seen:
            continue
        if any(isinstance(c, ast.Constant) and c.value == "reports" for a in node.args for c in ast.walk(a)):
            continue                                                       # a report file, not a card
        window = txt.splitlines()[node.lineno - 1: node.lineno + 3]
        if any(".json.gz" in x for x in window) or "cards:ok" in window[0]:
            continue                                                       # the compressed twin is enumerated next to it / the line carries the valve
        seen.add(node.lineno)
        out.append((node.lineno, txt.splitlines()[node.lineno - 1].strip()[:110]))
    return out


def offenders(paths=None) -> list:
    files = paths if paths is not None else sorted(glob.glob(os.path.join(ROOT, "scripts", "*.py")))
    out = []
    for p in files:
        base = os.path.basename(p)
        if base in ("cardfile_lint.py", "catalog_gzip.py"):
            continue
        try:
            txt = io.open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if "cards:ok" in txt:
            continue
        lines = blind_globs(txt) if "cardfile" in txt else suspicious_lines(txt)
        if lines:
            out.append((os.path.relpath(p, ROOT), lines))
    return out


def staged_scripts() -> list:
    try:
        r = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except Exception:                                    # noqa: BLE001
        return []
    out = []
    for ln in (r.stdout or "").splitlines():
        ln = ln.strip().replace("/", os.sep)
        if ln.startswith("scripts" + os.sep) and ln.endswith(".py"):
            p = os.path.join(ROOT, ln)
            if os.path.exists(p):
                out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--staged", action="store_true", help="только файлы готовящегося коммита")
    a = ap.parse_args()
    paths = staged_scripts() if a.staged else None
    off = offenders(paths)
    if not off:
        print("cardfile: карточки читаются через помощник (%s)" % ("проверено файлов: %d" % len(paths) if paths is not None else "все scripts/"))
        return 0
    print("cardfile: %d файл(ов) перебирают *.json в каталоге мимо cardfile (после сжатия увидят ПУСТОЙ каталог):" % len(off))
    for rel, lines in off:
        print("  %s" % rel)
        for i, s in lines[:3]:
            print("     %5d: %s" % (i, s))
    print("  лекарство: cardfile.card_paths(dir) / cardfile.read_json(p); клапан - комментарий cards:ok")
    return 1 if a.strict else 0


if __name__ == "__main__":
    sys.exit(main())
