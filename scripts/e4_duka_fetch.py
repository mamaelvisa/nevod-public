# -*- coding: utf-8 -*-
"""T-576 / E4: THE DUKASCOPY TICKS OF THE SIX LEGS FOR 2022-06-01..2026-07-15, DOWNLOADED UNTIL THE CACHE IS COMPLETE.

The operator's word (chat, 09.10.2026 about 08:00, answering the question of 07:07): "Да, скачивай тики" - for EURCAD, GBPCAD,
GBPNZD, NZDCHF, NZDUSD and USDCAD, from the open Dukascopy datafeed through scripts/fetch_dukascopy_ticks.py, into
D:\\Nevod_tick_cache_duka, about 7 GB at the end and up to 14 GB at the peak. The refused single hours are repaired by
scripts/duka_repair_gaps.py (megabytes, a separate step that the same word covers); the CHF of NZDCHF is converted with the
Robo tape in both arms, as in T-470.

WHY A DRIVER AND NOT THE FETCH SCRIPT ALONE. A leg is 50 monthly units and takes 6-10 hours (T-470 measured 6.4-9 h a pair;
the mini-run of 09.10 08:04 saw 0.6-0.9 requests a second). In that time the feed answers 503 in waves ("No server is
available", seen 09.10 08:14 for every path for a minute), a process can die, the machine can restart. The fetch script is
already resumable by month (--skip-existing, a month is published whole or not at all); what it lacks is somebody who starts it
again. This driver asks the CACHE which months are missing, runs the fetch for them, pauses, and asks again, until nothing is
missing or MAX_ATTEMPTS passes are spent (exit code 0 complete, 2 still missing). A relaunch of the same command by
detach_run --relaunch-markers after a blackout is therefore harmless, and a second copy for the same leg is refused by a pid
lock (two fetchers of one leg would spend the feed's per-IP allowance twice).

The environment variable NEVOD_TICK_CACHE_DIR is set HERE, to the Dukascopy directory, over whatever the caller had: the fetch
script refuses to run without it because a foreign tape under the name of ours would land on top of the Robo tape the whole corpus
was measured on.

    python -X utf8 scripts/e4_duka_fetch.py NZDUSD          # one leg, until complete
    python -X utf8 scripts/e4_duka_fetch.py --status        # months on disk per leg
    python -X utf8 scripts/e4_duka_fetch.py --self-test
"""
# table:ok - a download driver, no run results
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import fetch_dukascopy_ticks as fetch  # noqa: E402

CACHE = r"<DATA>\tick_cache_duka"
D_FROM = dt.date(2022, 6, 1)
D_TO = dt.date(2026, 7, 15)
#: In the order of use: NZDUSD and USDCAD have a USD quote or are their own conversion pair, the crosses follow.
LEGS = ("NZDUSD", "USDCAD", "GBPNZD", "EURCAD", "GBPCAD", "NZDCHF")
MAX_ATTEMPTS = 24            # passes of the fetch per launch; a pass that finds nothing missing ends the driver at once
PAUSE_SEC = 180.0            # between two passes while months are still missing: the feed answers 503 in waves
#: The feed's health gate. 09.10 08:24-08:27, with OUR fetcher stopped, single probes took 21-33 s or timed out and 16 parallel ones
#: got 4 answers, 8 resets and 4 timeouts: the service itself was unwell. First version: no month before two good probes of three
#: (an answer within 8 s). At 10:19 the feed answered in 9-13 s and a scaling test (4/8/12 parallel: 0/1/5 answers in 21-28 s) showed about 0.2 good
#: answers a second; the OPERATOR then said (chat, 09.10 about 10:50): "variant A, we watch the dynamics, if it gives, even slowly, we download".
#: So the gate now only keeps the driver from burning a month on a DEAD feed: one answer 200 of three probes within PROBE_MAX_SEC counts as alive, and the
#: hours that fail are retried RETRIES times (fetch.RETRIES is 4 by default; with one answer in two or three a hole costs 8 attempts, not 4).
PROBE_OF = 3
PROBE_NEED = 1
PROBE_MAX_SEC = 30.0
PROBE_TIMEOUT = 35.0         # the socket timeout of a probe: longer than the good-answer limit, or a good answer could never be seen
PROBE_POLL_SEC = 300.0
MAX_WAIT_SEC = 72 * 3600.0   # one launch waits this long in total for the feed, then gives up with exit 2
AFTER_POLL_SEC = 120.0       # how often a launch queued behind another leg looks at the cache and the lock (local files, no requests)
RETRIES = 8                  # attempts per hourly file (fetch.RETRIES); the feed's own default is 4
BACKOFF = 3.0                # seconds, multiplied by the attempt number (fetch.BACKOFF); the feed's own default is 2
PROBE_PATH = "/datafeed/%s/2024/03/15/10h_ticks.bi5"      # 2024-04-15 10:00 UTC: a Monday, a liquid hour (the month is zero-based in the feed)
LOCK_DIR = os.path.join(ROOT, "logs")
LOCK_NAP = 0.05              # seconds: the pause between two tries to take a lock (and a random extra up to the same length, so that contenders fall out of step)


def window_months(d_from: dt.date = D_FROM, d_to: dt.date = D_TO) -> list:
    """[(first day, end)] of every monthly unit of the window; the last one is the partial month up to d_to."""
    return fetch.months(d_from, d_to)


def missing_months(symbol: str, cache: str = CACHE, on_disk=None) -> list:
    """The monthly units of the window that are not whole in the cache. The cache is the only truth."""
    on_disk = on_disk or fetch.month_on_disk
    return [(a, b) for a, b in window_months() if not on_disk(symbol, a, b, cache)]


def lock_path(symbol: str, lock_dir: str = LOCK_DIR) -> str:
    return os.path.join(lock_dir, "e4_duka_%s.lock" % symbol.upper())


def build_parser(quiet: bool = False) -> argparse.ArgumentParser:
    """The command line of the driver. quiet=True: a bad line raises ValueError instead of printing and exiting (driver_leg reads the lines of OTHER processes)."""
    class _Quiet(argparse.ArgumentParser):
        def error(self, message):
            raise ValueError(message)
    ap = (_Quiet if quiet else argparse.ArgumentParser)(description=__doc__.split("\n")[0])
    ap.add_argument("symbol", nargs="?", default="")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--after", default="", metavar="LEG", help="start when LEG is complete or its driver is gone (a queue of legs, one behind another)")
    ap.add_argument("--self-test", action="store_true")
    return ap


