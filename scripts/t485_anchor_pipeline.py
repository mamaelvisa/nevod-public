# -*- coding: utf-8 -*-
"""T-485: THE ANCHORS' LONG HISTORY, FROM THE DOWNLOADED MONTHS TO THE TWO REPORTS - ONE COMMAND, RESUMABLE.

The Dukascopy months of NZDUSD, EURCAD, GBPCAD and NZDCHF (and USDCAD for the conversion) are being downloaded since
28.09 22:49 (logs/duka_hist_anchors.log). What turns them into T-485's answer is a fixed sequence, and a sequence done
by hand at 8 in the morning is where steps get skipped. So:

  1. GLUE two windows per symbol from its monthly files (scripts/duka_merge_window.py - whole calendar months only):
     2008-01..2015-03 and 2014-03..2022-06. They OVERLAP by a year on purpose: the outsiders' history had a seam at
     2015-01 that hid the SNB day from every mature grid; here the 15.01.2015 is inside a grid running since 2008 AND
     inside one nine months old. The conversion pairs (USDCAD for the CAD crosses, USDCHF for NZDCHF) get the same.
  2. SIGN each glued window by the T-470 procedure - the feed is asked about its holes twice (duka_repair_gaps.repair),
     then t470_history.verify_window stamps it, NEVER with allow_large. A window with an oversized hole is refused and
     the symbol stops there: which years to throw out is the operator's decision (T-470 threw out USDJPY 2009).
  3. RUN each anchor continuously on both windows (t485_reserve.run_history: deposit 1e7, no stop-out, no slice file,
     the hour's minimum kept for the bracket).
  4. REPORT: t485_reserve --history (п.1, every boundary) and --history --stash (п.2 by the operator's scheme).

DISK. Each glued window is about the sum of its monthly files (~2-2.5 GB per window for these pairs). The plan prints
the need against D:'s free space and --run refuses to start without 5 GB to spare: the regenerable T-470 slices
(71 GB) are freed by the operator's command scripts/duka_cache_prune.py --apply, never by this script.
A month still missing (the download not finished) is refused too, with the months named.

    python -X utf8 scripts/t485_anchor_pipeline.py              # the plan: months, windows, signatures, runs, GB
    python -X utf8 scripts/t485_anchor_pipeline.py --run        # do what is not done yet, in order
    python -X utf8 scripts/t485_anchor_pipeline.py --mini NZDUSD  # the judged MINI-RUN: glue+sign of the first window, a 2-month run, the pace of the full one
    python -X utf8 scripts/t485_anchor_pipeline.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = r"<DATA>\tick_cache_duka_hist"
ANCHORS = ("NZDUSD", "EURCAD", "GBPCAD", "NZDCHF")
# T-508 (01.10, operator: "скачай AUDCAD, GBPNZD и EURUSD"): the three best legs of OUR tape (yearly income/floor 1.89, 1.08, 1.00) that the long history did not cover.
# They go through the same steps as the anchors (glue, sign, run) with the same three-window layout, so that the pairs stay comparable; the history report of
# scripts/t485_reserve.py reads its own list of anchors and is not affected.
EXTRA_LEGS = ("AUDCAD", "GBPNZD", "EURUSD")
LEGS = ANCHORS + EXTRA_LEGS
MERGES = (("2008-01-01", "2015-03-01"), ("2014-03-01", "2022-06-01"))
RUNS = (("2008-02-01", "2015-02-01"), ("2014-04-01", "2022-05-01"))
# T-508 (01.10): the feed has no data for two stretches the standing rule cannot sign - the week 2009-06-12..19 (161 h: EURCAD, as USDJPY in T-470) and the
# Friday 2010-04-30 (72 h: GBPCAD and NZDCHF; a direct request answers HTTP 200 with zero bytes while EURUSD has data that day). A window with such a hole is
# refused, never stamped (operator 28.09: throw it out, do not accept the hole), so the FIRST merge window of these pairs starts after both holes, the way
# the USDJPY windows of T-470 start after June 2009. The 2008-2010 stretch of these pairs is not measured (a debt of T-508, cured by a cut that keeps it).
HOLE_SYMBOLS = ("EURCAD", "GBPCAD", "NZDCHF") + EXTRA_LEGS      # for the extra legs the split is the same layout, whether or not their feed has the holes
POST_HOLE_MERGE = ("2010-05-01", "2015-03-01")
POST_HOLE_RUN = ("2010-05-20", "2015-02-01")
# The stretch BEFORE each hole is measured as a segment of its own, the way USDJPY 2008-02..2009-05 is (T-470): its merge window ends at the month before the
# hole and its run ends 21 days (the worker's grace tail) before that. Segments under three years are not an era (T-508 instrument), they are read as one event.
PRE_HOLE = {"EURCAD": (("2008-01-01", "2009-06-01"), ("2008-02-01", "2009-05-10")),
            "GBPCAD": (("2008-01-01", "2010-04-01"), ("2008-02-01", "2010-03-10")),
            "NZDCHF": (("2008-01-01", "2010-04-01"), ("2008-02-01", "2010-03-10")),
            # the extra legs: the same stretch as GBPCAD and NZDCHF; if the feed lacks the week of 2009-06 for one of them the signing refuses it and the window is cut
            # at 2009-06-01 like EURCAD's (an edit of this table, nothing else)
            # AUDCAD (02.10): the feed has a 65 h non-holiday hole 2008-10-31 12:55 .. 2008-11-03 06:13. The repair stage asked the feed for those hours and got zero ticks, so the hole is real;
            # the signing refused the window (over the 48 h ceiling; operator 28.09: cut it, never allow_large). The stretch BEFORE the hole is kept - it holds the autumn-2008 crash - and ends at
            # 2008-11-01; AUDCAD 2008-11..2010-03 is not measured (a limit of the feed, named in T-512).
            "AUDCAD": (("2008-01-01", "2008-11-01"), ("2008-02-01", "2008-10-10")),
            "GBPNZD": (("2008-01-01", "2010-04-01"), ("2008-02-01", "2010-03-10")),
            "EURUSD": (("2008-01-01", "2010-04-01"), ("2008-02-01", "2010-03-10"))}
GRACE_DAYS = 21                     # the worker's tick window is [date_from, date_to + grace] (t470_history.GRACE_DAYS)
FIRST, LAST = (2008, 1), (2022, 5)
SPARE_GB = 5.0
_MONTH = re.compile(r"^([A-Z]{6})_(\d{4})-(\d{2})-01_(\d{4})-(\d{2})-01_[0-9a-f]{16}\.parquet$")


def merges_of(sym: str) -> tuple:
    """The merge windows of a symbol: the two common ones; for HOLE_SYMBOLS the first is replaced by the stretch before the hole and the post-hole window."""
    return (PRE_HOLE[sym.upper()][0], POST_HOLE_MERGE) + MERGES[1:] if sym.upper() in HOLE_SYMBOLS else MERGES


def runs_of(sym: str) -> tuple:
    """The run windows of a symbol, parallel to merges_of (run i lies inside merge window i)."""
    return (PRE_HOLE[sym.upper()][1], POST_HOLE_RUN) + RUNS[1:] if sym.upper() in HOLE_SYMBOLS else RUNS


def month_range(first=FIRST, last=LAST) -> list:
    out, (y, m) = [], first
    while (y, m) <= last:
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _whole(path: str) -> bool:
    """A readable parquet with rows: the same test the fetcher's resume uses (fetch_dukascopy_ticks.month_on_disk). A file that
    merely exists is not a downloaded month (cloud review of the fixes, 29.09: the census counted a truncated file as present,
    so nothing ever re-queued it)."""
    try:
        if os.path.getsize(path) <= 0:
            return False
        import pyarrow.parquet as pq
        return pq.ParquetFile(path).metadata.num_rows > 0
    except Exception:                                                   # noqa: BLE001
        return False


def months_present(sym: str, cache: str = CACHE, whole: bool = True) -> dict:
    """{(y, m): bytes} of the symbol's one-calendar-month download files that are WHOLE parquets."""
    out = {}
    for f in os.listdir(cache) if os.path.isdir(cache) else []:
        m = _MONTH.match(f)
        if not m or m.group(1) != sym:
            continue
        y0, m0, y1, m1 = (int(x) for x in m.groups()[1:])
        if (y1 * 12 + m1) - (y0 * 12 + m0) == 1 and (not whole or _whole(os.path.join(cache, f))):
            out[(y0, m0)] = os.path.getsize(os.path.join(cache, f))
    return out


