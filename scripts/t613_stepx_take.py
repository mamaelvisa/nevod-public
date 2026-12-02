# -*- coding: utf-8 -*-
"""T-613 STEP x TAKE (the map's spot 1): the step grows with depth (the level3 chain,
grid_level3 + add_pips) while the take falls (the T-687 tier) - the agreed profile. Static
route (the step tier is an EA input, the static route keeps it). The T-687 machinery.

    python -X utf8 scripts/t613_stepx_take.py --mini     # GBPCAD mid: ctrl + tier + s2 + s4 + ts2 + ts4
    python -X utf8 scripts/t613_stepx_take.py --self-test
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

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")


def step_patch(add: int, n: int = 6) -> dict:
    """The step grows by `add` pips per knee from knee n+3 (the level3 chain; the OnInit
    validation demands the STRICT chain grid_level < level2 < level3, and the champions carry an
    ACTIVE grid_level=6 - so the rungs sit at n+1 (flat) and n+3 (growing), named)."""
    out = {}
    for side in ("buy", "sell"):
        out[f"grid_level2_start_base_{side}"] = n + 1
        out[f"grid_level2_add_pips_base_{side}"] = 0
        out[f"grid_level3_base_{side}"] = n + 3
        out[f"grid_level3_add_pips_base_{side}"] = add
        out[f"grid_stop_base_{side}"] = 0
    return out


def arms_of(sym: str) -> dict:
    take = T7.champion_take(sym)
    tier = T7.tier_patch(take, 6, -0.25)
    out = {"ctrl": ("", None), "tier": ("tier", tier),
           "s2": ("s2", step_patch(2)), "s4": ("s4", step_patch(4))}
    for add in (2, 4):
        sp = step_patch(add)
        sp.update(tier)
        out[f"ts{add}"] = (f"ts{add}", sp)
    return out


def mini() -> int:
    sym, era = "GBPCAD", "mid"
    print(f"[stepx-mini] {sym} {era}, статический маршрут")
    for name, (arm, patch) in arms_of(sym).items():
        out = T7.run_history(sym, era, arm, patch)
        print(f"[stepx-mini] {name}: {T7.doc_summary(out)}", flush=True)
    return 0


def full() -> int:
    for sym in LEGS:
        for era in T7.ERAS:
            T7._drop_sidecars(sym, era)
            for name, (arm, patch) in arms_of(sym).items():
                d0, d1 = T7.ERAS[era]
                done = T7._done(sym, era, arm)
                if done:
                    print(f"[stepx] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = T7.run_history(sym, era, arm, patch)
                print(f"[stepx] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[stepx] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of("GBPCAD")
    assert a["ctrl"] == ("", None)
    assert a["s2"][1]["grid_level2_start_base_buy"] == 7
    assert a["s2"][1]["grid_level3_base_buy"] == 9
    assert a["s2"][1]["grid_level3_add_pips_base_sell"] == 2
    assert a["ts4"][1]["grid_level3_add_pips_base_buy"] == 4
    assert a["ts4"][1]["take_proffit_level1_base_buy"] == 6      # the take tier rides along
    assert "grid_step_base_pips_buy" not in a["ts4"][1]          # the BASE step is untouched
    print("самопроверка t613_stepx_take: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 step x take pilot")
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
