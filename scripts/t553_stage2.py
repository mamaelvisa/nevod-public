# -*- coding: utf-8 -*-
"""T-553: STAGE 2 OF THE T-528 CAMPAIGN - the fold runner (the same 100 fresh candidates of a pair on two NEW periods).

WHAT. Stage 1 (T-547) ranked each pair's 100 fresh random configs on three periods: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 (only for the pairs the screen sent on) and ours 2022-06-01..2026-07-15
(the farm). Stage 2 (docs/reports/cloud_dn-05-campaign-design.md, 3.2) adds two folds so that "select on three, judge on the fourth" has four to rotate over:
    F1 2008-02-01..2010-05-20   (Lehman)                       - new
    F3 2014-12-01..2022-05-01   (SNB 2015-01-15, Brexit, COVID) - new; NOT the window of stage 1's mid (that one starts 2015-01-20), so its cells are new runs
THE PAIRS are the ones that passed stage 1: USDCAD and GBPCHF at 05.10 08:07 (the operator's word of 08:03 through assistant, T-553); EURCAD is "lax" (early->ours not allowed) and is NOT taken without his word; more pairs only
by `--pairs`, i.e. by his word.

HOW. Nothing the running campaign holds is edited: this driver PATCHES `t508_floor_levers.COMMON_ERA` IN ITS OWN PROCESS (F1 and F3 are added next to early and mid, nothing on disk), so that the rank-transfer driver's
`run_pair` finds its windows, and it starts ITS OWN one-cell workers (`--one`, gate-visible by name) which patch the same dict and call `t509_rank_transfer.run_one`: the same engine call, the same document
naming (`t485_reserve.hist_path(sym, d0, d1, arm, sub)`), the same resume identity. The memory estimate of a cell is a constant per fold (no champion document of the fold exists to read it from).
DATA (read 05.10 08:20 from the history cache D:\\Nevod_tick_cache_duka_hist, never assumed): a run needs a SIGNED covering tick window of [start - 19 days, end] (t485_reserve.ensure_signed). USDCAD has both
(2008-01-01..2015-03-01 for F1, 2014-03-01..2022-06-01 for F3). GBPCHF has F1 (2008-01-01..2015-01-01) but NO window covers F3: the nearest are 2013-06-01..2016-01-01 and 2015-01-01..2022-06-01, and a long unsigned
merge made at run time is refused (SIGN_MAX_DAYS 1200), so the window 2014-11-01..2022-06-01 is glued from the monthly files and signed BEFORE the F3 cells (`--ensure-windows`, the phase-2 machinery of
scripts/t531_phase2.py: one stream to the feed, about 2 GB on D:), a heavy step of its own.
The chain (logs/chains/T553_local.json, plans written by `--write-plans`) is:  wait until the T-547 LOCAL chain family has finished  ->  covering windows  ->  judged mini-run of ONE cell  ->  the mini's identity check  ->  F1  ->  F3.
Every compute step is `heavy: true` (the machine holds one heavy tick driver at a time, scripts/heavy_gate.py), the wait is NOT: it must see the whole T-547 family, gaps between its heavy steps included
(a gate alone would let this chain grab the machine in the minutes between T-547's early and mid steps and reorder the queue).

    python -X utf8 scripts/t553_stage2.py --status [--json]        # cells per pair and fold, the mini, the T-547 family
    python -X utf8 scripts/t553_stage2.py --windows                 # per pair and fold: is there a SIGNED covering tick window (read-only)
    python -X utf8 scripts/t553_stage2.py --ensure-windows         # glue and sign what is missing (phase-2 machinery), pairs and folds of the plan
    python -X utf8 scripts/t553_stage2.py --mini                   # ONE cell of F1, judged by numbers (the window, the ticks, the first cycle's date)
    python -X utf8 scripts/t553_stage2.py --check-mini             # 0 only when the mini passed AND the code is the code it ran on
    python -X utf8 scripts/t553_stage2.py --run F1|F3 [--pairs A,B] [--workers 2]
    python -X utf8 scripts/t553_stage2.py --wait-slot [--patience-h 72]
    python -X utf8 scripts/t553_stage2.py --write-plans            # logs/chains/T553_local.json (launch it with scripts/detach_run.py like the T-547 chains)
    python -X utf8 scripts/t553_stage2.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

FOLDS = {"F1": ("2008-02-01", "2010-05-20"), "F3": ("2014-12-01", "2022-05-01")}
PAIRS = ("USDCAD", "GBPCHF")
SOURCE = "fresh"
WORKERS = 2
STORE = os.path.join(ROOT, "logs", "t553_stage2")
LOCAL_FAMILY = "T547_local"
#: a SHORT chain queued behind the same campaign goes first (T-556: three four-year twin runs and a report, about an hour): the heavy gate is first come first served, stage 2 runs for a day or more,
#: and a chain that checks the gate the instant its predecessor ends would starve the short one for days (found 06.10, before it happened)
SHORT_FIRST_FAMILY = "T556_local"
#: resident memory one cell is likely to need, MB (stage 1's early cell of 4.5 years peaked at 9.4 GB; a fold of 2.3 years is lighter, one of 7.4 years heavier; generous on purpose)
EXPECTED_MB = {"F1": 12000.0, "F3": 22000.0}
PREROLL_DAYS = 19                                            # the engine's pre-roll before a run's first day (T-470): the covering window must start this much earlier
SIGN_MAX_DAYS = 1200                                         # t485_reserve.SIGN_MAX_DAYS: a longer UNSIGNED covering window is refused at run time
#: the whole-month window glued for a fold when no signed covering one exists (starts a month before the fold's pre-roll, ends after the fold's last month)
GLUE_WINDOW = {"F1": ("2008-01-01", "2010-06-01"), "F3": ("2014-11-01", "2022-06-01")}
#: the files a mini-run vouches for (this driver, the rank-transfer driver, the engine's run path, the era windows)
FILES = ("scripts/t553_stage2.py", "scripts/t509_rank_transfer.py", "scripts/t485_reserve.py", "scripts/t508_floor_levers.py")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _read(path: str, default=None):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def patch_eras():
    """Add F1 and F3 to the era windows of THIS process (nothing is written anywhere) and return the module that holds them."""
    import t508_floor_levers as T
    T.COMMON_ERA.update(FOLDS)
    return T


def _t9():
    patch_eras()
    import t509_rank_transfer as T9
    return T9


def candidate_names(sym: str) -> list:
    """The candidates of the pair's fresh set that have a run of their own (the champion and the empty patch do not)."""
    c = _t9()._cands(sym, SOURCE)
    return [nm for nm in c["chosen"] if nm not in ("champion", "noop")]


