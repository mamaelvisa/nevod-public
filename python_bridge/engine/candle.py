"""Port of framework/tool/tool_candle.mqh plus logic_handler.mqh's
can_open_first_order() gate. Operates on whatever timeframe's bars are
passed in - the caller is responsible for supplying the RIGHT timeframe
(the EA's native default is M1 via OpenFirstOrderTF, independent of the
H1 timeframe the supervisor itself reasons about - see EngineSettings and
the Phase 2 task notes on this).

CORRECTION (task #105, 2026-07-19): this module used to claim MQL's
skip_candles() on a failed match was "a performance shortcut... not a
behavior difference" from evaluating the predicate fresh at every bar.
That was never verified against the real MQL source and is WRONG.
skip_candles(count) arms logic_handler.mqh's _strong_sleep_timer
(is_strong_sleep(), ~line 1091), which BLOCKS can_open_first_order() from
being called at all again until `count` more candles of the filter
timeframe have elapsed - real doesn't just skip recomputing a
still-failing answer, it goes deaf to the pattern entirely for that
stretch, then re-evaluates fresh (not "where it left off") once the sleep
clears. A caller that instead polls every single closed bar (this
module's OLD behavior) can catch a TRANSIENT pattern match during a
window real would have slept through, and on repeated failures re-polls
every bar where real re-arms another multi-candle sleep each time - the
two diverge further with every consecutive failure. Confirmed as the
likely root cause of real, measured GBPJPY first-order reopen-timing gaps
(30-90 minutes, matching several compounded 1-3-candle sleeps) - see
CORE_LOG.md. can_open_first_order() now returns (allowed, skip_candles)
so the caller (tick_core.py's _candle_filter_allows) can arm its own
sleep-until state exactly like skip_candles() does.
"""

from __future__ import annotations

import pandas as pd


def candle_type(open_price: float, close_price: float) -> str:
    """'bull' | 'bear' | 'zero' - port of tool_candle::get_candle_type()."""
    if open_price < close_price:
        return "bull"
    if open_price > close_price:
        return "bear"
    return "zero"


def _to_ea_points(price_diff: float, point_size: float) -> int:
    """The EA's get_merged_candle_size_* return an INTEGER number of POINTS
    (layer_market::to_pips - a truncating `(int)(diff / Point())` cast,
    layer_market.mqh:100), and that integer is what logic_handler.mqh:1151/
    1158 compares. Truncation matches the cast in both directions: e.g. a
    merged size of 250.7 points reads 250 in the EA and PASSES MaxPips=25
    (`250 > 250 == false`), while a value one ulp BELOW an exact 21 points
    reads 20, not 21."""
    return int(abs(price_diff) / point_size)


def _points_per_pip(pip_size: float, point_size: float) -> int:
    """The EA's bit_multiplier. Its *_pips settings are stored (and logged)
    as integer POINTS - MaxPips=26 prints as "допустимого значения 260" -
    so a .set threshold in pip units has to be scaled the same way before it
    can meet to_pips()' own integer output."""
    return int(round(pip_size / point_size))


def _merged_price_diff_open_close(bars: pd.DataFrame, first_shift: int, end_shift: int) -> float:
    """bars must be indexed so bars.iloc[-1] is the most recently CLOSED
    candle (shift=1 in MQL terms). Port of
    tool_candle::get_merged_candle_size_by_open_close_p()'s raw price part."""
    open_price = bars.iloc[-first_shift]["open"]
    close_price = bars.iloc[-end_shift]["close"]
    return abs(open_price - close_price)


def _merged_price_diff_high_low(bars: pd.DataFrame, first_shift: int, end_shift: int) -> float:
    window = bars.iloc[-first_shift:len(bars) - end_shift + 1] if end_shift > 0 else bars.iloc[-first_shift:]
    return window["high"].max() - window["low"].min()


def merged_candle_size_pips_open_close(bars: pd.DataFrame, first_shift: int, end_shift: int, pip_size: float,
                                       point_size: float | None = None) -> float:
    """Pip-domain view of the merged size, kept for callers that reason in
    pips. The GATE itself compares points (see can_open_first_order) - going
    through pips is what produced the one-ulp false rejection this module
    was fixed for (core #108: 260 points read back as 26.000000000000004,
    failing MaxPips=26 where the EA's `260 > 260` passed)."""
    diff = _merged_price_diff_open_close(bars, first_shift, end_shift)
    if point_size is None:
        return diff / pip_size
    return _to_ea_points(diff, point_size) / _points_per_pip(pip_size, point_size)


