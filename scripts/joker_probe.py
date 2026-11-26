# -*- coding: utf-8 -*-
"""JOKER hypothesis first probe (user 2026-08-01): aggression (minlot=lots_base)
+ tail-shedding guard (guard_close_all_by_drawdown_money) as the primary levers.
Sweeps lots_base x guard on a real martingale grid (USDCAD Pareto3 base) over a
hostile trend window (2024 H2, where the tail bites) and a normal one (2025 H1),
in the INTERLEAVED driver (account guards ONLY enforce there - guard-drop lesson).

Reads the empirical anchor for the theory: profit scales ~with lot L while the
guard caps the loss per fire at ~G, so bigger L should improve the win/loss
ratio UNTIL either (a) a gap ruins the account before the guard fires, or (b)
the guard fires so often in a trend that the accumulated G drains it.

Metrics: net (realized), net_liq (close-now honest), max balance DD%, stop_out
(ruin flag), trades. |stop_out != None| = the account hit the 50% margin wall.

    python -X utf8 scripts/joker_probe.py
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
# interleaved driver is ~6min/run, so the first probe focuses on the hostile
# window (where tail-shedding matters) and the informative lot/guard core;
# widen once the direction is clear.
WINDOWS = {"hostile_2024H2": (datetime(2024, 6, 1), datetime(2024, 12, 1))}
LOTS = [0.01, 0.05, 0.1]                   # minlot aggression (user's 0.01->0.1)
GUARDS = [0.0, 1000.0, 2000.0]            # close-all-by-drawdown-money ($ on 10k)


def variant(lot: float, guard: float) -> dict:
    c = dict(BASE)
    c["lots_base_buy"] = lot
    c["lots_base_sell"] = lot
    c["guard_close_all_by_drawdown_money"] = guard
    return c


def run(cfg: dict, df: datetime, dt: datetime) -> dict:
    r = run_one_trial(cfg, SYMBOL, df, dt, reference_deposit=10000.0,
                      check_stop_out=True, truncate_at_stop_out=True, account_leverage=500,
                      stop_out_level_percent=50.0, enable_swap=True, enable_commission=True,
                      use_ledger_sweep=False, delay_min_ms=0, delay_max_ms=0,
                      use_interleaved=True)
    m = r.get("metrics", r) if isinstance(r, dict) else {}
    return {"net": round(float(m.get("net_profit") or 0.0), 0),
            "net_liq": round(float(m.get("net_profit_liquidation") or 0.0), 0),
            "dd_pct": m.get("balance_max_drawdown_abs_pct"),
            "ruin": m.get("stop_out") is not None,
            "trades": m.get("trades")}


def main() -> None:
    out = {}
    for wname, (df, dt) in WINDOWS.items():
        print(f"\n=== {wname} ({df.date()}..{dt.date()}) ===", flush=True)
        print(f"  {'lot':>5} {'guard':>6} | {'net':>8} {'net_liq':>8} {'DD%':>6} {'ruin':>5} trades", flush=True)
        out[wname] = {}
        for lot in LOTS:
            for guard in GUARDS:
                res = run(variant(lot, guard), df, dt)
                out[wname][f"lot{lot}_g{int(guard)}"] = res
                flag = "RUIN" if res["ruin"] else ""
                print(f"  {lot:>5} {int(guard):>6} | {res['net']:>+8.0f} {res['net_liq']:>+8.0f} "
                      f"{str(res['dd_pct']):>6} {flag:>5} {res['trades']}", flush=True)
    os.makedirs(os.path.join(ROOT, "run_catalog", "_joker"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "run_catalog", "_joker", "probe.json"),
                        "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print("\n-> run_catalog/_joker/probe.json", flush=True)


if __name__ == "__main__":
    main()