def doc_path(sym: str, fold: str, name: str) -> str:
    import t485_reserve as R
    d0, d1 = FOLDS[fold]
    return R.hist_path(sym, d0, d1, arm=name, sub=_t9().SUB)


def progress(sym: str, fold: str, names=None) -> dict:
    """{'total', 'done', 'missing'} by the existence of the cell's document (read-only: R.resume would move a stale file aside, the runner does that, a status must not)."""
    names = candidate_names(sym) if names is None else names
    missing = [nm for nm in names if not os.path.exists(doc_path(sym, fold, nm))]
    return {"total": len(names), "done": len(names) - len(missing), "missing": missing}


# ---- data: the covering signed windows -------------------------------------------------------------------------------------------------------------------------------------------------
def _find_covering(sym: str, lo, hi):
    """The path of the covering tick window the engine would use, or None (the same call as t485_reserve.ensure_signed)."""
    from python_bridge import tick_cache
    import t470_history as H
    return tick_cache._find_covering_window(sym, lo, hi, H.CACHE)


def covering(sym: str, fold: str, finder=None, quality=None) -> dict:
    """{'state', 'window', 'from', 'to', 'gaps'}: 'signed' (the run goes), 'unsigned_short' (the run signs it itself), 'unsigned_long' (the run REFUSES it) or 'missing' (the run stops: no covering window)."""
    import datetime as dt
    d0, d1 = (dt.date.fromisoformat(x) for x in FOLDS[fold])
    lo, hi = dt.datetime.combine(d0 - dt.timedelta(days=PREROLL_DAYS), dt.time()), dt.datetime.combine(d1, dt.time())
    path = (finder or _find_covering)(sym, lo, hi)
    if path is None:
        return {"state": "missing", "window": None, "from": None, "to": None, "gaps": 0}
    q = (quality or (lambda p: _read(p + ".quality.json", {}) or {}))(path)
    w0, w1 = str(q.get("date_from") or "")[:10], str(q.get("date_to") or "")[:10]
    gaps = len(q.get("gaps") or [])
    signed = bool(q.get("verified")) or not gaps
    try:
        days = (dt.date.fromisoformat(w1) - dt.date.fromisoformat(w0)).days
    except ValueError:
        days = SIGN_MAX_DAYS + 1                                 # a window whose report cannot be read is not trusted
    state = "signed" if signed else ("unsigned_short" if days <= SIGN_MAX_DAYS else "unsigned_long")
    return {"state": state, "window": os.path.basename(path), "from": w0, "to": w1, "gaps": gaps}


def windows_data(pairs=PAIRS, folds=tuple(FOLDS), finder=None, quality=None) -> dict:
    out = {}
    for sym in pairs:
        out[sym] = {}
        for fold in folds:
            try:
                out[sym][fold] = covering(sym, fold, finder, quality)
            except Exception as exc:                              # noqa: BLE001
                out[sym][fold] = {"state": "error", "window": "%s: %s" % (type(exc).__name__, str(exc)[:120]), "from": None, "to": None, "gaps": 0}
    return out


NEEDS_GLUE = ("missing", "unsigned_long")


def ensure_windows(pairs=PAIRS, folds=tuple(FOLDS), log=print, finder=None, quality=None, plan_of=None, run_of=None, free_gb=None) -> int:
    """Glue and sign the fold windows that have no usable covering one, through the phase-2 machinery (scripts/t531_phase2.py steps and run: one stream, the monthly files, T-470 signing). A pair and fold already
    covered by a SIGNED window costs nothing (idempotent). 0 = every pair and fold has a usable window, 2 = a step was refused or months are missing, 3 = no disk room."""
    import shutil
    import t531_phase2 as P2
    import t470_history as H
    plan_of = plan_of or (lambda syms, win: P2.steps(syms, win))
    run_of = run_of or (lambda pl, gb: P2.run(pl, gb, log=log))
    free_gb = free_gb if free_gb is not None else shutil.disk_usage(os.path.splitdrive(H.CACHE)[0] + os.sep).free / 2 ** 30
    worst = 0
    data = windows_data(pairs, folds, finder, quality)
    for fold in folds:
        need = [sym for sym in pairs if data[sym][fold]["state"] in NEEDS_GLUE]
        for sym in pairs:
            log("[T-553] %s %s: окно %s (%s)" % (sym, fold, data[sym][fold]["window"] or "нет", data[sym][fold]["state"]))
        if not need:
            continue
        pl = plan_of(tuple(need), GLUE_WINDOW[fold])
        log("[T-553] %s: склеить и подписать %s окном %s..%s (шагов %d, дыры в месяцах: %s)" % (fold, ", ".join(need), *GLUE_WINDOW[fold], len(pl["steps"]), pl["missing"] or "нет"))
        rc = run_of(pl, free_gb)
        worst = max(worst, rc)
    if worst:
        return worst
    after = windows_data(pairs, folds, finder, quality)
    still = ["%s %s" % (sym, fold) for sym in pairs for fold in folds if after[sym][fold]["state"] in NEEDS_GLUE]
    if still:
        log("[T-553] окон всё ещё нет: %s" % ", ".join(still))
        return 2
    return 0


