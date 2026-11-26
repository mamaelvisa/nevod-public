# -*- coding: utf-8 -*-
"""T-573: CLEAN-START RUNS OF 2018-2022 for the candidates of stage 1 and 2 (USDCAD and GBPCHF) - the operator's proposal of 07.10 (through the assistant mailbox), with a second ground from the E4 judge: GBPCHF
could not be judged on the continuous window F3 (profitable: 2 configs of 100), and only a run from a FLAT account after the SNB shock can say whether that was the inherited hangs or the regime.

WHAT. The same 100 fresh configs of each pair (seed 1004, logs/t509/fresh_<SYM>.json) are run on the window W 2018-01-01..2022-05-01 from a CLEAN START (a flat account on the first day: no basket of an earlier year is
inherited, which for a continuous run changes the floor several-fold - memory nevod-floor-depends-on-start-date). Their results on our tape 2022-2026 (F4) already exist from stage 1, so W is the only new compute:
about 2.1 minutes a cell at two workers, about 3.5 hours a pair.

HOW. Nothing of stage 2 is edited: this driver REUSES scripts/t553_stage2.py (the cell, the progress by documents, the covering windows, the judged mini-run, the fold runner) and registers the window W in that
module's state IN ITS OWN PROCESS (and in each worker child it starts): the era windows, the memory figure, the store (logs/t573_clean), the worker command line (this script's `--one`), the identity files of the
mini-run's code lock. The documents are named by the window dates, so they are new files next to the F1 and F3 ones.

THE JUDGED MINI-RUN is the stage-2 one (the window equals W, ticks, cycles, the first cycle inside the window) plus the CLEAN-START check: the first cycle opens in the FIRST WEEK of the window (a run that began
from an inherited book would not).

STATUS: written and self-tested 07.10, NOT LAUNCHED. The launch waits for the operator's word in the chat (docs/tasks.yaml T-573); the chain plan is written by `--write-plans` and started with
scripts/detach_run.py like the T-553 chain. The judge (scripts/t573_judge.py: viability, rho of W against F4, the gate, the pick against the mean, the prediction) is a separate instrument, written BEFORE the cells and run as the LAST step of the chain.

    python -X utf8 scripts/t573_clean_start.py --status
    python -X utf8 scripts/t573_clean_start.py --windows
    python -X utf8 scripts/t573_clean_start.py --ensure-windows
    python -X utf8 scripts/t573_clean_start.py --mini            # ONE cell of the first pair, judged by numbers (heavy: the gate first)
    python -X utf8 scripts/t573_clean_start.py --check-mini      # 0 only when the mini passed AND the code is the code it ran on
    python -X utf8 scripts/t573_clean_start.py --run [--pairs A,B] [--workers 2]
    python -X utf8 scripts/t573_clean_start.py --write-plans     # logs/chains/T573_local.json
    python -X utf8 scripts/t573_clean_start.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t553_stage2 as S                                                                        # noqa: E402

FOLD = "W"
WINDOW = ("2018-01-01", "2022-05-01")
PAIRS = ("USDCAD", "GBPCHF")
STORE = os.path.join(ROOT, "logs", "t573_clean")
EXPECTED_MB = 12000.0                      # stage 1's early cell of 4.5 years peaked at 9.4 GB; W is 4.3 years; generous on purpose
GLUE = ("2017-12-01", "2022-06-01")        # only used when no signed covering window exists (both pairs are covered by the F3 windows)
FILES = ("scripts/t573_clean_start.py",) + tuple(S.FILES)
FIRST_WEEK_END = "2018-01-08"


def child_argv(sym: str, fold: str, name: str) -> list:
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, fold, name]


def register():
    """Add the window W and this driver's identity to t553_stage2's module state of THIS process (nothing on disk). Idempotent. Returns the module that holds the era windows."""
    S.FOLDS[FOLD] = WINDOW
    S.EXPECTED_MB[FOLD] = EXPECTED_MB
    S.GLUE_WINDOW.setdefault(FOLD, GLUE)
    S.STORE = STORE
    S.FILES = FILES
    S.child_argv = child_argv
    if getattr(S.judge_mini, "_t573", False) is False:
        base = S.judge_mini

        def judge(doc: dict, sym: str, fold: str) -> tuple:
            ok, notes = base(doc, sym, fold)
            if fold == FOLD:
                ok2, notes2 = clean_start(doc)
                ok, notes = ok and ok2, notes + notes2
            return ok, notes
        judge._t573 = True
        S.judge_mini = judge
    return S.patch_eras()


def clean_start(doc: dict) -> tuple:
    """(ok, [reasons it is not]): a CLEAN start opens its EARLIEST cycle in the first week of the window - a run that began from an inherited book would open nothing new for days or open in the middle, or
    carry a cycle that opened BEFORE the window. cycles_raw is not sorted by opening time (checked on six F3 documents), so the earliest opening is the minimum, not the first one listed."""
    opens = [str(c.get("open_time")) for c in (doc.get("cycles_raw") or []) if isinstance(c, dict) and c.get("open_time")]
    if not opens:
        return False, ["циклов нет: чистый старт не проверить"]
    first = min(opens)[:10]
    if not (WINDOW[0] <= first <= FIRST_WEEK_END):
        return False, ["самый ранний цикл открыт %s, а у чистого старта он открывается в первую неделю окна (%s..%s)" % (first, WINDOW[0], FIRST_WEEK_END)]
    return True, []


def chain_plans() -> dict:
    py = ["python", "-u", "-X", "utf8", "scripts/t573_clean_start.py"]
    return {"T573_local": {"job": "T573_none_waits", "then": [
        {"cmd": py + ["--ensure-windows"], "heavy": True, "name": "T-573: покрывающие подписанные окна лент 2018-2022 (оба символа покрыты окнами F3, склейки не ждём)"},
        {"cmd": py + ["--mini"], "heavy": True, "name": "T-573: судимый мини-прогон одной ячейки W, чистый старт"},
        {"cmd": py + ["--check-mini"], "name": "T-573: мини-прогон судим и код тот же"},
        {"cmd": py + ["--run"], "heavy": True, "name": "T-573 локально: W 2018-2022 с чистого старта, 100 настроек x пары, два воркера"},
        {"cmd": py + ["--check-mini"], "name": "T-573: код тот же ПОСЛЕ счёта (рабочий каждой ячейки читает скрипт заново: правка во время счёта делает ячейки разными)"},
        {"cmd": py + ["--status"], "name": "T-573 итог счёта"},
        {"cmd": ["python", "-u", "-X", "utf8", "scripts/t573_judge.py", "--run"], "name": "T-573 суд: живость пары, перенос порядка, пол чистого старта, предсказание (docs/reports/T573_clean_start_judge.txt)"}]}}


def run_checked(pairs, workers: int, log=print, check=None, runner=None) -> int:
    """The counting run behind the mini-run's verdict: a mini-run that did not pass (or was not made), or a code that changed after it, REFUSES the run. The chain runner carries on after a failed step, so the
    guard sits here and not only in the plan: a failed --mini must never be followed by seven hours of cells that nobody vouched for."""
    rc = (check or S.check_mini)(store=STORE, log=log)
    if rc != 0:
        log("[T-573] счёт отказан: мини-прогон не пройден (или не было) либо код правился после него (код %s)" % rc)
        return rc
    return (runner or S.run_fold)(FOLD, pairs, workers, log=log)


def write_plans(root: str = ROOT) -> list:
    out = []
    for name, plan in chain_plans().items():
        path = os.path.join(root, "logs", "chains", name + ".json")
        S._write(path, plan)
        out.append(path)
    return out


def status_data(pairs=PAIRS) -> dict:
    cells = {sym: S.progress(sym, FOLD) for sym in pairs}
    rec = S._read(os.path.join(STORE, "mini.json")) or {}
    try:
        wins = S.windows_data(pairs, (FOLD,))
    except Exception as exc:                                                                    # noqa: BLE001
        wins = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}
    return {"at": S._now(), "pairs": list(pairs), "cells": cells, "windows": wins, "mini": {k: rec.get(k) for k in ("ok", "pair", "fold", "cell", "at", "seconds", "notes")}}


def render_status(d: dict) -> str:
    m = d["mini"]
    L = ["T-573 (чистый старт %s..%s) на %s; пары %s" % (WINDOW[0], WINDOW[1], d["at"], ", ".join(d["pairs"])),
         "  мини-прогон: %s" % ("нет" if not m.get("at") else "%s %s %s %s (%s с)" % ("пройден" if m.get("ok") else "НЕ ПРОЙДЕН", m.get("pair"), m.get("fold"), m.get("at"), m.get("seconds")))]
    for sym, c in d["cells"].items():
        L.append("  %-9s готовых ячеек %d из %d" % (sym, c["done"], c["total"]))
    wins = d.get("windows") or {}
    if wins and "error" not in wins:
        L.append("  подписанное окно под ленту:")
        for sym, row in wins.items():
            L.append("    %-8s %s" % (sym, "   ".join("%s %s" % (f, v["state"]) for f, v in row.items())))
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for flag in ("--status", "--json", "--mini", "--windows", "--ensure-windows", "--check-mini", "--run", "--write-plans", "--self-test"):
        ap.add_argument(flag, action="store_true")
    ap.add_argument("--one", nargs=3, metavar=("SYM", "FOLD", "NAME"))
    ap.add_argument("--pairs", default=",".join(PAIRS))
    ap.add_argument("--workers", type=int, default=S.WORKERS)
    a = ap.parse_args(argv)
    pairs = tuple(p for p in a.pairs.split(",") if p)
    if a.self_test:
        return self_test()
    register()
    say = lambda s: print(s.replace("[T-553]", "[T-573]"), flush=True)                     # noqa: E731
    if a.one:
        sym, fold, name = a.one
        S.one(sym, fold, name)
        return 0
    if a.status:
        d = status_data(pairs)
        print(json.dumps(d, ensure_ascii=False, indent=1) if a.json else render_status(d))
        return 0
    if a.write_plans:
        for p in write_plans():
            print("записан план:", os.path.relpath(p, ROOT))
        return 0
    if a.windows:
        for sym, row in S.windows_data(pairs, (FOLD,)).items():
            for fold, v in row.items():
                print("%-8s %s %-15s %s %s..%s дыр %s" % (sym, fold, v["state"], v["window"], v["from"], v["to"], v["gaps"]))
        return 0
    if a.ensure_windows:
        return S.ensure_windows(pairs, (FOLD,), log=say)
    if a.mini:
        return S.mini(log=say, store=STORE, pairs=pairs, fold=FOLD)
    if a.check_mini:
        return S.check_mini(store=STORE, log=say)
    if a.run:
        return run_checked(pairs, a.workers, log=say)
    ap.print_help()
    return 2


# ---- self-test -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def self_test() -> int:
    import tempfile
    bad, n = [], [0]

    def check(name, cond):
        n[0] += 1
        if not cond:
            bad.append(name)

    T = register()
    register()                                                                                  # idempotent: the judge is wrapped once
    check("W joins the era windows next to F1, F3, early and mid", T.COMMON_ERA[FOLD] == WINDOW and "F1" in T.COMMON_ERA and "F3" in T.COMMON_ERA and T.COMMON_ERA["early"] == ("2010-05-20", "2014-12-01"))
    check("the window is the operator's: 2018 to the end of the old tape, inside F3 (so the covering windows of F3 hold it)", WINDOW == ("2018-01-01", "2022-05-01") and S.FOLDS["F3"][0] <= WINDOW[0] and WINDOW[1] <= S.FOLDS["F3"][1])
    check("the store and the memory figure are this driver's", S.STORE == STORE and S.EXPECTED_MB[FOLD] == EXPECTED_MB and S.expected_mb("X", FOLD) == EXPECTED_MB)
    check("the identity of the mini-run's lock names this script and stage 2's files", FILES[0] == "scripts/t573_clean_start.py" and "scripts/t553_stage2.py" in FILES and S.FILES == FILES)
    argv = S.child_argv("USDCAD", FOLD, "f_x")
    check("a worker's command line names THIS script, --one and the cell", argv[-4:] == ["--one", "USDCAD", FOLD, "f_x"] and os.path.basename(argv[4]) == "t573_clean_start.py")
    check("the documents of W are named by the window dates: not the F1 or F3 ones", S.doc_path("USDCAD", FOLD, "f_x") != S.doc_path("USDCAD", "F3", "f_x") and "2018-01-01" in S.doc_path("USDCAD", FOLD, "f_x").replace("_", "-").replace("\\", "-").replace("/", "-"))
    good = {"symbol": "USDCAD", "window": list(WINDOW), "ticks": 30_000_000, "cycles_n": 900, "cycles_raw": [{"open_time": "2018-01-02T00:03:11"}]}
    check("a good clean-start document passes the judge", S.judge_mini(good, "USDCAD", FOLD) == (True, []))
    ok, notes = S.judge_mini({**good, "cycles_raw": [{"open_time": "2018-02-05T00:00:00"}]}, "USDCAD", FOLD)
    check("a first cycle after the first week is NOT a clean start and the reason says so", not ok and any("первую неделю" in x for x in notes))
    ok, notes = S.judge_mini({**good, "cycles_raw": []}, "USDCAD", FOLD)
    check("no cycles is refused", not ok)
    ok, notes = S.judge_mini({**good, "cycles_raw": [{"open_time": "2018-03-01T00:00:00"}, {"open_time": "2018-01-03T05:00:00"}, {"open_time": None}, {}]}, "USDCAD", FOLD)
    check("cycles_raw is NOT sorted: the EARLIEST opening (2018-01-03) counts, not the first one listed (2018-03-01)", ok is True and notes == [])
    ok, notes = S.judge_mini({**good, "cycles_raw": [{"open_time": "2018-01-03T00:00:00"}, {"open_time": "2017-12-20T00:00:00"}]}, "USDCAD", FOLD)
    check("a cycle that opened BEFORE the window (an inherited book) is NOT a clean start, though the first one listed is in the first week", not ok and any("самый ранний" in x for x in notes))
    ok, notes = S.judge_mini({**good, "cycles_raw": [{"open_time": None}, {}]}, "USDCAD", FOLD)
    check("cycles without an opening time are no evidence of a clean start (the reason is 'no cycles', not a made-up date)", not ok and any("циклов нет" in x for x in notes))
    ok, notes = S.judge_mini({**good, "window": ["2014-12-01", "2022-05-01"]}, "USDCAD", FOLD)
    check("the stage-2 refusals still apply (a wrong window)", not ok and any("окно" in x for x in notes))
    check("the judge of the other folds is untouched by the clean-start rule", S.judge_mini({"symbol": "USDCAD", "window": list(S.FOLDS["F3"]), "ticks": 30_000_000, "cycles_n": 900, "cycles_raw": [{"open_time": "2015-03-01T00:00:00"}]}, "USDCAD", "F3") == (True, []))
    plan = chain_plans()["T573_local"]
    steps = [(os.path.basename(s["cmd"][4]), s["cmd"][-1], bool(s.get("heavy"))) for s in plan["then"]]
    check("the plan order is windows, mini, check, run, the same check once more after the cells, status, then the JUDGE as the last step", [(x[0], x[1]) for x in steps] == [("t573_clean_start.py", "--ensure-windows"), ("t573_clean_start.py", "--mini"), ("t573_clean_start.py", "--check-mini"), ("t573_clean_start.py", "--run"), ("t573_clean_start.py", "--check-mini"), ("t573_clean_start.py", "--status"), ("t573_judge.py", "--run")])
    check("the windows, the mini and the run are heavy (one tick driver at a time), the checks, the status and the judge are light", [x[2] for x in steps] == [True, True, False, True, False, False, False])
    import importlib.util
    check("the judge step names a script that exists (found like any module of scripts/, so the check does not depend on where this file sits)", importlib.util.find_spec(os.path.splitext(os.path.basename(plan["then"][-1]["cmd"][4]))[0]) is not None)
    check("the plan waits for no job of its own", plan["job"] == "T573_none_waits")
    with tempfile.TemporaryDirectory() as td:
        paths = write_plans(td)
        check("the plan is written under logs/chains of the given root", len(paths) == 1 and paths[0].endswith(os.path.join("logs", "chains", "T573_local.json")) and json.load(open(paths[0], encoding="utf-8"))["job"] == "T573_none_waits")
    check("the default pairs are the two of the proposal", PAIRS == ("USDCAD", "GBPCHF"))
    ran = []
    msgs = []
    rc_bad = run_checked(PAIRS, 2, log=msgs.append, check=lambda store=None, log=print: 2, runner=lambda fold, pairs, workers, log=print: ran.append((fold, pairs, workers)) or 0)
    check("a mini-run that did not pass (or a changed code) REFUSES the counting run: the runner is never called, the code is passed on, the reason is logged", rc_bad == 2 and ran == [] and any("счёт отказан" in m for m in msgs))
    rc_ok = run_checked(PAIRS, 2, log=msgs.append, check=lambda store=None, log=print: 0, runner=lambda fold, pairs, workers, log=print: ran.append((fold, pairs, workers)) or 3)
    check("with a passed mini-run the counting run starts on the fold W, the pairs and the workers given, and its code is returned (3 = cells still missing)", rc_ok == 3 and ran == [(FOLD, PAIRS, 2)])
    seen = []
    run_checked(PAIRS, 2, log=print, check=lambda store=None, log=print: seen.append(store) or 0, runner=lambda fold, pairs, workers, log=print: 0)
    check("the check reads the store of THIS driver", seen == [STORE])
    import contextlib
    import io as _io
    saved = (S.check_mini, S.run_fold)
    called = []
    try:
        S.check_mini = lambda store=None, identity=None, log=print: 2
        S.run_fold = lambda fold, pairs, workers, log=print, pair_runner=None: called.append(fold) or 0
        with contextlib.redirect_stdout(_io.StringIO()):
            rc_main = main(["--run", "--pairs", "USDCAD"])
        check("main --run goes through the guard: a failed mini-run gives the guard's code and no cell is started", rc_main == 2 and called == [])
        S.check_mini = lambda store=None, identity=None, log=print: 0
        with contextlib.redirect_stdout(_io.StringIO()):
            rc_main = main(["--run", "--pairs", "USDCAD"])
        check("main --run with a passed mini-run starts the fold W", rc_main == 0 and called == [FOLD])
    finally:
        S.check_mini, S.run_fold = saved
    d = {"at": "t", "pairs": ["USDCAD"], "cells": {"USDCAD": {"done": 3, "total": 100, "missing": []}}, "windows": {"USDCAD": {"W": {"state": "signed"}}}, "mini": {}}
    check("the status line shows the cells and the window state", "3 из 100" in render_status(d) and "W signed" in render_status(d))
    print("t573_clean_start self-test: %s (%d checks)" % ("OK" if not bad else "FAILED " + "; ".join(bad), n[0]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