def driver_leg(args):
    """The leg that a command line of THIS script drives, read with the script's own parser, so that `EURCAD --after USDCAD` and `--after USDCAD EURCAD` are the same driver (the audit of
    09.10 found the second form unrecognised: its holder looked like a stranger and the lock was taken over). '' when the line names no leg (--status), None when it is not a line of
    this script or cannot be parsed."""
    for i, a in enumerate(args):
        if a.replace("\\", "/").endswith("e4_duka_fetch.py"):
            try:
                ns, _rest = build_parser(quiet=True).parse_known_args(list(args[i + 1:]))
            except (ValueError, SystemExit):
                return None
            return (ns.symbol or "").upper()
    return None


def proc_is_driver(pid: int, symbol: str) -> bool:
    """Whether `pid` is a live e4_duka_fetch driver OF THIS LEG. A bare pid is not enough: after a reboot the number of a dead driver can belong to anything. A process that cannot be read counts as
    a holder (a second fetcher of one leg spends the feed's allowance twice; a wrong 'alive' only makes this copy wait or stop)."""
    import psutil
    try:
        args = psutil.Process(pid).cmdline()
    except psutil.NoSuchProcess:
        return False
    except (psutil.AccessDenied, psutil.ZombieProcess):
        return True
    return driver_leg(args) == symbol.upper()


