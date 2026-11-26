# -*- coding: utf-8 -*-
"""T-600 E8 (18.10.2026): SLOW-VERSUS-FAST PARITY OF THE LOT SHAPES THE DETERMINISM GATE NEVER RAN.

THE GAP. scripts/verify_engine_determinism.py replays ONE EURUSD config through the fast engine and compares it with numbers anchored in 2026: a capped compounding lot with the freeze at
knee 2. It says nothing about the slow reference engine, and nothing about the lot shapes the lab has started to use (T-599: negative tier slopes, mult_type min_order, an uncapped ladder, a
lot that shrinks to zero volume). A lab arm on such a shape rested on "the fast walk calls the same function" - read from the code, never run (core-digger round 2: NOT ESTABLISHED).

WHAT THIS RUNS. Every shape below goes through FOUR drivers on the same real ticks - the slow and the fast single-side engine, the slow and the fast INTERLEAVED driver (the BUY side; the SELL
side trades too, as in the lab) - and the cycle lists must be equal field for field (levels, open and close times, reason, profit to 1e-6, closed). A shape that never reached its rule on the
tape is a FAILURE of the check, not a pass: the ladder the settings produce is previewed with the engine's own `_lot_for_level` (does it shrink? does it reach zero? is it uncapped?) and
the baskets must be deep enough for the rule to matter (a knee-8 basket at least; the steep shape must refuse a zero-volume add).

    python -X utf8 scripts/lot_shape_parity.py --self-test                       # synthetic tape, no cache needed
    python -X utf8 scripts/lot_shape_parity.py                                   # real EURUSD ticks of the main cache (the gate's call)
    python -X utf8 scripts/lot_shape_parity.py --window 2025-01-06 2025-01-10 --shapes min_order

The determinism gate (scripts/verify_engine_determinism.py) calls `run_gate()` after its anchor check; exit code 1 on any difference.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.engine.fills import ExecutionDelayModel  # noqa: E402
from python_bridge.engine.settings import EngineSettings  # noqa: E402
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved  # noqa: E402
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine  # noqa: E402
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast  # noqa: E402

PIP, CONTRACT = 0.0001, 100_000.0
SYMBOL = "EURUSD"
WINDOW = ("2025-01-06", "2025-01-07")          # one day of the gate's own tape (EURUSD 2025-01-01..2025-06-01): 141 580 ticks, baskets of 9-10 knees, ~1.5 min on four drivers x six shapes
DEPOSIT = 1.0e7                                 # no stop-out and no margin refusal: the lot rule is what is compared
MIN_DEPTH = 8                                   # a basket at least this deep must exist, or the lot rule was never reached
DRIVERS = ("slow-single", "fast-single", "slow-il", "fast-il")

#: the settings every shape shares: a tight grid so that ordinary EURUSD moves dig deep baskets, a take wide enough to keep them
COMMON = dict(lots=0.10, grid_step=5, take_proffit=30, tp_type="tp_avg", take_proffit_level1=0, take_proffit_level1_corr=0, max_open_orders=15,
              max_spread=30, vol_candle_max_size=0, gap_control="no_gap")
#: name -> (settings overrides, the property the ladder must show). The control is the shape the gate's anchor already runs: mult_stop 2 freezes the multiplier BEFORE it starts (MultStart 3),
#: so the anchor's lot is FLAT at 0.01 - which is the whole gap E8 names; capped_compounding is the ordinary growing, capped ladder.
SHAPES = {
    "control_flat": (dict(lots=0.01, multi_lots_level1=3, multi_lots_factor=1.2936, multi_lots_level2=11, multi_lots_level2_corr=0.02, mult_stop=2, max_lot=1.16), "flat"),
    "capped_compounding": (dict(lots=0.01, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=11, multi_lots_level2_corr=0.02, mult_stop=0, max_lot=5.0), "capped"),
    "negative_slope": (dict(lots=0.01, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=6, multi_lots_level2_corr=-0.10, mult_stop=0, max_lot=0.0), "shrinks"),
    "steep_to_zero": (dict(lots=0.10, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=6, multi_lots_level2_corr=-0.30, mult_stop=0, max_lot=0.0), "zero_volume"),
    "min_order": (dict(lots=0.10, mult_type="min_order", multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=6, multi_lots_level2_corr=-0.10, mult_stop=0, max_lot=0.0), "min_order"),
    "uncapped": (dict(lots=0.01, multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=11, multi_lots_level2_corr=0.02, mult_stop=0, max_lot=0.0), "uncapped"),
}


def settings_of(shape: str) -> dict:
    return dict(COMMON, **SHAPES[shape][0])


def _engine(cls, kw, is_buy, gates=None, quiet=False):
    kw = dict(kw)
    if quiet:
        kw["open_positions"] = False
    return cls(EngineSettings(**kw), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy, shared_gates=gates,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def ladder(shape: str, n: int = 15, **override) -> list:
    """The lot of knee 1..n the engine's own `_lot_for_level` gives for a shape (no tape needed)."""
    eng = _engine(TickGridEngine, dict(settings_of(shape), **override), True)
    return [float(eng._lot_for_level(i)) for i in range(1, n + 1)]