def conv_of(sym: str):
    import t470_history as H
    return H.conv_pair(sym)


def window_path(sym: str, a: str, b: str, cache: str = CACHE):
    from python_bridge import tick_cache
    p = tick_cache._cache_path(sym, dt.datetime.strptime(a, "%Y-%m-%d"), dt.datetime.strptime(b, "%Y-%m-%d"), cache)
    return p if os.path.exists(p) else None


def is_signed(path: str) -> bool:
    try:
        with io.open(path + ".quality.json", encoding="utf-8") as f:
            return bool(json.load(f).get("verified"))
    except (OSError, ValueError):
        return False


def plan(cache: str = CACHE, conv=conv_of, window=window_path, signed=is_signed, hist_dir: str = None) -> dict:
    """{steps: [...], missing: {sym: [months]}, need_gb, free_gb} - what is left to do, in order."""
    import t485_reserve as T
    hist_dir = hist_dir or T.HIST_DIR
    syms = list(LEGS)
    for s in LEGS:
        c = conv(s)
        if c and c not in syms:
            syms.append(c)
    steps, missing, need = [], {}, 0
    for s in syms:
        have = months_present(s, cache)
        gone = [m for m in month_range() if m not in have]
        if gone:
            missing[s] = ["%04d-%02d" % m for m in gone]
        for a, b in merges_of(s):
            p = window(s, a, b, cache)
            if p is None:
                ya, ma = int(a[:4]), int(a[5:7])
                yb, mb = int(b[:4]), int(b[5:7])
                est = sum(v for (y, m), v in have.items() if (ya, ma) <= (y, m) < (yb, mb))
                steps.append({"do": "glue", "sym": s, "from": a, "to": b, "bytes": est})
                need += est
            if p is None or not signed(p):
                steps.append({"do": "sign", "sym": s, "from": a, "to": b})
    for s in LEGS:
        for i, (a, b) in enumerate(runs_of(s)):
            if not os.path.exists(os.path.join(hist_dir, "%s_%s_%s.json.gz" % (s, a, b))):
                steps.append({"do": "run", "sym": s, "from": a, "to": b, "i": i})
    steps.append({"do": "report"})
    free = shutil.disk_usage(os.path.splitdrive(cache)[0] + os.sep if os.path.splitdrive(cache)[0] else cache).free \
        if os.path.exists(cache) else 0
    return {"steps": steps, "missing": missing, "need_gb": need / 2 ** 30, "free_gb": free / 2 ** 30}