def marker_registered(symbol: str, marker_dir: str | None = None, stale_fn=None) -> bool:
    """Whether a detached job that drives the leg is still registered AND fresh enough to be raised again. detach_run keeps a job's marker until a clean exit, and --relaunch-markers raises it after a
    blackout under a NEW name (e4duka_<leg>_r1: the old marker is deleted once the launch returns), so the marker is found by what it RUNS (its argv, read with driver_leg), not by its file name
    (audit of 09.10: by name the rule held only for predecessors the relaunch loop had not reached yet). A STALE marker (detach_run does not relaunch it) does not count. A queued launch behind a
    registered leg WAITS for it; a leg with no marker was stopped by hand or never started."""
    if stale_fn is None:
        import detach_run
        stale_fn = detach_run.marker_stale
    d = marker_dir or os.path.join(ROOT, "logs", "detached")
    for path in glob.glob(os.path.join(d, "*.marker.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and driver_leg([str(a) for a in (m.get("argv") or [])]) == symbol.upper() and not stale_fn(m):
            return True
    return False


def acquire(symbol: str, lock_dir: str = LOCK_DIR, pid: int | None = None, alive=None) -> bool:
    """Take the leg's pid lock; False when a live driver of the leg holds it. A lock of a dead pid, or of a pid that is no longer this leg's driver, is taken over.
    The file is CREATED exclusively (O_EXCL): of launches that start at the same moment exactly one creates it (a read followed by a write let every one of them through in 150 of 150 trials
    of the audit of 09.10). A stale file is removed only if it still holds what was judged stale; a file that is still EMPTY after a short wait belongs to a creator that died between
    the creation and the write, and counts as stale. The lock directory belongs to the git tree: a driver started from another tree does not see this lock (only the main tree starts them)."""
    if alive is None:
        alive = lambda p: proc_is_driver(p, symbol)                    # noqa: E731
    path = lock_path(symbol, lock_dir)
    os.makedirs(lock_dir, exist_ok=True)
    me = os.getpid() if pid is None else pid
    empty_looks = 0
    for attempt in range(12):
        if attempt:
            time.sleep(LOCK_NAP + random.random() * LOCK_NAP)        # contenders fall out of step (twelve tries without a pause failed a valid launch in the audit of 09.10)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                with open(path, "rb") as fh:
                    text = fh.read().decode("ascii", "replace")          # bytes that are no pid are garbage, not a crash
            except OSError:
                continue                          # gone or busy for a moment: look again
            if not text.strip() and empty_looks < 4:
                empty_looks += 1                  # the creator is between the creation and the write: look again after the nap
                continue
            try:
                held = int(text.strip() or 0)
            except ValueError:
                held = 0
            if held == me:
                return True
            if held and alive(held):
                return False
            try:                                  # stale: remove exactly what was judged stale, then create it again
                with open(path, "rb") as fh:
                    unchanged = fh.read().decode("ascii", "replace") == text
                if unchanged:
                    os.remove(path)
            except OSError:
                pass
            continue
        except OSError:                           # PermissionError: another launch is removing or creating the file at this very moment
            continue
        try:
            os.write(fd, str(me).encode("ascii"))
        finally:
            os.close(fd)
        return True
    return False


def release(symbol: str, lock_dir: str = LOCK_DIR, pid: int | None = None) -> None:
    """Drop the lock only if it is ours."""
    path = lock_path(symbol, lock_dir)
    me = os.getpid() if pid is None else pid
    try:
        with open(path, encoding="ascii") as fh:
            held = int((fh.read() or "0").strip() or 0)
        if held == me:
            os.remove(path)
    except (OSError, ValueError):
        pass


def holder_alive(symbol: str, lock_dir: str = LOCK_DIR, alive=None) -> bool:
    """Whether a live driver of the leg holds the pid lock of the leg."""
    if alive is None:
        alive = lambda p: proc_is_driver(p, symbol)                    # noqa: E731
    try:
        with open(lock_path(symbol, lock_dir), encoding="ascii") as fh:
            held = int((fh.read() or "0").strip() or 0)
    except (OSError, ValueError):
        return False
    return bool(held) and bool(alive(held))


def wait_for_leg(after: str, missing_fn, alive_fn, sleep_fn=time.sleep, poll: float = AFTER_POLL_SEC,
                 max_wait: float = MAX_WAIT_SEC, log=print, registered_fn=None) -> bool:
    """Let this launch start when the leg `after` is complete or its driver is gone for good (stopped by hand or never started), so that a queue of
    legs runs by itself, one behind another, without anybody waking up to start the next one. A predecessor that is NOT alive but still REGISTERED
    (registered_fn: the detached job's marker exists) is about to be raised again - after a blackout detach_run relaunches the markers in alphabetical order, and
    a queued leg that read 'not alive' as 'dead' would start before its predecessor (up to five legs of four threads at once on a feed that already answered 429).
    False when max_wait seconds have not been enough."""
    waited = 0.0
    while True:
        if not missing_fn(after):
            return True
        if not alive_fn(after):
            if registered_fn is None or not registered_fn(after):
                log("[e4] the driver of %s is not alive, not registered, and its cache is incomplete - this launch starts anyway" % after)
                return True
            if waited == 0.0:
                log("[e4] the driver of %s is not alive yet but its job is registered (it will be relaunched) - waiting" % after)
        if waited >= max_wait:
            log("[e4] %s did not finish in %.0f s - this launch gives up" % (after, waited))
            return False
        sleep_fn(poll)
        waited += poll


def probe_feed(symbol: str):
    """(status or error name, seconds) of ONE request for a known-good hour of the symbol. Never raises."""
    import http.client
    t0 = time.time()
    try:
        conn = http.client.HTTPSConnection(fetch.HOST, timeout=PROBE_TIMEOUT)
        conn.request("GET", PROBE_PATH % symbol, headers={"User-Agent": "Mozilla/5.0"})
        r = conn.getresponse()
        body = r.read()
        conn.close()
        return (r.status if body or r.status != 200 else "empty"), time.time() - t0
    except Exception as exc:                              # noqa: BLE001 - a refused, reset or timed out probe is an answer
        return type(exc).__name__, time.time() - t0


def wait_healthy(symbol: str, probe_fn, sleep_fn=time.sleep, log=print, poll: float = PROBE_POLL_SEC,
                 max_wait: float = MAX_WAIT_SEC, need: int = PROBE_NEED, of: int = PROBE_OF) -> bool:
    """Block until `need` of `of` probes answer 200 within PROBE_MAX_SEC; False when max_wait seconds of waiting have not been enough."""
    waited = 0.0
    while True:
        good = 0
        for _ in range(of):
            st, sec = probe_fn(symbol)
            if st == 200 and sec <= PROBE_MAX_SEC:
                good += 1
        if good >= need:
            return True
        if waited >= max_wait:
            log("[e4] %s: the feed stayed unwell for %.0f s - giving up this launch" % (symbol, waited))
            return False
        log("[e4] %s: the feed is unwell (%d of %d probes good) - waiting %.0f s" % (symbol, good, of, poll))
        sleep_fn(poll)
        waited += poll


def drive(symbol: str, run_fn, missing_fn, sleep_fn=time.sleep, max_attempts: int = MAX_ATTEMPTS,
          pause: float = PAUSE_SEC, log=print, gate=None) -> int:
    """Fetch the missing months ONE UNIT AT A TIME until none is missing (0) or the passes are spent (2); 2 as well when the
    gate (the feed's health, see wait_healthy) gives up. A unit that raises is logged and left for the next pass, which starts after the pause."""
    for k in range(1, max_attempts + 1):
        todo = missing_fn(symbol)
        if not todo:
            log("[e4] %s: the cache is complete (%d months) - nothing to fetch" % (symbol, len(window_months())))
            return 0
        log("[e4] %s: pass %d of %d, %d of %d months missing, the first %s"
            % (symbol, k, max_attempts, len(todo), len(window_months()), todo[0][0]))
        for a, b in todo:
            if gate is not None and not gate(symbol):
                return 2
            try:
                run_fn(symbol, a, b, skip_existing=True)
            except Exception as exc:                      # noqa: BLE001 - a dead unit must not end the leg
                log("[e4] %s: %s raised %s: %s" % (symbol, a, type(exc).__name__, str(exc)[:200]))
        if not missing_fn(symbol):
            log("[e4] %s: the cache is complete" % symbol)
            return 0
        if k < max_attempts:
            sleep_fn(pause)
    left = missing_fn(symbol)
    log("[e4] %s: %d passes spent, %d months still missing, the first %s" % (symbol, max_attempts, len(left), left[0][0] if left else "-"))
    return 2 if left else 0


def status_lines(cache: str = CACHE, on_disk=None) -> list:
    total = len(window_months())
    out = []
    for sym in LEGS:
        miss = missing_months(sym, cache, on_disk)
        out.append("%-7s %2d of %d months on disk%s" % (sym, total - len(miss), total, "" if not miss else ", the first missing %s" % miss[0][0]))
    return out


def main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    os.environ["NEVOD_TICK_CACHE_DIR"] = CACHE           # over whatever the caller had: see the docstring
    fetch.RETRIES = RETRIES                              # read by fetch.fetch_span at call time: a slow feed needs more attempts per hour
    fetch.BACKOFF = BACKOFF
    if a.status:
        print("\n".join(status_lines()))
        return 0
    sym = a.symbol.upper()
    if sym not in LEGS:
        ap.error("symbol must be one of: " + ", ".join(LEGS))
    if not acquire(sym):
        print("[e4] %s: another live process holds the lock %s - this copy stops" % (sym, lock_path(sym)))
        return 3
    try:
        if a.after:
            after = a.after.upper()
            if after not in LEGS or after == sym:
                ap.error("--after must name another of the six legs")
            if not wait_for_leg(after, missing_months, holder_alive, registered_fn=marker_registered):
                return 2
        return drive(sym, fetch.run, missing_months, gate=lambda s: wait_healthy(s, probe_feed))
    finally:
        release(sym)


# ---------------------------------------------------------------------------------------------------------- self-test
def self_test() -> int:
    import tempfile
    fails = []

    def check(name, cond):
        print(("ok   " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    months = window_months()
    check("the window has 50 monthly units, 2022-06 first, the partial 2026-07 last",
          len(months) == 50 and months[0] == (dt.date(2022, 6, 1), dt.date(2022, 7, 1)) and months[-1] == (dt.date(2026, 7, 1), dt.date(2026, 7, 15)))
    check("the six legs are the ones the operator named, once each",
          sorted(LEGS) == sorted(["EURCAD", "GBPCAD", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD"]) and len(set(LEGS)) == 6)
    check("the cache is the Dukascopy directory, not the Robo tick_cache", CACHE.lower().endswith("nevod_tick_cache_duka"))
    present = {(dt.date(2022, 6, 1)), dt.date(2022, 8, 1)}
    miss = missing_months("NZDUSD", "x", on_disk=lambda s, a_, b_, c_: a_ in present and s == "NZDUSD")
    check("missing_months lists every unit the cache lacks, in order", len(miss) == 48 and miss[0][0] == dt.date(2022, 7, 1) and miss[1][0] == dt.date(2022, 9, 1))
    check("missing_months asks the cache with the symbol, the unit and the directory",
          missing_months("USDCAD", "dir", on_disk=lambda s, a_, b_, c_: (s, c_) == ("USDCAD", "dir")) == [])
    check("status_lines counts what is on disk and names the FIRST missing month",
          status_lines("x", on_disk=lambda s, a_, b_, c_: a_ > dt.date(2022, 7, 1))[0] == "NZDUSD  48 of 50 months on disk, the first missing 2022-06-01")

    # drive: complete at once
    logs = []
    calls = []
    rc = drive("NZDUSD", lambda *a_, **k_: calls.append(a_), lambda s: [], sleep_fn=lambda s: calls.append(("sleep", s)), log=logs.append)
    check("a complete cache ends the driver at once, without a fetch and without a pause", rc == 0 and calls == [])
    # drive: two passes, the second completes
    state = {"left": [(dt.date(2022, 6, 1), dt.date(2022, 7, 1))]}
    runs = []
    sleeps = []

    def run_fn(sym, d0, d1, skip_existing=False):
        runs.append((sym, d0, d1, skip_existing))
        if len(runs) == 2:
            state["left"] = []

    rc = drive("USDCAD", run_fn, lambda s: state["left"], sleep_fn=sleeps.append, max_attempts=5, pause=7.0, log=logs.append)
    check("two passes, the second one completes: exit 0, one pause of the given length between them", rc == 0 and len(runs) == 2 and sleeps == [7.0])
    check("every call asks for skip_existing and for exactly one monthly unit of the window",
          all(r[0] == "USDCAD" and r[3] is True and (r[1], r[2]) in window_months() for r in runs))
    # drive: never completes
    runs.clear()
    sleeps.clear()
    state["left"] = [(dt.date(2022, 6, 1), dt.date(2022, 7, 1))]
    def run_never(sym, d0, d1, skip_existing=False):
        runs.append((sym, d0, d1, skip_existing))

    rc = drive("GBPNZD", run_never, lambda s: state["left"], sleep_fn=sleeps.append, max_attempts=3, pause=1.0, log=logs.append)
    check("passes spent: exit 2 after exactly max_attempts passes and max_attempts-1 pauses", rc == 2 and len(runs) == 3 and len(sleeps) == 2)

    # drive: a raising pass is counted and the next one starts
    def boom(sym, d0, d1, skip_existing=False):
        raise RuntimeError("feed down")

    sleeps.clear()
    state["left"] = [(dt.date(2022, 6, 1), dt.date(2022, 7, 1))]
    rc = drive("EURCAD", boom, lambda s: state["left"], sleep_fn=sleeps.append, max_attempts=2, pause=1.0, log=logs.append)
    check("a raising pass does not end the driver; it is logged and counted", rc == 2 and len(sleeps) == 1 and any("RuntimeError" in m for m in logs))

    # the gate inside drive: asked before EVERY monthly unit; a gate that gives up ends the launch
    gate_calls = []
    runs.clear()
    state["left"] = [(dt.date(2022, 6, 1), dt.date(2022, 7, 1)), (dt.date(2022, 7, 1), dt.date(2022, 8, 1))]
    rc = drive("USDCAD", run_never, lambda s: state["left"], sleep_fn=lambda s: None, max_attempts=1, pause=1.0, log=logs.append,
               gate=lambda s: gate_calls.append(s) or True)
    check("the gate is asked before EVERY monthly unit, and each unit is fetched on its own", len(gate_calls) == 2 and len(runs) == 2 and runs[0][1] != runs[1][1])
    runs.clear()
    rc = drive("USDCAD", run_never, lambda s: state["left"], sleep_fn=lambda s: None, max_attempts=3, pause=1.0, log=logs.append, gate=lambda s: False)
    check("a gate that gives up ends the launch with exit 2 and no fetch at all", rc == 2 and runs == [])

    # wait_healthy
    w_sleeps = []
    seq = iter([(200, 1.0), (503, 0.1), (200, 2.0)])
    ok = wait_healthy("X", lambda s: next(seq), sleep_fn=w_sleeps.append, log=logs.append)
    check("wait_healthy: two good probes of three pass at once, without a pause", ok is True and w_sleeps == [])
    seq = iter([(200, PROBE_MAX_SEC), (200, PROBE_MAX_SEC), (503, 0.1)])
    check("wait_healthy: an answer at exactly the time limit is good", wait_healthy("X", lambda s: next(seq), sleep_fn=w_sleeps.append, log=logs.append) is True)
    bad_then_good = iter([(200, PROBE_MAX_SEC + 0.1), (200, PROBE_MAX_SEC + 20.0), (503, 0.1), (200, 1.0), (200, 1.0), (200, 1.0)])
    w_sleeps.clear()
    ok = wait_healthy("X", lambda s: next(bad_then_good), sleep_fn=w_sleeps.append, log=logs.append, poll=11.0)
    check("wait_healthy: answers slower than the limit are not good; one pause of the given length, then the feed passes", ok is True and w_sleeps == [11.0])
    w_sleeps.clear()
    ok = wait_healthy("X", lambda s: (503, 0.1), sleep_fn=w_sleeps.append, log=logs.append, poll=200.0, max_wait=400.0)
    check("wait_healthy: a feed that never recovers is waited for exactly max_wait seconds and then given up (2 pauses of 200 s for 400)", ok is False and w_sleeps == [200.0, 200.0])
    seq = iter([(200, 1.0), (200, 1.0), (503, 0.1)] * 2)
    w_sleeps.clear()
    ok = wait_healthy("X", lambda s: next(seq), sleep_fn=w_sleeps.append, log=logs.append, poll=5.0, max_wait=5.0, need=3)
    check("wait_healthy: the number of good probes needed is honoured (two good of three do not pass when three are needed)", ok is False and w_sleeps == [5.0])
    check("wait_healthy: only an answer 200 counts, not 404 or 429 or an error name",
          wait_healthy("X", lambda s: (404, 0.1), sleep_fn=w_sleeps.append, log=logs.append, poll=1.0, max_wait=0.0) is False
          and wait_healthy("X", lambda s: ("TimeoutError", 0.1), sleep_fn=w_sleeps.append, log=logs.append, poll=1.0, max_wait=0.0) is False)
    check("the probe path is the Monday 2024-04-15 10:00 UTC hour of the symbol (the feed counts months from zero)",
          PROBE_PATH % "NZDUSD" == "/datafeed/NZDUSD/2024/03/15/10h_ticks.bi5" and dt.date(2024, 4, 15).weekday() == 0)
    check("the health gate is three probes, one answer needed within 30 s, a check every 5 minutes, three days at most; the probe socket outlasts the limit",
          (PROBE_OF, PROBE_NEED, PROBE_MAX_SEC, PROBE_POLL_SEC, MAX_WAIT_SEC) == (3, 1, 30.0, 300.0, 72 * 3600.0) and PROBE_TIMEOUT == 35.0 and PROBE_TIMEOUT > PROBE_MAX_SEC)
    check("the hourly retry count is 8 and the backoff 3 s (the slow feed of 09.10)", (RETRIES, BACKOFF) == (8, 3.0))

    # wait_for_leg: a queue of legs without anybody waking up
    nap = []
    check("wait_for_leg: a complete predecessor lets the launch start at once", wait_for_leg("NZDUSD", lambda s: [], lambda s: True, sleep_fn=nap.append, log=logs.append) is True and nap == [])
    nap.clear()
    ok_dead = wait_for_leg("NZDUSD", lambda s: [1], lambda s: False, sleep_fn=nap.append, log=logs.append)
    check("wait_for_leg: a dead predecessor with an incomplete cache does not hold the launch back (it starts anyway and says so)", ok_dead is True and nap == [] and any("not alive" in m for m in logs))
    seq_left = iter([[1], [1], []])
    ok_wait = wait_for_leg("NZDUSD", lambda s: next(seq_left), lambda s: True, sleep_fn=nap.append, poll=7.0, log=logs.append)
    check("wait_for_leg: waits with the given pause while the predecessor is alive and incomplete, and starts when it completes", ok_wait is True and nap == [7.0, 7.0])
    nap.clear()
    ok_give = wait_for_leg("NZDUSD", lambda s: [1], lambda s: True, sleep_fn=nap.append, poll=5.0, max_wait=10.0, log=logs.append)
    check("wait_for_leg: gives up after exactly max_wait seconds of waiting (two pauses of 5 s for 10)", ok_give is False and nap == [5.0, 5.0])
    with tempfile.TemporaryDirectory() as td2:
        check("holder_alive: no lock file - no holder", holder_alive("USDCAD", td2, alive=lambda p: True) is False)
        open(lock_path("USDCAD", td2), "w", encoding="ascii").write("4242")
        check("holder_alive: a lock whose pid is alive", holder_alive("USDCAD", td2, alive=lambda p: p == 4242) is True)
        check("holder_alive: a lock whose pid is gone", holder_alive("USDCAD", td2, alive=lambda p: False) is False)
        open(lock_path("USDCAD", td2), "w", encoding="ascii").write("not a pid")
        check("holder_alive: a lock with garbage in it is no holder", holder_alive("USDCAD", td2, alive=lambda p: True) is False)
    check("the queue poll is two minutes (local files only, no request to the feed)", AFTER_POLL_SEC == 120.0)

    # a registered but not yet running predecessor is WAITED for (the restart storm after a blackout), an unregistered one is not
    nap.clear()
    left_seq = iter([[1], [1], []])
    ok_reg = wait_for_leg("NZDUSD", lambda s: next(left_seq), lambda s: False, sleep_fn=nap.append, poll=9.0, log=logs.append, registered_fn=lambda s: True)
    check("wait_for_leg: a predecessor that is not alive but REGISTERED is waited for with the given pause, and the launch starts when it completes", ok_reg is True and nap == [9.0, 9.0])
    nap.clear()
    ok_reg_give = wait_for_leg("NZDUSD", lambda s: [1], lambda s: False, sleep_fn=nap.append, poll=5.0, max_wait=10.0, log=logs.append, registered_fn=lambda s: True)
    check("wait_for_leg: a registered predecessor that never comes up is waited for exactly max_wait seconds, then the launch gives up", ok_reg_give is False and nap == [5.0, 5.0])
    nap.clear()
    ok_unreg = wait_for_leg("NZDUSD", lambda s: [1], lambda s: False, sleep_fn=nap.append, poll=5.0, log=logs.append, registered_fn=lambda s: False)
    check("wait_for_leg: an unregistered dead predecessor does not hold the launch back", ok_unreg is True and nap == [])
    with tempfile.TemporaryDirectory() as td3:
        fresh_ts = dt.datetime.now().isoformat(timespec="seconds")
        script_ = "scripts/e4_duka_fetch.py"

        def put_marker(name, argv, stamp=fresh_ts):
            with open(os.path.join(td3, name + ".marker.json"), "w", encoding="utf-8") as fh_:
                json.dump({"name": name, "argv": argv, "started_at": stamp, "last_seen": stamp}, fh_)
        put_marker("e4duka_nzdusd", ["python", "-u", "-X", "utf8", script_, "NZDUSD"])
        check("marker_registered: the marker of the leg's detached job says the job is registered; another leg's does not",
              marker_registered("NZDUSD", td3) is True and marker_registered("USDCAD", td3) is False)
        os.remove(os.path.join(td3, "e4duka_nzdusd.marker.json"))
        put_marker("e4duka_nzdusd_r1", ["python", script_, "--after", "USDCAD", "NZDUSD"])
        check("marker_registered: a job RELAUNCHED under a new name (detach_run gives e4duka_<leg>_r1) is found by what it runs, in any form of the command line and in any letter case of the leg",
              marker_registered("NZDUSD", td3) is True and marker_registered("nzdusd", td3) is True and marker_registered("USDCAD", td3) is False)
        os.remove(os.path.join(td3, "e4duka_nzdusd_r1.marker.json"))
        put_marker("e4duka_nzdusd_r2", ["python", script_, "NZDUSD"], stamp="2020-01-01T00:00:00")
        check("marker_registered: a STALE marker (detach_run does not relaunch it) does not count", marker_registered("NZDUSD", td3) is False)
        put_marker("other_job", ["python", "scripts/other.py", "NZDUSD"])
        open(os.path.join(td3, "broken.marker.json"), "w").write("{not json")
        open(os.path.join(td3, "listed.marker.json"), "w").write("[1]")
        check("marker_registered: a marker of another script that names the leg, an unreadable marker and a marker that is no object are ignored", marker_registered("NZDUSD", td3) is False)
        put_marker("e4duka_nzdusd", ["python", script_, "NZDUSD"])
        check("marker_registered: the staleness rule can be injected (a fresh marker declared stale does not count)",
              marker_registered("NZDUSD", td3, stale_fn=lambda m: False) is True and marker_registered("NZDUSD", td3, stale_fn=lambda m: True) is False)
    # the identity of the lock holder: the leg is the first argument after the script, not any word of the command line
    import psutil as _ps

    class _FakeProc:
        table = {}

        def __init__(self, pid):
            if pid not in self.table:
                raise _ps.NoSuchProcess(pid)
            self.pid = pid

        def cmdline(self):
            v = self.table[self.pid]
            if v == "denied":
                raise _ps.AccessDenied(self.pid)
            return v

    _FakeProc.table = {11: ["python", "-X", "utf8", "-u", "scripts\e4_duka_fetch.py", "GBPNZD", "--after", "NZDUSD"], 12: ["python", "scripts/e4_duka_fetch.py", "--status"],
                       13: ["python", "scripts/other.py", "NZDUSD"], 14: "denied", 15: ["python", "scripts/e4_duka_fetch.py"],
                       16: ["python", "-u", "scripts/e4_duka_fetch.py", "--after", "NZDUSD", "GBPNZD"], 17: ["python", "scripts/e4_duka_fetch.py", "--after"]}
    saved_proc = _ps.Process
    _ps.Process = _FakeProc
    try:
        r_ok = proc_is_driver(11, "GBPNZD")
        r_after = proc_is_driver(11, "NZDUSD")
        r_lower = proc_is_driver(11, "gbpnzd")
        r_flag = proc_is_driver(12, "NZDUSD")
        r_other = proc_is_driver(13, "NZDUSD")
        r_gone = proc_is_driver(99, "NZDUSD")
        r_denied = proc_is_driver(14, "NZDUSD")
        r_bare = proc_is_driver(15, "NZDUSD")
        r_first = proc_is_driver(16, "GBPNZD")
        r_first_after = proc_is_driver(16, "NZDUSD")
        r_broken = proc_is_driver(17, "NZDUSD")
    finally:
        _ps.Process = saved_proc
    check("proc_is_driver: the leg of the command line is the argument right after the script (also with a backslash path and any letter case)", r_ok is True and r_lower is True)
    check("proc_is_driver: the leg named only after --after is not the driver's leg", r_after is False)
    check("proc_is_driver: the --status call, another script, a vanished pid and a bare script call are not holders", r_flag is False and r_other is False and r_gone is False and r_bare is False)
    check("proc_is_driver: a process that cannot be read counts as a holder", r_denied is True)
    check("proc_is_driver: the option-first form `--after NZDUSD GBPNZD` is the driver of GBPNZD (not of NZDUSD), the audit of 09.10 found it unrecognised",
          r_first is True and r_first_after is False)
    check("proc_is_driver: a line of the script that does not parse (--after without a value) is not a holder", r_broken is False)
    check("driver_leg reads the leg from the script's own parser: any order, a backslash path, lower case; '' for --status; None for another script",
          driver_leg(["python", "x\\e4_duka_fetch.py", "eurcad", "--after", "USDCAD"]) == "EURCAD" and driver_leg(["python", "e4_duka_fetch.py", "--after", "USDCAD", "EURCAD"]) == "EURCAD"
          and driver_leg(["python", "e4_duka_fetch.py", "--status"]) == "" and driver_leg(["python", "other.py", "EURCAD"]) is None and driver_leg([]) is None
          and driver_leg(["python", "e4_duka_fetch.py", "--after"]) is None)
    with tempfile.TemporaryDirectory() as td4:
        open(lock_path("USDCAD", td4), "w", encoding="ascii").write(str(os.getpid()))
        check("a lock whose pid now belongs to a process that is not this leg's driver is taken over (the reused pid after a reboot)", holder_alive("USDCAD", td4) is False and acquire("USDCAD", td4) is True)
        open(lock_path("USDCAD", td4), "w", encoding="ascii").write(str(os.getppid()))
        check("a lock held by ANOTHER live process that is not this leg's driver (the parent of this test) is taken over too, by the default identity check",
              holder_alive("USDCAD", td4) is False and acquire("USDCAD", td4) is True)
        release("USDCAD", td4)
    seen_globs = []
    real_glob = glob.glob
    glob.glob = lambda pattern, *a_, **k_: (seen_globs.append(pattern), [])[1]
    try:
        marker_registered("NZDUSD")
    finally:
        glob.glob = real_glob
    check("marker_registered looks at every marker (*.marker.json) of logs/detached by default", seen_globs == [os.path.join(ROOT, "logs", "detached", "*.marker.json")])

    # probe_feed on a fake connection (no network in a self-test)
    import http.client as _hc

    class _Resp:
        def __init__(self, st, body):
            self.status, self._b = st, body

        def read(self):
            return self._b

    class _Conn:
        mode = "ok"
        last = None

        def __init__(self, host, timeout=None):
            self.host, self.timeout = host, timeout

        def request(self, method, path, headers=None):
            _Conn.last = (self.host, method, path, self.timeout)

        def getresponse(self):
            if _Conn.mode == "boom":
                raise TimeoutError("x")
            return _Resp({"ok": 200, "503": 503, "empty": 200}[_Conn.mode], {"ok": b"data", "503": b"<html>", "empty": b""}[_Conn.mode])

        def close(self):
            pass

    saved_conn = _hc.HTTPSConnection
    _hc.HTTPSConnection = _Conn
    try:
        r_ok = probe_feed("NZDUSD")
        _Conn.mode = "503"
        r_503 = probe_feed("NZDUSD")
        _Conn.mode = "boom"
        r_boom = probe_feed("NZDUSD")
        _Conn.mode = "empty"
        r_empty = probe_feed("NZDUSD")
    finally:
        _hc.HTTPSConnection = saved_conn
    check("probe_feed asks the feed host with GET for the symbol's probe hour and the probe timeout",
          _Conn.last == (fetch.HOST, "GET", PROBE_PATH % "NZDUSD", PROBE_TIMEOUT))
    check("probe_feed: an answer 200 with a body is 200; a 503 is 503; a raised error is its name; an empty 200 is 'empty'",
          r_ok[0] == 200 and r_503[0] == 503 and r_boom[0] == "TimeoutError" and r_empty[0] == "empty" and all(isinstance(r[1], float) for r in (r_ok, r_503, r_boom, r_empty)))

    check("the default patience is sane: 12 to 60 passes, a pause of one to ten minutes", 12 <= MAX_ATTEMPTS <= 60 and 60.0 <= PAUSE_SEC <= 600.0)
    check("the lock file name does not depend on the case of the symbol", lock_path("nzdusd", "d") == lock_path("NZDUSD", "d"))
    # the pid lock
    with tempfile.TemporaryDirectory() as td:
        check("the first copy takes the lock", acquire("GBPCAD", td, pid=111, alive=lambda p: True))
        check("a second copy is refused while the holder is alive", not acquire("GBPCAD", td, pid=222, alive=lambda p: True))
        check("a lock of a dead pid is taken over", acquire("GBPCAD", td, pid=222, alive=lambda p: False))
        release("GBPCAD", td, pid=111)
        check("a copy that is not the holder cannot drop the lock", os.path.exists(lock_path("GBPCAD", td)))
        release("GBPCAD", td, pid=222)
        check("the holder drops its lock", not os.path.exists(lock_path("GBPCAD", td)))
        check("the lock of one leg does not stop another leg", acquire("NZDCHF", td, pid=1, alive=lambda p: True) and acquire("EURCAD", td, pid=2, alive=lambda p: True))
        check("the same copy may take its own lock again", acquire("NZDCHF", td, pid=1, alive=lambda p: True))
    # twelve launches that start at the same moment: exactly ONE takes the lock, in every one of twelve rounds (a read followed by a write let several through)
    import threading
    winners = []
    for _round in range(12):
        with tempfile.TemporaryDirectory() as tdr:
            gate_b = threading.Barrier(12)
            got = []

            def starter(k, tdr=tdr, gate_b=gate_b, got=got):
                gate_b.wait()
                got.append(acquire("GBPCAD", tdr, pid=1000 + k, alive=lambda p: True))
            ths = [threading.Thread(target=starter, args=(k,)) for k in range(12)]
            for th in ths:
                th.start()
            for th in ths:
                th.join()
            winners.append(sum(1 for x in got if x))
            with open(lock_path("GBPCAD", tdr), encoding="ascii") as fh:
                owner = int(fh.read())
            winners[-1] = winners[-1] if 1000 <= owner < 1012 else -1
    check("of twelve launches that start at the same moment exactly one takes the lock, in every one of twelve rounds, and the file names it", winners == [1] * 12)
    with tempfile.TemporaryDirectory() as tde:
        open(lock_path("EURCAD", tde), "w", encoding="ascii").close()
        check("an EMPTY lock file (a creator that died between the creation and the write) is taken over after a short wait, even if every pid looked alive",
              acquire("EURCAD", tde, pid=77, alive=lambda p: True) is True and open(lock_path("EURCAD", tde), encoding="ascii").read() == "77")
        open(lock_path("EURCAD", tde), "w", encoding="ascii").write("junk")
        check("a lock holding garbage is taken over", acquire("EURCAD", tde, pid=78, alive=lambda p: True) is True and open(lock_path("EURCAD", tde), encoding="ascii").read() == "78")
        check("a lock of a live holder survives an attempt (the file keeps the holder's pid)",
              acquire("EURCAD", tde, pid=79, alive=lambda p: True) is False and open(lock_path("EURCAD", tde), encoding="ascii").read() == "78")
    with tempfile.TemporaryDirectory() as tdw:
        open(lock_path("GBPNZD", tdw), "w", encoding="ascii").close()
        threading.Timer(0.08, lambda: open(lock_path("GBPNZD", tdw), "w", encoding="ascii").write("4242")).start()
        got_w = acquire("GBPNZD", tdw, pid=5, alive=lambda p: p == 4242)
        check("a lock file that is still EMPTY when read (its creator is between the creation and the write) is waited for, not taken over",
              got_w is False and open(lock_path("GBPNZD", tdw), encoding="ascii").read() == "4242")
    with tempfile.TemporaryDirectory() as tdu:
        lk = lock_path("GBPNZD", tdu)
        open(lk, "w", encoding="ascii").write("4242")
        calls_u = []

        def alive_u(p):
            calls_u.append(p)
            if p == 4242:
                open(lk, "w", encoding="ascii").write("9999")           # another launch took the stale lock while this one was judging it
                return False
            return True
        got_u = acquire("GBPNZD", tdu, pid=5, alive=alive_u)
        check("a stale lock is removed only if it still holds what was judged stale: a lock that another launch took in the meantime survives and is respected",
              got_u is False and open(lk, encoding="ascii").read() == "9999" and calls_u == [4242, 9999])
    with tempfile.TemporaryDirectory() as tdn:
        check("acquire creates the lock directory when it is missing", acquire("GBPNZD", os.path.join(tdn, "new", "sub"), pid=3, alive=lambda p: True) is True)
    # contention is NORMAL (audit of 09.10: real processes over a stale file got PermissionError out of os.open, and eight tries without a pause failed a valid launch)
    real_os_open, real_sleep_ = os.open, time.sleep
    tried, naps = [], []

    def flaky_os_open(path_, flags, *a_, **k_):
        tried.append(1)
        if len(tried) <= 2:
            raise PermissionError(13, "Access is denied")
        return real_os_open(path_, flags, *a_, **k_)
    os.open, time.sleep = flaky_os_open, naps.append
    try:
        with tempfile.TemporaryDirectory() as tdp:
            got_p = acquire("GBPCAD", tdp, pid=3, alive=lambda p: True)
    finally:
        os.open, time.sleep = real_os_open, real_sleep_
    check("acquire: a PermissionError from the creation (another launch removing or creating the file at that moment) is contention: it naps and tries again, and it takes the lock",
          got_p is True and len(tried) == 3 and len(naps) == 2 and all(LOCK_NAP <= n <= 2 * LOCK_NAP for n in naps) and len(set(naps)) == 2)
    reads, g_ = [], globals()

    def flaky_read(path_, *a_, **k_):
        reads.append(1)
        if len(reads) <= 3:
            raise PermissionError(13, "Access is denied")
        return open_builtin(path_, *a_, **k_)
    import builtins
    open_builtin = builtins.open
    with tempfile.TemporaryDirectory() as tdr2:
        open(lock_path("GBPCAD", tdr2), "w", encoding="ascii").write("4242")
        naps2 = []
        real_sleep_ = time.sleep
        g_["open"], time.sleep = flaky_read, naps2.append
        try:
            got_r = acquire("GBPCAD", tdr2, pid=3, alive=lambda p: p == 4242)
        finally:
            del g_["open"]
            time.sleep = real_sleep_
    check("acquire: a lock file that cannot be read for a moment (a reader holds it) does not fail a valid launch: it naps and looks again, then respects the live holder",
          got_r is False and len(reads) >= 4 and len(naps2) >= 3 and len(set(naps2)) == len(naps2))
    with tempfile.TemporaryDirectory() as tdg:
        open(lock_path("GBPCAD", tdg), "wb").write(bytes([255, 254, 0]) + b"junk")
        check("acquire: bytes that are no pid at all (not even ASCII) are garbage: the lock is taken over, no crash", acquire("GBPCAD", tdg, pid=6, alive=lambda p: True) is True)

    # main(): the wiring of the leg run, with fakes for the lock, the driver and the health check (no lock file, no network)
    import contextlib
    import io
    g = globals()
    keep = {k: g[k] for k in ("acquire", "release", "drive", "wait_healthy", "wait_for_leg")}
    seen = {}
    quiet = io.StringIO()
    try:
        _noise = contextlib.ExitStack()
        _noise.enter_context(contextlib.redirect_stdout(quiet))
        _noise.enter_context(contextlib.redirect_stderr(quiet))
        g["acquire"] = lambda s: True
        g["release"] = lambda s: seen.setdefault("released", s)
        g["drive"] = lambda sym, run_fn, missing_fn, **kw: seen.update(sym=sym, run_fn=run_fn, missing_fn=missing_fn, **kw) or 0
        g["wait_healthy"] = lambda s, p, **kw: ("gate", s, p)
        rc_main = main(["nzdusd"])
        wired = dict(seen)
        gate_answer = wired["gate"]("NZDUSD") if callable(wired.get("gate")) else None      # while the fake wait_healthy is still in place
        seen.clear()
        g["acquire"] = lambda s: False
        rc_locked = main(["NZDUSD"])
        locked_seen = dict(seen)
        g["acquire"] = lambda s: True
        queued = []
        g["wait_for_leg"] = lambda after, missing_fn, alive_fn, **kw: (queued.append((after, missing_fn, alive_fn, kw.get("registered_fn"))), True)[1]
        seen.clear()
        rc_after = main(["usdcad", "--after", "nzdusd"])
        after_seen = dict(seen)
        g["wait_for_leg"] = lambda after, missing_fn, alive_fn, **kw: False
        seen.clear()
        rc_after_false = main(["usdcad", "--after", "nzdusd"])
        after_false_seen = dict(seen)
        try:
            main(["usdcad", "--after", "usdcad"])
            after_self_refused = False
        except SystemExit:
            after_self_refused = True
        try:
            main(["EURUSD"])
            refused_symbol = False
        except SystemExit:
            refused_symbol = True
    finally:
        _noise.close()
        g.update(keep)
    check("main: the symbol is upper-cased, the driver gets the real fetch and the cache query, the lock is released after",
          rc_main == 0 and wired.get("sym") == "NZDUSD" and wired.get("run_fn") is fetch.run and wired.get("missing_fn") is missing_months and wired.get("released") == "NZDUSD")
    check("main: the fetch module is given the retry count and the backoff of this driver", (fetch.RETRIES, fetch.BACKOFF) == (RETRIES, BACKOFF))
    check("main: the driver is gated by wait_healthy with probe_feed", callable(wired.get("gate")) and gate_answer == ("gate", "NZDUSD", probe_feed))
    check("main: a leg whose lock is held by a live copy exits 3 and does not start the driver", rc_locked == 3 and "sym" not in locked_seen)
    check("main: a symbol that is not one of the six legs is refused", refused_symbol)
    check("main --after: the predecessor is upper-cased and judged by the cache query and the lock holder; the driver starts for the queued leg",
          rc_after == 0 and queued == [("NZDUSD", missing_months, holder_alive, marker_registered)] and after_seen.get("sym") == "USDCAD")
    check("main --after: a predecessor that did not finish in time ends the launch with exit 2 and starts no download", rc_after_false == 2 and "sym" not in after_false_seen)
    check("main --after: a leg cannot wait for itself", after_self_refused)

    # the environment is set over the caller's value
    saved_env = os.environ.get("NEVOD_TICK_CACHE_DIR")
    os.environ["NEVOD_TICK_CACHE_DIR"] = "C:/somewhere/tick_cache"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc_status = main(["--status"])
    check("--status sets the cache directory over the caller's value and prints one line per leg",
          rc_status == 0 and os.environ["NEVOD_TICK_CACHE_DIR"] == CACHE and len(buf.getvalue().strip().splitlines()) == 6)
    if saved_env is None:
        os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
    else:
        os.environ["NEVOD_TICK_CACHE_DIR"] = saved_env
    print("%d failed" % len(fails))
    for name in fails:
        print("  - " + name)                       # the project's convention: scripts/mutation_check.py reads the failed checks from these lines
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
