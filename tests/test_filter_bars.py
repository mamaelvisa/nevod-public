"""The first-order candle filter's bar SOURCE (core #108, 2026-07-22).

The EA reads CopyOpen/CopyClose on MT5's own bar series. Our tick copy is not
bit-identical to the stream the Tester replays (copy_ticks_range hands out
decimal-clean doubles; the Tester's values are one ulp off on ~2.7% of
ticks), so bars rebuilt from it are bars the EA never saw - and because the
EA compares INTEGER points, one ulp becomes a whole point at an exact
boundary. AUDNZD_s4's entire year turned on exactly one such flip.
"""
import struct
import warnings

import numpy as np
import pandas as pd
import pytest

from python_bridge import addon_grids
from python_bridge.addon_grids import (candle_bars_from_m1, candle_bars_from_ticks,
                                       resolve_filter_bars)


def _bits(x: float) -> str:
    return struct.pack(">d", float(x)).hex()


# the real numbers from the divergence: MT5's own close(17:17) for AUDNZD on
# 2024-07-01 is one ulp BELOW the clean double of 1.09502, and that is what
# makes |1.09542 - close| read 40 points instead of 39.
_MT5_CLOSE = float("1.0950199999999999")
_CLEAN_CLOSE = 1.09502


def _m1(times, opens, highs, lows, closes) -> pd.DataFrame:
    return pd.DataFrame({"time": np.array(times, dtype="datetime64[ns]"),
                         "open": opens, "high": highs, "low": lows, "close": closes})


def test_derived_bars_carry_the_source_bits_untouched():
    # deriving a higher timeframe is SELECTION (first open, last close, max
    # high, min low) - it must never re-derive a price arithmetically, or the
    # ulp this whole change exists to preserve would be lost again
    m1 = _m1([f"2024-07-01T17:1{i}" for i in (5, 6, 7)],
             [1.09542, 1.09528, 1.09516],
             [1.09542, 1.09530, 1.09516],
             [1.09525, 1.09514, 1.09501],
             [1.09528, 1.09517, _MT5_CLOSE])
    m5 = candle_bars_from_m1(m1, tf_minutes=5)
    assert len(m5) == 1
    assert _bits(m5["open"].iloc[0]) == _bits(1.09542)
    assert _bits(m5["close"].iloc[0]) == _bits(_MT5_CLOSE)
    assert _bits(m5["close"].iloc[0]) != _bits(_CLEAN_CLOSE)  # the ulp survives
    assert m5["high"].iloc[0] == 1.09542
    assert m5["low"].iloc[0] == 1.09501
    assert m5["time"].iloc[0] == np.datetime64("2024-07-01T17:15")


def test_derived_size_matches_the_ea_where_the_tick_rebuild_does_not():
    # the decision itself: (int)(|open - close| / point) is 40 on MT5's bars
    # (the EA opened) and 39 on the clean values a tick rebuild produces
    ea = int(abs(1.09542 - _MT5_CLOSE) / 1e-5)
    ours = int(abs(1.09542 - _CLEAN_CLOSE) / 1e-5)
    assert (ea, ours) == (40, 39)


def test_epoch_seconds_and_datetime64_are_both_accepted():
    # mt5_feed leaves rates' "time" as raw epoch seconds; the cache may hand
    # back either representation
    secs = pd.DataFrame({"time": [1719854100, 1719854160], "open": [1.1, 1.2],
                         "high": [1.3, 1.4], "low": [1.0, 1.1], "close": [1.2, 1.3]})
    dt = _m1(["2024-07-01T17:15", "2024-07-01T17:16"], [1.1, 1.2], [1.3, 1.4],
             [1.0, 1.1], [1.2, 1.3])
    a, b = candle_bars_from_m1(secs, 1), candle_bars_from_m1(dt, 1)
    pd.testing.assert_frame_equal(a, b)


def _tape():
    t = pd.date_range("2024-07-01T17:15", periods=6, freq="30s")
    return pd.DataFrame({"time": t, "bid": [1.1, 1.2, 1.15, 1.05, 1.3, 1.25],
                         "ask": [1.1] * 6})


def test_resolve_prefers_the_rate_series(monkeypatch):
    called = {}

    def fake_rates(symbol, tf, date_from, date_to, **kw):
        called["args"] = (symbol, tf)
        return _m1(["2024-07-01T17:15", "2024-07-01T17:16"], [9.1, 9.2], [9.3, 9.4],
                   [9.0, 9.1], [9.2, 9.3])

    monkeypatch.setattr(addon_grids.tick_cache, "load_or_fetch_rates", fake_rates)
    bars = resolve_filter_bars("AUDNZD", 1, None, None, ticks=_tape())
    assert called["args"] == ("AUDNZD", "M1")      # always M1, derived upward
    assert list(bars["open"]) == [9.1, 9.2]        # rates, not the tape's bids


def test_resolve_falls_back_to_ticks_LOUDLY_when_rates_are_missing(monkeypatch):
    def boom(*a, **kw):
        raise FileNotFoundError("no rates cached")

    monkeypatch.setattr(addon_grids.tick_cache, "load_or_fetch_rates", boom)
    tape = _tape()
    with pytest.warns(RuntimeWarning, match="TICK-REBUILT"):
        bars = resolve_filter_bars("AUDNZD", 1, None, None, ticks=tape)
    pd.testing.assert_frame_equal(bars, candle_bars_from_ticks(tape, tf_minutes=1))


def test_resolve_reraises_when_there_is_no_tape_to_fall_back_to(monkeypatch):
    # a caller that passed no ticks has no second source - failing is right,
    # running the filter on nothing is what the engine already refuses to do
    def boom(*a, **kw):
        raise FileNotFoundError("no rates cached")

    monkeypatch.setattr(addon_grids.tick_cache, "load_or_fetch_rates", boom)
    with pytest.raises(FileNotFoundError):
        resolve_filter_bars("AUDNZD", 1, "2024-07-01", "2024-07-02", ticks=None)


def test_resolve_does_NOT_normalize_the_bar_bid(monkeypatch):
    """Regression guard for core #108 UPDATE 33: resolve_filter_bars must return
    the tester's EXACT bar bid, NOT NormalizeDouble'd to the symbol's digits. A
    bar close is the last tick's raw bid, stored bit-for-bit; AUDNZD's real
    2024-07-01 17:17 close is 1.0950199999999999, and np.round(x,5) pushes it one
    ulp UP to a different double, flipping the merged-candle size 40->39 points
    and cascading an op_stop grid (711 -> 1582). The bits must survive."""
    real = float("1.0950199999999999")     # the tester's own stored close
    assert _bits(real) != _bits(round(real, 5))  # np.round really changes it
    t = pd.date_range("2024-07-01T17:17:00", periods=3, freq="20s")
    tape = pd.DataFrame({"time": t, "bid": [1.09510, 1.09505, real], "ask": [1.0951] * 3})

    def no_rates(*a, **k):
        raise FileNotFoundError("force the tick-rebuild path")

    monkeypatch.setattr(addon_grids.tick_cache, "load_or_fetch_rates", no_rates)
    with pytest.warns(RuntimeWarning):
        bars = addon_grids.resolve_filter_bars("AUDNZD", 1, None, None, ticks=tape)
    # the raw bid must pass through untouched - one ulp matters at a point boundary
    assert _bits(bars["close"].iloc[0]) == _bits(real)
