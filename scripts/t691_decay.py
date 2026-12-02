# -*- coding: utf-8 -*-
"""T-691 DECAY-vs-CONDITIONAL: the decay arms (the flat fraction on ALL knees after the age)
against the already-computed conditional (g24/g120) and the tier, per note_1127decay (D1-D2).
Adaptive route (the decay is a nevod-only lever - the static route refuses it).

    python -X utf8 scripts/t691_decay.py --full
    python -X utf8 scripts/t691_decay.py --self-test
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
import t485_reserve as RS           # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def decay_patch(hours: float, frac: float = 0.5) -> dict:
    out = {}
    for side in ("buy", "sell"):
        out[f"take_profit_decay_after_hours_base_{side}"] = hours
        out[f"take_profit_decay_frac_base_{side}"] = frac
    return out


def arms_of() -> dict:
    return {"d24": ("d24", decay_patch(24.0)),
            "d120": ("d120", decay_patch(120.0))}


def full() -> int:
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            T7._drop_sidecars(sym, era)
            for name, (arm, patch) in arms_of().items():
                p = RS.hist_path(sym, d0, d1, arm)
                if os.path.exists(p):
                    print(f"[decay] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = RS.run_history(sym, d0, d1, config_patch=patch, arm=arm, static=False)
                print(f"[decay] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[decay] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of()
    assert a["d24"][1]["take_profit_decay_after_hours_base_buy"] == 24.0
    assert a["d24"][1]["take_profit_decay_frac_base_sell"] == 0.5
    assert a["d120"][1]["take_profit_decay_after_hours_base_buy"] == 120.0
    print("самопроверка t691_decay: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-691 decay vs conditional")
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
