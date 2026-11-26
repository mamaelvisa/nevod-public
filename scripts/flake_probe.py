#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""FLAKE PROBE: run ONE pytest node N times on the current tree and say whether it is never red, always red or flaky (07.10.2026).

WHY THIS EXISTS. The bundle check of the six-patch set of Saturday 10.10 came back with one red test in one order of six (test_p14_two_starters_on_a_stale_lock_exactly_one_acquires, 287 passed 1 failed), and the files of
all orders were byte-identical, so the red could not be an interaction of the patches. Telling a flaky test from a real defect took two hand-made shell loops (30 and 40 runs of the node, about 10 minutes) and an
hour of reading: on the UNPATCHED tree the node failed 2 runs of 30 with ONE outcome (['acquired', 'stuck'], never two owners). The window's own test step selects that file, so a random red of about 7% would have
rolled a whole window back. Manual work becomes code: this is the loop, with the failure signatures counted.

    python -X utf8 scripts/flake_probe.py tests/test_x.py::test_name [--runs 30] [--cwd DIR] [--timeout 600]
    python -X utf8 scripts/flake_probe.py --self-test

Exit 0 = never red in N runs; 1 = ALWAYS red (a real defect, or a broken node id); 2 = FLAKY (red in some runs only). The failure signatures are printed with their counts (the first 'E ' line of each failing run,
digits folded to N so that 'iteration 46' and 'iteration 197' are ONE signature). A flaky red is a fact about THIS tree: run the probe on the unpatched tree first - a node that is flaky there is not a finding
about a patch. Whether the flake may be absorbed in the test is a separate decision: only when the property the test guards stays as strict, and a mutant of the real bug still turns it red (docs/INFRA_LESSONS.md, 07.10).
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIG_MAX = 140


def run_once(node: str, cwd: str, timeout: float) -> tuple:
    """(returncode or None on timeout, output) of one pytest process over the node."""
    cmd = [sys.executable, "-X", "utf8", "-m", "pytest", "-p", "no:cacheprovider", "-q", "-x", "--tb=short", "-W", "ignore", node]
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "TIMEOUT"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def signature(output: str) -> str:
    """The failure signature of one red run: the first 'E ' line of pytest's short traceback, digits folded to N; else the FAILED/ERROR line; else the last non-empty line."""
    lines = [ln.rstrip() for ln in output.splitlines()]
    for ln in lines:
        if ln.startswith("E ") and ln[1:].strip():
            return re.sub(r"\d+", "N", ln[1:].strip())[:SIG_MAX]
    for ln in lines:
        if ln.startswith(("FAILED", "ERROR")):
            return re.sub(r"\d+", "N", ln.strip())[:SIG_MAX]
    tail = [ln for ln in lines if ln.strip()]
    return re.sub(r"\d+", "N", tail[-1].strip())[:SIG_MAX] if tail else "no output"


def verdict(passed: int, failed: int) -> tuple:
    """(exit code, word): 0 never red, 1 always red, 2 flaky."""
    if failed == 0:
        return 0, "НИ РАЗУ НЕ КРАСНЫЙ"
    if passed == 0:
        return 1, "ВСЕГДА КРАСНЫЙ (настоящий дефект или неверный адрес узла)"
    return 2, "НЕСТАБИЛЬНЫЙ (красный не во всех прогонах)"


def probe(node: str, runs: int, cwd: str, timeout: float, run=run_once, say=print) -> int:
    passed, failed = 0, 0
    sigs: collections.Counter = collections.Counter()
    first_red = None
    for i in range(1, runs + 1):
        rc, out = run(node, cwd, timeout)
        if rc == 0:
            passed += 1
        else:
            failed += 1
            sigs[signature(out)] += 1
            first_red = first_red or i
    code, word = verdict(passed, failed)
    say("узел %s: прогонов %d, зелёных %d, красных %d%s: %s" % (node, runs, passed, failed, (" (первый красный - прогон %d)" % first_red) if first_red else "", word))
    for sig, n in sigs.most_common(8):
        say("  %3d x %s" % (n, sig))
    return code


SAMPLE = '''import pathlib

COUNTER = pathlib.Path(__file__).with_name("counter.txt")


def _bump():
    n = int(COUNTER.read_text()) + 1 if COUNTER.exists() else 1
    COUNTER.write_text(str(n))
    return n


def test_ok():
    assert True


def test_bad():
    assert 1 + 1 == 3, "always red 7"


def test_flaky():
    n = _bump()
    assert n % 2 == 1, "flaky red %d" % n
'''


