# -*- coding: utf-8 -*-
"""A/B test of the built-in ADX regime gate on real XAUUSD library sets.

For each set two identical fast-interleaved runs (bench recipe: $10k, 1:500,
SO50, piggy, costs on, 2022-01-01..2025-01-01 judged, grace to 2025-04-01):

  baseline - the set as-is, no supervisor schedule;
  adx      - the set + an ADX-KILL-SWITCH-ONLY replay schedule: H1 bars
             synthesized from the tick tape, RegimeTracker with the
             supervisor's stock thresholds (period 14, enter 30, exit 25,
             hysteresis), trending rows send {open_first_order: false}
             (block NEW cycles, never freeze grids in flight - policy.py's
             own kill-switch), calm rows send {open_first_order: true}.
             The vol_ratio parameter re-tiering of the full policy is
             deliberately OMITTED: it would swap the set's native params
             for EURUSD-ish supervisor bases and the comparison would stop
             measuring the ADX gate.

Sets are limited to SUP-clamp-safe ones (every schedule row re-applies
bridge_apply.mqh's SUP_MIN/MAX clamp to the 5 tiered fields, exactly like
the live EA would; a set with mult 26.7 would get silently clamped to 3.0
and the A/B would measure the clamp, not the gate).

Cards: run_catalog/ADX_AB_XAU/<set>__<mode>.json (resumable) +
_SUMMARY.json after all runs.

Usage:
    python -X utf8 scripts/adx_ab_xau.py [--workers N] [--report]
"""
import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SYMBOL = "XAUUSD"
DATE_FROM = datetime(2022, 1, 1)
DATE_TO = datetime(2025, 1, 1)
FETCH_TO = datetime(2025, 4, 1)
DEPOSIT = 10000.0
OUT_DIR = os.path.join(ROOT, "run_catalog", "ADX_AB_XAU")
BENCH_DIR = os.path.join(ROOT, "run_catalog", "BENCH_XAU_GRID")
XAU_SETS = os.path.join(ROOT, "sets", "Сеты с рабочего стола", "Xauusd")

# clamp-safe sets only (see module docstring)
SETS = {
    "xau": os.path.join(XAU_SETS, "xau.set"),                    # HF: gs14 tp14 mult1.4 ms15 lots0.01
    "alpari": os.path.join(XAU_SETS, "XAUUSD_BrokerP.set"),       # HF: gs14 tp14 mult1.25 ms15 lots0.1
    "test_mt5": os.path.join(XAU_SETS, "XAUUSD_test_MT5.set"),   # HF: gs25 tp14 mult1.4 ms15 lots0.1
    "xau2": os.path.join(XAU_SETS, "xau2.set"),                  # conserv asym: S 23/20 x1.0, L 45/28 x2.9, candle filter
    "xau3": os.path.join(XAU_SETS, "xau3.set"),                  # wide asym: S 34/95 x1.0, L 90/95 x2.7, candle filter
}

# job -> (set key, EngineSettings overrides for BOTH sides, deposit).
# Round 1 (raw sets, $10k) showed every raw library set stops out within
# days-weeks of 2022-01; a feature can't be judged on a 3-day account, so
# round 2 adds the bench island (a verified 3-year survivor, see
# BENCH_XAU_GRID/_REPORT.md) and the conservative sets at their plausible
# design deposit.
JOBS: dict[str, tuple[str, dict | None, float]] = {
    "xau": ("xau", None, 10000.0),
    "alpari": ("alpari", None, 10000.0),
    "test_mt5": ("test_mt5", None, 10000.0),
    "xau2": ("xau2", None, 10000.0),
    "xau3": ("xau3", None, 10000.0),
    "island_gs105_ml18.8": ("xau", {"grid_step": 105, "max_lot": 18.8}, 10000.0),
    "island_gs110_ml16.8": ("xau", {"grid_step": 110, "max_lot": 16.8}, 10000.0),
    "xau2_50k": ("xau2", None, 50000.0),
    "xau3_50k": ("xau3", None, 50000.0),
}
MODES = ("baseline", "adx")


def _card_path(set_name: str, mode: str) -> str:
    return os.path.join(OUT_DIR, f"{set_name}__{mode}.json")


def _derived_paths() -> dict:
    return {"spread_points": os.path.join(BENCH_DIR, "_derived_spread_points.npy"),
            "bar_range_pips": os.path.join(BENCH_DIR, "_derived_bar_range.npy"),
            "minutes_i64": os.path.join(BENCH_DIR, "_derived_minutes.npy")}


_CTX: dict = {}


