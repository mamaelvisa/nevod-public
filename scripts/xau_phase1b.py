# -*- coding: utf-8 -*-
"""XAU Phase 1B — full-distance validation of the Stage-A geometry
champions (night shift 2026-08-02/03).

Stage A screened 189 geometries on the high-price epoch (2024-07..)
at $10M kopilka and ranked by banked/floor_est. This stage re-runs the
TOP-N on the FULL Phase-0 window (2022-06..2026-07) with the same lean
recipe: full-distance floor_est + banked, directly comparable to the
Phase-0 hand-set cards. Survival-at-estimated-floor (real deposit) is
Stage B2 for the shortlist after this.

  python -X utf8 scripts/xau_phase1b.py            # dispatch top-N
  python -X utf8 scripts/xau_phase1b.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.xau_phase1 import (  # noqa: E402
    BASE_SET, DEPOSIT, FLOOR_SAFETY, SET_DIR, _bridge, _flags,
)
from python_bridge.study import dispatch_configs  # noqa: E402

SYMBOL = "XAUUSD"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
MONTHS = 50.0
TOP_N = 24
CATALOG_A = os.path.join(ROOT, "run_catalog", "XAU_PHASE1A")
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_PHASE1B")


def top_keys() -> list:
    rows = []
    for path in glob.glob(os.path.join(CATALOG_A, "*.json")):
        if os.path.basename(path).startswith(("_", "ref_")):
            continue
        try:
            card = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        m = card.get("payload", {}).get("metrics")
        key = card["key"]
        if not m or key.startswith("ref_"):
            continue
        banked_mo = float(m.get("withdrawn_profit", 0.0)) / 24.9
        dd = max(float(m.get("equity_max_drawdown", 0.0)),
                 float(m.get("initial_equity_drawdown_max", 0.0)))
        if dd <= 0:
            continue
        rows.append((banked_mo / (dd * FLOOR_SAFETY), key))
    rows.sort(reverse=True)
    return [k for _, k in rows[:TOP_N]]


def cfg_for_key(key: str) -> dict:
    # key format: gs<step>_tp<tp>_ml<mult>_cap<maxlot>
    gs, tp, ml, cap = key.split("_")
    cfg = _bridge(BASE_SET)
    cfg["grid_step_base_pips_buy"] = int(gs[2:])
    cfg["take_proffit_base_pips_buy"] = int(tp[2:])
    cfg["multi_lots_factor_base_buy"] = float(ml[2:])
    cfg["max_lot_base_buy"] = float(cap[3:])
    return cfg


def run() -> None:
    keys = top_keys()
    print(f"[phase1b] top-{len(keys)} from Stage A", flush=True)
    jobs = {k: cfg_for_key(k) for k in keys}
    # local slots enabled 2026-08-06 (live bot stopped; dispatch.py's
    # LIVE-SAFETY GATE remains the belt) - see t11_cap_on_fx for the note
    dispatch_configs("xau_phase1b", jobs, SYMBOL, DATE_FROM, DATE_TO, _flags(),
                     CATALOG, mem_per_worker_mb=8000.0,
                     local_per_worker_gb=8.0, local_cap=4,
                     job_timeout=10800)


def report(top: int = 30) -> None:
    rows = []
    for path in glob.glob(os.path.join(CATALOG, "*.json")):
        try:
            card = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        m = card.get("payload", {}).get("metrics")
        if not m:
            continue
        banked_mo = float(m.get("withdrawn_profit", 0.0)) / MONTHS
        dd = max(float(m.get("equity_max_drawdown", 0.0)),
                 float(m.get("initial_equity_drawdown_max", 0.0)))
        floor = dd * FLOOR_SAFETY
        eff = banked_mo / floor * 100.0 if floor > 0 else float("nan")
        so = card["payload"].get("stopped_out_at") or m.get("stopped_out_at")
        rows.append((eff, card["key"], banked_mo, dd, floor,
                     float(m.get("net_profit_liquidation", 0.0)),
                     "SO" if so else "-"))
    rows.sort(key=lambda r: (r[0] != r[0], -(r[0] if r[0] == r[0] else 0)))
    print(f"XAU PHASE 1B — {len(rows)} cards (FULL window {DATE_FROM}..{DATE_TO}, "
          f"dep ${DEPOSIT:,})")
    print(f"{'key':28} {'eff%/mo':>8} {'banked/mo':>10} {'worst_dd':>11} "
          f"{'floor_est':>11} {'net_liq':>11} {'SO':>3}")
    for eff, key, bm, dd, fl, nl, so in rows[:top]:
        print(f"{key:28} {eff:8.2f} {bm:10.0f} {dd:11.0f} {fl:11.0f} {nl:11.0f} {so:>3}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
