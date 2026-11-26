import pandas as pd
import pytest

from python_bridge.engine.fills import compute_running_bar_range_pips

PIP_SIZE = 0.0001


def test_running_range_grows_within_a_bar_and_resets_on_new_bar():
    t0 = pd.Timestamp("2025-01-01 00:00:10")
    ticks = pd.DataFrame({
        "time": [
            t0, t0 + pd.Timedelta(seconds=5), t0 + pd.Timedelta(seconds=10),
            t0 + pd.Timedelta(seconds=20),
            t0 + pd.Timedelta(minutes=1),  # new bar - should reset to 0
        ],
        "bid": [1.1000, 1.1005, 1.0998, 1.1002, 1.1002],
        "ask": [1.1002, 1.1007, 1.1000, 1.1004, 1.1004],
    })

    ranges = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=PIP_SIZE)

    assert ranges[0] == pytest.approx(0.0)
    assert ranges[1] == pytest.approx(5.0)   # 1.1005-1.1000
    assert ranges[2] == pytest.approx(7.0)   # 1.1005-1.0998
    assert ranges[3] == pytest.approx(7.0)   # 1.1002 stays within [1.0998, 1.1005]
    assert ranges[4] == pytest.approx(0.0)   # new minute -> fresh bar


def test_larger_timeframe_groups_multiple_minutes():
    t0 = pd.Timestamp("2025-01-01 00:00:00")
    ticks = pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(minutes=1), t0 + pd.Timedelta(minutes=4), t0 + pd.Timedelta(minutes=5)],
        "bid": [1.1000, 1.1010, 1.0990, 1.1000],
        "ask": [1.1002, 1.1012, 1.0992, 1.1002],
    })
    # 5-minute bars: first 3 ticks (minutes 0,1,4) fall in bar [0,5), last tick (minute 5) starts a new bar
    ranges = compute_running_bar_range_pips(ticks, timeframe_minutes=5, pip_size=PIP_SIZE)

    assert ranges[2] == pytest.approx(20.0)  # 1.1010 - 1.0990 within the same 5-min bar
    assert ranges[3] == pytest.approx(0.0)   # new 5-min bar starts at minute 5


# task #105/#107 follow-up (2026-07-18): a genuinely-exact-multiple-of-a-
# point candle range doesn't always divide evenly by pip_size in IEEE754 -
# found on real GBPJPY tick data (196.869-196.849): (hi-lo)/0.01 ==
# 2.000000000001023, one ulp ABOVE the true 2.0 pips. is_vol_valid()'s
# `bar_range_pips > vol_candle_max_size` then flips True on an exact touch
# where the real EA's INTEGER-points comparison (tool_candle::
# get_candle_size_by_high_low_p returns int) correctly reads 20>20=False -
# cascaded into ~4 extra minutes of unwarranted VolStopTradeTiming cooldown
# and, days later, one fewer add-level than real MT5 reached (CORE_LOG.md).
GBPJPY_PIP = 0.01
GBPJPY_POINT = 0.001


def test_exact_point_multiple_candle_is_not_inflated_by_float_division_noise():
    t0 = pd.Timestamp("2025-01-06 10:36:00")
    ticks = pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(seconds=1)],
        "bid": [196.849, 196.869],  # exactly 20 points / 2.0 pips apart
        "ask": [196.851, 196.871],
    })

    naive = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=GBPJPY_PIP)
    assert naive[1] > 2.0  # the bug this test guards: 2.000000000001023

    fixed = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=GBPJPY_PIP,
                                            point_size=GBPJPY_POINT)
    assert fixed[1] == pytest.approx(2.0, abs=1e-12)
    assert not (fixed[1] > 2.0)  # the actual is_vol_valid() comparison must now pass


def test_point_size_rounding_still_flags_a_genuinely_oversized_candle():
    t0 = pd.Timestamp("2025-01-06 10:36:00")
    ticks = pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(seconds=1)],
        "bid": [196.849, 196.870],  # 21 points / 2.1 pips - genuinely over a 2.0 threshold
        "ask": [196.851, 196.872],
    })
    fixed = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=GBPJPY_PIP,
                                            point_size=GBPJPY_POINT)
    assert fixed[1] == pytest.approx(2.1, abs=1e-12)
    assert fixed[1] > 2.0


# task #105 second-cycle deep-dive (2026-07-18): a controlled MQL probe
# (candle_probe.mq5, real Model=4 Tester pass) confirmed MT5's own
# CopyHigh/CopyLow(shift=0) reads exactly (194.515, 194.494) at the tick
# where the real EA's is_vol_valid() PASSED (opened GBPJPY add-level 4 at
# 2025-01-09 19:06:58) - (194.515-194.494)/0.001 == 20.999999999986585 in
# IEEE754, one ulp BELOW 21, not above. np.rint of that was 21 (WRONG -
# the earlier point_size fix flipped this specific comparison the wrong
# way); the real EA's `(int)` truncating cast gives 20 (correct, matches
# real's silent pass). This is the OPPOSITE side of the boundary from the
# test above - guards against a regression back to round-to-nearest.
def test_below_boundary_candle_truncates_down_matching_real_int_cast():
    t0 = pd.Timestamp("2025-01-09 19:06:00")
    ticks = pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(seconds=2)],
        "bid": [194.494, 194.515],  # (hi-lo)/point == 20.999999999986585, not 21
        "ask": [194.498, 194.519],
    })
    naive = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=GBPJPY_PIP)
    assert naive[1] == pytest.approx(2.0999999999986585, abs=1e-12)

    fixed = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=GBPJPY_PIP,
                                            point_size=GBPJPY_POINT)
    assert fixed[1] == pytest.approx(2.0, abs=1e-12)  # 20 points, NOT 21
    assert not (fixed[1] > 2.0)  # must pass a vol_candle_max_size=2 check, matching real


# core #108 (2026-07-22): truncating to points and then converting BACK to
# pips by multiplying point_size and dividing pip_size re-introduces the
# error the truncation removes - the product lands one ulp high at some
# exact integer touches (70 points -> 7.000000000000001 pips), so the gate
# trips where the EA's integer `70 > 70` does not. Scaling by the integer
# points-per-pip instead is exact at every such touch. The twin of this
# defect in candle.py's first-order filter cost a real GBPAUD_s3 basket.
def test_exact_touch_is_not_inflated_by_the_pips_roundtrip():
    t0 = pd.Timestamp("2025-01-06 10:36:00")
    ticks = pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(seconds=1)],
        "bid": [196.849, 196.919],  # exactly 70 points / 7.0 pips apart
        "ask": [196.851, 196.921],
    })
    fixed = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=GBPJPY_PIP,
                                            point_size=GBPJPY_POINT)
    assert fixed[1] == 7.0                 # exactly, not 7.000000000000001
    assert not (fixed[1] > 7.0)            # VolCandleMaxSize=7 must still pass


def test_point_size_none_keeps_the_pre_existing_unrounded_behavior():
    # every pre-existing caller that doesn't pass point_size must be
    # byte-identical to before this fix
    t0 = pd.Timestamp("2025-01-01 00:00:10")
    ticks = pd.DataFrame({
        "time": [t0, t0 + pd.Timedelta(seconds=5)],
        "bid": [1.1000, 1.1005],
        "ask": [1.1002, 1.1007],
    })
    ranges = compute_running_bar_range_pips(ticks, timeframe_minutes=1, pip_size=PIP_SIZE)
    assert ranges[1] == pytest.approx(5.0)