def _build_adx_rows(ticks, pip_size: float) -> tuple[list[dict], dict]:
    """Kill-switch-only schedule rows over H1 bars from the tape + stats.
    Warmup: the tape starts at DATE_FROM, so the first ~2*period H1 bars
    yield no reading (RegimeTracker.replay returns None) - no row is
    emitted and the engines trade the set's own settings there, same as
    baseline."""
    from python_bridge.addon_grids import candle_bars_from_ticks
    from python_bridge.config import SupervisorConfig
    from python_bridge.regime import RegimeTracker

    cfg = SupervisorConfig(symbol=SYMBOL)  # stock thresholds = the shipped feature
    bars = candle_bars_from_ticks(ticks, 60)
    tracker = RegimeTracker(cfg.adx_trend_threshold, cfg.adx_release_threshold,
                            cfg.vol_baseline_bars)
    readings = tracker.replay(bars, cfg.adx_period, cfg.atr_period, pip_size)

    rows, trending = [], 0
    for bar_time, reading in readings:
        if reading is None:
            continue
        if reading.is_trending:
            trending += 1
            o = {"open_positions": True, "open_first_order": False}
        else:
            o = {"open_positions": True, "open_first_order": True}
        rows.append({"time": int(np.datetime64(bar_time, "s").astype(np.int64)),
                     "long": o, "short": o})
    stats = {
        "adx_period": cfg.adx_period,
        "enter_threshold": cfg.adx_trend_threshold,
        "exit_threshold": cfg.adx_release_threshold,
        "timeframe": "H1",
        "rows": len(rows),
        "trending_rows": trending,
        "trending_share": round(trending / len(rows), 4) if rows else None,
    }
    return rows, stats


def _init_worker():
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.set_converter import convert_file

    _CTX["spec"] = symbol_spec.load(SYMBOL)
    _CTX["pip_size"] = tick_cache.load_pip_size(SYMBOL)
    _CTX["ticks"] = tick_cache.load_or_fetch_mmap(SYMBOL, DATE_FROM, FETCH_TO,
                                                  require_cache=True)
    _CTX["final"] = np.datetime64(DATE_TO.isoformat())
    _CTX["derived"] = {name: np.load(path, mmap_mode="r")
                       for name, path in _derived_paths().items() if os.path.exists(path)}
    _CTX["convs"] = {name: convert_file(path, strict=False)
                     for name, path in SETS.items()}
    _CTX["rows"], _CTX["adx_stats"] = _build_adx_rows(_CTX["ticks"], _CTX["pip_size"])
    _CTX["fo_bars"] = {}  # candle-filter TF -> bars (xau2/xau3 use 30m/…)


def _fo_bars(tf_minutes: int):
    from python_bridge.addon_grids import candle_bars_from_ticks
    if tf_minutes not in _CTX["fo_bars"]:
        _CTX["fo_bars"][tf_minutes] = candle_bars_from_ticks(_CTX["ticks"], tf_minutes)
    return _CTX["fo_bars"][tf_minutes]


def _run_job(job: tuple):
    job_name, mode = job
    set_key, overrides, deposit = JOBS[job_name]
    from python_bridge import provenance
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.schedule import SettingsSchedule
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

    conv = _CTX["convs"][set_key]
    spec, pip_size = _CTX["spec"], _CTX["pip_size"]
    ticks, final = _CTX["ticks"], _CTX["final"]
    gates = GateTimers()

    def make(is_buy):
        base = conv.long_settings if is_buy else conv.short_settings
        settings = dataclasses.replace(base, final_stop_trading=final,
                                       **(overrides or {}))
        sched = None
        if mode == "adx":
            sched = SettingsSchedule(settings, _CTX["rows"], "long" if is_buy else "short")
        fo_bars = (_fo_bars(conv.candle_filter_tf_minutes)
                   if settings.candles_for_open_first_order else None)
        extra = {} if SYMBOL == "EURUSD" else {"point_size": spec.point}
        eng = VectorizedTickGridEngine(
            settings, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, schedule=sched, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False,
            first_order_bars=fo_bars, **extra,
        )
        eng._precomputed_derived = _CTX["derived"]
        return eng

    t0 = time.time()
    short_eng, long_eng = make(False), make(True)
    short_cycles, long_cycles = run_interleaved_fast(
        short_eng, long_eng, ticks, account_guards=conv.guards, deposit=deposit,
        stop_out_level_percent=50.0, ledger_sweep=True,
    )
    all_cycles = short_cycles + long_cycles
    closed = [c for c in all_cycles if c.closed]
    open_snap = [c for c in all_cycles if not c.closed]
    reasons: dict = {}
    for c in closed:
        reasons[c.close_reason] = reasons.get(c.close_reason, 0) + 1
    denials: dict = {}
    for eng in (short_eng, long_eng):
        for k, v in eng.gate_denials.items():
            denials[k] = denials.get(k, 0) + v
    card = {
        "experiment": "ADX_AB_XAU", "set": job_name,
        "set_file": os.path.relpath(SETS[set_key], ROOT), "mode": mode,
        "overrides": overrides,
        "symbol": SYMBOL, "window": [DATE_FROM.isoformat(), DATE_TO.isoformat()],
        "recipe": {"mode": "fast_interleaved+piggy", "stop_out": 50.0, "swap": True,
                   "commission": True, "delay_ms": [0, 0], "deposit": deposit,
                   "leverage": 500},
        "adx": _CTX["adx_stats"] if mode == "adx" else None,
        "closed_cycles": len(closed),
        "withdrawn": round(short_eng.ledger_withdrawn, 2),
        "active_balance": round(short_eng.ledger_active_balance, 2),
        "piggy_total": round(short_eng.ledger_withdrawn + short_eng.ledger_active_balance
                             + sum(c.profit for c in open_snap) - deposit, 2),
        "stopped_out_at": (str(short_eng.stopped_out_at)
                           if short_eng.stopped_out_at is not None else None),
        "worst_cycle": round(min((c.profit for c in closed), default=0.0), 2),
        "max_levels": max((c.levels for c in all_cycles), default=0),
        "close_reasons": reasons,
        "fo_supervisor_denials": denials.get("fo_supervisor_switch", 0),
        "min_margin_level_percent": (round(short_eng.min_margin_level_percent, 1)
                                     if short_eng.min_margin_level_percent is not None
                                     else None),
        "elapsed_sec": round(time.time() - t0, 1),
        "provenance": provenance.engine_fingerprint(engine="fast_interleaved"),
    }
    card = provenance.seal(card)
    path = _card_path(job_name, mode)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return job_name, mode, card["piggy_total"], card["stopped_out_at"], card["elapsed_sec"]


