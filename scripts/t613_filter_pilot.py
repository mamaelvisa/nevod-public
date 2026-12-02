# -*- coding: utf-8 -*-
"""T-613 CANDLE-FILTER PILOT: the entry pause vs the control, the WRONG-RULE twin (the same
pause volume, the inverted conditions - the cheap luck guard; the random-skips twin proper
needs an engine seam, named in the note), the vol15 neighbor, the both-arm. Static route.

    python -X utf8 scripts/t613_filter_pilot.py --full
    python -X utf8 scripts/t613_filter_pilot.py --self-test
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

LEGS = ("GBPCAD", "EURUSD")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def filter_patch(n: int = 3, open_close: bool = True, revers: bool = True) -> dict:
    """The entry pause: N candles with the conditions before the first order (global fields)."""
    return {"candles_for_open_first_order": n,
            "candles_for_open_first_order_open_close": open_close,
            "candles_for_open_first_order_min_pips": 4,
            "candles_for_open_first_order_max_pips": 20,
            "revers_signal_to_open_first_order": revers}


def arms_of() -> dict:
    # the fv arm was removed 27.11 on the engine hang; the mechanics pin is IN (the tail-slice
    # fix, the digger's proof: 4985 = 4985 cycles, the parity check 160 pairs) - the arm is
    # restored for the REPLAY, which the full() runs only with --fv
    return {"ctrl": ("", None),
            "f": ("f", filter_patch()),
            "fw": ("fw", filter_patch(open_close=False, revers=False)),   # the wrong-rule twin
            "v15": ("v15", {"vol_candle_max_size": 15}),
            "fv": ("fv", dict(filter_patch(), vol_candle_max_size=15))}


def full(fv_only: bool = False) -> int:
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            T7._drop_sidecars(sym, era)
            arms = arms_of()
            if fv_only:
                arms = {"fv": arms["fv"]}
            for name, (arm, patch) in arms.items():
                done = T7._done(sym, era, arm)
                if done:
                    print(f"[filter] {sym} {era} {name}: УЖЕ ЕСТЬ", flush=True)
                    continue
                out = T7.run_history(sym, era, arm, patch)
                print(f"[filter] {sym} {era} {name}: {T7.doc_summary(out)}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[filter] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    a = arms_of()
    assert a["ctrl"] == ("", None)
    assert a["f"][1]["candles_for_open_first_order"] == 3
    assert a["fw"][1]["revers_signal_to_open_first_order"] is False
    assert a["v15"][1]["vol_candle_max_size"] == 15
    assert a["fv"][1]["candles_for_open_first_order"] == 3
    print("самопроверка t613_filter_pilot: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 candle filter pilot")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--fv", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.full or args.fv:
        return full(fv_only=args.fv)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
