# -*- coding: utf-8 -*-
"""LEVERAGE-THRESHOLD sweep (user 2026-08-01, Старик: 'grid bots ineffective
below ~400 leverage'). Leverage sets the margin CAPACITY to hold a deepening
martingale ladder through an adverse move before the 50%-margin stop-out
force-closes it at a loss. Sweeps account_leverage on a grid config and measures
where ruin kicks in. Kopilka ON (honest per-capital margin), interleaved (account-
wide margin modelled).

2026-08-01 REWRITE (user "исправь ошибки и преврати их в код"): routed through the
study dispatcher with a per-config job_timeout instead of an in-process
run_one_trial loop with no timeout - the same no-timeout error class that hung the
kopilka sweep 7.4h. account_leverage varies per config so each leverage is its own
dispatch call (2 lots each). Kept LOCAL and run only after the kopilka sweep frees
the box (see the chain that launches this) so two dispatch calls don't collide on
local RAM.

  python -X utf8 scripts/leverage_sweep.py            # dispatch
  python -X utf8 scripts/leverage_sweep.py --report
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.study import dispatch_configs

BASE = json.load(open(os.path.join(ROOT, "run_catalog", "_basket_tmp",
                                   "USDCAD_d103ca06.json"), encoding="utf-8"))
SYMBOL = "USDCAD"
FROM, TO = "2024-06-01", "2024-12-01"    # hostile 2024H2 (the tail bites)
LOTS = [0.01, 0.1]
LEVERAGES = [40, 100, 200, 400, 500]     # Старик's claimed threshold ~400
CATALOG = os.path.join(ROOT, "run_catalog", "_joker", "LEV_SWEEP")
# 40 min: the 2024H2 window is 6 months (lighter than the 4-year kopilka distance);
# configs run sequentially (local_cap=1, full CPU each) so the timeout is real work,
# not parallel-contention inflation.
JOB_TIMEOUT = 2400


def _flags(lev: int) -> list:
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0", "--account-leverage", str(lev),
            "--stop-out-level-percent", "50", "--reference-deposit", "10000",
            "--grace-period-days", "21", "--conversion-mode", "static"]


def _cfg(lot: float) -> dict:
    c = dict(BASE)
    c["lots_base_buy"] = lot
    c["lots_base_sell"] = lot
    return c


def run() -> None:
    for lev in LEVERAGES:
        jobs = {f"lot{lot}_lev{lev}": _cfg(lot) for lot in LOTS}
        dispatch_configs(f"lev_sweep_{lev}", jobs, SYMBOL, FROM, TO, _flags(lev),
                         CATALOG, remote=False, job_timeout=JOB_TIMEOUT,
                         local_per_worker_gb=3.5, local_reserve_gb=6.0, local_cap=1)
    report()


def report() -> None:
    print(f"\n=== LEVERAGE sweep (USDCAD hostile 2024H2, kopilka, dispatched) ===")
    print(f"  {'lot':>5} {'lev':>5} | {'net':>8} {'net_liq':>8} {'DD%':>6} {'ruin':>5} trades")
    out = {}
    for lot in LOTS:
        for lev in LEVERAGES:
            key = f"lot{lot}_lev{lev}"
            p = os.path.join(CATALOG, f"{key}.json")
            if not os.path.exists(p):
                print(f"  {lot:>5} {lev:>5} | {'(pending/timeout)':>8}")
                out[key] = {"status": "pending_or_timeout"}
                continue
            m = json.load(open(p, encoding="utf-8"))["payload"]
            m = m.get("metrics", m)
            row = {"net": round(float(m.get("net_profit") or 0.0)),
                   "net_liq": round(float(m.get("net_profit_liquidation") or 0.0)),
                   "dd_pct": m.get("balance_max_drawdown_abs_pct"),
                   "ruin": m.get("stop_out") is not None, "trades": m.get("trades")}
            out[key] = row
            flag = "RUIN" if row["ruin"] else ""
            print(f"  {lot:>5} {lev:>5} | {row['net']:>+8.0f} {row['net_liq']:>+8.0f} "
                  f"{str(row['dd_pct']):>6} {flag:>5} {row['trades']}")
    os.makedirs(os.path.join(ROOT, "run_catalog", "_joker"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "run_catalog", "_joker", "leverage_sweep.json"),
                        "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
