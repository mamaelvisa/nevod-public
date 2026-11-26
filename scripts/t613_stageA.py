# -*- coding: utf-8 -*-
"""T-613 STAGE A (the operator's conditional tier): per leg-era on the ADAPTIVE route (the
lever is nevod-only - the static route refuses it by design), the frame: the adaptive control,
the unconditional tier (tier6 -25%), the gated tier at 24h and 120h. The T-687 machinery.

    python -X utf8 scripts/t613_stageA.py --mini     # GBP... one leg, the judged mini
    python -X utf8 scripts/t613_stageA.py --full     # 7 legs x 2 eras x 4 arms, detached
    python -X utf8 scripts/t613_stageA.py --self-test
"""
# table:ok - a paired pilot table (control vs arms), no selection
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_falling_tier as T7     # noqa: E402
import t485_reserve as RS          # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")


def arms_of(sym: str) -> dict:
    """(arm, patch) pairs; the control runs with BOTH empty (run_history's own rule:
    a patch and an arm are given together or not at all)."""
    take = T7.champion_take(sym)
    tier = T7.tier_patch(take, 6, -0.25)
    g24 = dict(tier, take_proffit_level_age_hours_base_buy=24.0,
               take_proffit_level_age_hours_base_sell=24.0,
               take_proffit_level_age_tier_base_buy=1,
               take_proffit_level_age_tier_base_sell=1)
    g120 = dict(tier, take_proffit_level_age_hours_base_buy=120.0,
                take_proffit_level_age_hours_base_sell=120.0,
                take_proffit_level_age_tier_base_buy=1,
                take_proffit_level_age_tier_base_sell=1)
    return {"ctrl": ("", None), "tier": ("tier", tier), "g24": ("g24", g24),
            "g120": ("g120", g120)}


def run_cell(sym: str, era: str, arm: str, patch) -> dict:
    d0, d1 = T7.ERAS[era]
    # resume: an existing document is EVIDENCE (the run died silently overnight - the rerun
    # would waste ~8 cells)
    path = RS.hist_path(sym, d0, d1, arm)
    if os.path.exists(path):
        print(f"[stageA] {sym} {era} {arm or 'ctrl'}: УЖЕ ЕСТЬ", flush=True)
        return T7.doc_summary(path)
    out = RS.run_history(sym, d0, d1, config_patch=patch, arm=arm, static=False)
    return T7.doc_summary(out)


def mini() -> int:
    sym, era = "GBPCAD", "mid"
    print(f"[stageA-mini] {sym} {era}, адаптивный маршрут")
    for name, (arm, patch) in arms_of(sym).items():
        s = run_cell(sym, era, arm, patch)
        print(f"[stageA-mini] {name}: {s}", flush=True)
    return 0


def full() -> int:
    for sym in LEGS:
        for era in T7.ERAS:
            T7._drop_sidecars(sym, era)          # the sweep: the frame leaks ~1-3 GB per window
            for name, (arm, patch) in arms_of(sym).items():
                s = run_cell(sym, era, arm, patch)
                print(f"[stageA] {sym} {era} {name}: {s}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[stageA] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of("GBPCAD")
    assert a["ctrl"] == ("", None)
    assert a["g24"][1]["take_proffit_level_age_hours_base_buy"] == 24.0
    assert a["g24"][1]["take_proffit_level_age_tier_base_buy"] == 1
    assert a["g24"][1]["take_proffit_level1_base_buy"] == 6          # the tier itself stays
    print("самопроверка t613_stageA: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 stage A: the conditional tier")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.mini:
        return mini()
    if args.full:
        return full()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
