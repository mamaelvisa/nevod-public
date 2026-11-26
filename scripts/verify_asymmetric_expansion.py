# -*- coding: utf-8 -*-
"""Real-MT5 verification of the 2026-07-11 buy/sell independence expansion
(user: "найди асимметричные сеты и проверь на них" -> "Запускай"): a
GENUINELY asymmetric SupervisorConfig - buy and sell differ on both the
DYNAMIC tiered fields (grid_step/take_proffit/mult_stop/multi_lots_factor/
max_lot, driven through the ADX-regime schedule) and STATIC per-side fields
(grid_add_pips_base/mult_start_base), all inside the supervisor's own
live-override clamp range (SUP_MIN/MAX_* - no confounding clamp effect) -
run BOTH through the fast Python engine (supervisor_worker.run_one_trial,
the ACTUAL fast-optimizer trial path) and a REAL MT5 Strategy Tester pass
(optimize_supervisor_config.run_backtest_pass, using the new
per_side_tester_inputs/global_tester_inputs/max_open_orders emission).

Window/base values borrowed from scripts/verify_engine_determinism.py's own
reference config (known to trade actively over EURUSD 2025-01-01..2025-06-01,
182 cycles when applied symmetrically) - the BUY side here is exactly that
reference; SELL is deliberately different.

Comparison recipe matches the project's established control recipe
(ENGINE_PARITY.md): swap ON, commission ON, delay 0/0, Model=4, candle
filter off, leverage 1:500, SO 50%.

Usage:
    python -X utf8 scripts/verify_asymmetric_expansion.py
"""
# netprofit:ok - сверка python против настоящего MT5: net_profit здесь инвариант паритета, а не мера эджа.
# Правило и цена ошибки: scripts/net_profit_lint.py (T-315, 15.09.2026).
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import (  # noqa: E402
    SupervisorConfig,
    candle_filter_tester_inputs,
    global_tester_inputs,
    per_side_tester_inputs,
)
from python_bridge.margin_check import NATIVE_MAX_OPEN_ORDERS  # noqa: E402
from python_bridge.precompute_backtest_overrides import precompute  # noqa: E402

SYMBOL = "EURUSD"
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 6, 1)
DEPOSIT = 10000.0
LEVERAGE = 500
OUT_PATH = os.path.join(ROOT, "run_catalog", "_VERIFY_ASYMMETRIC_EXPANSION.json")


def build_config() -> SupervisorConfig:
    cfg = SupervisorConfig(
        symbol=SYMBOL,
        adx_trend_threshold=27.49080237694725,
        adx_release_threshold=17.83580223207784,
        use_probe=False,
        # BUY = the determinism-gate reference config (known-active baseline)
        grid_step_base_pips_buy=32,
        take_proffit_base_pips_buy=18,
        multi_lots_factor_base_buy=1.2936111842654618,
        mult_stop_base_buy=2,
        max_lot_base_buy=1.1616722433639892,
        # SELL = deliberately different, still inside SUP_MIN/MAX_* (no clamp confound)
        grid_step_base_pips_sell=45,
        take_proffit_base_pips_sell=25,
        multi_lots_factor_base_sell=1.6,
        mult_stop_base_sell=5,
        max_lot_base_sell=3.0,
        # static per-side fields (PER_SIDE_STATIC_FIELDS) - buy stays at the
        # EA shipped default, sell is tuned, exercising that plumbing too
        grid_add_pips_base_sell=5,
        mult_start_base_sell=5,
        max_open_orders_base_buy=NATIVE_MAX_OPEN_ORDERS,
        max_open_orders_base_sell=NATIVE_MAX_OPEN_ORDERS,
    )
    problems = cfg.validate()
    if problems:
        raise RuntimeError(f"invalid config: {problems}")
    return cfg


