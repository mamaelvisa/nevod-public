# -*- coding: utf-8 -*-
"""T-586: NULL WORLDS FOR THE CHAMPIONS - the static set of a leg run on tapes that keep its quotes and take away what a grid could have been fitted to: the order of the weeks, the direction of time, the sign of the trend.

WHY. T-583 (11.10.2026, map of the unexplored, item 2): the champions never ran on a CURRENCY tape without predictability (gold had one window, August; T-032 was postponed on 04.09 with "exactly the campaign is left"). Two questions:
what does the static set earn where the weekly order is random, and was the order of the weeks 2022-26 kind to the floor (the real floor lies below every old window for 9 legs of 9, T-576)?
The first generator of the permutation arm (scripts/block_bootstrap.py) copies prices VERBATIM, so every joint of two blocks is a price jump. Measured 11.10 on the H1 bars of the 7 legs (about 220 weeks each, random week order):
the median joint is 218-1046 pips (p90 515-2447) against a real weekend gap of 7-18 pips (p99 39-113) and champion steps of 4-50 pips, and a 4.1-year path has ~215 joints: its floors would measure the joints, not the order.
Here every joint is REPAIRED (see WEEK PERMUTATION) and the weeks keep their weekday and their clock.

WHAT. One WORLD = (leg, kind, seed) = one tape written into an ISOLATED cache dir under SCRATCH (never C:, never the main cache), one engine run of the champion's STATIC set through the route of scripts/t485_reserve.run_history(static=True)
(run_fixed_pass(force_static=True, config_patch={use_adx_gate: False}, save=False, deposit 1e7, swap+commission on, delay 0/0, leverage 1:500), the REAL leg name inside the isolated cache), the hourly curves cut into the T-582 document and scored
by t531_rolling_floor.numbers (income = closed + the floating at the end, the piggy-bank floor, trades, yearly ratio). The tape is deleted in a `finally`; the record (logs/t586_null/<LEG>_<KIND>.json.gz) keeps the numbers and every input.

THE WRITER (the engine reader, 11.10 evening). Every synthetic tape writes prices as ints / 10**digits - the nearest double of the decimal (digits 5, 3 for JPY) - NEVER ints * point. The engine compares ticks with non-strict inequalities and ~60% of the add-trigger
crossings are EXACT ties; ints * point is biased above the decimal for 37-55% of the integers of an EURCAD-scale price and makes mirrored SELL take-profits lose about half of their exact-touch hits (BUY keeps 100%) - a buy/sell artefact inside the experiment.
The real tapes carry +-1 ulp noise (45% equal k*point, 75-88% equal the decimal parse), so a rewrite changes the decisions of ties (T-448: income -0.31% and floor -1.99% on EURCAD, -66% on AUDCHF for a plain re-roll). Hence the like-for-like
reference of every synthetic world is r0 (the same writer, the true calendar), NOT the raw real run; the raw real run is the tie-noise control only (r0 against real: income, floor, trades, on two legs). tape_transforms.generate_* write ints * point and are
NOT used for writing: this file does the integer arithmetic in streaming loops over the staged days and reuses only pure helpers (WeekdayTimeline, M1Aggregator, GapCollector, h1_from_m1, StagedDays, the tick schema and batch writer).
--probe is the engine-level proof of the tie bias (2-tick tapes at 1500 levels, BUY and SELL, per writer).

THE ROUTE (decisions of the coordinator, 11.10 evening, replacing the wording of docs/tasks.yaml T-586 where they differ):
  * source = the Robo tape of the leg, window 2022-06-01..2026-07-15, source ticks filtered t < date_to; GRACE 0 for every world including the baseline (all worlds end at the window end; open cycles are marked to market there); deposit 1e7;
  * every synthetic world is built from a NORMALIZED source: bid/ask = rint(x*10**digits) / 10**digits, done once at staging (--no-normalize keeps the raw doubles: then r0 and c0 are plain copies of the source, the identity control of the plumbing);
  * the conversion pair (profit currency to USD) is read from the SAME cache dir, once at date_from (the contract size) and at every swap rollover: USD-profit legs (NZDUSD) need none, legs whose pair is the leg itself (USDCAD, USDJPY) use their
    own tape, the others (EURCAD, GBPCAD via USDCAD; GBPCHF, NZDCHF via USDCHF) get a pair tape by --conv: flat (default; a constant two-tick tape at the REAL start-of-window quote: the engine takes the first price before the first tick and
    the last price after the last one, silently), mirror (the pair transformed by the same recipe and seed), same (the real pair tape hard-linked, true-calendar kinds only);
  * cache hygiene: one tape per symbol per cache dir (the engine looks at every same-symbol entry), a FRESH directory per world (stale .npy/.sha256 sidecars are not validated), no density_registry.json copied, save=False (the default would append
    the synthetic result to the real champion card), dates cut to 10 characters, the entry's end date >= date_to, quality sidecars written here with gaps [] (a relocated holiday closure or a two-tick pair would show a non-holiday hole > 48 h that the
    engine refuses even for verified entries; the measured gaps are kept under measured_gaps), H1 bars named from 20 days before the window.

KINDS (everything is reproducible from (leg, kind, seed)):
  real  the raw tape of the main cache, no copy, same route: the tie-noise control only (what does the rewrite of the doubles cost the engine?)
  r0    the normalized source, TRUE calendar, written by this writer: the baseline of everything except rev
  c0    normalized, re-dated forward through WeekdayTimeline (gaps capped at 1800 s, a fictitious weekday calendar): the price path is r0's, only the calendar differs. THE control of rev, which goes through the same layer
  rev   time reversal: the same layer on the reversed tick order, the (bid, ask) pairs kept. Compare rev with c0 ONLY
  inv   integer price mirror around the first mid (bid' = S - ask, ask' = S - bid, S = bid0 + ask0 in points), true calendar. Compare with r0
  c1    identity week order WITH seam repair, true calendar: r0 with the real weekend gaps removed (timestamps are r0's) - the paired baseline of the permutations (off the default lists)
  wgNN  the same permutation as wpNN (the order depends on the seed NN and the number of weeks only) in which every block keeps the gap it had to its own SOURCE predecessor: the block is shifted by (the last written bid) - (the last
        bid of the source block before it), so its first bid sits at the last written bid plus the real gap and the opening spread widening stays paired with the recovery that follows it; the sum of all gaps travels with the weeks, so the
        net price change equals the source's (up to the gap of the week that stands first). With the identity order wg IS r0. Compare with r0.
  dsNN  the DAY SHUFFLE (T-593): the days inside every FULL week are permuted among the week's trading days (the content of Monday may land on Wednesday: the weekday, the triple-swap day and the clock of the week change, the weekend
        structure does not), each day carries the gap it had to the previous tick of the source (carry mode), seed NN; the order depends on the seed and the shape of the weeks (the non-empty days of the symbol) only. The Monday weekend gap and the widened opening spread travel with the day they belong to, so they can land in the middle of the week. Compare with r0.
  r0_ns c0_ns rev_ns inv_ns  the tapes of r0 / c0 / rev / inv run with the swap SWITCHED OFF in the engine (enable_swap=False): they split the drift from the carry; compare swap-off kinds with each other, r0_ns against r0 is the swap book.
  --set freshK  an UNSELECTED set (T-593 (4)): the K-th non-champion candidate of the T-528 stage 0b fresh draw of each leg (logs/t509/fresh_<LEG>.json: 16 geometry fields drawn uniformly, seed 1004, no gate, no pick by performance)
        laid over the champion's card; every kind runs as before, the records live in logs/t586_null/set_freshK and carry the key 'set' in their identity (the champion's identities do not change). The question it asks: is the real
        order's advantage over the permuted orders a property of the market's weeks (any set shows it) or of fitting (only the set chosen on this window shows it)?
  inv2  double inversion, TAPE-LEVEL check only: time/bid/ask equal to the normalized source (np.array_equal)
  rev2  double reversal, TAPE-LEVEL check only: bid/ask pairs equal, the timestamps are re-dated twice and are NOT the source's (expected, documented): a reversal has NO engine-level identity "to the cent" (the calendar differs by
        construction); the engine-level identity control of the plumbing is --plumbing (real against r0 with the raw doubles untouched), and c0 measures what the weekday layer itself costs
  wpNN  WEEK PERMUTATION in the TRUE calendar. The staged calendar days are cut into FULL Monday-aligned week blocks (server clock as stored); the first partial block (before the first Monday) and the last partial block (after the last full week)
        stay FIXED in place. The full weeks are permuted WITHOUT replacement by np.random.default_rng([seed, n_weeks]) - the order depends on the seed and the number of weeks only, never on the symbol, so every leg gets the same weeks in the same
        order and a portfolio can be read. Slot s receives source week w: its timestamps move by exactly (s - w) * 7 days (weekday and clock of every tick untouched; no cap, no weekend jump, no WeekdayTimeline). SEAM REPAIR in integer points:
        the first bid of every moved week equals the last bid of the written tape before it (the last partial block follows too, in prices only); one cumulative integer shift; bid and ask move together, so spread and grid stay exact; a price
        that would reach <= 0 raises. The judged window is the real window. The permutation and the shifts are recorded. The default seed of wpNN is NN. Compare with r0 (and with c1).

KNOWN LIMITS AND OPEN POINTS (named, not hidden):
  * the mirror is not the same economy even with an exact writer (swap rates differ by side, EURCAD buy -6.2 / sell -4.5; the volatility gate reads the bid only; ROUND_HALF_UP is asymmetric at exact half-point take-profit levels):
    expect equivalence of DISTRIBUTIONS, not of paths;
  * rev and c0 live on a fictitious weekday calendar (swap nights, the daily closed windows [00:00,00:05)/[23:55,24:00) and the clock drift ~20-25 min a week with it); the artefact is unavoidable for a reversal and c0 measures it;
  * a world whose start conversion rate differs from the real one (rev, wp on the legs that convert through their own tape) pays in a different dollar: the record keeps the start rates and the report restates income and floor at the real start rate
    (columns marked *); the yearly ratio and the trades are scale-free;
  * the bid-to-bid seam repair of c1 and wpNN removes the REAL weekend bid gap: the first tick after a weekend has a spread 3-7 times the last tick before it (USDJPY 2.7 -> 11.8 pips, EURCAD 3.3 -> 21.7, USDCAD 2.2 -> 11.7,
    NZDUSD 3.6 -> 13.6), so the real bid falls at the open by more than the mid (mean -11.5, -14.6, -2.1, -10.1 pips against -6.9, -5.4, +2.6, -5.1) and every repaired seam adds a spurious step: the wp and c1 tapes end
    +1473, +2740, +1055, +1486 pips above r0 (the independent reader of 12.10, R1; NZDUSD changes the sign of its net move, -700 -> +786 pips). wp is therefore read against c1 (same net change), never against r0 alone;
    wgNN (T-593) keeps the drift by construction: the weekend gap travels with its week. Only carry mode starts the written tape at the source's first price: wp and c1 keep the own level of the block laid first when the window starts on a Monday
    (the pilot window starts on a Wednesday, where a first partial block exists and stands first).

USAGE
  python -X utf8 scripts/t586_null_worlds.py --plan [--legs NZDUSD,USDCAD]        # sizes, disk, ETA per leg and kind from file metadata only
  python -X utf8 scripts/t586_null_worlds.py --probe [--probe-levels 1500]        # engine-level tie probe: 2-tick tapes, BUY/SELL, product writer vs decimal writer (starts the engine on tiny tapes)
  python -X utf8 scripts/t586_null_worlds.py --plumbing [--legs NZDUSD]            # the ENGINE-LEVEL identity control, one year: `real` against `r0 --no-normalize` must agree to the cent (kill above 0.1%); run it before --mini
  python -X utf8 scripts/t586_null_worlds.py --mini                                 # NZDUSD, one year, kinds real r0 c0 rev inv wp01 wp02, one process at a time, judged
  python -X utf8 scripts/t586_null_worlds.py --pilot [--legs NZDUSD,USDCAD,USDJPY,EURCAD] [--perms 10] [--workers 2] [--real-legs NZDUSD,USDJPY]
  python -X utf8 scripts/t586_null_worlds.py --one LEG KIND [--seed N] [--window A B] [--conv flat|mirror|same] [--no-normalize]   # ONE world in this process (what the pool launches)
  python -X utf8 scripts/t586_null_worlds.py --identity LEG                         # tape-level checks (normalization, inv2, rev2), no engine
  python -X utf8 scripts/t586_null_worlds.py --report [--legs ...] [--mini] [--write]
  python -X utf8 scripts/t586_null_worlds.py --cleanup [--dry-run]                  # stage dirs and leftover world dirs under SCRATCH
  python -X utf8 scripts/t586_null_worlds.py --self-test
"""
# table:ok - the rows compare each world with its controls window by window (a paired count) and carry the numerator (income), the denominator (floor) and the trades in separate columns; scripts/verdict_table.py takes card metrics (equity drawdown), not the piggy-bank documents of t485/t531, so its API does not fit
from __future__ import annotations

import argparse
import calendar
import ctypes
import datetime as dt
import gc
import gzip
import hashlib
import io
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

VERSION = 2
SCRATCH = r"<DATA>\t586_scratch"                                   # never C: (the system disk is full enough already)
MAIN_CACHE = os.path.join(ROOT, "tick_cache")                        # a junction to <DATA>\tick_cache: the REAL tapes, read only
RECORDS = os.path.join(ROOT, "logs", "t586_null")
REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T586_null_worlds.txt")
REPORT_MINI_TXT = os.path.join(ROOT, "docs", "reports", "T586_null_worlds_mini.txt")

WINDOW = ("2022-06-01", "2026-07-15")                                # window_to as in the champions' cards; ticks t < date_to
MINI_WINDOW = ("2025-07-01", "2026-07-01")
LEGS = ("EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
PILOT_LEGS = ("NZDUSD", "USDCAD", "USDJPY", "EURCAD")
PILOT_REAL_LEGS = ("NZDUSD", "USDJPY")                               # the raw run is the tie-noise control only: two legs are enough (a 5-digit and a 3-digit one)
MINI_LEG = "NZDUSD"
MINI_KINDS = ("real", "r0", "c0", "rev", "inv", "wp01", "wp02")
BASE_KINDS = ("real", "r0", "c0", "rev", "inv")
FIXED_KINDS = ("real", "r0", "c0", "c1", "rev", "inv", "inv2", "rev2")
#: T-593 (2): the same tapes as r0 / c0 / rev / inv with the swap switched OFF in the engine (enable_swap=False); they split the drift from the carry
SWAP_OFF_KINDS = ("r0_ns", "c0_ns", "rev_ns", "inv_ns")
CONV_MODES = ("flat", "mirror", "same")

GRACE_DAYS = 0
DEPOSIT = 1.0e7                                                      # t485_reserve.HIST_DEPOSIT: no stop-out anywhere, the curve runs whole
PATCH = {"use_adx_gate": False}                                      # the static twin (t485_reserve.run_history, static=True)
ANCHOR = "2020-01-06"                                                # a Monday in the past (tape_transforms.DEFAULT_ANCHOR) for the re-dated kinds
MAX_GAP_SEC = 1800.0                                                 # the cap of tape_transforms/block_bootstrap
H1_LEAD_DAYS = 20                                                    # the H1 file is NAMED from 20 days before the window: the engine asks for 400 bars (16.7 days) of lookback

RAM_MIN_GB = 26.0                                                    # a world is admitted only with this much free RAM ...
DISK_MIN_GB = 12.0                                                   # ... and this much free scratch space
TIMEOUT_MIN = 90.0
WORKERS = 2
START_GAP_S = 20.0                                                   # between two launches: the first process has not taken its memory yet

NS_SEC = 1_000_000_000
NS_DAY = 86_400 * NS_SEC
NS_WEEK = 7 * NS_DAY
MS_NS = 1_000_000

#: size and speed constants of --plan. [measured] = taken from documents of this repository, [inferred] = my estimate
PARQUET_BYTES_PER_TICK = 9.3                                         # [measured] 8.8-10.2 B/tick on the real tapes
SIDECAR_BYTES_PER_TICK = 24.0                                        # [measured] times + bid + ask npy sidecars, built at the first load
STAGE_BYTES_PER_TICK = 24.0                                          # np.savez without compression: 8 + 8 + 8
RATE_STAGE = 1.0e6                                                   # [inferred] ticks/s: read + normalize + npz
RATE_BUILD = 1.66e6                                                  # [measured for block_bootstrap's writer, median of 30 paths of T4; this writer is the same loop: inferred] ticks/s of a written tape with bars
RATE_LOAD = 1.0e6                                                    # [inferred] first load of a fresh parquet: pandas + 3 sidecars
RATE_ENGINE = 0.40e6                                                 # [measured] T-582 static documents: sum(ticks)/sum(seconds) over 36 cells (per cell 0.13-0.565)
ENGINE_SPREAD = (0.6, 2.2)                                           # [measured] engine seconds per cell 135-545 around a median of 231

PROBE_SPREAD_PTS = 12                                                # the spread of the probe tapes, in points
PROBE_TP_PIPS = 20                                                   # take_proffit of the probe's engine settings (the settings of tape_transforms.engine_smoke)


# ------------------------------------------------------------------------------------------------ lazy modules

_LAZY: dict = {}


def _mod(name: str):
    if name not in _LAZY:
        if name == "TT":
            from scripts import tape_transforms as m
        elif name == "BB":
            from scripts import block_bootstrap as m
        elif name == "TC":
            from python_bridge import tick_cache as m
        else:
            raise KeyError(name)
        _LAZY[name] = m
    return _LAZY[name]


def _tt():
    return _mod("TT")


def _bb():
    return _mod("BB")


def _tc():
    return _mod("TC")


# ------------------------------------------------------------------------------------------------ small helpers

def parse_day(s) -> dt.datetime:
    """'YYYY-MM-DD' (or a longer ISO string) -> the midnight datetime of that day."""
    return dt.datetime.strptime(str(s)[:10], "%Y-%m-%d")


def day_str(d: dt.datetime) -> str:
    return d.strftime("%Y-%m-%d")


def utc_ns(d: dt.datetime) -> int:
    """Epoch nanoseconds of a naive datetime read as UTC (the tapes carry server time labelled as UTC)."""
    return int(calendar.timegm(d.timetuple())) * NS_SEC


def ns_to_dt(ns: int) -> dt.datetime:
    return dt.datetime(1970, 1, 1) + dt.timedelta(microseconds=int(ns) // 1000)


def laid_window(first_ns: int, last_ns: int, anchor: dt.datetime):
    """(date_from, date_to) of a re-dated tape: the anchor day to the day AFTER the last tick (the rule of tape_transforms.generate_reversed)."""
    last_day = ns_to_dt(int(last_ns) - int(last_ns) % NS_DAY)
    return anchor, last_day + dt.timedelta(days=1)


def _jsonable(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (dt.datetime, dt.date)):
        return o.isoformat()
    if isinstance(o, (set, tuple)):
        return list(o)
    raise TypeError("not JSON serializable: %r" % (type(o),))


def write_json_gz(path: str, obj) -> None:
    """A gzip JSON written whole: tmp next to it + os.replace (a reader never sees half a file)."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(obj, f, default=_jsonable)
    os.replace(tmp, path)


def read_json_gz(path: str):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, default=_jsonable, indent=1)
    os.replace(tmp, path)


def remove_tree(path: str, retries: int = 5, pause: float = 1.0, sleep=time.sleep) -> bool:
    """rmtree that survives a Windows handle still held by a just-finished mmap: collect garbage, wait, retry. True when the path is gone."""
    for _ in range(retries):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return True
        gc.collect()
        sleep(pause)
    return not os.path.exists(path)


def tree_bytes(path: str) -> int:
    total = 0
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return total


def file_sha256(path: str, chunk: int = 8 << 20):
    """(hex digest, how) of the file bytes. Reuses the project's `<file>.sha256` stamp ('size:mtime_ns' newline digest) when it still matches the file, else hashes (1.2 GB: ~10 s)."""
    st = os.stat(path)
    stamp = "%d:%d" % (st.st_size, st.st_mtime_ns)
    try:
        with io.open(path + ".sha256", encoding="ascii") as f:
            got, dig = f.read().split("\n", 1)
        if got == stamp and dig.strip():
            return dig.strip(), "sidecar"
    except (OSError, ValueError):
        pass
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest(), "computed"


# ------------------------------------------------------------------------------------------------ resources

def free_ram_gb() -> float:
    """Available RAM in GiB: psutil when importable, else GlobalMemoryStatusEx (Windows) or /proc/meminfo (Linux)."""
    try:
        import psutil
        return psutil.virtual_memory().available / 2 ** 30
    except Exception:                                                # noqa: BLE001 - any failure falls through to the OS call
        pass
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        return st.ullAvailPhys / 2 ** 30
    with io.open("/proc/meminfo", encoding="ascii") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 2 ** 20
    return 0.0


def free_disk_gb(path: str) -> float:
    """Free GiB of the volume that holds `path` (the nearest existing parent when the path itself is not there yet)."""
    p = os.path.abspath(path)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return shutil.disk_usage(p).free / 2 ** 30


def admit(running: int, workers: int, ram_gb: float, disk_gb: float, ram_min: float = RAM_MIN_GB, disk_min: float = DISK_MIN_GB) -> bool:
    """May ANOTHER world start? A free slot, at least ram_min GiB of free RAM and at least disk_min GiB of free scratch space."""
    return running < workers and ram_gb >= ram_min and disk_gb >= disk_min


def scratch_guard(path: str) -> str:
    """The scratch root must not sit on the system drive (the C: disk is 89% full and holds the repository)."""
    drive = os.path.splitdrive(os.path.abspath(path))[0].upper()
    system = os.path.splitdrive(os.environ.get("SystemDrive", "C:") + os.sep)[0].upper() or "C:"
    if os.name == "nt" and drive == system:
        raise SystemExit("REFUSED: scratch %s is on the system drive %s - use another volume (SCRATCH is %s)" % (path, system, SCRATCH))
    return path


def isolated_cache_guard(cache_dir, main_cache: str = MAIN_CACHE) -> None:
    """A synthetic tape must never be written into (or read as) the real tick cache: it would be mistaken for history."""
    if cache_dir is None:
        raise SystemExit("REFUSED: a synthetic world needs its own cache_dir")
    a = os.path.realpath(os.path.abspath(cache_dir))
    b = os.path.realpath(os.path.abspath(main_cache))
    if a == b or a.startswith(b + os.sep):
        raise SystemExit("REFUSED: cache_dir %s is the main tick cache %s (or inside it)" % (cache_dir, main_cache))


# ------------------------------------------------------------------------------------------------ kinds, seeds, conversion

_WP = re.compile(r"^wp(\d{1,3})$")
_WG = re.compile(r"^wg(\d{1,3})$")
_DS = re.compile(r"^ds(\d{1,3})$")


def parse_kind(kind: str):
    """'wp07' -> ('wp', 7); 'rev' -> ('rev', None). ValueError for an unknown kind."""
    if kind in FIXED_KINDS:
        return kind, None
    m = _WP.match(str(kind))
    if m:
        return "wp", int(m.group(1))
    m = _WG.match(str(kind))
    if m:
        return "wg", int(m.group(1))
    m = _DS.match(str(kind))
    if m:
        return "ds", int(m.group(1))
    if kind in SWAP_OFF_KINDS:
        return kind[:-len("_ns")], None                                 # the tape of the base kind; the swap switch is swap_on(kind)
    raise ValueError("unknown kind %r (real r0 c0 c1 rev inv inv2 rev2 wpNN wgNN dsNN r0_ns c0_ns rev_ns inv_ns)" % (kind,))


def swap_on(kind: str) -> bool:
    """False for the swap-off kinds (T-593 (2)), True for everything else."""
    return str(kind) not in SWAP_OFF_KINDS


_SET = re.compile(r"^fresh(\d{1,2})$")


def set_records(records: str, set_tag: str) -> str:
    """The records root of an unselected set (T-593 (4)): records/set_<tag>; the champion's records stay where they are."""
    return os.path.join(records, "set_%s" % set_tag) if set_tag else records


def set_patch_of(leg: str, set_tag: str) -> dict:
    """T-593 (4): the UNSELECTED set 'freshK' of a leg = the K-th non-champion candidate of the T-528 stage 0b fresh draw (logs/t509/fresh_<LEG>.json: 60 configs drawn uniformly over 16 geometry fields, seed 1004, no gate,
    no pick by performance on any window). Returns {'name', 'patch'}; the patch is laid over the champion's card (the engine run also carries PATCH), exactly as t485_reserve.run_history does for a candidate."""
    m = _SET.match(str(set_tag))
    if not m or int(m.group(1)) < 1:
        raise ValueError("unknown set %r (freshK with K >= 1: the K-th non-champion candidate of the fresh draw of the leg)" % (set_tag,))
    import t509_rank_transfer as T9
    cands = T9.load_cands(leg, "fresh")
    names = [x for x in cands["chosen"] if x != "champion"]
    k = int(m.group(1))
    if k > len(names):
        raise ValueError("the fresh draw of %s has %d candidates, the set %s asks for the %d-th" % (leg, len(names), set_tag, k))
    return {"name": names[k - 1], "patch": dict(cands["patch"][names[k - 1]])}


def wp_name(i: int) -> str:
    return "wp%02d" % int(i)


def wg_name(i: int) -> str:
    return "wg%02d" % int(i)


def ds_name(i: int) -> str:
    return "ds%02d" % int(i)


def default_seed(kind: str) -> int:
    """The seed of wpNN and wgNN is NN (so wgNN walks the same order of weeks as wpNN); every other kind ignores the seed (0)."""
    base, idx = parse_kind(kind)
    return int(idx) if base in ("wp", "wg", "ds") else 0


def leg_facts(leg: str, main_cache: str = MAIN_CACHE) -> dict:
    """Point, digits, pip and the conversion rule of a leg from its spec.json and basket_builder's rule (the engine is not touched)."""
    with io.open(os.path.join(main_cache, leg, "spec.json"), encoding="utf-8") as f:
        spec = json.load(f)
    point = float(spec["point"])
    digits = int(spec["digits"])
    pip = point * (10.0 if digits in (3, 5) else 1.0)
    ccy = str(spec["currency_profit"])
    from python_bridge.basket_builder import conversion_rule_for_currency
    rule = conversion_rule_for_currency(ccy)
    conv = rule[0] if rule else None
    return {"leg": leg, "point": point, "pip": pip, "digits": digits, "profit_ccy": ccy, "conv_symbol": conv, "conv_inverse": bool(rule[1]) if rule else False,
            "self_conv": conv == leg, "needs_pair": bool(conv) and conv != leg}


def default_conv_mode(facts: dict) -> str:
    """none (profit currency is USD), self (the leg's own tape is its pair: USDCAD, USDJPY), flat (a separate pair is needed)."""
    if not facts.get("conv_symbol"):
        return "none"
    return "self" if facts.get("self_conv") else "flat"


def resolve_conv_mode(facts: dict, requested) -> str:
    base = default_conv_mode(facts)
    if not facts.get("needs_pair") or requested in (None, "", "default"):
        return base
    if requested not in CONV_MODES:
        raise ValueError("unknown --conv %r (flat mirror same)" % (requested,))
    return requested


def record_conv_tag(facts: dict, requested):
    """The conversion mode that goes into a record's file name (a suffix): only a NON-default request for a leg that needs a pair; None otherwise (the default records keep the plain name)."""
    mode = resolve_conv_mode(facts, requested)
    return requested if (facts.get("needs_pair") and requested not in (None, "", "default") and mode != default_conv_mode(facts)) else None


def scale_from_rates(real_mid: float, world_mid: float, inverse: bool) -> float:
    """The factor that restates a world's dollars at the REAL start-of-window conversion rate. The pip value in USD is proportional to 1/rate for a pair quoted USDxxx (inverse) and to rate for xxxUSD.
    World money = N pips x value(world); in real-rate dollars it is N x value(real) = world money x scale."""
    if not real_mid or not world_mid:
        return 1.0
    return float(world_mid) / float(real_mid) if inverse else float(real_mid) / float(world_mid)


# ------------------------------------------------------------------------------------------------ prices: the decimal writer

def price_scale(digits: int) -> float:
    return float(10 ** int(digits))


def old_point(digits: int) -> float:
    """The `point` the int*point writers of tape_transforms/block_bootstrap used: pip / 10 with pip the literal 1e-(digits-1). Kept to count what the decimal writer changes and for the probe."""
    return float("1e-%d" % (int(digits) - 1)) / 10.0


def to_ints(prices, digits: int):
    """Prices -> integer points (int64) = rint(price * 10**digits); refuses a price more than 0.25 point off the grid."""
    x = np.asarray(prices, dtype=np.float64) * price_scale(digits)
    ints = np.rint(x)
    if len(x):
        dev = float(np.max(np.abs(x - ints)))
        if dev > 0.25:
            raise SystemExit("REFUSED: prices are not on the 10**-%d grid (max deviation %.3f point)" % (int(digits), dev))
    return ints.astype(np.int64)


def from_ints(ints, digits: int):
    """Integer points -> the NEAREST DOUBLE of the decimal k / 10**digits (a true division, never k * point)."""
    return np.asarray(ints, dtype=np.int64).astype(np.float64) / price_scale(digits)


def normalize_prices(arr, digits: int):
    """rint(x*10**digits) / 10**digits: idempotent, and exactly what the writers produce."""
    return from_ints(to_ints(arr, digits), digits)


# ------------------------------------------------------------------------------------------------ calendar blocks and the layers

def week_layout(n_days: int, weekday0: int) -> dict:
    """The staged calendar days cut into FULL Monday-aligned weeks plus the two fixed edge blocks: {'first': (0, m0) or None, 'weeks': [(s, e)], 'last': (s, n_days) or None}.
    weekday0 is the weekday (Mon=0) of day 0. A window of 28 days that starts on a Wednesday is Wed-Sun, three full weeks, Mon-Tue."""
    m0 = min((7 - int(weekday0)) % 7, int(n_days))
    first = (0, m0) if m0 > 0 else None
    weeks, s = [], m0
    while s + 7 <= n_days:
        weeks.append((s, s + 7))
        s += 7
    last = (s, int(n_days)) if s < n_days else None
    return {"first": first, "weeks": weeks, "last": last}


def block_order(n_weeks: int, seed: int) -> list:
    """slot -> source week: a permutation of range(n_weeks) WITHOUT replacement. Depends on the seed and the number of weeks only - never on the symbol."""
    rng = np.random.default_rng([int(seed), int(n_weeks)])
    return [int(i) for i in rng.permutation(int(n_weeks))]


def order_digest(order) -> str:
    return hashlib.sha1(",".join(str(int(i)) for i in order).encode("ascii")).hexdigest()[:12]


def load_block(days, s: int, e: int):
    """The concatenated ticks of the days [s, e) of a StagedDays reader."""
    ts, bs, as_ = [], [], []
    for d in range(s, e):
        t, b, a = days(d)
        if len(t):
            ts.append(t)
            bs.append(b)
            as_.append(a)
    if not ts:
        return np.empty(0, np.int64), np.empty(0, np.float64), np.empty(0, np.float64)
    return np.concatenate(ts), np.concatenate(bs), np.concatenate(as_)


def new_week_stats() -> dict:
    return {"block_ticks": [], "blocks_empty": 0, "joints": 0, "joint_mismatch_max": 0, "max_abs_gap": 0, "max_abs_shift": 0, "min_price_points": None, "price_shifts": [], "week_shift_days": [], "gaps": []}


def day_order(groups: list, seed: int) -> list:
    """slot -> source block for the day shuffle (T-593 (3)): inside every group (the trading days of one full week, as block indices in time order) the blocks are permuted WITHOUT replacement by
    np.random.default_rng([seed, group index, number of groups]); the order depends on the seed and on the shape of the weeks (the groups come from the symbol's own non-empty days, so two symbols with another calendar of trading days get another order; the four pilot legs share it) only."""
    order = [0] * sum(len(g) for g in groups)
    for gi, g in enumerate(groups):
        perm = np.random.default_rng([int(seed), int(gi), len(groups)]).permutation(len(g))
        for k, p in enumerate(perm):
            order[g[k]] = g[int(p)]
    return [int(x) for x in order]


def move_weeks(load, layout: dict, order: list, digits: int, stats: dict, carry_gaps: bool = False):
    """The layer of wpNN, wgNN and c1, in the TRUE calendar. Yields (times_ns, bid, ask) in the laid (time) order: the first partial block in place, then slot 0, 1, ... each holding source week order[slot] with its
    timestamps moved by exactly the distance of the two block start days (7 * (slot - week) days for the Monday-aligned weeks), then the last partial block in place. Nothing else touches a timestamp: weekday and clock of every tick stay. SEAM REPAIR in integer points (bid and ask move together,
    so the spread and the grid stay exact; the shift is computed against the WRITTEN tail, so it is cumulative):
      * carry_gaps=False (wpNN, c1): the block is shifted so that its first bid equals the last bid of the written tape before it - the REAL weekend bid gap of the block is dropped, and with it the opening spread widening
        (see the limit in the header: the tape ends at another price than r0);
      * carry_gaps=True (wgNN): the block keeps the gap it had to its own SOURCE predecessor: shift = (last written bid) - (last bid of the source tape before the block), so the first bid of the block sits at the last written bid plus the gap
        it really had (the previous TICK of the source: an empty block's gap is carried by its successor); the gaps travel with the weeks and the net price change equals the source's EXACTLY when a first partial block exists (the window does not
        start on a Monday), otherwise it differs by the gap of the block laid first; a block with no earlier tick falls back to bid to bid, and the first block of the written tape starts where the source starts (carry mode only).
    The last partial block follows in prices (its timestamps are fixed). A price that would reach <= 0 raises ValueError. `load(s, e)` returns the ticks of the days [s, e). `stats` is filled as the generator runs;
    stats["gaps"] lists, in carry mode, the gap of every joint in points."""
    last_bid_i = None
    prev_last_t = None

    ends = [blk[1] for blk in (layout["first"], layout["last"]) if blk is not None] + [e for _, e in layout["weeks"]]
    n_days_total = max(ends) if ends else 0

    def head_bid():
        """The first bid (points) of the whole SOURCE tape, read forward day by day."""
        for d in range(n_days_total):
            t_, b_, a_ = load(d, d + 1)
            if len(t_):
                return int(to_ints(b_[:1], digits)[0])
        return None

    def tail_bid(start_day):
        """The last bid (points) of the SOURCE tape before day `start_day`, read day by day backwards: the cost is a day or two, not a week. None when nothing precedes. The predecessor of a block is the previous tick of the
        source, so an empty block's gap is carried by its successor and the identity order is the source (reader R19)."""
        if start_day is None:
            return None
        for d in range(int(start_day) - 1, -1, -1):
            t_, b_, a_ = load(d, d + 1)
            if len(t_):
                return int(to_ints(b_[-1:], digits)[0])
        return None

    def repair(b, a, label, start_day=None):
        nonlocal last_bid_i
        bi, ai = to_ints(b, digits), to_ints(a, digits)
        src_tail = tail_bid(start_day) if (carry_gaps and last_bid_i is not None) else None
        intended = 0 if src_tail is None else int(bi[0]) - int(src_tail)            # the gap the block had to its source predecessor (0 = bid to bid)
        if last_bid_i is None:
            head = head_bid() if carry_gaps else None
            shift = 0 if head is None else int(head) - int(bi[0])                    # the first block of a carry tape starts where the source starts (reader R20)
        elif src_tail is not None:
            shift = int(last_bid_i) - int(src_tail)
        else:
            shift = int(last_bid_i) - int(bi[0])
        if shift:
            bi, ai = bi + shift, ai + shift
        low = int(min(int(bi.min()), int(ai.min())))
        if low <= 0:
            raise ValueError("seam repair: %s shifted by %+d points reaches the price %d points <= 0" % (label, shift, low))
        if last_bid_i is not None:
            gap = int(bi[0]) - int(last_bid_i)
            stats["joints"] += 1
            stats["joint_mismatch_max"] = max(stats["joint_mismatch_max"], abs(gap - intended))     # the deviation from the INTENDED joint: 0 by construction in both modes (reader R21)
            stats["max_abs_gap"] = max(stats["max_abs_gap"], abs(gap))
            if carry_gaps:
                stats["gaps"].append(gap)
        stats["max_abs_shift"] = max(stats["max_abs_shift"], abs(shift))
        stats["min_price_points"] = low if stats["min_price_points"] is None else min(stats["min_price_points"], low)
        stats["price_shifts"].append(int(shift))
        last_bid_i = int(bi[-1])
        return from_ints(bi, digits), from_ints(ai, digits)

    def emit(t, b, a, label, shift_days, start_day=None):
        nonlocal prev_last_t
        if prev_last_t is not None and int(t[0]) < prev_last_t:
            raise AssertionError("%s starts at %d before the previous block ended at %d" % (label, int(t[0]), prev_last_t))
        b, a = repair(b, a, label, start_day)
        prev_last_t = int(t[-1])
        stats["block_ticks"].append(int(len(t)))
        stats["week_shift_days"].append(int(shift_days))
        return t, b, a

    if layout["first"] is not None:
        t, b, a = load(*layout["first"])
        if len(t):
            yield emit(t, b, a, "the first partial block", 0)
        else:
            stats["blocks_empty"] += 1
    for slot, w in enumerate(order):
        t, b, a = load(*layout["weeks"][w])
        if not len(t):
            stats["blocks_empty"] += 1
            continue
        shift_days = int(layout["weeks"][slot][0]) - int(layout["weeks"][w][0])        # (slot - w) * 7 for Monday-aligned weeks, the distance of the two days for day blocks
        yield emit(t + np.int64(shift_days) * np.int64(NS_DAY), b, a, "week %d in slot %d" % (w, slot), shift_days, layout["weeks"][w][0])
    if layout["last"] is not None:
        t, b, a = load(*layout["last"])
        if len(t):
            yield emit(t, b, a, "the last partial block", 0, layout["last"][0])
        else:
            stats["blocks_empty"] += 1


def redate(loaders: list, reverse: bool, anchor_ns: int, max_gap_ns: int, stats: dict):
    """The ONE re-dating layer of c0 and rev: the ticks laid onto a fictitious WEEKDAY calendar by WeekdayTimeline (every delta capped at max_gap, a jump of 48 h whenever the clock would enter Saturday), starting on the anchor.
    `loaders` are callables returning (t, bid, ask) chunks in FORWARD time order; reverse=True walks them backwards and reverses every chunk, keeping the (bid, ask) pairs (the logic of tape_transforms.generate_reversed, here with no price
    arithmetic at all); reverse=False is the forward control. Yields the laid chunks."""
    timeline = _tt().WeekdayTimeline(int(anchor_ns), int(max_gap_ns))
    prev_src = None
    for load in (reversed(loaders) if reverse else loaders):
        t, b, a = load()
        if not len(t):
            continue
        if reverse:
            t, b, a = t[::-1].copy(), b[::-1].copy(), a[::-1].copy()
            deltas = np.concatenate(([0 if prev_src is None else prev_src - int(t[0])], t[:-1] - t[1:])).astype(np.int64)
        else:
            deltas = np.concatenate(([0 if prev_src is None else int(t[0]) - prev_src], np.diff(t))).astype(np.int64)
        prev_src = int(t[-1])
        yield timeline.lay(deltas), b, a
    stats["weekend_joins"] = int(timeline.weekend_joins)
    stats["capped_gaps"] = int(timeline.capped_gaps)


def invert_chunks(chunks, digits: int, stats=None):
    """Integer price mirror around the first mid: bid' = S - ask, ask' = S - bid with S = bid0 + ask0 in points (so the first tick maps to itself, the spread of every tick is kept and S is self-conjugate:
    inverting twice is the identity). Timestamps untouched. A mirrored price <= 0 raises ValueError."""
    s_i = None
    for t, b, a in chunks:
        if not len(t):
            continue
        bi, ai = to_ints(b, digits), to_ints(a, digits)
        if s_i is None:
            s_i = int(bi[0]) + int(ai[0])
        nb, na = s_i - ai, s_i - bi
        low = int(min(int(nb.min()), int(na.min())))
        if low <= 0:
            raise ValueError("mirror around S=%d points reaches the price %d points <= 0" % (s_i, low))
        if stats is not None:
            stats["twice_mid0_points"] = s_i
            stats["min_price_points"] = low if stats.get("min_price_points") is None else min(stats["min_price_points"], low)
        yield t, from_ints(nb, digits), from_ints(na, digits)


# ------------------------------------------------------------------------------------------------ staging of the source

def stage_dir_for(leg: str, window, normalize: bool, scratch: str = SCRATCH) -> str:
    return os.path.join(scratch, "_stage", "%s_%s_%s_%s" % (leg, window[0], window[1], "norm" if normalize else "raw"))


def read_stage_meta(stage_dir: str):
    try:
        with io.open(os.path.join(stage_dir, "stage.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def row_groups_for(pf, lo_ns: int, hi_ns: int) -> list:
    """Indices of the row groups whose time statistics can intersect [lo, hi); every group when the statistics are missing or make no sense (reading too much is safe, reading too little is not)."""
    md = pf.metadata
    n = md.num_row_groups
    try:
        col = pf.schema_arrow.get_field_index("time")
        keep = []
        for i in range(n):
            st = md.row_group(i).column(col).statistics
            if st is None or not st.has_min_max:
                return list(range(n))
            mn = int(np.datetime64(st.min, "ns").astype(np.int64))
            mx = int(np.datetime64(st.max, "ns").astype(np.int64))
            if mn > mx:
                return list(range(n))
            if mx < lo_ns - NS_SEC or mn >= hi_ns + NS_SEC:
                continue
            keep.append(i)
        return keep or list(range(n))
    except Exception:                                                # noqa: BLE001 - statistics are an optimization, never a reason to fail
        return list(range(n))


def stage_days(src_path: str, date_from: dt.datetime, date_to: dt.datetime, stage_dir: str, digits: int, normalize: bool, log=print) -> dict:
    """Split the source window [date_from, date_to) (ticks t < date_to) into CALENDAR-DAY npz files (keys t, bid, ask - the layout of block_bootstrap.StagedDays), empty days included.
    With `normalize` the prices are rewritten as rint(x*10**digits)/10**digits (the decimal writer); the staging counts, either way, how many raw doubles that rewrite changes and how many equal k*point. Days are flushed as soon as
    they are complete (a sorted source is required), so RAM stays small. stage.json is written LAST: a directory without it is a failed staging."""
    import pyarrow.parquet as pq
    lo, hi = utc_ns(date_from), utc_ns(date_to)
    n_days = (date_to - date_from).days
    if n_days <= 0:
        raise SystemExit("REFUSED: empty window %s..%s" % (date_from, date_to))
    os.makedirs(stage_dir, exist_ok=True)
    pf = pq.ParquetFile(src_path)
    groups = row_groups_for(pf, lo, hi)
    op = old_point(digits)
    scale = price_scale(digits)
    buf, done = {}, {}
    st = {"ticks": 0, "rewritten_bid": 0, "rewritten_ask": 0, "eq_product_bid": 0, "eq_product_ask": 0, "max_dev": 0.0, "first": None, "last": None, "min_bid_i": None, "max_ask_i": None}
    prev_last = None
    t_start = time.time()

    def flush(upto: int) -> None:
        for d in sorted(k for k in buf if k < upto):
            parts = buf.pop(d)
            np.savez(os.path.join(stage_dir, "day_%04d.npz" % d), t=np.concatenate([p[0] for p in parts]),
                     bid=np.concatenate([p[1] for p in parts]), ask=np.concatenate([p[2] for p in parts]))
            done[d] = int(sum(len(p[0]) for p in parts))

    for batch in pf.iter_batches(batch_size=1 << 20, columns=["time", "bid", "ask"], row_groups=groups):
        t = batch.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64)
        if not len(t):
            continue
        if int(t[0]) >= hi:
            break
        mask = (t >= lo) & (t < hi)
        if not mask.any():
            continue
        t = t[mask]
        b = batch.column("bid").to_numpy()[mask]
        a = batch.column("ask").to_numpy()[mask]
        if (len(t) > 1 and bool((np.diff(t) < 0).any())) or (prev_last is not None and int(t[0]) < prev_last):
            raise SystemExit("REFUSED: the source %s is not time-sorted" % os.path.basename(src_path))
        prev_last = int(t[-1])
        bi, ai = to_ints(b, digits), to_ints(a, digits)              # refuses a price more than 0.25 point off the grid
        nb, na = from_ints(bi, digits), from_ints(ai, digits)
        st["rewritten_bid"] += int(np.count_nonzero(b != nb))
        st["rewritten_ask"] += int(np.count_nonzero(a != na))
        st["eq_product_bid"] += int(np.count_nonzero(b == bi.astype(np.float64) * op))
        st["eq_product_ask"] += int(np.count_nonzero(a == ai.astype(np.float64) * op))
        st["max_dev"] = max(st["max_dev"], float(np.max(np.abs(b * scale - bi))), float(np.max(np.abs(a * scale - ai))))
        st["min_bid_i"] = int(bi.min()) if st["min_bid_i"] is None else min(st["min_bid_i"], int(bi.min()))
        st["max_ask_i"] = int(ai.max()) if st["max_ask_i"] is None else max(st["max_ask_i"], int(ai.max()))
        if normalize:
            b, a = nb, na
        if st["first"] is None:
            st["first"] = [int(t[0]), float(b[0]), float(a[0])]
        st["last"] = [int(t[-1]), float(b[-1]), float(a[-1])]
        st["ticks"] += int(len(t))
        day = (t - lo) // NS_DAY
        edges = np.flatnonzero(np.diff(day)) + 1
        starts = np.concatenate(([0], edges))
        ends = np.concatenate((edges, [len(day)]))
        for s, e in zip(starts, ends):
            buf.setdefault(int(day[s]), []).append((t[s:e], b[s:e], a[s:e]))
        flush(int(day[0]))
    flush(n_days + 1)
    if st["ticks"] == 0:
        raise SystemExit("REFUSED: no ticks of %s in %s..%s" % (os.path.basename(src_path), day_str(date_from), day_str(date_to)))
    empty_i, empty_f = np.empty(0, np.int64), np.empty(0, np.float64)
    for d in range(n_days):
        if d not in done:
            np.savez(os.path.join(stage_dir, "day_%04d.npz" % d), t=empty_i, bid=empty_f, ask=empty_f)
            done[d] = 0
    sha, how = file_sha256(src_path)
    meta = {"version": VERSION, "source_file": os.path.basename(src_path), "source_size": os.path.getsize(src_path), "source_sha256": sha, "sha_how": how,
            "date_from": day_str(date_from), "date_to": day_str(date_to), "n_days": n_days, "weekday0": date_from.weekday(), "ticks": st["ticks"], "digits": int(digits),
            "normalize": bool(normalize), "rewritten_bid": st["rewritten_bid"], "rewritten_ask": st["rewritten_ask"], "eq_product_bid": st["eq_product_bid"], "eq_product_ask": st["eq_product_ask"],
            "max_dev_points": st["max_dev"], "min_bid_i": st["min_bid_i"], "max_ask_i": st["max_ask_i"], "nonempty_days": [d for d in range(n_days) if done[d]],
            "first": st["first"], "last": st["last"], "staged_at": dt.datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t_start, 1)}
    write_json(os.path.join(stage_dir, "stage.json"), meta)
    log("[T-586] staged %s: %d ticks in %d days (%d with ticks), rewritten by the decimal writer: bid %d ask %d, equal k*point: bid %d ask %d, max deviation %.2g point, %.0f s -> %s" % (
        os.path.basename(src_path), st["ticks"], n_days, len(meta["nonempty_days"]), st["rewritten_bid"], st["rewritten_ask"], st["eq_product_bid"], st["eq_product_ask"], st["max_dev"], meta["seconds"], stage_dir))
    return meta


def ensure_stage(leg: str, window, normalize: bool, facts: dict, scratch: str = SCRATCH, main_cache: str = MAIN_CACHE, log=print,
                 min_free_gb: float = DISK_MIN_GB, poll: float = 5.0, stale_s: float = 7200.0, sleep=time.sleep):
    """(stage_dir, meta) of a leg: built once under a lock file (a second process waits for it), kept until --cleanup."""
    sd = stage_dir_for(leg, window, normalize, scratch)
    meta = read_stage_meta(sd)
    if meta is not None:
        return sd, meta
    os.makedirs(os.path.dirname(sd), exist_ok=True)
    lock = sd + ".lock"
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            meta = read_stage_meta(sd)
            if meta is not None:
                return sd, meta
            try:
                if time.time() - os.path.getmtime(lock) > stale_s:
                    os.remove(lock)
                    continue
            except OSError:
                pass
            sleep(poll)
    try:
        meta = read_stage_meta(sd)
        if meta is not None:
            return sd, meta
        src = _tt().locate_source_parquet(leg, parse_day(window[0]), parse_day(window[1]), main_cache)
        need_gb = source_ticks(src, window) * STAGE_BYTES_PER_TICK / 2 ** 30
        if free_disk_gb(scratch) < need_gb + min_free_gb:
            raise SystemExit("REFUSED: staging %s needs ~%.1f GB and %.1f GB must stay free; %.1f GB free on the scratch volume" % (leg, need_gb, min_free_gb, free_disk_gb(scratch)))
        if os.path.isdir(sd):
            shutil.rmtree(sd)
        meta = stage_days(src, parse_day(window[0]), parse_day(window[1]), sd, facts["digits"], normalize, log)
        return sd, meta
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def source_ticks(path: str, window) -> float:
    """Ticks of the window estimated from the parquet footer (a metadata read) scaled by the share of the file's span the window covers."""
    import pyarrow.parquet as pq
    rows = pq.ParquetFile(path).metadata.num_rows
    m = re.search(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}\.parquet$", os.path.basename(path))
    if not m:
        return float(rows)
    span = max((parse_day(m.group(2)) - parse_day(m.group(1))).days, 1)
    return float(rows) * min(1.0, (parse_day(window[1]) - parse_day(window[0])).days / span)


def day_loaders(days, meta: dict) -> list:
    """Callables returning the (t, bid, ask) of every non-empty staged day, in forward time order."""
    return [(lambda d=d: days(d)) for d in meta["nonempty_days"]]


def day_chunks(days, meta: dict):
    for d in meta["nonempty_days"]:
        yield days(d)


def parquet_loaders(path: str) -> list:
    """Callables returning the (t, bid, ask) of every row group of a tape, in file (time) order - a written tape read back as chunks."""
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)

    def load(i):
        tbl = pf.read_row_group(i, columns=["time", "bid", "ask"])
        return (tbl.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64), tbl.column("bid").to_numpy(), tbl.column("ask").to_numpy())
    return [(lambda i=i: load(i)) for i in range(pf.metadata.num_row_groups)]


# ------------------------------------------------------------------------------------------------ writing a tape as a cache entry

def write_quality_json(parquet_path: str, symbol: str, window, measured_gaps: list, synthetic: dict) -> None:
    """The quality sidecar of a synthetic tape: verified, gaps [] (a relocated holiday closure or a two-tick pair would show a non-holiday hole > 48 h that assert_data_verified refuses even for verified entries;
    the measured gaps are kept beside under measured_gaps)."""
    q = {"symbol": symbol, "date_from": window[0].isoformat(), "date_to": window[1].isoformat(), "gaps": [], "bad_data_percent": 0.0, "verified": True,
         "verified_at": dt.datetime.now().isoformat(timespec="seconds"), "verified_by": "t586_null_worlds (synthetic tape; gaps are by construction)",
         "measured_gaps": list(measured_gaps[:200]), "measured_gaps_n": len(measured_gaps), "synthetic_transform": synthetic}
    with io.open(parquet_path + ".quality.json", "w", encoding="utf-8") as f:
        json.dump(q, f, indent=2, ensure_ascii=False)


def write_h1(out_cache: str, symbol: str, m1, window) -> str:
    """H1 bars from M1 bars, named from H1_LEAD_DAYS before the window so that the covering lookup of the 400-bar lookback finds them (their content is not read by a static run, but the file must exist)."""
    h1 = _bb().h1_from_m1(m1)
    path = _tc()._rate_cache_path(symbol, "H1", window[0] - dt.timedelta(days=H1_LEAD_DAYS), window[1], out_cache)
    h1.to_parquet(path, index=False)
    return path


def write_world_ticks(chunks, out_cache: str, symbol: str, digits: int, pip: float, window_fn, source_meta: dict, forced_window=None) -> dict:
    """Stream (t_ns, bid, ask) chunks - prices ALREADY final (decimal-writer doubles) - into ONE cache entry: the ticks parquet keyed by the window, its quality sidecar, H1 bars named for the lookback and the pip size.
    window_fn(first_ns, last_ns) -> (date_from, date_to); a forced window (the conversion pair of a mirror world) replaces it. Returns the facts of the tape, including digests of the timestamps and of the prices."""
    import pyarrow.parquet as pq
    tt, tc = _tt(), _tc()
    scale = price_scale(digits)
    os.makedirs(out_cache, exist_ok=True)
    t0 = time.time()
    tmp = os.path.join(out_cache, "_w_%d_%s.tmp.parquet" % (os.getpid(), symbol))
    writer = pq.ParquetWriter(tmp, tt._tick_schema())
    agg, gaps = tt.M1Aggregator(), tt.GapCollector()
    dig_t, dig_b, dig_a = hashlib.sha1(), hashlib.sha1(), hashlib.sha1()
    n, first, last = 0, None, None
    try:
        for t, b, a in chunks:
            if not len(t):
                continue
            tt._write_tick_batch(writer, t, b, a)
            agg.update(t, b, np.rint((a - b) * scale).astype(np.int64))
            gaps.update(t)
            dig_t.update(np.ascontiguousarray(t).tobytes())
            dig_b.update(np.ascontiguousarray(b).tobytes())
            dig_a.update(np.ascontiguousarray(a).tobytes())
            if first is None:
                first = (int(t[0]), float(b[0]), float(a[0]))
            last = (int(t[-1]), float(b[-1]), float(a[-1]))
            n += int(len(t))
        writer.close()
    except BaseException:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    if n == 0:
        os.remove(tmp)
        raise SystemExit("REFUSED: %s: the world has no ticks" % symbol)
    window = tuple(forced_window) if forced_window else window_fn(first[0], last[0])
    tick_path = tc._cache_path(symbol, window[0], window[1], out_cache)
    os.replace(tmp, tick_path)
    write_quality_json(tick_path, symbol, window, gaps.gaps, dict(source_meta, tape_writer="t586_null_worlds", price_writer="ints / 10**digits"))
    write_h1(out_cache, symbol, agg.finish(), window)
    tc.save_pip_size(symbol, pip, cache_dir=out_cache)
    return {"symbol": symbol, "ticks": n, "window": [window[0].isoformat(), window[1].isoformat()], "time_sha": dig_t.hexdigest(),
            "price_sha": hashlib.sha1((dig_b.hexdigest() + dig_a.hexdigest()).encode("ascii")).hexdigest(), "first": [first[1], first[2]], "last": [last[1], last[2]],
            "first_ns": first[0], "last_ns": last[0], "measured_gaps": len(gaps.gaps), "file": os.path.basename(tick_path), "seconds": round(time.time() - t0, 1)}


def build_symbol_tape(symbol: str, kind: str, seed: int, window, stage_dir: str, meta: dict, digits: int, pip: float, out_cache: str, source_meta: dict, forced_window=None) -> dict:
    """The tape of ONE symbol for a kind in `out_cache`; returns its info. The leg and (in mirror mode) its conversion pair both go through here, so the pair is transformed by the same recipe and seed."""
    base, _ = parse_kind(kind)
    d0, d1 = parse_day(window[0]), parse_day(window[1])
    days = _bb().StagedDays(stage_dir)
    anchor = parse_day(ANCHOR)
    scale = price_scale(digits)
    if base == "r0":
        return write_world_ticks(day_chunks(days, meta), out_cache, symbol, digits, pip, lambda f, l: (d0, d1), source_meta, forced_window)
    if base in ("c0", "rev"):
        stats = {"weekend_joins": 0, "capped_gaps": 0}
        chunks = redate(day_loaders(days, meta), base == "rev", utc_ns(anchor), int(MAX_GAP_SEC * NS_SEC), stats)
        info = write_world_ticks(chunks, out_cache, symbol, digits, pip, lambda f, l: laid_window(f, l, anchor), source_meta, forced_window)
        info["layer"] = stats
        return info
    if base == "inv":
        f = meta["first"]
        s_i = int(round(f[1] * scale)) + int(round(f[2] * scale))
        if s_i - int(meta["max_ask_i"]) <= 0:
            raise SystemExit("REFUSED: the mirror of %s is impossible: S=%d points, the highest ask is %d points" % (symbol, s_i, int(meta["max_ask_i"])))
        stats = {}
        info = write_world_ticks(invert_chunks(day_chunks(days, meta), digits, stats), out_cache, symbol, digits, pip, lambda f_, l_: (d0, d1), source_meta, forced_window)
        info["layer"] = stats
        return info
    if base in ("c1", "wp", "wg"):
        layout = week_layout(int(meta["n_days"]), d0.weekday())
        n_weeks = len(layout["weeks"])
        order = list(range(n_weeks)) if base == "c1" else block_order(n_weeks, seed)
        stats = new_week_stats()
        chunks = move_weeks(lambda s, e: load_block(days, s, e), layout, order, digits, stats, carry_gaps=(base == "wg"))
        info = write_world_ticks(chunks, out_cache, symbol, digits, pip, lambda f_, l_: (d0, d1), source_meta, forced_window)
        info["order"] = {"n_weeks": n_weeks, "digest": order_digest(order), "order": order, "layout": {"first": layout["first"], "last": layout["last"], "weeks": n_weeks},
                         "week_shift_days": stats["week_shift_days"], "price_shifts": stats["price_shifts"]}
        info["layer"] = {k: v for k, v in stats.items() if k not in ("price_shifts", "week_shift_days")}
        return info
    if base == "ds":
        layout = week_layout(int(meta["n_days"]), d0.weekday())
        nonempty = set(int(x) for x in meta["nonempty_days"])
        blocks, groups = [], []
        for s_, e_ in layout["weeks"]:
            idx = []
            for d_ in range(int(s_), int(e_)):
                if d_ in nonempty:
                    idx.append(len(blocks))
                    blocks.append((d_, d_ + 1))
            groups.append(idx)
        order = day_order(groups, seed)
        lay = {"first": layout["first"], "weeks": blocks, "last": layout["last"]}
        stats = new_week_stats()
        chunks = move_weeks(lambda s, e: load_block(days, s, e), lay, order, digits, stats, carry_gaps=True)
        info = write_world_ticks(chunks, out_cache, symbol, digits, pip, lambda f_, l_: (d0, d1), source_meta, forced_window)
        info["order"] = {"n_weeks": len(layout["weeks"]), "n_blocks": len(blocks), "digest": order_digest(order), "order": order, "layout": {"first": layout["first"], "last": layout["last"], "weeks": len(layout["weeks"])},
                         "week_shift_days": stats["week_shift_days"], "price_shifts": stats["price_shifts"]}
        info["layer"] = {k: v for k, v in stats.items() if k not in ("price_shifts", "week_shift_days")}
        return info
    raise ValueError("kind %r has no tape to build" % (kind,))


# ------------------------------------------------------------------------------------------------ the conversion pair

def first_quote(path: str, date_from: dt.datetime, digits: int):
    """(t_ns, bid, ask) of the first tick at or after date_from in a parquet tape, snapped to the decimal grid. Reads one row group's worth of rows."""
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    lo = utc_ns(date_from)
    for batch in pf.iter_batches(batch_size=1 << 16, columns=["time", "bid", "ask"], row_groups=row_groups_for(pf, lo, 2 ** 62)):
        t = batch.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64)
        i = int(np.searchsorted(t, lo, side="left"))
        if i < len(t):
            return (int(t[i]), float(normalize_prices([batch.column("bid").to_numpy()[i]], digits)[0]), float(normalize_prices([batch.column("ask").to_numpy()[i]], digits)[0]))
    raise SystemExit("REFUSED: %s has no tick at or after %s" % (os.path.basename(path), day_str(date_from)))


def write_flat_conv(out_cache: str, symbol: str, digits: int, pip: float, window, quote) -> dict:
    """A constant conversion tape under the REAL pair name: ONE tick 1 ms after the window start and ONE 1 ms before its end (non-zero millisecond parts on both, so the legacy-second-resolution check, which looks at
    the first and last rows, passes), bid/ask = the real start-of-window quote on the decimal grid. The engine uses the first price before the first tick and the last after the last, silently. The entry is keyed by the LEG's window
    (coverage is checked by the file-name dates), its quality sidecar is written here (verified, gaps []), and H1 bars cover [date_from - 20 days, end] (needed even in a static run)."""
    import pandas as pd
    tc = _tc()
    os.makedirs(out_cache, exist_ok=True)
    t0, t1 = utc_ns(window[0]) + MS_NS, utc_ns(window[1]) - MS_NS
    bid = float(from_ints(to_ints([quote[1]], digits), digits)[0])
    ask = float(from_ints(to_ints([quote[2]], digits), digits)[0])
    t = np.array([t0, t1], dtype=np.int64)
    df = pd.DataFrame({"time": t.astype("datetime64[ns]"), "bid": np.full(2, bid), "ask": np.full(2, ask)})
    path = tc._cache_path(symbol, window[0], window[1], out_cache)
    df.to_parquet(path, index=False)
    write_quality_json(path, symbol, window, [], {"transform": "flat_conversion", "bid": bid, "ask": ask, "price_writer": "ints / 10**digits"})
    start = (utc_ns(window[0]) - H1_LEAD_DAYS * NS_DAY) // NS_SEC
    hours = np.arange(start - start % 3600, t1 // NS_SEC + 1, 3600, dtype=np.int64)
    spread_pts = int(round((ask - bid) * price_scale(digits)))
    h1 = pd.DataFrame({"time": hours, "open": np.full(len(hours), bid), "high": np.full(len(hours), bid), "low": np.full(len(hours), bid), "close": np.full(len(hours), bid),
                       "tick_volume": np.ones(len(hours), dtype=np.uint64), "spread": np.full(len(hours), spread_pts, dtype=np.int32), "real_volume": np.zeros(len(hours), dtype=np.uint64)})
    h1.to_parquet(tc._rate_cache_path(symbol, "H1", window[0] - dt.timedelta(days=H1_LEAD_DAYS), window[1], out_cache), index=False)
    tc.save_pip_size(symbol, pip, cache_dir=out_cache)
    return {"symbol": symbol, "ticks": 2, "file": os.path.basename(path), "bid": bid, "ask": ask}


def link_or_copy(src: str, dst: str) -> str:
    """A hard link (same volume, no space, no time) or a copy."""
    try:
        os.link(src, dst)
        return "link"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def build_conv(mode: str, facts: dict, conv_facts, kind: str, seed: int, window, world_window, tape: dict, stage_meta: dict, out_cache: str, scratch: str, main_cache: str,
               normalize: bool, log=print) -> dict:
    """The conversion block of a world: writes the pair tape when the mode needs one and returns {mode, symbol, inverse, real_mid, world_mid, scale}.
    real_mid is the mid of the REAL pair at the start of the window, world_mid the mid the engine will see at the start of the world (the contract size is priced there); scale restates the world's dollars at the real rate."""
    base, _ = parse_kind(kind)
    inverse = bool(facts.get("conv_inverse"))
    sym = facts.get("conv_symbol")
    wwin = (parse_day(world_window[0]), parse_day(world_window[1]))
    out = {"mode": mode, "symbol": sym, "inverse": inverse, "real_mid": None, "world_mid": None, "scale": 1.0}
    if mode == "none":
        return out
    if mode == "self":
        f = stage_meta["first"]
        out["real_mid"] = (f[1] + f[2]) / 2.0
        out["world_mid"] = (tape["first"][0] + tape["first"][1]) / 2.0
        out["scale"] = scale_from_rates(out["real_mid"], out["world_mid"], inverse)
        return out
    cdigits = int(conv_facts["digits"])
    cpip = float(conv_facts["pip"])
    src = _tt().locate_source_parquet(sym, parse_day(window[0]), parse_day(window[1]), main_cache)
    quote = first_quote(src, parse_day(window[0]), cdigits)
    out["real_mid"] = (quote[1] + quote[2]) / 2.0
    if mode == "flat":
        out.update(write_flat_conv(out_cache, sym, cdigits, cpip, wwin, quote))
        out["world_mid"] = out["real_mid"]
    elif mode == "same":
        if base not in ("r0", "inv", "c1", "wp", "wg", "ds"):
            raise ValueError("--conv same needs a true-calendar kind (r0, inv, c1, wpNN, wgNN, dsNN): the real pair tape cannot cover a fictitious window (kind %s)" % kind)
        if not os.path.exists(src + ".quality.json"):
            raise SystemExit("REFUSED: the real pair tape %s has no quality sidecar - the engine's data gate would refuse the linked copy" % os.path.basename(src))
        dst = os.path.join(out_cache, os.path.basename(src))
        how = link_or_copy(src, dst)
        shutil.copy2(src + ".quality.json", dst + ".quality.json")
        _tc().save_pip_size(sym, cpip, cache_dir=out_cache)
        out.update({"file": os.path.basename(dst), "how": how})
        out["world_mid"] = out["real_mid"]
    elif mode == "mirror":
        csd, cmeta = ensure_stage(sym, window, normalize, conv_facts, scratch, main_cache, log)
        csrc_meta = {"source_symbol": sym, "source_window": list(window), "source_file": cmeta["source_file"], "source_sha256": cmeta["source_sha256"], "normalized": bool(normalize), "t586_kind": kind}
        cinfo = build_symbol_tape(sym, kind, seed, window, csd, cmeta, cdigits, cpip, out_cache, csrc_meta, forced_window=wwin)
        out.update({"file": cinfo["file"], "ticks": cinfo["ticks"], "price_sha": cinfo.get("price_sha")})
        out["world_mid"] = (cinfo["first"][0] + cinfo["first"][1]) / 2.0
    else:
        raise ValueError(mode)
    out["scale"] = scale_from_rates(out["real_mid"], out["world_mid"], inverse)
    return out


def build_world(leg: str, kind: str, seed: int, window, normalize: bool, facts: dict, conv_facts, conv_mode: str, stage_dir: str, stage_meta: dict, out_cache: str,
                scratch: str = SCRATCH, main_cache: str = MAIN_CACHE, log=print) -> dict:
    """The leg's tape (+ the conversion pair's) for a kind in an isolated cache dir; returns {tape, conv, world_window, build_seconds}."""
    t0 = time.time()
    source_meta = {"source_symbol": leg, "source_window": list(window), "source_file": stage_meta["source_file"], "source_sha256": stage_meta["source_sha256"],
                   "normalized": bool(normalize), "t586_kind": kind, "t586_seed": int(seed)}
    tape = build_symbol_tape(leg, kind, seed, window, stage_dir, stage_meta, facts["digits"], facts["pip"], out_cache, source_meta)
    world_window = [tape["window"][0][:10], tape["window"][1][:10]]
    conv = build_conv(conv_mode, facts, conv_facts, kind, seed, window, world_window, tape, stage_meta, out_cache, scratch, main_cache, normalize, log)
    return {"tape": tape, "conv": conv, "world_window": world_window, "build_seconds": round(time.time() - t0, 1)}


# ------------------------------------------------------------------------------------------------ the engine route

def champion_of(leg: str):
    """(catalog, run_id8) of the leg's champion - the one resolver of the run store (t485_reserve.champion_ref)."""
    import t485_reserve as R
    return R.champion_ref(leg)


def engine_runner(req: dict) -> dict:
    """ONE engine run in THIS process: run_fixed_pass(force_static=True, save=False) on the champion of req['leg'], the tape of req['cache_dir'] (None = the main cache, the real tape), the window of the request.
    Returns the raw pieces the document is cut from. The tests inject a fake with the same contract; nothing else in this file starts the engine except --probe."""
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    import t485_reserve as R
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    cat, rid = R.champion_ref(req["leg"])
    catalog = RunCatalog(os.path.join(ROOT, "run_catalog", cat))
    sink: dict = {}
    t0 = time.time()
    try:
        m = run_fixed_pass(catalog, rid, req["leg"], req["deposit"], "none", date_from=str(req["date_from"])[:10], date_to=str(req["date_to"])[:10], save=False,
                           grace_period_days=int(req["grace_days"]), require_cache=True, cache_dir=req["cache_dir"], sink=sink,
                           config_patch=dict(req.get("patch") or PATCH), enable_swap=bool(req.get("swap", True)), force_static=True)
    finally:
        close = getattr(catalog, "close", None)
        if close:
            close()
    curves = sink.get("hourly_curves") or m.get("hourly_curves")
    cycles = sink.get("cycles") if isinstance(sink.get("cycles"), list) else m.get("cycles")
    return {"hourly_curves": curves, "cycles": cycles, "stop_out": sink.get("stop_out"), "tick_count": sink.get("tick_count"), "peak_memory_mb": sink.get("peak_memory_mb"),
            "riskoff_stats": sink.get("riskoff_stats"), "seconds": round(time.time() - t0, 1), "tick_cache_sha256": sink.get("tick_cache_sha256"),
            "metrics": {k: m.get(k) for k in ("net_profit", "net_profit_liquidation", "trades") if k in m}}


def build_document(leg: str, world_window, champion, raw: dict, deposit: float = DEPOSIT, swap_on_: bool = True, patch: dict = None) -> dict:
    """The run document exactly as t485_reserve.run_history writes it (so every reader of the T-582 documents reads it): the summed leg, the per-side curves, the raw cycles."""
    import t354_short_ladder as S
    import t485_reserve as R
    curves, cycles = raw["hourly_curves"], raw["cycles"]
    leg_ = S.leg_of({"payload": {"hourly_curves": curves, "cycles": cycles}})
    if not leg_["hours"]:
        raise SystemExit("[T-586] %s %s..%s: the run has no hourly curves" % (leg, world_window[0], world_window[1]))
    return {"symbol": leg, "window": [world_window[0], world_window[1]], "catalog": champion[0], "run_id": champion[1], "deposit": deposit, "arm": "static", "config_patch": dict(PATCH if patch is None else patch),
            "swap": "on" if swap_on_ else "off", "static": True, "stop_out": raw.get("stop_out"), "ticks": raw.get("tick_count"), "seconds": raw.get("seconds"), "peak_memory_mb": raw.get("peak_memory_mb"),
            "cycles_n": len(leg_["cycles"]), "leg": leg_, "leg_min": R.min_leg(curves, cycles), "sides": R.sides_of(curves), "cycles_raw": R.cycles_raw(cycles),
            "riskoff_stats": raw.get("riskoff_stats")}


def score_document(doc: dict, conv: dict) -> dict:
    """numbers() of t531_rolling_floor (income, floor, trades, years, yearly) plus the stop-out flag and the money restated at the real conversion rate (scale)."""
    import t485_reserve as R
    import t531_rolling_floor as F
    nums = dict(F.numbers(doc))
    scale = float((conv or {}).get("scale") or 1.0)
    nums.update({"scale": scale, "income_s": nums["income"] * scale, "floor_s": nums["floor"] * scale, "stopped_out": bool(R.stopped_out(doc.get("stop_out"))),
                 "hours": len(doc["leg"]["hours"]), "cycles_n": doc.get("cycles_n")})
    return nums


# ------------------------------------------------------------------------------------------------ identity, records, resume

def records_dir(records: str, window) -> str:
    if tuple(window) == WINDOW:
        return records
    if tuple(window) == MINI_WINDOW:
        return os.path.join(records, "mini")
    return os.path.join(records, "w_%s_%s" % (window[0], window[1]))


def record_path(records: str, leg: str, kind: str, window, normalize: bool = True, conv_requested=None) -> str:
    """logs/t586_null/<LEG>_<KIND>.json.gz; a non-default normalization or conversion mode gets its own suffix so two experiments never overwrite each other."""
    suffix = ("" if normalize or parse_kind(kind)[0] == "real" else "_raw") + ("_conv-%s" % conv_requested if conv_requested else "")
    return os.path.join(records_dir(records, window), "%s_%s%s.json.gz" % (leg, kind, suffix))


def identity_of(leg: str, kind: str, seed: int, window, normalize: bool, conv_mode: str, champion, source: dict, set_name: str = "", patch: dict = None) -> dict:
    """What a saved record must carry to answer a request: a record with another identity is stale. The key 'set' (the name of an unselected set) exists only for a set, so the identities of the champion's records never change."""
    base, _ = parse_kind(kind)
    out = {"v": VERSION, "leg": leg, "kind": kind, "seed": int(seed) if base in ("wp", "wg", "ds") else 0, "window": list(window), "grace": GRACE_DAYS, "deposit": DEPOSIT,
            "normalize": bool(normalize) and base != "real", "conv": "real" if base == "real" else conv_mode, "champion": [champion[0], str(champion[1])[:8]],
            "patch": dict(PATCH if patch is None else patch), "source": [source["file"], int(source["size"])]}
    if set_name:
        out["set"] = str(set_name)
    return out


def _norm_json(o):
    return json.loads(json.dumps(o, sort_keys=True, default=_jsonable))


def beside(path: str, tag: str) -> str:
    out, k = "%s.%s" % (path, tag), 2
    while os.path.exists(out):
        out, k = "%s.%s-%d" % (path, tag, k), k + 1
    return out


def resume(path: str, ident: dict, log=print) -> bool:
    """True when a record at `path` answers `ident` and may be reused. A record with another identity (another seed, champion, window, tape) is STALE: it is moved aside (never overwritten, never deleted) and False is returned."""
    if not os.path.exists(path):
        return False
    try:
        rec = read_json_gz(path)
        same = _norm_json(rec.get("identity")) == _norm_json(ident)
        why = "" if same else "identity differs"
    except (OSError, ValueError, EOFError) as e:
        same, why = False, "unreadable: %s" % str(e)[:80]
    if same:
        return True
    dst = beside(path, "stale")
    os.replace(path, dst)
    log("[T-586] STALE %s (%s) -> moved to %s" % (os.path.basename(path), why, os.path.basename(dst)))
    return False


def world_dir(scratch: str, leg: str, kind: str, window) -> str:
    tag = "" if tuple(window) == WINDOW else ("_mini" if tuple(window) == MINI_WINDOW else "_%s_%s" % (window[0], window[1]))
    return os.path.join(scratch, "%s_%s%s" % (leg, kind, tag))


_SIDE = (".times.npy", ".bid.npy", ".ask.npy")


def sidecar_snapshot(paths) -> set:
    return {p + s for p in paths for s in _SIDE if os.path.exists(p + s)}


def remove_new_sidecars(before: set, paths, log=print) -> int:
    """A run on the real tape builds its mmap sidecars (24 B/tick) next to the real parquet in the main cache; the ones THIS run created are derived data and are removed again (D: has 37 GB free)."""
    n = 0
    for p in paths:
        for s in _SIDE:
            f = p + s
            if f not in before and os.path.exists(f):
                try:
                    os.remove(f)
                    n += 1
                except OSError as e:
                    log("[T-586] could not remove the new sidecar %s: %s" % (f, e))
    return n


def run_world(leg: str, kind: str, seed=None, window=WINDOW, normalize: bool = True, conv=None, scratch: str = SCRATCH, records: str = RECORDS, main_cache: str = MAIN_CACHE,
              runner=None, facts=None, conv_facts=None, champion_fn=None, deposit: float = DEPOSIT, keep_sidecars: bool = False, force: bool = False, log=print, set_tag: str = "") -> str:
    """ONE world in THIS process: stage (once per leg) -> write the tape into a FRESH isolated cache -> one engine run -> document -> record; the tape is removed in a `finally` whatever happens.
    Resumable: a record with the same identity is returned untouched, another identity moves the old record aside. inv2/rev2 are tape-level checks and never start the engine.
    `runner(req) -> raw` is injectable (the tests pass a fake); the default is engine_runner."""
    base, _idx = parse_kind(kind)
    window = tuple(window)
    facts = facts or leg_facts(leg, main_cache)
    seed = default_seed(kind) if seed is None else int(seed)
    mode = resolve_conv_mode(facts, conv)
    norm = bool(normalize) and base != "real"
    champ = (champion_fn or champion_of)(leg)
    src_path = _tt().locate_source_parquet(leg, parse_day(window[0]), parse_day(window[1]), main_cache)
    source = {"file": os.path.basename(src_path), "size": os.path.getsize(src_path)}
    sp = set_patch_of(leg, set_tag) if set_tag else None
    patch = dict(PATCH)
    if sp:
        patch.update(sp["patch"])
        records = set_records(records, set_tag)
    ident = identity_of(leg, kind, seed, window, norm, mode, champ, source, sp["name"] if sp else "", patch)
    rpath = record_path(records, leg, kind, window, norm, record_conv_tag(facts, conv))
    if not force and resume(rpath, ident, log):
        log("[T-586] %s %s: already computed (%s)" % (leg, kind, rpath))
        return rpath
    if base in ("inv2", "rev2"):
        res = identity_checks(leg, window, facts, scratch, main_cache, log, only=(base,))
        write_json_gz(rpath, {"tool": "scripts/t586_null_worlds.py", "version": VERSION, "identity": ident, "checks": res})
        return rpath
    t_all = time.time()
    world_root = world_dir(scratch, leg, kind, window)
    cache_dir = None if base == "real" else os.path.join(world_root, "tick_cache")
    sidecar_paths = []
    before = set()
    raw = None
    try:
        if base == "real":
            sidecar_paths = [src_path]
            if facts.get("needs_pair"):
                sidecar_paths.append(_tt().locate_source_parquet(facts["conv_symbol"], parse_day(window[0]), parse_day(window[1]), main_cache))
            before = sidecar_snapshot(sidecar_paths)
            sha, how = file_sha256(src_path)
            info = {"tape": {"symbol": leg, "ticks": None, "window": [window[0], window[1]], "price_sha": None, "note": "raw main-cache tape, no copy"},
                    "conv": {"mode": "real", "symbol": facts.get("conv_symbol"), "scale": 1.0}, "world_window": list(window), "build_seconds": 0.0}
            stage_meta = {"source_file": source["file"], "source_sha256": sha, "sha_how": how}
        else:
            if scratch == SCRATCH:
                scratch_guard(scratch)
            isolated_cache_guard(cache_dir, main_cache)
            if os.path.isdir(world_root):
                remove_tree(world_root)                              # a FRESH directory per world: stale sidecars are never validated
            os.makedirs(cache_dir)
            sd, stage_meta = ensure_stage(leg, window, norm, facts, scratch, main_cache, log)
            if conv_facts is None and mode in ("flat", "mirror", "same"):
                conv_facts = leg_facts(facts["conv_symbol"], main_cache)
            info = build_world(leg, kind, seed, window, norm, facts, conv_facts, mode, sd, stage_meta, cache_dir, scratch, main_cache, log)
            log("[T-586] %s %s: tape %d ticks, window %s..%s, built in %.0f s" % (leg, kind, info["tape"]["ticks"], info["world_window"][0], info["world_window"][1], info["build_seconds"]))
        req = {"leg": leg, "kind": kind, "cache_dir": cache_dir, "date_from": info["world_window"][0], "date_to": info["world_window"][1], "grace_days": GRACE_DAYS, "deposit": deposit, "swap": swap_on(kind), "patch": patch}
        raw = (runner or engine_runner)(req)
        doc = build_document(leg, info["world_window"], champ, raw, deposit, swap_on(kind), patch)
        nums = score_document(doc, info["conv"])
        if info["tape"].get("ticks") is None:
            info["tape"]["ticks"] = raw.get("tick_count")
        inputs = {"leg": leg, "kind": kind, "seed": seed, "window": list(window), "world_window": info["world_window"], "normalize": norm, "grace_days": GRACE_DAYS, "deposit": deposit,
                  "source": {"file": source["file"], "size": source["size"], "sha256": stage_meta.get("source_sha256"), "sha_how": stage_meta.get("sha_how"),
                             "rewritten_bid": stage_meta.get("rewritten_bid"), "rewritten_ask": stage_meta.get("rewritten_ask"), "eq_product_bid": stage_meta.get("eq_product_bid"),
                             "eq_product_ask": stage_meta.get("eq_product_ask"), "ticks": stage_meta.get("ticks")},
                  "tape": {k: v for k, v in info["tape"].items() if k not in ("order", "layer")}, "order": info["tape"].get("order"), "layer": info["tape"].get("layer"),
                  "conv": info["conv"], "champion": list(champ), "set": ({"tag": set_tag, "name": sp["name"], "patch": sp["patch"]} if sp else None), "engine": {"seconds": raw.get("seconds"), "peak_memory_mb": raw.get("peak_memory_mb"), "tick_count": raw.get("tick_count"),
                                                                           "stop_out": raw.get("stop_out"), "tick_cache_sha256": raw.get("tick_cache_sha256")},
                  "build_seconds": info["build_seconds"], "total_seconds": round(time.time() - t_all, 1), "made": dt.datetime.now().isoformat(timespec="seconds"), "host": platform.node()}
        write_json_gz(rpath, {"tool": "scripts/t586_null_worlds.py", "version": VERSION, "identity": ident, "inputs": inputs, "numbers": nums, "doc": doc})
        log("[T-586] %s %s: income %.0f floor %.0f trades %s yearly %s (world %s..%s, engine %s s) -> %s" % (
            leg, kind, nums["income"], nums["floor"], nums["trades"], "-" if nums["yearly"] is None else "%.3f" % nums["yearly"], info["world_window"][0], info["world_window"][1],
            raw.get("seconds"), rpath))
        return rpath
    finally:
        raw = None
        gc.collect()
        if base != "real":
            if not remove_tree(world_root):
                log("[T-586] WARNING: the world dir %s was NOT removed (a handle is still open); --cleanup removes it" % world_root)
        elif sidecar_paths and not keep_sidecars:
            n = remove_new_sidecars(before, sidecar_paths, log)
            if n:
                log("[T-586] removed %d sidecar file(s) the real-tape run created in the main cache" % n)


# ------------------------------------------------------------------------------------------------ tape-level identity checks

def compare_with_staged(parquet_path: str, days, meta: dict, cols=("time", "bid", "ask")) -> dict:
    """Stream a written tape against the staged source in time order: {n_out, n_src, mismatch{col: count}, equal_times}. Memory stays at one batch."""
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(parquet_path)
    src = iter(day_chunks(days, meta))
    buf = [np.empty(0, np.int64), np.empty(0, np.float64), np.empty(0, np.float64)]
    mism = {"time": 0, "bid": 0, "ask": 0}
    n_out, equal_times = 0, 0
    for batch in pf.iter_batches(batch_size=1 << 20, columns=["time", "bid", "ask"]):
        out = [batch.column("time").to_numpy().astype("datetime64[ns]").astype(np.int64), batch.column("bid").to_numpy(), batch.column("ask").to_numpy()]
        need = len(out[0])
        while len(buf[0]) < need:
            try:
                nxt = next(src)
            except StopIteration:
                break
            buf = [np.concatenate([buf[i], nxt[i]]) for i in range(3)]
        m = min(need, len(buf[0]))
        for i, c in enumerate(("time", "bid", "ask")):
            mism[c] += int(np.count_nonzero(out[i][:m] != buf[i][:m])) + (need - m)
        equal_times += int(np.count_nonzero(out[0][:m] == buf[0][:m]))
        buf = [x[m:] for x in buf]
        n_out += need
    left = len(buf[0]) + sum(len(c[0]) for c in src)
    for c in mism:
        mism[c] += left
    return {"n_out": n_out, "n_src": int(meta["ticks"]), "mismatch": {c: mism[c] for c in cols}, "equal_times": equal_times}


def identity_checks(leg: str, window, facts: dict, scratch: str = SCRATCH, main_cache: str = MAIN_CACHE, log=print, only=("norm", "inv2", "rev2")) -> dict:
    """The tape-level controls, no engine, through THIS file's writer: (norm) how many raw doubles the decimal writer changes, and the normalization is idempotent; (inv2) invert(invert(x)) written and read back equals the
    normalized source on time/bid/ask; (rev2) reverse(reverse(x)) equals it on the bid/ask PAIRS while the timestamps are re-dated twice (they are NOT the source's - expected and reported)."""
    window = tuple(window)
    sd, meta = ensure_stage(leg, window, True, facts, scratch, main_cache, log)
    days = _bb().StagedDays(sd)
    digits, pip = int(facts["digits"]), facts["pip"]
    tc = _tc()
    d0, d1 = parse_day(window[0]), parse_day(window[1])
    anchor = parse_day(ANCHOR)
    cap = int(MAX_GAP_SEC * NS_SEC)
    res = {}
    work = os.path.join(scratch, "_identity_%s_%s" % (leg, "mini" if window == MINI_WINDOW else "full"))
    src_meta = {"source_symbol": leg, "t586_kind": "identity"}
    try:
        if "norm" in only:
            first_day = days(meta["nonempty_days"][0])
            idem = bool(np.array_equal(normalize_prices(first_day[1], digits), first_day[1]) and np.array_equal(normalize_prices(first_day[2], digits), first_day[2]))
            n = max(int(meta["ticks"]), 1)
            res["norm"] = {"ok": bool(idem and meta["max_dev_points"] < 0.25), "rewritten_bid": meta["rewritten_bid"], "rewritten_ask": meta["rewritten_ask"], "ticks": meta["ticks"],
                           "share_bid": meta["rewritten_bid"] / n, "share_ask": meta["rewritten_ask"] / n, "equal_product_bid": meta["eq_product_bid"] / n, "equal_product_ask": meta["eq_product_ask"] / n,
                           "max_dev_points": meta["max_dev_points"], "idempotent": idem,
                           "verdict": "normalization: the decimal writer changes %.2f%% of the raw bids and %.2f%% of the asks (raw equal k*point: %.2f%% / %.2f%%; max deviation from the grid %.2g point); idempotent on the first day: %s" % (
                               100.0 * meta["rewritten_bid"] / n, 100.0 * meta["rewritten_ask"] / n, 100.0 * meta["eq_product_bid"] / n, 100.0 * meta["eq_product_ask"] / n, meta["max_dev_points"], idem)}
        if "inv2" in only:
            ca, cb = os.path.join(work, "inv1"), os.path.join(work, "inv2")
            write_world_ticks(invert_chunks(day_chunks(days, meta), digits), ca, leg, digits, pip, lambda f, l: (d0, d1), src_meta)
            a_path = tc._cache_path(leg, d0, d1, ca)
            write_world_ticks(invert_chunks((ld() for ld in parquet_loaders(a_path)), digits), cb, leg, digits, pip, lambda f, l: (d0, d1), src_meta)
            cmp_ = compare_with_staged(tc._cache_path(leg, d0, d1, cb), days, meta)
            ok = cmp_["n_out"] == meta["ticks"] and all(v == 0 for v in cmp_["mismatch"].values())
            res["inv2"] = dict(cmp_, ok=ok, verdict="inv2 (double inversion): %d ticks, mismatches time/bid/ask %d/%d/%d -> %s" % (
                cmp_["n_out"], cmp_["mismatch"]["time"], cmp_["mismatch"]["bid"], cmp_["mismatch"]["ask"], "IDENTICAL to the normalized source" if ok else "DIFFERENT"))
            gc.collect()
            remove_tree(work)
        if "rev2" in only:
            ca, cb = os.path.join(work, "rev1"), os.path.join(work, "rev2")
            st1, st2 = {}, {}
            r1 = write_world_ticks(redate(day_loaders(days, meta), True, utc_ns(anchor), cap, st1), ca, leg, digits, pip, lambda f, l: laid_window(f, l, anchor), src_meta)
            w1 = (dt.datetime.fromisoformat(r1["window"][0]), dt.datetime.fromisoformat(r1["window"][1]))
            a_path = tc._cache_path(leg, w1[0], w1[1], ca)
            r2 = write_world_ticks(redate(parquet_loaders(a_path), True, utc_ns(anchor), cap, st2), cb, leg, digits, pip, lambda f, l: laid_window(f, l, anchor), src_meta)
            w2 = (dt.datetime.fromisoformat(r2["window"][0]), dt.datetime.fromisoformat(r2["window"][1]))
            cmp_ = compare_with_staged(tc._cache_path(leg, w2[0], w2[1], cb), days, meta)
            ok = cmp_["n_out"] == meta["ticks"] and cmp_["mismatch"]["bid"] == 0 and cmp_["mismatch"]["ask"] == 0
            res["rev2"] = dict(cmp_, ok=ok, verdict="rev2 (double reversal): %d ticks, bid/ask pair mismatches %d/%d -> %s; timestamps equal to the source's at %d of %d ticks (re-dated twice: expected to differ)" % (
                cmp_["n_out"], cmp_["mismatch"]["bid"], cmp_["mismatch"]["ask"], "PAIRS IDENTICAL" if ok else "PAIRS DIFFER", cmp_["equal_times"], cmp_["n_out"]))
            gc.collect()
            remove_tree(work)
    finally:
        gc.collect()
        remove_tree(work)
    for name in ("norm", "inv2", "rev2"):
        if name in res:
            log("[T-586] identity %s %s" % (leg, res[name]["verdict"]))
    return res


# ------------------------------------------------------------------------------------------------ the engine-level tie probe

def probe_prices(ints, digits: int, writer: str):
    """The prices a writer puts on a tape: 'decimal' = ints / 10**digits (this file), 'product' = ints * point (tape_transforms / block_bootstrap)."""
    ints = np.asarray(ints, dtype=np.int64)
    if writer == "decimal":
        return from_ints(ints, digits)
    if writer == "product":
        return ints.astype(np.float64) * old_point(digits)
    raise ValueError("unknown writer %r (decimal product)" % (writer,))


def probe_tape(level: int, side: str, digits: int, writer: str, tp_pips: int = PROBE_TP_PIPS, spread: int = PROBE_SPREAD_PTS):
    """The two ticks of the probe, integers and floats: tick 0 opens the first order (BUY at the first ask = level + spread, SELL at the first bid = level), tick 1 lands EXACTLY on the take-profit level
    (BUY: the second bid = the first ask + tp_pips pips; SELL: the second ask = the first bid - tp_pips pips; 1 pip = 10 points). Returns (bid_ints, ask_ints, bid, ask)."""
    tp = 10 * int(tp_pips)
    if side == "buy":
        bid_i = np.array([level, level + spread + tp], dtype=np.int64)
        ask_i = bid_i + spread
    elif side == "sell":
        ask_i = np.array([level + spread, level - tp], dtype=np.int64)
        bid_i = np.array([level, level - tp - spread], dtype=np.int64)
    else:
        raise ValueError("unknown side %r" % (side,))
    return bid_i, ask_i, probe_prices(bid_i, digits, writer), probe_prices(ask_i, digits, writer)


def probe_engine_factory(digits: int, tp_pips: int = PROBE_TP_PIPS):
    """engine_for(is_buy) -> run(bid, ask) -> (cycles opened, cycles closed) with the settings of tape_transforms.engine_smoke (one side, delay 0/0, no filters). This starts the engine on 2-tick tapes."""
    import pandas as pd
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    pip = float("1e-%d" % (int(digits) - 1))
    times = np.array(["2022-06-06T10:00:00.123", "2022-06-06T10:00:01.123"], dtype="datetime64[ns]")

    def engine_for(is_buy: bool):
        def run(bid, ask):
            settings = EngineSettings(lots=0.01, grid_step=16, take_proffit=int(tp_pips), take_proffit_level1=0, multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
                                      max_open_orders=5, vol_candle_max_size=0, max_spread=30, max_spread_stop_trading_timing=30)
            eng = VectorizedTickGridEngine(settings, pip_size=pip, contract_size=100_000.0, is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
            cycles = eng.run(pd.DataFrame({"time": times, "bid": np.asarray(bid), "ask": np.asarray(ask)}))
            return len(cycles), sum(1 for c in cycles if c.closed)
        return run
    return engine_for


def run_probe(levels: int = 1500, digits: int = 5, tp_pips: int = PROBE_TP_PIPS, seed: int = 586, engine_factory=None, log=print) -> dict:
    """For `levels` random price levels, per writer (product, decimal) and side (buy, sell): a 2-tick tape (open, exact touch of the take-profit level) is run through the engine; the basket must close on tick 1.
    The core reader's emulation predicts BUY 100% / SELL ~45% on the product writer and 100% / 100% on the decimal one. Returns {writer: {side: {opened, closed, misses}}} and prints the table."""
    engine_for = (engine_factory or probe_engine_factory)(digits, tp_pips)
    lv = np.random.default_rng(seed).integers(100000, 160000, size=int(levels))
    res: dict = {}
    t0 = time.time()
    for writer in ("product", "decimal"):
        res[writer] = {}
        for side in ("buy", "sell"):
            run = engine_for(side == "buy")
            opened = closed = 0
            misses = []
            for level in lv:
                _bi, _ai, bid, ask = probe_tape(int(level), side, digits, writer, tp_pips)
                o, c = run(bid, ask)
                opened += 1 if o else 0
                closed += 1 if c else 0
                if o and not c:
                    misses.append(int(level))
            res[writer][side] = {"opened": opened, "closed": closed, "misses": misses}
            log("[T-586] probe %-7s %-4s: opened %d of %d, closed on tick 1: %d (%.1f%%), missed %d" % (writer, side, opened, len(lv), closed, 100.0 * closed / max(opened, 1), len(misses)))
    log("[T-586] probe done in %.0f s" % (time.time() - t0))
    return res


def render_probe(res: dict, levels: int, digits: int) -> str:
    L = ["T-586 PROBE: %d levels (digits %d), take-profit %d pips, spread %d points, two ticks per tape (the opening tick and a tick exactly on the take-profit level); the basket must close on tick 1" % (levels, digits, PROBE_TP_PIPS, PROBE_SPREAD_PTS),
         "   %-8s %-5s %8s %8s %8s   %s" % ("writer", "side", "opened", "closed", "share", "first misses (price levels in points)")]
    for writer in ("product", "decimal"):
        for side in ("buy", "sell"):
            r = res[writer][side]
            L.append("   %-8s %-5s %8d %8d %7.1f%%   %s" % (writer, side, r["opened"], r["closed"], 100.0 * r["closed"] / max(r["opened"], 1), " ".join(str(x) for x in r["misses"][:5])))
    dec = res["decimal"]
    ok = all(dec[s]["opened"] == levels and dec[s]["closed"] == dec[s]["opened"] for s in ("buy", "sell"))
    prod_sell = res["product"]["sell"]
    L.append("VERDICT: decimal writer %s; product writer SELL closes %.1f%% of its exact touches (the core reader's emulation said ~45%% on a 5-digit grid; the 3-digit grid loses less)" % (
        "closes 100% on both sides - the probe supports the decimal writer" if ok else "DOES NOT close everything - the decimal writer is not enough, or the probe's idea of the take-profit level is wrong: read the numbers above",
        100.0 * prod_sell["closed"] / max(prod_sell["opened"], 1)))
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ the pool

def world_command(leg: str, kind: str, seed=None, window=WINDOW, normalize: bool = True, conv=None, keep_sidecars: bool = False, set_tag: str = "") -> list:
    cmd = [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", leg, kind, "--window", window[0], window[1]]
    if seed is not None:
        cmd += ["--seed", str(int(seed))]
    if not normalize:
        cmd.append("--no-normalize")
    if conv:
        cmd += ["--conv", conv]
    if keep_sidecars:
        cmd.append("--keep-sidecars")
    if set_tag:
        cmd += ["--set", set_tag]
    return cmd


def run_pool(worlds: list, workers: int = WORKERS, timeout_min: float = TIMEOUT_MIN, popen=subprocess.Popen, ram_fn=free_ram_gb, disk_fn=free_disk_gb, scratch: str = SCRATCH,
             sleep=time.sleep, clock=time.time, poll: float = 15.0, start_gap: float = START_GAP_S, max_wait: float = 8 * 3600.0, log=print, logdir=None,
             ram_min: float = RAM_MIN_GB, disk_min: float = DISK_MIN_GB) -> int:
    """Run the worlds `workers` at a time, each in its own process (the memory goes back to the OS), a new one only when a slot, RAM and scratch space allow. A world is a dict
    {key, cmd, done() -> bool, dir}. A world over timeout_min is killed; its dir is removed when its process ends (the parent holds no handle). Returns 0, 2 (some failed or timed out) or 3 (resources never came)."""
    todo = [w for w in worlds if not w["done"]()]
    log("[T-586] %d of %d worlds to run, %d at a time" % (len(todo), len(worlds), workers))
    running, failed, waited = [], 0, 0.0
    if logdir:
        os.makedirs(logdir, exist_ok=True)
    while todo or running:
        for item in list(running):
            p, w, t0, lf = item
            rc = p.poll()
            if rc is None and clock() - t0 > timeout_min * 60.0:
                log("[T-586] %s: timeout after %.0f min - killed" % (w["key"], (clock() - t0) / 60.0))
                p.kill()
                running.remove(item)
                if lf:
                    lf.close()
                remove_tree(w["dir"], retries=3, pause=1.0, sleep=sleep)
                failed += 1
                continue
            if rc is not None:
                running.remove(item)
                if lf:
                    lf.close()
                remove_tree(w["dir"], retries=3, pause=1.0, sleep=sleep)
                failed += 0 if rc == 0 else 1
                log("[T-586] %s: exit %s after %.1f min" % (w["key"], rc, (clock() - t0) / 60.0))
        launched = False
        while todo and admit(len(running), workers, ram_fn(), disk_fn(scratch), ram_min, disk_min):
            w = todo.pop(0)
            lf = io.open(os.path.join(logdir, "%s.log" % w["key"].replace("/", "_")), "a", encoding="utf-8") if logdir else None
            p = popen(w["cmd"], cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT) if lf else popen(w["cmd"], cwd=ROOT)
            running.append((p, w, clock(), lf))
            log("[T-586] started %s (running %d)" % (w["key"], len(running)))
            launched = True
            waited = 0.0
            if start_gap:
                sleep(start_gap)
        if todo and not running and not launched:
            waited += poll
            if waited >= max_wait:
                log("[T-586] no RAM or scratch space for %.0f s - stop" % max_wait)
                return 3
        elif launched:
            waited = 0.0
        if todo or running:
            sleep(poll)
    return 0 if failed == 0 else 2


# ------------------------------------------------------------------------------------------------ plan

def estimate_world(ticks: float, kind: str, conv_mode: str = "flat", conv_ticks: float = 0.0) -> dict:
    """Disk (GB) and minutes (typical, low, high) of one world from the measured rates. The engine part carries the measured spread of the T-582 cells; real has no tape of its own."""
    base, _ = parse_kind(kind)
    eng = ticks / RATE_ENGINE / 60.0
    if base == "real":
        build, load, disk = 0.0, ticks / RATE_LOAD / 60.0, 0.0
    else:
        build = ticks / RATE_BUILD / 60.0
        load = ticks / RATE_LOAD / 60.0
        disk = ticks * (PARQUET_BYTES_PER_TICK + SIDECAR_BYTES_PER_TICK) / 2 ** 30
        if conv_mode == "mirror":
            build += conv_ticks / RATE_BUILD / 60.0
            load += conv_ticks / RATE_LOAD / 60.0
            disk += conv_ticks * (PARQUET_BYTES_PER_TICK + SIDECAR_BYTES_PER_TICK) / 2 ** 30
        elif conv_mode == "same":
            load += conv_ticks / RATE_LOAD / 60.0
            disk += conv_ticks * SIDECAR_BYTES_PER_TICK / 2 ** 30
    return {"disk_gb": disk, "build_min": build, "load_min": load, "engine_min": eng, "typ_min": build + load + eng,
            "lo_min": build + load + eng * ENGINE_SPREAD[0], "hi_min": build + load + eng * ENGINE_SPREAD[1]}


def plan_leg(leg: str, window, main_cache: str = MAIN_CACHE, facts=None) -> dict:
    """Facts of one leg for --plan from FILE METADATA only (name, size, parquet footer): no tape is read."""
    facts = facts or leg_facts(leg, main_cache)
    try:
        src = _tt().locate_source_parquet(leg, parse_day(window[0]), parse_day(window[1]), main_cache)
    except SystemExit as e:
        return {"leg": leg, "facts": facts, "error": str(e)}
    out = {"leg": leg, "facts": facts, "file": os.path.basename(src), "size_gb": os.path.getsize(src) / 2 ** 30, "ticks": source_ticks(src, window), "conv_ticks": 0.0}
    if facts.get("needs_pair"):
        try:
            csrc = _tt().locate_source_parquet(facts["conv_symbol"], parse_day(window[0]), parse_day(window[1]), main_cache)
            out["conv_ticks"] = source_ticks(csrc, window)
            out["conv_file"] = os.path.basename(csrc)
        except SystemExit as e:
            out["conv_error"] = str(e)
    return out


def render_plan(plans: list, window, workers: int, perms: int, conv_requested=None) -> str:
    L = ["T-586 PLAN: window %s..%s, grace %d, deposit %.0e, normalized sources (decimal writer), static set, %d workers (file metadata only, no tape was read)" % (window[0], window[1], GRACE_DAYS, DEPOSIT, workers),
         "rates: engine %.2f M ticks/s [measured, T-582 static cells], tape build %.2f [measured for the T4 writer], load %.1f / stage %.1f [inferred]; engine spread x%.1f..x%.1f [measured]" % (
             RATE_ENGINE / 1e6, RATE_BUILD / 1e6, RATE_LOAD / 1e6, RATE_STAGE / 1e6, ENGINE_SPREAD[0], ENGINE_SPREAD[1]),
         "admission: free RAM >= %.0f GB and free scratch >= %.0f GB per start, timeout %.0f min, scratch %s" % (RAM_MIN_GB, DISK_MIN_GB, TIMEOUT_MIN, SCRATCH), ""]
    kinds = list(BASE_KINDS) + [wp_name(i) for i in range(1, perms + 1)]
    total_min, total_lo, total_hi = 0.0, 0.0, 0.0
    for p in plans:
        if p.get("error"):
            L.append("%s: NO SOURCE (%s)" % (p["leg"], p["error"]))
            continue
        f = p["facts"]
        mode = resolve_conv_mode(f, conv_requested)
        L.append("%s: %s, %.2f GB, ~%.1f M ticks in the window; conversion %s%s; stage %.1f GB once per leg (~%.1f min)" % (
            p["leg"], p["file"], p["size_gb"], p["ticks"] / 1e6, mode, "" if not f.get("conv_symbol") else " (pair %s%s)" % (f["conv_symbol"], ", own tape" if f.get("self_conv") else ""),
            p["ticks"] * STAGE_BYTES_PER_TICK / 2 ** 30, p["ticks"] / RATE_STAGE / 60.0))
        L.append("   %-6s %9s %10s %22s" % ("kind", "disk GB", "minutes", "(low..high)"))
        leg_min = leg_lo = leg_hi = 0.0
        for kind in kinds:
            e = estimate_world(p["ticks"], kind, mode, p["conv_ticks"])
            leg_min += e["typ_min"]
            leg_lo += e["lo_min"]
            leg_hi += e["hi_min"]
            if kind in BASE_KINDS or kind in (wp_name(1), wp_name(perms)):
                L.append("   %-6s %9.1f %10.1f %12.1f..%.1f" % (kind, e["disk_gb"], e["typ_min"], e["lo_min"], e["hi_min"]))
            elif kind == wp_name(2):
                L.append("   ...    (the other wpNN cost the same as wp01)")
        stage_min = p["ticks"] / RATE_STAGE / 60.0
        L.append("   leg total: %d worlds, %.0f min typical (%.0f..%.0f) + stage %.0f min" % (len(kinds), leg_min, leg_lo, leg_hi, stage_min))
        total_min += leg_min + stage_min
        total_lo += leg_lo + stage_min
        total_hi += leg_hi + stage_min
    L += ["", "ALL LEGS ABOVE: %.1f h typical (%.1f..%.1f h) of worker time; with %d workers about %.1f h wall (%.1f..%.1f h)" % (
        total_min / 60.0, total_lo / 60.0, total_hi / 60.0, workers, total_min / 60.0 / workers, total_lo / 60.0 / workers, total_hi / 60.0 / workers)]
    L.append("kinds per leg: %s (+ c1 with --with-c1; the pilot runs real on two legs only; inv2/rev2 are the --identity checks)" % " ".join(kinds[:len(BASE_KINDS)] + ["wp01..wp%02d" % perms]))
    L.append("disk: the per-world GB above are alive only while the world runs (parquet 9.3 B/tick + sidecars 24 B/tick); the stage dirs stay until --cleanup")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ report

def pct(values, q: float) -> float:
    """np.percentile with linear interpolation: for [1..10] p05 = 1.45, median = 5.5, p95 = 9.55."""
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


def share_at_or_below(x: float, values) -> float:
    """The position of x inside a sample: the share of the sample at or below x."""
    vals = list(values)
    return sum(1 for v in vals if v <= x) / float(len(vals)) if vals else float("nan")


def load_records(records: str, window, legs) -> dict:
    """{(leg, kind): record} of the default-suffix records of a window."""
    out = {}
    d = records_dir(records, window)
    for leg in legs:
        prefix = leg + "_"
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not (name.startswith(prefix) and name.endswith(".json.gz")):
                continue
            kind = name[len(prefix):-len(".json.gz")]
            try:
                base, _ = parse_kind(kind)
            except ValueError:
                continue
            if base in ("inv2", "rev2"):
                continue
            try:
                rec = read_json_gz(os.path.join(d, name))
            except (OSError, ValueError, EOFError):
                continue
            if rec.get("numbers"):
                out[(leg, kind)] = rec
    return out


def paired_rows(control: dict, arms: list) -> list:
    """[{card, arm}] in the shape t582_roll_arms.verdict reads; income and floor are the scale-restated ones, the yearly ratio is scale-free."""
    def pack(n):
        return {"income": n["income_s"], "floor": n["floor_s"], "trades": n["trades"], "yearly": n["yearly"]}
    return [{"card": pack(control), "arm": pack(a)} for a in arms]


def _f(v, spec="%.3f"):
    return "-" if v is None else spec % v


#: (arm, control, what the pair measures) in the order of the report. The pairs follow the design: rev against c0 ONLY, inv and wp against r0 (wp also against c1), c0 and c1 against r0 as artefact sizes, r0 against real as the tie-noise control
PAIRS = (("r0", "real", "tie noise of the decimal rewrite"), ("c0", "r0", "calendar artefact"), ("c1", "r0", "bid-to-bid seam: weekend gaps removed, a spread-widening step added at every seam, extra net drift"), ("rev", "c0", "time reversal, same calendar layer"),
         ("inv", "r0", "price mirror, true calendar"),
         ("r0_ns", "r0", "swap switched OFF on the real order: the swap book"), ("c0_ns", "r0_ns", "calendar artefact, swap off"), ("rev_ns", "c0_ns", "time reversal, swap off"), ("inv_ns", "r0_ns", "price mirror, swap off"))


#: reader edit R5 (12.10): a paired value within TIE of the control's (at least TIE_ABS in the yearly ratio) is a TIE, as in T-510/T-514; the measured tie noise of the decimal rewrite is 1-10% of the yearly ratio
TIE = 0.02
TIE_ABS = 0.005
#: reader edit R3: the 5th and 95th percentiles are printed from this many paths on; below it the rows are the extremes
TAIL_MIN_N = 20


def cmp_band(a, b) -> int:
    """+1 when the arm's value lies above the control's by more than the tie band, -1 when below by more, 0 inside the band; a missing arm loses to an existing control, two missing values tie."""
    if a is None and b is None:
        return 0
    if a is None:
        return -1
    if b is None:
        return 1
    band = max(TIE_ABS, TIE * abs(b))
    return 1 if a > b + band else (-1 if a < b - band else 0)


def _med(xs):
    return float(np.median(np.asarray(xs, dtype=np.float64))) if xs else None


def band_verdict(rows: list) -> dict:
    """The paired count of t582_roll_arms.verdict with the tie band: won / lost / tied by the yearly ratio, the two halves of it (income* lower and floor* deeper, each beyond TIE of the control's value),
    the medians of the floor ratio, of the income change in percent (positive control income only) and of the trades ratio."""
    won = sum(1 for r in rows if cmp_band(r["arm"]["yearly"], r["card"]["yearly"]) > 0)
    lost = sum(1 for r in rows if cmp_band(r["arm"]["yearly"], r["card"]["yearly"]) < 0)
    deeper = sum(1 for r in rows if r["arm"]["floor"] > r["card"]["floor"] * (1.0 + TIE))
    lower = sum(1 for r in rows if r["arm"]["income"] < r["card"]["income"] - TIE * abs(r["card"]["income"]))
    fr = [r["arm"]["floor"] / r["card"]["floor"] for r in rows if r["card"]["floor"] > 0]
    ip = [100.0 * (r["arm"]["income"] - r["card"]["income"]) / r["card"]["income"] for r in rows if r["card"]["income"] > 0]
    tr = [r["arm"]["trades"] / r["card"]["trades"] for r in rows if r["card"]["trades"]]
    return {"n": len(rows), "won": won, "lost": lost, "tied": len(rows) - won - lost, "floor_deeper": deeper, "income_lower": lower,
            "floor_ratio_median": _med(fr), "income_pct_median": _med(ip), "trades_ratio_median": _med(tr)}


def reference_years(nums: dict):
    """The ONE denominator of the yearly ratio of a leg (reader edit R6): the years of r0, else of real. c0 and rev cover fewer calendar days (4.0903 against 4.1205 years) and would read 0.7% higher for the same money."""
    for k in ("r0", "real"):
        y = (nums.get(k) or {}).get("years")
        if y and y > 0:
            return float(y)
    return None


def yearly_on(n: dict, years):
    """income* per year over floor* with the given years; None without a positive floor or positive years."""
    fl = n.get("floor_s")
    if not years or years <= 0 or fl is None or not fl > 0:
        return None
    return n["income_s"] / years / fl


def tape_change_pct(rec: dict):
    """The net price change of the tape in percent, first bid to last bid; None for a record without them."""
    t = (rec.get("inputs") or {}).get("tape") or {}
    f, la = t.get("first"), t.get("last")
    if not f or not la or not f[0]:
        return None
    return 100.0 * (float(la[0]) / float(f[0]) - 1.0)


def basket_split(rec: dict):
    """(profit of the baskets closed in the window, mark of the baskets still open at its end, how many are open) in the engine's units, from the cycles of the document; None without a document.
    The marks include the swap and commission those baskets accrued, the income does not (reader edit R2)."""
    cyc = (rec.get("doc") or {}).get("cycles_raw")
    if cyc is None:
        return None
    closed = sum(float(c.get("profit") or 0.0) for c in cyc if c.get("closed"))
    opened = [c for c in cyc if not c.get("closed")]
    return closed, sum(float(c.get("profit") or 0.0) for c in opened), len(opened)


def spread_rows(n: int):
    """The rows of a path distribution: the extremes and the median below TAIL_MIN_N paths, p05 / median / p95 from there on (reader edit R3)."""
    return (("p05", 5), ("median", 50), ("p95", 95)) if n >= TAIL_MIN_N else (("min", 0), ("median", 50), ("max", 100))


def beats(x, values, higher: bool = True) -> int:
    """How many of the sample the value x beats strictly: a higher value (yearly ratio, income) or a lower one (floor) is better (reader edit R10)."""
    return sum(1 for v in values if (x > v if higher else x < v))


def world_view(rec: dict, years):
    """The printed quantities of one world: the stored numbers, the yearly ratio on the reference years, the net price change and the closed / open split (restated by the scale like income* and floor*)."""
    n = rec["numbers"]
    sc = n.get("scale") or 1.0
    sp = basket_split(rec)
    return {"trades": n["trades"], "income": n["income"], "floor": n["floor"], "scale": sc, "income_s": n["income_s"], "floor_s": n["floor_s"],
            "yearly": yearly_on(n, years) if years else n.get("yearly"), "chg": tape_change_pct(rec),
            "closed_s": None if sp is None else sp[0] * sc, "open_s": None if sp is None else sp[1] * sc, "n_open": None if sp is None else sp[2]}


#: the permutation families of the report: (family, the controls its paths are read against, the net price change (percentage points) from which the paths count as ending elsewhere than r0, what the NET PRICE CHANGE line says then)
FAMILIES = (("wp", ("r0", "c1"), 0.05, "the bid-to-bid seam repair drops the real weekend bid gaps, so wp and c1 end at another price than r0: read wp against c1 for the order alone"),
            ("wg", ("r0",), 0.005, "the weekend gaps travel with their weeks, so wg should end where r0 ends: a difference is the gap of the week that stands first"),
            ("ds", ("r0",), 0.005, "the days of every week travel with their gaps, so ds should end where r0 ends: a difference is the gap of the block laid first"))


def render_leg(leg: str, recs: dict, window) -> list:
    """The table of one leg: single worlds, the distribution of every permutation family (wp, wg), the position of the controls inside it, and the paired readings."""
    import t582_roll_arms as A
    L = []
    w = L.append
    nums = {k: r["numbers"] for (lg, k), r in recs.items() if lg == leg}
    if not nums:
        return ["%s: no records" % leg, ""]
    yref = reference_years(nums)
    view = {k: world_view(recs[(leg, k)], yref) for k in nums}
    w("LEG %s, window %s..%s, grace %d, deposit %.0e, static set; columns marked * are restated at the real start-of-window conversion rate (scale); yearly = income* / %s years / floor* (ONE denominator for every kind), yearly and trades are scale-free" % (
        leg, window[0], window[1], GRACE_DAYS, DEPOSIT, "-" if yref is None else "%.4f" % yref))
    fmt = "   %-8s %9s %7s %12s %12s %8s %7s %12s %12s %7s %12s %12s %5s  %s"
    w(fmt % ("kind", "ticks M", "trades", "income", "floor", "yearly", "scale", "income*", "floor*", "chg%", "closed*", "open*", "n_op", "note"))
    for kind in ("real", "r0", "c0", "c1", "rev", "inv") + SWAP_OFF_KINDS:
        if kind not in view:
            continue
        v, r = view[kind], recs[(leg, kind)]
        tk = (r["inputs"].get("tape") or {}).get("ticks")
        note = "STOPPED OUT" if nums[kind].get("stopped_out") else ""
        if kind in SWAP_OFF_KINDS:
            note = (note + " " if note else "") + "swap off"
        if kind == "real" and (leg, "r0") in recs:
            tk0 = (recs[(leg, "r0")]["inputs"].get("tape") or {}).get("ticks")
            if tk and tk0 and tk != tk0:
                note = (note + " " if note else "") + "%+d ticks against r0: the raw tape is not cut at date_to" % (tk - tk0)
        w(fmt % (kind, "-" if not tk else "%.2f" % (tk / 1e6), "%d" % v["trades"], "%.0f" % v["income"], "%.0f" % v["floor"], _f(v["yearly"]), "%.3f" % v["scale"], "%.0f" % v["income_s"], "%.0f" % v["floor_s"],
                 _f(v["chg"], "%+.1f"), _f(v["closed_s"], "%.0f"), _f(v["open_s"], "%.0f"), "-" if v["n_open"] is None else "%d" % v["n_open"], note))
    fam_views = {}
    for fam, controls, tol, why in FAMILIES:
        fv = [view[k] for k in sorted(nums) if parse_kind(k)[0] == fam]
        if not fv:
            continue
        fam_views[fam] = fv
        w("   %s paths: %d (the same weeks in the same order for every leg for a given seed); each %s row below is the statistic of ITS column over the paths: the columns of one row are not one world" % (fam, len(fv), fam))
        ys = [x["yearly"] for x in fv if x["yearly"] is not None]

        def col(key, q, spec, fv=fv):
            vals = [x[key] for x in fv if x[key] is not None]
            return _f(pct(vals, q), spec) if vals else "-"
        for label, q in spread_rows(len(fv)):
            w("   %-9s %8s %7s %12s %12s %8s %7s %12s %12s %7s %12s %12s" % (fam + " " + label, "", "%.0f" % pct([x["trades"] for x in fv], q), "", "", _f(pct(ys, q)) if ys else "-", "", "%.0f" % pct([x["income_s"] for x in fv], q),
                                                                           "%.0f" % pct([x["floor_s"] for x in fv], q), col("chg", q, "%+.1f"), col("closed_s", q, "%.0f"), col("open_s", q, "%.0f")))
        chgs = [x["chg"] for x in fv if x["chg"] is not None]
        moved = bool(chgs and "r0" in view and view["r0"]["chg"] is not None and abs(sum(chgs) / len(chgs) - view["r0"]["chg"]) > tol)
        if chgs:
            bits = ["every %s path ends at the same price (chg%% %+.1f)" % (fam, chgs[0]) if max(chgs) - min(chgs) < 1e-6 else "%s chg%% from %+.1f to %+.1f" % (fam, min(chgs), max(chgs))]
            for k in ("c1", "r0"):
                if k in controls and k in view and view[k]["chg"] is not None:
                    bits.append("%s %+.1f" % (k, view[k]["chg"]))
            tail = ""
            if moved:
                tail = "; " + why
            w("   NET PRICE CHANGE (first bid to last bid, %): " + "; ".join(bits) + tail)
        for ctl in controls:
            if ctl in view:
                c = view[ctl]
                w("   %-2s BEATS (strictly) of the %d %s paths: yearly %d, income* %d, shallower floor* %d (a higher yearly ratio and income*, a lower floor* is better)%s" % (
                    ctl, len(fv), fam, beats(c["yearly"] if c["yearly"] is not None else float("-inf"), ys), beats(c["income_s"], [x["income_s"] for x in fv]), beats(c["floor_s"], [x["floor_s"] for x in fv], higher=False),
                    " [descriptive only: %s ends at another price than r0]" % fam if (fam == "wp" and ctl == "r0" and moved) else ""))
    w("   PAIRED READING (the arm against its control on the same window; the verdict is the count by the yearly ratio with a tie band of %d%% of the control's (at least %.3f); medians are reference only):" % (int(round(100 * TIE)), TIE_ABS))
    for arm, ctl, what in PAIRS:
        if arm in view and ctl in view:
            a, c = view[arm], view[ctl]
            word = A.OUTCOME[cmp_band(a["yearly"], c["yearly"])]
            noise = ""
            if (arm, ctl) == ("r0", "real") and a["yearly"] is not None and c["yearly"]:
                noise = " [yearly %+.1f%%: the tie noise of the decimal rewrite on this leg, to be compared with the band]" % (100.0 * (a["yearly"] - c["yearly"]) / abs(c["yearly"]))
            w("      %-5s vs %-4s (%s): yearly %s -> %s (%s); income* %+.0f, floor* %+.0f, trades %+d%s" % (arm, ctl, what, _f(c["yearly"]), _f(a["yearly"]), word, a["income_s"] - c["income_s"], a["floor_s"] - c["floor_s"], a["trades"] - c["trades"], noise))
    for fam, controls, _tol, _why in FAMILIES:
        for ctl in controls:
            if fam in fam_views and ctl in view:
                v = band_verdict(paired_rows(view[ctl], fam_views[fam]))
                w("      %s x%-3d vs %-3s: won %d, lost %d, tied %d of %d by the yearly ratio; NUMERATOR income* lower in %d; DENOMINATOR floor* deeper in %d; median floor ratio %s, median income change %s, median trades ratio %s" % (
                    fam, len(fam_views[fam]), ctl, v["won"], v["lost"], v["tied"], v["n"], v["income_lower"], v["floor_deeper"], _f(v["floor_ratio_median"], "x%.2f"), _f(v["income_pct_median"], "%+.1f%%"), _f(v["trades_ratio_median"], "x%.2f")))
    w("")
    return L


def render_report(recs: dict, legs, window, set_tag: str = "") -> str:
    import provenance
    L = ["T-586: NULL WORLDS OF THE CHAMPIONS (scripts/t586_null_worlds.py, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         provenance.stamp(profile="статичный набор чемпиона (use_adx_gate выключен), ленты Robo; синтетические ленты пишутся ints / 10**digits", units={"деньги": "единицы счёта движка (100 единиц = 1 USD на центовых счетах); выводы по отношениям и парным счётам"},
                          window="%s..%s" % (window[0], window[1]), source="записи миров logs/t586_null (в gitignore); независимый читатель пересчитал числа на снимках записей (docs/reports/T586_reader_recount.txt), не при каждом запуске отчёта"),
         "ORIGIN: records logs/t586_null; the static set of the leg's champion (use_adx_gate off) on its Robo tape, source window %s..%s, ticks t < date_to, grace 0, deposit %.0e, swap and commission on, delay 0/0; "
         "every synthetic tape is written as ints / 10**digits from a normalized source; r0 = true calendar, c0 = forward re-dating (the control of rev), c1 = identity week order with the bid-to-bid seam repair, rev = time reversal, "
         "inv = integer price mirror, wpNN = whole weeks permuted in the true calendar with the cumulative bid-to-bid seam repair, wgNN = the same permutation (same seeds) in which the weekend gap travels with its week; "
         "dsNN = the days inside every full week shuffled, each day carrying its gap; r0_ns c0_ns rev_ns inv_ns = the same tapes with the swap switched off in the engine; "
         "real = the raw tape (tie-noise control only)" % (window[0], window[1], DEPOSIT),
         "READ THE MIRROR WITH CARE: the mirror is not the same economy even with an exact writer (swap rates differ by side, EURCAD buy -6.2 / sell -4.5; the volatility gate reads the bid only; ROUND_HALF_UP is asymmetric "
         "at exact half-point take-profit levels): expect equivalence of DISTRIBUTIONS, not of paths. Compare rev with c0 only; inv with r0; wp with c1 (the order alone) and with r0 (the whole bundle); wg and ds with r0; the swap-off kinds only with each other (inv_ns and c0_ns with r0_ns, rev_ns with c0_ns).",
         "READ THE NUMBERS WITH CARE: income* is the hourly-curve mark at the window end; swap and commission accrued by the baskets still open at the end are not in it (closed* + open* come from the cycle document and include them, so they differ "
         "from income* by that amount); closed* is the profit of the baskets closed in the window and open* the mark of the baskets still open at its end (one per side by construction): a deep basket still hanging at the end is what turns the income "
         "negative in the null worlds that lose, and the floor of such a world is a lower bound; trades are closed baskets (cycles), not fills; money is in the engine's account units (100 units = 1 USD on the project's cent accounts; conclusions use ratios and paired counts only).", ""]
    if set_tag:
        names = []
        for leg in legs:
            for (lg, k), r in sorted(recs.items()):
                if lg == leg and (r.get("inputs") or {}).get("set"):
                    names.append("%s %s" % (leg, r["inputs"]["set"]["name"]))
                    break
        L.insert(2, "SET %s: an UNSELECTED set (T-593 (4)) - the %s non-champion candidate of the T-528 stage 0b fresh draw of each leg (16 geometry fields drawn uniformly, no gate, no pick by performance on any window): %s; "
                    "the champion's geometry is replaced, everything else is the champion's card; r0 here is this set on the real tape" % (set_tag, set_tag.replace("fresh", "") + "-th", ", ".join(names) or "no record yet"))
    for leg in legs:
        L += render_leg(leg, recs, window)
    L.append("READING RULES: r0 is the baseline of inv and wg (wp is read against c1); c0 against r0 is the size of the CALENDAR artefact (re-dating, swap nights, closed windows, clock drift) and the control of rev; c1 against r0 is what removing the real weekend gaps does "
             "with the order untouched (the bid-to-bid seam repair removes the real weekend bid gap but keeps the widened opening spread, which adds a mid step of half the widening at almost every seam, so c1 and wp end at another price than r0: see NET PRICE CHANGE), so wp against c1 is the effect of the ORDER alone at the same net change; "
             "wg keeps the gaps and the net change, so wg against r0 is the effect of the order of the blocks (gap + week) alone, ds the same for the days inside a week; r0_ns against r0 is the swap book of the real order; r0 against real is what the decimal rewrite of the raw doubles costs the engine (tie noise, T-448; zero where the rewrite "
             "changes no tick). A paired difference inside the tie band is a tie.")
    return "\n".join(L) + "\n"


def judge_mini(recs: dict, leg: str, left_dirs: list, kinds=MINI_KINDS) -> list:
    """The judged mini-run: did the changed path fire? [(ok, line)]; ok None = information. Every line names the number that settles it."""
    out = []
    got = {k: recs[(leg, k)] for k in kinds if (leg, k) in recs}
    miss = [k for k in kinds if k not in got]
    out.append((not miss, "all %d kinds have a record%s" % (len(kinds), "" if not miss else "; MISSING " + " ".join(miss))))
    if miss or "r0" not in got:
        return out
    tk = {k: (got[k]["inputs"]["engine"].get("tick_count") or got[k]["inputs"]["tape"].get("ticks")) for k in got}
    syn = [k for k in got if k != "real"]
    same_ticks = len({tk[k] for k in syn}) == 1
    out.append((same_ticks, "tick counts of the synthetic kinds are equal (%s)" % ", ".join("%s %s" % (k, tk[k]) for k in syn)))
    if "real" in got:
        dt_ = (tk["real"] or 0) - (tk["r0"] or 0)
        out.append((None, "real against r0: ticks differ by %+d (a tick exactly at date_to would show here)" % dt_))
    ps = {k: (got[k]["inputs"]["tape"] or {}).get("price_sha") for k in got}
    if ps.get("c0") and ps.get("r0"):
        out.append((ps["c0"] == ps["r0"], "c0 keeps the price path of r0 (price digests %s)" % ("equal" if ps["c0"] == ps["r0"] else "DIFFER")))
    wk = [k for k in got if parse_kind(k)[0] == "wp"]
    for k in wk:
        lay = got[k]["inputs"].get("layer") or {}
        out.append((bool(lay.get("joints")) and lay.get("joint_mismatch_max") == 0 and lay.get("max_abs_shift", 0) > 0,
                    "%s seam repair fired: %s joints, max mismatch %s point, max shift %s points" % (k, lay.get("joints"), lay.get("joint_mismatch_max"), lay.get("max_abs_shift"))))
        out.append((ps.get(k) is not None and ps.get(k) != ps.get("r0"), "%s changed the price path (digest differs from r0)" % k))
        out.append((got[k]["inputs"]["world_window"] == got["r0"]["inputs"]["world_window"], "%s is judged on the real window %s" % (k, got[k]["inputs"]["world_window"])))
    if len(wk) >= 2:
        d = [(got[k]["inputs"].get("order") or {}).get("digest") for k in wk]
        out.append((len(set(d)) == len(d), "the wp orders differ (%s)" % " ".join("%s %s" % (k, x) for k, x in zip(wk, d))))
    for k, ctl in (("rev", "c0"), ("inv", "r0")):
        if k in got and ctl in got:
            same = abs(got[k]["numbers"]["income"] - got[ctl]["numbers"]["income"]) < 0.005 and got[k]["numbers"]["trades"] == got[ctl]["numbers"]["trades"]
            out.append((not same, "%s differs from %s in income or trades (%s %.0f/%d, %s %.0f/%d)" % (k, ctl, ctl, got[ctl]["numbers"]["income"], got[ctl]["numbers"]["trades"], k, got[k]["numbers"]["income"], got[k]["numbers"]["trades"])))
    if "real" in got:
        a, b = got["real"]["numbers"], got["r0"]["numbers"]
        blind = abs(a["income"] - b["income"]) < 0.005 and a["trades"] == b["trades"] and abs(a["floor"] - b["floor"]) < 1.0
        out.append((None, "TIE NOISE (the decimal rewrite of the raw doubles): real %.2f/%d/%.1f vs r0 %.2f/%d/%.1f (income/trades/floor) -> the engine is %s to it" % (
            a["income"], a["trades"], a["floor"], b["income"], b["trades"], b["floor"], "INSENSITIVE" if blind else "SENSITIVE")))
    if "c0" in got:
        a, b = got["c0"]["numbers"], got["r0"]["numbers"]
        out.append((None, "calendar artefact: c0 against r0 income %+.0f (%s), trades %+d, floor %+.0f" % (a["income"] - b["income"], "-" if not b["income"] else "%+.1f%%" % (100.0 * (a["income"] - b["income"]) / abs(b["income"])), a["trades"] - b["trades"], a["floor"] - b["floor"])))
    out.append((not left_dirs, "no world dir is left under the scratch root%s" % ("" if not left_dirs else ": " + ", ".join(left_dirs))))
    return out


#: the kill threshold of the identity control (docs/tasks.yaml T-586, predict (g)): a divergence above 0.1% stops the work and sends it back to the generator
IDENTITY_KILL = 0.001


def rel_gap(a: float, b: float) -> float:
    """|a - b| over the larger magnitude; a figure below one unit is read against one unit, so two near-zero incomes are not a 100% gap."""
    return abs(float(a) - float(b)) / max(abs(float(a)), abs(float(b)), 1.0)


def judge_plumbing(real: dict, raw: dict) -> list:
    """The ENGINE-LEVEL IDENTITY CONTROL of the whole route: the raw tape of the main cache (`real`) against `r0` written WITHOUT normalization (the same raw doubles, staged and written by this file, read from an isolated cache
    dir through its own quality sidecar and bars). Nothing may differ: [(ok, line)], ok False = the control fails; the last line is the kill rule of the task (a divergence above IDENTITY_KILL)."""
    a, b = real["numbers"], raw["numbers"]

    def ticks(r):
        return (r["inputs"].get("engine") or {}).get("tick_count") or (r["inputs"].get("tape") or {}).get("ticks")
    ta, tb = ticks(real), ticks(raw)
    ya, yb = a.get("yearly"), b.get("yearly")
    same_year = (ya is None and yb is None) or (ya is not None and yb is not None and abs(ya - yb) < 1e-9)
    exact = abs(a["income"] - b["income"]) < 0.005 and abs(a["floor"] - b["floor"]) < 0.005 and a["trades"] == b["trades"] and same_year
    gap = max(rel_gap(a["income"], b["income"]), rel_gap(a["floor"], b["floor"]), rel_gap(a["trades"], b["trades"]))
    return [(ta is not None and ta == tb, "tick counts: real %s, r0 raw %s (equal = the engine read the same ticks)" % (ta, tb)),
            (exact, "result to the cent: real income %.2f floor %.2f trades %d yearly %s | r0 raw income %.2f floor %.2f trades %d yearly %s" % (
                a["income"], a["floor"], a["trades"], "-" if ya is None else "%.6f" % ya, b["income"], b["floor"], b["trades"], "-" if yb is None else "%.6f" % yb)),
            (gap <= IDENTITY_KILL, "largest relative divergence of income, floor and trades %.4g%% against the kill threshold %.1f%%" % (100.0 * gap, 100.0 * IDENTITY_KILL))]


# ------------------------------------------------------------------------------------------------ cleanup, mini, pilot

def cleanup(scratch: str = SCRATCH, dry: bool = False, log=print) -> int:
    """Remove the stage dirs, the identity work dirs and every world dir (a dir with a tick_cache child) under the scratch root. Nothing outside the root is touched; records are never touched."""
    if not os.path.isdir(scratch):
        log("[T-586] nothing to clean: %s does not exist" % scratch)
        return 0
    if "t586" not in os.path.basename(os.path.abspath(scratch)).lower():
        raise SystemExit("REFUSED: %s does not look like a t586 scratch root" % scratch)
    victims = []
    stage = os.path.join(scratch, "_stage")
    if os.path.isdir(stage):
        victims += [os.path.join(stage, n) for n in sorted(os.listdir(stage))]
    for name in sorted(os.listdir(scratch)):
        p = os.path.join(scratch, name)
        if name == "_stage":
            continue
        if os.path.isdir(p) and (name.startswith("_identity_") or os.path.isdir(os.path.join(p, "tick_cache"))):
            victims.append(p)
    total = 0
    for p in victims:
        size = tree_bytes(p) if os.path.isdir(p) else (os.path.getsize(p) if os.path.exists(p) else 0)
        total += size
        log("[T-586] %s %s (%.2f GB)" % ("would remove" if dry else "removing", p, size / 2 ** 30))
        if not dry:
            if os.path.isdir(p):
                remove_tree(p)
            else:
                os.remove(p)
    log("[T-586] %s %.2f GB in %d item(s)" % ("would free" if dry else "freed", total / 2 ** 30, len(victims)))
    return 0


def pilot_kinds(perms: int, with_c1: bool = False, wg: int = 0, ds: int = 0, ns: bool = False) -> list:
    kinds = list(BASE_KINDS)
    if with_c1:
        kinds.insert(kinds.index("rev"), "c1")
    return kinds + [wp_name(i) for i in range(1, int(perms) + 1)] + [wg_name(i) for i in range(1, int(wg) + 1)] + [ds_name(i) for i in range(1, int(ds) + 1)] + (list(SWAP_OFF_KINDS) if ns else [])


def make_worlds(legs, kinds, window, normalize, conv, scratch, records, main_cache, keep_sidecars=False, real_legs=None, champion_fn=None, facts_fn=None, source_fn=None, set_tag: str = "") -> list:
    """The pool's work list: one dict per (leg, kind) with its command, its done() test (a record whose identity matches) and its world dir. `real` is listed only for real_legs (None = every leg)."""
    champ_cache, out = {}, []
    for leg in legs:
        facts = (facts_fn or leg_facts)(leg, main_cache)
        champ_cache[leg] = (champion_fn or champion_of)(leg)
        src = (source_fn or (lambda lg: _tt().locate_source_parquet(lg, parse_day(window[0]), parse_day(window[1]), main_cache)))(leg)
        source = {"file": os.path.basename(src), "size": os.path.getsize(src) if os.path.exists(src) else 0}
        mode = resolve_conv_mode(facts, conv)
        explicit = record_conv_tag(facts, conv)
        sp = set_patch_of(leg, set_tag) if set_tag else None
        patch = dict(PATCH)
        if sp:
            patch.update(sp["patch"])
        for kind in kinds:
            base, _ = parse_kind(kind)
            if base == "real" and real_legs is not None and leg not in real_legs:
                continue
            norm = bool(normalize) and base != "real"
            ident = identity_of(leg, kind, default_seed(kind), window, norm, mode, champ_cache[leg], source, sp["name"] if sp else "", patch)
            rpath = record_path(set_records(records, set_tag), leg, kind, window, norm, explicit)
            out.append({"key": "%s/%s" % (leg, kind) if not set_tag else "%s/%s/%s" % (leg, set_tag, kind), "cmd": world_command(leg, kind, None, window, normalize, conv, keep_sidecars, set_tag),
                        "done": (lambda rp=rpath, idn=ident: os.path.exists(rp) and _identity_matches(rp, idn)), "dir": world_dir(scratch, leg, kind, window), "leg": leg, "kind": kind})
    return out


def _identity_matches(path: str, ident: dict) -> bool:
    try:
        return _norm_json(read_json_gz(path).get("identity")) == _norm_json(ident)
    except (OSError, ValueError, EOFError):
        return False


def prestage(legs, window, normalize, scratch, runner=subprocess.run, log=print) -> int:
    """Stage every leg once, serially, before the pool starts (staging is disk bound; the lock inside ensure_stage makes a race harmless but a queue of waiting workers pointless)."""
    for leg in legs:
        if read_stage_meta(stage_dir_for(leg, window, normalize, scratch)) is not None:
            continue
        cmd = [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--stage", leg, "--window", window[0], window[1]] + ([] if normalize else ["--no-normalize"])
        log("[T-586] staging %s ..." % leg)
        rc = runner(cmd, cwd=ROOT).returncode
        if rc:
            log("[T-586] staging %s failed (exit %d)" % (leg, rc))
            return rc
    return 0


def describe_worlds(worlds: list, limit: int = 14) -> str:
    """The work list of a pilot / mini run as text: how many worlds, how many are already done, and the first commands - what --dry-run prints."""
    todo = [w for w in worlds if not w["done"]()]
    L = ["[T-586] %d worlds, %d already done, %d to run" % (len(worlds), len(worlds) - len(todo), len(todo))]
    for w in worlds[:limit]:
        L.append("   %-16s %-4s %s" % (w["key"], "done" if w["done"]() else "todo", " ".join(w["cmd"][4:])))
    if len(worlds) > limit:
        L.append("   ... and %d more" % (len(worlds) - limit))
    return chr(10).join(L) + chr(10)


def gate_wait(label: str, log=print, waiter=None) -> bool:
    """The local machine holds ONE heavy tick driver at a time (scripts/heavy_gate.py, T-540): wait while another is alive. Skipped with a note when the gate cannot look (psutil missing)."""
    try:
        if waiter is None:
            import heavy_gate
            waiter = heavy_gate.wait_until_free
        return bool(waiter(label, log=log))
    except ImportError as e:
        log("[T-586] heavy_gate not available (%s) - starting without the gate" % e)
        return True


def run_mini(leg: str = MINI_LEG, kinds=MINI_KINDS, window=MINI_WINDOW, scratch: str = SCRATCH, records: str = RECORDS, main_cache: str = MAIN_CACHE, conv=None,
             runner=subprocess.run, log=print, gate=None) -> int:
    """The judged mini-run: one process at a time, one leg, one year. Prints the table and the judgement; returns 0 when every judged line holds."""
    if not gate_wait("t586 mini", log, gate):
        return 3
    for kind in kinds:
        cmd = world_command(leg, kind, None, window, True, conv)
        log("[T-586] mini: %s %s ..." % (leg, kind))
        rc = runner(cmd, cwd=ROOT).returncode
        if rc:
            log("[T-586] mini: %s %s exit %d - stop" % (leg, kind, rc))
            return rc
        remove_tree(world_dir(scratch, leg, kind, window), retries=3)
    recs = load_records(records, window, (leg,))
    log(render_report(recs, (leg,), window))
    left = [n for n in sorted(os.listdir(scratch)) if os.path.isdir(os.path.join(scratch, n, "tick_cache"))] if os.path.isdir(scratch) else []
    verdict = judge_mini(recs, leg, left, kinds)
    for ok, line in verdict:
        log("   [%s] %s" % ("INFO" if ok is None else ("OK" if ok else "NO"), line))
    bad = [line for ok, line in verdict if ok is False]
    log("[T-586] mini-run: %s" % ("THE CHANGED PATH FIRED" if not bad else "FAILS (%d): do not start the pilot" % len(bad)))
    return 0 if not bad else 2


def plumbing_commands(leg: str, window, conv=None) -> list:
    """The two worlds of the identity control: the raw main-cache tape, and r0 with the raw doubles untouched."""
    return [world_command(leg, "real", None, window, True, conv), world_command(leg, "r0", None, window, False, conv)]


def run_plumbing(leg: str = MINI_LEG, window=MINI_WINDOW, records: str = RECORDS, conv=None, runner=subprocess.run, log=print, gate=None, facts=None) -> int:
    """The engine-level identity control, two worlds one after the other: `real` and `r0 --no-normalize` must give the SAME result to the cent (judge_plumbing). The `real` record has the identity a mini-run or a pilot
    asks for, so they reuse it. Returns 0 identical, 2 not identical, 3 gate refused, or the exit code of a world that failed."""
    if not gate_wait("t586 plumbing", log, gate):
        return 3
    facts = facts or leg_facts(leg)
    tag = record_conv_tag(facts, conv)
    for cmd, kind in zip(plumbing_commands(leg, window, conv), ("real", "r0")):
        log("[T-586] plumbing: %s %s%s ..." % (leg, kind, "" if kind == "real" else " (the raw doubles, no normalization)"))
        rc = runner(cmd, cwd=ROOT).returncode
        if rc:
            log("[T-586] plumbing: %s %s exit %d - stop" % (leg, kind, rc))
            return rc
    real = read_json_gz(record_path(records, leg, "real", window, True, tag))
    raw = read_json_gz(record_path(records, leg, "r0", window, False, tag))
    verdict = judge_plumbing(real, raw)
    for ok, line in verdict:
        log("   [%s] %s" % ("OK" if ok else "NO", line))
    if all(ok for ok, _ in verdict):
        log("[T-586] plumbing: IDENTICAL - the isolated-cache route, the writer and the quality sidecar change nothing; the differences of r0, c0, inv, rev and wpNN are the kinds' own")
        return 0
    if verdict[2][0]:
        log("[T-586] plumbing: NOT IDENTICAL but below the kill threshold - read the numbers above before any world is read against `real`")
    else:
        log("[T-586] plumbing: KILL - the route itself moves the result by more than %.1f%%: stop, fix the generator or the route (%s)" % (
            100.0 * IDENTITY_KILL, "the tick counts differ: the cut of the window" if not verdict[0][0] else "the ticks are equal: bars, sidecar, cache route"))
    return 2


def run_pilot(legs, perms: int, workers: int, window=WINDOW, normalize: bool = True, conv=None, timeout_min: float = TIMEOUT_MIN, with_c1: bool = False, real_legs=PILOT_REAL_LEGS,
              scratch: str = SCRATCH, records: str = RECORDS, main_cache: str = MAIN_CACHE, keep_sidecars: bool = False, log=print, gate=None, wg: int = 0, ds: int = 0, ns: bool = False, set_tag: str = "") -> int:
    """Stage the legs serially, then the pool; finally the report. Resumable: finished worlds are skipped."""
    if not gate_wait("t586 pilot", log, gate):
        return 3
    worlds = make_worlds(legs, pilot_kinds(perms, with_c1, wg, ds, ns), window, normalize, conv, scratch, records, main_cache, keep_sidecars, real_legs, set_tag=set_tag)
    rc = prestage([lg for lg in legs if any(w["leg"] == lg and parse_kind(w["kind"])[0] != "real" for w in worlds)], window, normalize, scratch, log=log)
    if rc:
        return rc
    rc = run_pool(worlds, workers=workers, timeout_min=timeout_min, scratch=scratch, logdir=os.path.join(records_dir(set_records(records, set_tag), window), "_logs"), log=log)
    recs = load_records(set_records(records, set_tag), window, legs)
    log(render_report(recs, legs, window, set_tag))
    return rc


# ------------------------------------------------------------------------------------------------ the self-test

_ST_PER_DAY = 40                                                     # ticks per trading day of the synthetic source (25 minutes apart: below the 30-minute cap, so the re-dating keeps the milliseconds;
_ST_STEP = 3                                                         # 20 trading days of 16.3 h cross several fictitious weekends); points per step of the triangle price
_ST_N = 20 * _ST_PER_DAY                                             # 800 ticks in the 28-day window that starts on a Wednesday: Wed-Fri (3 days), three weeks of 5 days, Mon-Tue (2 days)
_ST_BLOCKS = [3 * _ST_PER_DAY, 5 * _ST_PER_DAY, 5 * _ST_PER_DAY, 5 * _ST_PER_DAY, 2 * _ST_PER_DAY]


def _st_make_source(path: str, digits: int, d0: dt.datetime, n_days: int):
    """A synthetic tick file: _ST_PER_DAY ticks on each Mon-Fri at 00:05 + k*25 min (+123+k ms), a triangle price (up to the peak at 60% of the ticks, down after, _ST_STEP points a step), spread 10 + n%3 points, and
    the raw doubles of the odd bids and of the even asks are ONE ULP above the decimal (the noise of the real tapes). Returns (t, bid_ints, spread_ints, raw_bid, raw_ask)."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    scale = price_scale(digits)
    times, bid_i, spread_i = [], [], []
    n = 0
    total = sum(1 for d in range(n_days) if (d0 + dt.timedelta(days=d)).weekday() < 5) * _ST_PER_DAY
    peak = (total * 3) // 5                                          # the peak at 60% of the ticks: the path is NOT symmetric, so a reversal changes the bids too (a symmetric one would hide a missing reversal)
    for d in range(n_days):
        day = d0 + dt.timedelta(days=d)
        if day.weekday() >= 5:
            continue
        for k in range(_ST_PER_DAY):
            times.append(utc_ns(day) + (5 * 60 + k * 25 * 60) * NS_SEC + (123 + k) * MS_NS)
            tri = n if n < peak else 2 * peak - 1 - n
            bid_i.append(100000 + _ST_STEP * tri)
            spread_i.append(10 + n % 3)
            n += 1
    t = np.array(times, dtype=np.int64)
    bi = np.array(bid_i, dtype=np.int64)
    si = np.array(spread_i, dtype=np.int64)
    dec_b = bi.astype(np.float64) / scale
    dec_a = (bi + si).astype(np.float64) / scale
    odd = (np.arange(len(t)) % 2) == 1
    raw_b = np.where(odd, np.nextafter(dec_b, np.inf), dec_b)
    raw_a = np.where(~odd, np.nextafter(dec_a, np.inf), dec_a)
    pq.write_table(pa.Table.from_arrays([pa.array(t.astype("datetime64[ns]")), pa.array(raw_b), pa.array(raw_a)], schema=_tt()._tick_schema()), path, row_group_size=30)
    return t, bi, si, raw_b, raw_a


def _st_fake_raw(req: dict, probe=None) -> dict:
    """A fake engine contract: 48 hours of curves from the world's window start, two closed cycles (+10, +5) and one open one; floating -2 (long) +1 (short) at the end -> income 10 + 5 - 1 = 14."""
    if probe:
        probe(req)
    e0 = int(calendar.timegm(parse_day(req["date_from"]).timetuple()))
    hours = [e0 + 3600 * i for i in range(48)]
    side = lambda fl: {"hour_epoch": hours, "floating_close": [fl] * 48, "floating_min": [fl - 1.0] * 48, "margin_close": [10.0] * 48}   # noqa: E731
    stamp = lambda h: dt.datetime.fromtimestamp(e0 + 3600 * h, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")                          # noqa: E731
    cyc = [{"direction": 1, "levels": 2, "open_time": stamp(1), "close_time": stamp(5), "lifetime_hours": 4.0, "profit": 10.0, "closed": True, "close_reason": "tp"},
           {"direction": -1, "levels": 1, "open_time": stamp(2), "close_time": stamp(7), "lifetime_hours": 5.0, "profit": 5.0, "closed": True, "close_reason": "tp"},
           {"direction": 1, "levels": 3, "open_time": stamp(9), "close_time": None, "lifetime_hours": 39.0, "profit": -3.0, "closed": False, "close_reason": None}]
    return {"hourly_curves": {"long": side(-2.0), "short": side(1.0)}, "cycles": cyc, "stop_out": {"outcome": {"stopped_out": False}}, "tick_count": _ST_N, "peak_memory_mb": 1.0,
            "riskoff_stats": None, "seconds": 0.1, "tick_cache_sha256": None, "metrics": {}}


def self_test() -> int:
    global ensure_stage
    import functools
    import inspect
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    tmp = tempfile.mkdtemp(prefix="t586_selftest_")
    real_stage = ensure_stage
    # the self-test stages synthetic tapes of ~0.0 GB: the 12 GB margin of a REAL run is not what it tests, and a nearly full system drive must not turn it red (the nightly of 17.10 was refused at 9.2 GB free);
    # the refusal itself is tested with the real function in _st_tapes
    ensure_stage = functools.partial(real_stage, min_free_gb=0.0)
    try:
        _st_numerics(check)
        _st_layers(check)
        _st_tapes(check, tmp)
        _st_worlds(check, tmp)
        _st_pool(check, tmp)
        _st_probe(check)
        _st_report(check)
        _st_report_v3(check)
        _st_report_wg(check)
        _st_sets(check, tmp)
        _st_report_ns_ds(check)
        _st_report_edges(check)
        _st_pilot_flow(check)
        _st_tail_reads(check)
        _st_plumbing(check, tmp)
        _st_more(check, tmp)
        _st_mini(check, tmp)
        # the interface of the route is the one run_fixed_pass really has (a signature check, the engine is not started)
        import run_fixed_pass as RFP
        params = inspect.signature(RFP.run_fixed_pass).parameters
        for name in ("date_from", "date_to", "save", "grace_period_days", "require_cache", "cache_dir", "sink", "config_patch", "enable_swap", "force_static"):
            check(name in params, "run_fixed_pass has no parameter %s" % name)
        import t485_reserve as R
        check(DEPOSIT == R.HIST_DEPOSIT, "the deposit %r is not the deposit of run_history %r" % (DEPOSIT, R.HIST_DEPOSIT))
    finally:
        ensure_stage = real_stage
        gc.collect()
        shutil.rmtree(tmp, ignore_errors=True)
    if bad:
        print("t586_null_worlds self-test: %d FAILED" % len(bad))
        for m in bad:
            print("   - " + m)
        return 1
    print("t586_null_worlds self-test: OK")
    return 0


def _st_numerics(check) -> None:
    # kinds and seeds
    check(parse_kind("wp07") == ("wp", 7) and parse_kind("rev") == ("rev", None) and parse_kind("inv2") == ("inv2", None) and parse_kind("c1") == ("c1", None), "parse_kind")
    for badkind in ("wp", "wpx", "reverse", "c2"):
        try:
            parse_kind(badkind)
            check(False, "parse_kind accepted %r" % badkind)
        except ValueError:
            pass
    check(default_seed("wp07") == 7 and default_seed("wp10") == 10 and default_seed("r0") == 0 and wp_name(3) == "wp03", "default_seed / wp_name")
    check(parse_kind("wg07") == ("wg", 7) and default_seed("wg07") == 7 and default_seed("wg10") == 10 and wg_name(3) == "wg03" and parse_kind("wp07") == ("wp", 7), "parse_kind / default_seed / wg_name")
    for badkind in ("wg", "wgx", "wg0a", "wgg1", "wq01"):
        try:
            parse_kind(badkind)
            check(False, "parse_kind accepted %r" % (badkind,))
        except ValueError:
            pass
    # the decimal writer, hand values: 1.10001 -> 110001 points, a double one ulp above the decimal goes back to the decimal, idempotent, a 0.4-point deviation is refused
    x = np.array([1.10001, np.nextafter(1.10002, 2.0), 0.5])
    out = normalize_prices(x, 5)
    check(list(to_ints(x, 5)) == [110001, 110002, 50000] and out[0] == 1.10001 and out[1] == 1.10002 and out[2] == 0.5, "normalize_prices %r" % (out,))
    check(np.array_equal(normalize_prices(out, 5), out), "normalization is not idempotent")
    check(list(to_ints([130.123, 129.999], 3)) == [130123, 129999] and from_ints([130123], 3)[0] == 130.123, "three digits (JPY)")
    try:
        normalize_prices([1.100014], 5)
        check(False, "a price 0.4 point off the grid was accepted")
    except SystemExit:
        pass
    # the writer is the true division: it differs from int * point on part of the integers (so the synthetic tests below discriminate) and equals the decimal literal
    k = np.arange(100000, 102600, dtype=np.int64)
    check(int(np.count_nonzero(from_ints(k, 5) != k.astype(np.float64) * old_point(5))) > 100 and from_ints([125012], 5)[0] == 1.25012 and old_point(5) == 1e-5 and old_point(3) == 1e-3, "decimal writer vs int*point")
    # week layout, hand-counted: a window of 28 days from a Wednesday (weekday 2) is Wed-Sun (fixed), three full weeks, Mon-Tue (fixed)
    check(week_layout(28, 2) == {"first": (0, 5), "weeks": [(5, 12), (12, 19), (19, 26)], "last": (26, 28)}, "week_layout Wed start: %r" % (week_layout(28, 2),))
    check(week_layout(14, 0) == {"first": None, "weeks": [(0, 7), (7, 14)], "last": None}, "week_layout Mon start")
    check(week_layout(3, 6) == {"first": (0, 1), "weeks": [], "last": (1, 3)}, "week_layout Sun start")
    check(week_layout(1, 4) == {"first": (0, 1), "weeks": [], "last": None}, "week_layout one day")
    nd = (parse_day(WINDOW[1]) - parse_day(WINDOW[0])).days
    real = week_layout(nd, parse_day(WINDOW[0]).weekday())
    check(len(real["weeks"]) == 214 and real["first"] == (0, 5) and real["last"] == (1503, 1505) and real["weeks"][0] == (5, 12) and real["weeks"][-1] == (1496, 1503) and nd == 1505,
          "week layout of the real window: %d weeks, first %r last %r" % (len(real["weeks"]), real["first"], real["last"]))
    # permutations: a permutation without replacement, reproducible, seed-dependent; nothing but (seed, n_weeks) goes in
    o1, o2 = block_order(214, 1), block_order(214, 1)
    check(o1 == o2 and sorted(o1) == list(range(214)), "block_order is not a reproducible permutation")
    check(block_order(214, 1) != block_order(214, 2), "two seeds gave the same order")
    check(order_digest([0, 1, 2]) != order_digest([0, 2, 1]) and len(order_digest([0])) == 12, "order_digest")
    # admission, with injected numbers
    check(admit(1, 2, 30.0, 20.0) and not admit(2, 2, 30.0, 20.0) and not admit(0, 2, 25.9, 20.0) and not admit(0, 2, 30.0, 11.9) and admit(0, 2, 26.0, 12.0), "admit")
    # conversion scale: USDJPY quoted 130 at the real start and 156 at the world's start -> the world's dollars are smaller by 130/156; restated: x 156/130 = 1.2
    check(abs(scale_from_rates(130.0, 156.0, True) - 1.2) < 1e-12 and abs(scale_from_rates(0.5, 0.6, False) - 0.5 / 0.6) < 1e-12 and scale_from_rates(None, 1.0, True) == 1.0, "scale_from_rates")
    # conversion modes by leg: the facts as read from the real specs (USD profit none, own tape self, a pair flat)
    f_usd = {"conv_symbol": None, "self_conv": False, "needs_pair": False}
    f_self = {"conv_symbol": "USDJPY", "self_conv": True, "needs_pair": False}
    f_pair = {"conv_symbol": "USDCAD", "self_conv": False, "needs_pair": True}
    check([default_conv_mode(f) for f in (f_usd, f_self, f_pair)] == ["none", "self", "flat"], "default_conv_mode")
    check(resolve_conv_mode(f_pair, "mirror") == "mirror" and resolve_conv_mode(f_pair, None) == "flat" and resolve_conv_mode(f_self, "mirror") == "self" and resolve_conv_mode(f_usd, "same") == "none", "resolve_conv_mode")
    # the guards
    try:
        scratch_guard("C:\\x")
        check(os.name != "nt", "scratch on C: accepted")
    except SystemExit:
        pass
    check(scratch_guard(SCRATCH) == SCRATCH or os.name != "nt", "scratch_guard refused the scratch root")
    try:
        isolated_cache_guard(os.path.join(MAIN_CACHE, "sub"), MAIN_CACHE)
        check(False, "a cache dir inside the main cache was accepted")
    except SystemExit:
        pass
    try:
        isolated_cache_guard(None)
        check(False, "cache_dir None accepted for a synthetic world")
    except SystemExit:
        pass
    check(free_ram_gb() > 0.5 and free_disk_gb(tempfile.gettempdir()) > 0.1, "free_ram_gb / free_disk_gb")
    # the OS fallback of the RAM reading is alive too (ctypes on Windows, /proc/meminfo on Linux)
    if os.name == "nt":
        class _M(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("a", "b", "c", "d", "e", "f", "g")]
        m = _M()
        m.dwLength = ctypes.sizeof(_M)
        check(bool(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))) and m.b > 0, "GlobalMemoryStatusEx")
    # the plan numbers, hand-computed: 130M ticks -> engine 130e6/0.4e6 s = 5.4167 min; a world is 33.3 B/tick = 4.03 GB; the real tape adds nothing on disk
    e = estimate_world(130e6, "r0", "flat")
    check(abs(e["engine_min"] - 5.4167) < 0.01 and abs(e["disk_gb"] - 130e6 * 33.3 / 2 ** 30) < 1e-6 and estimate_world(130e6, "real")["disk_gb"] == 0.0, "estimate_world %r" % e)
    check(estimate_world(130e6, "r0", "mirror", 100e6)["disk_gb"] > e["disk_gb"] and e["lo_min"] < e["typ_min"] < e["hi_min"], "estimate_world mirror / spread")
    # the command line of a world and the pilot's kind lists
    cmd = world_command("NZDUSD", "wp03", 5, WINDOW, False, "mirror", True)
    check(cmd[4:] == [os.path.abspath(__file__), "--one", "NZDUSD", "wp03", "--window", "2022-06-01", "2026-07-15", "--seed", "5", "--no-normalize", "--conv", "mirror", "--keep-sidecars"], "world_command %r" % (cmd,))
    check(pilot_kinds(2) == ["real", "r0", "c0", "rev", "inv", "wp01", "wp02"] and pilot_kinds(1, True) == ["real", "r0", "c0", "c1", "rev", "inv", "wp01"], "pilot_kinds")
    check(pilot_kinds(1, False, 2) == ["real", "r0", "c0", "rev", "inv", "wp01", "wg01", "wg02"] and pilot_kinds(0, True, 1) == ["real", "r0", "c0", "c1", "rev", "inv", "wg01"], "pilot_kinds with wg")
    check(pilot_kinds(0, False, 0, 2, True) == ["real", "r0", "c0", "rev", "inv", "ds01", "ds02", "r0_ns", "c0_ns", "rev_ns", "inv_ns"] and pilot_kinds(0, False, 0, 0, False) == ["real", "r0", "c0", "rev", "inv"], "pilot_kinds with ds and the swap-off kinds")
    check(identity_of("L", "wg03", 3, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1})["seed"] == 3 and identity_of("L", "r0", 3, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1})["seed"] == 0, "identity_of seeds")
    check(identity_of("L", "wg03", 3, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1})["champion"] == ["C", "abcdefgh"], "identity_of keeps the first 8 characters of the run id")
    check(parse_kind("ds07") == ("ds", 7) and default_seed("ds07") == 7 and ds_name(3) == "ds03" and parse_kind("r0_ns") == ("r0", None) and parse_kind("rev_ns") == ("rev", None) and default_seed("r0_ns") == 0, "parse_kind / default_seed for ds and the swap-off kinds")
    check(swap_on("r0") and swap_on("wp01") and swap_on("ds01") and not any(swap_on(k) for k in SWAP_OFF_KINDS) and len(SWAP_OFF_KINDS) == 4, "swap_on")
    for badkind in ("ds", "dsx", "ds0a", "wp01_ns", "c1_ns", "real_ns", "r0_ns2", "ns", "_ns"):
        try:
            parse_kind(badkind)
            check(False, "parse_kind accepted %r" % (badkind,))
        except ValueError:
            pass
    check(identity_of("L", "ds03", 3, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1})["seed"] == 3 and identity_of("L", "r0_ns", 0, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1})["kind"] == "r0_ns", "identity_of for ds and the swap-off kinds")
    g1 = day_order([[0, 1, 2], [3, 4]], 1)
    check(sorted(g1[:3]) == [0, 1, 2] and sorted(g1[3:]) == [3, 4] and g1 == day_order([[0, 1, 2], [3, 4]], 1) and len({tuple(day_order([[0, 1, 2, 3, 4]], s_)) for s_ in range(1, 9)}) >= 2 and day_order([], 1) == [], "day_order is a permutation inside each group, reproducible, seed-dependent: %r" % (g1,))
    import heavy_gate
    check(heavy_gate.classify("python.exe", " ".join(cmd)) == "t586_null_worlds", "the heavy gate does not see a --one world as heavy (%r)" % (heavy_gate.classify("python.exe", " ".join(cmd)),))
    # the records path: default suffix none, raw and an explicit conversion mode get their own
    p0 = record_path("R", "EURCAD", "wp01", WINDOW, True, None)
    check(os.path.basename(p0) == "EURCAD_wp01.json.gz" and os.path.basename(record_path("R", "EURCAD", "wp01", WINDOW, False, "mirror")) == "EURCAD_wp01_raw_conv-mirror.json.gz"
          and os.path.basename(os.path.dirname(record_path("R", "EURCAD", "r0", MINI_WINDOW))) == "mini", "record_path")


def _st_layers(check) -> None:
    """The three layers on hand-made blocks: the week mover (wp, c1), the re-dating (c0, rev) and the mirror (inv)."""
    digits = 5
    scale = 1e5
    base = utc_ns(dt.datetime(2022, 6, 1))                              # day 0 is a Wednesday

    def blk(day_hours, bids, spreads):
        t = np.array([base + d * NS_DAY + h * 3600 * NS_SEC for d, h in day_hours], dtype=np.int64)
        b = np.array(bids, dtype=np.int64)
        return t, b.astype(np.float64) / scale, (b + np.array(spreads, dtype=np.int64)).astype(np.float64) / scale

    data = {(0, 5): blk([(0, 1), (1, 2)], [100, 105], [10, 11]),                              # the first partial block (Wed-Sun): fixed
            (5, 12): blk([(5, 1), (6, 1), (9, 5)], [90, 95, 80], [14, 15, 16]),               # week A
            (12, 19): blk([(12, 1), (16, 2)], [200, 210], [17, 18]),                          # week B
            (19, 26): blk([(19, 3), (20, 1)], [50, 60], [12, 13]),                            # week C
            (26, 28): blk([(26, 4)], [300], [19])}                                            # the last partial block (Mon-Tue): fixed
    layout = week_layout(28, 2)
    check(layout["first"] == (0, 5) and layout["weeks"] == [(5, 12), (12, 19), (19, 26)] and layout["last"] == (26, 28), "stub layout")

    def run(order):
        st = new_week_stats()
        got = list(move_weeks(lambda s, e: data[(s, e)], layout, order, digits, st))
        t = np.concatenate([g[0] for g in got])
        b = to_ints(np.concatenate([g[1] for g in got]), digits)
        a = to_ints(np.concatenate([g[2] for g in got]), digits)
        return t, b, a, st

    # hand-computed, slots receive weeks [C, A, B] (order 2,0,1): C moves -14 days, A +7, B +7; prices: C shifts +55 (105 - 50), A +25 (115 - 90), B -95 (105 - 200), the last block -185 (115 - 300)
    t, b, a, st = run([2, 0, 1])
    check(list(b) == [100, 105, 105, 115, 115, 120, 105, 105, 115, 115], "wp prices %r" % (list(b),))
    check(list(a - b) == [10, 11, 12, 13, 14, 15, 16, 17, 18, 19], "the spread of every tick is kept: %r" % (list(a - b),))
    want_t = [base + d * NS_DAY + h * 3600 * NS_SEC for d, h in [(0, 1), (1, 2), (5, 3), (6, 1), (12, 1), (13, 1), (16, 5), (19, 1), (23, 2), (26, 4)]]
    check(list(t) == want_t, "wp timestamps %r" % (list((t - base) // (3600 * NS_SEC)),))
    check(st["price_shifts"] == [0, 55, 25, -95, -185] and st["week_shift_days"] == [0, -14, 7, 7, 0] and st["joints"] == 4 and st["joint_mismatch_max"] == 0 and st["max_abs_shift"] == 185
          and st["min_price_points"] == 100 and st["block_ticks"] == [2, 2, 3, 2, 1], "wp stats %r" % (st,))
    src_t = np.concatenate([data[(0, 5)][0], data[(19, 26)][0], data[(5, 12)][0], data[(12, 19)][0], data[(26, 28)][0]])
    check(bool(((t - src_t) % NS_WEEK == 0).all()) and bool((t % NS_DAY == src_t % NS_DAY).all()), "every tick moved by a whole number of weeks (clock and weekday untouched)")
    # identity order (c1): timestamps are the source's, only the weekend gaps are removed: A +15 (105 - 90), B -105 (95 - 200), C +55 (105 - 50), last -185 (115 - 300)
    t1, b1, a1, st1 = run([0, 1, 2])
    check(list(b1) == [100, 105, 105, 110, 95, 95, 105, 105, 115, 115] and list(st1["price_shifts"]) == [0, 15, -105, 55, -185] and st1["week_shift_days"] == [0, 0, 0, 0, 0], "c1 prices %r shifts %r" % (list(b1), st1["price_shifts"]))
    check(np.array_equal(t1, np.concatenate([data[k][0] for k in sorted(data)])), "c1 timestamps are the source's")
    # the positive-price guard: a shift that brings a price to 0 or below raises
    low_layout = {"first": (0, 5), "weeks": [(5, 12)], "last": None}
    for week_bids in ([5000, 10], [100, 4800]):
        low = {(0, 5): blk([(0, 1)], [100], [10]), (5, 12): blk([(5, 1), (6, 1)], week_bids, [10, 10])}
        try:
            list(move_weeks(lambda s, e: low[(s, e)], low_layout, [0], digits, new_week_stats()))
            check(week_bids == [100, 4800], "a shifted price <= 0 was accepted for %r" % (week_bids,))      # [100, 4800] shifts by 0 and is fine
        except ValueError:
            check(week_bids == [5000, 10], "a good week was refused: %r" % (week_bids,))
    zero = {(0, 5): blk([(0, 1)], [100], [10]), (5, 12): blk([(5, 1), (6, 1)], [1000, 900], [10, 10])}      # shift -900 -> prices 100, 0: exactly zero must raise
    try:
        list(move_weeks(lambda s, e: zero[(s, e)], low_layout, [0], digits, new_week_stats()))
        check(False, "a price of exactly 0 was accepted")
    except ValueError:
        pass
    # no shift at all when the seams already meet (a flat price): the repair did not fire, and the stats must say so (the judged mini-run reads max_abs_shift > 0 as "the repair fired")
    flat = {k: blk([(k[0], 1)], [100], [10]) for k in ((0, 5), (5, 12), (12, 19), (19, 26), (26, 28))}
    stf = new_week_stats()
    list(move_weeks(lambda s, e: flat[(s, e)], layout, [1, 2, 0], digits, stf))
    check(stf["max_abs_shift"] == 0 and stf["joints"] == 4 and stf["price_shifts"] == [0, 0, 0, 0, 0] and stf["joint_mismatch_max"] == 0 and stf["min_price_points"] == 100, "flat seams: %r" % (stf,))
    # an empty week is skipped and counted; no first block when the window starts on a Monday
    emp = dict(data)
    emp[(12, 19)] = (np.empty(0, np.int64), np.empty(0), np.empty(0))
    st2 = new_week_stats()
    got = list(move_weeks(lambda s, e: emp[(s, e)], layout, [0, 1, 2], digits, st2))
    check(len(got) == 4 and st2["blocks_empty"] == 1, "empty week %r" % (st2,))
    # the re-dating layer, hand-computed: chunks at 100-102 s, 3700-3701 s (an hour later: the gap is capped) and 3705-3710 s (a gap of 4 s: it must survive across the chunk boundary, the cap hides nothing there).
    # forward: deltas 0 1 1 | 1800(capped) 1 | 4 5 -> 0, 1, 2, 1802, 1803, 1807, 1812 s from the anchor
    # reversed (chunks walked backwards, each reversed): 3710 3705 | 3701 3700 | 102 101 100 -> deltas 0 5 | 4 1 | 1800(capped) 1 1 -> 0, 5, 9, 10, 1810, 1811, 1812 s, the pairs reversed
    anchor = utc_ns(parse_day(ANCHOR))
    c1_ = (np.array([100, 101, 102], dtype=np.int64) * NS_SEC, np.array([1.0, 2.0, 3.0]), np.array([1.1, 2.1, 3.1]))
    c2_ = (np.array([3700, 3701], dtype=np.int64) * NS_SEC, np.array([4.0, 5.0]), np.array([4.1, 5.1]))
    c3_ = (np.array([3705, 3710], dtype=np.int64) * NS_SEC, np.array([6.0, 7.0]), np.array([6.1, 7.1]))
    st3 = {}
    fw = list(redate([lambda: c1_, lambda: c2_, lambda: c3_], False, anchor, int(MAX_GAP_SEC * NS_SEC), st3))
    check(list((np.concatenate([g[0] for g in fw]) - anchor) // NS_SEC) == [0, 1, 2, 1802, 1803, 1807, 1812] and list(np.concatenate([g[1] for g in fw])) == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0], "redate forward")
    rv = list(redate([lambda: c1_, lambda: c2_, lambda: c3_], True, anchor, int(MAX_GAP_SEC * NS_SEC), st3))
    check(list((np.concatenate([g[0] for g in rv]) - anchor) // NS_SEC) == [0, 5, 9, 10, 1810, 1811, 1812] and list(np.concatenate([g[1] for g in rv])) == [7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0]
          and list(np.concatenate([g[2] for g in rv])) == [7.1, 6.1, 5.1, 4.1, 3.1, 2.1, 1.1] and st3["capped_gaps"] == 1, "redate reversed %r" % (st3,))
    # the mirror, hand-computed: bids [100, 110, 105], spreads [10, 12, 11] -> asks [110, 122, 116], S = 100 + 110 = 210 -> bid' = 210 - ask = [100, 88, 94], ask' = 210 - bid = [110, 100, 105]; twice is the identity
    mt = np.array([1, 2, 3], dtype=np.int64)
    mb = np.array([100, 110, 105], dtype=np.int64)
    ms = np.array([10, 12, 11], dtype=np.int64)
    chunk = (mt, from_ints(mb, digits), from_ints(mb + ms, digits))
    once = list(invert_chunks([chunk], digits))
    check(list(to_ints(once[0][1], digits)) == [100, 88, 94] and list(to_ints(once[0][2], digits)) == [110, 100, 105] and np.array_equal(once[0][0], mt), "mirror once")
    twice = list(invert_chunks(once, digits))
    check(np.array_equal(twice[0][1], chunk[1]) and np.array_equal(twice[0][2], chunk[2]), "mirror twice is not the identity")
    try:
        list(invert_chunks([(mt[:2], from_ints([100, 400], digits), from_ints([110, 410], digits))], digits))
        check(False, "a mirror to a negative price was accepted")
    except ValueError:
        pass


def _st_tapes(check, tmp: str) -> None:
    tt, tc, bb = _tt(), _tc(), _bb()
    import pandas as pd
    digits, pip, scale = 5, 1e-4, 1e5
    d0, d1 = dt.datetime(2022, 6, 1), dt.datetime(2022, 6, 29)
    window = (day_str(d0), day_str(d1))
    src = os.path.join(tmp, "src_AAAUSD.parquet")
    t_src, bid_i, spr_i, raw_b, raw_a = _st_make_source(src, digits, d0, 28)
    n = len(t_src)
    check(n == _ST_N, "synthetic source has %d ticks, expected %d" % (n, _ST_N))
    dec_b = bid_i.astype(np.float64) / scale
    dec_a = (bid_i + spr_i).astype(np.float64) / scale
    # row-group skipping: a narrow window keeps fewer groups than the file has
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(src)
    keep = row_groups_for(pf, utc_ns(dt.datetime(2022, 6, 13)), utc_ns(dt.datetime(2022, 6, 20)))
    check(0 < len(keep) < pf.metadata.num_row_groups, "row_groups_for kept %d of %d groups" % (len(keep), pf.metadata.num_row_groups))
    # the staging: ticks, the rewritten counts (the odd bids and the even asks are one ulp off the decimal: half of the ticks each), the layout
    sd = os.path.join(tmp, "stage")
    meta = stage_days(src, d0, d1, sd, digits, True, log=lambda m: None)
    check(meta["ticks"] == _ST_N and meta["rewritten_bid"] == _ST_N // 2 and meta["rewritten_ask"] == _ST_N // 2 and meta["max_dev_points"] < 1e-3 and meta["digits"] == 5, "stage meta %r" % {k: meta[k] for k in ("ticks", "rewritten_bid", "rewritten_ask", "max_dev_points")})
    op_ = old_point(digits)
    eq_b = sum(1 for r_, k_ in zip(raw_b, bid_i) if r_ == float(k_) * op_)
    eq_a = sum(1 for r_, k_ in zip(raw_a, bid_i + spr_i) if r_ == float(k_) * op_)
    check(meta["min_bid_i"] == int(bid_i.min()) and meta["max_ask_i"] == int((bid_i + spr_i).max()) and meta["eq_product_bid"] == eq_b and meta["eq_product_ask"] == eq_a, "stage extremes / k*point counts %r" % ((meta["min_bid_i"], meta["max_ask_i"], meta["eq_product_bid"], eq_b),))
    want_days = [0, 1, 2] + list(range(5, 10)) + list(range(12, 17)) + list(range(19, 24)) + [26, 27]
    check(meta["nonempty_days"] == want_days and meta["n_days"] == 28 and meta["weekday0"] == 2, "nonempty days %r" % (meta["nonempty_days"],))
    days = bb.StagedDays(sd)
    cnt = [len(days(d)[0]) for d in range(28)]
    check(sum(cnt) == _ST_N and all(cnt[d] == _ST_PER_DAY for d in want_days) and all(cnt[d] == 0 for d in range(28) if d not in want_days), "ticks per day %r" % (cnt,))
    t_all = np.concatenate([days(d)[0] for d in meta["nonempty_days"]])
    b_all = np.concatenate([days(d)[1] for d in meta["nonempty_days"]])
    a_all = np.concatenate([days(d)[2] for d in meta["nonempty_days"]])
    check(np.array_equal(t_all, t_src) and np.array_equal(b_all, dec_b) and np.array_equal(a_all, dec_a), "the staged days are not the decimal-normalized source")
    check(meta["first"][1:] == [dec_b[0], dec_a[0]] and meta["source_sha256"] and meta["source_size"] == os.path.getsize(src), "stage first quote / sha")
    sd_raw = os.path.join(tmp, "stage_raw")
    meta_raw = stage_days(src, d0, d1, sd_raw, digits, False, log=lambda m: None)
    got_raw = np.concatenate([bb.StagedDays(sd_raw)(d)[1] for d in meta_raw["nonempty_days"]])
    check(np.array_equal(got_raw, raw_b) and not np.array_equal(got_raw, b_all) and meta_raw["rewritten_bid"] == _ST_N // 2, "the raw staging must keep the raw doubles")
    # strict t < date_to: ticks at 06-01 00:05, 06-02 00:00:00.000 exactly, 06-02 00:05
    edge = os.path.join(tmp, "edge.parquet")
    import pyarrow as pa
    te = np.array([utc_ns(dt.datetime(2022, 6, 1)), utc_ns(dt.datetime(2022, 6, 1)) + 300 * NS_SEC, utc_ns(dt.datetime(2022, 6, 2)), utc_ns(dt.datetime(2022, 6, 2)) + 300 * NS_SEC], dtype=np.int64)
    pq.write_table(pa.Table.from_arrays([pa.array(te.astype("datetime64[ns]")), pa.array([1.0, 1.0, 1.0, 1.0]), pa.array([1.0001, 1.0001, 1.0001, 1.0001])], schema=tt._tick_schema()), edge)
    m_edge = stage_days(edge, dt.datetime(2022, 6, 1), dt.datetime(2022, 6, 2), os.path.join(tmp, "stage_edge1"), digits, True, log=lambda m: None)
    m_edge2 = stage_days(edge, dt.datetime(2022, 6, 1), dt.datetime(2022, 6, 3), os.path.join(tmp, "stage_edge2"), digits, True, log=lambda m: None)
    check(m_edge["ticks"] == 2 and m_edge2["ticks"] == 4, "date_from <= t < date_to filter (ticks exactly on both borders): %d and %d ticks" % (m_edge["ticks"], m_edge2["ticks"]))
    # the row-group statistics: four groups of ten seconds; a group is kept while it can hold a tick of [lo, hi) with one second of slack on each side
    gp = os.path.join(tmp, "groups.parquet")
    pq.write_table(pa.table({"time": pa.array((np.arange(40, dtype=np.int64) * NS_SEC).astype("datetime64[ns]")), "bid": np.ones(40), "ask": np.ones(40)}), gp, row_group_size=10)
    pgf = pq.ParquetFile(gp)
    check(row_groups_for(pgf, 19 * NS_SEC, 28 * NS_SEC) == [1, 2] and row_groups_for(pgf, 20 * NS_SEC, 21 * NS_SEC) == [1, 2] and row_groups_for(pgf, 0, 100 * NS_SEC) == [0, 1, 2, 3], "row_groups_for on four 10-second groups")
    # ensure_stage: built once, a second call returns the same stage without staging again
    main_cache = os.path.join(tmp, "main_cache")
    os.makedirs(main_cache)
    shutil.copy2(src, tc._cache_path("AAAUSD", d0, d1, main_cache))
    scr = os.path.join(tmp, "scratch")
    facts = {"leg": "AAAUSD", "point": 1e-5, "pip": pip, "digits": 5, "profit_ccy": "USD", "conv_symbol": None, "conv_inverse": False, "self_conv": False, "needs_pair": False}
    sd1, m1_ = ensure_stage("AAAUSD", window, True, facts, scr, main_cache, log=lambda m: None, min_free_gb=0.0)
    sd2, m2_ = ensure_stage("AAAUSD", window, True, facts, scr, main_cache, log=lambda m: None, min_free_gb=0.0)
    check(sd1 == sd2 and m1_["staged_at"] == m2_["staged_at"] and m1_["ticks"] == _ST_N and not os.path.exists(sd1 + ".lock"), "ensure_stage twice")
    # the margin of a real run: the REAL function (the self-test runs with the margin lifted) refuses when the scratch volume cannot keep the margin free, and leaves no lock behind
    try:
        getattr(ensure_stage, "func", ensure_stage)("AAAUSD", window, False, facts, scr, main_cache, log=lambda m: None, min_free_gb=1e9)
        check(False, "ensure_stage did not refuse a margin that no volume can keep")
    except SystemExit as e_ref:
        check("REFUSED: staging AAAUSD" in str(e_ref) and "must stay free" in str(e_ref) and not os.path.exists(stage_dir_for("AAAUSD", window, False, scr) + ".lock"), "ensure_stage refusal %r" % (str(e_ref)[:140],))
    # the worlds: tick counts, the price paths, the windows
    src_meta = {"source_symbol": "AAAUSD", "source_window": list(window), "source_file": "x", "source_sha256": "y", "normalized": True}
    caches = {k: os.path.join(tmp, "w_" + k) for k in ("r0", "c0", "c1", "wp", "rev", "inv", "wp_b")}
    info = {}
    for key, kind, seed in (("r0", "r0", 0), ("c0", "c0", 0), ("c1", "c1", 0), ("wp", "wp03", 3), ("rev", "rev", 0), ("inv", "inv", 0)):
        info[key] = build_symbol_tape("AAAUSD", kind, seed, window, sd1, m1_, digits, pip, caches[key], src_meta)
        check(info[key]["ticks"] == _ST_N, "%s wrote %d ticks" % (kind, info[key]["ticks"]))

    def tape(key):
        w = (dt.datetime.fromisoformat(info[key]["window"][0]), dt.datetime.fromisoformat(info[key]["window"][1]))
        return pd.read_parquet(tc._cache_path("AAAUSD", w[0], w[1], caches[key])), w

    r0, w_r0 = tape("r0")
    check(info["r0"]["first"] == [dec_b[0], dec_a[0]] and info["r0"]["last"] == [dec_b[-1], dec_a[-1]] and info["r0"]["first_ns"] == int(t_src[0]) and info["r0"]["last_ns"] == int(t_src[-1]), "the first / last quote and time of the written tape %r %r" % (info["r0"]["first"], info["r0"]["last"]))
    check(stage_dir_for("L", ("2022-06-01", "2026-07-15"), True, "S") != stage_dir_for("L", ("2025-07-01", "2026-07-15"), True, "S") and stage_dir_for("L", ("2022-06-01", "2026-07-15"), True, "S") != stage_dir_for("L", ("2022-06-01", "2026-07-15"), False, "S")
          and stage_dir_for("L", ("2022-06-01", "2026-07-15"), True, "S") != stage_dir_for("M", ("2022-06-01", "2026-07-15"), True, "S"), "stage_dir_for must tell legs, windows and normalization apart")
    tr0 = r0["time"].values.astype("datetime64[ns]").astype(np.int64)
    check(w_r0 == (d0, d1) and np.array_equal(r0["bid"].to_numpy(), dec_b) and np.array_equal(r0["ask"].to_numpy(), dec_a) and np.array_equal(tr0, t_src), "r0 is not the decimal-normalized source on the true calendar")
    check(bool(np.any(r0["bid"].to_numpy() != bid_i * old_point(digits))), "the synthetic prices do not discriminate the decimal writer from int*point")
    # c0: the price path of r0 bit for bit (digest), only the calendar differs; no Sat/Sun; the first tick on the anchor; the oracle is the unchunked WeekdayTimeline over the whole tape
    anchor = parse_day(ANCHOR)
    c0, w_c0 = tape("c0")
    tc0 = c0["time"].values.astype("datetime64[ns]").astype(np.int64)
    oracle = tt.WeekdayTimeline(utc_ns(anchor), int(MAX_GAP_SEC * NS_SEC)).lay(np.concatenate(([0], np.diff(t_src))).astype(np.int64))
    check(info["c0"]["price_sha"] == info["r0"]["price_sha"] and np.array_equal(c0["bid"].to_numpy(), b_all), "c0 does not keep the price path of r0")
    check(np.array_equal(tc0, oracle) and tc0[0] == utc_ns(anchor) and w_c0[0] == anchor and bool((tt.weekday_of_ns(tc0) < 5).all()) and not np.array_equal(tc0, t_src), "c0 calendar differs from the unchunked WeekdayTimeline")
    # rev: the oracle is tape_transforms.reverse_tape (pure, in memory): same laid times, same reversed pairs
    rv, w_rv = tape("rev")
    ref = tt.reverse_tape(pd.DataFrame({"time": t_src.astype("datetime64[ns]"), "bid": dec_b, "ask": dec_a}), anchor, MAX_GAP_SEC)
    check(np.array_equal(rv["time"].values, ref["time"].values) and np.array_equal(rv["bid"].to_numpy(), ref["bid"].to_numpy()) and np.array_equal(rv["ask"].to_numpy(), ref["ask"].to_numpy())
          and np.array_equal(rv["bid"].to_numpy(), dec_b[::-1]) and w_rv[0] == anchor, "rev differs from tape_transforms.reverse_tape")

    def day_after(last_ns):                                          # numpy dates: independent of the epoch constant of ns_to_dt
        d_ = np.datetime64(int(last_ns), "ns").astype("datetime64[D]") + np.timedelta64(1, "D")
        return dt.datetime.combine(d_.astype(dt.datetime), dt.time())
    check(w_c0[1] == day_after(tc0[-1]) and w_rv[1] == day_after(rv["time"].values.astype("datetime64[ns]").astype(np.int64)[-1]) and ns_to_dt(0) == dt.datetime(1970, 1, 1) and ns_to_dt(NS_DAY * 365) == dt.datetime(1971, 1, 1),
          "a re-dated world ends on the day AFTER its last laid tick: c0 %r rev %r" % (w_c0[1], w_rv[1]))
    # inv: hand values. S = 100000 + 100010 = 200010; tick 1 (tri 1, step 3, spread 11): bid 100003, ask 100014 -> bid' = 200010 - 100014 = 99996, ask' = 200010 - 100003 = 100007; the decimal writer: exactly 99996 / 1e5
    iv, w_iv = tape("inv")
    check(round(iv["bid"].iloc[1] * scale) == 99996 and iv["bid"].iloc[1] == 99996 / scale and iv["ask"].iloc[1] == 100007 / scale and iv["bid"].iloc[0] == dec_b[0] and w_iv == (d0, d1), "inv hand values")
    check(np.array_equal(iv["time"].values.astype("datetime64[ns]").astype(np.int64), t_src) and np.array_equal(np.rint((iv["ask"] - iv["bid"]).to_numpy() * scale).astype(np.int64), spr_i), "inv keeps the timestamps and the spread")
    # c1: identity order WITH repair. The triangle price steps +3 up to the peak (tick 480) and -3 after, and every joint (ticks 120, 320 up; 520, 720 down) sits on a step, so the shifts per block are hand-known: 0, -3, -6, -3, 0 points; the timestamps are r0's
    c1, w_c1 = tape("c1")
    shifts = np.repeat([0, -3, -6, -3, 0], _ST_BLOCKS)
    bc = np.rint(c1["bid"].to_numpy() * scale).astype(np.int64)
    ac = np.rint(c1["ask"].to_numpy() * scale).astype(np.int64)
    ends = np.cumsum(_ST_BLOCKS)
    check(np.array_equal(bc, bid_i + shifts) and np.array_equal(c1["time"].values.astype("datetime64[ns]").astype(np.int64), t_src) and w_c1 == (d0, d1), "c1 bids / timestamps")
    check(all(bc[e] == bc[e - 1] for e in ends[:-1]) and np.array_equal(ac - bc, spr_i) and np.array_equal(c1["bid"].to_numpy(), bc.astype(np.float64) / scale), "c1 seam equality / spread / decimal writer")
    check(info["c1"]["order"]["price_shifts"] == [0, -3, -6, -3, 0] and info["c1"]["layer"]["joints"] == 4 and info["c1"]["layer"]["joint_mismatch_max"] == 0 and info["c1"]["time_sha"] == info["r0"]["time_sha"], "c1 stats %r" % (info["c1"]["layer"],))
    # wp: a permutation of the 3 full weeks, the edge blocks fixed in place, every tick moved by whole weeks, seams repaired, spreads kept, the real window; the same seed gives the same order for another symbol
    wpd, w_wp = tape("wp")
    twp = wpd["time"].values.astype("datetime64[ns]").astype(np.int64)
    order = info["wp"]["order"]["order"]
    fb, wk, lb = _ST_BLOCKS[0], _ST_BLOCKS[1], _ST_BLOCKS[-1]
    parts = [t_src[:fb]] + [t_src[fb + wk * w:fb + wk * (w + 1)] for w in order] + [t_src[-lb:]]
    src_laid = np.concatenate(parts)
    check(sorted(order) == [0, 1, 2] and info["wp"]["order"]["n_weeks"] == 3 and w_wp == (d0, d1) and info["wp"]["window"] == info["r0"]["window"], "wp order %r / window" % (order,))
    check(np.array_equal(twp[:fb], t_src[:fb]) and np.array_equal(twp[-lb:], t_src[-lb:]) and bool(((twp - src_laid) % NS_WEEK == 0).all()) and bool((np.diff(twp) >= 0).all()) and bool((tt.weekday_of_ns(twp) == tt.weekday_of_ns(src_laid)).all())
          and bool((twp % NS_DAY == src_laid % NS_DAY).all()), "wp timestamps: edge blocks fixed, whole-week shifts, weekday and clock kept")
    check(info["wp"]["order"]["week_shift_days"] == [0] + [(s - w) * 7 for s, w in enumerate(order)] + [0], "wp week_shift_days %r" % (info["wp"]["order"]["week_shift_days"],))
    bw = np.rint(wpd["bid"].to_numpy() * scale).astype(np.int64)
    aw = np.rint(wpd["ask"].to_numpy() * scale).astype(np.int64)
    bounds = np.cumsum(info["wp"]["layer"]["block_ticks"])
    exp_spread = np.concatenate([spr_i[:fb]] + [spr_i[fb + wk * w:fb + wk * (w + 1)] for w in order] + [spr_i[-lb:]])
    check(info["wp"]["layer"]["block_ticks"] == _ST_BLOCKS and all(bw[e] == bw[e - 1] for e in bounds[:-1]) and np.array_equal(aw - bw, exp_spread), "wp seam equality / spread preservation")
    check(bool(np.all(wpd["bid"].to_numpy() == bw.astype(np.float64) / scale)) and info["wp"]["price_sha"] != info["r0"]["price_sha"] and sum(_ST_BLOCKS) == _ST_N, "wp decimal writer / path")
    info["wp_b"] = build_symbol_tape("BBBUSD", "wp03", 3, window, sd1, m1_, digits, pip, caches["wp_b"], src_meta)
    check(info["wp_b"]["order"]["order"] == order and info["wp_b"]["order"]["digest"] == info["wp"]["order"]["digest"], "the same seed gave another order for another symbol")
    check(len({tuple(block_order(3, s_)) for s_ in range(1, 9)}) >= 2, "eight seeds gave one and the same order of three weeks")
    # wg: the SAME order as wp03 (same seed), but every block keeps the gap it had to its SOURCE predecessor, so the net move of the tape equals the source's and each joint shows the real gap
    caches["wg"] = os.path.join(tmp, "w_wg")
    info["wg"] = build_symbol_tape("AAAUSD", "wg03", 3, window, sd1, m1_, digits, pip, caches["wg"], src_meta)
    wgd, w_wg = tape("wg")
    check(info["wg"]["ticks"] == _ST_N and info["wg"]["order"]["order"] == order and info["wg"]["order"]["digest"] == info["wp"]["order"]["digest"] and w_wg == (d0, d1), "wg03 has the order of wp03 and the real window")
    bgw = np.rint(wgd["bid"].to_numpy() * scale).astype(np.int64)
    agw = np.rint(wgd["ask"].to_numpy() * scale).astype(np.int64)
    src_blocks = [(0, fb)] + [(fb + wk * w_, fb + wk * (w_ + 1)) for w_ in range(3)] + [(_ST_N - lb, _ST_N)]
    laid_ids = [0] + [1 + w_ for w_ in order] + [4]
    pred_of = {1: 0, 2: 1, 3: 2, 4: 3}                               # laid block id -> the block that preceded it in the SOURCE
    out_b, gaps_exp, last_w = [], [], None
    for blk_id in laid_ids:
        s_, e_ = src_blocks[blk_id]
        seg = bid_i[s_:e_].astype(np.int64)
        tail_src = None if blk_id == 0 else int(bid_i[src_blocks[pred_of[blk_id]][1] - 1])
        sh = 0 if last_w is None else last_w - tail_src
        if last_w is not None:
            gaps_exp.append(int(bid_i[s_]) - tail_src)
        out_b.append(seg + sh)
        last_w = int(out_b[-1][-1])
    check(np.array_equal(bgw, np.concatenate(out_b)) and np.array_equal(agw - bgw, exp_spread) and np.array_equal(bgw[:fb], bid_i[:fb]), "wg bids are the source blocks shifted by (last written bid - source tail of the block's predecessor)")
    check(info["wg"]["layer"]["gaps"] == gaps_exp and int(bgw[-1] - bgw[0]) == int(bid_i[-1] - bid_i[0]) and info["wg"]["layer"]["joints"] == 4, "wg: the joint gaps %r are the real gaps %r and the net move equals the source's" % (info["wg"]["layer"]["gaps"], gaps_exp))
    check(info["wg"]["price_sha"] != info["wp"]["price_sha"] and info["wg"]["time_sha"] == info["wp"]["time_sha"], "wg and wp differ in prices only (same order, same timestamps)")
    # wg with the IDENTITY order is the source itself: no shift anywhere, the gaps are the source's tick-to-tick steps at the block borders
    lay_ = week_layout(int(meta["n_days"]), d0.weekday())
    st_id = new_week_stats()
    got_id = list(move_weeks(lambda s_, e_: load_block(days, s_, e_), lay_, list(range(len(lay_["weeks"]))), digits, st_id, carry_gaps=True))
    gt = np.concatenate([g[0] for g in got_id])
    gb = np.concatenate([g[1] for g in got_id])
    ga = np.concatenate([g[2] for g in got_id])
    check(np.array_equal(gt, t_src) and np.array_equal(gb, dec_b) and np.array_equal(ga, dec_a) and st_id["price_shifts"] == [0, 0, 0, 0, 0]
          and st_id["gaps"] == [int(bid_i[s_]) - int(bid_i[s_ - 1]) for s_ in (fb, fb + wk, fb + 2 * wk, fb + 3 * wk)], "wg with the identity order is not the source: shifts %r gaps %r" % (st_id["price_shifts"], st_id["gaps"]))
    # the same order WITHOUT carrying the gaps (wp / c1 mode) shifts every block bid to bid: the gaps recorded stay empty
    st_c1 = new_week_stats()
    list(move_weeks(lambda s_, e_: load_block(days, s_, e_), lay_, list(range(len(lay_["weeks"]))), digits, st_c1))
    check(st_c1["gaps"] == [] and st_c1["price_shifts"] == [0, -3, -6, -3, 0] and st_c1["joint_mismatch_max"] == 0 and st_c1["max_abs_gap"] == 0, "bid-to-bid mode records no gaps and shifts %r" % (st_c1["price_shifts"],))
    # the mirror refusal: S - max ask must stay positive; equality refuses too, one point less passes
    f_ = m1_["first"]
    s_inv = int(round(f_[1] * scale)) + int(round(f_[2] * scale))
    for max_ask, refused in ((s_inv, True), (s_inv - 1, False), (s_inv + 5, True)):
        meta_x = dict(m1_)
        meta_x["max_ask_i"] = max_ask
        try:
            build_symbol_tape("AAAUSD", "inv", 0, window, sd1, meta_x, digits, pip, os.path.join(tmp, "w_inv_ref_%d" % max_ask), src_meta)
            raised = False
        except SystemExit:
            raised = True
        check(raised == refused, "inv with max_ask_i %d (S %d): refused=%r, expected %r" % (max_ask, s_inv, raised, refused))
    # ds: the days inside each full week are shuffled (the fixture has three weeks of five trading days), the day carries its gap
    caches["ds"] = os.path.join(tmp, "w_ds")
    info["ds"] = build_symbol_tape("AAAUSD", "ds03", 3, window, sd1, m1_, digits, pip, caches["ds"], src_meta)
    dsd, w_ds = tape("ds")
    dso = info["ds"]["order"]["order"]
    dpt = _ST_PER_DAY
    check(len(dso) == 15 and all(sorted(dso[5 * g:5 * g + 5]) == list(range(5 * g, 5 * g + 5)) for g in range(3)) and dso != list(range(15)) and info["ds"]["ticks"] == _ST_N and w_ds == (d0, d1), "ds03: a permutation inside every week %r" % (dso,))
    check(info["ds"]["order"]["n_blocks"] == 15 and info["ds"]["order"]["digest"] == order_digest(dso) and info["ds"]["order"]["n_weeks"] == 3, "ds order record")
    # oracle: laid blocks = the first partial block (ticks 0..fb), the 15 day blocks in slot order (source block j = ticks fb + dpt * j ..), the last partial block; shift = last written bid - the previous SOURCE tick
    src_rng = [(0, fb)] + [(fb + dpt * j, fb + dpt * (j + 1)) for j in dso] + [(_ST_N - lb, _ST_N)]
    out_d, last_d, gaps_d = [], None, []
    for a_, b_ in src_rng:
        sh = 0 if last_d is None else last_d - int(bid_i[a_ - 1])
        if last_d is not None:
            gaps_d.append(int(bid_i[a_]) - int(bid_i[a_ - 1]))
        out_d.append(bid_i[a_:b_].astype(np.int64) + sh)
        last_d = int(out_d[-1][-1])
    bds = np.rint(dsd["bid"].to_numpy() * scale).astype(np.int64)
    ads = np.rint(dsd["ask"].to_numpy() * scale).astype(np.int64)
    check(np.array_equal(bds, np.concatenate(out_d)) and info["ds"]["layer"]["gaps"] == gaps_d and int(bds[-1] - bds[0]) == int(bid_i[-1] - bid_i[0]) and info["ds"]["layer"]["joints"] == 16
          and np.array_equal(ads - bds, np.concatenate([spr_i[a_:b_] for a_, b_ in src_rng])), "ds bids are the source days shifted by (last written bid - previous source tick), the gaps and the net move are the source's")
    cal = [5, 6, 7, 8, 9, 12, 13, 14, 15, 16, 19, 20, 21, 22, 23]
    exp_t = [t_src[:fb]] + [t_src[fb + dpt * j:fb + dpt * (j + 1)] + np.int64(cal[k] - cal[j]) * np.int64(NS_DAY) for k, j in enumerate(dso)] + [t_src[-lb:]]
    tds = dsd["time"].values.astype("datetime64[ns]").astype(np.int64)
    check(np.array_equal(tds, np.concatenate(exp_t)) and bool((np.diff(tds) >= 0).all()) and info["ds"]["order"]["week_shift_days"] == [0] + [cal[k] - cal[j] for k, j in enumerate(dso)] + [0], "ds timestamps: slot k holds source day j moved by the distance of the two days")
    check(info["ds"]["price_sha"] != info["wg"]["price_sha"] and info["ds"]["price_sha"] != info["r0"]["price_sha"], "ds is neither wg nor r0")
    # a block without a source predecessor (the first full week when the window starts on a Monday: no first partial block) falls back to bid to bid
    lay_m = week_layout(14, 0)
    ticks_m = {d_: (np.array([d_ * NS_DAY + 3600 * NS_SEC], dtype=np.int64), np.array([1.00000 + 0.0001 * d_]), np.array([1.00010 + 0.0001 * d_])) for d_ in range(14)}
    st_m = new_week_stats()

    def load_m(s_, e_):
        parts_ = [ticks_m[d_] for d_ in range(s_, e_)]
        return (np.concatenate([p_[0] for p_ in parts_]), np.concatenate([p_[1] for p_ in parts_]), np.concatenate([p_[2] for p_ in parts_]))
    list(move_weeks(load_m, lay_m, [1, 0], digits, st_m, carry_gaps=True))
    # hand: weeks (0,7) and (7,14) start on a Monday, no partial blocks; slot 0 holds week 1, which is moved to START WHERE THE SOURCE STARTS (bid 100000 against its own 100070: shift -70, reader R20);
    # its last bid becomes 100130 - 70 = 100060; slot 1 holds week 0 whose source predecessor is None -> bid to bid: shift 100060 - 100000 = +60, gap 0
    check(lay_m["first"] is None and st_m["price_shifts"] == [-70, 60] and st_m["gaps"] == [0] and st_m["joint_mismatch_max"] == 0, "the first block starts where the source starts, a block without an earlier tick falls back to bid to bid: shifts %r gaps %r" % (st_m["price_shifts"], st_m["gaps"]))
    # what the engine's data loaders will ask for: the exact tick key, the H1 lookback by the covering search, the pip size, the quality gate - on EVERY kind
    for key in ("r0", "c0", "c1", "wp", "rev", "inv"):
        w = (dt.datetime.fromisoformat(info[key]["window"][0]), dt.datetime.fromisoformat(info[key]["window"][1]))
        ticks = tc.load_or_fetch_mmap("AAAUSD", w[0], w[1], cache_dir=caches[key], require_cache=True)
        check(len(ticks) == _ST_N, "%s: the loader found %d ticks" % (key, len(ticks)))
        del ticks
        lookback = w[0] - dt.timedelta(minutes=60 * 400)
        check(tc._find_covering_rate_window("AAAUSD", "H1", lookback, w[1], caches[key]) is not None, "%s: no covering H1 for the 400-bar lookback" % key)
        bars = tc.load_or_fetch_rates("AAAUSD", "H1", lookback, w[1], cache_dir=caches[key], require_cache=True)             # the call run_one_trial makes, even in a static run
        check(len(bars) > 0 and {"time", "open", "high", "low", "close"} <= set(bars.columns), "%s: the H1 loader returned %r" % (key, getattr(bars, "shape", None)))
        check("spread" in bars.columns and bool(bars["spread"].between(10, 12).all()), "%s: the bars carry the tape's spread in points (10..12): %r" % (key, bars["spread"].unique()[:5] if "spread" in bars.columns else None))
        check(tc.load_pip_size("AAAUSD", cache_dir=caches[key]) == pip, "%s: pip size" % key)
        entries = [f for f in os.listdir(caches[key]) if f.startswith("AAAUSD_") and f.endswith(".parquet") and "_H1_" not in f and "_rates" not in f]
        check(len(entries) == 1, "%s: %d tick entries of the symbol in the cache dir (the engine looks at every one)" % (key, len(entries)))
        try:
            q = tc.assert_data_verified("AAAUSD", w[0], w[1], cache_dir=caches[key])
            check(bool(q and q.get("verified")) and q.get("gaps") == [], "%s: the quality gate returned %r" % (key, q))
        except Exception as e:                                       # noqa: BLE001 - the gate refusing is a failure of the test, reported with its text
            check(False, "%s: assert_data_verified refused: %s" % (key, str(e)[:160]))
    # a relocated holiday closure (a 100-hour hole not near any holiday) must not stop the gate: gaps [] and the measured hole kept beside
    hole = os.path.join(tmp, "w_hole")
    ca = (np.array([utc_ns(dt.datetime(2022, 6, 6)) + 300 * NS_SEC + 123 * MS_NS + i * 300 * NS_SEC for i in range(3)], dtype=np.int64), np.array([1.0, 1.0001, 1.0002]), np.array([1.0001, 1.0002, 1.0003]))
    cb = (ca[0] + np.int64(100 * 3600 * NS_SEC), ca[1], ca[2])
    wh = (dt.datetime(2022, 6, 6), dt.datetime(2022, 6, 12))
    write_world_ticks([ca, cb], hole, "HOLUSD", digits, pip, lambda f, l: wh, src_meta)
    qh = json.load(io.open(tc._cache_path("HOLUSD", wh[0], wh[1], hole) + ".quality.json", encoding="utf-8"))
    check(qh["gaps"] == [] and qh["measured_gaps_n"] == 1 and abs(qh["measured_gaps"][0]["duration_hours"] - 99.83) < 0.5 and qh["verified"], "measured gaps kept beside gaps []: %r" % (qh["measured_gaps"],))
    try:
        check(bool(tc.assert_data_verified("HOLUSD", wh[0], wh[1], cache_dir=hole)), "gate on the 100-hour hole")
    except Exception as e:                                           # noqa: BLE001
        check(False, "a relocated closure stopped the gate: %s" % str(e)[:120])
    # the digests: the price digest sees the asks as well as the bids and ignores the clock, the time digest sees the clock only
    s1 = write_world_ticks([ca], os.path.join(tmp, "w_sha1"), "SHAUSD", digits, pip, lambda f, l: wh, src_meta)
    s2 = write_world_ticks([(ca[0], ca[1], ca[2] + 1.0 / scale)], os.path.join(tmp, "w_sha2"), "SHAUSD", digits, pip, lambda f, l: wh, src_meta)
    s3 = write_world_ticks([(ca[0] + np.int64(NS_SEC), ca[1], ca[2])], os.path.join(tmp, "w_sha3"), "SHAUSD", digits, pip, lambda f, l: wh, src_meta)
    check(s1["price_sha"] != s2["price_sha"] and s1["time_sha"] == s2["time_sha"] and s1["price_sha"] == s3["price_sha"] and s1["time_sha"] != s3["time_sha"], "price / time digests")
    # the tape-level identity checks of the module, on the synthetic leg: normalization, double inversion, double reversal
    res = identity_checks("AAAUSD", window, facts, scr, main_cache, log=lambda m: None)
    check(res["norm"]["ok"] and res["norm"]["rewritten_bid"] == _ST_N // 2 and abs(res["norm"]["share_bid"] - 0.5) < 1e-12 and abs(res["norm"]["share_ask"] - 0.5) < 1e-12, "identity norm %r" % (res.get("norm"),))
    check("changes 50.00% of the raw bids and 50.00% of the asks" in res["norm"]["verdict"], "identity norm verdict %r" % (res["norm"]["verdict"],))
    n_ = meta["ticks"]
    check(abs(res["norm"]["equal_product_bid"] - meta["eq_product_bid"] / n_) < 1e-15 and abs(res["norm"]["equal_product_ask"] - meta["eq_product_ask"] / n_) < 1e-15
          and ("raw equal k*point: %.2f%% / %.2f%%" % (100.0 * meta["eq_product_bid"] / n_, 100.0 * meta["eq_product_ask"] / n_)) in res["norm"]["verdict"], "identity norm: the k*point shares %r" % (res["norm"],))
    check(res["inv2"]["ok"] and res["inv2"]["mismatch"] == {"time": 0, "bid": 0, "ask": 0} and res["inv2"]["n_out"] == _ST_N, "double inversion %r" % (res.get("inv2"),))
    check(res["rev2"]["ok"] and res["rev2"]["mismatch"]["bid"] == 0 and res["rev2"]["mismatch"]["ask"] == 0 and res["rev2"]["equal_times"] < _ST_N and res["rev2"]["n_out"] == _ST_N,
          "double reversal %r" % (res.get("rev2"),))
    check(not os.path.exists(os.path.join(scr, "_identity_AAAUSD_full")), "the identity work dir was not removed")
    # negative control of the comparer: the reversed tape and the mirrored tape are NOT the source - the comparison must see it (else inv2 / rev2 could pass vacuously)
    cmp_rev = compare_with_staged(tc._cache_path("AAAUSD", w_rv[0], w_rv[1], caches["rev"]), days, meta)
    cmp_inv = compare_with_staged(tc._cache_path("AAAUSD", w_iv[0], w_iv[1], caches["inv"]), days, meta)
    cmp_r0 = compare_with_staged(tc._cache_path("AAAUSD", w_r0[0], w_r0[1], caches["r0"]), days, meta)
    check(cmp_rev["n_out"] == _ST_N and cmp_rev["mismatch"]["bid"] > _ST_N // 2 and cmp_rev["mismatch"]["time"] > _ST_N // 2, "compare_with_staged did not see the reversed tape: %r" % (cmp_rev,))
    check(cmp_inv["mismatch"]["bid"] > _ST_N // 2 and cmp_inv["mismatch"]["time"] == 0, "compare_with_staged on the mirrored tape (same timestamps, other prices): %r" % (cmp_inv,))
    check(cmp_r0["mismatch"] == {"time": 0, "bid": 0, "ask": 0} and cmp_r0["equal_times"] == _ST_N, "compare_with_staged on r0 (the source itself): %r" % (cmp_r0,))
    # a tape that LOSES its tail (50 ticks, more than a day of the source) is a mismatch of 50 in every column: the leftover is counted from the buffer AND from the days not yet pulled (10 + 40)
    short = os.path.join(tmp, "short_r0.parquet")
    pq.write_table(pq.read_table(tc._cache_path("AAAUSD", w_r0[0], w_r0[1], caches["r0"])).slice(0, _ST_N - 50), short, row_group_size=30)
    cmp_short = compare_with_staged(short, days, meta)
    check(cmp_short["n_out"] == _ST_N - 50 and cmp_short["mismatch"] == {"time": 50, "bid": 50, "ask": 50}, "compare_with_staged on a tape that lost its last 50 ticks: %r" % (cmp_short,))
    # ... and a tape with 10 ticks too many (the tail repeated) is a mismatch of 10 in every column
    longer = os.path.join(tmp, "long_r0.parquet")
    tbl_r0 = pq.read_table(tc._cache_path("AAAUSD", w_r0[0], w_r0[1], caches["r0"]))
    pq.write_table(pa.concat_tables([tbl_r0, tbl_r0.slice(_ST_N - 10, 10)]), longer, row_group_size=30)
    cmp_long = compare_with_staged(longer, days, meta)
    check(cmp_long["n_out"] == _ST_N + 10 and cmp_long["mismatch"] == {"time": 10, "bid": 10, "ask": 10}, "compare_with_staged on a tape with 10 ticks too many: %r" % (cmp_long,))
    # the identity must FAIL on a broken mirror (an ask one point off on every tick), else inv2 could pass vacuously
    good_invert = invert_chunks

    def broken_invert(chunks, digits_, stats=None):
        for t_, b_, a_ in good_invert(chunks, digits_, stats):
            yield t_, b_, a_ + 1.0 / scale
    globals()["invert_chunks"] = broken_invert
    try:
        bad_id = identity_checks("AAAUSD", window, facts, scr, main_cache, log=lambda m: None, only=("inv2",))
    finally:
        globals()["invert_chunks"] = good_invert
    check(bad_id["inv2"]["ok"] is False and bad_id["inv2"]["mismatch"]["ask"] > 0, "inv2 passed on a broken mirror: %r" % (bad_id.get("inv2"),))
    # the quality sidecar carries the world's own window; an empty world is refused
    qd = json.load(io.open(tc._cache_path("AAAUSD", w_r0[0], w_r0[1], caches["r0"]) + ".quality.json", encoding="utf-8"))
    check(qd["date_from"] == d0.isoformat() and qd["date_to"] == d1.isoformat() and qd["symbol"] == "AAAUSD", "quality sidecar window %r %r" % (qd["date_from"], qd["date_to"]))
    try:
        write_world_ticks(iter([]), os.path.join(tmp, "w_empty"), "EMPUSD", digits, pip, lambda f, l: (d0, d1), src_meta)
        check(False, "a world without ticks was written")
    except SystemExit:
        pass
    # flat conversion tape: written under the real pair name at the LEG's window key, millisecond parts on both ticks, accepted by the real gate WITHOUT an override, loadable, constant, on the decimal grid
    cache_flat = os.path.join(tmp, "w_flat")
    flat = write_flat_conv(cache_flat, "USDCAD", digits, pip, (d0, d1), (0, 1.25, 1.25012))
    check(flat["ticks"] == 2, "flat tape ticks")
    fl = tc.load_or_fetch_mmap("USDCAD", d0, d1, cache_dir=cache_flat, require_cache=True)
    ft = fl["time"].values.astype("datetime64[ns]").astype(np.int64)
    check(len(fl) == 2 and float(fl["bid"].to_numpy()[0]) == 1.25 and float(fl["ask"].to_numpy()[1]) == 1.25012 and int(ft[0]) % NS_SEC == MS_NS and int(ft[1]) % NS_SEC == 999 * MS_NS
          and int(ft[0]) == utc_ns(d0) + MS_NS and int(ft[1]) == utc_ns(d1) - MS_NS, "flat tape content / millisecond parts")
    del fl
    try:
        q = tc.assert_data_verified("USDCAD", d0, d1, cache_dir=cache_flat)
        check(bool(q and q.get("verified")) and not q.get("accepted_second") and q.get("gaps") == [], "flat tape quality %r" % (q,))
    except Exception as e:                                           # noqa: BLE001
        check(False, "flat conversion tape refused by the gate: %s" % str(e)[:160])
    check(tc._find_covering_rate_window("USDCAD", "H1", d0 - dt.timedelta(minutes=60 * 400), d1, cache_flat) is not None, "flat tape H1 for the lookback")
    check(tc.entry_resolution(tc._cache_path("USDCAD", d0, d1, cache_flat)) == "ms", "flat tape resolution")
    # sidecar bookkeeping of a real-tape run: only the files the run created are removed
    base = os.path.join(tmp, "fake.parquet")
    io.open(base + ".times.npy", "wb").write(b"x")
    snap = sidecar_snapshot([base])
    for sfx in (".bid.npy", ".ask.npy"):
        io.open(base + sfx, "wb").write(b"y")
    check(remove_new_sidecars(snap, [base], log=lambda m: None) == 2 and os.path.exists(base + ".times.npy") and not os.path.exists(base + ".bid.npy"), "remove_new_sidecars")
    del r0, c0, c1, wpd, rv, iv


def _st_worlds(check, tmp: str) -> None:
    tc = _tc()
    digits, pip = 5, 1e-4
    d0, d1 = dt.datetime(2022, 6, 1), dt.datetime(2022, 6, 29)
    window = (day_str(d0), day_str(d1))
    main_cache = os.path.join(tmp, "wmain")
    scr = os.path.join(tmp, "wscratch")
    recs = os.path.join(tmp, "wrecords")
    os.makedirs(main_cache)
    for leg in ("TSTCAD", "OTHCAD"):
        _st_make_source(tc._cache_path(leg, d0, d1, main_cache), digits, d0, 28)
    # a real-looking conversion pair: 3 ticks, the first at/after the window start is 1.25000/1.25012
    import pyarrow as pa
    import pyarrow.parquet as pq
    tq = np.array([utc_ns(d0) + 300 * NS_SEC + 123 * MS_NS, utc_ns(d0) + 7200 * NS_SEC + 456 * MS_NS, utc_ns(d0) + 86400 * NS_SEC + 789 * MS_NS], dtype=np.int64)   # real ticks carry milliseconds
    pq.write_table(pa.Table.from_arrays([pa.array(tq.astype("datetime64[ns]")), pa.array([1.25, 1.26, 1.27]), pa.array([1.25012, 1.26012, 1.27012])], schema=_tt()._tick_schema()),
                   tc._cache_path("USDCAD", d0, d1, main_cache))
    write_quality_json(tc._cache_path("USDCAD", d0, d1, main_cache), "USDCAD", (d0, d1), [], {})        # the real cache files all carry a verified sidecar
    facts = {"leg": "TSTCAD", "point": 1e-5, "pip": pip, "digits": 5, "profit_ccy": "CAD", "conv_symbol": "USDCAD", "conv_inverse": True, "self_conv": False, "needs_pair": True}
    cfacts = {"leg": "USDCAD", "point": 1e-5, "pip": pip, "digits": 5, "profit_ccy": "CAD", "conv_symbol": "USDCAD", "conv_inverse": True, "self_conv": True, "needs_pair": False}
    calls, seen = [], {}

    def probe(req):
        """What the engine would find in the isolated cache: the leg's ticks at the exact key, the H1 lookback, the pip size, the gate - and the conversion pair when the mode wrote one."""
        cd = req["cache_dir"]
        w = (parse_day(req["date_from"]), parse_day(req["date_to"]))
        ticks = tc.load_or_fetch_mmap(req["leg"], w[0], w[1], cache_dir=cd, require_cache=True)
        seen[req["kind"]] = (len(ticks), req["date_from"], req["date_to"], os.path.isdir(cd))
        del ticks
        assert tc.assert_data_verified(req["leg"], w[0], w[1], cache_dir=cd)
        assert tc._find_covering_rate_window(req["leg"], "H1", w[0] - dt.timedelta(minutes=60 * 400), w[1], cd) is not None
        if os.path.exists(tc._cache_path("USDCAD", w[0], w[1], cd)):
            assert tc.assert_data_verified("USDCAD", w[0], w[1], cache_dir=cd)
            c = tc.load_or_fetch_mmap("USDCAD", w[0], w[1], cache_dir=cd, require_cache=True)
            seen[req["kind"] + "/conv"] = len(c)
            del c

    def fake(req):
        calls.append((req["leg"], req["kind"]))
        gc.collect()
        return _st_fake_raw(req, probe)

    kw = dict(scratch=scr, records=recs, main_cache=main_cache, facts=facts, conv_facts=cfacts, champion_fn=lambda leg: ("CAT", "abcd1234"), log=lambda m: None)
    # r0 with the default flat conversion: record content, hand-computed income 10 + 5 - 1 = 14, trades 2, scale 1 (flat at the real quote)
    p = run_world("TSTCAD", "r0", window=window, runner=fake, **kw)
    rec = read_json_gz(p)
    n = rec["numbers"]
    check(abs(n["income"] - 14.0) < 1e-9 and n["trades"] == 2 and n["floor"] > 0 and abs(n["yearly"] - (14.0 / n["years"]) / n["floor"]) < 1e-12 and n["scale"] == 1.0, "record numbers %r" % (n,))
    inp = rec["inputs"]
    check(inp["conv"]["mode"] == "flat" and inp["conv"]["real_mid"] == (1.25 + 1.25012) / 2 and inp["conv"]["scale"] == 1.0 and inp["normalize"] is True and inp["grace_days"] == 0 and inp["deposit"] == DEPOSIT
          and inp["source"]["sha256"] and inp["source"]["size"] > 0 and inp["tape"]["ticks"] == _ST_N and inp["world_window"] == list(window) and rec["identity"]["kind"] == "r0", "record inputs %r" % ({k: inp[k] for k in ("conv", "normalize", "grace_days")},))
    check(seen.get("r0") == (_ST_N, window[0], window[1], True) and seen.get("r0/conv") == 2, "the engine-facing probe saw %r" % (seen,))
    check(rec["doc"]["arm"] == "static" and rec["doc"]["config_patch"] == {"use_adx_gate": False} and rec["doc"]["deposit"] == DEPOSIT and rec["doc"]["cycles_n"] == 2 and rec["doc"]["window"] == list(window), "document fields")
    check(not os.path.exists(world_dir(scr, "TSTCAD", "r0", window)), "the world dir survived a good run")
    # resumability: the same identity does not run the runner again, a changed seed (wp) does and the old record is moved aside
    run_world("TSTCAD", "r0", window=window, runner=fake, **kw)
    check(calls == [("TSTCAD", "r0")], "a second call with the same identity ran the runner again: %r" % (calls,))
    p3 = run_world("TSTCAD", "wp01", window=window, runner=fake, **kw)
    check(len(calls) == 2 and read_json_gz(p3)["identity"]["seed"] == 1, "wp01 default seed")
    run_world("TSTCAD", "wp01", seed=5, window=window, runner=fake, **kw)
    check(len(calls) == 3 and read_json_gz(p3)["identity"]["seed"] == 5 and os.path.exists(p3 + ".stale"), "a changed seed must re-run and move the old record aside")
    run_world("TSTCAD", "wp01", seed=5, window=window, runner=fake, force=True, **kw)
    check(len(calls) == 4, "--force must re-run")
    # wp is judged on the REAL window; the permutation and the shifts are in the record
    rw = read_json_gz(p3)
    check(rw["inputs"]["world_window"] == list(window) and rw["doc"]["window"] == list(window) and len(rw["inputs"]["order"]["order"]) == 3 and len(rw["inputs"]["order"]["price_shifts"]) == 5
          and len(rw["inputs"]["order"]["week_shift_days"]) == 5 and rw["inputs"]["order"]["layout"]["first"] == [0, 5], "wp record: window / order / shifts %r" % (rw["inputs"]["order"],))
    # the same seed gives the same weeks to another leg
    pa_ = run_world("OTHCAD", "wp02", window=window, runner=fake, **kw)
    pb_ = run_world("TSTCAD", "wp02", window=window, runner=fake, **kw)
    oa, ob = read_json_gz(pa_)["inputs"]["order"], read_json_gz(pb_)["inputs"]["order"]
    check(oa["order"] == ob["order"] and oa["digest"] == ob["digest"] and oa["n_weeks"] == 3, "two legs, the same seed, different orders")
    # c0 / rev through the same route: re-dated windows reach the probe, the window in the record is the world's own
    pc = run_world("TSTCAD", "c0", window=window, runner=fake, **kw)
    rc0 = read_json_gz(pc)
    check(rc0["inputs"]["world_window"][0] == ANCHOR and rc0["inputs"]["tape"]["ticks"] == _ST_N and seen["c0"][0] == _ST_N, "c0 record / probe")
    pr = run_world("TSTCAD", "rev", window=window, runner=fake, **kw)
    check(read_json_gz(pr)["inputs"]["world_window"][0] == ANCHOR and seen["rev"][0] == _ST_N, "rev record / probe")
    pi = run_world("TSTCAD", "inv", window=window, runner=fake, **kw)
    check(read_json_gz(pi)["inputs"]["world_window"] == list(window) and seen["inv"][0] == _ST_N, "inv record / probe")
    # the swap switch: the request of a swap-off kind says swap False, the document says 'off'; every other kind says True / 'on'; the tape of r0_ns is r0's (same price digest)
    swap_seen = {}

    def fake_swap(req):
        swap_seen[req["kind"]] = req.get("swap")
        return fake(req)
    pns = run_world("TSTCAD", "r0_ns", window=window, runner=fake_swap, **kw)
    pr0 = run_world("TSTCAD", "r0", window=window, runner=fake_swap, force=True, **kw)
    rns, rr0 = read_json_gz(pns), read_json_gz(pr0)
    check(swap_seen == {"r0_ns": False, "r0": True} and rns["doc"]["swap"] == "off" and rr0["doc"]["swap"] == "on" and rns["identity"]["kind"] == "r0_ns" and pns != pr0
          and rns["inputs"]["tape"]["price_sha"] == rr0["inputs"]["tape"]["price_sha"] and rns["inputs"]["tape"]["time_sha"] == rr0["inputs"]["tape"]["time_sha"], "swap-off world: %r %r %r" % (swap_seen, rns["doc"]["swap"], rr0["doc"]["swap"]))
    import inspect as _insp
    check('enable_swap=bool(req.get("swap", True))' in _insp.getsource(engine_runner), "engine_runner hands the swap switch of the request to the engine")
    pds = run_world("TSTCAD", "ds01", window=window, runner=fake, **kw)
    rds = read_json_gz(pds)
    check(rds["identity"]["seed"] == 1 and rds["inputs"]["world_window"] == list(window) and rds["inputs"]["order"]["n_blocks"] == 15 and len(rds["inputs"]["order"]["order"]) == 15 and rds["inputs"]["tape"]["ticks"] == _ST_N, "ds01 record %r" % (rds["inputs"]["order"]["n_blocks"],))
    # a failing runner: the exception propagates, the world dir is gone, no record is left behind
    def boom(req):
        assert os.path.isdir(req["cache_dir"])
        raise RuntimeError("engine died")
    try:
        run_world("TSTCAD", "c1", window=window, runner=boom, **kw)
        check(False, "a failing runner did not raise")
    except RuntimeError:
        pass
    check(not os.path.exists(world_dir(scr, "TSTCAD", "c1", window)) and not os.path.exists(record_path(recs, "TSTCAD", "c1", window)), "the janitor / no record after a failure")
    # the other conversion modes: same (hard link of the real pair, true-calendar kinds only), mirror (the pair transformed by the same recipe, written under the leg's window key)
    run_world("TSTCAD", "r0", conv="same", window=window, runner=fake, **kw)
    check(os.path.exists(record_path(recs, "TSTCAD", "r0", window, True, "same")) and seen.get("r0/conv") is not None, "conv same")
    try:
        run_world("TSTCAD", "c0", conv="same", window=window, runner=fake, **kw)
        check(False, "conv same accepted a fictitious window")
    except ValueError:
        pass
    # a real pair tape without its quality sidecar is refused up front (the engine's gate would refuse the linked copy); the sidecar is put back afterwards
    qpath = tc._cache_path("USDCAD", d0, d1, main_cache) + ".quality.json"
    os.rename(qpath, qpath + ".away")
    try:
        run_world("TSTCAD", "inv", conv="same", window=window, runner=fake, **kw)
        check(False, "conv same accepted a pair tape without a quality sidecar")
    except SystemExit:
        pass
    finally:
        os.rename(qpath + ".away", qpath)
    check(not os.path.exists(world_dir(scr, "TSTCAD", "inv", window)), "the world dir of the refused run survived")
    # the pair of a mirror world needs its own stage: a USDCAD source in the main cache (the three-tick file above is too short to stage as a week set) is replaced by a full one
    os.remove(tc._cache_path("USDCAD", d0, d1, main_cache))
    _st_make_source(tc._cache_path("USDCAD", d0, d1, main_cache), digits, d0, 28)
    pm = run_world("TSTCAD", "wp01", seed=2, conv="mirror", window=window, runner=fake, **kw)
    rm = read_json_gz(pm)
    check(rm["inputs"]["conv"]["mode"] == "mirror" and rm["inputs"]["conv"]["ticks"] == _ST_N and seen.get("wp01/conv") == _ST_N and rm["inputs"]["conv"]["scale"] > 0, "conv mirror %r" % (rm["inputs"]["conv"],))
    pmr = run_world("TSTCAD", "rev", conv="mirror", window=window, runner=fake, **kw)
    check(read_json_gz(pmr)["inputs"]["conv"]["ticks"] == _ST_N and seen.get("rev/conv") == _ST_N, "conv mirror on a re-dated kind (the pair is keyed by the leg's window)")
    # the real kind: no world dir, no cache_dir in the request, the sidecars the run created in the main cache are removed again
    src = _tt().locate_source_parquet("TSTCAD", d0, d1, main_cache)
    io.open(src + ".times.npy", "wb").write(b"old")

    def real_runner(req):
        assert req["cache_dir"] is None
        for s in (".bid.npy", ".ask.npy"):
            io.open(src + s, "wb").write(b"new")
        return _st_fake_raw(dict(req, date_from=window[0]))
    prl = run_world("TSTCAD", "real", window=window, runner=real_runner, conv="same", **kw)
    check(os.path.exists(src + ".times.npy") and not os.path.exists(src + ".bid.npy") and read_json_gz(prl)["identity"]["normalize"] is False and read_json_gz(prl)["identity"]["conv"] == "real", "the real kind")
    check(read_json_gz(prl)["inputs"]["tape"]["ticks"] == _ST_N, "the real kind takes its tick count from the engine (it has no tape of its own)")
    run_world("TSTCAD", "real", window=window, runner=real_runner, conv="same", keep_sidecars=True, force=True, **kw)
    check(os.path.exists(src + ".bid.npy") and os.path.exists(src + ".ask.npy"), "--keep-sidecars must keep the sidecars a real-tape run built")
    for s_ in (".times.npy", ".bid.npy", ".ask.npy"):
        if os.path.exists(src + s_):
            os.remove(src + s_)
    # the pool work list and the done() test follow the records; real only for the listed legs
    worlds = make_worlds(["TSTCAD"], ["r0", "wp01", "wp02", "wp07"], window, True, None, scr, recs, main_cache, champion_fn=lambda leg: ("CAT", "abcd1234"), facts_fn=lambda leg, mc: facts)
    done = {w["key"]: w["done"]() for w in worlds}
    # r0 and wp02 were computed with their default identity; the default wp01 record was re-run with seed 5 above, so for the default seed 1 it is NOT done; wp07 never ran
    check(done == {"TSTCAD/r0": True, "TSTCAD/wp01": False, "TSTCAD/wp02": True, "TSTCAD/wp07": False}, "make_worlds done(): %r" % (done,))
    only = make_worlds(["TSTCAD", "OTHCAD"], ["real", "r0"], window, True, None, scr, recs, main_cache, real_legs=("OTHCAD",), champion_fn=lambda leg: ("CAT", "abcd1234"), facts_fn=lambda leg, mc: facts)
    check([w["key"] for w in only] == ["TSTCAD/r0", "OTHCAD/real", "OTHCAD/r0"], "real only for the listed legs: %r" % ([w["key"] for w in only],))
    check(read_stage_meta(stage_dir_for("TSTCAD", window, True, scr)) is not None, "the stage of the leg stays until --cleanup")
    # cleanup: the stage dirs and a leftover world dir go, the records stay; a root that is not ours is refused; dry run touches nothing
    root = os.path.join(tmp, "x_t586_scratch")
    os.makedirs(os.path.join(root, "_stage", "AAA_x"))
    os.makedirs(os.path.join(root, "TST_leftover", "tick_cache"))
    os.makedirs(os.path.join(root, "_identity_AAA_full"))
    cleanup(root, dry=True, log=lambda m: None)
    check(os.path.exists(os.path.join(root, "TST_leftover")) and os.path.exists(os.path.join(root, "_stage", "AAA_x")), "dry cleanup removed something")
    cleanup(root, log=lambda m: None)
    check(not os.path.exists(os.path.join(root, "TST_leftover")) and not os.path.exists(os.path.join(root, "_stage", "AAA_x")) and not os.path.exists(os.path.join(root, "_identity_AAA_full")), "cleanup left something")
    check(os.path.exists(p3), "cleanup must not touch the records")
    try:
        cleanup(os.path.join(tmp, "not_ours"), log=lambda m: None)
    except SystemExit:
        check(False, "cleanup of a missing root should be a no-op")
    os.makedirs(os.path.join(tmp, "other"))
    try:
        cleanup(os.path.join(tmp, "other"), log=lambda m: None)
        check(False, "cleanup accepted a root that is not a t586 scratch")
    except SystemExit:
        pass


def _st_pool(check, tmp: str) -> None:
    clock = [0.0]

    def sleep(s):
        clock[0] += s

    class Proc:
        peak = 0
        live = []

        def __init__(self, cmd, life, rc=0):
            self.cmd, self.life, self.rc, self.t0, self.killed = cmd, life, rc, clock[0], False
            Proc.live.append(self)
            Proc.peak = max(Proc.peak, len([p for p in Proc.live if p.poll() is None]))

        def poll(self):
            if self.killed:
                return -9
            return self.rc if clock[0] - self.t0 >= self.life else None

        def kill(self):
            self.killed = True
            self.killed_at = clock[0]

    def make(n, done=lambda: False):
        return [{"key": "L/w%d" % i, "cmd": ["w%d" % i], "done": done, "dir": os.path.join(tmp, "poolw%d" % i), "leg": "L", "kind": "w%d" % i} for i in range(n)]

    # four worlds, two slots: never more than two alive, all four run, exit 0
    started = []
    rc = run_pool(make(4), workers=2, popen=lambda cmd, **k: (started.append(cmd[0]), Proc(cmd, 100.0))[1], ram_fn=lambda: 40.0, disk_fn=lambda p: 50.0, sleep=sleep, clock=lambda: clock[0],
                  poll=15.0, start_gap=0.0, log=lambda m: None)
    check(rc == 0 and started == ["w0", "w1", "w2", "w3"] and Proc.peak == 2, "pool slots: rc %r started %r peak %d" % (rc, started, Proc.peak))
    # a done world is not started
    started.clear()
    run_pool(make(3, done=lambda: True), popen=lambda cmd, **k: (started.append(1), Proc(cmd, 1.0))[1], ram_fn=lambda: 40.0, disk_fn=lambda p: 50.0, sleep=sleep, clock=lambda: clock[0], log=lambda m: None)
    check(started == [], "a finished world was started")
    # RAM admission: 20 GB for the first three looks, then 30 -> the first start waits for the third poll
    ram_seq = iter([20.0, 20.0, 20.0] + [30.0] * 100)
    clock[0] = 0.0
    t_start = []
    run_pool(make(1), workers=2, popen=lambda cmd, **k: (t_start.append(clock[0]), Proc(cmd, 10.0))[1], ram_fn=lambda: next(ram_seq), disk_fn=lambda p: 50.0, sleep=sleep, clock=lambda: clock[0],
             poll=15.0, start_gap=0.0, log=lambda m: None)
    check(t_start == [45.0], "admission waited for RAM: started at %r" % (t_start,))
    # scratch space never comes: exit 3 after max_wait, nothing started
    started.clear()
    rc = run_pool(make(1), popen=lambda cmd, **k: (started.append(1), Proc(cmd, 1.0))[1], ram_fn=lambda: 40.0, disk_fn=lambda p: 5.0, sleep=sleep, clock=lambda: clock[0], poll=15.0, max_wait=60.0, start_gap=0.0, log=lambda m: None)
    check(rc == 3 and not started, "no scratch space: rc %r started %r" % (rc, started))
    # a timeout kills the world and counts as a failure; a non-zero exit counts too
    procs = []
    clock[0] = 1000.0                                                # a clock that does not start at zero: elapsed time is a difference
    rc = run_pool(make(2), workers=2, timeout_min=1.0, popen=lambda cmd, **k: (procs.append(Proc(cmd, 10000.0 if cmd[0] == "w0" else 5.0, 0 if cmd[0] == "w0" else 3)), procs[-1])[1],
                  ram_fn=lambda: 40.0, disk_fn=lambda p: 50.0, sleep=sleep, clock=lambda: clock[0], poll=15.0, start_gap=0.0, log=lambda m: None)
    check(rc == 2 and procs[0].killed and not procs[1].killed, "timeout / failure: rc %r killed %r" % (rc, [p.killed for p in procs]))
    check(1060.0 < procs[0].killed_at <= 1090.0, "the timeout (60 s of the fake clock) killed the world at %r" % (procs[0].killed_at,))
    # the world dir of a finished process is removed by the pool
    leftover = os.path.join(tmp, "poolw0")
    os.makedirs(os.path.join(leftover, "tick_cache"))
    clock[0] = 0.0
    run_pool(make(1), popen=lambda cmd, **k: Proc(cmd, 5.0), ram_fn=lambda: 40.0, disk_fn=lambda p: 50.0, sleep=sleep, clock=lambda: clock[0], poll=15.0, start_gap=0.0, log=lambda m: None)
    check(not os.path.exists(leftover), "the pool left the world dir of a finished process")
    # prestage: only the legs without a stage are staged, a failure stops
    ran = []

    class R_:
        def __init__(self, rc):
            self.returncode = rc
    out = prestage(["AAA", "BBB"], WINDOW, True, os.path.join(tmp, "nostage"), runner=lambda cmd, cwd=None: (ran.append(cmd[cmd.index("--stage") + 1]), R_(0 if cmd[cmd.index("--stage") + 1] == "AAA" else 4))[1], log=lambda m: None)
    check(ran == ["AAA", "BBB"] and out == 4, "prestage %r %r" % (ran, out))
    # the heavy gate hook: a refusal stops the mini-run before anything starts
    check(run_mini(runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("started")), gate=lambda label, log=None: False, log=lambda m: None) == 3, "run_mini must stop on a refused gate")


def _st_probe(check) -> None:
    """The probe's tapes, hand-computed, and its bookkeeping with an injected fake engine (the real engine is started only by --probe)."""
    # level 150000 (1.50000), digits 5, TP 20 pips = 200 points, spread 12: BUY opens at the first ask 150012, the touch is the second BID 150212 (ask 150224); SELL opens at the first bid 150000, the touch is the second ASK 149800 (bid 149788)
    bi, ai, b, a = probe_tape(150000, "buy", 5, "decimal")
    check(list(bi) == [150000, 150212] and list(ai) == [150012, 150224] and list(b) == [1.5, 1.50212] and list(a) == [1.50012, 1.50224], "probe buy tape %r %r" % (list(bi), list(b)))
    bi, ai, b, a = probe_tape(150000, "sell", 5, "decimal")
    check(list(bi) == [150000, 149788] and list(ai) == [150012, 149800] and list(b) == [1.5, 1.49788] and list(a) == [1.50012, 1.498], "probe sell tape %r %r" % (list(bi), list(b)))
    # the two writers differ on part of the levels (that is the whole point of the probe) and agree where the product is exact
    diff = sum(1 for lv in range(120000, 121000) if probe_tape(lv, "buy", 5, "decimal")[2][1] != probe_tape(lv, "buy", 5, "product")[2][1])
    check(diff > 50, "the product and the decimal writer differ at only %d of 1000 levels" % diff)
    check(np.array_equal(probe_prices([150000, 150212], 5, "product"), np.array([150000, 150212], dtype=np.float64) * 1e-5) and probe_prices([125012], 3, "decimal")[0] == 125.012, "probe_prices")
    # a fake engine that closes a basket on tick 1 exactly when the touch is NOT a SELL on an odd level: 1500 levels -> buy 1500/1500; sell closes only the even levels
    lv = np.random.default_rng(586).integers(100000, 160000, size=1500)
    even = int(np.count_nonzero(lv % 2 == 0))

    def fake_factory(digits, tp):
        def engine_for(is_buy):
            def run(bid, ask):
                level = int(round(float(bid[0]) * 10 ** digits))
                return 1, 1 if (is_buy or level % 2 == 0) else 0
            return run
        return engine_for
    res = run_probe(1500, 5, PROBE_TP_PIPS, 586, engine_factory=fake_factory, log=lambda m: None)
    check(res["decimal"]["buy"]["closed"] == 1500 and res["decimal"]["sell"]["closed"] == even and len(res["decimal"]["sell"]["misses"]) == 1500 - even and res["product"]["buy"]["opened"] == 1500, "probe bookkeeping %r" % ({w: {s: (r["opened"], r["closed"]) for s, r in d.items()} for w, d in res.items()},))
    txt = render_probe(res, 1500, 5)
    check("DOES NOT close everything" in txt and "product" in txt and "decimal" in txt, "render_probe on a failing writer")
    check("SELL closes %.1f%%" % (100.0 * even / 1500) in txt, "render_probe prints the share of the product writer's SELL touches that closed: %.1f" % (100.0 * even / 1500))
    check(txt.count("%7.1f%%" % (100.0 * even / 1500)) == 2 and txt.count("%7.1f%%" % 100.0) == 2, "render_probe table: the share column of the two SELL rows (the fake engine ignores the writer) and of the two BUY rows")
    res_ok = run_probe(20, 5, PROBE_TP_PIPS, 1, engine_factory=lambda d, t: (lambda is_buy: (lambda bid, ask: (1, 1))), log=lambda m: None)
    check("closes 100% on both sides" in render_probe(res_ok, 20, 5), "render_probe on a passing writer")


def _st_report(check) -> None:
    v = list(range(1, 11))
    check(abs(pct(v, 5) - 1.45) < 1e-12 and abs(pct(v, 50) - 5.5) < 1e-12 and abs(pct(v, 95) - 9.55) < 1e-12, "percentiles of 1..10: %r %r %r" % (pct(v, 5), pct(v, 50), pct(v, 95)))
    check(share_at_or_below(5.5, v) == 0.5 and share_at_or_below(0.0, v) == 0.0 and share_at_or_below(10.0, v) == 1.0 and math.isnan(share_at_or_below(1.0, [])), "share_at_or_below")
    import t582_roll_arms as A
    ctl = {"income": 100.0, "floor": 500.0, "trades": 40, "yearly": 0.20, "scale": 1.0, "income_s": 100.0, "floor_s": 500.0}

    def mk(yearly, income, floor, trades, scale=1.0):
        return {"income": income, "floor": floor, "trades": trades, "yearly": yearly, "scale": scale, "income_s": income * scale, "floor_s": floor * scale}
    arms = [mk(0.25, 120.0, 480.0, 44), mk(0.20, 100.0, 500.0, 40), mk(0.10, 60.0, 600.0, 30), mk(0.30, 150.0, 500.0, 50)]
    vd = A.verdict(paired_rows(ctl, arms))
    # hand count: yearly 0.25 and 0.30 beat 0.20 (won 2), 0.20 ties, 0.10 loses; floor deeper than 500 in one arm (600); income lower than 100 in one arm (60)
    check((vd["won"], vd["lost"], vd["tied"], vd["n"], vd["floor_deeper"], vd["income_lower"]) == (2, 1, 1, 4, 1, 1), "paired verdict %r" % (vd,))
    # the scale restatement: an arm whose dollars were 20% too big (scale 1/1.2) is compared at the real rate
    rows = paired_rows(ctl, [mk(0.2, 120.0, 600.0, 40, 1.0 / 1.2)])
    check(abs(rows[0]["arm"]["income"] - 100.0) < 1e-9 and abs(rows[0]["arm"]["floor"] - 500.0) < 1e-9, "paired_rows scale restatement %r" % (rows[0],))

    # the table: build records by hand and read the statistics back from the text
    def rec(n, ticks=1000):
        return {"numbers": n, "inputs": {"tape": {"ticks": ticks}, "engine": {"tick_count": ticks}, "order": None, "layer": None}}
    recs = {("LEGX", "real"): rec(mk(0.19, 98.0, 500.0, 40)), ("LEGX", "r0"): rec(mk(0.20, 100.0, 500.0, 40), 2_500_000), ("LEGX", "c0"): rec(mk(0.22, 110.0, 500.0, 41)),
            ("LEGX", "rev"): rec(mk(0.21, 105.0, 500.0, 42)), ("LEGX", "inv"): rec(mk(0.18, 90.0, 500.0, 38))}
    for i, (y, inc, fl, tr) in enumerate([(0.10, 50.0, 500.0, 30), (0.15, 75.0, 500.0, 35), (0.20, 100.0, 500.0, 40), (0.25, 125.0, 500.0, 45), (0.30, 150.0, 500.0, 50)], 1):
        recs[("LEGX", wp_name(i))] = rec(mk(y, inc, fl, tr))
    text = "\n".join(render_leg("LEGX", recs, WINDOW))
    # hand: the wp yearly sample is 0.10 .. 0.30 in steps of 0.05 -> median 0.20, p05 0.11, p95 0.29; r0 (0.20) has 3 of 5 at or below
    # hand: five paths are below the tail threshold -> min / median / max (0.100 / 0.200 / 0.300, no p05 / p95); r0 (0.20, 100, floor 500) strictly beats the yearly ratios 0.10 and 0.15, the incomes 50 and 75 and no floor (all 500)
    check("wp median" in text and "wp min" in text and "wp max" in text and "wp p05" not in text and "0.100" in text and "0.200" in text and "0.300" in text
          and "r0 BEATS (strictly) of the 5 wp paths: yearly 2, income* 2, shallower floor* 0" in text, "rendered leg table:\n" + text)
    check("wp x5" in text and "won 2, lost 2, tied 1 of 5" in text, "paired wp line against r0:\n" + text)
    check(any(line.split()[:2] == ["r0", "2.50"] for line in text.splitlines()) and any(line.split()[:2] == ["c0", "0.00"] for line in text.splitlines()), "the ticks column (millions) of the leg table:\n" + text)
    # hand: c0 earns 110 against r0's 100 on 41 trades against 40 with the same floor -> "income* +10, floor* +0, trades +1"; rev against c0: 105 - 110 = -5, trades 42 - 41 = +1
    check("(calendar artefact): yearly 0.200 -> 0.220" in text and "income* +10, floor* +0, trades +1" in text and "income* -5, floor* +0, trades +1" in text, "the paired reading lines:\n" + text)
    check("rev   vs c0" in text and "inv   vs r0" in text and "r0    vs real" in text and "c0    vs r0" in text and "rev   vs r0" not in text, "the pairs follow the design:\n" + text)
    check("equivalence of DISTRIBUTIONS" in render_report(recs, ("LEGX",), WINDOW), "the mirror warning is in the header")

    # the judged mini-run on hand-made records: all lines hold; break one thing at a time
    def mini_rec(inc, trades, ticks, sha=None, order=None, layer=None, floor=500.0, win=None):
        return {"numbers": mk(0.2, inc, floor, trades), "inputs": {"tape": {"ticks": ticks, "price_sha": sha}, "engine": {"tick_count": ticks}, "order": order, "layer": layer, "world_window": win or ["a", "b"]}}
    good = {("N", "real"): mini_rec(100.0, 40, 1000), ("N", "r0"): mini_rec(100.0, 40, 1000, "A"), ("N", "c0"): mini_rec(98.0, 39, 1000, "A", win=["c", "d"]),
            ("N", "rev"): mini_rec(70.0, 35, 1000, win=["c", "d"]), ("N", "inv"): mini_rec(90.0, 38, 1000),
            ("N", "wp01"): mini_rec(80.0, 37, 1000, "B", {"digest": "d1"}, {"joints": 5, "joint_mismatch_max": 0, "max_abs_shift": 12}),
            ("N", "wp02"): mini_rec(85.0, 36, 1000, "C", {"digest": "d2"}, {"joints": 5, "joint_mismatch_max": 0, "max_abs_shift": 9})}
    jl = judge_mini(good, "N", [])
    check(all(ok is not False for ok, _ in jl) and any("INSENSITIVE" in line for _, line in jl), "judge_mini on good records: %r" % ([l for ok, l in jl if ok is False],))
    # hand: c0 earns 98 against 100 on 39 trades against 40, same floor -> "-2 (-2.0%), trades -1, floor +0"; a real tape with 5 ticks more shows "+5"
    check(any("calendar artefact: c0 against r0 income -2 (-2.0%), trades -1, floor +0" in line for _, line in jl), "the calendar-artefact line: %r" % ([l for _, l in jl if "calendar" in l],))
    more_ticks = dict(good)
    more_ticks[("N", "real")] = mini_rec(100.0, 40, 1005)
    check(any("real against r0: ticks differ by +5" in line for _, line in judge_mini(more_ticks, "N", [])), "the tick difference of real against r0 has the wrong sign")
    # the engine's own tick count wins over the tape's: a world whose engine read 1005 ticks of a 1000-tick tape is not equal to the others; the seam repair must have fired (joints, zero mismatch, a shift)
    eng = dict(good)
    r_ = mini_rec(98.0, 39, 1000, "A", win=["c", "d"])
    r_["inputs"]["engine"]["tick_count"] = 1005
    eng[("N", "c0")] = r_
    check(any(ok is False and "tick counts of the synthetic kinds are equal" in line for ok, line in judge_mini(eng, "N", [])), "the engine's tick count must be compared, not the tape's")
    for lay in ({"joints": 5, "joint_mismatch_max": 3, "max_abs_shift": 12}, {"joints": 5, "joint_mismatch_max": 0, "max_abs_shift": 0}, {"joints": 0, "joint_mismatch_max": 0, "max_abs_shift": 12}):
        seam = dict(good)
        seam[("N", "wp01")] = mini_rec(80.0, 37, 1000, "B", {"digest": "d1"}, lay)
        check(any(ok is False and "seam repair fired" in line for ok, line in judge_mini(seam, "N", [])), "judge_mini must flag a seam repair that did not fire: %r" % (lay,))
    broken = dict(good)
    broken[("N", "c0")] = mini_rec(98.0, 39, 1000, "ZZ")
    check(any(ok is False and "c0 keeps the price path" in line for ok, line in judge_mini(broken, "N", [])), "judge_mini must catch a changed c0 path")
    broken = dict(good)
    broken[("N", "wp02")] = mini_rec(85.0, 36, 1000, "C", {"digest": "d1"}, {"joints": 5, "joint_mismatch_max": 0, "max_abs_shift": 9})
    check(any(ok is False and "orders differ" in line for ok, line in judge_mini(broken, "N", [])), "judge_mini must catch equal orders")
    broken = dict(good)
    broken[("N", "wp01")] = mini_rec(80.0, 37, 1000, "B", {"digest": "d1"}, {"joints": 5, "joint_mismatch_max": 0, "max_abs_shift": 12}, win=["x", "y"])
    check(any(ok is False and "real window" in line for ok, line in judge_mini(broken, "N", [])), "judge_mini must catch a wp judged on another window")
    broken = dict(good)
    del broken[("N", "inv")]
    check(judge_mini(broken, "N", [])[0][0] is False, "judge_mini must report a missing kind")
    check(any(ok is False and "world dir" in line for ok, line in judge_mini(good, "N", ["N_wp01"])), "judge_mini must report a leftover world dir")
    sens = dict(good)
    sens[("N", "real")] = mini_rec(103.0, 40, 1000)
    check(any(ok is None and "SENSITIVE" in line and "INSENSITIVE" not in line for ok, line in judge_mini(sens, "N", [])), "judge_mini must call a 3-dollar difference SENSITIVE")
    # the plan text: one fake leg, nothing is read from the disk
    pl = [{"leg": "NZDUSD", "facts": {"conv_symbol": None, "self_conv": False, "needs_pair": False}, "file": "x.parquet", "size_gb": 1.2, "ticks": 142.5e6, "conv_ticks": 0.0}]
    txt = render_plan(pl, WINDOW, 2, 10)
    check("NZDUSD" in txt and "wp01" in txt and "142.5 M ticks" in txt and "no tape was read" in txt, "render_plan")
    # the totals of the plan: 15 worlds (5 base kinds + 10 paths) summed from the per-world model, the stage added once, 2 workers halve the wall time
    ests = [estimate_world(142.5e6, k, "none", 0.0) for k in list(BASE_KINDS) + [wp_name(i) for i in range(1, 11)]]
    typ, lo_, hi_ = (sum(e[key] for e in ests) for key in ("typ_min", "lo_min", "hi_min"))
    stg = 142.5e6 / RATE_STAGE / 60.0
    want_leg = "leg total: 15 worlds, %.0f min typical (%.0f..%.0f) + stage %.0f min" % (typ, lo_, hi_, stg)
    want_all = "ALL LEGS ABOVE: %.1f h typical (%.1f..%.1f h) of worker time; with 2 workers about %.1f h wall (%.1f..%.1f h)" % ((typ + stg) / 60.0, (lo_ + stg) / 60.0, (hi_ + stg) / 60.0, (typ + stg) / 120.0, (lo_ + stg) / 120.0, (hi_ + stg) / 120.0)
    check(want_leg in txt and want_all in txt, "plan totals: wanted\n%s\n%s\nin\n%s" % (want_leg, want_all, txt))
    rows = [ln.split() for ln in txt.splitlines()]
    check("load 1.0 / stage 1.0 [inferred]" in txt and "stage 3.2 GB once per leg (~2.4 min)" in txt and any(r[:1] == ["rev"] for r in rows) and any(r[:1] == ["wp10"] for r in rows) and not any(r[:1] == ["wp05"] for r in rows)
          and "window 2022-06-01..2026-07-15" in txt and txt.count("(the other wpNN cost the same as wp01)") == 1, "plan: rates line, stage size, one row per base kind and for the first and last path, the window:\n" + txt)
    wl = [{"key": "L/r0", "cmd": ["py", "-u", "-X", "utf8", "script.py", "--one", "L", "r0"], "done": lambda: False}, {"key": "L/c0", "cmd": ["py", "-u", "-X", "utf8", "script.py", "--one", "L", "c0"], "done": lambda: True}]
    dtxt = describe_worlds(wl, limit=1)
    check(dtxt.endswith(chr(10)) and "2 worlds, 1 already done, 1 to run" in dtxt and "L/r0" in dtxt and "todo script.py --one L r0" in dtxt and "and 1 more" in dtxt and "L/c0" not in dtxt, "describe_worlds %r" % (dtxt,))


def _st_report_v3(check) -> None:
    """The reader's edits of 12.10 (R2, R3, R5, R6, R10 and the net price change): hand-made records, every expected value counted by hand."""
    # the tie band: control 0.20 -> band max(0.005, 0.004) = 0.005; control 1.0 -> 0.02; control -0.5 -> 0.01
    check(cmp_band(0.2049, 0.2) == 0 and cmp_band(0.2051, 0.2) == 1 and cmp_band(0.1951, 0.2) == 0 and cmp_band(0.1949, 0.2) == -1, "cmp_band around 0.20 (absolute band 0.005)")
    check(cmp_band(1.019, 1.0) == 0 and cmp_band(1.021, 1.0) == 1 and cmp_band(0.981, 1.0) == 0 and cmp_band(0.979, 1.0) == -1, "cmp_band around 1.0 (2% of the control)")
    check(cmp_band(-0.4905, -0.5) == 0 and cmp_band(-0.489, -0.5) == 1 and cmp_band(-0.5095, -0.5) == 0 and cmp_band(-0.5105, -0.5) == -1, "cmp_band around a negative control (the band follows |control|)")
    check(cmp_band(None, None) == 0 and cmp_band(None, 0.3) == -1 and cmp_band(0.3, None) == 1, "cmp_band with missing values")

    # the verdict with the band: control income 100, floor 500, yearly 0.20, trades 40
    def arm(y, inc, fl, tr):
        return {"yearly": y, "income": inc, "floor": fl, "trades": tr}
    ctl = arm(0.20, 100.0, 500.0, 40)
    rows = [{"card": ctl, "arm": a} for a in (arm(0.2005, 101.0, 505.0, 40), arm(0.15, 97.0, 511.0, 20), arm(0.40, 130.0, 400.0, 80), arm(0.1951, 98.1, 509.9, 40))]
    bv = band_verdict(rows)
    # hand: A1 and A4 are ties inside every band, A2 lost with a lower income (97 < 98) and a deeper floor (511 > 510), A3 won; floor ratios 1.01 1.022 0.8 1.0198 -> median 1.0149; income changes +1 -3 +30 -1.9 -> -0.45; trades ratios 1 .5 2 1 -> 1
    check((bv["won"], bv["lost"], bv["tied"], bv["n"], bv["floor_deeper"], bv["income_lower"]) == (1, 1, 2, 4, 1, 1), "band_verdict counts %r" % (bv,))
    check(abs(bv["floor_ratio_median"] - 1.0149) < 1e-9 and abs(bv["income_pct_median"] + 0.45) < 1e-9 and abs(bv["trades_ratio_median"] - 1.0) < 1e-12, "band_verdict medians %r" % (bv,))
    check(band_verdict([])["n"] == 0 and band_verdict([])["floor_ratio_median"] is None, "band_verdict on no rows")

    # the reference years and the yearly ratio on them
    check(reference_years({"r0": {"years": 4.1205}, "c0": {"years": 4.0903}}) == 4.1205 and reference_years({"real": {"years": 4.0}}) == 4.0 and reference_years({"r0": {"years": None}, "real": {"years": 3.9}}) == 3.9
          and reference_years({}) is None, "reference_years")
    check(abs(yearly_on({"income_s": 412.05, "floor_s": 100.0}, 4.1205) - 1.0) < 1e-9 and yearly_on({"income_s": 5.0, "floor_s": 0.0}, 4.0) is None and yearly_on({"income_s": 5.0, "floor_s": 3.0}, None) is None
          and yearly_on({"income_s": 5.0}, 4.0) is None, "yearly_on")
    # the net price change and the basket split
    tp = {"inputs": {"tape": {"first": [100.0, 100.1], "last": [110.0, 110.1]}}}
    check(abs(tape_change_pct(tp) - 10.0) < 1e-9 and tape_change_pct({"inputs": {"tape": {"ticks": 5}}}) is None and tape_change_pct({"inputs": {"tape": {"first": [0.0, 0.1], "last": [1.0, 1.1]}}}) is None and tape_change_pct({}) is None,
          "tape_change_pct")
    cyc = [{"closed": True, "profit": 5.0}, {"closed": True, "profit": -2.0}, {"closed": False, "profit": -10.0}, {"closed": False, "profit": None}, {"closed": True}]
    check(basket_split({"doc": {"cycles_raw": cyc}}) == (3.0, -10.0, 2) and basket_split({"doc": {}}) is None and basket_split({}) is None, "basket_split %r" % (basket_split({"doc": {"cycles_raw": cyc}}),))
    # the rows of the wp distribution and the strict comparison
    mn = (("min", 0), ("median", 50), ("max", 100))
    check(spread_rows(1) == mn and spread_rows(5) == mn and spread_rows(TAIL_MIN_N - 1) == mn and spread_rows(TAIL_MIN_N) == (("p05", 5), ("median", 50), ("p95", 95)), "spread_rows switches at %d paths" % TAIL_MIN_N)
    check(beats(0.2, [0.1, 0.2, 0.3]) == 1 and beats(500, [400, 500, 600], higher=False) == 1 and beats(1.0, []) == 0, "beats is strict and has a direction")

    # a leg by hand: r0 / c0 / c1 / rev and five wp paths
    def rec(income_s, floor_s, trades, years, scale=1.0, first=None, last=None, cycles=None, ticks=1_000_000):
        tape = {"ticks": ticks}
        if first:
            tape.update({"first": first, "last": last})
        r = {"numbers": {"income": income_s / scale, "floor": floor_s / scale, "trades": trades, "years": years, "scale": scale, "income_s": income_s, "floor_s": floor_s, "yearly": income_s / years / floor_s},
             "inputs": {"tape": tape, "engine": {"tick_count": ticks}, "order": None, "layer": None}}
        if cycles is not None:
            r["doc"] = {"cycles_raw": cycles}
        return r
    f0, l0, l1 = [100.0, 100.1], [126.1, 126.2], [137.5, 137.6]
    recs = {("LEGY", "r0"): rec(412.05, 100.0, 40, 4.1205, 1.0, f0, l0, [{"closed": True, "profit": 300.0}, {"closed": True, "profit": 150.0}, {"closed": False, "profit": -30.0}, {"closed": False, "profit": -7.95}]),
            ("LEGY", "c0"): rec(412.05, 100.0, 41, 4.0903, 1.0, f0, l0),
            ("LEGY", "c1"): rec(400.0, 120.0, 40, 4.1205, 1.0, f0, l1),
            ("LEGY", "rev"): rec(100.0, 80.0, 38, 4.0903, 2.0, l0, f0, [{"closed": True, "profit": 30.0}, {"closed": False, "profit": -5.0}])}
    wp_inc, wp_fl, wp_tr = (100.0, 200.0, 300.0, 450.0, 500.0), (300.0, 250.0, 200.0, 100.0, 90.0), (10, 20, 30, 40, 50)
    for i in range(5):
        closed = 100.0 * (i + 1) + 50.0
        recs[("LEGY", wp_name(i + 1))] = rec(wp_inc[i], wp_fl[i], wp_tr[i], 4.1205, 1.0, f0, l1, [{"closed": True, "profit": closed}, {"closed": False, "profit": wp_inc[i] - closed}])
    text = "\n".join(render_leg("LEGY", recs, WINDOW))
    lines = text.splitlines()

    def row(kind):
        return [ln.split() for ln in lines if ln.split()[:1] == [kind]][0]
    # hand: r0 yearly 412.05 / 4.1205 / 100 = 1.000, chg +26.1, closed* 450, open* -37.95 -> "-38", two baskets open; c0 on the SAME years: 1.000 (its own 4.0903 would give 1.007); rev scale 2: closed* 60, open* -10, yearly 100 / 4.1205 / 80 = 0.303, chg -20.7 (126.1 -> 100)
    check(row("r0")[5] == "1.000" and row("r0")[9] == "+26.1" and row("r0")[10] == "450" and row("r0")[11] == "-38" and row("r0")[12] == "2", "r0 row %r" % (row("r0"),))
    check(row("c0")[5] == "1.000" and row("c0")[9] == "+26.1" and row("c0")[10] == "-" and row("c0")[12] == "-", "c0 row on the reference years %r" % (row("c0"),))
    check(row("rev")[5] == "0.303" and row("rev")[9] == "-20.7" and row("rev")[10] == "60" and row("rev")[11] == "-10" and row("rev")[12] == "1", "rev row %r" % (row("rev"),))
    check("yearly = income* / 4.1205 years / floor*" in text, "the header names the one denominator")
    # five paths are below TAIL_MIN_N: min / median / max, no p05 / p95; trades 10 30 50, yearly (reference years) 0.081 .. 1.348, income* 100 300 500, floor* 90 200 300, chg +37.5, closed* 150 350 550, open* -50 -50 0
    check("wp min" in text and "wp median" in text and "wp max" in text and "wp p05" not in text and "wp p95" not in text, "min / median / max below %d paths:\n%s" % (TAIL_MIN_N, text))
    wrows ={ln.split()[1]: ln.split() for ln in lines if ln.split()[:1] == ["wp"] and ln.split()[1] in ("min", "median", "max")}
    check(wrows["min"][2:] == ["10", "0.081", "100", "90", "+37.5", "150", "-50"] and wrows["median"][2:] == ["30", "0.364", "300", "200", "+37.5", "350", "-50"] and wrows["max"][2:] == ["50", "1.348", "500", "300", "+37.5", "550", "0"],
          "wp rows %r" % (wrows,))
    # the net price change line: every wp path +37.5, c1 +37.5, r0 +26.1 -> the seam note is printed
    check("NET PRICE CHANGE (first bid to last bid, %): every wp path ends at the same price (chg% +37.5); c1 +37.5; r0 +26.1; the bid-to-bid seam repair drops the real weekend bid gaps" in text and "read wp against c1 for the order alone" in text, "net change line:\n" + text)
    # hand: r0 (yearly 1.0, income* 412.05, floor* 100) beats the wp yearly ratios 0.081 0.194 0.364 (not 1.092, 1.348), the incomes 100 200 300, and has a strictly shallower floor than 300 250 200 (not than 100 or 90); c1 (0.809, 400, 120) the same three
    check("r0 BEATS (strictly) of the 5 wp paths: yearly 3, income* 3, shallower floor* 3" in text and "c1 BEATS (strictly) of the 5 wp paths: yearly 3, income* 3, shallower floor* 3" in text, "BEATS lines:\n" + text)
    # hand: against c1 (band 0.016) the yearly ratios 0.081 0.194 0.364 lose, 1.092 and 1.348 win; incomes below 400 beyond 2%: 3; floors above 122.4: 3; floor ratios /120 -> median 1.667; income changes -75 -50 -25 +12.5 +25 -> -25.0; trades /40 -> 0.75
    check("vs c1 : won 2, lost 3, tied 0 of 5 by the yearly ratio; NUMERATOR income* lower in 3; DENOMINATOR floor* deeper in 3; median floor ratio x1.67, median income change -25.0%, median trades ratio x0.75" in text, "wp against c1:\n" + text)
    # hand: against r0 (band 0.02): the same 2 won / 3 lost; floors /100 -> median 2.00; income changes against 412.05 -> -27.2; trades /40 -> 0.75
    check("vs r0 : won 2, lost 3, tied 0 of 5 by the yearly ratio; NUMERATOR income* lower in 3; DENOMINATOR floor* deeper in 3; median floor ratio x2.00, median income change -27.2%, median trades ratio x0.75" in text, "wp against r0:\n" + text)
    # the paired lines use the reference years: c0 against r0 is a tie (1.000 -> 1.000), c1 against r0 loses (0.809 against 1.000)
    check("c0    vs r0   (calendar artefact): yearly 1.000 -> 1.000 (поровну)" in text and "c1    vs r0   (bid-to-bid seam: weekend gaps removed, a spread-widening step added at every seam, extra net drift): yearly 1.000 -> 0.809 (проиграла)" in text, "paired lines on the reference years:\n" + text)
    # twenty paths: the tails are percentiles
    many = dict(recs)
    for i in range(6, 21):
        many[("LEGY", wp_name(i))] = rec(100.0 + 10.0 * i, 150.0, 30, 4.1205, 1.0, f0, l1)
    t20 = "\n".join(render_leg("LEGY", many, WINDOW))
    check("wp p05" in t20 and "wp p95" in t20 and "wp min" not in t20 and "of the 20 wp paths" in t20, "p05 / p95 from %d paths on" % TAIL_MIN_N)
    # a leg without a document or a first / last tick prints dashes, not an error
    bare = {("LEGZ", "r0"): {"numbers": {"income": 1.0, "floor": 2.0, "trades": 3, "scale": 1.0, "income_s": 1.0, "floor_s": 2.0, "yearly": 0.1}, "inputs": {"tape": {"ticks": 1000}}}}
    tb = "\n".join(render_leg("LEGZ", bare, WINDOW))
    check(row_tokens(tb, "r0")[9:13] == ["-", "-", "-", "-"], "a record without document and tape ends prints dashes: %r" % (row_tokens(tb, "r0"),))
    rep = render_report(recs, ("LEGY",), WINDOW)
    check("READ THE NUMBERS WITH CARE" in rep and "100 units = 1 USD" in rep and "trades are closed baskets" in rep and "A paired difference inside the tie band is a tie." in rep and "wp against c1 is the effect of the ORDER alone" in rep, "the reading notes of the report")


def row_tokens(text: str, kind: str):
    return [ln.split() for ln in text.splitlines() if ln.split()[:1] == [kind]][0]


def _st_report_wg(check) -> None:
    """The wg family in the report: rows, the net price change that should equal r0's, BEATS against r0 only, the paired line against r0 only."""
    def rec(income_s, floor_s, trades, last, years=4.1205):
        return {"numbers": {"income": income_s, "floor": floor_s, "trades": trades, "years": years, "scale": 1.0, "income_s": income_s, "floor_s": floor_s, "yearly": income_s / years / floor_s},
                "inputs": {"tape": {"ticks": 1_000_000, "first": [100.0, 100.1], "last": [last, last + 0.1]}, "engine": {"tick_count": 1_000_000}, "order": None, "layer": None}}
    recs = {("LEGW", "r0"): rec(412.05, 100.0, 40, 126.1)}
    for i, (inc, fl, tr) in enumerate([(200.0, 250.0, 30), (300.0, 150.0, 35), (500.0, 90.0, 45)], 1):
        recs[("LEGW", wg_name(i))] = rec(inc, fl, tr, 126.1)
    text = "\n".join(render_leg("LEGW", recs, WINDOW))
    # hand: three paths -> min / median / max per column: yearly (4.1205 years) 200/4.1205/250 = 0.194, 300/4.1205/150 = 0.485, 500/4.1205/90 = 1.348; trades 30 35 45; incomes 200 300 500; floors 90 150 250; chg +26.1
    rows_ = {ln.split()[1]: ln.split() for ln in text.splitlines() if ln.split()[:1] == ["wg"] and ln.split()[1] in ("min", "median", "max")}
    check(rows_["min"][2:] == ["30", "0.194", "200", "90", "+26.1", "-", "-"] and rows_["median"][2:] == ["35", "0.485", "300", "150", "+26.1", "-", "-"] and rows_["max"][2:] == ["45", "1.348", "500", "250", "+26.1", "-", "-"], "wg rows %r" % (rows_,))
    check("wp min" not in text and "vs c1" not in text and "wp x" not in text, "no wp family when there are no wp records:\n" + text)
    check("NET PRICE CHANGE (first bid to last bid, %): every wg path ends at the same price (chg% +26.1); r0 +26.1" in text and "weekend gaps travel" not in text, "wg ends where r0 ends: no note:\n" + text)
    check("r0 BEATS (strictly) of the 3 wg paths: yearly 2, income* 2, shallower floor* 2" in text and "c1 BEATS" not in text, "BEATS against r0 only:\n" + text)
    check("wg x3   vs r0 : won 1, lost 2, tied 0 of 3 by the yearly ratio; NUMERATOR income* lower in 2; DENOMINATOR floor* deeper in 2; median floor ratio x1.50, median income change -27.2%, median trades ratio x0.88" in text, "wg against r0:\n" + text)
    near_wg = dict(recs)
    for i_ in (1, 2, 3):
        near_wg[("LEGW", wg_name(i_))] = rec(200.0 + 100.0 * i_, 250.0 - 50.0 * i_, 30 + 5 * i_, 126.13)         # 0.03 points above r0: more than the wg allowance of 0.005
    tnear = "\n".join(render_leg("LEGW", near_wg, WINDOW))
    check("the weekend gaps travel with their weeks, so wg should end where r0 ends" in tnear, "a wg that ends 0.03 points from r0 is flagged:\n" + tnear)
    withc1 = dict(recs)
    withc1[("LEGW", "c1")] = rec(400.0, 120.0, 40, 137.5)
    tc1 = "\n".join(render_leg("LEGW", withc1, WINDOW))
    nl = [ln for ln in tc1.splitlines() if "NET PRICE CHANGE" in ln][0]
    check("c1" not in nl and "r0 +26.1" in nl, "the wg net change line names r0 only: %r" % (nl,))
    far = dict(recs)
    far[("LEGW", "wg01")] = rec(200.0, 250.0, 30, 130.0)
    tf = "\n".join(render_leg("LEGW", far, WINDOW))
    check("wg chg% from +26.1 to +30.0" in tf and "the weekend gaps travel with their weeks, so wg should end where r0 ends" in tf, "a wg path that ends elsewhere is flagged:\n" + tf)


def _st_report_edges(check) -> None:
    """Edges and defaults that the strict mutants of the reader's edits (12.10) found untested."""
    # cmp_band exactly on the edge of the absolute band is a tie; a control of 0 has the band 0.005
    check(cmp_band(0.005, 0.0) == 0 and cmp_band(-0.005, 0.0) == 0 and cmp_band(0.0051, 0.0) == 1 and cmp_band(-0.0051, 0.0) == -1, "cmp_band on the edge of the absolute band")

    def arm(y, inc, fl, tr):
        return {"yearly": y, "income": inc, "floor": fl, "trades": tr}
    edge = band_verdict([{"card": arm(0.2, 100.0, 100.0, 40), "arm": arm(0.2, 98.0, 102.0, 40)}])
    check(edge["floor_deeper"] == 0 and edge["income_lower"] == 0, "band_verdict: a floor exactly 2 percent deeper and an income exactly 2 percent lower are inside the band %r" % (edge,))
    zero = band_verdict([{"card": arm(0.2, 0.0, 0.0, 0), "arm": arm(0.3, 5.0, 5.0, 3)}, {"card": arm(0.2, 0.5, 0.5, 1), "arm": arm(0.2, 1.0, 1.0, 2)}])
    # hand: the first row has no positive control floor, income or trades (left out of the medians, no division by zero); the second gives floor ratio 2.0, income change +100%, trades ratio 2.0;
    # both arms' floors are deeper (5 > 0, 1.0 > 0.51), no arm income is lower (5 against 0, 1.0 against 0.5)
    check(zero["floor_ratio_median"] == 2.0 and zero["income_pct_median"] == 100.0 and zero["trades_ratio_median"] == 2.0 and zero["floor_deeper"] == 2 and zero["income_lower"] == 0, "band_verdict with a zero control %r" % (zero,))
    check(reference_years({"r0": {"years": 0.5}}) == 0.5 and yearly_on({"income_s": 5.0, "floor_s": 2.0}, 0.5) == 5.0 and yearly_on({"income_s": 5.0, "floor_s": 0.5}, 2.0) == 5.0, "a half-year window and a floor below 1 are legitimate")
    check(tape_change_pct({"inputs": {"tape": {"first": [1.0, 1.1]}}}) is None and tape_change_pct({"inputs": {"tape": {"last": [1.0, 1.1]}}}) is None, "a tape with only one end has no net change")
    wv = world_view({"numbers": {"income": 2.0, "floor": 1.0, "trades": 1, "income_s": 2.0, "floor_s": 1.0, "yearly": 0.5}, "doc": {"cycles_raw": [{"closed": True, "profit": 3.0}]}}, None)
    check(wv["scale"] == 1.0 and wv["closed_s"] == 3.0 and wv["yearly"] == 0.5, "a record without a scale is scale 1: %r" % (wv,))

    def rec(income_s, floor_s, trades, last, years=4.1205, first=100.0):
        return {"numbers": {"income": income_s, "floor": floor_s, "trades": trades, "years": years, "scale": 1.0, "income_s": income_s, "floor_s": floor_s, "yearly": income_s / years / floor_s},
                "inputs": {"tape": {"ticks": 1_000_000, "first": [first, first + 0.1], "last": [last, last + 0.1]}, "engine": {"tick_count": 1_000_000}, "order": None, "layer": None}}
    base = {("LEGE", "r0"): rec(412.05, 100.0, 40, 126.1)}
    near = dict(base)
    near[("LEGE", "wp01")] = rec(300.0, 150.0, 30, 126.1)
    near[("LEGE", "wp02")] = rec(300.0, 150.0, 30, 126.1000015)      # 1.5e-6 percent apart: not the same price
    tn = "\n".join(render_leg("LEGE", near, WINDOW))
    check("wp chg% from +26.1 to +26.1" in tn and "window %s..%s" % WINDOW in tn and "tie band of 2% of the control's (at least 0.005)" in tn, "chg values 1.5e-6 percent apart are not the same price; the header names the window and the band:\n" + tn)
    far = dict(base)
    far[("LEGE", "wp01")] = rec(300.0, 150.0, 30, 126.17)             # 0.07 percentage points above r0: more than 0.05, less than 0.1
    check("so wp and c1 end at another price than r0" in "\n".join(render_leg("LEGE", far, WINDOW)), "a net change 0.07 points above r0 is flagged")
    same = dict(base)
    same[("LEGE", "wp01")] = rec(300.0, 150.0, 30, 126.12)            # 0.02 points: inside the allowance of 0.05
    tsame = "\n".join(render_leg("LEGE", same, WINDOW))
    check("so wp and c1 end at another price than r0" not in tsame and "descriptive only" not in tsame, "a net change 0.02 points above r0 is not flagged and the r0 line is not marked descriptive:\n" + tsame)
    check("descriptive only: wp ends at another price than r0" in "\n".join(render_leg("LEGE", far, WINDOW)), "a wp that ends elsewhere marks its r0 line descriptive")
    # the band label rounds: a tie of 0.029 is '3%', not the truncated '2%'
    keep_tie = globals()["TIE"]
    labels = {}
    try:
        for tie_value in (0.029, 0.0449):
            globals()["TIE"] = tie_value
            labels[tie_value] = "\n".join(render_leg("LEGE", base, WINDOW))
    finally:
        globals()["TIE"] = keep_tie
    check("tie band of 3% of the control's" in labels[0.029] and "tie band of 4% of the control's" in labels[0.0449], "the band label is round(100 * TIE): 2.9 -> 3, 4.49 -> 4:\n" + labels[0.029])
    check("source window %s..%s" % WINDOW in render_report(base, ("LEGE",), WINDOW), "the origin line names the window")
    rules = render_report(base, ("LEGE",), WINDOW)
    check("ПРОИСХОЖДЕНИЕ:" in "\n".join(rules.splitlines()[:8]) and "окно %s..%s" % WINDOW in rules.splitlines()[1], "the report carries the provenance stamp in its head (T-279): %r" % (rules.splitlines()[1][:160],))
    check("r0 is the baseline of inv and wg (wp is read against c1)" in rules and "keeps the widened opening spread" in rules and "also removes the opening spread widening" not in rules, "the reading rules after the reader's round 4")
    real_long = rec(450.0, 100.0, 40, 126.1)
    real_long["inputs"]["tape"]["ticks"] = 1_000_000 + 142
    sameticks = dict(base)
    sameticks[("LEGE", "real")] = rec(450.0, 100.0, 40, 126.1)
    moreticks = dict(base)
    moreticks[("LEGE", "real")] = real_long
    t_same = "\n".join(render_leg("LEGE", sameticks, WINDOW))
    t_more = "\n".join(render_leg("LEGE", moreticks, WINDOW))
    check("+142 ticks against r0: the raw tape is not cut at date_to" in t_more and "ticks against r0" not in t_same, "the raw real tape's extra ticks are named:\n" + t_more)
    c0_long = rec(450.0, 100.0, 40, 126.1)
    c0_long["inputs"]["tape"]["ticks"] = 1_000_000 + 7
    c0ticks = dict(base)
    c0ticks[("LEGE", "c0")] = c0_long
    check("ticks against r0" not in "\n".join(render_leg("LEGE", c0ticks, WINDOW)), "only the raw real tape gets the tick-count note")
    only_real = {("LEGE", "real"): real_long}
    check("ticks against r0" not in "\n".join(render_leg("LEGE", only_real, WINDOW)), "a leg with the raw tape and without r0 prints no note and does not fail")
    # a control with a negative income has no income change in percent: a dash, not '-%'
    negc = {("LEGE", "r0"): rec(412.05, 100.0, 40, 126.1), ("LEGE", "c1"): rec(-50.0, 100.0, 40, 137.5), ("LEGE", "wp01"): rec(100.0, 100.0, 40, 137.5)}
    tneg = "\n".join(render_leg("LEGE", negc, WINDOW))
    check("vs c1 : won 1, lost 0, tied 0 of 1 by the yearly ratio; NUMERATOR income* lower in 0; DENOMINATOR floor* deeper in 0; median floor ratio x1.00, median income change -, median trades ratio x1.00" in tneg and "-%" not in tneg, "no percent without a control income:\n" + tneg)
    # the descriptive wp-against-r0 line, and the tie noise of r0 against real in percent
    check("r0 BEATS (strictly) of the 1 wp paths: yearly 1, income* 1, shallower floor* 0 (a higher yearly ratio and income*, a lower floor* is better) [descriptive only: wp ends at another price than r0]" in tneg
          and "c1 BEATS (strictly) of the 1 wp paths: yearly 0, income* 0, shallower floor* 0 (a higher yearly ratio and income*, a lower floor* is better)\n" in tneg + "\n", "BEATS lines:\n" + tneg)
    withreal = dict(base)
    withreal[("LEGE", "real")] = rec(450.0, 100.0, 40, 126.1)
    treal = "\n".join(render_leg("LEGE", withreal, WINDOW))
    check("r0    vs real (tie noise of the decimal rewrite): yearly 1.092 -> 1.000 (проиграла); income* -38, floor* +0, trades +0 [yearly -8.4%: the tie noise of the decimal rewrite on this leg" in treal, "the tie noise of the rewrite in percent:\n" + treal)
    # a missing yearly ratio on either side prints no noise suffix and does not crash (a floor of 0 has no ratio)
    for which in ("real", "r0"):
        broken = dict(withreal)
        rb = rec(450.0, 100.0, 40, 126.1) if which == "real" else rec(412.05, 100.0, 40, 126.1)
        rb["numbers"]["floor_s"] = 0.0
        rb["numbers"]["floor"] = 0.0
        broken[("LEGE", which)] = rb
        tb = "\n".join(render_leg("LEGE", broken, WINDOW))
        line = [ln for ln in tb.splitlines() if "vs real" in ln][0]
        check("[yearly" not in line and "yearly" in line, "no noise suffix without a yearly ratio (%s has floor 0): %r" % (which, line))


def _st_pilot_flow(check) -> None:
    """run_pilot with the heavy parts replaced: the defaults, the closed gate, the list of legs to stage."""
    g = globals()
    keep = {k: g[k] for k in ("gate_wait", "make_worlds", "prestage", "run_pool", "load_records", "render_report")}
    seen = {}

    def fake_make(legs, kinds, window, normalize, conv, scratch, records, main_cache, keep_sidecars=False, real_legs=None, **kw):
        seen["kinds"] = list(kinds)
        seen["normalize"] = normalize
        seen["keep_sidecars"] = keep_sidecars
        return [{"leg": "AAA", "kind": "real"}, {"leg": "AAA", "kind": "r0"}, {"leg": "BBB", "kind": "real"}]

    def fake_pre(legs, window, normalize, scratch, runner=None, log=print):
        seen["staged"] = list(legs)
        return 0
    try:
        g["gate_wait"] = lambda label, log, gate: True
        g["make_worlds"] = fake_make
        g["prestage"] = fake_pre
        g["run_pool"] = lambda worlds, **kw: 0
        g["load_records"] = lambda records, window, legs: {}
        g["render_report"] = lambda recs, legs, window, set_tag="": "REPORT"
        rc = run_pilot(("AAA", "BBB"), 2, 2, log=lambda m: None)
        check(rc == 0 and seen["kinds"] == ["real", "r0", "c0", "rev", "inv", "wp01", "wp02"] and seen["normalize"] is True and seen["keep_sidecars"] is False, "run_pilot defaults %r" % (seen,))
        check(seen["staged"] == ["AAA"], "only the legs with a synthetic world are staged: %r" % (seen["staged"],))
        run_pilot(("AAA",), 1, 2, with_c1=True, wg=2, log=lambda m: None)
        check(seen["kinds"] == ["real", "r0", "c0", "c1", "rev", "inv", "wp01", "wg01", "wg02"], "run_pilot with c1 and wg %r" % (seen["kinds"],))
        g["gate_wait"] = lambda label, log, gate: False
        seen.clear()
        check(run_pilot(("AAA",), 1, 2, log=lambda m: None) == 3 and "kinds" not in seen, "a closed gate returns 3 before any world is made")
    finally:
        g.update(keep)


def _st_tail_reads(check) -> None:
    """move_weeks(carry_gaps=True): where the tail bid of a block's source predecessor is read from, and the strict order of block times."""
    digits = 5

    def mk_load(populated):
        def load(s_, e_):
            ds = [d_ for d_ in range(s_, e_) if d_ in populated]
            if not ds:
                return np.empty(0, np.int64), np.empty(0, np.float64), np.empty(0, np.float64)
            return (np.array([d_ * NS_DAY + 3600 * NS_SEC for d_ in ds], dtype=np.int64), np.array([1.0 + 0.0001 * d_ for d_ in ds]), np.array([1.0001 + 0.0001 * d_ for d_ in ds]))
        return load
    lay = week_layout(21, 0)                                           # three Monday-aligned weeks, no partial blocks; one tick a day, the bid of day d is 100000 + 10 d points
    # every day populated, identity order: the tail of week w-1 is its day 7w-1, so every shift is 0 and every gap is the step to the next day (10 points)
    st = new_week_stats()
    list(move_weeks(mk_load(set(range(21))), lay, [0, 1, 2], digits, st, carry_gaps=True))
    check(st["price_shifts"] == [0, 0, 0] and st["gaps"] == [10, 10], "tail of a fully populated week: shifts %r gaps %r" % (st["price_shifts"], st["gaps"]))
    # the last three days of week 0 are empty: the tail is day 3, so week 1 keeps a gap of 4 steps (40 points)
    st = new_week_stats()
    list(move_weeks(mk_load(set(range(21)) - {4, 5, 6}), lay, [0, 1, 2], digits, st, carry_gaps=True))
    check(st["price_shifts"] == [0, 0, 0] and st["gaps"] == [40, 10], "tail of a week whose last days are empty: shifts %r gaps %r" % (st["price_shifts"], st["gaps"]))
    # week 1 has no tick at all: it is skipped, and week 2 carries the gap over the empty week (the previous TICK of the source is day 6: gap 100140 - 100060 = 80, shift 0), so the identity order is the source
    st = new_week_stats()
    pop3 = set(range(21)) - set(range(7, 14))
    got3 = list(move_weeks(mk_load(pop3), lay, [0, 1, 2], digits, st, carry_gaps=True))
    exp3 = [100000 + 10 * d_ for d_ in sorted(pop3)]
    check(st["blocks_empty"] == 1 and st["gaps"] == [80] and st["price_shifts"] == [0, 0] and [int(round(x * 1e5)) for x in np.concatenate([g[1] for g in got3])] == exp3,
          "an empty week's gap is carried by its successor, the identity order is the source: empty %r gaps %r shifts %r" % (st["blocks_empty"], st["gaps"], st["price_shifts"]))
    check(st["joint_mismatch_max"] == 0 and st["max_abs_gap"] == 80, "the mismatch is the deviation from the intended joint (0), max_abs_gap is the largest real gap: %r %r" % (st["joint_mismatch_max"], st["max_abs_gap"]))
    # the only tick of week 0 is on its FIRST day: the tail is still found there (week 1 keeps a gap of 7 steps = 70 points), the reading does not stop one day early
    st = new_week_stats()
    list(move_weeks(mk_load(set(range(21)) - set(range(1, 7))), lay, [0, 1, 2], digits, st, carry_gaps=True))
    check(st["price_shifts"] == [0, 0, 0] and st["gaps"] == [70, 10], "tail on the first day of the predecessor: shifts %r gaps %r" % (st["price_shifts"], st["gaps"]))
    # block times: a block that starts at the very tick the previous one ended on is allowed, one that starts before it is refused
    lay2 = {"first": None, "weeks": [(0, 1), (1, 2)], "last": None}

    def mk_load2(second_start):
        data = {0: (np.array([100, 200], dtype=np.int64), np.array([1.0, 1.1]), np.array([1.0001, 1.1001])), 1: (np.array([second_start, 300], dtype=np.int64), np.array([1.2, 1.3]), np.array([1.2001, 1.3001]))}
        return lambda s_, e_: data[s_]
    check(len(list(move_weeks(mk_load2(200), lay2, [0, 1], digits, new_week_stats()))) == 2, "a block that starts at the very tick the previous one ended on is allowed")
    try:
        list(move_weeks(mk_load2(150), lay2, [0, 1], digits, new_week_stats()))
        check(False, "a block that starts before the previous one ended must be refused")
    except AssertionError:
        pass


def _st_report_ns_ds(check) -> None:
    """The swap-off rows and pairs and the ds family in the report, by hand."""
    def rec(income_s, floor_s, trades, last, years=4.1205):
        return {"numbers": {"income": income_s, "floor": floor_s, "trades": trades, "years": years, "scale": 1.0, "income_s": income_s, "floor_s": floor_s, "yearly": income_s / years / floor_s},
                "inputs": {"tape": {"ticks": 1_000_000, "first": [100.0, 100.1], "last": [last, last + 0.1]}, "engine": {"tick_count": 1_000_000}, "order": None, "layer": None}}
    recs = {("LEGS", "r0"): rec(412.05, 100.0, 40, 126.1), ("LEGS", "r0_ns"): rec(300.0, 100.0, 38, 126.1), ("LEGS", "c0_ns"): rec(300.0, 100.0, 38, 126.1),
            ("LEGS", "rev_ns"): rec(-50.0, 100.0, 30, 80.0), ("LEGS", "inv_ns"): rec(-50.0, 100.0, 30, 74.0)}
    for i, (inc, fl, tr) in enumerate([(200.0, 250.0, 30), (300.0, 150.0, 35), (500.0, 90.0, 45)], 1):
        recs[("LEGS", ds_name(i))] = rec(inc, fl, tr, 126.1)
    text = "\n".join(render_leg("LEGS", recs, WINDOW))
    lines = text.splitlines()
    ns_line = [ln for ln in lines if ln.split()[:1] == ["r0_ns"]][0]
    check(ns_line.rstrip().endswith("swap off") and ns_line.split()[5] == "0.728", "the swap-off row carries its note and the yearly ratio on the reference years: %r" % (ns_line,))
    check("r0_ns vs r0   (swap switched OFF on the real order: the swap book): yearly 1.000 -> 0.728 (проиграла)" in text, "r0_ns against r0:\n" + text)
    check("c0_ns vs r0_ns (calendar artefact, swap off): yearly 0.728 -> 0.728 (поровну)" in text, "c0_ns against r0_ns:\n" + text)
    check("inv_ns vs r0_ns (price mirror, swap off): yearly 0.728 -> -0.121 (проиграла)" in text and "rev_ns vs c0_ns (time reversal, swap off): yearly 0.728 -> -0.121 (проиграла)" in text, "inv_ns and rev_ns against the swap-off controls:\n" + text)
    check("wp paths" not in text and "wg paths" not in text and "ds paths: 3" in text, "only the ds family is present")
    rows_ = {ln.split()[1]: ln.split() for ln in lines if ln.split()[:1] == ["ds"] and ln.split()[1] in ("min", "median", "max")}
    check(rows_["min"][2:] == ["30", "0.194", "200", "90", "+26.1", "-", "-"] and rows_["max"][2:] == ["45", "1.348", "500", "250", "+26.1", "-", "-"], "ds rows %r" % (rows_,))
    check("every ds path ends at the same price (chg% +26.1); r0 +26.1" in text and "r0 BEATS (strictly) of the 3 ds paths: yearly 2, income* 2, shallower floor* 2" in text, "ds net change / BEATS:\n" + text)
    check("ds x3   vs r0 : won 1, lost 2, tied 0 of 3 by the yearly ratio; NUMERATOR income* lower in 2; DENOMINATOR floor* deeper in 2; median floor ratio x1.50, median income change -27.2%, median trades ratio x0.88" in text, "ds against r0:\n" + text)
    check("dsNN = the days inside every full week shuffled" in render_report(recs, ("LEGS",), WINDOW) and "r0_ns against r0 is the swap book" in render_report(recs, ("LEGS",), WINDOW), "the report names the new kinds")
    # the notes of a row that is also stopped out: both words, in this order
    stopped = dict(recs)
    st_rec = rec(300.0, 100.0, 38, 126.1)
    st_rec["numbers"]["stopped_out"] = True
    stopped[("LEGS", "r0_ns")] = st_rec
    ln_ns = [ln for ln in "\n".join(render_leg("LEGS", stopped, WINDOW)).splitlines() if ln.split()[:1] == ["r0_ns"]][0]
    check(ln_ns.rstrip().endswith("STOPPED OUT swap off"), "a stopped-out swap-off row names both: %r" % (ln_ns,))
    real_stop = rec(450.0, 100.0, 40, 126.1)
    real_stop["inputs"]["tape"]["ticks"] = 1_000_000 + 142
    real_stop["numbers"]["stopped_out"] = True
    rs = {("LEGS", "r0"): rec(412.05, 100.0, 40, 126.1), ("LEGS", "real"): real_stop}
    ln_real = [ln for ln in "\n".join(render_leg("LEGS", rs, WINDOW)).splitlines() if ln.split()[:1] == ["real"]][0]
    check(ln_real.rstrip().endswith("STOPPED OUT +142 ticks against r0: the raw tape is not cut at date_to"), "a stopped-out raw real row names both: %r" % (ln_real,))
    # the document: swap flag (default on), static, the champion and the window
    fake_raw = _st_fake_raw({"date_from": "2022-06-01", "date_to": "2022-06-29"})
    d_on = build_document("LEGX", ("2022-06-01", "2022-06-29"), ("CAT", "abcd1234"), fake_raw)
    d_off = build_document("LEGX", ("2022-06-01", "2022-06-29"), ("CAT", "abcd1234"), fake_raw, swap_on_=False)
    check(d_on["swap"] == "on" and d_off["swap"] == "off" and d_on["static"] is True and d_on["catalog"] == "CAT" and d_on["run_id"] == "abcd1234" and d_on["symbol"] == "LEGX"
          and d_on["window"] == ["2022-06-01", "2022-06-29"] and d_on["arm"] == "static" and d_on["deposit"] == DEPOSIT, "build_document fields %r" % ({k: d_on[k] for k in ("swap", "static", "catalog", "run_id", "symbol", "window")},))


def _st_sets(check, tmp: str) -> None:
    """T-593 (4): the unselected sets: the patch resolver, the records root, the identity, the request and the document of a run, the command and the work list, the report line."""
    import types
    fake9 = types.ModuleType("t509_rank_transfer")
    fake9.load_cands = lambda sym, source="pool": {"chosen": ["champion", "f_aaaa1111", "f_bbbb2222"], "patch": {"f_aaaa1111": {"grid_step_base_pips_buy": 12}, "f_bbbb2222": {"grid_step_base_pips_buy": 30}}}
    old9 = sys.modules.get("t509_rank_transfer")
    sys.modules["t509_rank_transfer"] = fake9
    try:
        check(set_patch_of("L", "fresh1") == {"name": "f_aaaa1111", "patch": {"grid_step_base_pips_buy": 12}} and set_patch_of("L", "fresh2")["name"] == "f_bbbb2222", "set_patch_of picks the K-th non-champion candidate")
        for bad in ("fresh0", "fresh", "fresh1x", "base", "fresh3", "Fresh1", ""):
            try:
                set_patch_of("L", bad)
                check(False, "set_patch_of accepted %r" % (bad,))
            except ValueError:
                pass
        check(set_records("R", "fresh1").endswith("set_fresh1") and set_records("R", "") == "R", "set_records")
        idc = identity_of("L", "r0", 0, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1})
        ids = identity_of("L", "r0", 0, WINDOW, True, "flat", ("C", "abcdefgh1"), {"file": "f", "size": 1}, "f_aaaa1111", {"use_adx_gate": False, "grid_step_base_pips_buy": 12})
        check("set" not in idc and idc["patch"] == {"use_adx_gate": False} and ids["set"] == "f_aaaa1111" and ids["patch"] == {"use_adx_gate": False, "grid_step_base_pips_buy": 12} and ids != idc, "identity of a set differs, the champion's has no 'set' key")
        check(world_command("L", "r0", set_tag="fresh2")[-2:] == ["--set", "fresh2"] and "--set" not in world_command("L", "r0"), "world_command carries the set")
        check("--no-normalize" not in world_command("L", "r0") and "--keep-sidecars" not in world_command("L", "r0") and "--conv" not in world_command("L", "r0") and "--seed" not in world_command("L", "r0"), "world_command defaults")
        # a world through run_world with a fake runner: request, document, record location, inputs
        tc = _tc()
        digits, pip = 5, 1e-4
        d0, d1 = dt.datetime(2022, 6, 1), dt.datetime(2022, 6, 29)
        window = (day_str(d0), day_str(d1))
        main_cache = os.path.join(tmp, "smain")
        scr = os.path.join(tmp, "sscratch")
        recs = os.path.join(tmp, "srecords")
        os.makedirs(main_cache)
        _st_make_source(tc._cache_path("TSTUSD", d0, d1, main_cache), digits, d0, 28)
        facts = {"leg": "TSTUSD", "point": 1e-5, "pip": pip, "digits": 5, "profit_ccy": "USD", "conv_symbol": None, "conv_inverse": False, "self_conv": False, "needs_pair": False}
        seen_req = []

        def fake(req):
            seen_req.append(dict(req))
            return _st_fake_raw(req)
        kw = dict(scratch=scr, records=recs, main_cache=main_cache, facts=facts, conv_facts=None, champion_fn=lambda leg: ("CAT", "abcd1234"), log=lambda m: None)
        p_set = run_world("TSTUSD", "r0", window=window, runner=fake, set_tag="fresh1", **kw)
        p_champ = run_world("TSTUSD", "r0", window=window, runner=fake, **kw)
        r_set, r_champ = read_json_gz(p_set), read_json_gz(p_champ)
        check(p_set == record_path(set_records(recs, "fresh1"), "TSTUSD", "r0", window) and p_champ == record_path(recs, "TSTUSD", "r0", window) and "set_fresh1" in p_set and "set_" not in p_champ and p_set != p_champ, "the set's record lives in its own directory: %r %r" % (p_set, p_champ))
        check(seen_req[0]["patch"] == {"use_adx_gate": False, "grid_step_base_pips_buy": 12} and seen_req[1]["patch"] == {"use_adx_gate": False}, "the request carries the merged patch for the set and PATCH for the champion: %r" % ([r["patch"] for r in seen_req],))
        check(r_set["doc"]["config_patch"] == {"use_adx_gate": False, "grid_step_base_pips_buy": 12} and r_champ["doc"]["config_patch"] == {"use_adx_gate": False} and r_set["identity"]["set"] == "f_aaaa1111" and "set" not in r_champ["identity"]
              and r_set["inputs"]["set"] == {"tag": "fresh1", "name": "f_aaaa1111", "patch": {"grid_step_base_pips_buy": 12}} and r_champ["inputs"]["set"] is None, "document / identity / inputs of a set and of the champion")
        n_calls = len(seen_req)
        run_world("TSTUSD", "r0", window=window, runner=fake, set_tag="fresh1", **kw)
        check(len(seen_req) == n_calls, "the same set resumes from its own record")
        run_world("TSTUSD", "r0", window=window, runner=fake, set_tag="fresh2", **kw)
        check(len(seen_req) == n_calls + 1 and read_json_gz(record_path(set_records(recs, "fresh2"), "TSTUSD", "r0", window))["identity"]["set"] == "f_bbbb2222", "another set is another record")
        # the work list
        wl = make_worlds(("TSTUSD",), ["r0", "wg01"], window, True, None, scr, recs, main_cache, False, ("TSTUSD",), champion_fn=lambda leg: ("CAT", "abcd1234"), facts_fn=lambda lg, mc: facts,
                         source_fn=lambda lg: tc._cache_path(lg, d0, d1, main_cache), set_tag="fresh1")
        check([w["key"] for w in wl] == ["TSTUSD/fresh1/r0", "TSTUSD/fresh1/wg01"] and wl[0]["done"]() and not wl[1]["done"]() and wl[1]["cmd"][-2:] == ["--set", "fresh1"], "work list of a set: %r" % ([w["key"] for w in wl],))
        wc = make_worlds(("TSTUSD",), ["r0"], window, True, None, scr, recs, main_cache, False, ("TSTUSD",), champion_fn=lambda leg: ("CAT", "abcd1234"), facts_fn=lambda lg, mc: facts,
                         source_fn=lambda lg: tc._cache_path(lg, d0, d1, main_cache))
        check(wc[0]["key"] == "TSTUSD/r0" and wc[0]["done"]() and "--set" not in wc[0]["cmd"], "work list of the champion is unchanged")
        wd = make_worlds(("TSTUSD",), ["r0"], window, True, None, scr, recs, main_cache, champion_fn=lambda leg: ("CAT", "abcd1234"), facts_fn=lambda lg, mc: facts, source_fn=lambda lg: tc._cache_path(lg, d0, d1, main_cache))
        check("--keep-sidecars" not in wd[0]["cmd"] and "--no-normalize" not in wd[0]["cmd"], "make_worlds defaults: sidecars are not kept")
        # the report line
        rr = load_records(set_records(recs, "fresh1"), window, ("TSTUSD",))
        txt = render_report(rr, ("TSTUSD",), window, "fresh1")
        def mini_rec(name):
            return {"numbers": {"income": 1.0, "floor": 1.0, "trades": 1, "years": 4.0, "scale": 1.0, "income_s": 1.0, "floor_s": 1.0, "yearly": 0.25}, "inputs": {"tape": {"ticks": 10}, "set": ({"tag": "fresh1", "name": name, "patch": {}} if name else None)}}
        two = render_report({("LEGA", "r0"): mini_rec("f_legA"), ("LEGB", "r0"): mini_rec("f_legB")}, ("LEGA", "LEGB"), window, "fresh1")
        one_set = render_report({("LEGA", "r0"): mini_rec(None), ("LEGB", "r0"): mini_rec("f_legB")}, ("LEGA", "LEGB"), window, "fresh1")
        check("LEGA f_legA, LEGB f_legB;" in two.splitlines()[2] and "LEGB f_legB" in one_set.splitlines()[2] and "LEGA f_" not in one_set.splitlines()[2], "two legs with two sets: each leg names its own: %r %r" % (two.splitlines()[2][-200:], one_set.splitlines()[2][-200:]))
        check("SET fresh1: an UNSELECTED set" in txt.splitlines()[2] and "TSTUSD f_aaaa1111" in txt.splitlines()[2] and "1-th" in txt.splitlines()[2] and "SET " not in render_report(rr, ("TSTUSD",), window), "the report names the set")
    finally:
        if old9 is None:
            sys.modules.pop("t509_rank_transfer", None)
        else:
            sys.modules["t509_rank_transfer"] = old9
    import inspect as _insp
    check('config_patch=dict(req.get("patch") or PATCH)' in _insp.getsource(engine_runner), "engine_runner hands the patch of the request to the engine")


def _st_plumbing(check, tmp: str) -> None:
    """The engine-level identity control: the judge on hand-made records, and the runner's flow with a fake world runner (no engine, no tape)."""
    def rec(income, floor, trades, yearly=0.2, ticks=1000):
        return {"numbers": {"income": income, "floor": floor, "trades": trades, "yearly": yearly}, "inputs": {"engine": {"tick_count": ticks}, "tape": {"ticks": ticks}}}
    base = rec(1000.0, 400.0, 50)
    # hand: |1000 - 1002| / 1002 = 0.001996; a figure below one unit is read against one unit: |0 - 0.5| / 1 = 0.5
    check(abs(rel_gap(1000.0, 1002.0) - 2.0 / 1002.0) < 1e-12 and rel_gap(0.0, 0.5) == 0.5 and rel_gap(3.0, 3.0) == 0.0, "rel_gap")
    check(all(ok for ok, _ in judge_plumbing(base, rec(1000.0, 400.0, 50))) and len(judge_plumbing(base, base)) == 3, "identical records must pass every line")
    check(all(ok for ok, _ in judge_plumbing(base, rec(1000.004, 400.0, 50))), "a difference below half a cent is identical")
    check([ok for ok, _ in judge_plumbing(base, rec(1002.0, 400.0, 50))] == [True, False, False], "income 0.2% off: neither exact nor below the kill threshold")
    check([ok for ok, _ in judge_plumbing(base, rec(1000.5, 400.0, 50))] == [True, False, True], "income 0.05% off: not exact, below the kill threshold")
    check([ok for ok, _ in judge_plumbing(base, rec(1000.0, 400.2, 50))] == [True, False, True], "the floor is judged too (0.2/400.2 = 0.05%)")
    check([ok for ok, _ in judge_plumbing(base, rec(1000.0, 401.0, 50))] == [True, False, False], "a floor 1/401 = 0.25% off is a kill")
    check([ok for ok, _ in judge_plumbing(base, rec(1000.0, 400.0, 51))] == [True, False, False], "one trade more (1/51 = 2%) is a kill")
    check([ok for ok, _ in judge_plumbing(base, rec(1000.0, 400.0, 50, ticks=999))] == [False, True, True], "one tick fewer: only the tick line fails")
    check(judge_plumbing(base, rec(1000.0, 400.0, 50, yearly=None))[1][0] is False and all(ok for ok, _ in judge_plumbing(rec(1000.0, 400.0, 50, yearly=None), rec(1000.0, 400.0, 50, yearly=None))), "yearly None against a number, None on both sides")
    fallback = {"numbers": base["numbers"], "inputs": {"engine": {"tick_count": None}, "tape": {"ticks": 1000}}}
    check(judge_plumbing(base, fallback)[0][0] is True, "the tape tick count stands in for a missing engine tick count")

    # the file-name tag of a non-default conversion request: a leg with a pair (default flat) tags mirror and same only; a leg without a pair, or with its own tape as the pair, never
    pair_leg = {"needs_pair": True, "conv_symbol": "USDCAD", "self_conv": False}
    own_leg = {"needs_pair": False, "conv_symbol": "USDCAD", "self_conv": True}
    usd_leg = {"needs_pair": False, "conv_symbol": None, "self_conv": False}
    check([record_conv_tag(pair_leg, x) for x in (None, "default", "flat", "mirror", "same")] == [None, None, None, "mirror", "same"], "record_conv_tag on a leg with a pair")
    check(record_conv_tag(own_leg, "mirror") is None and record_conv_tag(usd_leg, "same") is None, "record_conv_tag on a leg that needs no pair")

    recs = os.path.join(tmp, "plumb_records")
    win = MINI_WINDOW
    facts = {"needs_pair": False, "conv_symbol": None, "self_conv": False}
    state = {"real": {"income": 1000.0, "floor": 400.0, "trades": 50, "yearly": 0.2}, "r0": {"income": 1000.0, "floor": 400.0, "trades": 50, "yearly": 0.2}, "rc": {}}
    seen: list = []

    class RC:
        def __init__(self, rc):
            self.returncode = rc

    def runner(cmd, cwd=None):
        kind = cmd[cmd.index("--one") + 2]
        raw = "--no-normalize" in cmd
        w = cmd.index("--window")
        seen.append((kind, raw, cmd[w + 1:w + 3]))
        code = state["rc"].get(kind, 0)
        if not code:
            write_json_gz(record_path(recs, "TSTUSD", kind, win, not raw, None), {"numbers": state[kind], "inputs": {"engine": {"tick_count": 1000}, "tape": {"ticks": 1000}}})
        return RC(code)

    def go():
        seen.clear()
        logs: list = []
        code = run_plumbing("TSTUSD", win, recs, None, runner, logs.append, gate=lambda label, log=None: True, facts=facts)
        return code, logs
    code, logs = go()
    check(code == 0 and seen == [("real", False, list(win)), ("r0", True, list(win))] and any("IDENTICAL" in m for m in logs), "plumbing, identical: rc %r seen %r" % (code, seen))
    state["r0"] = dict(state["r0"], income=1002.0)
    code, logs = go()
    check(code == 2 and any("KILL" in m for m in logs) and any("ticks are equal" in m for m in logs), "plumbing, 0.2%% off must be a KILL: rc %r" % (code,))
    state["r0"] = dict(state["r0"], income=1000.5)
    code, logs = go()
    check(code == 2 and any("below the kill threshold" in m for m in logs) and not any("KILL" in m for m in logs), "plumbing, 0.05%% off is not a KILL: rc %r" % (code,))
    state["rc"] = {"r0": 5}
    code, logs = go()
    check(code == 5 and [s[0] for s in seen] == ["real", "r0"] and not any("IDENTICAL" in m or "KILL" in m for m in logs), "a failed world stops the control with its exit code: rc %r" % (code,))
    state["rc"] = {"real": 4}
    code, logs = go()
    check(code == 4 and [s[0] for s in seen] == ["real"], "a failed first world: nothing else runs, rc %r seen %r" % (code, seen))
    seen.clear()
    check(run_plumbing("TSTUSD", win, recs, None, runner, lambda m: None, gate=lambda label, log=None: False, facts=facts) == 3 and not seen, "a refused gate starts nothing")
    cmds = plumbing_commands("NZDUSD", MINI_WINDOW)
    check(len(cmds) == 2 and "--no-normalize" not in cmds[0] and "--no-normalize" in cmds[1] and cmds[0][cmds[0].index("--one") + 1:cmds[0].index("--one") + 3] == ["NZDUSD", "real"]
          and cmds[1][cmds[1].index("--one") + 1:cmds[1].index("--one") + 3] == ["NZDUSD", "r0"], "plumbing_commands %r" % (cmds,))
    # the command line: --mini refuses the raw-doubles flag (it would be silently ignored), --plumbing --dry-run prints the two worlds and runs nothing
    try:
        main(["--mini", "--no-normalize"])
        check(False, "--mini --no-normalize was accepted")
    except SystemExit as e:
        check("--plumbing" in str(e), "the refusal names the right control: %r" % (str(e),))
    import contextlib
    out_ = io.StringIO()
    with contextlib.redirect_stdout(out_):
        code_ = main(["--plumbing", "--dry-run"])
    raw_out = out_.getvalue()
    lines_ = raw_out.split(chr(10))
    check(code_ == 0 and raw_out.endswith(chr(10)) and len(lines_) == 3 and lines_[2] == "" and "--one NZDUSD real" in lines_[0] and "--one NZDUSD r0" in lines_[1] and lines_[1].endswith("--no-normalize")
          and not lines_[0].endswith("--no-normalize") and "--window 2025-07-01 2026-07-01" in lines_[0], "--plumbing --dry-run %r" % (lines_,))
    # --report --mini reads the mini-run's records (it does not start a run); with no --legs it is the mini leg. Whatever is on the disk, the header and the leg are there
    out2_ = io.StringIO()
    with contextlib.redirect_stdout(out2_):
        code2_ = main(["--report", "--mini"])
    check(code2_ == 0 and "T-586: NULL WORLDS OF THE CHAMPIONS" in out2_.getvalue() and MINI_LEG in out2_.getvalue(), "--report --mini")


def _st_mini(check, tmp: str) -> None:
    """run_mini end to end with a fake world runner: the worlds run one at a time in the listed order on the mini window, a world dir the runner leaves is removed, the table and the judgement are printed, the exit code follows the judgement."""
    recs = os.path.join(tmp, "mini_records")
    scr = os.path.join(tmp, "mini_scratch")
    os.makedirs(scr)
    win = MINI_WINDOW
    spec = {"real": (100.0, 40, None), "r0": (100.0, 40, "A"), "c0": (98.0, 39, "A"), "rev": (70.0, 35, "R"), "inv": (90.0, 38, "I"), "wp01": (80.0, 37, "B"), "wp02": (85.0, 36, "C")}
    seen: list = []
    fail_at = [None]

    class RC:
        def __init__(self, rc):
            self.returncode = rc

    def runner(cmd, cwd=None):
        kind = cmd[cmd.index("--one") + 2]
        w0 = cmd.index("--window")
        seen.append((kind, cmd[w0 + 1:w0 + 3]))
        assert "--no-normalize" not in cmd, "the mini-run asked for the raw doubles"
        if kind == fail_at[0]:
            return RC(7)
        inc, tr, sha = spec[kind]
        wp = kind.startswith("wp")
        ww = list(win) if kind not in ("c0", "rev") else [ANCHOR, "2021-07-01"]
        write_json_gz(record_path(recs, "NZDUSD", kind, win, True, None),
                      {"numbers": {"income": inc, "floor": 500.0, "trades": tr, "yearly": 0.2, "scale": 1.0, "income_s": inc, "floor_s": 500.0},
                       "inputs": {"tape": {"ticks": 1000, "price_sha": sha}, "engine": {"tick_count": 1000}, "world_window": ww, "order": {"digest": "d_" + kind} if wp else None,
                                  "layer": {"joints": 5, "joint_mismatch_max": 0, "max_abs_shift": 9} if wp else None}})
        os.makedirs(os.path.join(world_dir(scr, "NZDUSD", kind, win), "tick_cache"))           # a world dir the runner leaves behind: run_mini must remove it
        return RC(0)

    def go():
        seen.clear()
        logs: list = []
        code = run_mini("NZDUSD", MINI_KINDS, win, scr, recs, MAIN_CACHE, None, runner, logs.append, gate=lambda label, log=None: True)
        return code, logs
    code, logs = go()
    check(code == 0 and [k for k, _ in seen] == list(MINI_KINDS) and all(w == list(win) for _, w in seen) and any("THE CHANGED PATH FIRED" in m for m in logs), "run_mini: rc %r, kinds %r" % (code, [k for k, _ in seen]))
    check(not any(os.path.isdir(os.path.join(scr, n, "tick_cache")) for n in os.listdir(scr)), "run_mini left a world dir")
    check(any("LEG NZDUSD" in m for m in logs) and any("   [OK] " in m for m in logs) and not any("   [NO] " in m for m in logs), "run_mini printed the table and the judgement")
    spec["c0"] = (98.0, 39, "ZZ")
    code, logs = go()
    check(code == 2 and any("FAILS" in m for m in logs) and any("[NO]" in m and "c0 keeps the price path" in m for m in logs), "run_mini must fail when c0 changed the price path: rc %r" % (code,))
    fail_at[0] = "c0"
    code, logs = go()
    check(code == 7 and [k for k, _ in seen] == ["real", "r0", "c0"], "a failed world stops the mini-run with its exit code: rc %r kinds %r" % (code, [k for k, _ in seen]))


def _st_more(check, tmp: str) -> None:
    """Helpers on hand cases: dates, resources, leg facts, tick estimates, the cost model, record reading, the conversion bookkeeping, the scoring - and the ONE call that starts the engine, with the engine replaced by a recorder."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    check(parse_day("2022-06-01T12:34:56") == dt.datetime(2022, 6, 1) and day_str(dt.datetime(2022, 6, 1, 5)) == "2022-06-01", "parse_day / day_str")
    d = os.path.join(tmp, "rt_dir")
    os.makedirs(os.path.join(d, "a"))
    check(remove_tree(d, sleep=lambda s: None) is True and not os.path.exists(d) and remove_tree(d, sleep=lambda s: None) is True, "remove_tree")
    fd = free_disk_gb(tmp)
    try:
        import psutil
        ram_ok = abs(free_ram_gb() - psutil.virtual_memory().available / 2 ** 30) < 8.0
    except ImportError:
        ram_ok = 0.05 < free_ram_gb() < 4096.0
    check(abs(fd * 2 ** 30 - shutil.disk_usage(tmp).free) < 2 ** 28 and free_disk_gb(os.path.join(tmp, "not", "there", "yet")) > 0.0 and ram_ok, "free_disk_gb / free_ram_gb units: %r %r" % (fd, free_ram_gb()))
    # the identity of a record: the normalization flag and the seed are part of it (the real tape is never 'normalized'; only wpNN has a seed)
    def idn(kind, norm, seed=0):
        return identity_of("L", kind, seed, WINDOW, norm, "none", ("C", "12345678"), {"file": "f", "size": 1})
    check(idn("r0", True)["normalize"] is True and idn("r0", False)["normalize"] is False and idn("real", True)["normalize"] is False and idn("wp03", True, 3)["seed"] == 3 and idn("r0", True, 3)["seed"] == 0
          and idn("wp03", True, 3) != idn("wp03", True, 4) and idn("r0", True) != idn("r0", False), "identity_of")
    # the file a stale record is moved to: .stale, then .stale-2, then .stale-3 (never an overwrite)
    bp = os.path.join(tmp, "beside_x.json.gz")
    io.open(bp, "w").close()
    first = beside(bp, "stale")
    io.open(bp + ".stale", "w").close()
    second = beside(bp, "stale")
    io.open(bp + ".stale-2", "w").close()
    third = beside(bp, "stale")
    check((first, second, third) == (bp + ".stale", bp + ".stale-2", bp + ".stale-3"), "beside %r" % ((first, second, third),))
    # leg facts from a spec.json: the pip is point x 10 on a 3- and 5-digit symbol and the point itself on a 4-digit one; the conversion rule per profit currency
    mc = os.path.join(tmp, "spec_cache")
    specs = {"AAAUSD": {"point": 1e-5, "digits": 5, "currency_profit": "USD"}, "USDJPY": {"point": 1e-3, "digits": 3, "currency_profit": "JPY"}, "CCCUSD": {"point": 1e-4, "digits": 4, "currency_profit": "USD"},
             "EURCAD": {"point": 1e-5, "digits": 5, "currency_profit": "CAD"}}
    for sym, spec in specs.items():
        os.makedirs(os.path.join(mc, sym))
        with io.open(os.path.join(mc, sym, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f)
    fa, fj, fc, fe = (leg_facts(s, mc) for s in ("AAAUSD", "USDJPY", "CCCUSD", "EURCAD"))
    check(abs(fa["pip"] - 1e-4) < 1e-15 and abs(fj["pip"] - 1e-2) < 1e-12 and abs(fc["pip"] - 1e-4) < 1e-15 and abs(fe["pip"] - 1e-4) < 1e-15 and (fa["digits"], fj["digits"], fc["digits"]) == (5, 3, 4), "leg_facts pips %r" % ((fa["pip"], fj["pip"], fc["pip"]),))
    check(fa["conv_symbol"] is None and fa["needs_pair"] is False and default_conv_mode(fa) == "none" and fj["conv_symbol"] == "USDJPY" and fj["self_conv"] is True and fj["needs_pair"] is False
          and default_conv_mode(fj) == "self" and fj["conv_inverse"] is True and fe["conv_symbol"] == "USDCAD" and fe["self_conv"] is False and fe["needs_pair"] is True and default_conv_mode(fe) == "flat"
          and fe["conv_inverse"] is True, "leg_facts conversion rules %r" % ((fa, fj, fe),))
    # the tick estimate from a footer: 5 of the 10 days of a file named by its span is half of its rows; a longer window is capped at the rows; an unparsable name gives the rows
    sp = os.path.join(tmp, "XXXUSD_2022-06-01_2022-06-11_0123456789abcdef.parquet")
    tbl = pa.table({"time": pa.array(np.arange(100, dtype=np.int64).astype("datetime64[ns]")), "bid": np.ones(100), "ask": np.ones(100)})
    pq.write_table(tbl, sp)
    odd = os.path.join(tmp, "odd_name.parquet")
    pq.write_table(tbl, odd)
    check(source_ticks(sp, ("2022-06-01", "2022-06-06")) == 50.0 and source_ticks(sp, ("2022-06-01", "2022-07-01")) == 100.0 and source_ticks(odd, ("2022-06-01", "2022-06-06")) == 100.0, "source_ticks")
    # records: only the requested leg's default-suffix records with numbers
    rd = os.path.join(tmp, "lr_records")
    for nm in ("NZDUSD_r0", "NZDUSD_wp03", "EURCAD_r0", "EURCAD_c0", "NZDUSD_r0_raw", "NZDUSD_inv2"):
        write_json_gz(os.path.join(rd, nm + ".json.gz"), {"numbers": {"income": 1.0}})
    write_json_gz(os.path.join(rd, "NZDUSD_c1.json.gz"), {"tool": "x"})
    io.open(os.path.join(rd, "NZDUSD_r0.json.gz.stale"), "w").close()
    got = load_records(rd, WINDOW, ("NZDUSD",))
    check(sorted(got) == [("NZDUSD", "r0"), ("NZDUSD", "wp03")], "load_records picked %r" % (sorted(got),))
    # the cost model, hand-computed for 100 M ticks: engine 100e6 / 0.4e6 / 60 min, build 100e6 / 1.66e6 / 60, load 100e6 / 1e6 / 60; disk 100e6 x (9.3 + 24) B
    eng, bld, lod = 100e6 / RATE_ENGINE / 60.0, 100e6 / RATE_BUILD / 60.0, 100e6 / RATE_LOAD / 60.0
    e0 = estimate_world(100e6, "r0", "none")
    check(abs(e0["typ_min"] - (bld + lod + eng)) < 1e-9 and abs(e0["lo_min"] - (bld + lod + 0.6 * eng)) < 1e-9 and abs(e0["hi_min"] - (bld + lod + 2.2 * eng)) < 1e-9 and abs(e0["disk_gb"] - 100e6 * 33.3 / 2 ** 30) < 1e-9,
          "estimate r0 %r" % (e0,))
    er = estimate_world(100e6, "real", "none")
    check(er["disk_gb"] == 0.0 and er["build_min"] == 0.0 and abs(er["typ_min"] - (lod + eng)) < 1e-9, "estimate real %r" % (er,))
    em = estimate_world(100e6, "r0", "mirror", 50e6)
    check(abs(em["typ_min"] - (bld + lod + eng + 50e6 / RATE_BUILD / 60.0 + 50e6 / RATE_LOAD / 60.0)) < 1e-9 and abs(em["disk_gb"] - 150e6 * 33.3 / 2 ** 30) < 1e-9, "estimate mirror %r" % (em,))
    es = estimate_world(100e6, "r0", "same", 50e6)
    check(abs(es["typ_min"] - (bld + lod + eng + 50e6 / RATE_LOAD / 60.0)) < 1e-9 and abs(es["disk_gb"] - (100e6 * 33.3 + 50e6 * 24.0) / 2 ** 30) < 1e-9, "estimate same %r" % (es,))
    # the conversion block of a leg that is its own pair: mids from the stage and from the world, scale = world / real (USDxxx is inverse); nothing is written; the 'none' mode is neutral
    cv = build_conv("self", {"conv_inverse": True, "conv_symbol": "USDCAD"}, None, "r0", 0, ("2022-06-01", "2022-06-29"), ["2022-06-01", "2022-06-29"], {"first": [1.4, 1.4001]}, {"first": [0, 1.3, 1.3001]},
                    os.path.join(tmp, "unused_cache"), tmp, tmp, True)
    check(cv["mode"] == "self" and abs(cv["real_mid"] - 1.30005) < 1e-12 and abs(cv["world_mid"] - 1.40005) < 1e-12 and abs(cv["scale"] - 1.40005 / 1.30005) < 1e-12 and not os.path.exists(os.path.join(tmp, "unused_cache")), "build_conv self %r" % (cv,))
    c0_ = build_conv("none", {}, None, "r0", 0, ("2022-06-01", "2022-06-29"), ["2022-06-01", "2022-06-29"], {"first": [1.0, 1.0]}, {"first": [0, 1.0, 1.0]}, os.path.join(tmp, "unused_cache"), tmp, tmp, True)
    check(c0_["scale"] == 1.0 and c0_["real_mid"] is None and c0_["mode"] == "none", "build_conv none %r" % (c0_,))
    # scoring: the neutral scale of an empty block, the restatement of income and floor by the scale
    doc = build_document("TSTCAD", ["2022-06-01", "2022-06-29"], ("CAT", "abcd1234"), _st_fake_raw({"date_from": "2022-06-01"}))
    s1, s2 = score_document(doc, {}), score_document(doc, {"scale": 0.5})
    check(s1["scale"] == 1.0 and abs(s1["income_s"] - s1["income"]) < 1e-12 and abs(s1["income"] - 14.0) < 1e-9 and s1["stopped_out"] is False and abs(s2["income_s"] - 0.5 * s2["income"]) < 1e-12
          and abs(s2["floor_s"] - 0.5 * s2["floor"]) < 1e-12 and s2["floor"] > 0, "score_document %r %r" % (s1, s2))
    # a run without hourly curves is refused with the leg and the window named
    empty_side = {"hour_epoch": [], "floating_close": [], "floating_min": [], "margin_close": []}
    try:
        build_document("TSTCAD", ["2022-06-01", "2022-06-29"], ("CAT", "abcd1234"), dict(_st_fake_raw({"date_from": "2022-06-01"}), hourly_curves={"long": empty_side, "short": empty_side}, cycles=[]))
        check(False, "a run without hourly curves was accepted")
    except SystemExit as e:
        check("TSTCAD" in str(e) and "2022-06-01..2022-06-29" in str(e), "the refusal names the leg and the window: %r" % (str(e),))
    # the one call that starts the engine, with the engine replaced by a recorder: every argument the route depends on, the environment flag, the catalog closed
    import run_fixed_pass as RFP
    import t485_reserve as R
    from python_bridge.catalog import store as store_mod
    seen: dict = {}
    made: list = []

    def fake_rfp(catalog, rid, leg, deposit, sweep, **kw):
        seen.update(kw)
        seen["pos"] = (rid, leg, deposit, sweep)
        kw["sink"].update({"hourly_curves": {"long": {}, "short": {}}, "cycles": [], "stop_out": {"outcome": {"stopped_out": False}}, "tick_count": 123, "peak_memory_mb": 7.0, "riskoff_stats": None, "tick_cache_sha256": "x"})
        return {"net_profit": 1.5, "trades": 3, "ignored": 9}

    class FakeCatalog:
        def __init__(self, path):
            self.path, self.closed = path, False
            made.append(self)

        def close(self):
            self.closed = True
    orig = (RFP.run_fixed_pass, R.champion_ref, store_mod.RunCatalog)
    flag0 = os.environ.get("NEVOD_NO_SLICE_CACHE")
    RFP.run_fixed_pass, R.champion_ref, store_mod.RunCatalog = fake_rfp, (lambda leg: ("CATX", "abcdef12")), FakeCatalog
    try:
        raw = engine_runner({"leg": "TSTCAD", "kind": "r0", "cache_dir": "D:/iso", "date_from": "2022-06-01T00:00:00", "date_to": "2022-06-29", "grace_days": 0, "deposit": 1e7})
        flag = os.environ.get("NEVOD_NO_SLICE_CACHE")
    finally:
        RFP.run_fixed_pass, R.champion_ref, store_mod.RunCatalog = orig
        if flag0 is None:
            os.environ.pop("NEVOD_NO_SLICE_CACHE", None)
        else:
            os.environ["NEVOD_NO_SLICE_CACHE"] = flag0
    check(seen["pos"] == ("abcdef12", "TSTCAD", 1e7, "none") and seen["date_from"] == "2022-06-01" and seen["date_to"] == "2022-06-29" and seen["save"] is False and seen["grace_period_days"] == 0
          and seen["require_cache"] is True and seen["cache_dir"] == "D:/iso" and seen["config_patch"] == {"use_adx_gate": False} and seen["enable_swap"] is True and seen["force_static"] is True and flag == "1",
          "the arguments of the engine call %r" % (seen,))
    check(raw["tick_count"] == 123 and raw["peak_memory_mb"] == 7.0 and raw["metrics"] == {"net_profit": 1.5, "trades": 3} and raw["hourly_curves"] == {"long": {}, "short": {}} and raw["cycles"] == []
          and len(made) == 1 and made[0].closed and made[0].path.endswith("CATX"), "engine_runner result %r" % (raw,))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-586: null worlds for the champions (static set on permuted, reversed and mirrored tapes)")
    ap.add_argument("--plan", action="store_true", help="sizes, disk and ETA per leg and kind from file metadata only")
    ap.add_argument("--probe", action="store_true", help="engine-level tie probe: 2-tick tapes, BUY/SELL, product writer vs decimal writer (starts the engine on tiny tapes)")
    ap.add_argument("--probe-levels", type=int, default=1500)
    ap.add_argument("--probe-digits", type=int, default=5)
    ap.add_argument("--one", nargs=2, metavar=("LEG", "KIND"), help="ONE world in this process (what the pool launches)")
    ap.add_argument("--stage", metavar="LEG", help="stage the leg's source days (once per leg and window)")
    ap.add_argument("--identity", metavar="LEG", help="tape-level checks: normalization, inv2, rev2 (no engine)")
    ap.add_argument("--mini", action="store_true", help="NZDUSD, one year, kinds real r0 c0 rev inv wp01 wp02, one process at a time, judged")
    ap.add_argument("--plumbing", action="store_true", help="the engine-level identity control: `real` against `r0 --no-normalize` (the same raw doubles through the isolated-cache route) must agree to the cent; the mini window, the first leg of --legs (default NZDUSD)")
    ap.add_argument("--pilot", action="store_true", help="stage the legs, run the pool, print the report")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--cleanup", action="store_true", help="remove the stage dirs and leftover world dirs under SCRATCH")
    ap.add_argument("--dry-run", action="store_true", help="with --cleanup: list what would go; with --pilot / --mini / --plumbing: print the work list and the commands, run nothing")
    ap.add_argument("--write", action="store_true", help="with --report: write docs/reports/T586_null_worlds[_mini].txt")
    ap.add_argument("--legs", default=None, help="comma list (default: all 7 for --plan and --report, the 4 pilot legs for --pilot)")
    ap.add_argument("--real-legs", default=",".join(PILOT_REAL_LEGS), help="pilot: the legs that also run the raw real tape (the tie-noise control)")
    ap.add_argument("--perms", type=int, default=10, help="number of wpNN paths per leg (pilot, plan)")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--timeout-min", type=float, default=TIMEOUT_MIN)
    ap.add_argument("--window", nargs=2, metavar=("FROM", "TO"), default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--conv", choices=CONV_MODES, default=None, help="conversion pair of the legs that need one (default flat)")
    ap.add_argument("--no-normalize", action="store_true", help="stage the raw doubles (r0 and c0 become plain copies: the identity of the plumbing)")
    ap.add_argument("--with-c1", action="store_true", help="pilot: add the c1 world (identity week order WITH seam repair)")
    ap.add_argument("--set", default="", help="an UNSELECTED set: freshK = the K-th non-champion candidate of the T-528 fresh draw of each leg (records in logs/t586_null/set_freshK)")
    ap.add_argument("--ds", type=int, default=0, help="pilot: the number of dsNN paths per leg (the days inside every full week shuffled, the gaps carried)")
    ap.add_argument("--swap-off", action="store_true", help="pilot: add the swap-off kinds r0_ns c0_ns rev_ns inv_ns (enable_swap=False)")
    ap.add_argument("--wg", type=int, default=0, help="pilot: the number of wgNN paths per leg (the weekend gap travels with its week; the same seeds as wpNN)")
    ap.add_argument("--keep-sidecars", action="store_true", help="real kind: keep the sidecars the run built in the main cache")
    ap.add_argument("--force", action="store_true", help="re-run a world whose record is current")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    window = tuple(a.window) if a.window else WINDOW
    legs = tuple(x for x in a.legs.split(",") if x) if a.legs else None
    normalize = not a.no_normalize
    if a.plan:
        use = legs or LEGS
        plans = [plan_leg(leg, window) for leg in use]
        sys.stdout.write(render_plan(plans, window, a.workers, a.perms, a.conv))
        return 0
    if a.probe:
        res = run_probe(a.probe_levels, a.probe_digits)
        text = render_probe(res, a.probe_levels, a.probe_digits)
        sys.stdout.write(text)
        write_json(os.path.join(RECORDS, "probe.json"), res)
        dec = res["decimal"]
        return 0 if all(dec[s]["opened"] == a.probe_levels and dec[s]["closed"] == dec[s]["opened"] for s in ("buy", "sell")) else 2
    if a.cleanup:
        return cleanup(SCRATCH, a.dry_run)
    if a.stage:
        scratch_guard(SCRATCH)
        sd, meta = ensure_stage(a.stage, window, normalize, leg_facts(a.stage), SCRATCH, MAIN_CACHE)
        print("[T-586] stage %s: %d ticks -> %s" % (a.stage, meta["ticks"], sd))
        return 0
    if a.identity:
        scratch_guard(SCRATCH)
        res = identity_checks(a.identity, window, leg_facts(a.identity), SCRATCH, MAIN_CACHE)
        write_json(os.path.join(records_dir(RECORDS, window), "%s_identity.json" % a.identity), res)
        return 0 if all(r["ok"] for r in res.values()) else 2
    if a.one:
        scratch_guard(SCRATCH)
        try:
            run_world(a.one[0], a.one[1], seed=a.seed, window=window, normalize=normalize, conv=a.conv, keep_sidecars=a.keep_sidecars, force=a.force, set_tag=a.set)
        except BaseException:                                        # noqa: BLE001 - the pool reads the exit code, the log gets the traceback
            traceback.print_exc()
            return 1
        return 0
    if a.report:                                                     # before --mini: `--report --mini` reads the mini-run's records, it does not start a run
        use = legs or ((MINI_LEG,) if a.mini else LEGS)
        win = MINI_WINDOW if (a.mini and a.window is None) else window
        text = render_report(load_records(set_records(RECORDS, a.set), win, use), use, win, a.set)
        sys.stdout.write(text)
        if a.write:
            path = os.path.join(ROOT, "docs", "reports", "T586_null_worlds_set_%s.txt" % a.set) if a.set else (REPORT_MINI_TXT if win == MINI_WINDOW else REPORT_TXT)
            with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("written:", os.path.relpath(path, ROOT))
        return 0
    if a.plumbing:
        scratch_guard(SCRATCH)
        leg = (legs or (MINI_LEG,))[0]
        win = tuple(a.window) if a.window else MINI_WINDOW
        if a.dry_run:
            sys.stdout.write("".join(" ".join(c[4:]) + chr(10) for c in plumbing_commands(leg, win, a.conv)))
            return 0
        return run_plumbing(leg, win, conv=a.conv)
    if a.mini:
        if a.no_normalize:
            raise SystemExit("REFUSED: --no-normalize with --mini would be ignored; the raw-doubles control is --plumbing")
        scratch_guard(SCRATCH)
        if a.dry_run:
            sys.stdout.write(describe_worlds(make_worlds((MINI_LEG,), MINI_KINDS, MINI_WINDOW, True, a.conv, SCRATCH, RECORDS, MAIN_CACHE)))
            return 0
        return run_mini(MINI_LEG, MINI_KINDS, MINI_WINDOW, conv=a.conv)
    if a.pilot:
        scratch_guard(SCRATCH)
        real_legs = tuple(x for x in a.real_legs.split(",") if x)
        if a.dry_run:
            sys.stdout.write(describe_worlds(make_worlds(legs or PILOT_LEGS, pilot_kinds(a.perms, a.with_c1, a.wg, a.ds, a.swap_off), window, normalize, a.conv, SCRATCH, RECORDS, MAIN_CACHE, a.keep_sidecars, real_legs, set_tag=a.set), limit=60))
            return 0
        return run_pilot(legs or PILOT_LEGS, a.perms, a.workers, window, normalize, a.conv, a.timeout_min, a.with_c1, real_legs, keep_sidecars=a.keep_sidecars, wg=a.wg, ds=a.ds, ns=a.swap_off, set_tag=a.set)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
