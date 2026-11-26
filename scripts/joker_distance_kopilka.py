# -*- coding: utf-8 -*-
"""JOKER survivorship test (user hypothesis 2026-08-01): does the aggression+guard
sweet spot (guard/lot ~= 20000) survive the FULL 4-year distance, or blow up
(margin ruin) / bleed out (guard churn)?

2026-08-01 REWRITE (user "исправь ошибки и преврати их в код"): routed through the
study dispatcher instead of calling run_one_trial in-process with NO timeout. The
old form hung 7.4h on an aggressive-lot op_stop config (a pathological hanging
ladder makes every tick expensive - memory nevod-opstop-engine-cost) and blocked
the whole queue behind it, needing a manual kill. dispatch_configs runs each
config as a capped subprocess (job_timeout) so a pathological config is aborted
and reported, never grinds forever; it also self-sizes and can place on FARMNODE.

  python -X utf8 scripts/joker_distance_kopilka.py            # dispatch
  python -X utf8 scripts/joker_distance_kopilka.py --report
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
FROM, TO = "2022-06-01", "2026-07-27"
# (lot, guard): baseline, aggressive-no-guard control, and the two sweet spots
CONFIGS = [
    ("baseline_0.01_g0", 0.01, 0.0),
    ("aggressive_0.1_g0", 0.1, 0.0),
    ("sweetspot_0.1_g2000", 0.1, 2000.0),
    ("sweetspot_0.05_g1000", 0.05, 1000.0),
]
CATALOG = os.path.join(ROOT, "run_catalog", "_joker", "KOPILKA_DIST")
# 90 min: a 4-year USDCAD interleaved config runs ~30-60 min at FULL CPU; a config
# still grinding past this is the pathological op_stop hang (the 7.4h one). Configs
# run SEQUENTIALLY (local_cap=1) so each gets a whole core - 4 heavy configs in
# parallel just quarter each other's CPU and all blow the timeout (learned 08-01).
JOB_TIMEOUT = 5400


def _flags() -> list:
    # adaptive catalog config (NO --static-mode) + KOPILKA recipe; delay 0/0
    # required or the guard silently drops (memory nevod-guard-drop-import-bug)
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0", "--account-leverage", "500",
            "--stop-out-level-percent", "50", "--reference-deposit", "10000",
            "--grace-period-days", "21", "--conversion-mode", "static"]


def _cfg(lot: float, guard: float) -> dict:
    c = dict(BASE)
    c["lots_base_buy"] = lot
    c["lots_base_sell"] = lot
    c["guard_close_all_by_drawdown_money"] = guard
    return c


def run() -> None:
    jobs = {name: _cfg(lot, guard) for name, lot, guard in CONFIGS}
    # USDCAD is light (~3GB/worker); keep it local so it doesn't fight the gold
    # studies on FARMNODE. job_timeout caps a pathological op_stop config.
    _res, failures = dispatch_configs("joker_kopilka", jobs, SYMBOL, FROM, TO, _flags(),
                                      CATALOG, remote=False, job_timeout=JOB_TIMEOUT,
                                      local_per_worker_gb=3.5, local_reserve_gb=6.0, local_cap=1)
    for name in failures:
        print(f"  {name}: FAILED/TIMEOUT (>{JOB_TIMEOUT}s -> pathological, aborted not hung)")
    report()


def report() -> None:
    print(f"\n=== JOKER distance KOPILKA {FROM}..{TO} (USDCAD, dispatched) ===")
    print(f"  {'config':22s} | {'net':>9} {'net_liq':>9} {'DD%':>6} {'ruin':>5} trades")
    out = {}
    for name, lot, guard in CONFIGS:
        p = os.path.join(CATALOG, f"{name}.json")
        if not os.path.exists(p):
            print(f"  {name:22s} | {'(pending/timeout)':>9}")
            out[name] = {"status": "pending_or_timeout"}
            continue
        m = json.load(open(p, encoding="utf-8"))["payload"]
        m = m.get("metrics", m)
        row = {"net": round(float(m.get("net_profit") or 0.0)),
               "net_liq": round(float(m.get("net_profit_liquidation") or 0.0)),
               "dd_pct": m.get("balance_max_drawdown_abs_pct"),
               "ruin": m.get("stop_out") is not None, "trades": m.get("trades")}
        out[name] = row
        flag = "RUIN" if row["ruin"] else ""
        print(f"  {name:22s} | {row['net']:>+9.0f} {row['net_liq']:>+9.0f} "
              f"{str(row['dd_pct']):>6} {flag:>5} {row['trades']}")
    os.makedirs(os.path.join(ROOT, "run_catalog", "_joker"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "run_catalog", "_joker", "distance_kopilka.json"),
                        "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