def run_python_side(cfg: SupervisorConfig) -> dict:
    sys.path.insert(0, os.path.join(ROOT, "python_bridge", "loadtest"))
    from python_bridge.loadtest.supervisor_worker import run_one_trial

    cfg_dict = {f.name: getattr(cfg, f.name) for f in cfg.__dataclass_fields__.values()
               if f.name not in ("symbol", "timeframe")}
    t0 = time.time()
    result = run_one_trial(
        cfg_dict, SYMBOL, DATE_FROM, DATE_TO,
        reference_deposit=DEPOSIT, grace_period_days=21,
        enable_swap=True, enable_commission=True,
        delay_min_ms=0, delay_max_ms=0,
    )
    print(f"[python] done in {time.time()-t0:.0f}s: net_profit={result['metrics']['net_profit']:+.2f} "
          f"cycles={result['metrics']['trades']} (корзины)", flush=True)
    return result


def run_mt5_side(cfg: SupervisorConfig, schedule_name: str) -> dict:
    from python_bridge.optimize_supervisor_config import run_backtest_pass

    global_inputs = {**candle_filter_tester_inputs(cfg), **global_tester_inputs(cfg)}
    for k in ("StopTrade_ByDrawdownPercent", "No1Order_ByDrawdownPercent", "CloseAllOrders_ByDrawdownPercent"):
        global_inputs.pop(k, None)

    tester_date_to = DATE_TO + timedelta(days=90)
    result = run_backtest_pass(
        seq=int(time.time() * 1000),
        ea_name="release5",
        symbol=SYMBOL,
        timeframe=cfg.timeframe,
        date_from=DATE_FROM,
        date_to=tester_date_to,
        replay_file_name=schedule_name,
        deposit=DEPOSIT,
        currency="USD",
        leverage=LEVERAGE,
        model=4,
        max_spread=50,
        final_grid_date=DATE_TO.strftime("%Y.%m.%d"),
        timeout_sec=2400,
        per_side_inputs=per_side_tester_inputs(cfg),
        max_open_orders=(cfg.max_open_orders_base_buy, cfg.max_open_orders_base_sell),
        global_inputs=global_inputs,
    )
    print(f"[mt5] -> {result}", flush=True)
    return result


def main() -> None:
    cfg = build_config()
    print(f"[verify] asymmetric config: buy grid_step={cfg.grid_step_base_pips_buy} "
          f"sell grid_step={cfg.grid_step_base_pips_sell}, buy mult_stop={cfg.mult_stop_base_buy} "
          f"sell mult_stop={cfg.mult_stop_base_sell}, buy max_lot={cfg.max_lot_base_buy} "
          f"sell max_lot={cfg.max_lot_base_sell}", flush=True)

    print("[verify] building real MT5 H1 regime schedule...", flush=True)
    schedule_path = precompute(cfg, DATE_FROM, DATE_TO + timedelta(days=90), lookback_bars=400)
    schedule_name = os.path.basename(schedule_path)
    print(f"[verify] schedule -> {schedule_path}", flush=True)

    print("[verify] running python side (supervisor_worker.run_one_trial)...", flush=True)
    py_result = run_python_side(cfg)

    print("[verify] dispatching real MT5 pass...", flush=True)
    mt5_result = run_mt5_side(cfg, schedule_name)

    py_profit = py_result["metrics"]["net_profit"]
    mt5_profit = mt5_result["profit"]
    gap = (mt5_profit - py_profit) / abs(py_profit) * 100 if py_profit else None

    summary = {
        "symbol": SYMBOL, "date_from": str(DATE_FROM), "date_to": str(DATE_TO),
        "config": {f.name: getattr(cfg, f.name) for f in cfg.__dataclass_fields__.values()},
        "python": {"net_profit": py_profit, "trades": py_result["metrics"]["trades"]},
        "mt5": mt5_result,
        "gap_percent": gap,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)

    print(f"\n=== RESULT ===")
    # T-092: одно слово, две РАЗНЫЕ величины - питон считает КОРЗИНЫ, MT5
    # считает ПОЗИЦИИ (STAT_TRADES). Подписаны, чтобы их не вычитали.
    print(f"python: net_profit={py_profit:+.2f} "
          f"cycles={py_result['metrics']['trades']} (корзины)")
    print(f"mt5:    profit={mt5_profit:+.2f} "
          f"trades={mt5_result.get('trades')} (позиции, НЕ сравнимо с корзинами)")
    print(f"gap: {gap:+.2f}%" if gap is not None else "gap: n/a")
    print(f"saved -> {OUT_PATH}")
    print("ALL DONE")


if __name__ == "__main__":
    main()
