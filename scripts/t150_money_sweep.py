#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-150: money-denominated basket take on the T-102 population.

WHY. The operator's question (24.08): "we would be happy to make 1 dollar
on a heavy basket". The engine lever landed as T-151
(close_basket_at_floating_money: close a basket once its floating NET of
full round-trip costs reaches X account-currency units; 0 = off). A money
target scales with LOTS by itself: 2 dollars is 10-20 pips at knee 1 (the
take closes first - the lever sleeps in the shallows) and a fraction of a
pip at depth - it expresses what the pip take-floor of 1-3 pips cannot
(T-147 arithmetic).

PATH AND REUSE - same as T-131/T-132/T-133: interleaved into the
T101_GUARD_* runs.json rows, base_il/k13/noloss/corr rows reused, only the
cbm arms are paid for (3 x 170 = 510 runs). The prediction was written
into docs/tasks.yaml (T-150) BEFORE the first run.

    python -X utf8 scripts/t150_money_sweep.py --plan
    python -X utf8 scripts/t150_money_sweep.py --mini      # judged first
    python -X utf8 scripts/t150_money_sweep.py --remote
    python -X utf8 scripts/t150_money_sweep.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

#: account-currency thresholds. 2 = "a coin from a heavy basket" (sub-pip
#: at depth, sleeps at knee 1-2); 10 = mid; 30 = roughly one full take of
#: the shallow basket - the lever's action should fade toward the base.
THRESHOLDS = [2, 10, 30]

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


def money_arms() -> list:
    return [f"cbm{t}=close_basket_at_floating_money_base_buy:{t},"
            f"close_basket_at_floating_money_base_sell:{t},{VC0}"
            for t in THRESHOLDS]


def out_dir(run_id: str) -> str:
    # shared with T-101/T-131/T-132/T-133 on purpose: same engine, same
    # path, same quarters -> the family's other rows are reused, not repaid
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--workers", default="2")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        arms = money_arms()
        assert len(arms) == len(THRESHOLDS)
        for t, arm in zip(THRESHOLDS, arms):
            name, spec = arm.split("=", 1)
            assert name == f"cbm{t}"
            assert f"close_basket_at_floating_money_base_buy:{t}" in spec
            assert f"close_basket_at_floating_money_base_sell:{t}" in spec
            assert VC0 in spec, "combat filter must ride every arm"
        assert out_dir("7c0a3368").endswith("T101_GUARD_MINI")
        assert out_dir("dbd3f158").endswith("T101_GUARD_dbd3f158")
        print("самопроверка t150_money_sweep: OK (плечи собираются, "
              "фильтр 0 в каждом, каталоги семейные)")
        return 0
    if a.plan:
        print(f"плеч {len(THRESHOLDS)} (порог $ {THRESHOLDS}) x 170 "
              f"кварталов = {len(THRESHOLDS) * 170} прогонов; "
              f"base/k13/nl8/corr переиспользуются из T101_GUARD_*")
        return 0
    remote_flag = ["--remote"] if a.remote else []
    cfgs = CONFIGS[:1] if a.mini else CONFIGS
    arms = money_arms()[:1] if a.mini else money_arms()
    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(cfgs, 1):
        cens = os.path.join(ROOT, "run_catalog",
                            f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        if not os.path.exists(cens):
            print(f"[{i}] {sym} {rid}: ПЕРЕПИСИ НЕТ, пропускаю", flush=True)
            continue
        print(f"\n[{i}/{len(cfgs)}] {sym} {rid}: прошло "
              f"{(time.time() - t0) / 3600:.1f} ч", flush=True)
        subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                             "--deposit", DEPOSIT, "--workers", a.workers,
                             "--interleaved",
                             "--arms", *arms,
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