# ---- one cell, and the pool around it -----------------------------------------------------------------------------------------------------------------------------------------------------
def one(sym: str, fold: str, name: str, log=print) -> str:
    """The worker: one candidate on one fold, through the rank-transfer driver's own run_one (the era windows are patched into this process)."""
    return _t9().run_one(sym, fold, name, log=log, source=SOURCE)


def child_argv(sym: str, fold: str, name: str) -> list:
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, fold, name]


def expected_mb(sym: str, fold: str) -> float:
    return EXPECTED_MB[fold]


def run_fold(fold: str, pairs=PAIRS, workers: int = WORKERS, log=print, pair_runner=None) -> int:
    """All missing cells of the pairs on one fold, a pair after another, `workers` at a time (the rank-transfer driver's run_pair, with this driver's workers and memory figures). 0 = complete, 3 = cells still missing."""
    T9 = _t9()
    os.makedirs(STORE, exist_ok=True)

    def starter(sym):
        return lambda e, nm: subprocess.Popen(child_argv(sym, e, nm), cwd=ROOT, stdout=open(os.path.join(STORE, "run_%s_%s_%s.log" % (sym, e, nm)), "a", encoding="utf-8"),
                                              stderr=subprocess.STDOUT)
    runner = pair_runner or (lambda sym: T9.run_pair(sym, [fold], workers, log=log, starter=starter(sym), expected=expected_mb, source=SOURCE))
    left = 0
    for sym in pairs:
        pr = progress(sym, fold)
        if pr["missing"]:
            log("[T-553] %s %s: осталось %d из %d" % (sym, fold, len(pr["missing"]), pr["total"]))
            try:
                rc = runner(sym)
            except Exception as exc:                                  # noqa: BLE001
                rc = "исключение %s: %s" % (type(exc).__name__, str(exc)[:200])
            log("[T-553] %s %s: проход закончен, код %s" % (sym, fold, rc))
            pr = progress(sym, fold)
        left += len(pr["missing"])
        st = _read(os.path.join(STORE, "state.json"), {}) or {}
        st.setdefault("folds", {}).setdefault(fold, {})[sym] = {"done": pr["done"], "total": pr["total"], "missing": pr["missing"], "at": _now()}
        _write(os.path.join(STORE, "state.json"), st)
    log("[T-553] %s: %s" % (fold, "готово" if not left else "не хватает %d ячеек (резюмируемо: повторный запуск доделает)" % left))
    return 0 if not left else 3


# ---- the judged mini-run -------------------------------------------------------------------------------------------------------------------------------------------------------------------
def judge_mini(doc: dict, sym: str, fold: str) -> tuple:
    """(ok, [reasons it is not]) for the document of the mini cell. The numbers that could only be there if the fold's path worked: the window is the FOLD's, the engine saw ticks, cycles were made,
    and the first cycle opened INSIDE the fold's dates (a run that silently fell back to another window would open in 2010-05 or later for F1)."""
    d0, d1 = FOLDS[fold]
    bad = []
    if doc.get("symbol") != sym:
        bad.append("символ документа %r, ждали %r" % (doc.get("symbol"), sym))
    if list(doc.get("window") or []) != [d0, d1]:
        bad.append("окно документа %r, ждали %r" % (doc.get("window"), [d0, d1]))
    if not (doc.get("ticks") or 0) > 1_000_000:
        bad.append("тиков %r: движок почти ничего не видел" % doc.get("ticks"))
    if not (doc.get("cycles_n") or 0) > 0:
        bad.append("циклов нет")
    cyc = doc.get("cycles_raw") or []
    if cyc:
        first = str(cyc[0].get("open_time") or "")[:10]
        if not (d0 <= first <= d1):
            bad.append("первый цикл открыт %s, вне окна %s..%s" % (first, d0, d1))
    return (not bad), bad


def code_identity(root: str = ROOT) -> dict:
    import code_stamp as C
    ident = {os.path.basename(p): C.sha_file(os.path.join(root, p)) for p in FILES}
    ident["core"] = C.core_sha(root)
    return ident


