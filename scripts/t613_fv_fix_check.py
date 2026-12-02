# -*- coding: utf-8 -*-
"""T-613 fv FIX CHECK: the tail-slice parity (the unit form of the digger's proof) - the filter
decides identically on the full prefix and on the constant-size tail, for the synthetic bars.

    python -X utf8 scripts/t613_fv_fix_check.py --self-test
"""
from __future__ import annotations

import argparse
import random
import sys

import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np
import pandas as pd

from python_bridge.engine import candle as C   # noqa: E402
from python_bridge.engine.settings import EngineSettings   # noqa: E402

PIP = 0.0001


def _settings(n: int, open_close: bool, revers: bool) -> EngineSettings:
    return EngineSettings(lots=0.01, grid_step=10, take_proffit=20,
                          candles_for_open_first_order=n,
                          candles_for_open_first_order_open_close=open_close,
                          candles_for_open_first_order_min_pips=4,
                          candles_for_open_first_order_max_pips=20,
                          revers_signal_to_open_first_order=revers,
                          multi_lots_factor=1.5, mult_stop=0)


def _bars(k: int, seed: int) -> pd.DataFrame:
    rng = random.Random(seed)
    base = 1.1000
    rows = []
    for _ in range(k):
        o = base
        c = o + rng.uniform(-1, 1) * 30 * PIP
        hi = max(o, c) + rng.uniform(0, 1) * 5 * PIP
        lo = min(o, c) - rng.uniform(0, 1) * 5 * PIP
        rows.append({"open": o, "close": c, "high": hi, "low": lo})
        base = c
    return pd.DataFrame(rows)


def self_test() -> int:
    rng = random.Random(20261127)
    checked = 0
    for n in (1, 2, 3, 5):
        for oc in (True, False):
            for rev in (True, False):
                s = _settings(n, oc, rev)
                df = _bars(40, rng.randrange(10 ** 6))
                for k in (1, n, n + 2, 15, 40):
                    for is_buy in (True, False):
                        full = C.can_open_first_order(df.iloc[:k], is_buy, s, PIP,
                                                      point_size=0.00001)
                        tail = C.can_open_first_order(df.iloc[max(0, k - n - 1):k], is_buy,
                                                      s, PIP, point_size=0.00001)
                        assert full == tail, (n, oc, rev, k, is_buy, full, tail)
                        checked += 1
    print(f"самопроверка t613_fv_fix_check: OK ({checked} пар идентичны)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 fv fix check")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
