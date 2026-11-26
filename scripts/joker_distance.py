# -*- coding: utf-8 -*-
"""JOKER survivorship test (user hypothesis 2026-08-01): the first probe found
the tail-shedding mechanism works on the hostile 2024H2 window AND that the
guard must scale with the lot (sweet spot guard/lot ~= 20000: 0.05/1000 and
0.1/2000 both won, mismatched guards lost). The open question is DISTANCE /
survivorship bias: does the sweet spot survive the FULL 4-year period, or does
aggression + guard blow up (margin ruin) or bleed out (guard churn) over a long
run with several regimes?

Runs the key configs over the full period (interleaved fast path enforces the
guard; delay 0/0 is required or guards silently drop). Watch `ruin` (margin
stop-out) and net_liq (close-now honest) over the whole distance.

    python -X utf8 scripts/joker_distance.py
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402

BASE = json.load(open(os.path.join(ROOT, "run_catalog", "_basket_tmp",
                                   "USDCAD_d103ca06.json"), encoding="utf-8"))
SYMBOL = "USDCAD"
FROM, TO = datetime(2022, 6, 1), datetime(2026, 7, 27)   # the full distance
# (lot, guard): baseline, aggressive-no-guard control, and the two sweet spots
CONFIGS = [
    ("baseline_0.01_g0", 0.01, 0.0),
    ("aggressive_0.1_g0", 0.1, 0.0),         # does the open tail blow up over 4y?
    ("sweetspot_0.1_g2000", 0.1, 2000.0),    # ratio 20000 - survives the distance?
    ("sweetspot_0.05_g1000", 0.05, 1000.0),  # ratio 20000
]


def run(lot: float, guard: float) -> dict:
    c = dict(BASE)
    c["lots_base_buy"] = lot
    c["lots_base_sell"] = lot
    c["guard_close_all_by_drawdown_money"] = guard
    r = run_one_trial(c, SYMBOL, FROM, TO, reference_deposit=10000.0,
                      check_stop_out=True, truncate_at_stop_out=True, account_leverage=500,
                      stop_out_level_percent=50.0, enable_swap=True, enable_commission=True,
                      use_ledger_sweep=False, delay_min_ms=0, delay_max_ms=0,
                      use_interleaved=True, conversion_mode="static")
    m = r.get("metrics", r) if isinstance(r, dict) else {}
    return {"net": round(float(m.get("net_profit") or 0.0), 0),
            "net_liq": round(float(m.get("net_profit_liquidation") or 0.0), 0),
            "dd_pct": m.get("balance_max_drawdown_abs_pct"),
            "ruin": m.get("stop_out") is not None,
            "trades": m.get("trades")}


def main() -> None:
    print(f"=== JOKER distance {FROM.date()}..{TO.date()} (USDCAD, full period) ===", flush=True)
    print(f"  {'config':22s} | {'net':>9} {'net_liq':>9} {'DD%':>6} {'ruin':>5} trades", flush=True)
    out = {}
    for name, lot, guard in CONFIGS:
        r = run(lot, guard)
        out[name] = r
        flag = "RUIN" if r["ruin"] else ""
        print(f"  {name:22s} | {r['net']:>+9.0f} {r['net_liq']:>+9.0f} "
              f"{str(r['dd_pct']):>6} {flag:>5} {r['trades']}", flush=True)
    os.makedirs(os.path.join(ROOT, "run_catalog", "_joker"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "run_catalog", "_joker", "distance.json"),
                        "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("\n-> run_catalog/_joker/distance.json", flush=True)


if __name__ == "__main__":
    main()
