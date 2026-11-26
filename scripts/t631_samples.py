# -*- coding: utf-8 -*-
"""T-631 / T-632 shared data layer: minute, hourly and daily mid samples per symbol and era, plus the one-way excursions of
scripts/reach_requirement.py on the minute mids - built ONCE from the ticks and cached (02.11.2026).

WHAT IT READS. The minute grids of scripts/t584_step_scale_audit.py (era_files / read_minutes / merge_minutes / to_grid): Dukascopy
one-month tick files D:/Nevod_tick_cache_duka_hist for the eras early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01, the Robo
tape D:/Nevod_tick_cache (<SYM>_2022-06-01_<end>_<hash>.parquet, the latest end) for ours 2022-06-01..2026-07-15. A grid minute's mid
is its last tick's (bid + ask) / 2, its spread the mean tick spread; empty minutes inside a session carry the last mid forward; a gap
longer than 90 minutes starts a new session (t584 GAP_MIN).

WHAT IT WRITES, per (symbol, era), into logs/t631/ (gitignored, regenerable by --prepare):
  cell_<SYM>_<era>.npz      minute: epoch (minutes, int64) and mid; hourly: the clock hour's last minute (close), the max / min of the
                            hour's minute mids (high / low), the mean spread; daily: scripts/t627_tsmom.daily_from_grid (the last
                            minute at or before 22:00 of the stored clock) - the SAME function as the logs/t627 bars; trips: the
                            minute excursions of reach_requirement.excursion_trips (peak, side, anchor and end minute index)
  cell_<SYM>_<era>.meta.json  the tick files (count, first, last), ticks, bad quotes, minutes, sessions, span, and whether the daily
                            samples equal the logs/t627 bars of the same cell (when that cache holds it)

    python -X utf8 scripts/t631_samples.py --self-test
    python -X utf8 scripts/t631_samples.py --prepare [--symbols A,B] [--eras early,mid] [--force]
    python -X utf8 scripts/t631_samples.py --status
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = os.path.join(ROOT, "logs", "t631")
SYMBOLS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDCHF", "USDJPY")
LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
ERA_ORDER = ("early", "mid", "ours")
YEAR_MIN = 365.25 * 1440.0


def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


def cell_path(sym: str, era: str) -> str:
    return os.path.join(CACHE, "cell_%s_%s.npz" % (sym, era))


def hourly_from_grid(epoch_min: np.ndarray, mid: np.ndarray, spr: np.ndarray | None = None) -> dict:
    """One bar per clock hour that has grid minutes: epoch of the hour (minutes), close = the last minute's mid, high / low = max / min of
    the hour's minute mids, spread = mean minute spread (nan when no spread is given)."""
    if epoch_min.size == 0:
        z = np.zeros(0)
        return {"epoch": np.zeros(0, dtype=np.int64), "close": z, "high": z, "low": z, "spread": z}
    hour = epoch_min // 60
    starts = np.concatenate(([0], np.flatnonzero(np.diff(hour)) + 1))
    ends = np.append(starts[1:] - 1, hour.size - 1)
    out = {"epoch": (hour[starts] * 60).astype(np.int64), "close": mid[ends].astype(float),
           "high": np.maximum.reduceat(mid, starts).astype(float), "low": np.minimum.reduceat(mid, starts).astype(float)}
    if spr is not None:
        cnt = (ends - starts + 1).astype(float)
        out["spread"] = np.add.reduceat(spr, starts) / cnt
    else:
        out["spread"] = np.full(starts.size, np.nan)
    return out


def years_of(epoch_min: np.ndarray) -> float:
    return float(epoch_min[-1] - epoch_min[0]) / YEAR_MIN if epoch_min.size > 1 else 0.0


