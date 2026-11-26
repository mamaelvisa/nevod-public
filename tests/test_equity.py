import math

import pandas as pd
import pytest

from python_bridge.engine.equity import build_equity_curve, martin_ratio, ulcer_index
from python_bridge.engine.orders import GridCycleResult


def test_equity_curve_with_no_closed_cycles_is_reference_plus_floating():
    curve = [(1, 0.0), (2, -100.0), (3, -200.0), (4, -100.0), (5, 0.0)]
    equity = build_equity_curve(curve, cycles=[], reference_deposit=10_000.0)

    assert list(equity.values) == pytest.approx([10_000, 9_900, 9_800, 9_900, 10_000])


def test_ulcer_index_matches_hand_computed_value():
    curve = [(1, 0.0), (2, -100.0), (3, -200.0), (4, -100.0), (5, 0.0)]
    equity = build_equity_curve(curve, cycles=[], reference_deposit=10_000.0)

    # drawdown_pct = [0, -1, -2, -1, 0] -> sqrt(mean(sq)) = sqrt(6/5)
    expected = math.sqrt((0 + 1 + 4 + 1 + 0) / 5)
    assert ulcer_index(equity) == pytest.approx(expected)


def test_flat_equity_has_zero_ulcer_index():
    curve = [(t, 0.0) for t in range(5)]
    equity = build_equity_curve(curve, cycles=[], reference_deposit=10_000.0)
    assert ulcer_index(equity) == pytest.approx(0.0)


def test_closed_cycle_shifts_the_baseline_the_ledger_sees():
    cycle = GridCycleResult(direction=1, levels=1, open_time=0, close_time=3,
                             lifetime_hours=1.0, profit=500.0, closed=True)
    # win at t=3 sweeps to withdrawn per the ledger - active_balance stays at
    # reference_deposit throughout, so equity should just track floating_pnl
    curve = [(1, 0.0), (2, 100.0), (3, 0.0), (4, -50.0)]
    equity = build_equity_curve(curve, cycles=[cycle], reference_deposit=10_000.0)

    assert list(equity.values) == pytest.approx([10_000, 10_100, 10_000, 9_950])


def test_martin_ratio_rewards_smoother_equity_for_same_total_profit():
    smooth_curve = [(t, 0.0) for t in range(4)]
    ragged_curve = [(0, 0.0), (1, -300.0), (2, -300.0), (3, 0.0)]

    smooth_equity = build_equity_curve(smooth_curve, cycles=[], reference_deposit=10_000.0)
    ragged_equity = build_equity_curve(ragged_curve, cycles=[], reference_deposit=10_000.0)

    smooth_martin = martin_ratio(total_profit=1000.0, equity=smooth_equity)
    ragged_martin = martin_ratio(total_profit=1000.0, equity=ragged_equity)

    assert smooth_martin > ragged_martin
