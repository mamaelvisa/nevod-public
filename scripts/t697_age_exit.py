# -*- coding: utf-8 -*-
"""T-697 F-2: THE AGE-EXIT PROBE (90/180 days) on the hang-class leg - the corpus lever
T-362 close_basket_at_age_hours already exists; this driver runs the age2160/age4320 hands
vs the champion on the GBPCAD mid era, the interleaved route, the per-side hands included.

    python -X utf8 scripts/t697_age_exit.py --full
    python -X utf8 scripts/t697_age_exit.py --self-test
"""
# table:ok - the paired per-side tables with the trades follow the scorer
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t485_reserve as RS        # noqa: E402
import t687_falling_tier as T7   # noqa: E402
import t613_s3_campaign as S3    # noqa: E402

LEG = "GBPCAD"
D0, D1 = "2015-01-20", "2022-05-01"          # the mid era - the measured hang


def arms_of() -> dict:
    """(arm, patch) - the ctrl carries the inert patch (the arm-patch guard); the age
    hands arm the EXISTING lever (the per-side fields, both sides together)."""
    twin = S3.twin_config(LEG)
    inert = {"grid_step_base_pips_buy": twin["grid_step_base_pips_buy"]}
    a2160 = {"close_basket_at_age_hours_base_buy": 2160.0,
             "close_basket_at_age_hours_base_sell": 2160.0}
    a2160b = {"close_basket_at_age_hours_base_buy": 2160.0}
    a2160s = {"close_basket_at_age_hours_base_sell": 2160.0}
    a4320 = {"close_basket_at_age_hours_base_buy": 4320.0,
             "close_basket_at_age_hours_base_sell": 4320.0}
    return {"ctrl": ("a0w", inert), "age90": ("a90w", a2160), "age180": ("a180w", a4320),
            "age90b": ("a90b", a2160b), "age90s": ("a90s", a2160s)}


def full() -> int:
    for name, (arm, patch) in arms_of().items():
        p = RS.hist_path(LEG, D0, D1, arm)
        if os.path.exists(p):
            print(f"[aexit] {name}: УЖЕ ЕСТЬ", flush=True)
            continue
        out = RS.run_history(LEG, D0, D1, config_patch=patch, arm=arm,
                             static=False, interleaved=True)
        print(f"[aexit] {name}: {T7.doc_summary(out)}", flush=True)
    return 0


def self_test() -> int:
    a = arms_of()
    assert a["ctrl"][1] is not None                       # the inert patch
    assert a["age90"][1]["close_basket_at_age_hours_base_buy"] == 2160.0
    assert "close_basket_at_age_hours_base_sell" not in a["age90b"][1]  # the buy-only hand
    assert a["age180"][1]["close_basket_at_age_hours_base_buy"] == 4320.0
    print("самопроверка t697_age_exit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-697 F-2 age-exit probe")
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
