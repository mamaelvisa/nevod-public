# -*- coding: utf-8 -*-
"""T-613 DEEP LOT CHAIN: the falling deep lot (the negative level2 corr - the band just
opened) + the falling take (tier6_25), per note_1127lotchain (L1-L3 predicted). Static twins.

    python -X utf8 scripts/t613_lotchain_pilot.py --full
    python -X utf8 scripts/t613_lotchain_pilot.py --self-test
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

import t687_falling_tier as T7     # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def lotfall_patch(sym: str, corr: float = -0.02) -> dict:
    """The lot shrinks by corr per knee from the knee two after the leg's own mult_start
    (the OnInit chain: mult_start < level2 start)."""
    import t613_s3_campaign as S3
    twin = S3.twin_config(sym)
    out = {}
    for side in ("buy", "sell"):
        ms = int(twin.get(f"mult_start_base_{side}", 4))
        out[f"multi_lots_level2_start_base_{side}"] = ms + 2
        out[f"multi_lots_level2_corr_base_{side}"] = corr
    return out


def arms_of(sym: str) -> dict:
    take = T7.champion_take(sym)
    tier = T7.tier_patch(take, 6, -0.25)
    lf = lotfall_patch(sym)
    return {"ctrl": ("", None), "lotfall": ("lotf", lf), "tier": ("tier", tier),
            "both": ("lotft", dict(lf, **tier))}


def full() -> int:
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            T7._drop_sidecars(sym, era)
            for name, (arm, patch) in arms_of(sym).items():
                done = T7._done(sym, era, arm)
                if done:
                    print(f"[lotch] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = T7.run_history(sym, era, arm, patch)
                print(f"[lotch] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[lotch] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of("GBPCAD")
    assert a["ctrl"] == ("", None)
    assert a["lotfall"][1]["multi_lots_level2_corr_base_buy"] == -0.02
    assert a["both"][1]["take_proffit_level1_base_buy"] == 6
    print("самопроверка t613_lotchain_pilot: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 deep lot chain pilot")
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
