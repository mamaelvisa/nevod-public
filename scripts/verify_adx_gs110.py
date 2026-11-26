# -*- coding: utf-8 -*-
"""Real-MT5 ground truth for the ADX_AB_XAU finding on the island survivor
gs110/ml16.8 (grid_step=110, max_lot_coef=16.8 override on xau.set):
scripts/adx_ab_xau.py found the built-in ADX kill-switch schedule made this
config MUCH WORSE (piggy +4013 -> -582) - a surprising result the user
asked to check against a real MT5 Strategy Tester pass, not just the
Python engine.

Two real MT5 passes (release5.ex5 via tester_control, Model=4, deposit
$10k, leverage 500, SO 50%):
  baseline - xau.set's own S_/B_ inputs with GridStep/MaxLotCoef
             overridden to 110/16.8 on both sides, verbatim, no supervisor.
  adx      - same inputs + SupervisorReplayEnabled=true pointed at a
             kill-switch-only schedule (blocks ONLY new-cycle opens in
             ADX-trending H1 windows, stock thresholds 14/30/25) built from
             REAL MT5 H1 rate history (mt5.copy_rates_range) - the actual
             production path bridge_replay.mqh consumes, not the
             tick-resampled bars adx_ab_xau.py used for speed. This is
             deliberately the more faithful of the two schedule sources.

Also runs the SAME two configs through the Python slow reference engine
(engine/schedule.py's SettingsSchedule/ScheduleCursor - the actual replay
model, not a reimplementation) over the identical window, so the report
shows both python-vs-python (matches adx_ab_xau.py's claim?) and
python-vs-MT5 (fidelity of the core) side by side.

Usage:
    python -X utf8 scripts/verify_adx_gs110.py [--date-to 2022-09-01]
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

SET_PATH = os.path.join(ROOT, "sets", "Сеты с рабочего стола", "Xauusd", "xau.set")
SYMBOL = "XAUUSD"
GRID_STEP = 110
MAX_LOT = 16.8
DATE_FROM = datetime(2022, 1, 1)
SCHEDULE_NAME = "adx_verify_gs110_xau.jsonl"
OUT_PATH = os.path.join(ROOT, "run_catalog", "ADX_AB_XAU", "_MT5_VERIFY_gs110.json")


def build_overridden_inputs(date_to: datetime) -> str:
    from python_bridge.set_converter import _SECTION_KEY, parse_set_file

    kv = parse_set_file(SET_PATH)
    kv["S_GridStep"] = str(GRID_STEP)
    kv["B_GridStep"] = str(GRID_STEP)
    kv["S_MaxLotCoef"] = str(MAX_LOT)
    kv["B_MaxLotCoef"] = str(MAX_LOT)
    lines = [f"{k}={v}" for k, v in kv.items()
             if not _SECTION_KEY.search(k) and k != "FinalGridDate"]
    lines.append(f"FinalGridDate={date_to.strftime('%Y.%m.%d')}")
    return "\n".join(lines)


def build_kill_switch_rows(date_to: datetime, lookback_bars: int = 400):
    """Kill-switch-only schedule from REAL MT5 H1 history - the production
    bar source (mt5_feed.fetch_rates_range), not tick-resampled bars.
    Mirrors precompute_backtest_overrides.build_schedule_rows()'s walk-
    forward RegimeTracker.replay() call, but sends ONLY
    {open_positions, open_first_order} per row (policy.py's own kill-switch
    dict) instead of the full vol-ratio-retiered override - so this
    schedule tests the ADX gate in isolation, same intent as
    scripts/adx_ab_xau.py's _build_adx_rows()."""
    from python_bridge import mt5_feed
    from python_bridge.config import SupervisorConfig
    from python_bridge.regime import RegimeTracker

    mt5_feed.connect()
    try:
        pip_size = mt5_feed.symbol_pip_size(SYMBOL)
        lookback_start = DATE_FROM - timedelta(hours=lookback_bars)
        df = mt5_feed.fetch_rates_range(SYMBOL, "H1", lookback_start, date_to)
    finally:
        mt5_feed.shutdown()

    cfg = SupervisorConfig(symbol=SYMBOL)  # stock thresholds - the shipped feature
    tracker = RegimeTracker(cfg.adx_trend_threshold, cfg.adx_release_threshold,
                            cfg.vol_baseline_bars)
    readings = tracker.replay(df, cfg.adx_period, cfg.atr_period, pip_size)

    rows, trending = [], 0
    for bar_time, reading in readings:
        if reading is None:
            continue
        if reading.is_trending:
            trending += 1
            o = {"open_positions": True, "open_first_order": False}
        else:
            o = {"open_positions": True, "open_first_order": True}
        rows.append({"time": int(bar_time), "long": o, "short": o})
    stats = {"adx_period": cfg.adx_period, "enter_threshold": cfg.adx_trend_threshold,
             "exit_threshold": cfg.adx_release_threshold, "timeframe": "H1",
             "bar_source": "mt5_feed.fetch_rates_range (real broker H1 history)",
             "rows": len(rows), "trending_rows": trending,
             "trending_share": round(trending / len(rows), 4) if rows else None}
    return rows, stats


