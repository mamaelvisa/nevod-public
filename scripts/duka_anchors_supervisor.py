# -*- coding: utf-8 -*-
"""T-485: KEEP THE ANCHOR HISTORY DOWNLOAD RUNNING UNTIL THE CACHE IS COMPLETE (replaces scripts/duka_anchors_fetch.sh).

WHY. 29.09 10:47, reading the running launcher's logs against the cache: the shell launcher (bash functions forked into the
background) had lost work three ways at once - (1) every range's process died before its LAST months (EURCAD missing 9
months, NZDUSD 7: the tails of the four ranges), and the launcher still went on to the next group; (2) GBPCAD's four
forks died with "fatal error in forked process - WFSO timed out" (MSYS fork under load) and never started; (3) its
`echo "... rc=$?"` always logged rc=0 because the command substitution in the same echo resets $?. So a "finished"
launcher meant nothing. The cloud review of the same morning (docs/reports/cloud_review_2909.md items 6, 15) named (3)
and the connection count (4 processes x 4 workers x 5 requests/s per symbol, two symbols at once = ~40 requests/s
against a feed that punishes above ~5-10 per IP: the 2-24 refused hours per month in the logs).

WHAT THIS DOES. The truth is the cache: months_present() of scripts/t485_anchor_pipeline.py against the whole month range.
Loop: find every missing month of every symbol, group them into runs (at most CHUNK months each, so a whole symbol is a few
parallel processes and a tail is one), start `fetch_dukascopy_ticks.py SYM d0 d1 --skip-existing` as PLAIN subprocesses (no
shell, no fork emulation) while fewer than --procs fetchers are alive on the machine (processes of the old launcher count,
and a range another live fetcher already covers is never started twice), log the REAL return code, and repeat until nothing is
missing or --max-passes ends. The exit code says which: 0 complete, 2 still missing (the months are named).

    python -X utf8 scripts/duka_anchors_supervisor.py --status
    nohup python -X utf8 scripts/duka_anchors_supervisor.py --procs 6 > logs/duka_anchors_supervisor.log 2>&1 &
    python -X utf8 scripts/duka_anchors_supervisor.py --self-test
"""
# table:ok - a download supervisor, no run results
from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = r"<DATA>\tick_cache_duka_hist"
FETCH = os.path.join(ROOT, "scripts", "fetch_dukascopy_ticks.py")
LOG = os.path.join(ROOT, "logs", "duka_hist_anchors.log")
CHUNK = 44                      # months per process: a whole symbol (173) = four processes, as before
#: the symbols whose months the pipeline needs, in the order to finish them: short tails first (they complete symbols the
#: pipeline can already glue), then the symbols not started
#: T-508 (01.10, operator: "скачай AUDCAD, GBPNZD и EURUSD"): the three best legs of OUR tape (AUDCAD 1.89, GBPNZD 1.08, EURUSD 1.00 yearly income/floor) that the long
#: history did not cover; their conversion pairs (USDCAD, NZDUSD) are in the cache already, EURUSD needs none. The brief of a session reports them while they are missing.
ORDER = ("EURCAD", "NZDUSD", "USDCAD", "GBPCAD", "NZDCHF", "USDCHF", "AUDCAD", "GBPNZD", "EURUSD")


def month_first(y: int, m: int) -> str:
    return "%04d-%02d-01" % (y, m)


def next_month(y: int, m: int) -> tuple:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def runs_of(missing: list, chunk: int = CHUNK) -> list:
    """[(d0, d1)] from a sorted list of missing (y, m): contiguous months joined, each run cut at `chunk` months;
    d1 is the first of the month AFTER the run (fetch_dukascopy_ticks takes [d0, d1))."""
    out, cur = [], []
    for ym in missing:
        if cur and (next_month(*cur[-1]) != ym or len(cur) >= chunk):
            out.append(cur)
            cur = []
        cur.append(ym)
    if cur:
        out.append(cur)
    return [(month_first(*r[0]), month_first(*next_month(*r[-1]))) for r in out]


def alive_fetchers(psutil=None) -> list:
    """[(pid, symbol, d0, d1)] of the running fetch_dukascopy_ticks.py processes, by the script path and the three
    positional arguments of its command line - the identification is the argv, not a substring of some other command."""
    if psutil is None:
        import psutil
    out = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        cl = p.info.get("cmdline") or []
        idx = [i for i, a in enumerate(cl) if os.path.basename(a) == "fetch_dukascopy_ticks.py"]
        if not idx:
            continue
        got = parse_fetcher_args(cl[idx[0] + 1:])
        if got:
            out.append((p.info["pid"],) + got)
    return out