def mini(log=print, store: str = STORE, runner=None, pairs=PAIRS, fold: str = "F1", timeout_s: float = 3600.0) -> int:
    """ONE cell of the first pair on the first fold, started as the chain's workers are (`--one`), judged by numbers; the verdict and the code identity go to mini.json. 0 = passed."""
    import gzip
    sym = pairs[0]
    name = candidate_names(sym)[0]
    path = doc_path(sym, fold, name)
    t0 = time.time()
    if runner is None:
        p = subprocess.run(child_argv(sym, fold, name), cwd=ROOT, timeout=timeout_s, capture_output=True, text=True, encoding="utf-8", errors="replace")
        rc, tail = p.returncode, (p.stdout or "")[-400:] + (p.stderr or "")[-400:]
    else:
        rc, tail = runner(sym, fold, name), ""
    rec = {"pair": sym, "fold": fold, "cell": name, "rc": rc, "seconds": round(time.time() - t0, 1), "at": _now(), "ok": False, "notes": []}
    if rc != 0 or not os.path.exists(path):
        rec["notes"] = ["рабочий вышел с кодом %r, документа %s %s" % (rc, "нет" if not os.path.exists(path) else "есть", os.path.basename(path)), tail]
    else:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            doc, rec["notes"] = None, ["документ не читается: %s" % exc]
        if doc is not None:
            ok, notes = judge_mini(doc, sym, fold)
            rec.update({"ok": ok, "notes": notes, "ticks": doc.get("ticks"), "cycles_n": doc.get("cycles_n"), "peak_memory_mb": doc.get("peak_memory_mb"), "seconds_engine": doc.get("seconds")})
    rec["identity"] = code_identity()
    _write(os.path.join(store, "mini.json"), rec)
    log("[T-553] мини-прогон %s %s %s: %s %s" % (sym, fold, name, "ПРОЙДЕН" if rec["ok"] else "НЕ ПРОЙДЕН", "; ".join(rec["notes"])[:300]))
    return 0 if rec["ok"] else 2


def check_mini(store: str = STORE, identity=None, log=print) -> int:
    rec = _read(os.path.join(store, "mini.json"))
    if not rec or not rec.get("ok"):
        log("[T-553] мини-прогон не пройден или не было (logs/t553_stage2/mini.json): запустить --mini")
        return 2
    now = (identity or code_identity)()
    moved = sorted(k for k in set(now) | set(rec.get("identity") or {}) if (rec.get("identity") or {}).get(k) != now.get(k))
    if moved:
        log("[T-553] код правился ПОСЛЕ мини-прогона (%s): мини-прогон заново, потом цепочка (CLAUDE.md: после любой правки кода мини-прогон ДО длинного)" % ", ".join(moved))
        return 2
    log("[T-553] мини-прогон %s %s пройден %s, код тот же" % (rec.get("pair"), rec.get("fold"), rec.get("at")))
    return 0


# ---- the wait, the plans, the status -------------------------------------------------------------------------------------------------------------------------------------------------------
def wait_slot(patience_h: float = 72.0, poll: float = 60.0, family=None, sleep=time.sleep, clock=time.time, log=print, ahead=None) -> int:
    """Block until the T-547 LOCAL chain family has finished AND the short chain that goes first (SHORT_FIRST_FAMILY) is not running: 0 = done, 4 = the campaign FAILED (a human decides: stage 2 must not start
    behind a broken campaign), 5 = patience over.  A short chain that FAILED does not hold stage 2 back."""
    family = family or (lambda: __import__("t528_stage1_cheap").family_state(LOCAL_FAMILY))
    ahead = ahead or (lambda: __import__("t528_stage1_cheap").family_state(SHORT_FIRST_FAMILY))
    t0, last, last_ahead = clock(), None, None
    while True:
        st = family()
        if st != last:
            log("[T-553] семья %s: %s" % (LOCAL_FAMILY, st))
            last = st
        if st == "done":
            ah = ahead()
            if ah != "running":
                return 0
            if ah != last_ahead:
                log("[T-553] жду короткую цепочку %s (двойники T-556, около часа): она идёт первой, ворота отдаются по очереди прихода" % SHORT_FIRST_FAMILY)
                last_ahead = ah
        if st == "failed":
            log("[T-553] цепочка %s упала: этап 2 не стартует за сломанной кампанией, решает человек" % LOCAL_FAMILY)
            return 4
        if clock() - t0 > patience_h * 3600.0:
            log("[T-553] %.0f ч ожидания вышли, семья %s всё ещё %s: выхожу (цепочку можно перезапустить)" % (patience_h, LOCAL_FAMILY, st))
            return 5
        sleep(poll)


def chain_plans(root: str = ROOT) -> dict:
    py = ["python", "-u", "-X", "utf8", "scripts/t553_stage2.py"]
    return {"T553_local": {"job": "T553_none_waits", "then": [
        {"cmd": py + ["--wait-slot"], "name": "T-553: ждёт, пока цепочка T-547 закончится целиком"},
        {"cmd": py + ["--ensure-windows"], "heavy": True, "name": "T-553: покрывающие подписанные окна лент (GBPCHF F3 склеить и подписать)"},
        {"cmd": py + ["--mini"], "heavy": True, "name": "T-553: судимый мини-прогон одной ячейки F1"},
        {"cmd": py + ["--check-mini"], "name": "T-553: мини-прогон судим и код тот же"},
        {"cmd": py + ["--run", "F1"], "heavy": True, "name": "T-553 локально: F1 2008-2010, 100 настроек x пары, два воркера"},
        {"cmd": py + ["--run", "F3"], "heavy": True, "name": "T-553 локально: F3 2014-2022, 100 настроек x пары, два воркера"},
        {"cmd": py + ["--status"], "name": "T-553 итог счёта"}]}}


def write_plans(root: str = ROOT) -> list:
    out = []
    for name, plan in chain_plans(root).items():
        path = os.path.join(root, "logs", "chains", name + ".json")
        _write(path, plan)
        out.append(path)
    return out


