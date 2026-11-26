#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-135: combinations of the three exit levers, measured on one sample.

WHY. The night of 23.08 measured three levers of the "acts every day" family
on the SAME ten configs and 170 quarters, and every one of the three findings
ends with the same line: "the combination was NOT measured". They act on
DIFFERENT populations of baskets - k13 cuts at the ladder's stop, noloss8 at
depth 8, corr at every depth at once - so the effects may add, may cancel,
and none of the three single measurements predicts which.

PREDICTION, WRITTEN BEFORE THE RUN (the accept demands it):
  * k13+noloss8: hangs close to k13 alone (30/170) because k13 owns the
    ceiling event; median between the two, because noloss8 closes earlier
    what k13 would otherwise book at a loss - the two act on the SAME
    doomed basket at different moments, so this pair should be the most
    redundant of the three;
  * k13+corr-2: the least redundant pair - corr acts on every basket past
    knee 6, k13 only at the ceiling. Expect hangs near k13's and income
    per floor near corr's, i.e. the best of both; this is the pair I expect
    to win;
  * noloss8+corr-2: both live in the take ladder and both shrink the same
    target, so expect saturation - close to corr-2 alone, not better;
  * triple: no better than the best pair, and possibly worse on the median
    (three insurances, three premiums).
A pair that does not beat its own best component in ANY coordinate is
declared redundant, not "weak".

    python -X utf8 scripts/t135_combo_sweep.py --plan
    python -X utf8 scripts/t135_combo_sweep.py --mini
    python -X utf8 scripts/t135_combo_sweep.py --remote
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

K13 = ("close_basket_at_level_base_buy:13,"
       "close_basket_at_level_base_sell:13")
NOLOSS8 = ("take_proffit_level3_base_buy:8,take_proffit_level3_base_sell:8,"
           "take_proffit_level3_fix_pips_base_buy:3,"
           "take_proffit_level3_fix_pips_base_sell:3")
CORR_M2 = ("take_proffit_level1_corr_base_buy:-2,"
           "take_proffit_level1_corr_base_sell:-2")

COMBOS = {
    "k13_nl8": [K13, NOLOSS8],
    "k13_cm2": [K13, CORR_M2],
    "nl8_cm2": [NOLOSS8, CORR_M2],
    "all3": [K13, NOLOSS8, CORR_M2],
}

CONFIGS = [
    ("AUDUSD", "7c0a3368", "run_catalog/T022_PICK_VC0"),
    ("GBPUSD", "be76e259", "run_catalog/T025_FX_VC0"),
    ("AUDUSD", "9dfdd010", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "629814ed", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "13e93eed", "run_catalog/PARETO_AUDUSD_RECF_LIQ"),
    ("GBPUSD", "dbd3f158", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "2f43f7b2", "run_catalog/PARETO2_AUDUSD"),
    ("GBPUSD", "0359d09e", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "e7410651", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "0890be95", "run_catalog/PARETO_SGB_GBPUSD"),
]

BASE_ARM = f"base_il={VC0}"


def combo_arms(names=None) -> list:
    out = []
    for name, parts in COMBOS.items():
        if names and name not in names:
            continue
        out.append(f"{name}=" + ",".join(parts) + f",{VC0}")
    return out


def out_dir(run_id: str) -> str:
    # same shared files as T-101/131/132/133: base_il and the single-lever
    # arms are already there, so only the combinations are paid for
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--workers", default="2")
    ap.add_argument("--remote", action="store_true")
    a = ap.parse_args()
    remote_flag = ["--remote"] if a.remote else []

    if a.plan:
        total = 0
        for sym, rid, _cat in CONFIGS:
            cens = os.path.join(ROOT, "run_catalog",
                                f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
            rows = json.load(open(cens, encoding="utf-8"))["rows"]
            n = sum(1 for r in rows if r.get("error") is None)
            done = {}
            p = os.path.join(ROOT, out_dir(rid), "runs.json")
            if os.path.exists(p):
                for r in json.load(open(p, encoding="utf-8")):
                    done.setdefault(r.get("arm"), set()).add(
                        tuple(r.get("window") or ()))
            need = sum(n - len(done.get(k, ())) for k in COMBOS)
            total += need
            print(f"  {sym} {rid}: окон {n}, осталось {need}")
        print(f"итого прогонов ~{total}")
        return 0

    cfgs = CONFIGS[:1] if a.mini else CONFIGS
    names = ["k13_cm2"] if a.mini else None
    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(cfgs, 1):
        print(f"\n[{i}/{len(cfgs)}] {sym} {rid}: прошло "
              f"{(time.time() - t0) / 3600:.1f} ч", flush=True)
        subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                             "--deposit", DEPOSIT, "--workers", a.workers,
                             "--interleaved",
                             "--arms", BASE_ARM, *combo_arms(names),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
