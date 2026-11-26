import pandas as pd

from python_bridge.engine.candle import candle_type, can_open_first_order
from python_bridge.engine.settings import EngineSettings


def test_candle_type_basic():
    assert candle_type(1.10, 1.11) == "bull"
    assert candle_type(1.11, 1.10) == "bear"
    assert candle_type(1.10, 1.10) == "zero"


def _bars(*open_close_pairs):
    return pd.DataFrame(
        [{"open": o, "close": c, "high": max(o, c), "low": min(o, c)} for o, c in open_close_pairs]
    )


def test_disabled_filter_always_allows():
    s = EngineSettings(candles_for_open_first_order=0)
    bars = _bars((1.10, 1.09), (1.10, 1.09))  # all bearish, irrelevant since disabled
    assert can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001) == (True, 0)


# Sub-field defaults now mirror the native shipped values (min_pips=4,
# max_pips=20, revers=True - see EngineSettings 2026-07-07), so these tests
# set every field they depend on explicitly instead of assuming zeros.

def test_requires_n_consecutive_matching_direction_candles():
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=False)
    bullish_bars = _bars((1.10, 1.11), (1.11, 1.12), (1.12, 1.13))
    assert can_open_first_order(bullish_bars, is_buy=True, settings=s, pip_size=0.0001) == (True, 0)
    assert can_open_first_order(bullish_bars, is_buy=False, settings=s, pip_size=0.0001) == (False, 3)


def test_one_wrong_direction_candle_blocks():
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=False)
    mixed_bars = _bars((1.10, 1.11), (1.11, 1.10), (1.10, 1.11))  # middle candle is bearish
    # fails at i=1 (the middle candle, shift=2 from the end) -> skip_candles(3-1)=2
    assert can_open_first_order(mixed_bars, is_buy=True, settings=s, pip_size=0.0001) == (False, 2)


def test_reversed_signal_flips_requirement():
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=True)
    bullish_bars = _bars((1.10, 1.11), (1.11, 1.12), (1.12, 1.13))
    # normally a buy needs bullish candles; reversed means it now needs bearish -
    # fails at i=0 (the most recently closed candle, shift=1) -> skip_candles(3-0)=3
    assert can_open_first_order(bullish_bars, is_buy=True, settings=s, pip_size=0.0001) == (False, 3)
    assert can_open_first_order(bullish_bars, is_buy=False, settings=s, pip_size=0.0001) == (True, 0)


def test_max_pips_gate_blocks_oversized_merged_candle():
    # native shipped MaxPips=20: three bullish candles moving 300 pips total
    # match the direction pattern but fail the size gate
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=20, revers_signal_to_open_first_order=False)
    big_bullish = _bars((1.10, 1.11), (1.11, 1.12), (1.12, 1.13))  # merged open->close = 300 pips
    # a size-gate failure always calls skip_candles(1), regardless of n
    assert can_open_first_order(big_bullish, is_buy=True, settings=s, pip_size=0.0001) == (False, 1)

    small_bullish = _bars((1.1000, 1.1004), (1.1004, 1.1008), (1.1008, 1.1012))  # 12 pips
    assert can_open_first_order(small_bullish, is_buy=True, settings=s, pip_size=0.0001) == (True, 0)


def test_zero_candle_at_final_shift_blocks_without_arming_a_sleep():
    # MQL: a doji at the LAST checked shift (the OLDEST of the n candles,
    # shift == n) returns false WITHOUT calling skip_candles() - the
    # caller should keep polling every bar, unlike every other failure
    # path (task #105).
    s = EngineSettings(candles_for_open_first_order=2, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=False)
    bars = _bars((1.11, 1.11), (1.10, 1.11))  # oldest checked candle (shift=2) is a doji
    assert can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001) == (False, 0)


def test_not_enough_history_blocks_without_arming_a_sleep():
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=False)
    bars = _bars((1.10, 1.11), (1.11, 1.12))  # only 2 bars, need 3
    assert can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001) == (False, 0)