def status_data(pairs=PAIRS, store: str = STORE) -> dict:
    cells = {}
    for sym in pairs:
        try:
            cells[sym] = {fold: progress(sym, fold) for fold in FOLDS}
        except Exception as exc:                                       # noqa: BLE001
            cells[sym] = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:160])}
    rec = _read(os.path.join(store, "mini.json")) or {}
    try:
        fam = __import__("t528_stage1_cheap").family_state(LOCAL_FAMILY)
    except Exception as exc:                                           # noqa: BLE001
        fam = "?: %s" % type(exc).__name__
    try:
        wins = windows_data(pairs)
    except Exception as exc:                                           # noqa: BLE001
        wins = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}
    return {"at": _now(), "pairs": list(pairs), "cells": cells, "windows": wins, "mini": {k: rec.get(k) for k in ("ok", "pair", "fold", "cell", "at", "seconds", "notes")}, "t547_local": fam}


def render_status(d: dict) -> str:
    L = ["T-553 (T-528 этап 2) на %s; пары %s; цепочка T-547 локальная: %s" % (d["at"], ", ".join(d["pairs"]), d["t547_local"]),
         "  мини-прогон: %s" % ("нет" if not d["mini"].get("at") else "%s %s %s %s (%s с)" % ("пройден" if d["mini"].get("ok") else "НЕ ПРОЙДЕН", d["mini"].get("pair"), d["mini"].get("fold"), d["mini"].get("at"), d["mini"].get("seconds"))),
         "  пара       " + "   ".join("%-14s" % ("%s (%s..%s)" % (f, *FOLDS[f]))[:14] for f in FOLDS) + "   (готовых ячеек из)"]
    for sym, row in d["cells"].items():
        if "error" in row:
            L.append("  %-9s  %s" % (sym, row["error"]))
            continue
        L.append("  %-9s  " % sym + "   ".join("%-14s" % ("%d из %d" % (row[f]["done"], row[f]["total"])) for f in FOLDS))
    wins = d.get("windows") or {}
    if wins and "error" not in wins:
        L.append("  подписанное окно под ленту (signed = ленту можно считать; missing или unsigned_long = сначала --ensure-windows):")
        for sym, row in wins.items():
            L.append("    %-8s " % sym + "   ".join("%s %s" % (f, row[f]["state"]) for f in FOLDS if f in row))
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--windows", action="store_true")
    ap.add_argument("--ensure-windows", action="store_true")
    ap.add_argument("--check-mini", action="store_true")
    ap.add_argument("--run", choices=sorted(FOLDS))
    ap.add_argument("--one", nargs=3, metavar=("SYM", "FOLD", "NAME"))
    ap.add_argument("--wait-slot", action="store_true")
    ap.add_argument("--patience-h", type=float, default=72.0)
    ap.add_argument("--write-plans", action="store_true")
    ap.add_argument("--pairs", default=",".join(PAIRS))
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    pairs = tuple(p for p in a.pairs.split(",") if p)
    if a.self_test:
        return self_test()
    if a.one:
        sym, fold, name = a.one
        one(sym, fold, name)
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
        for sym, row in windows_data(pairs).items():
            for fold, v in row.items():
                print("%-8s %s %-15s %s %s..%s дыр %s" % (sym, fold, v["state"], v["window"], v["from"], v["to"], v["gaps"]))
        return 0
    if a.ensure_windows:
        return ensure_windows(pairs)
    if a.mini:
        return mini(pairs=pairs)
    if a.check_mini:
        return check_mini()
    if a.wait_slot:
        return wait_slot(a.patience_h)
    if a.run:
        return run_fold(a.run, pairs, a.workers)
    ap.print_help()
    return 2