def parse_fetcher_args(args: list):
    """(SYMBOL, d0, d1) of a fetcher's arguments by the fetcher's OWN parser - flags may stand anywhere (cloud review of the
    fixes, 29.09, 4.2: `--skip-existing EURCAD ...` was invisible to the positional guess, so its months were fetched twice)."""
    import fetch_dukascopy_ticks as F
    try:
        ns = F.build_parser().parse_known_args(list(args))[0]
    except SystemExit:
        return None
    if ns.symbol and ns.date_from and ns.date_to and len(ns.symbol) == 6 and len(ns.date_from) == 10 and len(ns.date_to) == 10:
        return ns.symbol.upper(), ns.date_from, ns.date_to
    return None


def supervisor_pids(psutil=None) -> list:
    """Pids of running supervisors, by argv (the script's basename as an argument), never by a substring."""
    if psutil is None:
        import psutil
    me = os.getpid()
    return [p.info["pid"] for p in psutil.process_iter(["pid", "cmdline"])
            if p.info["pid"] != me and any(os.path.basename(a) == "duka_anchors_supervisor.py"
                                           for a in (p.info.get("cmdline") or [])[1:])]


def brief_line(gone: dict, fetchers: list, supervisors: list) -> str:
    """One line for the briefing; empty when the cache is complete (nothing to say)."""
    if not gone:
        return ""
    total = sum(len(v) for v in gone.values())
    return ("не хватает %d мес. (%s); живых закачек %d; надзиратель %s" % (
        total, ", ".join("%s %d" % (s, len(v)) for s, v in gone.items()), len(fetchers),
        ("жив (pid %s)" % ", ".join(str(x) for x in supervisors)) if supervisors
        else "НЕ ЗАПУЩЕН - никто не докачает: nohup python -X utf8 scripts/duka_anchors_supervisor.py --procs 6 &"))


def covered(sym: str, d0: str, d1: str, alive: list) -> bool:
    """A live fetcher of this symbol already holds a range that overlaps [d0, d1)."""
    return any(s == sym and a < d1 and d0 < b for _pid, s, a, b in alive)


def missing_by_symbol(cache: str = CACHE, symbols=None) -> dict:
    symbols = ORDER if symbols is None else symbols
    import t485_anchor_pipeline as P
    want = P.month_range()
    out = {}
    for s in symbols:
        have = P.months_present(s, cache)
        gone = [ym for ym in want if ym not in have]
        if gone:
            out[s] = gone
    return out


def say(msg: str) -> None:
    line = "%s %s" % (dt.datetime.now().strftime("%d.%m %H:%M"), msg)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def start(sym: str, d0: str, d1: str):
    log = os.path.join(ROOT, "logs", "duka_hist_%s_%s.log" % (sym, d0[:4]))
    env = dict(os.environ, NEVOD_TICK_CACHE_DIR=CACHE)
    fh = open(log, "a", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-X", "utf8", FETCH, sym, d0, d1, "--skip-existing"], cwd=ROOT, env=env,
                            stdout=fh, stderr=subprocess.STDOUT)
    return proc, fh, log


#: a child alive longer than this is killed (a stalled socket must not hold the pass for ever): a 44-month range takes about
#: half a day on a loaded feed, so the limit is generous; the cache is the truth and the next pass resumes what was left
CHILD_DEADLINE_S = 24 * 3600
#: the end-of-pass wait for fetchers this pass did not start (the old launcher's) ends after this
WAIT_DEADLINE_S = 12 * 3600


def relevant(live: list, wanted: list) -> list:
    """The live fetchers that hold a range this pass wanted - the only ones worth waiting for (cloud review of the fixes, 29.09,
    4.3: the wait used to block on ANY fetcher of the machine, another symbol's or another cache's)."""
    return [f for f in live if any(covered(s, d0, d1, [f]) for s, d0, d1 in wanted)]


