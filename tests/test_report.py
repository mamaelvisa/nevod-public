from datetime import datetime

import pandas as pd

from python_bridge.engine.orders import GridCycleResult
from python_bridge.report import compute_metrics, compute_sub_periods


def _cycle(direction, levels, open_time, close_time, profit, closed=True):
    open_ts = pd.Timestamp(open_time)
    close_ts = pd.Timestamp(close_time) if close_time else None
    lifetime = (close_ts - open_ts).total_seconds() / 3600.0 if close_ts is not None else 0.0
    return GridCycleResult(direction, levels, open_ts, close_ts, lifetime, profit, closed)


def test_basic_stats_profit_factor_and_expected_payoff():
    cycles = [
        _cycle(1, 1, "2025-01-01 10:00", "2025-01-01 11:00", 10.0),
        _cycle(1, 1, "2025-01-02 10:00", "2025-01-02 11:00", 20.0),
        _cycle(-1, 2, "2025-01-03 10:00", "2025-01-03 11:00", -15.0),
    ]
    m = compute_metrics(cycles)
    assert m["trades"] == 3
    assert m["net_profit"] == 15.0
    assert m["gross_profit"] == 30.0
    assert m["gross_loss"] == -15.0
    assert m["profit_factor"] == 2.0
    assert m["expected_payoff"] == 5.0
    assert m["win_rate"] == round(2 / 3, 4)
    assert m["largest_win"] == 20.0
    assert m["largest_loss"] == -15.0


def test_net_profit_liquidation_includes_open_cycle_floating():
    """net_profit stays closed-cycles-only; the liquidation view adds the
    open snapshots' end-of-data mark-to-market - the number a real tester
    pass reports after force-closing whatever is still open."""
    cycles = [
        _cycle(1, 1, "2025-01-01 10:00", "2025-01-01 11:00", 100.0),
        _cycle(-1, 3, "2025-01-02 10:00", None, -40.0, closed=False),
    ]
    m = compute_metrics(cycles)
    assert m["net_profit"] == 100.0
    assert m["open_cycle_floating"] == -40.0
    assert m["net_profit_liquidation"] == 60.0


def test_streaks_detects_longest_by_count_and_biggest_by_sum():
    # W W W L L (streak of 3 wins worth 1+1+1=3), then a streak of 2 losses worth -50
    cycles = [
        _cycle(1, 1, f"2025-01-0{i+1} 10:00", f"2025-01-0{i+1} 11:00", 1.0)
        for i in range(3)
    ] + [
        _cycle(1, 1, "2025-01-04 10:00", "2025-01-04 11:00", -25.0),
        _cycle(1, 1, "2025-01-05 10:00", "2025-01-05 11:00", -25.0),
    ]
    m = compute_metrics(cycles)
    assert m["max_consecutive_wins"] == 3
    assert m["max_consecutive_wins_profit"] == 3.0
    assert m["max_consecutive_losses"] == 2
    assert m["max_consecutive_losses_profit"] == -50.0
    assert m["max_loss_streak_profit"] == -50.0


def test_z_score_none_when_all_wins():
    cycles = [_cycle(1, 1, f"2025-01-0{i+1} 10:00", f"2025-01-0{i+1} 11:00", 1.0) for i in range(3)]
    m = compute_metrics(cycles)
    assert m["z_score"] is None


def test_z_score_none_with_too_few_trades():
    cycles = [_cycle(1, 1, "2025-01-01 10:00", "2025-01-01 11:00", 1.0)]
    m = compute_metrics(cycles)
    assert m["z_score"] is None


def test_compute_metrics_includes_ledger_levels_and_direction_breakdown():
    cycles = [
        _cycle(1, 2, "2025-01-01 10:00", "2025-01-01 11:00", 10.0),
        _cycle(-1, 5, "2025-01-02 10:00", "2025-01-02 11:00", -30.0),
        _cycle(-1, 1, "2025-01-03 10:00", "2025-01-03 11:00", 5.0),
    ]
    m = compute_metrics(cycles, reference_deposit=1000.0)

    assert m["withdrawn_profit"] == 15.0  # the two wins (10 + 5), swept in full
    assert m["active_balance"] == 970.0  # 1000 - 30 loss
    assert m["levels_distribution"] == {"2": 1, "4+": 1, "1": 1}  # level 5 buckets into "4+"
    assert m["lifetime_hours_by_direction"]["buy"]["count"] == 1
    assert m["lifetime_hours_by_direction"]["sell"]["count"] == 2
    assert m["win_rate_by_direction"]["sell"]["win_rate"] == 0.5
    assert m["balance_ulcer_index"] >= 0.0


