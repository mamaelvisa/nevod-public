# -*- coding: utf-8 -*-
"""T-693 S3 WHOLE-PATH TRIAL: the skill (the account-drawdown lot-slope switch) on the WHOLE
path 2010 -> 2022 against the fixed champion and the RANDOM twin (the same switch at a random
threshold - the luck lock), the interleaved route. Per note_1129s3design + note_1127wholepath.

    python -X utf8 scripts/t693_s3_wholepath.py --full
    python -X utf8 scripts/t693_s3_wholepath.py --self-test
"""
# table:ok - the whole-path trial (the three locks), not a selection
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

LEG = "GBPCAD"
# The union 2010-2022 is covered by a LONG UNSIGNED window (the corpus refuses it on
# purpose - the 12-year merge is a decision, not a chore) - the whole path per the corpus's
# own machinery = BOTH ERAS together (the seam is the era boundary; the verdict combines
# them). The per-era windows are the signed units.
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
# The FIRST trial's convention (20 percent of the 10M deposit) never fired (FINDINGS
# T-693.1: the GBPCAD worst dd = 0.94 percent of the deposit) - the RESCALED convention,
# fixed BEFORE the re-run: the threshold in the leg's own worst-drawdown scale (0.5 percent
# fires during the mid-era's deep baskets; the twin at 0.9 percent).
SKILL = {"account_dd_lot_stress_percent": 0.5, "account_dd_lot_stress_factor": 2.0}
RANDOM_TWIN = {"account_dd_lot_stress_percent": 0.9, "account_dd_lot_stress_factor": 2.0}


def arms_of() -> dict:
    # the fixed champion = the interleaved control per era (the distinct arm name). The ctrl
    # carries an INERT patch (the run_history arm-patch guard - the bite lesson).
    twin = S3.twin_config(LEG)
    inert = {"grid_step_base_pips_buy": twin["grid_step_base_pips_buy"]}
    return {"ctrl": ("icw", inert), "skill": ("s3w2", SKILL), "rtwin": ("s3r2", RANDOM_TWIN)}


def full() -> int:
    for era, (d0, d1) in ERAS.items():
        for name, (arm, patch) in arms_of().items():
            p = RS.hist_path(LEG, d0, d1, arm)
            if os.path.exists(p):
                print(f"[s3w] {era} {name}: УЖЕ ЕСТЬ", flush=True)
                continue
            out = RS.run_history(LEG, d0, d1, config_patch=patch, arm=arm,
                                 static=False, interleaved=True)
            print(f"[s3w] {era} {name}: {T7.doc_summary(out)}", flush=True)
    return 0


def take_arms_of() -> dict:
    """The take-side trial (note_1130s3take): the tier-alone reference (the stress must add
    ON TOP of it), the skill (the tier + the take stress), the random twin. THE CONVENTION
    SCALE (30.11): the first trial's 0.5 percent sat ABOVE the tier's own worst dd (the tier
    cut the floor so the dd peaked at 0.32 percent - the stress never fired, the three arms
    bit-identical) - the rescaled convention 0.2 (the skill) / 0.3 (the twin), fixed BEFORE
    the re-run."""
    take = T7.champion_take(LEG)
    tier = T7.tier_patch(take, 6, -0.25)
    skill = dict(tier, account_dd_take_stress_percent=0.2,
                 account_dd_take_stress_factor=2.0)
    twin = dict(tier, account_dd_take_stress_percent=0.3,
                account_dd_take_stress_factor=2.0)
    return {"tier": ("t6w", tier), "skill": ("t3w2", skill), "rtwin": ("t3r2", twin)}


def full_take() -> int:
    for era, (d0, d1) in ERAS.items():
        for name, (arm, patch) in take_arms_of().items():
            p = RS.hist_path(LEG, d0, d1, arm)
            if os.path.exists(p):
                print(f"[s3t] {era} {name}: УЖЕ ЕСТЬ", flush=True)
                continue
            out = RS.run_history(LEG, d0, d1, config_patch=patch, arm=arm,
                                 static=False, interleaved=True)
            print(f"[s3t] {era} {name}: {T7.doc_summary(out)}", flush=True)
    return 0


def self_test() -> int:
    a = arms_of()
    assert a["ctrl"][0] == "icw" and a["ctrl"][1] is not None     # the inert patch, named
    assert a["skill"][1]["account_dd_lot_stress_percent"] == 0.5
    assert a["rtwin"][1]["account_dd_lot_stress_percent"] == 0.9
    t = take_arms_of()
    assert t["skill"][1]["account_dd_take_stress_percent"] == 0.2
    assert t["skill"][1]["take_proffit_level1_base_buy"] == 6      # the tier rides along
    assert t["rtwin"][1]["account_dd_take_stress_percent"] == 0.3
    print("самопроверка t693_s3_wholepath: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-693 S3 whole-path trial")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--take", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.full:
        return full()
    if args.take:
        return full_take()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
