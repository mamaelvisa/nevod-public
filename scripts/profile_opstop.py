# -*- coding: utf-8 -*-
"""op_stop hot-path profiler (engine perf task, 2026-08-02): quantify how a
pending-ladder-heavy config spends its ticks, to validate the sparse-skip-
while-ladder-live design before implementing it.

Runs ONE single-side fast-engine pass over a slice of the cached XAUUSD
window and reports:
  - share of ticks routed through _pending_mode_step (the per-tick wall)
  - share of those that are QUIET (no basket mutation, cursor advanced by 1)
    -> the ceiling of what an event-skip can reclaim
  - retry-active / tp-invalid-stage ticks (states the skip must fall back on)
  - optional cProfile top functions (--cprofile)

Usage (from repo root):
  python -X utf8 scripts/profile_opstop.py --set xau6 --months 2 [--cprofile]
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SYMBOL = "XAUUSD"
CACHE_FROM = datetime(2022, 6, 1)
CACHE_TO = datetime(2026, 7, 28)

C = {"pending_ticks": 0, "quiet_ticks": 0, "retry_ticks": 0,
     "tpinv_ticks": 0, "step_calls_advanced_gt1": 0}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", default="xau6")
    ap.add_argument("--months", type=float, default=2.0)
    ap.add_argument("--start", default="2022-06-01")
    ap.add_argument("--side", choices=["buy", "sell"], default="buy")
    ap.add_argument("--cprofile", action="store_true")
    ap.add_argument("--interleaved", action="store_true",
                    help="run the xau_phase0 recipe (both sides + kopilka + "
                         "guards + SO50) instead of one bare side")
    ap.add_argument("--deposit", type=float, default=1_000_000.0)
    args = ap.parse_args()

    import numpy as np
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.set_converter import convert_file
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

    set_path = os.path.join(ROOT, "sets", "xau_study", args.set + ".set")
    conv = convert_file(set_path, strict=False)
    spec = symbol_spec.load(SYMBOL)
    pip = tick_cache.load_pip_size(SYMBOL)

    full = tick_cache.load_or_fetch_mmap(SYMBOL, CACHE_FROM, CACHE_TO, require_cache=True)
    t_all = full["time"].values
    start = np.datetime64(args.start)
    end = start + np.timedelta64(int(args.months * 30.44 * 86400), "s")
    lo = int(np.searchsorted(t_all, start, side="left"))
    hi = int(np.searchsorted(t_all, end, side="left"))
    ticks = tick_cache.TickArrays(t_all[lo:hi], full["bid"].values[lo:hi],
                                  full["ask"].values[lo:hi])
    n = len(ticks)
    print(f"[prof] {args.set} {args.side} {args.start}+{args.months}mo: "
          f"{n:,} ticks ({lo:,}..{hi:,})", flush=True)

    final = t_all[hi - 1]
    gates = GateTimers()

    def make(is_buy: bool) -> VectorizedTickGridEngine:
        base = conv.long_settings if is_buy else conv.short_settings
        s = dataclasses.replace(base, final_stop_trading=final,
                                candles_for_open_first_order=0)
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            s.open_first_order = False
            s.open_positions = False
        return VectorizedTickGridEngine(
            s, pip_size=pip, contract_size=spec.usd_per_unit_per_lot, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None,
            first_order_bars=None, collect_float_curve=False, point_size=spec.point,
        )

    engine = make(args.side == "buy")

    orig_step = VectorizedTickGridEngine._pending_mode_step

    def counted_step(self, times, bids, asks, spread_points, bar_range_pips, i, n_):
        C["pending_ticks"] += 1
        if self._pending_ladder_retry is not None:
            C["retry_ticks"] += 1
        if self._tp_invalid_stage:
            C["tpinv_ticks"] += 1
        ver = self._basket_ver
        j = orig_step(self, times, bids, asks, spread_points, bar_range_pips, i, n_)
        if self._basket_ver == ver and j == i + 1:
            C["quiet_ticks"] += 1
        elif j > i + 1:
            C["step_calls_advanced_gt1"] += 1
        return j

    VectorizedTickGridEngine._pending_mode_step = counted_step
    try:
        def go():
            if not args.interleaved:
                return engine.run(ticks)
            from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
            se, le = make(False), make(True)
            sc, lc = run_interleaved_fast(
                se, le, ticks, account_guards=conv.guards,
                deposit=float(args.deposit), stop_out_level_percent=50.0,
                ledger_sweep=True)
            so = se.stopped_out_at
            print(f"[prof] interleaved dep={args.deposit:,.0f} "
                  f"SO={'None' if so is None else str(so)[:19]}", flush=True)
            return sc + lc

        t0 = time.time()
        if args.cprofile:
            import cProfile
            import pstats
            pr = cProfile.Profile()
            pr.enable()
            cycles = go()
            pr.disable()
        else:
            cycles = go()
        dt = time.time() - t0
    finally:
        VectorizedTickGridEngine._pending_mode_step = orig_step

    closed = sum(1 for c in cycles if c.closed)
    print(f"[prof] elapsed {dt:.1f}s  ({n / dt / 1e6:.2f} Mticks/s)  "
          f"cycles closed={closed}", flush=True)
    pt = C["pending_ticks"]
    print(f"[prof] pending-mode ticks: {pt:,} = {pt / n * 100:.1f}% of window")
    if pt:
        print(f"[prof]   quiet (skippable): {C['quiet_ticks']:,} = "
              f"{C['quiet_ticks'] / pt * 100:.2f}% of pending ticks")
        print(f"[prof]   retry-active: {C['retry_ticks']:,}  "
              f"tp-invalid: {C['tpinv_ticks']:,}  "
              f"advanced>1 (tp/add fills): {C['step_calls_advanced_gt1']:,}")

    if args.cprofile:
        stats = pstats.Stats(pr)
        stats.sort_stats("cumulative")
        stats.print_stats(25)


if __name__ == "__main__":
    main()