def merged_candle_size_pips_high_low(bars: pd.DataFrame, first_shift: int, end_shift: int, pip_size: float,
                                     point_size: float | None = None) -> float:
    diff = _merged_price_diff_high_low(bars, first_shift, end_shift)
    if point_size is None:
        return diff / pip_size
    return _to_ea_points(diff, point_size) / _points_per_pip(pip_size, point_size)


def can_open_first_order(recent_closed_bars: pd.DataFrame, is_buy: bool, settings, pip_size: float,
                         point_size: float | None = None, detail: dict | None = None) -> tuple[bool, int]:
    """recent_closed_bars: at least `candles_for_open_first_order` most-
    recently-closed bars on the EA's native first-order timeframe (M1 by
    default - OpenFirstOrderTF), oldest first, NOT including the currently
    forming bar. Port of logic_handler::can_open_first_order().

    Returns (allowed, skip_candles) - skip_candles is the argument the
    real EA would pass to skip_candles() on THIS failure (0 when allowed,
    or when MQL's own zero-candle-at-final-shift branch returns false
    WITHOUT arming a sleep - see the two `return False, 0` cases below).
    The caller (tick_core.py's _candle_filter_allows) is responsible for
    turning a nonzero skip_candles into an actual sleep-until timestamp -
    this function has no notion of wall-clock time, only bar counts."""
    # `detail` (diagnostic only): the caller passes a dict and gets the
    # REASON and the measured merged-candle size back, so a run can be diffed
    # against the EA's own rejection lines ("Размер свечей 426 больше
    # допустимого значения 260"). Costs nothing when detail is None.
    n = settings.candles_for_open_first_order
    if n == 0:
        if detail is not None:
            detail["reason"] = "disabled"
        return True, 0

    if len(recent_closed_bars) < n:
        if detail is not None:
            detail["reason"] = "no_history"
        return False, 0  # not enough history to evaluate - conservative no, MQL has no equivalent state (always has full history by the time it can run)

    for i in range(n):
        shift = i + 1  # 1 = most recently closed candle, matches MQL's shift convention
        bar = recent_closed_bars.iloc[-shift]
        c_type = candle_type(bar["open"], bar["close"])

        if c_type == "zero":
            if shift == n:
                if detail is not None:
                    detail["reason"] = "zero_candle_at_final_shift"
                return False, 0  # MQL: this branch returns false WITHOUT calling skip_candles()
            continue

        signal = (c_type == "bull") if is_buy else (c_type == "bear")
        if settings.revers_signal_to_open_first_order:
            signal = not signal

        if not signal:
            if detail is not None:
                detail["reason"] = "direction"
                detail["failed_shift"] = shift
            return False, n - i  # MQL: skip_candles(candles_for_open_first_order - i)

    if settings.candles_for_open_first_order_min_pips > 0 or settings.candles_for_open_first_order_max_pips > 0:
        if settings.candles_for_open_first_order_open_close:
            price_diff = _merged_price_diff_open_close(recent_closed_bars, n, 1)
        else:
            price_diff = _merged_price_diff_high_low(recent_closed_bars, n, 1)

        # BOTH SIDES IN INTEGER POINTS, exactly like logic_handler.mqh:1151/
        # 1158 (core #108, 2026-07-22). Truncating at point granularity and
        # then converting back to pips - what this did before - re-introduces
        # the very rounding error the truncation removes: an exact 260-point
        # candle reads back as 26.000000000000004 pips and fails MaxPips=26,
        # while the EA's own `260 > 260` passes. Measured cost of that one
        # ulp on GBPAUD_s3: the whole 2025-04-03 tariff-shock basket (~$900,
        # the job's entire year-long gap) never opened in python.
        min_thr = settings.candles_for_open_first_order_min_pips
        max_thr = settings.candles_for_open_first_order_max_pips
        if point_size is None:
            size = price_diff / pip_size  # legacy raw-float path
        else:
            mult = _points_per_pip(pip_size, point_size)
            size = _to_ea_points(price_diff, point_size)
            min_thr = round(min_thr * mult)
            max_thr = round(max_thr * mult)

        if detail is not None:
            detail["size"] = size
            detail["unit"] = "points" if point_size is not None else "pips"
        if settings.candles_for_open_first_order_min_pips > 0 and size < min_thr:
            if detail is not None:
                detail["reason"] = "min_pips"
            return False, 1  # MQL: skip_candles(1)
        if settings.candles_for_open_first_order_max_pips > 0 and size > max_thr:
            if detail is not None:
                detail["reason"] = "max_pips"
            return False, 1  # MQL: skip_candles(1)

    if detail is not None:
        detail.setdefault("reason", "allowed")
    return True, 0