def build_cell(sym: str, era: str, log=print) -> dict:
    import t584_step_scale_audit as T
    import t627_tsmom as M
    import reach_requirement as RR
    t0 = time.time()
    files = T.era_files(sym, era)
    lo, hi = ERAS[era]
    parts, bad = [], []
    ticks = 0
    for p in files:
        mm = T.read_minutes(p, lo, hi, bad)
        ticks += int(mm[3].sum())
        parts.append(mm)
    grid = T.to_grid(*T.merge_minutes(parts))
    ep, mid, spr = grid["epoch"].astype(np.int64), grid["mid"].astype(float), grid["spr"].astype(float)
    h = hourly_from_grid(ep, mid, spr)
    d_ep, d_mid, d_spr = M.daily_from_grid(grid)
    pk, dr, st, en = RR.excursion_trips(mid, mid, mid)
    t627_same = None
    try:
        if os.path.exists(M.bars_path(sym, era)):
            e2, m2, _s2, _meta = M.load_bars(sym, era)
            t627_same = bool(e2.size == d_ep.size and np.array_equal(e2, d_ep) and np.allclose(m2, d_mid, rtol=0, atol=1e-12))
    except Exception as exc:                                     # noqa: BLE001 - the comparison is a check, not a dependency
        log("[t631] %s %s: t627 comparison failed: %s" % (sym, era, exc))
    os.makedirs(CACHE, exist_ok=True)
    np.savez_compressed(cell_path(sym, era), m_epoch=ep, m_mid=mid,
                        h_epoch=h["epoch"], h_close=h["close"], h_high=h["high"], h_low=h["low"], h_spread=h["spread"],
                        d_epoch=d_ep, d_mid=d_mid, d_spread=d_spr,
                        x_peak=pk, x_dir=dr, x_start=st, x_end=en)
    meta = {"symbol": sym, "era": era, "n_files": len(files), "first_file": os.path.basename(files[0]), "last_file": os.path.basename(files[-1]),
            "ticks": ticks, "bad_quotes": int(sum(bad)), "minutes": int(ep.size), "sessions": int(len(grid["bounds"])),
            "hours": int(h["epoch"].size), "days": int(d_ep.size), "trips": int(pk.size),
            "span": [time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(ep[0]) * 60)), time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(ep[-1]) * 60))],
            "years": round(years_of(ep), 4), "daily_equals_t627": t627_same,
            "built": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0, 1),
            "t584_md5": hashlib.md5(io.open(T.__file__, "rb").read()).hexdigest()[:12]}
    with io.open(cell_path(sym, era) + ".meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)
    log("[t631] %s %s: %d files (%s .. %s), %d ticks, %d minutes, %d hours, %d days, %d trips, t627 daily %s, %.0f s"
        % (sym, era, len(files), meta["first_file"][:32], meta["last_file"][:32], ticks, ep.size, h["epoch"].size, d_ep.size, pk.size,
           {True: "EQUAL", False: "DIFFERS", None: "n/a"}[t627_same], meta["seconds"]))
    return meta


def load_cell(sym: str, era: str) -> dict:
    z = np.load(cell_path(sym, era))
    out = {k: z[k] for k in z.files}
    with io.open(cell_path(sym, era) + ".meta.json", encoding="utf-8") as f:
        out["meta"] = json.load(f)
    return out


def have(sym: str, era: str) -> bool:
    return os.path.exists(cell_path(sym, era)) and os.path.exists(cell_path(sym, era) + ".meta.json")


def prepare(symbols=SYMBOLS, eras=ERA_ORDER, force: bool = False, log=print) -> int:
    n = 0
    for sym in symbols:
        for era in eras:
            if not force and have(sym, era):
                continue
            build_cell(sym, era, log=log)
            n += 1
    return n


def status() -> str:
    rows = []
    for sym in SYMBOLS:
        for era in ERA_ORDER:
            if not have(sym, era):
                rows.append("%-7s %-5s MISSING" % (sym, era))
                continue
            with io.open(cell_path(sym, era) + ".meta.json", encoding="utf-8") as f:
                m = json.load(f)
            rows.append("%-7s %-5s files %3d %s..%s minutes %8d hours %6d days %5d trips %6d t627 %s" % (
                sym, era, m["n_files"], m["first_file"][:28], m["last_file"][:28], m["minutes"], m["hours"], m["days"], m["trips"],
                m["daily_equals_t627"]))
    return "\n".join(rows)


# ============================================================================== self-test
def self_test() -> int:
    fails = []

    def check(ok, what):
        print(("  ok   " if ok else "  FAIL ") + what)
        if not ok:
            fails.append(what)

    # hourly bars: two hours of a synthetic minute grid, one with a gap minute
    ep = np.array([600, 601, 602, 659, 660, 661, 719], dtype=np.int64)
    mid = np.array([1.0, 1.2, 0.9, 1.1, 2.0, 2.5, 1.5])
    spr = np.array([1, 1, 1, 1, 2, 4, 6], dtype=float)
    h = hourly_from_grid(ep, mid, spr)
    check(list(h["epoch"]) == [600, 660], "hourly: one bar per clock hour, stamped at the hour's start")
    check(list(h["close"]) == [1.1, 1.5] and list(h["high"]) == [1.2, 2.5] and list(h["low"]) == [0.9, 1.5],
          "hourly: close = last minute, high / low = max / min of the minute mids")
    check(np.allclose(h["spread"], [1.0, 4.0]), "hourly: spread = mean minute spread")
    check(np.isnan(hourly_from_grid(ep, mid)["spread"]).all(), "hourly: no spread given -> nan, never zero")
    # daily samples come from the t627 function itself (no second copy)
    import t627_tsmom as M
    g = {"epoch": np.arange(0, 3 * 1440, 60, dtype=np.int64), "mid": np.arange(72, dtype=float), "spr": np.ones(72)}
    d_ep, d_mid, _ = M.daily_from_grid(g)
    check(list(d_mid) == [22.0, 46.0, 70.0], "daily: the t627 sampler takes the last minute at or before 22:00 of each day")
    # excursions come from reach_requirement (one implementation) and carry the side
    import reach_requirement as RR
    x = np.array([1.0, 1.1, 1.3, 0.9, 0.8, 1.2, 1.0])
    pk, dr, st, en = RR.excursion_trips(x, x, x)
    check(np.allclose(pk, RR.excursions(x, x, x)), "trips: the peaks equal reach_requirement.excursions on the same series")
    check(list(dr) == [1, -1, -1] and np.allclose(pk, [0.3, 0.1, 0.2]) and list(st) == [0, 3, 5] and list(en) == [3, 5, 7],
          "trips: up 0.3 from bar 0 back at bar 3, down 0.1 from bar 3 back at bar 5, down 0.2 from bar 5 still open at the end (end = n)")
    check(abs(years_of(np.array([0, int(YEAR_MIN)])) - 1.0) < 1e-6, "years: a year of minutes is 1.0")
    print("t631_samples self-test: %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--eras", default=",".join(ERA_ORDER))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.prepare:
        n = prepare([s for s in a.symbols.split(",") if s], [e for e in a.eras.split(",") if e], force=a.force,
                    log=lambda s: print(s, flush=True))
        print("[t631] built %d cells" % n, flush=True)
        return 0
    if a.status:
        print(status())
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
