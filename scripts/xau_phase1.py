# -*- coding: utf-8 -*-
"""XAU study PHASE 1 (user 2026-08-02): NATIVE geometry optimization of the
gold buy-side martingale for CAPITAL EFFICIENCY.

Phase 0 established: capital is the lever (H confirmed, floors $250k-$1M),
overlays refuted — geometry IS the search space. The rule-225 study
(docs/reports/Безоткаты_правило225_2026-08-02.md) adds the frame: gold's
adverse-run tail is ~stationary in PERCENT of price (p99 ≈ 2.7-2.9%, max
4.7%), so grid capacity must be judged as capacity_% = pyramid span /
price — fixed-pip sets structurally decay as price rises.

STAGE A (this script, catalog XAU_PHASE1A): dispatched screen of the
buy-side geometry around the best hand family (xau6 shape: flat step x 37
knees, mult 2.7 capped at 86 lots; sell side kept native — light 60x5 DCA
scalp). One run per combo at a $10M working deposit (KOPILKA): nothing
should stop out, so the run yields a clean pair
    (banked $/mo, worst equity dip $)
and the capital floor is ESTIMATED from one run instead of a deposit
ladder: floor_est ~= max(equity_max_drawdown, initial_equity_drawdown_max)
x 1.25 safety. Efficiency = banked_per_month / floor_est — the ranking
metric. The 8 hand sets ride along as reference cards (ref_*), which also
calibrates floor_est against Phase 0's ladder-measured floors.

Window: 2024-07-01..2026-07-27 (the high-price/brutal-regime epoch — the
capacity_% logic says THIS epoch decides survival; the full 50-month
window is Stage B for the finalists, judged at their estimated floors).

  python -X utf8 scripts/xau_phase1.py            # dispatch the matrix
  python -X utf8 scripts/xau_phase1.py --report   # efficiency ranking

Launch DETACHED from PowerShell (campaign pitfalls memory), not a
harness bg task.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_bridge import config_dict_from_set  # noqa: E402
from python_bridge.study import dispatch_configs  # noqa: E402

SYMBOL = "XAUUSD"
DATE_FROM, DATE_TO = "2024-07-01", "2026-07-27"
MONTHS = 24.9
DEPOSIT = 10_000_000
SET_DIR = os.path.join(ROOT, "sets", "xau_study")
BASE_SET = "xau6"
REF_SETS = ["xau2", "xau3", "xau4", "xau5", "xau6", "xau7_40000",
            "xau8_45000", "xau8_50000"]
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_PHASE1A")

# Buy-side axes around the xau6 shape. Steps chosen so full-pyramid span
# (step x 36) covers 0.65%..3.1% of ~ $3200 gold — the rule-225 tail says
# ~3% covers p99 of yearly adverse runs, ~5% the observed max.
GRID_STEPS = [60, 80, 100, 130, 170, 220, 280]
TPS = [60, 95, 140]
MULTS = [1.5, 2.0, 2.7]
MAX_LOTS = [43.0, 86.0, 172.0]
FLOOR_SAFETY = 1.25


def _flags() -> list:
    # Phase 0 recipe (static-mode parity-verified), $10M working deposit
    return ["--static-mode", "--conversion-mode", "static", "--interleaved",
            "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def _bridge(name: str) -> dict:
    cfg = config_dict_from_set(os.path.join(SET_DIR, name + ".set"), SYMBOL)
    cfg["candles_for_open_first_order"] = 0  # Phase 0 recipe
    return cfg


def combos() -> dict:
    base = _bridge(BASE_SET)
    jobs = {}
    for gs in GRID_STEPS:
        for tp in TPS:
            for ml in MULTS:
                for cap in MAX_LOTS:
                    cfg = dict(base)
                    cfg["grid_step_base_pips_buy"] = gs
                    cfg["take_proffit_base_pips_buy"] = tp
                    cfg["multi_lots_factor_base_buy"] = ml
                    cfg["max_lot_base_buy"] = cap
                    jobs[f"gs{gs}_tp{tp}_ml{ml:g}_cap{cap:g}"] = cfg
    for s in REF_SETS:
        jobs[f"ref_{s}"] = _bridge(s)
    return jobs


def _mean_price() -> float:
    """Window mean bid (once, cached) for capacity_% in the report."""
    cache = os.path.join(CATALOG, "_mean_price.json")
    if os.path.exists(cache):
        return json.load(open(cache))["mean"]
    from datetime import datetime
    from python_bridge import tick_cache
    import numpy as np
    full = tick_cache.load_or_fetch_mmap(SYMBOL, datetime(2022, 6, 1),
                                         datetime(2026, 7, 28), require_cache=True)
    t = full["time"].values
    lo = int(np.searchsorted(t, np.datetime64(DATE_FROM)))
    hi = int(np.searchsorted(t, np.datetime64(DATE_TO)))
    mean = float(full["bid"].values[lo:hi:997].mean())
    os.makedirs(CATALOG, exist_ok=True)
    json.dump({"mean": mean}, open(cache, "w"))
    return mean


def run() -> None:
    jobs = combos()
    print(f"[phase1a] {len(jobs)} jobs -> {CATALOG}", flush=True)
    # gold worker sizing measured 2026-08-01 (see xau_study.py): ~8G private
    dispatch_configs("xau_phase1a", jobs, SYMBOL, DATE_FROM, DATE_TO, _flags(),
                     CATALOG, mem_per_worker_mb=8000.0, local_per_worker_gb=8.5,
                     job_timeout=7200)


def report(top: int) -> None:
    price = _mean_price()
    pip = 0.01  # XAUUSD pip (tick_cache.load_pip_size, constant here)
    rows = []
    for path in glob.glob(os.path.join(CATALOG, "*.json")):
        if os.path.basename(path).startswith("_"):
            continue
        try:
            card = json.load(open(path, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - one torn card must not kill the report
            print(f"[report] UNREADABLE card {os.path.basename(path)}: {e}", flush=True)
            continue
        m = card.get("payload", {}).get("metrics")
        if not m:
            continue
        key = card["key"]
        banked_mo = float(m.get("withdrawn_profit", 0.0)) / MONTHS
        dd = max(float(m.get("equity_max_drawdown", 0.0)),
                 float(m.get("initial_equity_drawdown_max", 0.0)))
        floor = dd * FLOOR_SAFETY
        eff = banked_mo / floor * 100.0 if floor > 0 else float("nan")
        so = card["payload"].get("stopped_out_at") or m.get("stopped_out_at")
        if key.startswith("ref_"):
            cap_pct = float("nan")
        else:
            gs = int(key.split("_")[0][2:])
            cap_pct = gs * 36 * pip / price * 100.0
        rows.append((eff, key, banked_mo, dd, floor, cap_pct,
                     float(m.get("net_profit_liquidation", 0.0)), so))
    rows.sort(key=lambda r: (r[0] != r[0], -(r[0] if r[0] == r[0] else 0)))
    print(f"XAU PHASE 1A — {len(rows)} cards  (window {DATE_FROM}..{DATE_TO}, "
          f"{MONTHS} mo, dep ${DEPOSIT:,}, mean price {price:.0f})")
    print(f"{'key':28} {'eff%/mo':>8} {'banked/mo':>10} {'worst_dd':>10} "
          f"{'floor_est':>11} {'cap%':>5} {'net_liq':>11} {'SO':>3}")
    for eff, key, bm, dd, fl, cp, nl, so in rows[:top]:
        print(f"{key:28} {eff:8.2f} {bm:10.0f} {dd:10.0f} {fl:11.0f} "
              f"{cp:5.2f} {nl:11.0f} {'SO' if so else '-':>3}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--top", type=int, default=40)
    args = ap.parse_args()
    if args.report:
        report(args.top)
    else:
        run()


if __name__ == "__main__":
    main()
