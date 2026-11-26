"""Research-only tool (2026-07-05): does a drawdown/loss episode's start
time actually coincide with known high-impact economic events (FOMC rate
decisions, US Non-Farm Payrolls) more often than random chance would predict?

Deliberately NOT a live feed integration - answers "is this idea even worth
pursuing" first, using only a small static/computed event archive (FOMC
dates are public record, NFP is a fixed first-Friday-of-month rule), before
committing to any live calendar-feed engineering (MT5's native Economic
Calendar API is MQL5-only and has known Strategy Tester connectivity
limits - a real feasibility question for LIVE use, but irrelevant here).

The FOMC_2025_DECISION_TIMES_ET list was sourced from
federalreserve.gov/monetarypolicy/fomccalendars.htm (2026-07-05) - treat it
as a seed to extend, not a guaranteed-exhaustive archive; verify/update
before relying on this for anything beyond exploratory research.

Timezones: events are computed in US/Eastern (DST-aware via zoneinfo) and
converted to UTC. Tick data / cycle open_time in this project is broker
SERVER time, not UTC - correlate_with_events() requires an explicit
broker_utc_offset_hours so the mismatch is a visible parameter, never a
silent assumption.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

import pandas as pd

_EASTERN = ZoneInfo("America/New_York")

# Second day of each 2-day meeting, 2:00pm ET rate-decision/press-conference
# announcement. Source: federalreserve.gov/monetarypolicy/fomccalendars.htm
FOMC_2025_DECISION_TIMES_ET = [
    "2025-01-29 14:00", "2025-03-19 14:00", "2025-05-07 14:00", "2025-06-18 14:00",
    "2025-07-30 14:00", "2025-09-17 14:00", "2025-10-29 14:00", "2025-12-10 14:00",
]


def fomc_events_utc(decision_times_et: list[str] = FOMC_2025_DECISION_TIMES_ET) -> list[pd.Timestamp]:
    return [pd.Timestamp(t).tz_localize(_EASTERN).tz_convert("UTC") for t in decision_times_et]


def nfp_events_utc(year: int) -> list[pd.Timestamp]:
    """US Non-Farm Payrolls: first Friday of each month, 8:30am ET (the
    Bureau of Labor Statistics' fixed release rule - no archive needed)."""
    events = []
    for month in range(1, 13):
        first_of_month = pd.Timestamp(year=year, month=month, day=1)
        days_to_friday = (4 - first_of_month.dayofweek) % 7  # pandas Friday=4
        first_friday = first_of_month + pd.Timedelta(days=days_to_friday)
        ts = pd.Timestamp(f"{first_friday.date()} 08:30").tz_localize(_EASTERN).tz_convert("UTC")
        events.append(ts)
    return events


def to_broker_time(events_utc: list[pd.Timestamp], broker_utc_offset_hours: float) -> list[pd.Timestamp]:
    """Converts tz-aware UTC event timestamps to tz-naive broker-server time,
    so they can be compared directly against cycle.open_time (which is
    always tz-naive broker time throughout this project)."""
    out = []
    for e in events_utc:
        naive_utc = e.tz_convert("UTC").tz_localize(None) if e.tzinfo is not None else e
        out.append(naive_utc + pd.Timedelta(hours=broker_utc_offset_hours))
    return out


def _merge_intervals(intervals: list[tuple[pd.Timestamp, pd.Timestamp]]) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    if not intervals:
        return []
    intervals = sorted(intervals)
    merged = [intervals[0]]
    for start, end in intervals[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def correlate_with_events(
    cycles,
    events_broker_time: list[pd.Timestamp],
    window_minutes: float = 60.0,
    span_start: pd.Timestamp | None = None,
    span_end: pd.Timestamp | None = None,
) -> dict:
    """Does a LOSING cycle's open_time fall near a known event more often
    than random chance predicts? Reports both the observed hit rate among
    losses and the baseline hit rate (what fraction of the WHOLE analyzed
    span is covered by some event's window) - comparing only the raw count
    of "losses near an event" without this baseline is meaningless, since
    with enough events, most of the calendar is "near" one of them anyway.

    cycles: iterable of records with .open_time/.profit/.closed (or dict
    equivalents) - same shape calendar_stats.py accepts.
    """
    from .engine.calendar_stats import _to_frame

    df = _to_frame(cycles)
    if df.empty:
        return {"losses": 0, "losses_near_event": 0, "observed_hit_rate": 0.0, "baseline_hit_rate": 0.0}

    if span_start is None:
        span_start = df["open_time"].min()
    if span_end is None:
        span_end = df["open_time"].max()

    half_window = pd.Timedelta(minutes=window_minutes)
    windows = [(e - half_window, e + half_window) for e in events_broker_time
               if span_start <= e <= span_end]
    merged = _merge_intervals(windows)

    def _near_any_event(t: pd.Timestamp) -> bool:
        return any(start <= t <= end for start, end in merged)

    losses = df[df["profit"] < 0]
    losses_near_event = sum(_near_any_event(t) for t in losses["open_time"])

    span_minutes = max((span_end - span_start).total_seconds() / 60.0, 1e-9)
    covered_minutes = sum((end - start).total_seconds() / 60.0 for start, end in merged)
    baseline_hit_rate = min(covered_minutes / span_minutes, 1.0)

    n_losses = len(losses)
    observed_hit_rate = (losses_near_event / n_losses) if n_losses else 0.0

    return {
        "losses": n_losses,
        "losses_near_event": losses_near_event,
        "observed_hit_rate": observed_hit_rate,
        "baseline_hit_rate": baseline_hit_rate,
        "signal_ratio": (observed_hit_rate / baseline_hit_rate) if baseline_hit_rate > 0 else float("nan"),
    }


def force_majeure_windows(
    cycles,
    events_broker_time: list[pd.Timestamp],
    window_minutes: float = 60.0,
    span_start: pd.Timestamp | None = None,
    span_end: pd.Timestamp | None = None,
) -> list[dict]:
    """T20 (docs/TLAP_BACKLOG.md): the piece correlate_with_events() above
    doesn't answer - for each force-majeure event inside the tested span,
    did the grid have genuine EXPOSURE (an open position, closed or still
    open at end-of-test) at any point during its window? "survived N
    force-majeure windows" per the forum's actual ask.

    Deliberately does NOT attempt the other half of that ask - "M of them
    only because a manual pause was in effect" - distinguishing genuine
    resilience from schedule-driven avoidance needs correctly modeling
    ~20 interacting pause-window config fields (TradeStart/EndHour, 10
    IntraDay slots, 10 IntraDayStopTrade slots); getting that subtly
    wrong would silently misreport "survived" for a config that was never
    actually exposed, which is worse than leaving the gap explicit. cycles
    must carry open_time/close_time/closed on EACH record (dict or
    GridCycleResult) - unlike calendar_stats._to_frame (which this module
    also uses), this canNOT filter to closed-only first: a still-open
    cycle (close_time=None) can straddle an event window and IS exposure,
    the exact case a closed-only filter would silently drop."""
    records = []
    for c in cycles:
        open_time = c["open_time"] if isinstance(c, dict) else c.open_time
        closed = c["closed"] if isinstance(c, dict) else c.closed
        close_time = (c["close_time"] if isinstance(c, dict) else c.close_time) if closed else None
        records.append((pd.Timestamp(open_time), pd.Timestamp(close_time) if close_time is not None else None))

    if not records:
        return []
    if span_start is None:
        span_start = min(r[0] for r in records)
    if span_end is None:
        span_end = max((r[1] or r[0]) for r in records)

    half_window = pd.Timedelta(minutes=window_minutes)
    windows = []
    for e in sorted(events_broker_time):
        if not (span_start <= e <= span_end):
            continue
        w_start, w_end = e - half_window, e + half_window
        open_during = sum(
            1 for open_t, close_t in records
            if open_t <= w_end and (close_t is None or close_t >= w_start)
        )
        windows.append({
            "event_time": e, "window_start": w_start, "window_end": w_end,
            "exposed": open_during > 0, "open_cycles_during_window": open_during,
        })
    return windows


def force_majeure_summary(
    cycles,
    events_broker_time: list[pd.Timestamp],
    window_minutes: float = 60.0,
    span_start: pd.Timestamp | None = None,
    span_end: pd.Timestamp | None = None,
) -> dict:
    """Standard-report-facing rollup of force_majeure_windows() - "how many
    force-majeure windows fell in the tested period, and was the grid
    actually exposed during each" - see that function's docstring for the
    explicit "pause-driven avoidance" scoping gap this does NOT attempt."""
    windows = force_majeure_windows(cycles, events_broker_time, window_minutes, span_start, span_end)
    exposed = sum(1 for w in windows if w["exposed"])
    return {
        "force_majeure_windows_total": len(windows),
        "force_majeure_windows_exposed": exposed,
        "force_majeure_windows_not_exposed": len(windows) - exposed,
    }