def summarize() -> None:
    from python_bridge import provenance
    pairs = {}
    for name in JOBS:
        cards = {}
        for mode in MODES:
            p = _card_path(name, mode)
            if os.path.exists(p):
                cards[mode] = json.load(open(p, encoding="utf-8"))
        if len(cards) == 2:
            pairs[name] = cards
    if not pairs:
        print("[adx-ab] no complete pairs yet")
        return
    rows = {}
    for name, c in pairs.items():
        b, a = c["baseline"], c["adx"]
        rows[name] = {
            "set_file": b["set_file"],
            "overrides": b.get("overrides"),
            "deposit": b["recipe"]["deposit"],
            "baseline": {k: b[k] for k in ("piggy_total", "stopped_out_at",
                                           "closed_cycles", "worst_cycle", "max_levels",
                                           "min_margin_level_percent")},
            "adx": {k: a[k] for k in ("piggy_total", "stopped_out_at", "closed_cycles",
                                      "worst_cycle", "max_levels",
                                      "min_margin_level_percent")},
            "adx_blocked_evals": a["fo_supervisor_denials"],
            "piggy_delta": round(a["piggy_total"] - b["piggy_total"], 2),
        }
    summary = provenance.seal({
        "experiment": "ADX_AB_XAU",
        "adx": next(iter(pairs.values()))["adx"]["adx"],
        "sets": rows,
        "generated_at": datetime.utcnow().isoformat() + "Z",
    })
    path = os.path.join(OUT_DIR, "_SUMMARY.json")
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    for name, r in rows.items():
        b, a = r["baseline"], r["adx"]
        print(f"[adx-ab] {name}: base {b['piggy_total']:+.0f}"
              f"{' SO@' + b['stopped_out_at'] if b['stopped_out_at'] else ''}"
              f" -> adx {a['piggy_total']:+.0f}"
              f"{' SO@' + a['stopped_out_at'] if a['stopped_out_at'] else ''}"
              f" (delta {r['piggy_delta']:+.0f}, blocked evals {r['adx_blocked_evals']})",
              flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        summarize()
        return

    os.makedirs(OUT_DIR, exist_ok=True)
    jobs = [(n, m) for n in JOBS for m in MODES
            if not os.path.exists(_card_path(n, m))]
    print(f"[adx-ab] {len(jobs)} runs pending", flush=True)
    if jobs:
        workers = args.workers
        if workers <= 0:
            import multiprocessing
            import psutil
            budget = psutil.virtual_memory().available * 0.85
            workers = int(max(1, min(multiprocessing.cpu_count() - 2, len(jobs),
                                     budget // int(1.2 * 2**30))))
        print(f"[adx-ab] pool {workers} workers", flush=True)
        import multiprocessing as mp
        done = 0
        with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
            for name, mode, piggy, so, sec in pool.imap_unordered(_run_job, jobs):
                done += 1
                print(f"[adx-ab] {name}/{mode}: piggy={piggy:+.0f}"
                      f"{' SO@' + so if so else ''} ({sec:.0f}s) [{done}/{len(jobs)}]",
                      flush=True)
    summarize()
    print("[adx-ab] ALL DONE", flush=True)


if __name__ == "__main__":
    main()