def ladder_property(shape: str) -> tuple:
    """(ok, text): does the previewed ladder show the property the shape is named for?"""
    want = SHAPES[shape][1]
    lad = ladder(shape)
    txt = "ladder " + " ".join("%.2f" % x for x in lad)
    if want == "flat":
        return len(set(lad)) == 1, txt
    if want == "capped":
        return (lad[-1] == lad[-2] == lad[-3] and lad[-1] > lad[0] and all(b >= a for a, b in zip(lad, lad[1:]))), txt
    if want == "shrinks":
        return (max(lad) > lad[-1] > 0.0), txt
    if want == "zero_volume":
        return (lad[-1] == 0.0 and max(lad) > 0.0), txt
    if want == "min_order":
        other = ladder(shape, mult_type="last_order")
        return (lad != other and lad[0] == 0.10), txt + " | last_order " + " ".join("%.2f" % x for x in other)
    if want == "uncapped":
        return (lad[-1] >= 1.0 and all(b >= a for a, b in zip(lad, lad[1:])) and settings_of(shape)["max_lot"] == 0.0), txt
    raise ValueError(want)


def cycles_key(cycles) -> list:
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time) if c.closed else "", c.close_reason, round(float(c.profit), 6), bool(c.closed)) for c in cycles]


def run_drivers(shape: str, ticks: pd.DataFrame) -> dict:
    """{driver: (BUY cycles key list, the BUY engine)} for one shape: single-side slow and fast, interleaved slow and fast (both sides trade)."""
    kw = settings_of(shape)
    out = {}
    for name, cls in (("slow-single", TickGridEngine), ("fast-single", VectorizedTickGridEngine)):
        eng = _engine(cls, kw, True)
        out[name] = (cycles_key(eng.run(ticks.copy())), eng)
    for name, cls, runner in (("slow-il", TickGridEngine, run_interleaved), ("fast-il", VectorizedTickGridEngine, run_interleaved_fast)):
        g = GateTimers()
        short = _engine(cls, kw, False, gates=g)
        long_ = _engine(cls, kw, True, gates=g)
        sc, lc = runner(short, long_, ticks.copy(), deposit=DEPOSIT, stop_out_level_percent=None)
        out[name] = (cycles_key(list(sc) + list(lc)), long_)
    return out


def first_difference(a: list, b: list):
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else None
        y = b[i] if i < len(b) else None
        if x != y:
            return i, x, y
    return None


def check_shape(shape: str, ticks: pd.DataFrame, log=print) -> list:
    """The failures of one shape (a list of text lines; [] = the shape is equal on all four drivers AND reached its rule)."""
    fails = []
    ok, txt = ladder_property(shape)
    log("  %-15s %s%s" % (shape, "" if ok else "LADDER NOT AS NAMED: ", txt))
    if not ok:
        fails.append("%s: the ladder does not show the property the shape is named for (%s)" % (shape, txt))
    t0 = time.time()
    res = run_drivers(shape, ticks)
    keys = {d: res[d][0] for d in DRIVERS}
    # slow single against fast single, slow interleaved against fast interleaved (the single-side and the interleaved books differ by construction: the SELL side shares the account there)
    for a, b in (("slow-single", "fast-single"), ("slow-il", "fast-il")):
        diff = first_difference(keys[a], keys[b])
        if diff is not None:
            i, x, y = diff
            fails.append("%s: %s and %s part at cycle %d of %d/%d: %s | %s" % (shape, a, b, i, len(keys[a]), len(keys[b]), x, y))
    depth = max([c[1] for c in keys["slow-single"]] or [0])
    zero_refused = int(getattr(res["slow-single"][1], "zero_volume_orders_refused", 0) or 0)
    log("  %-15s cycles %d/%d (single/interleaved), deepest basket %d, zero-volume refusals %d, %.0f s" % (
        "", len(keys["slow-single"]), len(keys["slow-il"]), depth, zero_refused, time.time() - t0))
    if depth < MIN_DEPTH:
        fails.append("%s: the deepest basket on this tape is %d knees (< %d): the lot rule was not reached, the comparison says nothing" % (shape, depth, MIN_DEPTH))
    if SHAPES[shape][1] == "zero_volume" and zero_refused == 0:
        fails.append("%s: no zero-volume add was refused on this tape: the path the shape exists for did not fire" % shape)
    return fails


