# -*- coding: utf-8 -*-
"""STRICT MUTATION CHECK of a script's --self-test: every mutant is one text replacement, and a mutant counts as KILLED only when the self-test of the mutated copy fails for a reason of its own.

    python -X utf8 scripts/mutation_check.py --script scripts/t553_stage2.py --mutants path/to/mutants.py [--mutants more.py] [--workers 3] [--timeout 90]
    python -X utf8 scripts/mutation_check.py --self-test

A mutants file holds `M = [(label, old, new), ...]` (a literal, read with ast, never executed); `old` must occur EXACTLY ONCE in the script, else the mutant is reported as an ANCHOR problem.

WHY THIS INSTRUMENT EXISTS (06.10.2026, T-553). The earlier harnesses wrote each mutant to scripts/_mut_<name>_N.py.  The self-test of scripts/t553_stage2.py checks the name of its own file in a worker's command line
(`t553_stage2.py`), so EVERY copy failed that one check, and 'killed 26 of 26' was partly the file name: for four mutants the last failed check was the name check.  Recomputed here: the copy lives under the REAL
name in a temporary tree that mirrors the script's path (<tmp>/scripts/t553_stage2.py), the other scripts come from the repository through PYTHONPATH, and a POSITIVE CONTROL runs first: the unmutated copy, in the same
layout, must pass - otherwise the layout is wrong and no mutant means anything.  Every failed check of a mutant is listed (not only the last): a mutant killed by the name or the path alone is not killed.
A mutant that hangs the self-test (a real wait that never ends) is killed too: the hang IS the detection.
The working directory of a copy is its temporary tree: a script that reads repository files by a RELATIVE path fails the positive control (the layout is not for it) instead of touching the real repository.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures as cf
import io
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILED_RE = re.compile(r"^\s+- (.+)$", re.M)         # the project's self-tests print a failed check as '  - <name>'


def load_mutants(path: str) -> list:
    """The M list of a mutants file: the literal assigned to M, parsed with ast (the file is never executed)."""
    with io.open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "M" for t in node.targets):
            return [tuple(m) for m in ast.literal_eval(node.value)]
    raise ValueError("no M list in %s" % path)


def failed_checks(output: str) -> list:
    return FAILED_RE.findall(output)


def run_copy(script_rel: str, text: str, root: str = ROOT, timeout: float = 90.0, args: tuple = ("--self-test",), extra_path: tuple = ()) -> tuple:
    """Run `text` as the script `script_rel` (path relative to the repository) in a temporary tree under the REAL file name.  Returns (returncode or None on timeout, [failed check names], output, seconds)."""
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, *script_rel.replace("\\", "/").split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([os.path.join(root, "scripts"), root, *extra_path])
        t0 = time.time()
        try:
            r = subprocess.run([sys.executable, "-X", "utf8", path, *args], cwd=td, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return None, ["TIMEOUT"], "", time.time() - t0
        out = r.stdout + r.stderr
        return r.returncode, failed_checks(out), out, time.time() - t0


def judge_mutant(label: str, old: str, new: str, source: str, script_rel: str, root: str, timeout: float, args: tuple, extra_path: tuple) -> dict:
    n = source.count(old)
    if n != 1:
        return {"label": label, "verdict": "ANCHOR", "note": "the text to replace occurs %d times" % n, "failed": []}
    rc, failed, out, secs = run_copy(script_rel, source.replace(old, new), root, timeout, args, extra_path)
    if rc is None:
        return {"label": label, "verdict": "killed", "note": "hang (timeout %.0f s)" % timeout, "failed": failed, "seconds": secs}
    if rc == 0:
        return {"label": label, "verdict": "SURVIVED", "note": "the self-test passed", "failed": [], "seconds": secs}
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-1:] or [""]
    return {"label": label, "verdict": "killed", "note": ("%d failed checks" % len(failed)) if failed else "crashed: %s" % tail[0][:80], "failed": failed, "seconds": secs}


def run_all(script: str, mutants: list, root: str = ROOT, workers: int = 3, timeout: float = 90.0, args: tuple = ("--self-test",), extra_path: tuple = (), log=print) -> dict:
    """The positive control, then every mutant.  {'control': (rc, failed), 'results': [...], 'ok': True when the control passed and nothing survived}."""
    script_rel = os.path.relpath(os.path.join(root, script) if not os.path.isabs(script) else script, root).replace("\\", "/")
    with io.open(os.path.join(root, script_rel), encoding="utf-8") as f:
        source = f.read()
    rc, failed, out, secs = run_copy(script_rel, source, root, timeout, args, extra_path)
    log("POSITIVE CONTROL (the unmutated copy under the real name %s): %s, %.1f s" % (script_rel, "passed" if rc == 0 else "FAILED rc=%s %s" % (rc, failed[:3]), secs))
    if rc != 0:
        log(out[-600:])
        return {"control": (rc, failed), "results": [], "ok": False}
    results = []
    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(judge_mutant, lbl, old, new, source, script_rel, root, timeout, args, extra_path) for lbl, old, new in mutants]
        for fut in futs:
            r = fut.result()
            results.append(r)
            log("%-9s %-40s [%s%s]" % (r["verdict"], r["label"][:40], r["note"], ("; " + "; ".join(x[:60] for x in r["failed"][:2])) if r["failed"] and r["failed"] != ["TIMEOUT"] else ""))
    bad = [r for r in results if r["verdict"] != "killed"]
    log("MUTATION: %d killed of %d; not killed: %s" % (len(results) - len(bad), len(results), [(r["label"], r["verdict"]) for r in bad]))
    return {"control": (rc, failed), "results": results, "ok": not bad}


def self_test() -> int:
    bad = []

    def check(name, cond):
        if not cond:
            bad.append(name)
    with tempfile.TemporaryDirectory() as td:
        sd = os.path.join(td, "scripts")
        os.makedirs(sd)
        target = '''# -*- coding: utf-8 -*-
import os
import sys
import time

import demo_helper


def add(a, b):
    return a + b


def slow(n):
    while n > 0:
        n -= 1
    return n


def self_test():
    bad = []
    if add(2, 3) != 5:
        bad.append("add adds")
    if add(-1, 1) != 0:
        bad.append("add handles a negative")
    if slow(3) != 0:
        bad.append("slow ends")
    if os.path.basename(__file__) != "demo_target.py":
        bad.append("the script keeps its own name")
    if demo_helper.VALUE != 7:
        bad.append("the helper comes from the repository path")
    if os.path.exists("root_marker.txt"):
        bad.append("the working directory is the temporary tree")
    if bad:
        print("FAILED")
        for b in bad:
            print("  - " + b)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else 0)
'''
        with io.open(os.path.join(sd, "demo_target.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write(target)
        with io.open(os.path.join(sd, "demo_helper.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("VALUE = 7\n")
        with io.open(os.path.join(td, "root_marker.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("the repository root, which a mutant must not see as its working directory\n")
        mutants = [("add subtracts", "return a + b", "return a - b"),
                   ("equivalent: add in another order", "return a + b", "return b + a"),
                   ("crash", "return a + b", "return a + undefined_name_x"),
                   ("missing anchor", "return a * b", "return a / b"),
                   ("twice anchor", "n", "m")]
        logs = []
        res = run_all("scripts/demo_target.py", mutants, root=td, workers=2, timeout=20.0, log=logs.append)
        by = {r["label"]: r for r in res["results"]}
        check("the positive control passes under the real name", res["control"][0] == 0 and any("POSITIVE CONTROL" in x and "passed" in x for x in logs))
        check("a real mutant is killed by a check of its own", by["add subtracts"]["verdict"] == "killed" and "add adds" in by["add subtracts"]["failed"] and "the script keeps its own name" not in by["add subtracts"]["failed"])
        hang = judge_mutant("slow never ends", "        n -= 1", "        n += 0", target, "scripts/demo_target.py", td, 2.0, ("--self-test",), ())
        check("a hanging mutant is killed (the hang is the detection)", hang["verdict"] == "killed" and "hang" in hang["note"] and hang["failed"] == ["TIMEOUT"])
        check("an equivalent mutant SURVIVES and is reported", by["equivalent: add in another order"]["verdict"] == "SURVIVED" and res["ok"] is False)
        check("a crash is killed and says what crashed", by["crash"]["verdict"] == "killed" and by["crash"]["note"].startswith("crashed: ") and "NameError" in by["crash"]["note"])
        check("a text that is not there is an ANCHOR problem", by["missing anchor"]["verdict"] == "ANCHOR")
        check("a text that occurs twice is an ANCHOR problem", by["twice anchor"]["verdict"] == "ANCHOR")
        check("the summary line names the survivor", any("MUTATION: 2 killed of 5" in x and "equivalent: add in another order" in x for x in logs))
        # THE TRAP this instrument exists for: a copy under another name fails the name check, whatever the mutant
        rc_a, failed_a, _o, _s = run_copy("scripts/_mut_demo_target_0.py", target, root=td, timeout=20.0)
        check("a copy under ANOTHER name fails the name check (what the old harness did to every mutant)", rc_a != 0 and failed_a == ["the script keeps its own name"])
        rc_b, failed_b, _o, _s = run_copy("scripts/demo_target.py", target, root=td, timeout=20.0)
        check("the same copy under the real name passes", rc_b == 0 and failed_b == [])
        # a broken layout is caught by the control, not by a wall of fake kills
        broken = os.path.join(td, "broken")
        os.makedirs(os.path.join(broken, "scripts"))
        with io.open(os.path.join(broken, "scripts", "needs_other.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("import module_that_does_not_exist\n")
        logs2 = []
        res2 = run_all("scripts/needs_other.py", [("x", "import", "import sys, ")], root=broken, workers=1, timeout=20.0, log=logs2.append)
        check("a failing control stops the run before any mutant", res2["ok"] is False and res2["results"] == [] and any("FAILED" in x for x in logs2))
        # mutants file: a literal list, read with ast
        mf = os.path.join(td, "mutants.py")
        with io.open(mf, "w", encoding="utf-8") as f:
            f.write('import os\nM = [("a", "x", "y"), ("b", "return a + b", "return a - b")]\nprint("never executed")\n')
        check("a mutants file is read as a literal, not executed", load_mutants(mf) == [("a", "x", "y"), ("b", "return a + b", "return a - b")])
        with io.open(mf, "w", encoding="utf-8") as f:
            f.write('M = [("a", "x" + "y", "z")]\n')
        try:
            load_mutants(mf)
            raised_expr = False
        except ValueError:
            raised_expr = True
        check("an M list that needs evaluation is refused, not evaluated", raised_expr)
        with io.open(mf, "w", encoding="utf-8") as f:
            f.write("X = 1\n")
        try:
            load_mutants(mf)
            raised = False
        except ValueError:
            raised = True
        check("a file with no M list is refused", raised)
    check("failed_checks reads the project's '  - name' lines", failed_checks("FAILED\n  - one thing\n  - two things\nnot this\n") == ["one thing", "two things"])
    if bad:
        print("mutation_check self-test: FAILED")
        for b in bad:
            print("  - %s" % b)
        return 1
    print("mutation_check self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--script", help="the script whose --self-test is checked (path in the repository)")
    ap.add_argument("--mutants", action="append", default=[], help="a file with M = [(label, old, new), ...]; repeatable")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=90.0, help="seconds a mutant's self-test may run: a hang counts as killed")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.script or not a.mutants:
        ap.print_help()
        return 2
    mutants = []
    for path in a.mutants:
        mutants += load_mutants(path)
    res = run_all(a.script, mutants, workers=a.workers, timeout=a.timeout)
    if res["control"][0] != 0:
        return 2
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
