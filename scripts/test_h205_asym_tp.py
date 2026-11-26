# -*- coding: utf-8 -*-
"""HYPOTHESIS #205 (Старик's recipe): asymmetric TP (sell 20-21 / buy 18-19)
+ a 14-knee limit survives hostile trends better than a symmetric default at
comparable profit. Holds one base config's grid geometry fixed and varies ONLY
the per-side TP and max_open_orders, over a hostile window (2024 H2 USD trend,
where grids hang) and a normal one (2025 H1). Survivability = net_liq
(close-now, prices the hang) + worst open floating; profit = net_profit.

    python -X utf8 scripts/test_h205_asym_tp.py
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402

BASE = json.load(open(os.path.join(ROOT, "run_catalog", "_h205", "EURUSD_base.json"),
                     encoding="utf-8"))
SYMBOL = "EURUSD"
WINDOWS = {"hostile_2024H2": (datetime(2024, 6, 1), datetime(2024, 12, 1)),
           "normal_2025H1": (datetime(2025, 1, 1), datetime(2025, 6, 1))}


def variant(tp_sell: int, tp_buy: int, max_orders: int) -> dict:
    c = dict(BASE)
    c["take_proffit_base_pips_sell"] = tp_sell
    c["take_proffit_base_pips_buy"] = tp_buy
    c["max_open_orders_base_sell"] = max_orders
    c["max_open_orders_base_buy"] = max_orders
    return c


# NOTE: the base config's grid_level2_start_base=15 means the 2nd grid tier
# opens at knee 15, so a 14-knee cap is INVALID for it (validation rejects it).
# The recipe's knee-limit needs a base whose tiers fit in <=14 knees - tested
# separately. Here we isolate the TP-ASYMMETRY lever (the core of the recipe)
# at the base's own 15-knee ceiling, so the only thing varying is per-side TP.
VARIANTS = {
    "symmetric_19": variant(19, 19, 15),
    "starik_sell21_buy18": variant(21, 18, 15),   # recipe direction: sell TP > buy TP
    "reverse_sell18_buy21": variant(18, 21, 15),  # opposite (optimizer liked buy-higher on EURUSD)
}


def run(cfg: dict, df: datetime, dt: datetime) -> dict:
    r = run_one_trial(cfg, SYMBOL, df, dt, reference_deposit=10000.0,
                      check_stop_out=True, truncate_at_stop_out=True, account_leverage=500,
                      stop_out_level_percent=50.0, enable_swap=True, enable_commission=True,
                      use_ledger_sweep=False, delay_min_ms=0, delay_max_ms=0)
    m = r.get("metrics", r) if isinstance(r, dict) else {}
    return {"net": round(float(m.get("net_profit") or 0.0), 1),
            "net_liq": round(float(m.get("net_profit_liquidation") or 0.0), 1),
            "open_float": round(float(m.get("open_cycle_floating") or 0.0), 1),
            "trades": m.get("trades"),
            "dd_pct": m.get("balance_max_drawdown_abs_pct")}


def main() -> None:
    out = {}
    for wname, (df, dt) in WINDOWS.items():
        print(f"\n=== {wname} ({df.date()}..{dt.date()}) ===", flush=True)
        out[wname] = {}
        for vname, cfg in VARIANTS.items():
            res = run(cfg, df, dt)
            out[wname][vname] = res
            print(f"  {vname:30s} net={res['net']:+8.1f} net_liq={res['net_liq']:+8.1f} "
                  f"open_float={res['open_float']:+8.1f} trades={res['trades']}", flush=True)
    json.dump(out, open(os.path.join(ROOT, "run_catalog", "_h205", "result.json"),
                        "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("\n-> run_catalog/_h205/result.json")


if __name__ == "__main__":
    main()
