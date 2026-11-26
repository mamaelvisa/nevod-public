import pandas as pd

from python_bridge.engine.calendar_stats import (
    by_calendar_week,
    by_day_of_week,
    by_hour_of_day,
    worst_cycles,
)
from python_bridge.engine.orders import GridCycleResult


def _cycle(open_time, profit, levels=1, closed=True):
    return GridCycleResult(
        direction=1, levels=levels, open_time=pd.Timestamp(open_time), close_time=None,
        lifetime_hours=1.0, profit=profit, closed=closed,
    )


def test_by_day_of_week_aggregates_and_orders_monday_first():
    cycles = [
        _cycle("2025-01-06 10:00", 10.0),   # Monday
        _cycle("2025-01-06 12:00", 5.0),    # Monday
        _cycle("2025-01-11 10:00", -20.0),  # Saturday
    ]
    result = by_day_of_week(cycles)
    assert list(result.index)[:2] == ["Monday", "Saturday"]
    assert result.loc["Monday", "count"] == 2
    assert result.loc["Monday", "sum"] == 15.0
    assert result.loc["Saturday", "sum"] == -20.0


def test_by_hour_of_day_aggregates():
    cycles = [_cycle("2025-01-06 10:15", 10.0), _cycle("2025-01-07 10:45", 20.0), _cycle("2025-01-07 14:00", -5.0)]
    result = by_hour_of_day(cycles)
    assert result.loc[10, "count"] == 2
    assert result.loc[10, "sum"] == 30.0
    assert result.loc[14, "sum"] == -5.0


def test_by_calendar_week_groups_across_years():
    cycles = [_cycle("2024-12-30 10:00", -50.0), _cycle("2025-01-02 10:00", -30.0), _cycle("2025-01-08 10:00", 10.0)]
    result = by_calendar_week(cycles)
    assert len(result) == 2  # 2024-12-30 and 2025-01-02 fall in the same ISO week (both pre-New-Year)
    assert result.iloc[0]["sum"] == -80.0


def test_worst_cycles_sorted_ascending_by_profit():
    cycles = [_cycle("2025-01-01", 10.0), _cycle("2025-01-02", -100.0), _cycle("2025-01-03", -5.0)]
    result = worst_cycles(cycles, top_n=2)
    assert list(result["profit"]) == [-100.0, -5.0]


def test_ignores_still_open_cycles():
    cycles = [_cycle("2025-01-06", 10.0, closed=True), _cycle("2025-01-06", 0.0, closed=False)]
    result = by_day_of_week(cycles)
    assert result.loc["Monday", "count"] == 1


def test_empty_input_returns_empty_frame():
    assert by_day_of_week([]).empty
    assert by_hour_of_day([]).empty
    assert worst_cycles([]).empty
