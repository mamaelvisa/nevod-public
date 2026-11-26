import pandas as pd
import pytest

from python_bridge.economic_events import (
    correlate_with_events,
    fomc_events_utc,
    force_majeure_summary,
    force_majeure_windows,
    nfp_events_utc,
    to_broker_time,
)
from python_bridge.engine.orders import GridCycleResult


def _cycle(open_time, profit):
    return GridCycleResult(
        direction=1, levels=1, open_time=pd.Timestamp(open_time), close_time=None,
        lifetime_hours=1.0, profit=profit, closed=True,
    )


def _spanning_cycle(open_time, close_time, closed=True, profit=0.0):
    return GridCycleResult(
        direction=1, levels=1, open_time=pd.Timestamp(open_time),
        close_time=pd.Timestamp(close_time) if closed else None,
        lifetime_hours=1.0, profit=profit, closed=closed,
    )


def test_fomc_events_utc_handles_dst_correctly():
    events = fomc_events_utc(["2025-01-29 14:00", "2025-06-18 14:00"])
    # January = EST (UTC-5) -> 14:00 ET = 19:00 UTC
    assert events[0].tz_convert("UTC").hour == 19
    # June = EDT (UTC-4) -> 14:00 ET = 18:00 UTC
    assert events[1].tz_convert("UTC").hour == 18


def test_nfp_events_utc_first_friday_of_month():
    events = nfp_events_utc(2025)
    assert len(events) == 12
    # January 2025: Jan 1 is a Wednesday -> first Friday is Jan 3
    assert events[0].tz_convert("UTC").astimezone(events[0].tzinfo)  # sanity: doesn't raise
    et_events = [e.tz_convert("America/New_York") for e in events]
    assert et_events[0].date() == pd.Timestamp("2025-01-03").date()
    for e in et_events:
        assert e.dayofweek == 4  # Friday


def test_to_broker_time_applies_offset():
    utc_events = [pd.Timestamp("2025-01-29 19:00", tz="UTC")]
    broker = to_broker_time(utc_events, broker_utc_offset_hours=3)
    assert broker[0] == pd.Timestamp("2025-01-29 22:00")
    assert broker[0].tzinfo is None


def test_correlate_finds_strong_signal_when_losses_cluster_on_events():
    events = [pd.Timestamp("2025-01-29 22:00"), pd.Timestamp("2025-03-19 22:00")]
    cycles = [
        _cycle("2025-01-29 22:10", -10.0),  # near event 1
        _cycle("2025-03-19 21:50", -15.0),  # near event 2
        _cycle("2025-02-15 10:00", 5.0),    # a win, ignored
    ]
    result = correlate_with_events(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-04-01"),
    )
    assert result["losses"] == 2
    assert result["losses_near_event"] == 2
    assert result["observed_hit_rate"] == 1.0
    assert result["baseline_hit_rate"] < 0.01  # 2 tiny 1-hour windows over a 3-month span
    assert result["signal_ratio"] > 50


def test_correlate_finds_no_signal_when_losses_avoid_events():
    events = [pd.Timestamp("2025-01-29 22:00")]
    cycles = [_cycle("2025-02-15 10:00", -10.0), _cycle("2025-02-20 10:00", -5.0)]
    result = correlate_with_events(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-04-01"),
    )
    assert result["losses_near_event"] == 0
    assert result["observed_hit_rate"] == 0.0


def test_correlate_empty_cycles():
    result = correlate_with_events([], [pd.Timestamp("2025-01-29 22:00")], window_minutes=30)
    assert result["losses"] == 0


def test_force_majeure_windows_flags_exposure_from_a_closed_cycle_straddling_it():
    events = [pd.Timestamp("2025-01-29 22:00")]
    cycles = [_spanning_cycle("2025-01-29 21:30", "2025-01-29 22:15")]  # open 30min before, closes 15min into the window
    windows = force_majeure_windows(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-02-01"),
    )
    assert len(windows) == 1
    assert windows[0]["exposed"] is True
    assert windows[0]["open_cycles_during_window"] == 1


def test_force_majeure_windows_flags_exposure_from_a_still_open_cycle():
    """The exact case calendar_stats._to_frame's closed-only filter would
    silently drop - a cycle still open at end-of-test (close_time=None)
    that opened before the event window must still count as exposed."""
    events = [pd.Timestamp("2025-01-29 22:00")]
    cycles = [_spanning_cycle("2025-01-29 21:00", None, closed=False)]
    windows = force_majeure_windows(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-02-01"),
    )
    assert windows[0]["exposed"] is True


def test_force_majeure_windows_no_exposure_when_grid_was_flat():
    events = [pd.Timestamp("2025-01-29 22:00")]
    cycles = [_spanning_cycle("2025-01-10 10:00", "2025-01-10 11:00")]  # nowhere near the event
    windows = force_majeure_windows(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-02-01"),
    )
    assert windows[0]["exposed"] is False
    assert windows[0]["open_cycles_during_window"] == 0


def test_force_majeure_windows_skips_events_outside_the_tested_span():
    events = [pd.Timestamp("2025-01-29 22:00"), pd.Timestamp("2025-06-01 12:00")]
    cycles = [_spanning_cycle("2025-01-29 21:45", "2025-01-29 22:10")]
    windows = force_majeure_windows(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-02-01"),
    )
    assert len(windows) == 1  # the June event is outside the span, not reported at all


def test_force_majeure_summary_counts_exposed_and_not_exposed():
    events = [pd.Timestamp("2025-01-10 12:00"), pd.Timestamp("2025-01-20 12:00")]
    cycles = [_spanning_cycle("2025-01-10 11:45", "2025-01-10 12:10")]  # only exposed for event 1
    summary = force_majeure_summary(
        cycles, events, window_minutes=30,
        span_start=pd.Timestamp("2025-01-01"), span_end=pd.Timestamp("2025-02-01"),
    )
    assert summary == {
        "force_majeure_windows_total": 2,
        "force_majeure_windows_exposed": 1,
        "force_majeure_windows_not_exposed": 1,
    }


def test_force_majeure_windows_empty_cycles():
    assert force_majeure_windows([], [pd.Timestamp("2025-01-29 22:00")]) == []
