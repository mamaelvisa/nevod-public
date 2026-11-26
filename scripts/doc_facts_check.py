# -*- coding: utf-8 -*-
"""T-322 ITEM 3: THE CONSTANTS THAT THE SESSION-START DOCUMENTS NAME, CHECKED AGAINST THE CODE THAT OWNS THEM.

WHY. The 16.09 audit found six contradictions between STATE.md and LAB_MANUAL.md - the farm's address, the campaign's default
objective, the tester "always", a table of closed tasks, a closed mine, "open 55" against 39 - and every one of them was a prose
copy of a value that lives in code (or in the registry), left to rot. A reader who believes the copy trusts the wrong thing; one
who does not, re-measures what was measured. So the values a reader ACTS on are pinned here, one row per pair:

    (name, the code's own line and a regex with one capture group, [(document, regex with one capture group), ...])

A pair is red in three cases, each with its own message: the code line cannot be read (the constant moved), a document no longer
states the value the way the regex expects (the pair can no longer be checked: EDIT THE ROW, do not silence it), or a document
states a DIFFERENT value than the code (the very defect). scripts/preflight.py runs this on every commit.

    python -X utf8 scripts/doc_facts_check.py
    python -X utf8 scripts/doc_facts_check.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: (name, (code file, regex), [(document, regex), ...]) - every regex has exactly one capture group; the code regex is
#: MULTILINE and matched with search(), a document regex is matched with findall() and EVERY hit must equal the code's value
FACTS = [
    ("farm address = FARM_HOST",
     ("python_bridge/fleet_policy.py", r'^FARM_HOST\s*=\s*"worker@([\d.]+)"'),
     [("LAB_MANUAL.md", r"`worker@([\d.]+)`\s*=\s*`fleet_policy\.FARM_HOST`"),
      ("STATE.md", r"`worker@([\d.]+)`\s*\(=\s*`fleet_policy\.FARM_HOST`")]),
    ("campaign objective = DEFAULT_SINGLE_OBJECTIVE",
     ("python_bridge/optimize_supervisor_config_fast.py", r'^DEFAULT_SINGLE_OBJECTIVE\s*=\s*"(\w+)"'),
     [("LAB_MANUAL.md", r"DEFAULT `(\w+)` since 2026-08-15")]),
    ("recipe leverage = --account-leverage default",
     ("python_bridge/optimize_supervisor_config_fast.py", r'add_argument\("--account-leverage",\s*type=int,\s*default=(\d+)'),
     [("LAB_MANUAL.md", r"--account-leverage (\d+)")]),
    ("STATE.md cap (KB) = preflight.SIZE_CAPS_KB",
     ("scripts/preflight.py", r'"STATE\.md":\s*(\d+)'),
     [("STATE.md", r"потолок (\d+) КБ"), ("LAB_MANUAL.md", r"STATE cap (\d+) KB"),
      ("CLAUDE.md", r"INDEX capped at (\d+) KB")]),
    ("fresh findings cap = FRESH_CAP",
     ("scripts/findings_rotate.py", r"^FRESH_CAP\s*=\s*(\d+)"),
     [("CLAUDE.md", r"capped \((\d+) bullets\)")]),
    # T-472: the hours another session must wait before it may take the duty record (the writer's rule; boot_recovery has no window)
    ("duty-record silence window (h) = DUTY_SILENCE_H",
     ("scripts/session_start.py", r"^DUTY_SILENCE_H\s*=\s*(\d+)\.0\b"),
     [("docs/CLAUDE_HARNESS.md", r"silent for (\d+) h")]),
]


def read(root: str, rel: str) -> str:
    with io.open(os.path.join(root, *rel.split("/")), encoding="utf-8", errors="replace") as f:
        return f.read()


def check(facts=FACTS, root: str = ROOT) -> list:
    """[problem lines]; empty means every pair holds."""
    bad = []
    for name, (cfile, cre), docs in facts:
        try:
            m = re.search(cre, read(root, cfile), re.M)
        except OSError as e:
            bad.append("%s: файл кода %s не читается (%s)" % (name, cfile, e))
            continue
        if not m:
            bad.append("%s: в %s нет строки по образцу %r - константа переехала, поправить строку таблицы" % (name, cfile, cre))
            continue
        want = m.group(1)
        for doc, dre in docs:
            try:
                got = re.findall(dre, read(root, doc))
            except OSError as e:
                bad.append("%s: документ %s не читается (%s)" % (name, doc, e))
                continue
            if not got:
                bad.append("%s: %s больше не называет значение по образцу %r - пару нельзя проверить, поправить строку "
                           "таблицы doc_facts_check.FACTS, а не глушить проверку" % (name, doc, dre))
            for g in got:
                if g != want:
                    bad.append("%s: %s пишет %r, а код (%s) - %r" % (name, doc, g, cfile, want))
    return bad


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp(prefix="doc_facts_")
    os.makedirs(os.path.join(d, "code"))
    io.open(os.path.join(d, "code", "c.py"), "w", encoding="utf-8").write('X = 1\nHOST = "worker@192.0.2.40"\n')
    io.open(os.path.join(d, "doc.md"), "w", encoding="utf-8").write("farm `worker@192.0.2.40` = `HOST`\nand again `worker@192.0.2.40` = `HOST`\n")
    facts = [("host", ("code/c.py", r'^HOST\s*=\s*"worker@([\d.]+)"'), [("doc.md", r"`worker@([\d.]+)`\s*=\s*`HOST`")])]
    assert check(facts, d) == []
    # a document that disagrees with the code: red, naming both values
    io.open(os.path.join(d, "doc.md"), "w", encoding="utf-8").write("farm `worker@192.0.2.40` = `HOST`\n")
    bad = check(facts, d)
    assert len(bad) == 1 and "'192.0.2.40'" in bad[0] and "'192.0.2.40'" in bad[0], bad
    # a document that stopped stating the value: red, saying the ROW must be edited
    io.open(os.path.join(d, "doc.md"), "w", encoding="utf-8").write("nothing here\n")
    assert "нельзя проверить" in check(facts, d)[0]
    # a constant that moved out of the code file: red
    io.open(os.path.join(d, "code", "c.py"), "w", encoding="utf-8").write("X = 1\n")
    assert "переехала" in check(facts, d)[0]
    # the real table holds on the real tree (this is the check that runs on every commit)
    real = check()
    assert real == [], real
    print("doc_facts_check self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    bad = check()
    if bad:
        print("КОНСТАНТЫ ДОКУМЕНТОВ РАСХОДЯТСЯ С КОДОМ (T-322):")
        for b in bad:
            print("  " + b)
        return 1
    if not a.quiet:
        print("константы документов сверены с кодом: %d пар" % len(FACTS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
