import pytest

from python_bridge.engine.ledger import run_ledger
from python_bridge.engine.orders import GridCycleResult


def _cycle(profit: float, close_time=None) -> GridCycleResult:
    return GridCycleResult(
        direction=1, levels=1, open_time=None, close_time=close_time,
        lifetime_hours=1.0, profit=profit, closed=True,
    )


def test_every_win_is_swept_to_withdrawn_in_full():
    cycles = [_cycle(500.0, close_time=1), _cycle(700.0, close_time=2)]
    steps = run_ledger(cycles, reference_deposit=10_000.0)

    # a win never moves active_balance - it all goes straight to withdrawn
    assert steps[0].active_balance == pytest.approx(10_000.0)
    assert steps[0].withdrawn_profit == pytest.approx(500.0)

    assert steps[1].active_balance == pytest.approx(10_000.0)
    assert steps[1].withdrawn_profit == pytest.approx(1200.0)

    assert steps[-1].total_wealth == pytest.approx(11_200.0)


def test_loss_reduces_active_balance_without_clawing_back_withdrawn():
    cycles = [_cycle(500.0, close_time=1), _cycle(-800.0, close_time=2)]
    steps = run_ledger(cycles, reference_deposit=10_000.0)

    assert steps[0].withdrawn_profit == pytest.approx(500.0)
    assert steps[0].active_balance == pytest.approx(10_000.0)

    # loss brings active_balance down directly, withdrawn_profit stays untouched
    assert steps[1].active_balance == pytest.approx(9_200.0)
    assert steps[1].withdrawn_profit == pytest.approx(500.0)
    assert steps[1].total_wealth == pytest.approx(9_700.0)


def test_small_win_is_still_swept_in_full_no_buffer():
    cycles = [_cycle(50.0, close_time=1)]
    steps = run_ledger(cycles, reference_deposit=10_000.0)

    assert steps[0].active_balance == pytest.approx(10_000.0)
    assert steps[0].withdrawn_profit == pytest.approx(50.0)


def test_total_wealth_matches_naive_sum_regardless_of_withdrawal_pattern():
    cycles = [_cycle(500.0, 1), _cycle(-200.0, 2), _cycle(900.0, 3), _cycle(-50.0, 4)]
    steps = run_ledger(cycles, reference_deposit=10_000.0)

    naive_total = 10_000.0 + sum(c.profit for c in cycles)
    assert steps[-1].total_wealth == pytest.approx(naive_total)
