"""Precomputes a supervisor decision schedule for backtesting.

Runs the exact same regime.py/policy.py code the live supervisor uses over
historical bars (walk-forward, no lookahead — see RegimeTracker.replay), and
writes a JSON-Lines schedule that logic/bridge/bridge_replay.mqh loads at
OnInit when SupervisorReplayEnabled=true. This is how the live "brain" gets
tested in the Strategy Tester without a live Python process in the loop.

Usage:
    python -m python_bridge.precompute_backtest_overrides EURUSD 2024-01-01 2025-01-01
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta

from .config import SupervisorConfig
from .policy import build_overrides
from .probe import simulate_probe
from .regime import RegimeTracker
from .write_command import common_files_dir

_TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}


def schedule_path(symbol: str, file_name: str | None = None) -> str:
    name = file_name or f"setka_replay_{symbol}.jsonl"
    return os.path.join(common_files_dir(), name)


def build_schedule_rows(cfg: SupervisorConfig, df, pip_size: float) -> list[dict]:
    """The actual regime-replay + override computation, pulled out of
    precompute() so a caller that already has bars in hand (e.g. from a
    local cache - see tick_cache.load_or_fetch_rates) can build the SAME
    schedule rows without any MT5 I/O or a disk round-trip through a JSONL
    file. df must already include cfg's own lookback bars before the
    tested range (RegimeTracker.replay needs the warmup)."""
    tracker = RegimeTracker(cfg.adx_trend_threshold, cfg.adx_release_threshold, cfg.vol_baseline_bars)
    readings = tracker.replay(df, cfg.adx_period, cfg.atr_period, pip_size)

    # Fixed probe params (not cfg's own tunable grid/lot fields) - the probe
    # is a stable yardstick, computed once regardless of which candidate
    # SupervisorConfig is being evaluated this trial.
    long_probes = short_probes = None

    if cfg.use_probe:
        long_probes = simulate_probe(
            df, pip_size, cfg.probe_grid_step_pips, cfg.probe_take_profit_pips,
            cfg.probe_multi_lots_factor, direction=1, base_lot=cfg.probe_base_lot,
        )
        short_probes = simulate_probe(
            df, pip_size, cfg.probe_grid_step_pips, cfg.probe_take_profit_pips,
            cfg.probe_multi_lots_factor, direction=-1, base_lot=cfg.probe_base_lot,
        )

    rows = []
    for i, (bar_time, reading) in enumerate(readings):
        if reading is None:
            continue

        long_probe = long_probes[i] if long_probes is not None else None
        short_probe = short_probes[i] if short_probes is not None else None

        # buy/sell independent since 2026-07-11 (were the SAME dict object
        # for both keys - one shared SupervisorConfig, no per-side split).
        long_overrides = build_overrides(reading, cfg, "buy", long_probe, short_probe)
        short_overrides = build_overrides(reading, cfg, "sell", long_probe, short_probe)
        rows.append({"time": int(bar_time), "long": long_overrides, "short": short_overrides})

    if not rows:
        raise RuntimeError("no schedule rows built - increase lookback_bars or check the date range")

    return rows


def precompute(
    cfg: SupervisorConfig,
    date_from: datetime,
    date_to: datetime,
    lookback_bars: int = 400,
    out_path: str | None = None,
) -> str:
    # deferred import: MetaTrader5 (mt5_feed's own top-level dependency)
    # isn't installable on Linux at all - build_schedule_rows() above is
    # pure computation and doesn't need it, so keeping this module
    # importable without mt5_feed lets a Linux/remote worker (see
    # python_bridge/remote/) use build_schedule_rows() directly.
    from . import mt5_feed

    mt5_feed.connect()
    try:
        pip_size = mt5_feed.symbol_pip_size(cfg.symbol)
        lookback_start = date_from - timedelta(minutes=_TF_MINUTES[cfg.timeframe] * lookback_bars)
        df = mt5_feed.fetch_rates_range(cfg.symbol, cfg.timeframe, lookback_start, date_to)
    finally:
        mt5_feed.shutdown()

    rows = build_schedule_rows(cfg, df, pip_size)

    target = out_path or schedule_path(cfg.symbol)
    os.makedirs(os.path.dirname(target), exist_ok=True)

    with open(target, "w", encoding="ascii") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")

    print(f"wrote {len(rows)} rows -> {target}")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol", help="must match CURRENT_SYMBOL as seen by the EA")
    parser.add_argument("date_from", help="YYYY-MM-DD (UTC)")
    parser.add_argument("date_to", help="YYYY-MM-DD (UTC)")
    parser.add_argument("--timeframe", default="H1", choices=list(_TF_MINUTES))
    parser.add_argument(
        "--lookback-bars",
        type=int,
        default=400,
        help="extra history fetched before date_from so indicators are warmed up by the time the tested range starts",
    )
    parser.add_argument("--out", default=None, help="override the output path (default: Common\\Files\\setka_replay_<symbol>.jsonl)")
    args = parser.parse_args()

    cfg = SupervisorConfig(symbol=args.symbol, timeframe=args.timeframe)
    date_from = datetime.strptime(args.date_from, "%Y-%m-%d")
    date_to = datetime.strptime(args.date_to, "%Y-%m-%d")

    precompute(cfg, date_from, date_to, lookback_bars=args.lookback_bars, out_path=args.out)


if __name__ == "__main__":
    main()