def supervise(procs: int, max_passes: int, poll_s: float = 20.0, pause_s: float = 60.0, cache: str = CACHE,
              starter=start, alive=alive_fetchers, missing=missing_by_symbol, sleep=time.sleep,
              clock=time.monotonic, child_deadline_s: float = CHILD_DEADLINE_S, wait_deadline_s: float = WAIT_DEADLINE_S,
              symbols=None) -> int:
    order = tuple(symbols) if symbols else ORDER                 # the symbols of THIS supervisor, in the order to finish them
    bad_rc = {}                                                  # (sym, d0, d1) -> [rc of each pass that failed]
    for pass_no in range(1, max_passes + 1):
        gone = {s: v for s, v in missing(cache).items() if s in order}
        if not gone:
            say("НОГИ СКАЧАНЫ ПОЛНОСТЬЮ (%s; проход %d): в кэше нет ни одного недостающего месяца" % (", ".join(order), pass_no - 1))
            return 0
        say("проход %d из %d: не хватает %s" % (pass_no, max_passes, "; ".join(
            "%s %d мес." % (s, len(v)) for s, v in gone.items())))
        queue = [(s, d0, d1) for s in order for d0, d1 in runs_of(gone.get(s, []))]
        wanted = list(queue)
        mine = []                                                # [(proc, fh, log, sym, d0, d1, started)]
        while queue or mine:
            for m in list(mine):
                rc = m[0].poll()
                if rc is None and clock() - m[6] > child_deadline_s:
                    say("%s %s..%s: жив дольше %.0f ч - снимаю (кэш - истина, следующий проход докачает)" % (
                        m[3], m[4], m[5], child_deadline_s / 3600.0))
                    try:
                        m[0].kill()
                    except OSError:
                        pass
                    rc = -9
                if rc is not None:
                    m[1].close()
                    with open(m[2], "a", encoding="utf-8") as f:
                        f.write("%s DONE %s %s %s rc=%d\n" % (dt.datetime.now().strftime("%d.%m %H:%M"), m[3], m[4],
                                                              m[5], rc))
                    say("%s %s..%s завершён, rc=%d" % (m[3], m[4], m[5], rc))
                    if rc != 0:
                        bad_rc.setdefault((m[3], m[4], m[5]), []).append(rc)
                    mine.remove(m)
            live = alive()
            while queue and len(live) < procs:
                sym, d0, d1 = queue.pop(0)
                if covered(sym, d0, d1, live):
                    continue                                     # someone else (the old launcher) is on it
                proc, fh, log = starter(sym, d0, d1)
                mine.append((proc, fh, log, sym, d0, d1, clock()))
                live = live + [(proc.pid, sym, d0, d1)]
                say("запущен %s %s..%s (pid %d), живых закачек %d" % (sym, d0, d1, proc.pid, len(live)))
            if queue or mine:
                sleep(poll_s)
        # every process of this pass has ended; a range covered by someone else's process (the old launcher) may still be running:
        # wait for THOSE only, and not for ever (4.3)
        t_wait = clock()
        while relevant(alive(), wanted):
            if clock() - t_wait > wait_deadline_s:
                say("чужие закачки на наших диапазонах живы дольше %.0f ч - иду дальше" % (wait_deadline_s / 3600.0))
                break
            sleep(poll_s)
        sleep(pause_s)
    gone = {s: v for s, v in missing(cache).items() if s in order}
    if gone:
        say("НЕ ДОКАЧАНО после %d проходов: %s" % (max_passes, "; ".join(
            "%s: %s" % (s, ", ".join("%04d-%02d" % ym for ym in v[:12])) for s, v in gone.items())))
        if bad_rc:                                             # 4.4: the codes are part of the answer, not only of the log
            say("ненулевые коды возврата: " + "; ".join(
                "%s %s..%s: %s%s" % (s, d0, d1, ",".join(str(r) for r in rcs),
                                     " (одинаковый на каждом проходе)" if len(rcs) > 1 and len(set(rcs)) == 1 else "")
                for (s, d0, d1), rcs in sorted(bad_rc.items())))
        return 2
    say("НОГИ СКАЧАНЫ ПОЛНОСТЬЮ (%s)" % ", ".join(order))
    return 0