# --- the tape -------------------------------------------------------------------------------------------------------------------

def load_slice(symbol: str, d0: str, d1: str, cache_dir: str | None = None) -> pd.DataFrame:
    """The ticks [d0, d1) of the symbol's covering window in the tick cache (time, bid, ask)."""
    import datetime as dt
    import pyarrow.parquet as pq
    from python_bridge import tick_cache
    cache_dir = cache_dir or tick_cache._DEFAULT_CACHE_DIR
    lo, hi = dt.datetime.fromisoformat(d0), dt.datetime.fromisoformat(d1)
    path = tick_cache._find_covering_window(symbol, lo, hi, cache_dir)
    if path is None:
        raise SystemExit("lot_shape_parity: no covering window for %s %s..%s in %s" % (symbol, d0, d1, cache_dir))
    tab = pq.read_table(path, columns=["time", "bid", "ask"], filters=[("time", ">=", pd.Timestamp(lo)), ("time", "<", pd.Timestamp(hi))])
    df = tab.to_pandas().reset_index(drop=True)
    if len(df) < 10_000:
        raise SystemExit("lot_shape_parity: only %d ticks in %s..%s of %s" % (len(df), d0, d1, os.path.basename(path)))
    return df


def synthetic_tape(n: int = 20_000, seed: int = 7) -> pd.DataFrame:
    """A seeded random walk with long drifts (so that baskets go deep) and a 2-pip spread: the --self-test tape, no cache needed."""
    rng = np.random.default_rng(seed)
    step = rng.normal(0.0, 0.00004, n)
    regime = np.repeat(rng.choice([-1.0, 0.0, 1.0], size=n // 2000 + 1, p=[0.35, 0.3, 0.35]), 2000)[:n]
    mid = 1.1000 + np.cumsum(step + regime * 0.00001)
    bid = np.round(mid, 5)
    t0 = pd.Timestamp("2025-01-06 00:10:00")
    return pd.DataFrame({"time": [t0 + pd.Timedelta(seconds=2 * k) for k in range(n)], "bid": bid, "ask": np.round(bid + 2 * PIP, 5)})


def run_gate(window=WINDOW, shapes=None, cache_dir=None, log=print) -> int:
    """The determinism gate's call: real ticks, every shape (or the named ones); returns the number of failures."""
    ticks = load_slice(SYMBOL, window[0], window[1], cache_dir)
    log("[lot_shape_parity] %s %s..%s: %d ticks" % (SYMBOL, window[0], window[1], len(ticks)))
    fails = []
    for shape in shapes or list(SHAPES):
        fails += check_shape(shape, ticks, log=log)
    for f in fails:
        log("  FAIL " + f)
    log("[lot_shape_parity] %s" % ("PARITY HOLDS on %d shapes x %d drivers" % (len(shapes or SHAPES), len(DRIVERS)) if not fails else "%d FAILURE(S)" % len(fails)))
    return len(fails)


# --- the instrument's own check --------------------------------------------------------------------------------------------------

class _FakeCycle:
    def __init__(self, profit, levels=9, closed=True, reason="tp"):
        self.direction, self.levels, self.open_time, self.close_time = 1, levels, "2025-01-06T00:00", "2025-01-06T01:00"
        self.profit, self.closed, self.close_reason = profit, closed, reason


def self_test() -> int:
    global run_drivers
    import types
    bad = []

    def check(name, cond):
        if not cond:
            bad.append(name)

    # 1. the ladders: each shape shows the property it is named for, on the engine's own function
    for shape in SHAPES:
        ok, txt = ladder_property(shape)
        check("the ladder of %s shows the property it is named for: %s" % (shape, txt), ok)
    check("the steep ladder is zero volume from knee 10 on", ladder("steep_to_zero")[9:] == [0.0] * 6)
    check("min_order is not the last_order ladder", ladder("min_order") != ladder("min_order", mult_type="last_order"))
    check("the control is flat at 0.01 (the anchor of the gate)", set(ladder("control_flat")) == {0.01})
    check("uncapped has no cap", settings_of("uncapped")["max_lot"] == 0.0 and ladder("uncapped")[-1] > 2.0)
    # 2. the keys and the difference detector
    k1, k2, k3 = cycles_key([_FakeCycle(1.5)]), cycles_key([_FakeCycle(1.5000004)]), cycles_key([_FakeCycle(1.5001)])
    check("a profit 4e-7 apart is the same cycle, 1e-4 apart is not", k1 == k2 and k1 != k3)
    check("a different reason is a different cycle", cycles_key([_FakeCycle(1.5, reason="tp")]) != cycles_key([_FakeCycle(1.5, reason="basket_depth")]))
    check("equal lists have no difference", first_difference(k1, list(k1)) is None)
    check("a changed cycle is a difference", first_difference(k1, k3) is not None)
    check("a missing cycle is a difference both ways", first_difference(k1, []) is not None and first_difference([], k1) is not None)
    # 3. the four drivers are the four they claim to be, and they agree on a synthetic tape with every shape reaching its rule
    ticks = synthetic_tape()
    small = ticks.iloc[:4000].reset_index(drop=True)
    res = run_drivers("control_flat", small)
    check("slow-single is the slow engine", type(res["slow-single"][1]) is TickGridEngine)
    check("fast-single is the fast engine", type(res["fast-single"][1]) is VectorizedTickGridEngine)
    check("slow-il is the slow engine", type(res["slow-il"][1]) is TickGridEngine)
    check("fast-il is the fast engine", type(res["fast-il"][1]) is VectorizedTickGridEngine)
    for shape in SHAPES:
        f = check_shape(shape, ticks, log=lambda m: None)
        check("%s: four drivers agree and the lot rule is reached %s" % (shape, f[:1]), f == [])
    quiet = pd.DataFrame({"time": [pd.Timestamp("2025-01-06 00:10:00") + pd.Timedelta(seconds=2 * k) for k in range(2000)], "bid": [1.1000] * 2000, "ask": [1.1002] * 2000})
    q = check_shape("negative_slope", quiet, log=lambda m: None)
    check("a quiet tape is reported as not reaching the lot rule", bool(q) and "lot rule was not reached" in q[0])
    # 4. the verdicts of check_shape on doctored driver results (the real run_drivers is put back in finally)
    real = run_drivers
    deep = [(1, 9, "a", "b", "tp", 1.0, True)]
    other = [(1, 9, "a", "b", "tp", 2.0, True)]
    eng = types.SimpleNamespace(zero_volume_orders_refused=5)
    none = types.SimpleNamespace(zero_volume_orders_refused=0)

    def fake(keys, e=eng):
        return lambda shape, tk: {d: (keys[d], e) for d in DRIVERS}
    try:
        same = {d: deep for d in DRIVERS}
        run_drivers = fake(same)
        check("equal drivers on a deep tape are a pass", check_shape("negative_slope", ticks, log=lambda m: None) == [])
        run_drivers = fake(dict(same, **{"fast-single": other}))
        r = check_shape("negative_slope", ticks, log=lambda m: None)
        check("the single-side pair is compared", len(r) == 1 and "slow-single and fast-single part at cycle 0" in r[0])
        run_drivers = fake(dict(same, **{"fast-il": other}))
        r = check_shape("negative_slope", ticks, log=lambda m: None)
        check("the interleaved pair is compared", len(r) == 1 and "slow-il and fast-il part at cycle 0" in r[0])
        run_drivers = fake(dict(same, **{"slow-il": other}))
        r = check_shape("negative_slope", ticks, log=lambda m: None)
        check("the slow interleaved book is compared with the fast one, not with the single-side book", len(r) == 1 and "slow-il and fast-il" in r[0])
        shallow = {d: [(1, MIN_DEPTH - 1, "a", "b", "tp", 1.0, True)] for d in DRIVERS}
        run_drivers = fake(shallow)
        r = check_shape("negative_slope", ticks, log=lambda m: None)
        check("a tape whose baskets stop one knee short of MIN_DEPTH is reported", len(r) == 1 and "lot rule was not reached" in r[0])
        run_drivers = fake(same, none)
        r = check_shape("steep_to_zero", ticks, log=lambda m: None)
        check("the steep shape without a refused zero-volume add is reported", len(r) == 1 and "zero-volume" in r[0])
        check("the other shapes do not need a zero-volume refusal", check_shape("uncapped", ticks, log=lambda m: None) == [])
    finally:
        run_drivers = real
    if bad:
        print("FAILED")
        for b in bad:
            print("  - " + b)
        return 1
    print("lot_shape_parity self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--window", nargs=2, metavar=("FROM", "TO"), default=list(WINDOW))
    ap.add_argument("--shapes", default="", help="comma separated; default all: " + ",".join(SHAPES))
    ap.add_argument("--cache-dir", default=None)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    names = [s for s in a.shapes.split(",") if s] or None
    for s in names or []:
        if s not in SHAPES:
            raise SystemExit("unknown shape %r (have %s)" % (s, ", ".join(SHAPES)))
    return 1 if run_gate(tuple(a.window), names, a.cache_dir) else 0


if __name__ == "__main__":
    sys.exit(main())
