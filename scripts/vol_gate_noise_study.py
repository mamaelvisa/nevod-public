# -*- coding: utf-8 -*-
"""Study (task #105 follow-up, 2026-07-19): how often a TIGHT VolCandleMaxSize
produces a real MT5-vs-python profit gap purely from tick-stream noise on the
vol-candle gate (the mechanism found tonight for GBPJPY SELL 01-08/01-10/
01-13 - see CORE_LOG.md), as opposed to a genuine engine defect.

Methodology per candidate .set: convert it, run the FIXED python engine
(current HEAD, is_strong_sleep ported, shared GateTimers, account_guards -
the same EA-faithful run_interleaved() path verify_set.py already uses),
dispatch ONE real MT5 pass with the .set's inputs verbatim (Model=4,
SupervisorReplayEnabled=false - same pattern as verify_set.py/
verify_flea_gbpjpy.py), and compute the whole-month profit gap. GBPJPY
reuses the ALREADY-DISPATCHED real result from tonight's earlier work
(scripts/_flea_gbpjpy_real.json's mt5_result - ground truth, independent
of which python engine version it's compared against) - no new dispatch
needed for it, only a fresh python re-run on the current engine.

Results written incrementally to vol_gate_study_results.json after EACH
candidate (so a mid-run failure/interrupt doesn't lose prior work). Each
real MT5 agent log is snapshotted to its own file
(vol_gate_study_agentlog_<SYMBOL>.log) immediately after its dispatch -
the terminal only retains the MOST RECENT pass, so this must happen
before the next candidate's dispatch overwrites it (lesson from
diff_cycles_v4.py / verify_flea_gbpjpy.py's own comment).
"""
import glob as _glob
import json
import os
import shutil as _shutil
import sys
import time
import traceback
from datetime import datetime, timedelta

ROOT = r"<REPO>"
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import numpy as np
import pandas as pd
from python_bridge import symbol_spec, tick_cache
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.set_converter import convert_file, parse_set_file, _SECTION_KEY

RESULTS_PATH = os.path.join(ROOT, "scripts", "vol_gate_study_results.json")
GRID_STATS = os.path.join(os.environ["APPDATA"], "MetaQuotes", "Terminal",
                          "Common", "Files", "setka_grid_stats.jsonl")

DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 2, 1)
GRACE_DAYS = 5

CANDIDATES = [
    {"symbol": "GBPJPY", "vol_max_pips": 2.0,
     "set_path": os.path.join(ROOT, "sets_tlap_2738",
        "62929_unknown__EA-Setka_v1.43_19_gbpJPY_2017.01.09-2018.02.23_Grid12_Mult1.1_TP200_Down11940_Denya.set"),
     "reuse_real": os.path.join(ROOT, "scripts", "_flea_gbpjpy_real.json")},
    {"symbol": "EURCHF", "vol_max_pips": 5.0,
     "set_path": os.path.join(ROOT, "sets_tlap_2738",
        "100565_Старик__EA_-_Setka_v1.43-R321_-_EURCHF_m1_M0kass_v2.19-dd496_117__180115-210611.set"),
     "reuse_real": None},
    {"symbol": "AUDUSD", "vol_max_pips": 2.0,
     "set_path": os.path.join(ROOT, "sets_tlap_2738",
        "104715_2z_pila__EA_Qj_-_Setka_v.1.44.32_-_AUDUSD-m1__10000__DENYA_2022.01.06_MT5.set"),
     "reuse_real": None},
    {"symbol": "EURUSD", "vol_max_pips": 4.0,
     "set_path": os.path.join(ROOT, "sets_tlap_2738",
        "50443_unknown_EAQj_-_Setka_v1.41_-_EURUSD__start_5300eur_-_agressive_-_daniii88.set"),
     "reuse_real": None},
    {"symbol": "GBPUSD", "vol_max_pips": 3.0,
     "set_path": os.path.join(ROOT, "sets_tlap_2738",
        "62193_unknown_Setka1.43GBPUSD_M12017.01.09-2018.02.23DD8630K6.14Grid28Mult1.5TP35Set113.set"),
     "reuse_real": None},
]


def run_python_side(set_path, symbol):
    conv = convert_file(set_path, strict=True)
    final = np.datetime64(DATE_TO.isoformat())
    conv.short_settings.final_stop_trading = final
    conv.long_settings.final_stop_trading = final

    spec = symbol_spec.load(symbol)
    pip_size = tick_cache.load_pip_size(symbol)
    ticks = tick_cache.load_or_fetch(symbol, DATE_FROM, DATE_TO + timedelta(days=GRACE_DAYS))

    first_order_bars = None
    n_candles = conv.short_settings.candles_for_open_first_order
    if n_candles:
        tf_min = conv.candle_filter_tf_minutes
        bar_time = ticks["time"].dt.floor(f"{tf_min}min")
        agg = ticks.groupby(bar_time)["bid"].agg(["first", "max", "min", "last"])
        first_order_bars = pd.DataFrame({
            "time": agg.index.values,
            "open": agg["first"].to_numpy(), "high": agg["max"].to_numpy(),
            "low": agg["min"].to_numpy(), "close": agg["last"].to_numpy(),
        })

    gates = GateTimers()

    def make(is_buy):
        settings = conv.long_settings if is_buy else conv.short_settings
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            settings.open_first_order = False
            settings.open_positions = False
        extra = {} if symbol == "EURUSD" else {"point_size": spec.point}
        return TickGridEngine(
            settings, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            first_order_bars=first_order_bars, margin_hedged=spec.margin_hedged or None, **extra,
        )

    short_eng, long_eng = make(False), make(True)
    t0 = time.time()
    short_cycles, long_cycles = run_interleaved(
        short_eng, long_eng, ticks, account_guards=conv.guards, deposit=10000.0,
        stop_out_level_percent=50.0)
    elapsed = time.time() - t0

    all_cycles = short_cycles + long_cycles
    closed = [c for c in all_cycles if c.closed]
    open_snap = [c for c in all_cycles if not c.closed]
    closed_profit = sum(c.profit for c in closed)
    open_float = sum(c.profit for c in open_snap)
    return {
        "closed_cycles": len(closed), "closed_profit": closed_profit,
        "open_float": open_float, "liquidation_profit": closed_profit + open_float,
        "stopped_out": short_eng.stopped_out_at is not None,
        "elapsed_sec": elapsed, "warnings": conv.warnings,
    }