def self_test() -> int:
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    red = "tests/t.py:12: in test_x\n    assert bad == [], bad[:5]\nE   AssertionError: [(46, ['acquired', 'stuck'])]\nE   assert [(46, ['acquired', 'stuck'])] == []\nFAILED tests/t.py::test_x - AssertionError\n"
    check(signature(red) == "AssertionError: [(N, ['acquired', 'stuck'])]", "the signature is the first 'E ' line with the digits folded (iteration 46 and 197 are one signature)")
    check(signature(red.replace("46", "197")) == signature(red), "two failing runs that differ only in a number have the SAME signature")
    check(signature("FAILED tests/t.py::test_x - boom 3\n") == "FAILED tests/t.py::test_x - boom N", "without an 'E ' line the FAILED line is the signature")
    check(signature("collected 0 items\n\nno tests ran in 0.01s\n") == "no tests ran in N.Ns", "without E and FAILED lines the last non-empty line is the signature")
    check(signature("") == "no output", "an empty output has the signature 'no output'")
    check(len(signature("E   " + "x" * 400)) == SIG_MAX, "a long signature is cut to %d characters" % SIG_MAX)
    check(verdict(5, 0)[0] == 0 and verdict(0, 5)[0] == 1 and verdict(3, 2)[0] == 2 and verdict(1, 29)[0] == 2, "the verdict: no red 0, only red 1, both 2 (one green among 30 is still flaky)")

    # the loop with a stubbed run: counts, first red, signatures, exit code, and the lines said
    seq = iter([(0, ""), (1, red), (0, ""), (1, red.replace("46", "7")), (1, "E   other 1\n")])
    said = []
    code = probe("t::x", 5, ".", 1.0, run=lambda node, cwd, timeout: next(seq), say=said.append)
    check(code == 2 and "зелёных 2, красных 3" in said[0] and "первый красный - прогон 2" in said[0], "the loop: 2 green, 3 red, the first red is run 2, exit 2")
    check(any(ln.strip().startswith("2 x AssertionError: [(N, ['acquired', 'stuck'])]") for ln in said) and any(ln.strip().startswith("1 x other N") for ln in said), "the signatures are counted: 2 x the folded one, 1 x the other")
    check(probe("t::x", 3, ".", 1.0, run=lambda node, cwd, timeout: (0, ""), say=lambda s: None) == 0, "all green: exit 0")
    check(probe("t::x", 3, ".", 1.0, run=lambda node, cwd, timeout: (1, red), say=lambda s: None) == 1, "all red: exit 1")
    tmo = []
    check(probe("t::x", 2, ".", 1.0, run=lambda node, cwd, timeout: (None, "TIMEOUT"), say=tmo.append) == 1 and any("TIMEOUT" in ln for ln in tmo), "a timeout counts as red and carries the signature TIMEOUT")

    # the real thing on a sample file: a never-red, an always-red and a flaky test (red on every second run), each through a real pytest process
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "test_probe_sample.py"), "w", encoding="utf-8") as f:
            f.write(SAMPLE)
        out = []
        c_ok = probe("test_probe_sample.py::test_ok", 3, td, 120.0, say=out.append)
        c_bad = probe("test_probe_sample.py::test_bad", 3, td, 120.0, say=out.append)
        c_flaky = probe("test_probe_sample.py::test_flaky", 4, td, 120.0, say=out.append)
        c_missing = probe("test_probe_sample.py::test_missing", 2, td, 120.0, say=out.append)
        rc_t, out_t = run_once("test_probe_sample.py::test_ok", td, 0.01)                              # a Python start takes far more than 10 ms: a REAL timeout
        check(rc_t is None and out_t == "TIMEOUT", "run_once: a run that exceeds its timeout answers (None, 'TIMEOUT'), never a return code")
        text = "\n".join(out)
        check(c_missing == 1 and "ВСЕГДА КРАСНЫЙ" in text, "a node id that does not exist (pytest exit 4, not 1) is ALWAYS red: exit 1")
        check(c_ok == 0, "a real passing test: exit 0")
        check(c_bad == 1 and "3 x AssertionError: always red N" in text, "a real failing test: exit 1, one signature counted 3 times with the digit folded")
        check(c_flaky == 2 and "зелёных 2, красных 2" in text and "2 x AssertionError: flaky red N" in text, "a real test red on every second run: exit 2, 2 green 2 red, one folded signature counted twice")
    saved = globals()["probe"]
    try:
        globals()["probe"] = lambda node, runs, cwd, timeout, **kw: 2
        check(main(["t::x", "--runs", "3"]) == 2, "main() returns the exit code of probe()")
    finally:
        globals()["probe"] = saved
    print("flake_probe self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("node", nargs="?", help="pytest node id, e.g. tests/test_x.py::test_name")
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--cwd", default=ROOT, help="the tree to run in (default: the repository)")
    ap.add_argument("--timeout", type=float, default=600.0, help="seconds per run")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.node:
        ap.error("a node id is required (or --self-test)")
    return probe(a.node, a.runs, a.cwd, a.timeout)


if __name__ == "__main__":
    sys.exit(main())
