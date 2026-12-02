# -*- coding: utf-8 -*-
"""T-613 SURFACE RUN: the gated arms (g24/g120) on ONE s3 candidate per target leg (EURCAD,
NZDCHF - where the zero-engine estimate concentrated), adaptive route. The candidate = the
first farm doc's config_patch over the twin; the arms = the candidate itself (ctrl), the tier
on the candidate, and the gate on the tier.

    python -X utf8 scripts/t613_surface_run.py --full
    python -X utf8 scripts/t613_surface_run.py --self-test
"""
# table:ok - a paired pilot table (the candidate vs its gated arms), no selection
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_falling_tier as T7          # noqa: E402
import t485_reserve as RS               # noqa: E402
import t613_s3_campaign as S3           # noqa: E402

TARGETS = ("EURCAD", "NZDCHF")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
POOL = os.path.join(ROOT, "logs", "t614_farm_pool", "s3")


def candidate_patch(sym: str, era: str) -> dict | None:
    d0, d1 = ERAS[era]
    for f in sorted(os.listdir(POOL)):
        if not f.endswith(".farm.json.gz") or not f.startswith(sym + "_"):
            continue
        p = os.path.join(POOL, f)
        d = json.load(gzip.open(p, "rt", encoding="utf-8"))
        w = d.get("window") or ()
        if tuple(w[:2]) == (d0, d1) and d.get("config_patch"):
            return dict(d["config_patch"])
    return None


def arms_of(sym: str, era: str) -> dict:
    base = dict(S3.twin_config(sym))
    cp = candidate_patch(sym, era) or {}
    cand = dict(base, **cp)
    take = T7.champion_take(sym)
    tier = dict(T7.tier_patch(take, 6, -0.25))
    g24 = dict(tier, take_proffit_level_age_hours_base_buy=24.0,
               take_proffit_level_age_hours_base_sell=24.0,
               take_proffit_level_age_tier_base_buy=1,
               take_proffit_level_age_tier_base_sell=1)
    g120 = dict(tier, take_proffit_level_age_hours_base_buy=120.0,
                take_proffit_level_age_hours_base_sell=120.0,
                take_proffit_level_age_tier_base_buy=1,
                take_proffit_level_age_tier_base_sell=1)
    # ctrl = the CANDIDATE ITSELF (the S2 baseline - the ungated candidate), named
    return {"ctrl": ("sctrl", cand), "tier": ("stier", dict(cand, **tier)),
            "g24": ("sg24", dict(cand, **g24)), "g120": ("sg120", dict(cand, **g120))}


def run_cell(sym: str, era: str, arm: str, patch) -> dict:
    d0, d1 = ERAS[era]
    path = RS.hist_path(sym, d0, d1, arm)
    if os.path.exists(path):
        print(f"[surface] {sym} {era} {arm or 'ctrl'}: УЖЕ ЕСТЬ", flush=True)
        return T7.doc_summary(path)
    out = RS.run_history(sym, d0, d1, config_patch=patch, arm=arm, static=False)
    return T7.doc_summary(out)


def full() -> int:
    for sym in TARGETS:
        for era in ERAS:
            for name, (arm, patch) in arms_of(sym, era).items():
                s = run_cell(sym, era, arm, patch)
                print(f"[surface] {sym} {era} {name}: {s}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[surface] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    for sym in TARGETS:
        for era in ERAS:
            a = arms_of(sym, era)
            assert a["g24"][1]["take_proffit_level_age_hours_base_buy"] == 24.0
            assert a["g24"][1]["take_proffit_level_age_tier_base_buy"] == 1
            cp = candidate_patch(sym, era)
            assert cp is not None, f"нет кандидата {sym} {era}"
            print(f"{sym} {era}: кандидат есть ({len(cp)} полей)")
    print("самопроверка t613_surface_run: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 surface run")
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