def sign_window(sym: str, a: str, b: str) -> None:
    """The T-470 procedure on a window this pipeline glued: the feed asked twice, then the stamp, no allow_large."""
    import duka_repair_gaps as R
    import t470_history as H
    da, db = (dt.datetime.strptime(x, "%Y-%m-%d") for x in (a, b))
    R.repair_until_answered(sym, da, db, CACHE)          # raises while the feed still REFUSES hours: no stamp on them
    if H.verify_window(sym, a, b) != 0:
        raise SystemExit("[якоря] окно %s %s..%s НЕ ПОДПИСАНО - в нём крупная дыра; какие годы выкинуть, решает "
                         "оператор (как USDJPY 2009 в T-470)" % (sym, a, b))


def _run_step(st: dict, log=print) -> None:
    """One step; a refusal is a SystemExit (the feed refuses hours, a glue fails, a window is not signed)."""
    import t485_reserve as T
    env = dict(os.environ, NEVOD_TICK_CACHE_DIR=CACHE)
    if st["do"] == "glue":
        log("[якоря] склейка %s %s..%s (~%.1f ГБ)" % (st["sym"], st["from"], st["to"], st["bytes"] / 2 ** 30))
        r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "duka_merge_window.py"),
                            st["sym"], st["from"], st["to"], "--cache-dir", CACHE], env=env)
        if r.returncode != 0:
            raise SystemExit("[якоря] склейка %s %s..%s не прошла" % (st["sym"], st["from"], st["to"]))
    elif st["do"] == "sign":
        log("[якоря] подпись %s %s..%s" % (st["sym"], st["from"], st["to"]))
        sign_window(st["sym"], st["from"], st["to"])
    elif st["do"] == "run":
        T.run_history(st["sym"], st["from"], st["to"], log=log)
    elif st["do"] == "report":
        for extra in ([], ["--stash"]):
            log("[якоря] отчёт t485_reserve --history %s" % " ".join(extra))
            r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts", "t485_reserve.py"),
                                "--history"] + extra)
            if r.returncode != 0:
                raise SystemExit("[якоря] отчёт --history %s не прошёл" % " ".join(extra))


def execute(steps: list, log=print, step=None, conv=conv_of) -> list:
    """Run the steps in order. A REFUSED step (SystemExit) no longer aborts the independent ones behind it (cloud review of the
    fixes, 29.09, 5.1: one refused hour of NZDUSD 2008 used to stop the glue, the signing and the runs of every other symbol in
    the same invocation): the symbol whose glue or signing was refused is BLOCKED - its own runs, and the runs of anchors whose
    conversion pair it is, are skipped - and so is the report; everything else goes on. Returns [(step, why)]; main turns a
    non-empty list into a non-zero exit that names them. Only SystemExit is the refusal channel: any other exception is a bug
    and still stops the run loudly."""
    step = step or _run_step
    failed, blocked = [], set()
    for st in steps:
        if st["do"] == "report" and failed:
            log("[якоря] отчёт не строится: есть отказавшие шаги (%d)" % len(failed))
            failed.append((st, "отчёт не строился: выше отказавшие шаги"))
            continue
        if st["do"] == "run":
            need = {st["sym"]} | ({conv(st["sym"])} if conv(st["sym"]) else set())
            hit = sorted(need & blocked)
            if hit:
                log("[якоря] прогон %s %s..%s не начат: отказано окно %s" % (st["sym"], st["from"], st["to"], ", ".join(hit)))
                failed.append((st, "не начат: отказано окно %s" % ", ".join(hit)))
                continue
        try:
            step(st, log)
        except SystemExit as e:
            failed.append((st, str(e)))
            log("[якоря] шаг %s %s ОТКАЗАН, независимые идут дальше: %s" % (st["do"], st.get("sym", ""), e))
            if st["do"] in ("glue", "sign"):
                blocked.add(st["sym"])
    return failed


def render_plan(pl: dict) -> str:
    L = ["T-485 ЯКОРЯ: ЧТО ОСТАЛОСЬ ОТ МЕСЯЧНЫХ ФАЙЛОВ ДО ОТЧЁТА"]
    if pl["missing"]:
        for s, ms in sorted(pl["missing"].items()):
            L.append("  %s: не докачано месяцев %d (%s%s)" % (s, len(ms), ", ".join(ms[:4]), " ..." if len(ms) > 4 else ""))
    else:
        L.append("  все месяцы 2008-01..2022-05 на месте")
    for st in pl["steps"]:
        if st["do"] == "glue":
            L.append("  склеить %s %s..%s (~%.1f ГБ)" % (st["sym"], st["from"], st["to"], st["bytes"] / 2 ** 30))
        elif st["do"] == "sign":
            L.append("  подписать %s %s..%s" % (st["sym"], st["from"], st["to"]))
        elif st["do"] == "run":
            L.append("  прогнать %s %s..%s" % (st["sym"], st["from"], st["to"]))
        else:
            L.append("  отчёты --history и --history --stash")
    L.append("  диск: нужно около %.1f ГБ под склейки, свободно %.1f ГБ, запас %.0f ГБ -> %s" % (
        pl["need_gb"], pl["free_gb"], SPARE_GB,
        "хватает" if pl["free_gb"] - pl["need_gb"] >= SPARE_GB else
        "НЕ ХВАТАЕТ: сначала команда оператора scripts/duka_cache_prune.py --apply"))
    return "\n".join(L) + "\n"


