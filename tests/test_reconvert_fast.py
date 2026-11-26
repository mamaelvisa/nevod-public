"""Fast per-cycle contemporaneous conversion (core #108 UPDATE 27).

Locks the direction and the bid/ask pick against the live-MT5-verified rule
(use_ask = is_buy XOR inverse), and the close-time settlement. Validated on the
sweep: static gaps of 8-12% on non-USD jobs collapse to <1% (CHFJPY_s0
8.4%->0.3%), because the fast interleaved leg runs in STATIC USD units and this
re-values each closed cycle at its own close rate - MT5's own settlement.
"""
from dataclasses import dataclass

import numpy as np
import pytest
import pandas as pd

from python_bridge.engine.portfolio import reconvert_cycles_fast


@dataclass
class _Cyc:
    direction: int
    open_time: object
    close_time: object
    profit: float


def _feed(rows):
    return pd.DataFrame({"time": np.array([t for t, _, _ in rows], dtype="datetime64[ns]"),
                         "bid": [b for _, b, _ in rows], "ask": [a for _, _, a in rows]})


def test_inverse_jpy_revalues_by_static_over_close():
    # JPY leg (inverse=True, USDJPY feed). Engine ran at static USDJPY=160,
    # so usd_per_unit_static = 100000/160 = 625. A +100-static cycle that
    # closes when USDJPY=150 is worth MORE (weaker JPY): factor = 160/150.
    feed = _feed([("2025-01-01T00:00", 150.0, 150.02)])
    static_upu = 100000 / 160.0
    # SELL: use_ask = is_buy(False) XOR inverse(True) = True -> ask 150.02
    c = _Cyc(-1, "2025-01-01T00:00", "2025-01-01T00:05", 100.0)
    reconvert_cycles_fast([c], feed, inverse=True, static_usd_per_unit=static_upu)
    assert c.profit == pytest.approx(100.0 * (100000 / 150.02) / static_upu)
    assert c.profit > 100.0  # weaker JPY -> more USD


def test_noninverse_nzd_revalues_by_close_over_static():
    # NZD leg (inverse=False, NZDUSD feed). usd_per_unit = 100000*NZDUSD.
    # BUY: use_ask = is_buy(True) XOR inverse(False) = True -> ask.
    feed = _feed([("2025-01-01T00:00", 0.60, 0.6002)])
    static_upu = 100000 * 0.62
    c = _Cyc(1, "2025-01-01T00:00", "2025-01-01T00:05", 100.0)
    reconvert_cycles_fast([c], feed, inverse=False, static_usd_per_unit=static_upu)
    assert c.profit == pytest.approx(100.0 * (100000 * 0.6002) / static_upu)
    assert c.profit < 100.0  # NZD weaker than static -> less USD


def test_bid_ask_pick_is_is_buy_xor_inverse():
    feed = _feed([("2025-01-01T00:00", 150.0, 151.0)])  # wide spread to see the pick
    static_upu = 100000 / 150.5
    # inverse=True: BUY -> use_ask False -> bid 150.0 ; SELL -> ask 151.0
    buy = _Cyc(1, "2025-01-01T00:00", "2025-01-01T00:05", 100.0)
    sell = _Cyc(-1, "2025-01-01T00:00", "2025-01-01T00:05", 100.0)
    reconvert_cycles_fast([buy], feed, inverse=True, static_usd_per_unit=static_upu)
    reconvert_cycles_fast([sell], feed, inverse=True, static_usd_per_unit=static_upu)
    assert buy.profit == pytest.approx(100.0 * (100000 / 150.0) / static_upu)   # bid
    assert sell.profit == pytest.approx(100.0 * (100000 / 151.0) / static_upu)  # ask


def test_close_time_rate_not_open_time():
    # two ticks; the cycle must convert at its CLOSE tick, not its open tick
    feed = _feed([("2025-01-01T00:00", 160.0, 160.02),
                  ("2025-01-01T00:10", 150.0, 150.02)])
    static_upu = 100000 / 160.0
    c = _Cyc(-1, "2025-01-01T00:00", "2025-01-01T00:10", 100.0)  # closes at the 150 tick
    reconvert_cycles_fast([c], feed, inverse=True, static_usd_per_unit=static_upu)
    assert c.profit == pytest.approx(100.0 * (100000 / 150.02) / static_upu)


def test_empty_feed_is_a_noop_sum():
    c = _Cyc(1, "2025-01-01T00:00", "2025-01-01T00:05", 42.0)
    assert reconvert_cycles_fast([c], None, True, 625.0) == 42.0
    assert c.profit == 42.0
