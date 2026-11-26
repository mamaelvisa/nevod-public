"""Runs ONE Python-engine trial (fetch real ticks, run both sides) in its
own process and reports wall time + peak memory (Windows working-set high
water mark, via psutil - tracked automatically for the process's whole
lifetime, no polling needed) as a single JSON line on stdout.

Meant to be invoked as a subprocess (python -m python_bridge.loadtest.worker
...) so its memory footprint is genuinely isolated - measuring N trials
back-to-back in ONE long-lived process would conflate them (Python/numpy
retain freed memory in the allocator rather than returning it to the OS,
so a later trial's peak would look inflated by an earlier one's, even
though the earlier one's data is no longer in use). This is also exactly
how the real scheduler will run trials, so the benchmark measures the
actual deployment shape, not an approximation of it.

Usage:
    python -m python_bridge.loadtest.worker EURUSD 2025-01-01 2025-06-01
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime

import psutil


def run_one_trial(symbol: str, date_from: datetime, date_to: datetime, use_cache: bool = True) -> dict:
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

    from python_bridge import mt5_feed, tick_cache
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

    t_start = time.perf_counter()

    # MT5 is a data SOURCE, not a participant in the trial itself - a cache
    # hit means this worker's tick fetch never touches MT5 at all, so N
    # parallel trials against the same (symbol, window) don't contend for
    # the same terminal IPC channel (see tick_cache.py's docstring - this
    # was flagged by the user as the likely real explanation for
    # benchmark_parallel_throughput.py's ceiling being well below raw CPU
    # count). symbol_pip_size is a trivial metadata call, not the
    # contended resource, so it still goes through MT5 either way.
    if use_cache and tick_cache.is_cached(symbol, date_from, date_to):
        ticks = tick_cache.load_or_fetch(symbol, date_from, date_to)
        mt5_feed.connect()
        try:
            pip_size = mt5_feed.symbol_pip_size(symbol)
        finally:
            mt5_feed.shutdown()
    else:
        mt5_feed.connect()
        try:
            ticks = (tick_cache.load_or_fetch(symbol, date_from, date_to) if use_cache
                     else mt5_feed.fetch_ticks_range(symbol, date_from, date_to))
            pip_size = mt5_feed.symbol_pip_size(symbol)
        finally:
            mt5_feed.shutdown()

    t_fetched = time.perf_counter()

    settings = EngineSettings(
        lots=0.01, grid_step=36, take_proffit=19, mult_stop=5,
        multi_lots_factor=1.6746, max_lot=9.68, max_open_orders=15,
    )

    total_cycles = 0
    for is_buy in (True, False):
        engine = VectorizedTickGridEngine(
            settings, pip_size=pip_size, contract_size=100_000.0, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
        )
        cycles = engine.run(ticks)
        total_cycles += len(cycles)

    t_done = time.perf_counter()

    proc = psutil.Process(os.getpid())
    mem = proc.memory_info()
    peak_bytes = getattr(mem, "peak_wset", None) or mem.rss  # peak_wset is Windows-only

    return {
        "symbol": symbol,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "tick_count": len(ticks),
        "fetch_seconds": round(t_fetched - t_start, 3),
        "engine_seconds": round(t_done - t_fetched, 3),
        "total_seconds": round(t_done - t_start, 3),
        "peak_memory_mb": round(peak_bytes / (1024 * 1024), 1),
        "cycles": total_cycles,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol")
    parser.add_argument("date_from", help="YYYY-MM-DD")
    parser.add_argument("date_to", help="YYYY-MM-DD")
    parser.add_argument("--no-cache", action="store_true", help="always fetch fresh from MT5, bypass tick_cache")
    args = parser.parse_args()

    result = run_one_trial(
        args.symbol,
        datetime.strptime(args.date_from, "%Y-%m-%d"),
        datetime.strptime(args.date_to, "%Y-%m-%d"),
        use_cache=not args.no_cache,
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