def run_python_side(date_to: datetime, rows: list, mode: str):
    """Fast (vectorized) reference engine with (mode="adx") or without
    (mode="baseline") engine/schedule.py's SettingsSchedule - the SAME
    schedule format bridge_replay.mqh consumes (VectorizedTickGridEngine
    inherits TickGridEngine's constructor unchanged, so schedule= works
    identically; only start_time is refused by the fast engine, unused
    here). This is the actual replay model, not a reimplementation, and
    matches the speed path real supervisor campaigns use - the slow
    per-tick engine on 8 months of dense XAU ticks was retried-out."""
    import dataclasses

    from python_bridge import symbol_spec, tick_cache
    from python_bridge.addon_grids import _slice_ticks
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.schedule import SettingsSchedule
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    from python_bridge.set_converter import convert_file

    conv = convert_file(SET_PATH, strict=False)
    final = np.datetime64(date_to.isoformat())
    spec = symbol_spec.load(SYMBOL)
    pip_size = tick_cache.load_pip_size(SYMBOL)
    # matches the BENCH_XAU_GRID cache's own date range (exact-filename
    # cache lookup) - slice down to the actually-tested window + grace.
    full_ticks = tick_cache.load_or_fetch_mmap(
        SYMBOL, datetime(2022, 1, 1), datetime(2025, 4, 1), require_cache=True)
    ticks = _slice_ticks(full_ticks, np.datetime64(DATE_FROM.isoformat()),
                         np.datetime64((date_to + timedelta(days=90)).isoformat()))
    gates = GateTimers()

    def make(is_buy):
        base = conv.long_settings if is_buy else conv.short_settings
        settings = dataclasses.replace(base, final_stop_trading=final,
                                       grid_step=GRID_STEP, max_lot=MAX_LOT)
        sched = SettingsSchedule(settings, rows, "long" if is_buy else "short") \
            if mode == "adx" else None
        extra = {"point_size": spec.point}
        return VectorizedTickGridEngine(
            settings, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, schedule=sched, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False, **extra,
        )

    t0 = time.time()
    short_eng, long_eng = make(False), make(True)
    short_cycles, long_cycles = run_interleaved_fast(
        short_eng, long_eng, ticks, account_guards=conv.guards, deposit=10000.0,
        stop_out_level_percent=50.0, ledger_sweep=True,
    )
    all_cycles = short_cycles + long_cycles
    closed = [c for c in all_cycles if c.closed]
    open_snap = [c for c in all_cycles if not c.closed]
    piggy_total = (short_eng.ledger_withdrawn + short_eng.ledger_active_balance
                  + sum(c.profit for c in open_snap) - 10000.0)
    return {
        "mode": mode, "closed_cycles": len(closed),
        "piggy_total": round(piggy_total, 2),
        "stopped_out_at": str(short_eng.stopped_out_at) if short_eng.stopped_out_at else None,
        "elapsed_sec": round(time.time() - t0, 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date-to", default="2022-09-01")
    ap.add_argument("--timeout-sec", type=int, default=2400)
    ap.add_argument("--skip-python", action="store_true")
    args = ap.parse_args()
    date_to = datetime.fromisoformat(args.date_to)

    print(f"[verify] building kill-switch schedule from real MT5 H1 history "
          f"({DATE_FROM.date()}..{date_to.date()})...", flush=True)
    rows, adx_stats = build_kill_switch_rows(date_to)
    print(f"[verify] schedule: {adx_stats}", flush=True)

    from python_bridge.precompute_backtest_overrides import schedule_path
    sched_path = schedule_path(SYMBOL, file_name=SCHEDULE_NAME)
    os.makedirs(os.path.dirname(sched_path), exist_ok=True)
    with open(sched_path, "w", encoding="ascii") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    print(f"[verify] wrote {len(rows)} rows -> {sched_path}", flush=True)

    result = {"symbol": SYMBOL, "override": {"grid_step": GRID_STEP, "max_lot": MAX_LOT},
              "window": [DATE_FROM.isoformat(), date_to.isoformat()], "adx": adx_stats}

    py_results = {}
    if not args.skip_python:
        for mode in ("baseline", "adx"):
            print(f"[verify] python {mode}...", flush=True)
            py_results[mode] = run_python_side(date_to, rows, mode)
            print(f"[verify]   -> {py_results[mode]}", flush=True)
    result["python"] = py_results

    from python_bridge.optimize_supervisor_config import run_backtest_pass

    baseline_inputs = build_overridden_inputs(date_to)
    print("[verify] dispatching real MT5 pass: baseline (no supervisor)...", flush=True)
    mt5_baseline = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol=SYMBOL, timeframe="H1",
        date_from=DATE_FROM, date_to=date_to, replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=args.timeout_sec, raw_tester_inputs=baseline_inputs,
    )
    print(f"[verify]   -> {mt5_baseline}", flush=True)

    adx_inputs = baseline_inputs + (
        f"\nSupervisorReplayEnabled=true\nSupervisorReplayFileName={SCHEDULE_NAME}\n"
    )
    print("[verify] dispatching real MT5 pass: adx (supervisor replay)...", flush=True)
    mt5_adx = run_backtest_pass(
        seq=int(time.time() * 1000) + 1, ea_name="release5", symbol=SYMBOL, timeframe="H1",
        date_from=DATE_FROM, date_to=date_to, replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=args.timeout_sec, raw_tester_inputs=adx_inputs,
    )
    print(f"[verify]   -> {mt5_adx}", flush=True)

    result["mt5"] = {"baseline": mt5_baseline, "adx": mt5_adx}
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"[verify] saved -> {OUT_PATH}", flush=True)
    print("[verify] ALL DONE", flush=True)


if __name__ == "__main__":
    main()