# ---- self-test ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def self_test() -> int:
    import gzip
    import tempfile
    bad, n = [], [0]

    def check(name, cond):
        n[0] += 1
        if not cond:
            bad.append(name)

    # the era windows: F1 and F3 are added in this process, early and mid are untouched, the fold windows are the ones the design names
    T = patch_eras()
    check("F1 and F3 join the era windows", T.COMMON_ERA["F1"] == ("2008-02-01", "2010-05-20") and T.COMMON_ERA["F3"] == ("2014-12-01", "2022-05-01"))
    check("early and mid are untouched", T.COMMON_ERA["early"] == ("2010-05-20", "2014-12-01") and T.COMMON_ERA["mid"] == ("2015-01-20", "2022-05-01"))
    check("F3 starts before stage 1's mid (it CONTAINS the SNB day 2015-01-15), so its cells are new runs", FOLDS["F3"][0] < T.COMMON_ERA["mid"][0] <= "2015-01-15" or FOLDS["F3"][0] < "2015-01-15" < T.COMMON_ERA["mid"][0])
    check("the default pairs are the two that passed stage 1 and EURCAD is not among them", PAIRS == ("USDCAD", "GBPCHF") and "EURCAD" not in PAIRS)
    check("the cell memory figures exist for both folds and F3 is the heavier", EXPECTED_MB["F3"] > EXPECTED_MB["F1"] > 0 and expected_mb("X", "F1") == EXPECTED_MB["F1"])
    # the worker command line is gate-visible (the script's name and --one) and carries the three words
    argv = child_argv("USDCAD", "F1", "f_x")
    check("a worker's command line names this script, --one and the cell", argv[-4:] == ["--one", "USDCAD", "F1", "f_x"] and os.path.basename(argv[4]) == "t553_stage2.py")
    # the judge of the mini-run: each failure is named, a good document passes
    good = {"symbol": "USDCAD", "window": ["2008-02-01", "2010-05-20"], "ticks": 40_000_000, "cycles_n": 2500, "cycles_raw": [{"open_time": "2008-02-01T00:03:11"}]}
    check("a good document passes the judge", judge_mini(good, "USDCAD", "F1") == (True, []))
    for label, edit, word in (("wrong symbol", {"symbol": "GBPCHF"}, "символ"), ("wrong window", {"window": ["2010-05-20", "2014-12-01"]}, "окно"),
                              ("no ticks", {"ticks": 10}, "тиков"), ("no cycles", {"cycles_n": 0}, "циклов нет"),
                              ("first cycle outside the fold", {"cycles_raw": [{"open_time": "2011-03-01T00:00:00"}]}, "вне окна")):
        ok, notes = judge_mini({**good, **edit}, "USDCAD", "F1")
        check("the judge refuses: " + label, not ok and any(word in x for x in notes))
    # the identity lock: a changed file refuses the chain, the same code passes
    with tempfile.TemporaryDirectory() as td:
        _write(os.path.join(td, "mini.json"), {"ok": True, "pair": "USDCAD", "fold": "F1", "at": "x", "identity": {"a.py": "1", "core": "c"}})
        logs = []
        check("the same code passes the lock", check_mini(td, lambda: {"a.py": "1", "core": "c"}, logs.append) == 0)
        check("a changed file refuses and is named", check_mini(td, lambda: {"a.py": "2", "core": "c"}, logs.append) == 2 and "a.py" in logs[-1])
        check("a changed core refuses and is named", check_mini(td, lambda: {"a.py": "1", "core": "d"}, logs.append) == 2 and "core" in logs[-1])
        check("no mini.json refuses", check_mini(os.path.join(td, "nowhere"), lambda: {}, logs.append) == 2)
        _write(os.path.join(td, "mini.json"), {"ok": False, "identity": {}})
        check("a failed mini refuses", check_mini(td, lambda: {}, logs.append) == 2)
        # the mini-run end to end with an injected runner that writes a document where the driver looks for it
        names_ = ["f_a", "f_b"]
        real = (candidate_names, doc_path)
        try:
            globals()["candidate_names"] = lambda sym: names_
            globals()["doc_path"] = lambda sym, fold, name: os.path.join(td, "%s_%s_%s.json.gz" % (sym, fold, name))

            def runner(sym, fold, name, doc=good):
                with gzip.open(doc_path(sym, fold, name), "wt", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                return 0
            check("a good cell passes the mini", mini(log=lambda s: None, store=td, runner=runner) == 0 and _read(os.path.join(td, "mini.json"))["ok"] is True)
            check("the mini records the code identity it vouches for", "t553_stage2.py" in _read(os.path.join(td, "mini.json"))["identity"])
            check("a cell with the wrong window fails the mini", mini(log=lambda s: None, store=td, runner=lambda s, f, nm: runner(s, f, nm, {**good, "window": ["a", "b"]})) == 2)
            check("a worker that fails fails the mini and says why", mini(log=lambda s: None, store=td, runner=lambda s, f, nm: 7) == 2 and "7" in " ".join(_read(os.path.join(td, "mini.json"))["notes"]))
            # progress and the fold run: a missing document is a missing cell, a present one is done; the runner is called for a pair with missing cells only
            for nm in names_:
                try:
                    os.remove(doc_path("USDCAD", "F1", nm))
                except OSError:
                    pass
            check("progress counts the missing cells", progress("USDCAD", "F1")["missing"] == names_ and progress("USDCAD", "F1")["done"] == 0)
            with gzip.open(doc_path("USDCAD", "F1", "f_a"), "wt", encoding="utf-8") as fh:
                fh.write("{}")
            check("a present document is done", progress("USDCAD", "F1") == {"total": 2, "done": 1, "missing": ["f_b"]})
            called, lg = [], []

            def pair_runner(sym):
                called.append(sym)
                with gzip.open(doc_path(sym, "F1", "f_b"), "wt", encoding="utf-8") as fh:
                    fh.write("{}")
                for nm in names_:
                    if not os.path.exists(doc_path(sym, "F1", nm)):
                        with gzip.open(doc_path(sym, "F1", nm), "wt", encoding="utf-8") as fh:
                            fh.write("{}")
                return 0
            store0 = globals()["STORE"]
            globals()["STORE"] = td
            try:
                check("the fold run completes and returns 0", run_fold("F1", ("USDCAD", "GBPCHF"), 2, log=lg.append, pair_runner=pair_runner) == 0)
                check("the runner was called for each pair that had a missing cell", called == ["USDCAD", "GBPCHF"])
                called.clear()
                check("a complete fold calls no runner at all (idempotent)", run_fold("F1", ("USDCAD", "GBPCHF"), 2, log=lg.append, pair_runner=pair_runner) == 0 and called == [])
                for nm in names_:
                    os.remove(doc_path("USDCAD", "F1", nm))
                check("a runner that leaves cells missing returns 3 and says how many", run_fold("F1", ("USDCAD",), 2, log=lg.append, pair_runner=lambda s: 0) == 3 and "не хватает 2" in lg[-1])
                check("the state file keeps what was missing", _read(os.path.join(td, "state.json"))["folds"]["F1"]["USDCAD"]["missing"] == names_)
                check("a runner that raises is recorded, not fatal", run_fold("F1", ("USDCAD",), 2, log=lg.append, pair_runner=lambda s: (_ for _ in ()).throw(RuntimeError("boom"))) == 3 and any("RuntimeError" in x for x in lg))
            finally:
                globals()["STORE"] = store0
        finally:
            globals()["candidate_names"], globals()["doc_path"] = real
    # the wait: it sleeps while the family runs, returns at done, stops loudly at failed and at the end of its patience
    seq, slept = iter(["running", "running", "done"]), []
    check("the wait returns 0 when the T-547 family is done", wait_slot(family=lambda: next(seq), sleep=slept.append, log=lambda s: None, ahead=lambda: "done") == 0 and len(slept) == 2)
    # the short chain goes first: stage 2 waits while it RUNS, goes when it is done or FAILED, and says so once
    seq_a, slept_a, logs_a = iter(["running", "done", "done", "done", "done"]), [], []
    ahead_a = iter(["running", "running", "done"])
    rc_a = wait_slot(family=lambda: next(seq_a), sleep=slept_a.append, log=logs_a.append, ahead=lambda: next(ahead_a))
    check("stage 2 waits behind the short chain while it runs and goes when it is done", rc_a == 0 and len(slept_a) == 3)
    check("the wait for the short chain is said once", sum("короткую цепочку T556_local" in x for x in logs_a) == 1)
    check("a FAILED short chain does not hold stage 2 back", wait_slot(family=lambda: "done", sleep=lambda s: None, log=lambda s: None, ahead=lambda: "failed") == 0)
    check("the short chain is not waited for while the campaign still runs (it cannot start before)", wait_slot(patience_h=1, family=lambda: "running", sleep=lambda s: None, clock=iter(range(0, 10 ** 7, 7200)).__next__, log=lambda s: None, ahead=lambda: 1 / 0) == 5)
    check("a campaign that FAILED stops stage 2 whatever the short chain does", wait_slot(family=lambda: "failed", sleep=lambda s: None, log=lambda s: None, ahead=lambda: "running") == 4)
    check("the short chain is T-556's twin chain", SHORT_FIRST_FAMILY == "T556_local")
    # the DEFAULTS ask the marker families by name (the real markers are not touched: family_state is replaced for the call)
    import t528_stage1_cheap as _T528
    _real_fs, asked = _T528.family_state, []
    _T528.family_state = lambda base, *a, **k: asked.append(base) or "done"
    try:
        rc_d = wait_slot(sleep=lambda s: None, log=lambda s: None)
    finally:
        _T528.family_state = _real_fs
    check("the defaults ask for the T-547 local family and then the short chain's family", rc_d == 0 and asked == [LOCAL_FAMILY, SHORT_FIRST_FAMILY])
    check("the wait refuses to start behind a FAILED campaign (code 4)", wait_slot(family=lambda: "failed", sleep=lambda s: None, log=lambda s: None) == 4)
    ticks = iter(range(0, 10 ** 7, 7200))
    check("the wait gives up when its patience is over (code 5)", wait_slot(patience_h=1, family=lambda: "running", sleep=lambda s: None, clock=lambda: next(ticks), log=lambda s: None) == 5)
    # the plan: the wait is NOT heavy (it must see the gaps of the T-547 chain), every compute step is, the mini is judged before the folds, F1 before F3
    plan = chain_plans()["T553_local"]
    steps = [(s["cmd"][-1] if s["cmd"][-1].startswith("--") else s["cmd"][-2] + " " + s["cmd"][-1], bool(s.get("heavy"))) for s in plan["then"]]
    check("the plan order is wait, windows, mini, check, F1, F3, status", [x[0] for x in steps] == ["--wait-slot", "--ensure-windows", "--mini", "--check-mini", "--run F1", "--run F3", "--status"])
    check("the wait and the check are light, the windows, the mini and both folds are heavy", [x[1] for x in steps] == [False, True, True, False, True, True, False])
    check("the plan waits for no job of its own (the wait is a step)", plan["job"] == "T553_none_waits")
    # the data step: each state is read from the quality report of the covering window, a missing window is named, a long UNSIGNED one is refused, a short unsigned one is left to the run
    def fake(rows):
        return (lambda sym, lo, hi: rows.get((sym, hi.year)) and rows[(sym, hi.year)][0]), (lambda p: rows[p_to_key[p]][1])
    p_to_key = {}
    rowsd = {}

    def put(sym, year, name, q):
        rowsd[(sym, year)] = (name, q)
        p_to_key[name] = (sym, year)
    put("USDCAD", 2010, "USDCAD_2008-01-01_2015-03-01_x.parquet", {"date_from": "2008-01-01", "date_to": "2015-03-01", "gaps": [], "verified": True})
    put("USDCAD", 2022, "USDCAD_2014-03-01_2022-06-01_y.parquet", {"date_from": "2014-03-01", "date_to": "2022-06-01", "gaps": [], "verified": True})
    put("GBPCHF", 2010, "GBPCHF_2008-01-01_2015-01-01_z.parquet", {"date_from": "2008-01-01", "date_to": "2015-01-01", "gaps": [{"a": 1}], "verified": False})
    finder, quality = fake(rowsd)
    c = covering("USDCAD", "F1", finder, quality)
    check("a signed covering window reads as signed and names itself", c["state"] == "signed" and c["window"].startswith("USDCAD_2008-01-01_2015-03-01") and (c["from"], c["to"]) == ("2008-01-01", "2015-03-01"))
    check("no covering window reads as missing", covering("GBPCHF", "F3", finder, quality)["state"] == "missing")
    check("a LONG unsigned window reads as unsigned_long (the run would refuse it)", covering("GBPCHF", "F1", finder, quality)["state"] == "unsigned_long")
    put("GBPCHF", 2010, "GBPCHF_2010-01-01_2011-01-01_s.parquet", {"date_from": "2010-01-01", "date_to": "2011-01-01", "gaps": [{"a": 1}], "verified": False})
    check("a SHORT unsigned window reads as unsigned_short (the run signs it itself)", covering("GBPCHF", "F1", *fake(rowsd))["state"] == "unsigned_short")
    check("a report that cannot be read is not trusted", covering("USDCAD", "F1", finder, lambda p: {"gaps": [{"a": 1}]})["state"] == "unsigned_long")
    check("a window with no gaps counts as signed even without the stamp", covering("USDCAD", "F1", finder, lambda p: {"date_from": "2008-01-01", "date_to": "2015-03-01", "gaps": []})["state"] == "signed")
    d = windows_data(("USDCAD", "GBPCHF"), finder=finder, quality=quality)
    check("windows_data covers every pair and fold", set(d) == {"USDCAD", "GBPCHF"} and set(d["USDCAD"]) == {"F1", "F3"} and d["GBPCHF"]["F3"]["state"] == "missing")
    glued = []
    put("GBPCHF", 2022, "GBPCHF_2014-11-01_2022-06-01_g.parquet", {"date_from": "2014-11-01", "date_to": "2022-06-01", "gaps": [], "verified": True})
    full = dict(rowsd)
    rowsd.pop(("GBPCHF", 2022))                                                       # the window does not exist until the glue step "makes" it

    def plan_of(syms, win):
        glued.append((syms, win))
        return {"steps": [{"do": "glue", "sym": s} for s in syms], "missing": {}, "need_bytes": 2 ** 31}

    def run_of(pl, gb):
        rowsd[("GBPCHF", 2022)] = full[("GBPCHF", 2022)]
        return 0
    lines = []
    rc = ensure_windows(("USDCAD", "GBPCHF"), ("F3",), log=lines.append, finder=lambda s, lo, hi: (rowsd.get((s, hi.year)) or (None,))[0], quality=lambda p: rowsd[p_to_key[p]][1],
                        plan_of=plan_of, run_of=run_of, free_gb=100.0)
    check("only the pair without a covering window is glued, with the fold's glue window", glued == [(("GBPCHF",), GLUE_WINDOW["F3"])] and rc == 0)
    glued.clear()
    check("a second call finds everything covered and glues nothing (idempotent)", ensure_windows(("USDCAD", "GBPCHF"), ("F3",), log=lines.append, finder=lambda s, lo, hi: (rowsd.get((s, hi.year)) or (None,))[0],
                                                                                              quality=lambda p: rowsd[p_to_key[p]][1], plan_of=plan_of, run_of=run_of, free_gb=100.0) == 0 and glued == [])
    rowsd.pop(("GBPCHF", 2022))
    check("a refused glue (code 2) is returned, not hidden", ensure_windows(("GBPCHF",), ("F3",), log=lambda s: None, finder=lambda s, lo, hi: (rowsd.get((s, hi.year)) or (None,))[0],
                                                                               quality=lambda p: rowsd[p_to_key[p]][1], plan_of=plan_of, run_of=lambda pl, gb: 2, free_gb=100.0) == 2)
    put("GBPCHF", 2022, "GBPCHF_2008-01-01_2022-06-01_l.parquet", {"date_from": "2008-01-01", "date_to": "2022-06-01", "gaps": [{"a": 1}], "verified": False})
    glued.clear()
    ensure_windows(("GBPCHF",), ("F3",), log=lambda s: None, finder=lambda s, lo, hi: (rowsd.get((s, hi.year)) or (None,))[0], quality=lambda p: rowsd[p_to_key[p]][1],
                   plan_of=plan_of, run_of=lambda pl, gb: 2, free_gb=100.0)
    check("a long UNSIGNED covering window is glued around, like a missing one (the run would refuse it)", glued == [(("GBPCHF",), GLUE_WINDOW["F3"])])
    rowsd.pop(("GBPCHF", 2022))
    check("the pre-roll and the signing limit are the engine's numbers", PREROLL_DAYS == 19 and SIGN_MAX_DAYS == 1200)
    check("the wait watches the whole LOCAL chain family of T-547, not the farm one", LOCAL_FAMILY == "T547_local")
    check("a glue that reports success but leaves the window missing is NOT success", ensure_windows(("GBPCHF",), ("F3",), log=lambda s: None, finder=lambda s, lo, hi: (rowsd.get((s, hi.year)) or (None,))[0],
                                                                                                    quality=lambda p: rowsd[p_to_key[p]][1], plan_of=plan_of, run_of=lambda pl, gb: 0, free_gb=100.0) == 2)
    check("the glue windows start at a whole month at least the pre-roll before the fold and end after it", all(GLUE_WINDOW[f][0] <= (__import__("datetime").date.fromisoformat(FOLDS[f][0]) - __import__("datetime").timedelta(days=PREROLL_DAYS)).isoformat()
                                                                                                                 and GLUE_WINDOW[f][0].endswith("-01") and GLUE_WINDOW[f][1] >= FOLDS[f][1] for f in FOLDS))
    # the status renders without any file
    d = {"at": "t", "pairs": ["USDCAD"], "cells": {"USDCAD": {"F1": {"done": 3, "total": 100, "missing": []}, "F3": {"done": 0, "total": 100, "missing": []}}}, "mini": {}, "t547_local": "running"}
    txt = render_status(d)
    check("the status shows the counts and the family", "3 из 100" in txt and "running" in txt and "мини-прогон: нет" in txt)
    if bad:
        print("SELF-TEST FAILED:")
        for b in bad:
            print("  -", b)
        return 1
    print("t553_stage2 self-test: OK (%d checks)" % n[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
