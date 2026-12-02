# -*- coding: utf-8 -*-
"""T-613 DOSE x DECAY: the falling deep lot (-0.04) + the decay (frac 0.5 at 24h), with and
without the tier, per note_1129dosedecay (X1-X2 predicted). Adaptive route (the decay is a
nevod-only lever).

    python -X utf8 scripts/t613_dosedecay.py --full
    python -X utf8 scripts/t613_dosedecay.py --self-test
"""
# table:ok - a paired pilot table (the components vs the combination), no selection
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_falling_tier as T7      # noqa: E402
import t485_reserve as RS           # noqa: E402
import t613_s3_campaign as S3       # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def combo_patch(sym: str, with_tier: bool) -> dict:
    twin = S3.twin_config(sym)
    out = {}
    for side in ("buy", "sell"):
        ms = int(twin.get(f"mult_start_base_{side}", 4))
        out[f"multi_lots_level2_start_base_{side}"] = ms + 2
        out[f"multi_lots_level2_corr_base_{side}"] = -0.04
        out[f"take_profit_decay_after_hours_base_{side}"] = 24.0
        out[f"take_profit_decay_frac_base_{side}"] = 0.5
    if with_tier:
        take = T7.champion_take(sym)
        out.update(T7.tier_patch(take, 6, -0.25))
    return out


def arms_of(sym: str) -> dict:
    return {"lotd": ("lotd", combo_patch(sym, False)),
            "lotdt": ("lotdt", combo_patch(sym, True))}


def full() -> int:
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            T7._drop_sidecars(sym, era)
            for name, (arm, patch) in arms_of(sym).items():
                p = RS.hist_path(sym, d0, d1, arm)
                if os.path.exists(p):
                    print(f"[dosedecay] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = RS.run_history(sym, d0, d1, config_patch=patch, arm=arm, static=False)
                print(f"[dosedecay] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[dosedecay] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of("GBPCAD")
    assert a["lotd"][1]["multi_lots_level2_corr_base_buy"] == -0.04
    assert a["lotd"][1]["take_profit_decay_after_hours_base_sell"] == 24.0
    assert a["lotdt"][1]["take_proffit_level1_base_buy"] == 6
    print("самопроверка t613_dosedecay: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 dose x decay")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.full:
        return full()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
