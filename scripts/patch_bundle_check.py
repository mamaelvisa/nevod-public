#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Verification of live-layer patch bundles on a MINIMAL scratch tree: the protocol of 06-07.10.2026 (T-557, T-561, T-564) as one command.

WHY. A patch of live code (python_bridge/live/*, docs/patches/T5xx/) is applied in a closed-market window by the operator's word, so everything that can be known beforehand must be known:
the bundle test is RED on the unpatched layer (else it proves nothing), the patch applies and the bundle and the live-layer tests are green, several patches apply in ANY order to the SAME
bytes, and the tests are green in the first and the last order. Done by hand three times in one night (and by three independent reviewers, each building their own rig), with scratch copies
of 469 MB each (the whole scripts/ folder came along) that filled the system disk to 90%. This builds the tree from what the patches touch: python_bridge/ (3 MB), the live tests
(4 MB) and the touched scripts, and DELETES it at the end.

CONVENTION. A patch folder docs/patches/Txxx/ holds the patch (`*.patch`, a `git apply`-able diff at the repository root) and `bundle_<name>.py`, the test of the patch. The bundle is installed as
tests/test_<folder lower>_<name>.py (the runbook's names). The live-layer tests are those of the runbook: tests/test_live_*.py without the GUI files, test_t175_live_guards.py,
test_t529_stale_grace.py.

    python -X utf8 scripts/patch_bundle_check.py --patch docs/patches/T557/live_snapshot_curve_off.patch --patch docs/patches/T561/live_preflight_freeze_autoclear.patch \\
        --patch docs/patches/T564/live_server_offset_follow.patch
    python -X utf8 scripts/patch_bundle_check.py --patch P --no-live-tests        # the bundle red/green and the apply only
    python -X utf8 scripts/patch_bundle_check.py --self-test

Reads the real tree, writes ONLY a temporary folder (removed at the end). Exit 0 = every check green."""
# table:ok - a verification instrument: it prints apply codes and test counts, not run results
from __future__ import annotations

import argparse
import hashlib
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_TEST_PATTERNS = (r"^test_live_(?!.*gui).*\.py$", r"^test_t175_live_guards\.py$", r"^test_t529_stale_grace\.py$")
LIVE_TEST_EXCLUDE = ("test_live_watchdog_heal_glue.py",)          # the watchdog's own glue tests: not a driver test
SUPPORT = ("mt5_stub.py", "conftest.py", "__init__.py")
SUPPORT_SCRIPTS = ("live_watchdog.py", "live_freeze_healer.py", "stan_alert.py", "live_pause.py", "provenance.py", "gitenv.py", "tape_files.py")     # tape_files: the T-570 bundle checks that the reader reads what the driver wrote
_RE_DIFF = re.compile(r"^diff --git a/(\S+) b/(\S+)", re.M)
_RE_MINUS = re.compile(r"^--- a/(\S+)", re.M)


def touched(patch_text: str) -> list:
    """The repository-relative files a patch edits, in the order of the file: `diff --git a/X b/X` headers or, in a patch without them (the T-557 and T-561 patches are plain
    `--- a/X` / `+++ b/X` diffs), the `--- a/X` lines. A new file (`--- /dev/null`) has no original to copy and is skipped."""
    found = [(m.start(), m.group(1)) for m in _RE_DIFF.finditer(patch_text)] + [(m.start(), m.group(1)) for m in _RE_MINUS.finditer(patch_text)]
    out = []
    for _pos, a in sorted(found):
        if a not in out:
            out.append(a)
    return out


def bundle_install_name(patch_path: str, bundle_file: str) -> str:
    """tests/test_<folder lower>_<bundle name without 'bundle_'>.py (the runbook's names)."""
    folder = os.path.basename(os.path.dirname(os.path.abspath(patch_path))).lower()
    stem = re.sub(r"^bundle_", "", os.path.splitext(os.path.basename(bundle_file))[0])
    return "test_%s_%s.py" % (folder, stem)


def find_bundles(patch_path: str) -> list:
    folder = os.path.dirname(os.path.abspath(patch_path))
    return sorted(f for f in os.listdir(folder) if re.match(r"^bundle_.*\.py$", f))


def digest(tree: str, rels: list) -> str:
    h = hashlib.sha256()
    for rel in sorted(rels):
        p = os.path.join(tree, *rel.split("/"))
        h.update(rel.encode("utf-8"))
        h.update(open(p, "rb").read() if os.path.exists(p) else b"<missing>")
    return h.hexdigest()[:16]


def sh(cmd: list, cwd: str, timeout: float = 1800.0) -> tuple:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def git_apply(tree: str, patch_abs: str) -> tuple:
    return sh(["git", "-c", "core.autocrlf=false", "apply", patch_abs], tree, 120.0)


def build_base(root: str, patches_abs: list, with_live_tests: bool) -> str:
    """A fresh scratch tree: python_bridge/, the support files of tests/ (and the live tests), the touched scripts, pytest.ini."""
    d = tempfile.mkdtemp(prefix="pbc_")
    if os.path.isdir(os.path.join(root, "python_bridge")):
        shutil.copytree(os.path.join(root, "python_bridge"), os.path.join(d, "python_bridge"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.makedirs(os.path.join(d, "tests"))
    tdir = os.path.join(root, "tests")
    if os.path.isdir(tdir):
        for name in sorted(os.listdir(tdir)):
            live = with_live_tests and name not in LIVE_TEST_EXCLUDE and any(re.match(p, name) for p in LIVE_TEST_PATTERNS)
            if name in SUPPORT or live:
                shutil.copy(os.path.join(tdir, name), os.path.join(d, "tests", name))
    for pa in patches_abs:
        for rel in touched(open(pa, encoding="utf-8", errors="replace").read()):
            src = os.path.join(root, *rel.split("/"))
            dst = os.path.join(d, *rel.split("/"))
            if os.path.exists(src) and not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy(src, dst)
    for name in SUPPORT_SCRIPTS:                                  # the watchdog half of test_t529_stale_grace.py loads scripts/live_watchdog.py by path (first full run: 4 red without it)
        src = os.path.join(root, "scripts", name)
        dst = os.path.join(d, "scripts", name)
        if os.path.exists(src) and not os.path.exists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(src, dst)
    if os.path.exists(os.path.join(root, "pytest.ini")):
        shutil.copy(os.path.join(root, "pytest.ini"), os.path.join(d, "pytest.ini"))
    return d


def clone(base: str) -> str:
    d = tempfile.mkdtemp(prefix="pbc_")
    shutil.rmtree(d)
    shutil.copytree(base, d)
    return d


def install_bundles(tree: str, patches_abs: list) -> list:
    names = []
    for pa in patches_abs:
        for b in find_bundles(pa):
            name = bundle_install_name(pa, b)
            shutil.copy(os.path.join(os.path.dirname(pa), b), os.path.join(tree, "tests", name))
            names.append(name)
    return names


def pytest_run(tree: str, files: list, extra: tuple = ()) -> dict:
    """{'rc', 'passed', 'failed', 'red': [test names], 'green': [test names], 'tail'} of one pytest process over the given test files (names under tests/)."""
    cmd = [sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-W", "ignore", "--rootdir", tree, "-rA"] + [os.path.join("tests", f) for f in files] + list(extra)
    rc, out = sh(cmd, tree)
    red = [l.split("::", 1)[1].split(" ")[0] for l in out.splitlines() if l.startswith("FAILED") and "::" in l]
    green = [l.split("::", 1)[1].split(" ")[0] for l in out.splitlines() if l.startswith("PASSED") and "::" in l]
    m = re.findall(r"(\d+) (passed|failed|error)", out)
    counts = {k: int(n) for n, k in m}
    return {"rc": rc, "passed": counts.get("passed", 0), "failed": counts.get("failed", 0) + counts.get("error", 0), "red": red, "green": green, "tail": out.strip().splitlines()[-1:] or [""]}


def live_files(tree: str, exclude: list | tuple = ()) -> list:
    """The live-layer test files of the tree, minus the bundles installed by name (`exclude`): the first run of the tool on the real patches dropped test_t529_stale_grace.py
    because its name starts like a bundle's (test_t5...), and 22 tests of the stale-batch handling went missing from 'the live layer is green'."""
    d = os.path.join(tree, "tests")
    return sorted(f for f in os.listdir(d) if f not in SUPPORT and f not in exclude and any(re.match(p, f) for p in LIVE_TEST_PATTERNS)) if os.path.isdir(d) else []


def run(patches: list, root: str = ROOT, with_live_tests: bool = True, max_orders: int = 24, say=print, made_out: list | None = None, base_patches: list | tuple = ()) -> list:
    """[(label, ok, detail)] of every check; the scratch trees are removed at the end (`made_out`, when given, receives every path that was created: a test looks them up).
    `base_patches`: patches the ones under test SIT ON (T-569 is written against the tree with T-557 applied): applied once to the base tree, so every check below - the red-before, the apply, the
    orders - runs on HEAD plus them. THEIR BUNDLES ARE INSTALLED TOO and run next to the patch under test, because the window installs every bundle of every patch it applies: a later patch can turn an
    earlier bundle red (07.10: T-569 changed the writer the T-557 bundle used to make its 'old snapshot', two tests went red and the window's test step would have rolled T-557 back with it, and this tool did
    not see it because it did not run the base bundles)."""
    pa = [os.path.abspath(p) for p in patches]
    ba = [os.path.abspath(p) for p in base_patches]
    rows: list = []
    made: list = made_out if made_out is not None else []

    def row(label, ok, detail=""):
        rows.append((label, bool(ok), detail))
        say("[%s] %s%s" % ("OK " if ok else "RED", label, (": " + detail) if detail else ""))

    try:
        base = build_base(root, pa + ba, with_live_tests)
        made.append(base)
        for b in ba:
            rc, out = git_apply(base, b)
            row("base patch %s applies on the tree" % os.path.basename(b), rc == 0, out.strip()[:200])
            if rc != 0:
                return rows                                       # nothing below means anything on a tree the base does not fit
        base_names: list = []
        for b in ba:
            base_names += install_bundles(base, [b])
        if base_names:
            r = pytest_run(base, base_names)
            row("the bundles of the base patches are green on the base tree", r["rc"] == 0 and r["failed"] == 0, "%d passed, %d failed%s" % (r["passed"], r["failed"], (": " + ", ".join(r["red"][:6])) if r["red"] else ""))
        # 1. the bundle of each patch on the UNPATCHED layer
        for p in pa:
            t = clone(base)
            made.append(t)
            names = [bundle_install_name(p, b) for b in find_bundles(p)]
            if not names:
                row("%s: a bundle exists" % os.path.basename(p), False, "no bundle_*.py next to the patch")
                continue
            install_bundles(t, [p])
            r = pytest_run(t, names)
            row("%s: the bundle is RED on the unpatched layer (else it proves nothing)" % os.path.basename(p), r["failed"] >= 1,
                "%d red, %d green by construction" % (r["failed"], r["passed"]))
            shutil.rmtree(t, ignore_errors=True)
        # 2. each patch alone: apply, bundle + live layer
        for p in pa:
            t = clone(base)
            made.append(t)
            rc, out = git_apply(t, p)
            row("%s: applies alone" % os.path.basename(p), rc == 0, out.strip()[:200])
            if rc == 0:
                names = install_bundles(t, [p])
                r = pytest_run(t, names + base_names + (live_files(t, names + base_names) if with_live_tests else []))
                row("%s: the bundle and the live layer are green" % os.path.basename(p), r["rc"] == 0 and r["failed"] == 0,
                    "%d passed, %d failed%s" % (r["passed"], r["failed"], (": " + ", ".join(r["red"][:6])) if r["red"] else ""))
            shutil.rmtree(t, ignore_errors=True)
        # 3. every order: the same bytes
        if len(pa) >= 2:
            rels = sorted({rel for p in pa for rel in touched(open(p, encoding="utf-8", errors="replace").read())})
            digests, rcs, trees = {}, {}, {}
            for order in itertools.islice(itertools.permutations(range(len(pa))), max_orders):
                t = clone(base)
                made.append(t)
                codes = [git_apply(t, pa[i])[0] for i in order]
                key = "->".join(os.path.basename(pa[i]) for i in order)
                digests[key], rcs[key] = digest(t, rels), codes
                if order in ((*range(len(pa)),), (*reversed(range(len(pa))),)):
                    trees[order] = t
                else:
                    shutil.rmtree(t, ignore_errors=True)
            clean = all(set(c) == {0} for c in rcs.values())
            same = len(set(digests.values())) == 1
            row("all %d orders apply cleanly" % len(rcs), clean, "; ".join("%s %s" % (k, c) for k, c in rcs.items() if set(c) != {0})[:300])
            row("all %d orders give byte-identical files" % len(digests), same, "digests: %s" % sorted(set(digests.values())))
            # 4. the tests in the first and the last order
            for order, t in trees.items():
                if not clean:
                    break
                names = install_bundles(t, [pa[i] for i in order])
                r = pytest_run(t, names + base_names + (live_files(t, names + base_names) if with_live_tests else []))
                row("order %s: the bundles and the live layer are green" % "->".join(os.path.basename(os.path.dirname(pa[i])) for i in order), r["rc"] == 0 and r["failed"] == 0,
                    "%d passed, %d failed%s" % (r["passed"], r["failed"], (": " + ", ".join(r["red"][:6])) if r["red"] else ""))
                shutil.rmtree(t, ignore_errors=True)
    finally:
        for d in made:
            shutil.rmtree(d, ignore_errors=True)
    return rows


# ------------------------------------------------------------------ self-test
def self_test() -> int:
    bad = []

    def check(name, ok, detail=""):
        if not ok:
            bad.append("%s %s" % (name, detail))

    check("touched: the files of a diff in header order, once each", touched("diff --git a/x/a.py b/x/a.py\n--- a/x/a.py\n+++ b/x/a.py\ndiff --git a/b.py b/b.py\ndiff --git a/x/a.py b/x/a.py\n") == ["x/a.py", "b.py"])
    check("touched: a plain unified diff without 'diff --git' lines (the T-557 and T-561 patches) is read too, /dev/null skipped",
          touched("--- a/scripts/one.py\n+++ b/scripts/one.py\n@@ -1 +1 @@\n--- a/python_bridge/live/driver.py\n+++ b/python_bridge/live/driver.py\n--- /dev/null\n+++ b/new.py\n") == ["scripts/one.py", "python_bridge/live/driver.py"])
    check("bundle_install_name: the runbook's names", bundle_install_name(os.path.join("docs", "patches", "T564", "p.patch"), "bundle_server_offset_shift.py") == "test_t564_server_offset_shift.py")
    t_start = time.time()
    d = tempfile.mkdtemp(prefix="pbc_selftest_")
    try:
        root = os.path.join(d, "root")
        os.makedirs(os.path.join(root, "python_bridge", "live"))
        os.makedirs(os.path.join(root, "tests"))
        body = "".join("line %d\n" % i for i in range(1, 13))
        with open(os.path.join(root, "python_bridge", "live", "driver.py"), "w", encoding="utf-8", newline="") as f:
            f.write(body)
        with open(os.path.join(root, "tests", "conftest.py"), "w", encoding="utf-8") as f:
            f.write("")
        with open(os.path.join(root, "tests", "test_live_smoke.py"), "w", encoding="utf-8") as f:
            f.write("def test_smoke():\n    assert True\n")
        with open(os.path.join(root, "tests", "test_t529_stale_grace.py"), "w", encoding="utf-8") as f:       # a live-layer file whose name starts like a bundle's (test_t5...)
            f.write("def test_stale_grace_smoke():\n    assert True\n")

        def mk_patch(folder, name, line_no, marker, extra_test):
            """A patch that replaces line `line_no` of driver.py by `marker`, and its bundle (asserts the marker is in the file)."""
            lines = body.splitlines(True)
            new = list(lines)
            new[line_no - 1] = marker + "\n"
            lo, hi = max(0, line_no - 4), min(len(lines), line_no + 3)
            hunk = "".join(" " + l for l in lines[lo:line_no - 1]) + "-" + lines[line_no - 1] + "+" + new[line_no - 1] + "".join(" " + l for l in lines[line_no:hi])
            n = hi - lo
            text = "diff --git a/python_bridge/live/driver.py b/python_bridge/live/driver.py\n--- a/python_bridge/live/driver.py\n+++ b/python_bridge/live/driver.py\n@@ -%d,%d +%d,%d @@\n%s" % (lo + 1, n, lo + 1, n, hunk)
            pd = os.path.join(root, "docs", "patches", folder)
            os.makedirs(pd, exist_ok=True)
            with open(os.path.join(pd, name), "w", encoding="utf-8", newline="") as f:
                f.write(text)
            with open(os.path.join(pd, "bundle_%s.py" % marker.lower()), "w", encoding="utf-8") as f:
                f.write("import os\n\n\ndef test_%s():\n    p = os.path.join(os.path.dirname(__file__), '..', 'python_bridge', 'live', 'driver.py')\n    assert %r in open(p).read()\n%s" % (marker.lower(), marker, extra_test))
            return os.path.join(pd, name)

        pa = mk_patch("TA1", "a.patch", 2, "MARK_A", "")
        pb = mk_patch("TB1", "b.patch", 10, "MARK_B", "")
        pc = mk_patch("TC1", "c.patch", 3, "MARK_C", "")           # shares context with line 2: after A the hunk of C no longer applies
        say = lambda *_a, **_k: None
        made_all: list = []
        rows = run([pa, pb], root=root, say=say, made_out=made_all)
        check("two independent patches: every check is green", rows and all(ok for _l, ok, _d in rows), repr([r for r in rows if not r[1]]))
        check("two independent patches: red-before, alone, orders, identical bytes and tests are all reported", len(rows) >= 7, repr([r[0] for r in rows]))
        live_rows = [d for l, _ok, d in rows if "the bundle and the live layer are green" in l]
        check("the live layer IS run next to the bundle, test_t5xx-named live files included (the bundle + two live smoke tests = 3 passed)", live_rows and all("3 passed" in d for d in live_rows), repr(live_rows))
        order_rows = [(l, d) for l, _ok, d in rows if l.startswith("order ")]
        check("the order tests install EVERY bundle (two bundles + two live smoke tests = 4 passed)", order_rows and all("4 passed" in d for _l, d in order_rows), repr(order_rows))
        check("the order rows name the patch folders in the order they were applied (not the common file prefix)", order_rows and all(("TA1->TB1" in l or "TB1->TA1" in l) for l, _d in order_rows), repr(order_rows))
        rows = run([pa, pc], root=root, say=say, made_out=made_all)
        bad_rows = [r for r in rows if not r[1]]
        check("a conflicting pair is caught as RED (an order that does not apply, or bytes that differ)", any("orders" in r[0] for r in bad_rows), repr(rows))
        os.makedirs(os.path.join(root, "docs", "patches", "TA2"), exist_ok=True)
        shutil.copy(pa, os.path.join(root, "docs", "patches", "TA2", "a_again.patch"))
        shutil.copy(os.path.join(root, "docs", "patches", "TA1", "bundle_mark_a.py"), os.path.join(root, "docs", "patches", "TA2", "bundle_mark_a2.py"))
        rows = run([pa, os.path.join(root, "docs", "patches", "TA2", "a_again.patch")], root=root, say=say, made_out=made_all)
        check("the same change twice applies once and fails once: the orders are RED even though the bytes agree", any("apply cleanly" in r[0] and not r[1] for r in rows) and any("byte-identical" in r[0] and r[1] for r in rows), repr(rows))
        # a patch written against the tree AFTER a base patch: green with --base-patch, red (it does not apply alone) without it
        after_a = body.splitlines(True)
        after_a[1] = "MARK_A\n"
        dep_new = list(after_a)
        dep_new[2] = "MARK_D\n"
        dep_hunk = "".join(" " + l for l in after_a[0:2]) + "-" + after_a[2] + "+" + dep_new[2] + "".join(" " + l for l in after_a[3:6])
        pdd = os.path.join(root, "docs", "patches", "TD1")
        os.makedirs(pdd, exist_ok=True)
        with open(os.path.join(pdd, "d.patch"), "w", encoding="utf-8", newline="") as f:
            f.write("diff --git a/python_bridge/live/driver.py b/python_bridge/live/driver.py\n--- a/python_bridge/live/driver.py\n+++ b/python_bridge/live/driver.py\n@@ -1,6 +1,6 @@\n" + dep_hunk)
        with open(os.path.join(pdd, "bundle_mark_d.py"), "w", encoding="utf-8") as f:
            f.write("import os\n\n\ndef test_mark_d():\n    p = os.path.join(os.path.dirname(__file__), '..', 'python_bridge', 'live', 'driver.py')\n    assert 'MARK_D' in open(p).read()\n")
        pdep = os.path.join(pdd, "d.patch")
        rows = run([pdep], root=root, say=say, made_out=made_all, base_patches=[pa])
        check("a patch that sits on a base patch is green with --base-patch, and the base is reported as applied",
              rows and all(ok for _l, ok, _d in rows) and any("base patch a.patch applies" in l for l, _ok, _d in rows), repr([r for r in rows if not r[1]] or [r[0] for r in rows]))
        rows = run([pdep], root=root, say=say, made_out=made_all)
        check("the same patch WITHOUT its base is RED: it does not apply on HEAD alone", any("applies alone" in r[0] and not r[1] for r in rows), repr(rows))
        rows = run([pa], root=root, say=say, made_out=made_all, base_patches=[pdep])                  # D does not apply on the bare tree: as a BASE it stops the run
        check("a base patch that does not apply stops the run with one RED row", len(rows) == 1 and not rows[0][1] and "base patch" in rows[0][0], repr(rows))
        # a patch under test that turns a BASE patch's bundle red (07.10: T-569 vs the T-557 bundle): caught as RED, which means the base bundles ARE run next to it
        clash_new = list(after_a)
        clash_new[1] = "MARK_E\n"
        clash_hunk = "".join(" " + l for l in after_a[0:1]) + "-" + after_a[1] + "+" + clash_new[1] + "".join(" " + l for l in after_a[2:5])
        pde = os.path.join(root, "docs", "patches", "TE1")
        os.makedirs(pde, exist_ok=True)
        with open(os.path.join(pde, "e.patch"), "w", encoding="utf-8", newline="") as f:
            f.write("diff --git a/python_bridge/live/driver.py b/python_bridge/live/driver.py\n--- a/python_bridge/live/driver.py\n+++ b/python_bridge/live/driver.py\n@@ -1,5 +1,5 @@\n" + clash_hunk)
        with open(os.path.join(pde, "bundle_mark_e.py"), "w", encoding="utf-8") as f:
            f.write("import os\n\n\ndef test_mark_e():\n    p = os.path.join(os.path.dirname(__file__), '..', 'python_bridge', 'live', 'driver.py')\n    assert 'MARK_E' in open(p).read()\n")
        rows = run([os.path.join(pde, "e.patch")], root=root, say=say, made_out=made_all, base_patches=[pa])
        check("a patch that turns a BASE patch's bundle red is caught as RED (the base bundle runs next to it)",
              any("the bundle and the live layer are green" in r[0] and not r[1] and "test_mark_a" in r[2] for r in rows), repr(rows))
        check("the bundles of the base patches are run on the base tree and reported green", any("bundles of the base patches are green" in r[0] and r[1] for r in rows), repr(rows))
        pbad = os.path.join(root, "docs", "patches", "TA1", "bad.patch")
        with open(pbad, "w", encoding="utf-8", newline="") as f:
            f.write(chr(10).join(["diff --git a/python_bridge/live/driver.py b/python_bridge/live/driver.py", "--- a/python_bridge/live/driver.py", "+++ b/python_bridge/live/driver.py",
                                  "@@ -1,3 +1,3 @@", " no such line", "-no such line", "+new", " no such line", ""]))
        rows = run([pbad], root=root, say=say, made_out=made_all)
        check("a patch that does not apply is RED alone", any("applies alone" in r[0] and not r[1] for r in rows), repr(rows))
        # a bundle that does not fail before its patch proves nothing
        pd = os.path.join(root, "docs", "patches", "TA1")
        with open(os.path.join(pd, "bundle_mark_a.py"), "w", encoding="utf-8") as f:
            f.write("def test_always_green():\n    assert True\n")
        rows = run([pa], root=root, say=say, made_out=made_all)
        check("a bundle that is green BEFORE the patch is reported RED", any("RED on the unpatched layer" in r[0] and not r[1] for r in rows), repr(rows))
        check("no scratch folder of the runs above is left behind", made_all and not [x for x in made_all if os.path.exists(x)], repr([x for x in made_all if os.path.exists(x)]))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("self-test patch_bundle_check: " + ("OK" if not bad else "FAILED"))
    for x in bad:
        print("  - " + x)
    return 0 if not bad else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--patch", action="append", default=[], help="a patch of docs/patches/Txxx/ (repeatable: several are checked in every order)")
    ap.add_argument("--base-patch", action="append", default=[], help="a patch the --patch ones sit on (applied first, not checked itself: T-557 under T-569)")
    ap.add_argument("--no-live-tests", action="store_true", help="the bundle and the apply only (a minute instead of ten)")
    ap.add_argument("--max-orders", type=int, default=24)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.patch:
        ap.error("at least one --patch")
    t0 = time.time()
    rows = run(a.patch, with_live_tests=not a.no_live_tests, max_orders=a.max_orders, base_patches=a.base_patch)
    red = [r for r in rows if not r[1]]
    print("\n%d checks, %d red, %.0f s: %s" % (len(rows), len(red), time.time() - t0, "ВСЁ ЗЕЛЁНОЕ" if not red else "КРАСНОЕ: " + "; ".join(r[0] for r in red)))
    return 0 if not red else 1


if __name__ == "__main__":
    sys.exit(main())