def test_compute_metrics_with_floating_pnl_curve_adds_equity_metrics():
    cycles = [
        _cycle(1, 1, "2025-01-01 10:00", "2025-01-01 12:00", 10.0),
    ]
    floating = [
        (pd.Timestamp("2025-01-01 10:00"), 0.0),
        (pd.Timestamp("2025-01-01 11:00"), -5.0),
        (pd.Timestamp("2025-01-01 12:00"), 10.0),
    ]
    m = compute_metrics(cycles, reference_deposit=1000.0, floating_pnl_curve=floating)
    assert "equity_ulcer_index" in m
    assert m["equity_ulcer_index"] >= 0.0


def test_compute_sub_periods_isolates_a_bad_stretch():
    """The core "behavioral picture" requirement: a config that was
    profitable in January but blew up in February must show that as TWO
    distinct sub_period entries, not get averaged away into one number."""
    cycles = [
        _cycle(1, 1, "2025-01-05 10:00", "2025-01-05 11:00", 50.0),
        _cycle(1, 1, "2025-01-15 10:00", "2025-01-15 11:00", 40.0),
        _cycle(-1, 8, "2025-02-10 10:00", "2025-02-12 11:00", -500.0),
    ]
    sub_periods = compute_sub_periods(cycles, datetime(2025, 1, 1), datetime(2025, 3, 1), months=1)

    assert len(sub_periods) == 2
    assert sub_periods[0]["period"] == ["2025-01-01", "2025-02-01"]
    assert sub_periods[0]["net_profit"] == 90.0
    assert sub_periods[1]["period"] == ["2025-02-01", "2025-03-01"]
    assert sub_periods[1]["net_profit"] == -500.0


def test_compute_sub_periods_carries_levels_distribution_per_period():
    """task #94 (2026-07-18): compute_sub_periods() calls compute_metrics()
    wholesale per slice, so levels_distribution (a set-aging/drift signal
    - is a config's typical grid depth creeping up over the test window,
    even if aggregate stats over the whole window look fine?) already
    comes along for free per sub-period, same as every other compute_metrics
    field - motivated by a community Excel analyzer's per-month max-legs
    table (2026-07-18 review), which turned out to already be reproducible
    from existing code with zero new logic. This test pins that behavior
    so a future refactor of either function can't silently drop it."""
    cycles = [
        _cycle(1, 1, "2025-01-05 10:00", "2025-01-05 11:00", 10.0),
        _cycle(1, 1, "2025-01-06 10:00", "2025-01-06 11:00", 10.0),
        _cycle(1, 2, "2025-01-10 10:00", "2025-01-10 11:00", 10.0),
        _cycle(1, 5, "2025-02-05 10:00", "2025-02-05 11:00", 10.0),
        _cycle(1, 6, "2025-02-06 10:00", "2025-02-06 11:00", 10.0),
    ]
    sub_periods = compute_sub_periods(cycles, datetime(2025, 1, 1), datetime(2025, 3, 1), months=1)

    assert sub_periods[0]["levels_distribution"] == {"1": 2, "2": 1}
    assert sub_periods[1]["levels_distribution"] == {"4+": 2}


def test_compute_metrics_skips_force_majeure_by_default():
    """task #77/T20 (2026-07-18): economic_events_broker_time defaults to
    None - every existing caller (nothing passes this param yet) must see
    no "force_majeure" key at all, not an empty/None one."""
    cycles = [_cycle(1, 1, "2025-01-05 10:00", "2025-01-05 11:00", 50.0)]
    metrics = compute_metrics(cycles)
    assert "force_majeure" not in metrics


def test_compute_metrics_wires_force_majeure_when_opted_in():
    cycles = [
        _cycle(1, 1, "2025-01-10 11:00", "2025-01-10 12:15", 50.0),  # spans event 1's window
        _cycle(1, 1, "2025-01-25 10:00", "2025-01-25 11:00", 40.0),  # nowhere near event 2
    ]
    events = [pd.Timestamp("2025-01-10 12:00"), pd.Timestamp("2025-01-20 12:00")]
    metrics = compute_metrics(cycles, economic_events_broker_time=events,
                              economic_events_window_minutes=30)
    assert metrics["force_majeure"] == {
        "force_majeure_windows_total": 2,
        "force_majeure_windows_exposed": 1,
        "force_majeure_windows_not_exposed": 1,
    }