def self_test() -> int:
    # runs: contiguous months join, a gap splits, the chunk cuts
    assert runs_of([(2011, 7)]) == [("2011-07-01", "2011-08-01")]
    assert runs_of([(2011, 12), (2012, 1), (2012, 2), (2012, 5)]) == [("2011-12-01", "2012-03-01"),
                                                                       ("2012-05-01", "2012-06-01")]
    ym, y, m = [], 2008, 1
    for _ in range(100):
        ym.append((y, m))
        y, m = next_month(y, m)
    cut = runs_of(ym, chunk=44)
    assert [r for r in cut][0] == ("2008-01-01", "2011-09-01") and len(cut) == 3, cut     # 44 + 44 + 12
    # a live fetcher covers an overlapping range of the SAME symbol only
    live = [(1, "USDCAD", "2008-01-01", "2011-08-01")]
    assert covered("USDCAD", "2010-01-01", "2010-02-01", live) and not covered("USDCAD", "2011-08-01", "2011-09-01", live)
    assert not covered("EURCAD", "2010-01-01", "2010-02-01", live)

    class P:
        def __init__(self, pid, cl):
            self.info = {"pid": pid, "cmdline": cl}

    class PS:
        @staticmethod
        def process_iter(_attrs):
            return [P(10, ["C:\\Python310\\python.exe", "-X", "utf8", "scripts/fetch_dukascopy_ticks.py", "USDCAD",
                           "2008-01-01", "2011-08-01", "--skip-existing"]),
                    P(11, ["bash.exe", "scripts/duka_anchors_fetch.sh"]),
                    P(12, ["bash.exe", "-c", "echo scripts/fetch_dukascopy_ticks.py EURCAD 2008-01-01 2009-01-01"]),
                    P(13, ["python.exe", "scripts/fetch_dukascopy_ticks.py", "--self-test"])]
    assert alive_fetchers(PS) == [(10, "USDCAD", "2008-01-01", "2011-08-01")], alive_fetchers(PS)

    class PSF:                                     # 4.2: a flag before the symbol, and one after the dates
        @staticmethod
        def process_iter(_attrs):
            return [P(30, ["python.exe", "-X", "utf8", "scripts/fetch_dukascopy_ticks.py", "--skip-existing", "EURCAD",
                           "2008-01-01", "2011-08-01"]),
                    P(31, ["python.exe", "scripts/fetch_dukascopy_ticks.py", "nzdusd", "2012-01-01", "2013-01-01", "--keep-tsv"])]
    assert alive_fetchers(PSF) == [(30, "EURCAD", "2008-01-01", "2011-08-01"), (31, "NZDUSD", "2012-01-01", "2013-01-01")], \
        alive_fetchers(PSF)
    # 4.3: only fetchers holding a range THIS pass wanted are waited for
    live_x = [(1, "AUDJPY", "2008-01-01", "2009-01-01"), (2, "EURCAD", "2008-01-01", "2011-08-01")]
    assert relevant(live_x, [("EURCAD", "2010-01-01", "2010-02-01")]) == [live_x[1]]
    assert relevant(live_x, [("NZDUSD", "2010-01-01", "2010-02-01")]) == []
    assert brief_line({}, [], []) == ""
    assert "НЕ ЗАПУЩЕН" in brief_line({"GBPCAD": [(2008, 1)]}, [], []) and "жив (pid 7)" in brief_line(
        {"GBPCAD": [(2008, 1)]}, [], [7])

    class PS2:
        @staticmethod
        def process_iter(_attrs):
            return [P(20, ["python.exe", "-X", "utf8", "scripts/duka_anchors_supervisor.py", "--procs", "6"]),
                    P(21, ["bash.exe", "-c", "nohup python scripts/duka_anchors_supervisor.py --procs 6"]),
                    P(os.getpid(), ["python.exe", "scripts/duka_anchors_supervisor.py", "--self-test"])]
    assert supervisor_pids(PS2) == [20], supervisor_pids(PS2)
    # the loop: a symbol missing 2 months, one pass starts ONE process for the run, a second pass finds nothing missing
    calls, state = [], {"gone": {"NZDUSD": [(2018, 8), (2018, 9)]}, "gone2": {"AUDCAD": [(2015, 2)], "EURCAD": [(2015, 2)]}}

    class Proc:
        pid = 900
        def poll(self):
            state["gone"] = {}                      # the "download" fills the cache
            state["gone2"].pop("AUDCAD", None)
            return 0

    class FH:
        def close(self):
            pass
    import tempfile
    d = tempfile.mkdtemp(prefix="duka_sup_")
    lg = os.path.join(d, "range.log")
    global LOG
    real_log, LOG = LOG, os.path.join(d, "anchors.log")
    try:
        def starter(sym, d0, d1):
            calls.append((sym, d0, d1))
            return Proc(), FH(), lg
        rc = supervise(procs=2, max_passes=3, poll_s=0, pause_s=0, starter=starter, alive=lambda: [],
                       missing=lambda _c: dict(state["gone"]), sleep=lambda s: None)
        assert rc == 0 and calls == [("NZDUSD", "2018-08-01", "2018-10-01")], (rc, calls)
        assert "rc=0" in open(lg, encoding="utf-8").read()              # the REAL return code is logged
        # never complete: exits 2 and names the months
        rc2 = supervise(procs=2, max_passes=1, poll_s=0, pause_s=0, starter=lambda s, a, b: (_Done(), FH(), lg),
                        alive=lambda: [], missing=lambda _c: {"EURCAD": [(2015, 2)]}, sleep=lambda s: None)
        assert rc2 == 2 and "НЕ ДОКАЧАНО" in open(LOG, encoding="utf-8").read()
        # 4.3/4.4: a child alive past its deadline is killed and its code kept; a foreign fetcher on an unwanted range is not waited for
        clk = [0.0]
        killed = []

        class Hung:
            pid = 902

            def poll(self):
                return None if not killed else -9

            def kill(self):
                killed.append(1)

        def tick(s):
            clk[0] += 100000.0                                  # every sleep is "a day": the deadline passes
        rc3 = supervise(procs=2, max_passes=1, poll_s=0, pause_s=0, starter=lambda s, a, b: (Hung(), FH(), lg),
                        alive=lambda: [(7, "AUDJPY", "2008-01-01", "2009-01-01")], missing=lambda _c: {"EURCAD": [(2015, 2)]},
                        sleep=tick, clock=lambda: clk[0], child_deadline_s=3600.0, wait_deadline_s=3600.0)
        text = open(LOG, encoding="utf-8").read()
        assert rc3 == 2 and killed and "снимаю" in text and "ненулевые коды возврата: EURCAD 2015-02-01..2015-03-01: -9" in text, text
        # T-508: a supervisor restricted to some symbols neither starts nor waits for the others, and finishes when ITS symbols are complete
        calls2 = []
        state["gone2"] = {"AUDCAD": [(2015, 2)], "EURCAD": [(2015, 2)]}
        rc4 = supervise(procs=2, max_passes=2, poll_s=0, pause_s=0, starter=lambda s, a, b: (calls2.append((s, a, b)) or Proc(), FH(), lg),
                        alive=lambda: [], missing=lambda _c: dict(state["gone2"]), sleep=lambda s: None, symbols=["AUDCAD"])
        assert rc4 == 0 and calls2 == [("AUDCAD", "2015-02-01", "2015-03-01")], (rc4, calls2)
        assert "AUDCAD" in ORDER and "GBPNZD" in ORDER and "EURUSD" in ORDER and len(set(ORDER)) == len(ORDER)
    finally:
        LOG = real_log
    print("duka_anchors_supervisor self-test: OK")
    return 0


