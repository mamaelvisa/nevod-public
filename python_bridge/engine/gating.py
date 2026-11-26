"""Port of logic_handler.mqh's simple, mostly-time-based order-opening
gates - the ones above the tiered grid mechanics. Discovered via a
systematic audit (2026-07-05) after a validation run showed the engine
producing ~8x more cycles than a real MT5 pass on the same config; several
of these were the actual cause, not an engine bug in the tiered math.

VolCandleMaxSize and MaxSpread's cooldown-timer gates are NOT here - they
live as per-engine methods on TickGridEngine. NB in the EA those two timers
are file-scope globals SHARED between the long and short handlers; python's
per-side model is a documented approximation - an every-tick shared model
was tried 2026-07-08 and regressed (see _is_spread_valid's docstring).

TradePause{1-10}/NewPositionPause{1-10}/IntraDay{1-10}/
IntraDayStopTrade{1-10}/CloseAllOrders_EveryDay ARE implemented here -
is_trade_time() (TradePause), is_trade_time_for_first_order() (weekly
window + NewPositionPause + IntraDay), is_stop_trade_time()
(IntraDayStopTrade), should_force_close_daily() (CloseAllOrders_EveryDay) -
left empty/disabled by default to match the EA's shipped "all-MIN_DATE/
all-zero disables this filter" sentinel in defines_init_scheduler(), not
because the mechanism is missing.

Genuinely NOT implemented: max_pair_block/currency_block - portfolio-
level, meaningless for a single-symbol/single-config simulation (same
reasoning as the original project plan's op_stop/margin scoping).
no1Order_by_drawdown_percent - needs shared cross-side account equity
state this single-side engine doesn't have.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .settings import EngineSettings


def is_within_final_grid_date(settings: EngineSettings, time) -> bool:
    """Port of `_settings.final_stop_trading > layer::time_current()` -
    gates ONLY first-order opens, never level-adds (logic_handler.mqh:815,
    also see this project's "grace period" notes elsewhere)."""
    if settings.final_stop_trading is None:
        return True
    return time < settings.final_stop_trading


def _mql_weekday_and_minutes(time) -> tuple[int, int]:
    ts = pd.Timestamp(time)
    mql_day = (ts.dayofweek + 1) % 7  # pandas Mon=0..Sun=6 -> MQL Sun=0..Sat=6
    return mql_day, ts.hour * 60 + ts.minute


def is_within_weekly_trade_window(settings: EngineSettings, time) -> bool:
    """Port of scheduler.mqh's pre_check_trade_on_week() - gates ONLY
    first-order opens (is_trade_time_for_first_order). At the EA's shipped
    defaults (Sun 00:00 -> Sat 12:00) this blocks new cycles roughly Sat
    12:00 through Sun 00:00."""
    day, minutes = _mql_weekday_and_minutes(time)
    start_day = settings.trade_start_day
    start_minutes = settings.trade_start_hour * 60 + settings.trade_start_minute
    end_day = settings.trade_end_day
    end_minutes = settings.trade_end_hour * 60 + settings.trade_end_minute

    if day < start_day or day > end_day:
        return False
    if day == start_day and start_minutes >= minutes:
        return False
    if day == end_day and end_minutes < minutes:
        return False
    return True


def _whole_seconds(t) -> int:
    """Epoch seconds with milliseconds TRUNCATED - MQL datetime semantics
    (TimeCurrent()/order times are whole-second datetimes; every elapsed-time
    gate in the EA is integer arithmetic on those). Millisecond-precision
    float differences here (the pre-2026-07-19 behavior) shifted each gate's
    release by up to 999ms vs the EA - enough to land on a different tick."""
    try:
        # np.datetime64 of ANY resolution: convert to seconds unit first
        # (a bare .astype("int64") would return raw counts in the value's
        # OWN unit - ns for engine arrays, but tests/scripts pass [s] too)
        return int(np.datetime64(t, "s").astype("int64"))
    except (TypeError, ValueError):
        return int(pd.Timestamp(t).value) // 1_000_000_000   # pd.Timestamp


def is_min_time_step_valid(settings: EngineSettings, last_order_open_time, time) -> bool:
    """Gates ONLY level-adds (is_can_add_order), never the first order.
    EA: `min_time_step < (int)(now - open)` - STRICT, integer seconds."""
    if settings.min_time_step == 0:
        return True
    return _whole_seconds(time) - _whole_seconds(last_order_open_time) > settings.min_time_step


def is_close_pause_elapsed(settings: EngineSettings, last_close_time, time) -> bool:
    """True means "can proceed" (mirrors !is_wait_stop_on_close()) - gates
    ONLY first-order opens, right after a cycle has just closed.
    EA: proceed when `pause_on_close_in_sec <= (int)(now - close)` -
    NON-strict, integer seconds (logic_handler.mqh:1079-1082)."""
    if settings.pause_on_close_in_sec == 0 or last_close_time is None:
        return True
    return (_whole_seconds(time) - _whole_seconds(last_close_time)
            >= settings.pause_on_close_in_sec)


def is_leverage_valid(settings: EngineSettings, account_leverage: int) -> bool:
    """Gates ONLY first-order opens."""
    if settings.min_leverage == 0:
        return True
    return account_leverage >= settings.min_leverage


def is_within_any_pause(pauses: list, time) -> bool:
    """"Pause" style: True means BLOCKED. Empty list = never blocked (the
    EA's shipped default for TradePause/NewPositionPause).

    Fast path: the shipped default is an EMPTY pause list, and this gate runs
    on (nearly) every visited tick - so return before the pd.Timestamp(time)
    conversion when there is nothing to check. cProfile 2026-07-21 (op_stop
    NZDUSD 3mo): this was the #1 tottime function (8.8s / 384k calls) ENTIRELY
    from that unconditional per-call conversion on empty pauses; the guard
    speeds up EVERY config (all of them hit the trade-time gate), not just the
    op_stop hot path #21 surfaced it on."""
    if not pauses:
        return False
    # Bounds are pre-parsed to np.datetime64 in EngineSettings.__post_init__,
    # so this is a bare datetime64 comparison per call - NOT a per-call parse.
    # py-spy (2026-07-21) measured this function at 27% of op_stop self-time,
    # ENTIRELY from re-parsing the constant bounds every gated tick (an old
    # community set with out-of-window pause intervals still paid it); parsing
    # once at build time is the fix. Only `time` (already datetime64 from the
    # engine) is coerced here, cheaply.
    t = time if isinstance(time, np.datetime64) else np.datetime64(time)
    for start, end in pauses:
        if start <= t <= end:
            return True
    return False


def is_within_permitted_daily_window(windows: list, time) -> bool:
    """"Permit" style (IntraDay{1-10}, first-order only): with an empty list
    (the EA's shipped default), this check is skipped entirely - any time is
    permitted. Once non-empty, a first order may ONLY open inside one of the
    listed daily (hour, minute) windows."""
    if not windows:
        return True
    ts = pd.Timestamp(time)
    minutes = ts.hour * 60 + ts.minute
    for start_h, start_m, end_h, end_m in windows:
        if start_h * 60 + start_m <= minutes <= end_h * 60 + end_m:
            return True
    return False


def is_trade_time(settings: EngineSettings, time) -> bool:
    """Port of scheduler::is_trade_time() (pre_check_trade_pause) - gates
    BOTH first orders and adds."""
    return not is_within_any_pause(settings.trade_pauses, time)


def is_trade_time_for_first_order(settings: EngineSettings, time) -> bool:
    """Port of scheduler::is_trade_time_for_first_order() - the weekly
    window AND NewPositionPause AND IntraDay, first-order only."""
    return (
        is_within_weekly_trade_window(settings, time)
        and not is_within_any_pause(settings.new_position_pauses, time)
        and is_within_permitted_daily_window(settings.intraday_first_order_windows, time)
    )


def is_stop_trade_time(settings: EngineSettings, time) -> bool:
    """Port of scheduler::is_stop_trade_time() (IntraDayStopTrade) - a
    "pause" style daily recurring window (blocks during it, unlike
    IntraDay's "permit" style), gates both first orders and adds, checked
    at the top of is_can_open_order()."""
    return _is_within_any_daily_pause(settings.intraday_stop_trade_windows, time)


def _is_within_any_daily_pause(windows: list, time) -> bool:
    if not windows:
        return False
    ts = pd.Timestamp(time)
    minutes = ts.hour * 60 + ts.minute
    return any(start_h * 60 + start_m <= minutes <= end_h * 60 + end_m for start_h, start_m, end_h, end_m in windows)


def should_force_close_daily(settings: EngineSettings, prev_time, time) -> bool:
    """Port of scheduler::is_close_all_orders() (CloseAllOrders_EveryDay) -
    True exactly once, on the tick that crosses the configured (hour,
    minute) boundary (compares against prev_time so a single crossing isn't
    re-triggered every tick for the rest of that minute)."""
    if settings.close_all_orders_daily_time is None:
        return False
    hour, minute = settings.close_all_orders_daily_time
    target_minutes = hour * 60 + minute

    prev_ts = pd.Timestamp(prev_time)
    ts = pd.Timestamp(time)
    prev_minutes = prev_ts.hour * 60 + prev_ts.minute
    minutes = ts.hour * 60 + ts.minute

    if prev_ts.date() == ts.date():
        return prev_minutes < target_minutes <= minutes
    # crossed midnight between prev and now - the boundary was passed if it
    # falls after prev_minutes (before midnight) or at/before minutes (after)
    return target_minutes > prev_minutes or target_minutes <= minutes