def dispatch_real(set_path, symbol):
    from python_bridge.optimize_supervisor_config import run_backtest_pass

    kv = parse_set_file(set_path)
    lines = [f"{k}={v}" for k, v in kv.items()
             if not _SECTION_KEY.search(k) and k != "FinalGridDate"]
    lines.append(f"FinalGridDate={DATE_TO.strftime('%Y.%m.%d')}")
    lines.append("SupervisorReplayEnabled=false")
    raw_inputs = "\n".join(lines)

    with open(GRID_STATS, encoding="utf-8") as f:
        lines_before = sum(1 for _ in f)

    result = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol=symbol, timeframe="H1",
        date_from=DATE_FROM, date_to=DATE_TO + timedelta(days=GRACE_DAYS),
        replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=1200, raw_tester_inputs=raw_inputs,
    )

    for agent_log in _glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"):
        dst = os.path.join(ROOT, "scripts", f"vol_gate_study_agentlog_{symbol}.log")
        _shutil.copy2(agent_log, dst)

    with open(GRID_STATS, encoding="utf-8") as f:
        all_lines = f.read().splitlines()
    real_cycles = [json.loads(ln) for ln in all_lines[lines_before:]]
    return result, real_cycles


def main():
    results = []
    if os.path.exists(RESULTS_PATH):
        with open(RESULTS_PATH, encoding="utf-8") as f:
            results = json.load(f)
    done_symbols = {r["symbol"] for r in results if r.get("status") == "ok"}

    for cand in CANDIDATES:
        symbol = cand["symbol"]
        if symbol in done_symbols:
            print(f"[{symbol}] already done, skipping", flush=True)
            continue
        print(f"\n=== {symbol} (VolCandleMaxSize={cand['vol_max_pips']}) ===", flush=True)
        row = {"symbol": symbol, "vol_max_pips": cand["vol_max_pips"],
               "set_path": cand["set_path"], "status": "running"}
        try:
            py = run_python_side(cand["set_path"], symbol)
            row["python"] = py
            print(f"[{symbol}] python: closed={py['closed_cycles']} "
                  f"liquidation_profit={py['liquidation_profit']:.2f} "
                  f"({py['elapsed_sec']:.0f}s)", flush=True)

            if cand["reuse_real"]:
                with open(cand["reuse_real"], encoding="utf-8") as f:
                    reused = json.load(f)
                real_profit = reused["mt5_result"]["profit"]
                row["real"] = {"reused_from": cand["reuse_real"], "profit": real_profit,
                               "mt5_result": reused["mt5_result"]}
                print(f"[{symbol}] real (REUSED from earlier tonight): profit={real_profit:.2f}", flush=True)
            else:
                print(f"[{symbol}] dispatching real MT5 pass...", flush=True)
                mt5_result, real_cycles = dispatch_real(cand["set_path"], symbol)
                real_profit = mt5_result.get("profit")
                row["real"] = {"mt5_result": mt5_result, "n_cycles": len(real_cycles)}
                print(f"[{symbol}] real: {mt5_result}", flush=True)

            liq = py["liquidation_profit"]
            gap = (real_profit - liq) / abs(liq) * 100 if liq else None
            row["gap_percent"] = gap
            row["status"] = "ok"
            print(f"[{symbol}] GAP: {gap:+.2f}%" if gap is not None else f"[{symbol}] GAP: n/a", flush=True)
        except Exception as e:
            row["status"] = "error"
            row["error"] = f"{type(e).__name__}: {e}"
            row["traceback"] = traceback.format_exc()
            print(f"[{symbol}] ERROR: {e}", flush=True)

        results = [r for r in results if r["symbol"] != symbol] + [row]
        with open(RESULTS_PATH, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1, default=str)
        print(f"[{symbol}] saved to {RESULTS_PATH}", flush=True)

    print("\n=== STUDY DONE ===", flush=True)
    for r in results:
        if r["status"] == "ok":
            print(f"{r['symbol']}: vol_max={r['vol_max_pips']}pips gap={r['gap_percent']:+.2f}%", flush=True)
        else:
            print(f"{r['symbol']}: {r['status']} - {r.get('error')}", flush=True)


if __name__ == "__main__":
    main()