def test_merged_size_truncates_to_integer_points_like_the_ea_int_cast():
    # layer_market::to_pips is a truncating (int)(diff / Point()) cast, so
    # the EA compares an INTEGER number of points against MaxPips*10 - a
    # merged size in the fractional band just above the ceiling (e.g. 205.7
    # points with MaxPips=20 = 200 points... truncates to 205, still > 200)
    # only PASSES when it truncates back to exactly the ceiling. Verified
    # band: size 200.7 points -> EA reads 200, 200 > 200 is false -> PASS;
    # the raw float comparison 20.07 > 20 (the pre-2026-07-19 behavior)
    # wrongly blocked it.
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=20, revers_signal_to_open_first_order=False,
                        candles_for_open_first_order_open_close=True)
    # merged open->close = |1.10 - 1.1020070| = 200.7 points at point=0.00001
    bars = _bars((1.10, 1.1005), (1.1005, 1.1012), (1.1012, 1.1020070))
    allowed_trunc, _ = can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001,
                                            point_size=0.00001)
    assert allowed_trunc is True
    # the legacy no-point_size path keeps the old float behavior (blocked)
    allowed_float, _ = can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001)
    assert allowed_float is False


def test_exact_max_pips_touch_passes_like_the_ea_integer_comparison():
    # core #108, 2026-07-22 - the real GBPAUD_s3 basket python never opened.
    # MT5 opened a SELL at 2025-04-03 22:30:00 whose 6xM5 merged open-close
    # is exactly 260 points against MaxPips=26 (the agent log's own
    # threshold, 26*10). The EA compares integers: 260 > 260 is false, so it
    # PASSES. Truncating to points and converting back to pips gives
    # 26.000000000000004 > 26 - one ulp, one missing basket, ~$900, the
    # job's whole year-long gap.
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=0,
                        candles_for_open_first_order_max_pips=26, revers_signal_to_open_first_order=False,
                        candles_for_open_first_order_open_close=True)
    bars = _bars((2.06608, 2.06700), (2.06700, 2.06800), (2.06800, 2.06868))
    assert can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001,
                                point_size=0.00001) == (True, 0)
    # one point past the ceiling still fails, so this isn't a widened band
    over = _bars((2.06608, 2.06700), (2.06700, 2.06800), (2.06800, 2.06869))
    assert can_open_first_order(over, is_buy=True, settings=s, pip_size=0.0001,
                                point_size=0.00001) == (False, 1)


def test_exact_min_pips_touch_passes_like_the_ea_integer_comparison():
    # the min side of the same comparison: `size < min_pips` on an exact
    # touch must be false. 70 points against MinPips=7 (the log's own "70").
    s = EngineSettings(candles_for_open_first_order=2, candles_for_open_first_order_min_pips=7,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=False,
                        candles_for_open_first_order_open_close=True)
    bars = _bars((2.06608, 2.06650), (2.06650, 2.06678))
    assert can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.0001,
                                point_size=0.00001) == (True, 0)


def test_merged_size_min_gate_truncates_down_at_an_epsilon_below_boundary():
    # same mechanism as fills.py's vol-candle fix: an intended-exactly-40-
    # points size that lands one ulp BELOW 40 in IEEE754 must read as 39
    # (fail min_pips=4) - matching the EA's (int) cast, where round-to-
    # nearest would read 40 and pass
    s = EngineSettings(candles_for_open_first_order=3, candles_for_open_first_order_min_pips=4,
                        candles_for_open_first_order_max_pips=0, revers_signal_to_open_first_order=False,
                        candles_for_open_first_order_open_close=True)
    # 194.494 -> 194.515 is the probe-confirmed pair whose difference is
    # 20.999999999986585 points (one ulp below 21); scale the same pair to
    # a 3-candle bull run ending 0.021 above the start
    bars = _bars((194.494, 194.500), (194.500, 194.510), (194.510, 194.515))
    # |194.494 - 194.515| = 0.020999999999986585 -> floor -> 20 points = 2.0
    # pips < min 4 -> blocked with skip_candles(1)
    assert can_open_first_order(bars, is_buy=True, settings=s, pip_size=0.01,
                                point_size=0.001) == (False, 1)