def mini_steps(pl: dict, sym: str, months: int = 2) -> list:
    """The steps of a MINI-RUN (CLAUDE.md: a judged mini-run before any long one, the same driver on the smallest slice).

    Glue and sign of the symbol's FIRST merge window - only those the plan still lists, so the long run later finds them done -
    and ONE short run: the first `months` calendar months of the first run window. It exercises the whole data path (glued
    Dukascopy ticks, the signed window, run_history, the engine) in minutes; the full run's pace is projected from it.
    A symbol with a conversion pair (EURCAD, GBPCAD, NZDCHF) also needs that pair's first window: it is included."""
    import t485_reserve as T
    need = {sym}
    c = conv_of(sym)
    if c:
        need.add(c)
    steps = [st for st in pl["steps"] if st["do"] in ("glue", "sign") and st["sym"] in need and st["from"] == merges_of(st["sym"])[0][0]]
    ra = runs_of(sym)[0][0]
    y, m = int(ra[:4]), int(ra[5:7]) + months
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    steps.append({"do": "run", "sym": sym, "from": ra, "to": "%04d-%02d-01" % (y, m)})
    return steps


def sign_retry_steps(symbols, window=window_path, signed=is_signed) -> list:
    """The `sign` steps of the glued windows of `symbols` that are still UNSIGNED (T-508, 01.10).

    A window whose signing was refused - the feed did not answer a few hours in two passes (NZDUSD 5 and EURCAD 1-14 hours on the night of
    30.09) - stays glued and unsigned; the repair is resumable and asks only what is still open, so asking again is cheap and the feed may
    answer this time. No glue step: a window that does not exist yet is the pipeline's business, and a window signed already is left alone."""
    out = []
    for s in symbols:
        for a, b in merges_of(s):
            p = window(s, a, b)
            if p is not None and not signed(p):
                out.append({"do": "sign", "sym": s, "from": a, "to": b})
    return out


def only_steps(steps: list, tokens) -> list:
    """The glue and sign steps of the named symbols or windows (T-508, 01.10): the feed-bound work split across processes by symbol, so that
    several streams ask the feed at once. A token is SYMBOL (all its windows) or SYMBOL@FROM (the one window starting at FROM). Runs and the
    report are NOT included: they wait until every window is signed (a run of an anchor needs its conversion pair signed too)."""
    want = set()
    for t in tokens:
        sym, _, frm = t.strip().upper().partition("@")
        want.add((sym, frm.lower()))
    return [st for st in steps if st["do"] in ("glue", "sign") and ((st["sym"], "") in want or (st["sym"], st["from"]) in want)]


def runnable_steps(steps: list, conv=conv_of, window=window_path, signed=is_signed) -> list:
    """The RUN steps whose tape windows are all SIGNED already - the anchor's own and its conversion pair's (T-508, 01.10): a run starts the
    moment its tape is ready instead of waiting for the slowest window of another symbol, and a window the feed refuses never blocks the
    others. A run needs a SIGNED merge window of the anchor and of its conversion pair that covers [run start, run end + grace]."""
    def covered(sym, a, b):
        lim = (dt.datetime.strptime(b, "%Y-%m-%d") + dt.timedelta(days=GRACE_DAYS)).strftime("%Y-%m-%d")
        for wa, wb in merges_of(sym):
            if wa <= a and lim <= wb:
                p = window(sym, wa, wb)
                if p is not None and signed(p):
                    return True
        return False
    out = []
    for st in steps:
        if st["do"] != "run":
            continue
        need = [st["sym"]] + ([conv(st["sym"])] if conv(st["sym"]) else [])
        if all(covered(s_, st["from"], st["to"]) for s_ in need):
            out.append(st)
    return out


