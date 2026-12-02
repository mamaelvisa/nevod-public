# -*- coding: utf-8 -*-
"""T-613 LOT-SLOPE DOSE: the deeper slopes (-0.04/-0.06) + the cap interaction, per
note_1128lotdose (Dose1/Dose2 predicted). Static twins.

    python -X utf8 scripts/t613_lotdose_pilot.py --full
    python -X utf8 scripts/t613_lotdose_pilot.py --self-test
"""
# table:ok - a paired pilot table (the control vs the arms), no selection
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_falling_tier as T7      # noqa: E402
import t613_s3_campaign as S3       # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def slope_patch(sym: str, corr: float) -> dict:
    twin = S3.twin_config(sym)
    out = {}
    for side in ("buy", "sell"):
        ms = int(twin.get(f"mult_start_base_{side}", 4))
        out[f"multi_lots_level2_start_base_{side}"] = ms + 2
        out[f"multi_lots_level2_corr_base_{side}"] = corr
    return out


def caplift_patch(sym: str, corr: float, add: int = 4) -> dict:
    twin = S3.twin_config(sym)
    out = {}
    for side in ("buy", "sell"):
        ms = int(twin.get(f"mult_start_base_{side}", 4))
        stop = int(twin.get(f"mult_stop_base_{side}", 0))
        moo = int(twin.get(f"max_open_orders_base_{side}", 15))
        out[f"multi_lots_level2_start_base_{side}"] = ms + 2
        out[f"multi_lots_level2_corr_base_{side}"] = corr
        # the lift stops at the ladder's own limit: where the cap already sits there, the
        # lift is a no-op on that side (named - the cap hides the multiplier there)
        out[f"mult_stop_base_{side}"] = min(stop + add, moo) if stop else 0
    return out


def arms_of(sym: str) -> dict:
    take = T7.champion_take(sym)
    tier = T7.tier_patch(take, 6, -0.25)
    f04 = slope_patch(sym, -0.04)
    f06 = slope_patch(sym, -0.06)
    cl = caplift_patch(sym, -0.04)
    return {"lotf04": ("lotf04", f04), "lotf06": ("lotf06", f06),
            "both04": ("both04", dict(f04, **tier)),
            "both06": ("both06", dict(f06, **tier)),
            "caplift": ("capl", cl),
            "capliftboth": ("caplb", dict(cl, **tier))}


def full() -> int:
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            T7._drop_sidecars(sym, era)
            for name, (arm, patch) in arms_of(sym).items():
                done = T7._done(sym, era, arm)
                if done:
                    print(f"[lotdose] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = T7.run_history(sym, era, arm, patch)
                print(f"[lotdose] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[lotdose] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of("GBPCAD")
    assert a["lotf04"][1]["multi_lots_level2_corr_base_buy"] == -0.04
    assert a["lotf06"][1]["multi_lots_level2_corr_base_buy"] == -0.06
    assert a["caplift"][1]["mult_stop_base_buy"] > 0
    assert a["capliftboth"][1]["take_proffit_level1_base_buy"] == 6
    print("самопроверка t613_lotdose_pilot: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 lot-slope dose pilot")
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
