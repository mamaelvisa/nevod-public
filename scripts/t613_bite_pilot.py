# -*- coding: utf-8 -*-
"""T-613 BITE ORDER PILOT: the EA's native account-state lever (the подкуп on the drawdown),
per note_1127bite (B1-B2 predicted). Static twins.

    python -X utf8 scripts/t613_bite_pilot.py --full
    python -X utf8 scripts/t613_bite_pilot.py --self-test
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


def bite_patch(percent: float = 10.0, interval: int = 300) -> dict:
    return {"guard_bite_by_drawdown_percent": percent,
            "guard_bite_interval_sec": interval}


def arms_of(sym: str) -> dict:
    # the account guards read the COMBINED cross-side account: the per-side driver REFUSES
    # them (T-477) - the WHOLE frame runs on the interleaved driver with DISTINCT arm names.
    # The ctrl carries an INERT patch (a field set to its own value) because the run_history
    # guard demands an arm and a patch together, and an unnamed interleaved control would
    # collide with the per-side control's file (the matching-name lesson).
    import t613_s3_campaign as S3
    twin = S3.twin_config(sym)
    inert = {"grid_step_base_pips_buy": twin["grid_step_base_pips_buy"]}
    take = T7.champion_take(sym)
    tier = T7.tier_patch(take, 6, -0.25)
    bt = bite_patch()
    return {"ctrl": ("ic", inert), "bite": ("ibt", bt),
            "bitetier": ("ibtt", dict(bt, **tier))}


def full() -> int:
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            T7._drop_sidecars(sym, era)
            for name, (arm, patch) in arms_of(sym).items():
                done = T7._done(sym, era, arm)
                if done:
                    print(f"[bite] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                import t485_reserve as RS
                out = RS.run_history(sym, d0, d1, config_patch=patch, arm=arm,
                                     static=False, interleaved=True)
                print(f"[bite] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[bite] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of("GBPCAD")
    assert a["ctrl"][0] == "ic" and a["ctrl"][1] is not None     # the inert patch, named
    assert a["bite"][1]["guard_bite_by_drawdown_percent"] == 10.0
    assert a["bite"][1]["guard_bite_interval_sec"] == 300
    assert a["bitetier"][1]["take_proffit_level1_base_buy"] == 6
    print("самопроверка t613_bite_pilot: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 bite order pilot")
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