def runs_watch(hours: float, poll: int = 300, log=print, plan_fn=None, exec_fn=None, runnable_fn=None, sleep=None, now=None, syms=None) -> int:
    """Start every run the moment its tape is signed, until no run is left, then build the reports (T-508, 01.10). The feed-bound signing streams
    finish at different times; this loop is what turns each signed window into a run without anybody re-launching the pipeline. A step that
    fails twice is left alone (its reason is printed); the watch ends after `hours` with the list of what is still pending. 0: all done.
    `syms` restricts the watch to the runs of those symbols, so that two watches can run two engines side by side (the local budget is 2-4 cores);
    a restricted watch never builds the reports - the unrestricted one (or a later call) does."""
    import time as _t
    plan_fn, exec_fn, runnable_fn = plan_fn or plan, exec_fn or execute, runnable_fn or runnable_steps
    sleep, now = sleep or _t.sleep, now or _t.time
    t_end, tries = now() + hours * 3600.0, {}
    while True:
        pl = plan_fn()
        pend = [st for st in pl["steps"] if st["do"] == "run" and (not syms or st["sym"] in syms)]
        if not pend:
            if syms:
                log("[якоря] прогоны %s на месте" % ",".join(sorted(syms)))
                return 0
            log("[якоря] все прогоны на месте - строю отчёты")
            return 0 if not exec_fn([{"do": "report"}]) else 4
        todo = [st for st in runnable_fn(pl["steps"]) if tries.get((st["sym"], st["from"]), 0) < 2 and (not syms or st["sym"] in syms)]
        if todo:
            for st in todo:
                tries[(st["sym"], st["from"])] = tries.get((st["sym"], st["from"]), 0) + 1
            log("[якоря] к прогону готово %d: %s" % (len(todo), ", ".join("%s %s" % (st["sym"], st["from"]) for st in todo)))
            for st, why in exec_fn(todo):
                log("[якоря] прогон %s %s не прошёл: %s" % (st["sym"], st["from"], why[:200]))
            continue
        if now() > t_end:
            log("[якоря] время ожидания вышло; ждут ленты или отказали: %s" % ", ".join("%s %s" % (st["sym"], st["from"]) for st in pend))
            return 3
        sleep(poll)


def mini_report(sym: str, st: dict, log=print) -> None:
    """Judge the mini-run out loud: what ran, how fast, and what the full run will cost at that pace."""
    import gzip
    import t485_reserve as T
    path = T.hist_path(sym, st["from"], st["to"])
    with gzip.open(path, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    months = (int(st["to"][:4]) - int(st["from"][:4])) * 12 + int(st["to"][5:7]) - int(st["from"][5:7])
    full = sum((int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7]) for a, b in runs_of(sym))
    secs = float(doc.get("seconds") or 0.0)
    log("[якоря] МИНИ-ПРОГОН %s %s..%s: часов %d, циклов %d, стоп-аут %s, тиков %s, пик памяти %s МБ, %.0f с"
        % (sym, st["from"], st["to"], len(doc["leg"]["hours"]), doc.get("cycles_n", 0),
           "ДА" if T.stopped_out(doc.get("stop_out")) else "нет", doc.get("ticks"), doc.get("peak_memory_mb"), secs))
    if months > 0 and secs > 0:
        log("[якоря] темп: %.1f с на месяц; оба окна якоря (%d мес) - около %.0f мин, четыре якоря - около %.1f ч (без прогрева, по первым двум месяцам, "
            "которые короче среднего по тикам - оценка снизу)" % (secs / months, full, secs / months * full / 60.0,
                                                                   secs / months * full * len(ANCHORS) / 3600.0))