class _Done:
    pid = 901

    def poll(self):
        return 3                                    # a failing fetcher: rc 3 is logged, the loop goes on


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--brief", action="store_true", help="--status as one line for the briefing (empty when complete)")
    ap.add_argument("--procs", type=int, default=6, help="fetcher processes alive at once, the old launcher's included")
    ap.add_argument("--max-passes", type=int, default=4)
    ap.add_argument("--symbols", default="", help="comma list: supervise only these symbols (default: all of ORDER)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.status and a.brief:
        line = brief_line(missing_by_symbol(), alive_fetchers(), supervisor_pids())
        if line:
            print(line)
        return 0
    if a.status:
        gone = missing_by_symbol()
        for s in ORDER:
            print("  %-7s не хватает %3d мес.%s" % (s, len(gone.get(s, [])), (" (" + ", ".join(
                "%04d-%02d" % ym for ym in gone[s][:8]) + " ...)") if s in gone else ""))
        for pid, s, d0, d1 in alive_fetchers():
            print("  живая закачка: pid %d %s %s..%s" % (pid, s, d0, d1))
        return 0
    return supervise(a.procs, a.max_passes, symbols=[x.strip().upper() for x in a.symbols.split(",") if x.strip()] or None)


if __name__ == "__main__":
    sys.exit(main())