def self_test() -> int:
    import tempfile
    import pandas as pd
    d = tempfile.mkdtemp(prefix="anchor_plan_")
    buf = io.BytesIO()
    pd.DataFrame({"time": pd.to_datetime(["2009-03-02 10:00:00"]), "bid": [1.0]}).to_parquet(buf)
    whole = buf.getvalue()                                      # a real (tiny) parquet: the census counts WHOLE files only
    for (y, m) in month_range():
        if (y, m) == (2012, 7):
            continue                                            # one month still downloading
        y1, m1 = (y + 1, 1) if m == 12 else (y, m + 1)
        for s in ("NZDUSD", "USDCAD"):
            with open(os.path.join(d, "%s_%04d-%02d-01_%04d-%02d-01_%s.parquet" % (s, y, m, y1, m1, "a" * 16)), "wb") as f:
                # NZDUSD 2012-08 is a TRUNCATED file (a kill mid-write): present by name, not a downloaded month
                f.write(whole[: len(whole) // 2] if (s, y, m) == ("NZDUSD", 2012, 8) else whole)
    # a run slice inside the range is not a month
    with open(os.path.join(d, "NZDUSD_2012-06-10_2013-06-22_%s.parquet" % ("b" * 16)), "wb") as f:
        f.write(b"x" * 999)
    assert len(months_present("NZDUSD", d)) == len(month_range()) - 2
    assert len(months_present("NZDUSD", d, whole=False)) == len(month_range()) - 1
    fake_windows = {("NZDUSD", "2008-01-01", "2015-03-01"): "p1"}
    pl = plan(d, conv=lambda s: "USDCAD" if s in ("EURCAD", "GBPCAD") else None,
              window=lambda s, a, b, c: fake_windows.get((s, a, b)), signed=lambda p: p == "p1", hist_dir=d)
    assert pl["missing"]["NZDUSD"] == ["2012-07", "2012-08"] and "EURCAD" in pl["missing"] and pl["missing"]["EURCAD"], pl["missing"]
    kinds = [(x["do"], x.get("sym"), x.get("from")) for x in pl["steps"]]
    assert ("glue", "NZDUSD", "2008-01-01") not in kinds and ("sign", "NZDUSD", "2008-01-01") not in kinds, kinds
    assert ("glue", "NZDUSD", "2014-03-01") in kinds and ("sign", "NZDUSD", "2014-03-01") in kinds, kinds
    assert ("glue", "USDCAD", "2008-01-01") in kinds and kinds[-1] == ("report", None, None), kinds
    assert sum(1 for k in kinds if k[0] == "run") == sum(len(runs_of(a_)) for a_ in LEGS)
    assert set(EXTRA_LEGS) <= set(LEGS) and set(EXTRA_LEGS) <= set(HOLE_SYMBOLS) and all(x in PRE_HOLE for x in HOLE_SYMBOLS), "the extra legs go through the same layout"
    assert "AUDCAD" in pl["missing"] and ("run", "GBPNZD", runs_of("GBPNZD")[0][0]) in kinds, kinds
    g = next(x for x in pl["steps"] if x["do"] == "glue" and x["sym"] == "NZDUSD")
    assert g["bytes"] == len(whole) * (len([m for m in month_range() if (2014, 3) <= m < (2022, 6)])), g
    assert "НЕ ДОКАЧАНО" not in render_plan(pl) and "не докачано" in render_plan(pl)
    # cloud review of the fixes (29.09, 5.1): a refused window blocks ITS symbol's runs and the report, and nothing else
    ran = []

    def fake(st, log):
        ran.append((st["do"], st.get("sym")))
        if (st["do"], st.get("sym")) == ("sign", "NZDUSD"):
            raise SystemExit("лента отказывает часы")

    def mk(do, sym=None):
        return dict({"do": do, "from": "2008-01-01", "to": "2015-03-01"}, **({"sym": sym} if sym else {}))
    steps = [mk("glue", "NZDUSD"), mk("sign", "NZDUSD"), mk("glue", "EURCAD"), mk("sign", "EURCAD"), mk("run", "NZDUSD"),
             mk("run", "EURCAD"), {"do": "report"}]
    fl = execute(steps, log=lambda m: None, step=fake, conv=lambda s_: "USDCAD" if s_ == "EURCAD" else None)
    assert ("run", "EURCAD") in ran and ("run", "NZDUSD") not in ran and ("report", None) not in ran, ran
    assert [(f[0]["do"], f[0].get("sym")) for f in fl] == [("sign", "NZDUSD"), ("run", "NZDUSD"), ("report", None)], fl
    # a refused CONVERSION pair blocks the anchors that need it, not the others
    ran.clear()

    def fake2(st, log):
        ran.append((st["do"], st.get("sym")))
        if st.get("sym") == "USDCAD":
            raise SystemExit("отказ")
    fl2 = execute([mk("sign", "USDCAD"), mk("run", "EURCAD"), mk("run", "NZDUSD")], log=lambda m: None, step=fake2,
                  conv=lambda s_: "USDCAD" if s_ == "EURCAD" else None)
    assert ("run", "NZDUSD") in ran and ("run", "EURCAD") not in ran and len(fl2) == 2, (ran, fl2)
    # nothing refused: nothing failed, every step ran in order
    ran.clear()
    ok = execute([mk("glue", "NZDUSD"), mk("sign", "NZDUSD"), mk("run", "NZDUSD")], log=lambda m: None,
                 step=lambda st, log: ran.append(st["do"]), conv=lambda s_: None)
    assert ok == [] and ran == ["glue", "sign", "run"], (ok, ran)
    # the mini-run takes the symbol's FIRST window (and its conversion pair's) plus one short run, nothing else
    ms = mini_steps({"steps": [{"do": "glue", "sym": "NZDUSD", "from": "2008-01-01", "to": "2015-03-01", "bytes": 1},
                               {"do": "sign", "sym": "NZDUSD", "from": "2008-01-01", "to": "2015-03-01"},
                               {"do": "glue", "sym": "NZDUSD", "from": "2014-03-01", "to": "2022-06-01", "bytes": 1},
                               {"do": "glue", "sym": "EURCAD", "from": "2008-01-01", "to": "2015-03-01", "bytes": 1},
                               {"do": "run", "sym": "NZDUSD", "from": "2008-02-01", "to": "2015-02-01"}, {"do": "report"}]},
                    "NZDUSD")
    kinds = [(x["do"], x.get("sym"), x.get("from"), x.get("to")) for x in ms]
    assert kinds == [("glue", "NZDUSD", "2008-01-01", "2015-03-01"), ("sign", "NZDUSD", "2008-01-01", "2015-03-01"),
                     ("run", "NZDUSD", "2008-02-01", "2008-04-01")], kinds
    # the retry takes only the glued windows that are still unsigned
    rs = sign_retry_steps(["NZDUSD", "EURCAD"], window=lambda s_, a_, b_: None if s_ == "EURCAD" else "p_" + a_,
                          signed=lambda p_: p_ == "p_2008-01-01")
    assert [(x["do"], x["sym"], x["from"]) for x in rs] == [("sign", "NZDUSD", "2014-03-01")], rs
    # --only: the glue and sign steps of the named symbols or windows, never a run or the report
    allst = [mk("glue", "USDCAD"), mk("sign", "USDCAD"), dict(mk("sign", "NZDCHF"), **{"from": "2014-03-01"}), mk("sign", "NZDCHF"), mk("run", "USDCAD"), {"do": "report"}]
    assert [(x["do"], x["sym"]) for x in only_steps(allst, ["usdcad"])] == [("glue", "USDCAD"), ("sign", "USDCAD")]
    one = only_steps(allst, ["NZDCHF@2014-03-01"])
    assert len(one) == 1 and one[0]["from"] == "2014-03-01", one
    assert only_steps(allst, ["USDCHF"]) == []
    # --runs-only: a run needs its own tape window AND its conversion pair's signed, each by the same index as the run
    # the hole symbols' FIRST window starts after the holes (EURCAD: 2010-05-01), the others keep the common ones
    assert merges_of("EURCAD")[1] == POST_HOLE_MERGE and merges_of("eurcad")[2] == MERGES[1] and merges_of("NZDUSD") == MERGES and merges_of("USDCAD") == MERGES
    assert runs_of("GBPCAD")[1] == POST_HOLE_RUN and runs_of("NZDUSD") == RUNS and POST_HOLE_MERGE[0] < POST_HOLE_RUN[0] and POST_HOLE_RUN[1] < POST_HOLE_MERGE[1]
    for hs in HOLE_SYMBOLS:                              # every run lies inside its merge window with the grace tail, and the pre-hole stretch ends before the hole
        for (ma, mb), (ra, rb) in zip(merges_of(hs), runs_of(hs)):
            assert ma <= ra and rb < mb and (dt.datetime.strptime(rb, "%Y-%m-%d") + dt.timedelta(days=GRACE_DAYS)).strftime("%Y-%m-%d") <= mb, (hs, ma, mb, ra, rb)
    assert merges_of("EURCAD")[0][1] <= "2009-06-12" and merges_of("GBPCAD")[0][1] <= "2010-04-29" and merges_of("NZDCHF")[1][0] >= "2010-05-01"
    sg = {("EURCAD", "2010-05-01"), ("USDCAD", "2008-01-01"), ("NZDUSD", "2008-01-01"), ("NZDUSD", "2014-03-01"), ("EURCAD", "2014-03-01"), ("EURCAD", "2008-01-01")}
    rsteps = [{"do": "run", "sym": s_, "from": f_, "to": t_} for s_ in ("EURCAD", "NZDUSD") for f_, t_ in (runs_of(s_))] + [{"do": "report"}]
    rr = runnable_steps(rsteps, conv=lambda s_: "USDCAD" if s_ == "EURCAD" else None, window=lambda s_, a_, b_: "%s|%s" % (s_, a_),
                        signed=lambda p_: tuple(p_.split("|")) in sg)
    assert [(x["sym"], x["from"]) for x in rr] == [("EURCAD", "2008-02-01"), ("EURCAD", POST_HOLE_RUN[0]), ("NZDUSD", "2008-02-01"), ("NZDUSD", "2014-04-01")], rr      # EURCAD mid: USDCAD w2 unsigned
    # the watch: nothing signed -> sleeps; a run becomes runnable -> executed; no run left -> the reports, exit 0; a step failing twice is left alone
    seq = iter([[{"do": "run", "sym": "A", "from": "f"}, {"do": "run", "sym": "B", "from": "f"}], [{"do": "run", "sym": "A", "from": "f"}, {"do": "run", "sym": "B", "from": "f"}],
                [{"do": "run", "sym": "B", "from": "f"}], [{"do": "run", "sym": "B", "from": "f"}], [{"do": "run", "sym": "B", "from": "f"}], [], []])
    slept, done, runs = [], [], iter([[], [{"do": "run", "sym": "A", "from": "f"}], [], [], []])

    def fake_exec(st_):
        done.append([x["do"] + (":" + x["sym"] if "sym" in x else "") for x in st_])
        return [(x, "boom") for x in st_ if x.get("sym") == "B"]
    t_ = [0.0]
    rc = runs_watch(1.0, poll=10, log=lambda m: None, plan_fn=lambda: {"steps": next(seq)}, exec_fn=fake_exec, runnable_fn=lambda steps_: next(runs),
                    sleep=lambda x_: (slept.append(x_), t_.__setitem__(0, t_[0] + x_)), now=lambda: t_[0])
    assert rc == 0 and len(slept) == 4 and done == [["run:A"], ["report"]], (rc, slept, done)              # B never got a tape: the loop slept, ran A once, then reported
    t_[0] = 0.0
    rc2 = runs_watch(0.001, poll=10, log=lambda m: None, plan_fn=lambda: {"steps": [{"do": "run", "sym": "A", "from": "f"}]}, exec_fn=fake_exec,
                     runnable_fn=lambda steps_: [], sleep=lambda x_: t_.__setitem__(0, t_[0] + x_), now=lambda: t_[0])
    assert rc2 == 3, rc2                                                                                   # nothing ever signed: the watch gives up with the pending list
    # a watch restricted to symbols ignores the others and builds no reports
    done.clear()
    t_[0] = 0.0
    seq3 = iter([[{"do": "run", "sym": "A", "from": "f"}, {"do": "run", "sym": "B", "from": "f"}], [{"do": "run", "sym": "B", "from": "f"}]])
    rc3 = runs_watch(1.0, poll=10, log=lambda m: None, plan_fn=lambda: {"steps": next(seq3)}, exec_fn=lambda st_: done.append([x["sym"] for x in st_]) or [],
                     runnable_fn=lambda steps_: [x for x in steps_], sleep=lambda x_: None, now=lambda: t_[0], syms={"A"})
    assert rc3 == 0 and done == [["A"]], (rc3, done)
    print("t485_anchor_pipeline self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--mini", default="", metavar="SYMBOL", help="judged mini-run: the first window of SYMBOL and a 2-month run")
    ap.add_argument("--retry-sign", default="", metavar="SYMBOLS",
                    help="ask the feed again about the glued but still UNSIGNED windows of these symbols (comma list); nothing else runs")
    ap.add_argument("--runs-only", action="store_true",
                    help="with --run: only the run steps whose tape windows (the anchor's and its conversion pair's) are already signed; no glue, no sign, no report")
    ap.add_argument("--runs-syms", default="", metavar="SYMBOLS", help="with --runs-watch: only the runs of these symbols (comma list); no reports")
    ap.add_argument("--runs-watch", type=float, default=0.0, metavar="HOURS",
                    help="with --run: start every run as its tape windows get signed, for up to HOURS, then build the reports (resumable)")
    ap.add_argument("--only", default="", metavar="SYMBOLS",
                    help="with --run: only the glue and sign steps of these symbols or windows (SYMBOL or SYMBOL@FROM, comma list); no runs, no report")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.retry_sign:
        syms = [x.strip().upper() for x in a.retry_sign.split(",") if x.strip()]
        steps = sign_retry_steps(syms)
        print("[якоря] повторная подпись: окон %d (%s)" % (len(steps), ", ".join("%s %s" % (st["sym"], st["from"]) for st in steps) or "нечего"),
              flush=True)
        failed = execute(steps)
        if failed:
            raise SystemExit("[якоря] повторная подпись: не прошло %d из %d: %s" % (len(failed), len(steps), "; ".join(
                "%s %s..%s: %s" % (st["sym"], st["from"], st["to"], why[:90]) for st, why in failed)))
        return 0
    pl = plan()
    print(render_plan(pl))
    if a.mini:
        sym = a.mini.upper()
        if sym not in LEGS:
            raise SystemExit("[якоря] --mini: %s не нога конвейера (%s)" % (sym, ", ".join(LEGS)))
        if pl["missing"]:
            raise SystemExit("[якоря] ОТКАЗ: докачка не закончена (%s)" % ", ".join(
                "%s %d мес" % (s_, len(m)) for s_, m in sorted(pl["missing"].items())))
        steps = mini_steps(pl, sym)
        failed = execute(steps)
        if failed:
            raise SystemExit("[якоря] мини-прогон: шагов не прошло %d из %d" % (len(failed), len(steps)))
        mini_report(sym, steps[-1])
        return 0
    if not a.run:
        return 0
    # a run restricted to some symbols (--only, the watch) needs THEIR months and their conversion pairs, not the whole list: the extra legs download for a day
    # while the anchors are long ready
    scope = None
    if a.only:
        scope = {t.strip().upper().partition("@")[0] for t in a.only.split(",") if t.strip()}
    elif a.runs_watch or a.runs_only:
        scope = {x.strip().upper() for x in a.runs_syms.split(",") if x.strip()} or set(LEGS)
    if scope is not None:
        scope |= {c for c in (conv_of(x) for x in scope) if c}
    miss = {s: m for s, m in pl["missing"].items() if scope is None or s in scope}
    if miss:
        raise SystemExit("[якоря] ОТКАЗ: докачка не закончена (%s)" % ", ".join(
            "%s %d мес" % (s, len(m)) for s, m in sorted(miss.items())))
    if pl["free_gb"] - pl["need_gb"] < SPARE_GB:
        raise SystemExit("[якоря] ОТКАЗ: на D: %.1f ГБ, склейкам нужно %.1f плюс запас %.0f - сначала команда оператора "
                         "scripts/duka_cache_prune.py --apply" % (pl["free_gb"], pl["need_gb"], SPARE_GB))
    if a.runs_watch:
        return runs_watch(a.runs_watch, syms={x.strip().upper() for x in a.runs_syms.split(",") if x.strip()} or None)
    if a.runs_only:
        steps = runnable_steps(pl["steps"])
        print("[якоря] только прогоны с подписанной лентой: %d из %d (%s)" % (len(steps), sum(1 for st in pl["steps"] if st["do"] == "run"),
                                                                              ", ".join("%s %s" % (st["sym"], st["from"]) for st in steps) or "нечего"), flush=True)
        failed = execute(steps)
        if failed:
            raise SystemExit("[якоря] прогонов не прошло %d из %d: %s" % (len(failed), len(steps), "; ".join(
                "%s %s..%s: %s" % (st["sym"], st["from"], st["to"], why[:100]) for st, why in failed)))
        return 0
    if a.only:
        steps = only_steps(pl["steps"], a.only.split(","))
        print("[якоря] только %s: шагов %d (%s)" % (a.only, len(steps), ", ".join("%s %s %s" % (st["do"], st["sym"], st["from"]) for st in steps) or "нечего"), flush=True)
        failed = execute(steps)
        if failed:
            raise SystemExit("[якоря] шагов не прошло %d из %d: %s" % (len(failed), len(steps), "; ".join(
                "%s %s %s..%s: %s" % (st["do"], st["sym"], st["from"], st["to"], why[:100]) for st, why in failed)))
        return 0
    failed = execute(pl["steps"])
    if failed:
        raise SystemExit("[якоря] шагов не прошло %d из %d: %s" % (len(failed), len(pl["steps"]), "; ".join(
            "%s %s%s: %s" % (st["do"], st.get("sym", ""), (" %s..%s" % (st["from"], st["to"])) if "from" in st else "", why[:100])
            for st, why in failed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
