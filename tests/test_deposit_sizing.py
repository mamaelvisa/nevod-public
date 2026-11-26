# -*- coding: utf-8 -*-
"""B2 (ROADMAP.md): deposit_sizing.py's binary search is tested against
FAKE, hand-picked run_dd_percent callables (no real engine/ticks anywhere
in this file) - this is a test of the SEARCH ALGORITHM's correctness (the
$1000-step constraint, never searching below the formula floor, the two
termination edge cases, the "loop invariant always verified by a real
call" guarantee), not a re-test of the engine. formula_floor_* is tested
against the real margin_check.minimum_safe_deposit() formula (cheap, pure
math, no engine needed either). The two concrete run_dd_percent adapters
(dd_percent_from_run_one_trial/dd_percent_from_run_portfolio) are tested
by monkeypatching their underlying run functions, same technique
test_basket_builder.py uses for build_legs_from_configs - proving the
WIRING (which kwargs get forwarded, which result field gets read, the
deposit-relative-percent conversion) without running a real engine."""

from datetime import datetime

import pytest

import python_bridge.margin_check as margin_check
from python_bridge.config import SupervisorConfig
from python_bridge.deposit_sizing import (
    DepositSizingResult,
    dd_percent_from_run_one_trial,
    dd_percent_from_run_portfolio,
    deposit_oversized_caveat,
    fits_at_deposit,
    formula_floor_both_sides,
    formula_floor_for_basket,
    formula_floor_for_side,
    size_deposit_for_target_dd,
)

DF = datetime(2025, 1, 1)
DT = datetime(2025, 2, 1)


# --------------------------------------------------------------------------
# size_deposit_for_target_dd - pure search algorithm, fake run_dd_percent
# --------------------------------------------------------------------------

def test_floor_already_satisfies_target_no_search_needed():
    calls = []

    def run_dd(deposit):
        calls.append(deposit)
        assert deposit == 5000.0  # must never be asked about anything else
        return 10.0

    out = size_deposit_for_target_dd(run_dd, formula_floor_usd=5000.0, target_dd_percent=50.0)

    assert out.found_deposit_usd == 5000.0
    assert out.found_dd_percent == 10.0
    assert out.run_count == 1
    assert calls == [5000.0]
    assert "no search needed" in out.note


def test_binary_search_finds_smallest_step_meeting_target():
    table = {5000: 40.0, 6000: 32.0, 7000: 25.0, 8000: 18.0, 9000: 12.0, 10000: 8.0}

    def run_dd(deposit):
        return table[deposit]  # KeyError = search asked about an off-grid/unexpected deposit

    out = size_deposit_for_target_dd(
        run_dd, formula_floor_usd=4200.0, target_dd_percent=15.0,
        step_usd=1000.0, max_deposit_usd=10000.0,
    )

    assert out.found_deposit_usd == 9000.0
    assert out.found_dd_percent == 12.0
    # 4200 rounds UP to the 5000 grid point - the formula floor is never
    # searched at its raw (off-grid) value.
    assert out.runs[0] == (5000.0, 40.0)
    assert out.run_count == 5  # 2 bracket runs (floor, top) + 3 bisection steps


def test_every_tested_deposit_is_an_exact_step_multiple_and_never_below_floor():
    """The $1000-step constraint (ROADMAP F3/scenario #2) plus "never
    search below what the formula proves is required" (B2 point 2),
    checked together: pick a target whose TRUE (continuous, unconstrained)
    answer is BELOW the formula floor, and confirm the search never even
    tries it."""
    def run_dd(deposit):
        return 1_000_000.0 / deposit  # continuous "true" answer for 20% is deposit=50000

    tested = []

    def tracked(deposit):
        tested.append(deposit)
        return run_dd(deposit)

    out = size_deposit_for_target_dd(
        tracked, formula_floor_usd=41000.0, target_dd_percent=20.0,
        step_usd=1000.0, max_deposit_usd=50000.0,
    )

    assert out.found_deposit_usd == 50000.0
    assert out.found_dd_percent == pytest.approx(20.0)
    assert min(tested) == 41000.0  # never dipped below the formula floor
    assert all(d % 1000.0 == 0 for d in tested)  # always on the $1000 grid


def test_no_solution_within_bound_reports_clearly_without_scanning_everything():
    def run_dd(_deposit):
        return 99.0  # never meets any reasonable target, regardless of deposit

    out = size_deposit_for_target_dd(
        run_dd, formula_floor_usd=1000.0, target_dd_percent=5.0,
        step_usd=1000.0, max_deposit_usd=5000.0,
    )

    assert out.found_deposit_usd is None
    assert out.found_dd_percent == 99.0
    # only the two bracket runs (floor, cap) - no wasted bisection once the
    # cap itself is known to fail
    assert out.run_count == 2
    assert "No deposit up to" in out.note


def test_floor_fails_and_no_room_below_cap_reports_not_found():
    """max_deposit_usd rounds to the SAME grid point as the floor - only
    one candidate was ever on-grid, and it failed."""
    def run_dd(_deposit):
        return 99.0

    out = size_deposit_for_target_dd(
        run_dd, formula_floor_usd=5000.0, target_dd_percent=5.0,
        step_usd=1000.0, max_deposit_usd=5000.0,
    )

    assert out.found_deposit_usd is None
    assert out.run_count == 1
    assert "only the floor" in out.note


def test_max_deposit_below_formula_floor_raises():
    with pytest.raises(ValueError, match="below formula_floor_usd"):
        size_deposit_for_target_dd(lambda d: 0.0, formula_floor_usd=10000.0,
                                   target_dd_percent=10.0, max_deposit_usd=5000.0)


def test_non_positive_step_raises():
    with pytest.raises(ValueError, match="step_usd must be > 0"):
        size_deposit_for_target_dd(lambda d: 0.0, formula_floor_usd=1000.0,
                                   target_dd_percent=10.0, step_usd=0.0)


def test_fits_at_deposit_answers_the_other_direction_of_scenario_4():
    run_dd = lambda deposit: 12.5  # noqa: E731
    ok, dd = fits_at_deposit(run_dd, 7000.0, target_dd_percent=15.0)
    assert ok is True and dd == 12.5
    ok, dd = fits_at_deposit(run_dd, 7000.0, target_dd_percent=10.0)
    assert ok is False and dd == 12.5


def test_result_is_a_plain_dataclass_with_run_count():
    out = DepositSizingResult(
        formula_floor_usd=1.0, target_dd_percent=2.0, step_usd=3.0, max_deposit_usd=4.0,
        found_deposit_usd=None, found_dd_percent=None,
    )
    assert out.run_count == 0
    out.runs.append((1000.0, 5.0))
    assert out.run_count == 1


# --------------------------------------------------------------------------
# formula_floor_* - real margin_check.minimum_safe_deposit() math
# --------------------------------------------------------------------------

def _cfg(**overrides) -> SupervisorConfig:
    return SupervisorConfig(symbol="EURUSD", **overrides)


def test_formula_floor_for_side_matches_minimum_safe_deposit_directly():
    cfg = _cfg(lots_base_buy=0.02, mult_stop_base_buy=5, max_lot_base_buy=6.0,
               multi_lots_factor_base_buy=1.4, mult_start_base_buy=2,
               grid_step_base_pips_buy=30, max_open_orders_base_buy=10)

    from python_bridge.config import per_side_margin_overrides
    expected = margin_check.minimum_safe_deposit(
        leverage=500, price=1.1, base_lot=0.02, mult_stop=5, max_lot_coef=6.0,
        multi_lots_factor=1.4, multi_lots_level1=2, grid_step_pips_base=30,
        pip_size=0.0001, max_open_orders=10,
        ladder=per_side_margin_overrides(cfg, "buy"),
    )
    got = formula_floor_for_side(cfg, "buy", leverage=500, price=1.1, pip_size=0.0001)
    assert got == pytest.approx(expected)


def test_formula_floor_both_sides_takes_the_worse_side():
    # sell side deliberately far riskier (bigger lot, tighter grid) -> its
    # own minimum_safe_deposit must dominate the buy side's.
    cfg = _cfg(lots_base_buy=0.01, lots_base_sell=1.0,
               grid_step_base_pips_sell=5, mult_stop_base_sell=10)

    buy_floor = formula_floor_for_side(cfg, "buy", leverage=500, price=1.1, pip_size=0.0001)
    sell_floor = formula_floor_for_side(cfg, "sell", leverage=500, price=1.1, pip_size=0.0001)
    both = formula_floor_both_sides(cfg, leverage=500, price=1.1, pip_size=0.0001)

    assert sell_floor > buy_floor
    assert both == pytest.approx(sell_floor)
    assert both == pytest.approx(max(buy_floor, sell_floor))


def test_formula_floor_for_basket_sums_per_leg_floors():
    configs = {"EURUSD": _cfg(), "GBPUSD": SupervisorConfig(symbol="GBPUSD", lots_base_buy=0.05)}
    prices = {"EURUSD": 1.1, "GBPUSD": 1.25}
    pip_sizes = {"EURUSD": 0.0001, "GBPUSD": 0.0001}

    total = formula_floor_for_basket(configs, prices, pip_sizes, leverage=500)
    per_leg = [
        formula_floor_both_sides(cfg, 500, prices[sym], pip_sizes[sym])
        for sym, cfg in configs.items()
    ]
    assert total == pytest.approx(sum(per_leg))
    # additivity means the basket floor is at least as large as any single leg's own floor
    assert total >= max(per_leg)


def test_formula_floor_for_basket_empty_raises():
    with pytest.raises(ValueError, match="at least one"):
        formula_floor_for_basket({}, {}, {})


# --------------------------------------------------------------------------
# dd_percent_from_run_one_trial - adapter wiring, run_one_trial monkeypatched
# --------------------------------------------------------------------------

def test_dd_percent_from_run_one_trial_reads_equity_max_drawdown(monkeypatch):
    import python_bridge.loadtest.supervisor_worker as sw

    captured = {}

    def fake_run_one_trial(cfg_dict, symbol, date_from, date_to, **kwargs):
        captured["args"] = (cfg_dict, symbol, date_from, date_to)
        captured["kwargs"] = kwargs
        return {"metrics": {"equity_max_drawdown": 1234.0}, "hourly_curves": {}}

    monkeypatch.setattr(sw, "run_one_trial", fake_run_one_trial)

    run_dd = dd_percent_from_run_one_trial({"lots_base_buy": 0.02}, "EURUSD", DF, DT, direction="both")
    dd = run_dd(5000.0)

    assert dd == pytest.approx(1234.0 / 5000.0 * 100.0)
    assert captured["kwargs"]["reference_deposit"] == 5000.0
    assert captured["kwargs"]["direction"] == "both"
    assert captured["args"] == ({"lots_base_buy": 0.02}, "EURUSD", DF, DT)


def test_dd_percent_from_run_one_trial_falls_back_to_hourly_floating_min(monkeypatch):
    """No closed cycles -> report.compute_metrics() never sets
    equity_max_drawdown at all (see its own "if closed:" guard) - the
    adapter must NOT silently report 0% in that case (a config can be
    sitting on a large unrealized loss it never got to close)."""
    import python_bridge.loadtest.supervisor_worker as sw

    def fake_run_one_trial(*a, **k):
        return {
            "metrics": {},  # no equity_max_drawdown key at all
            "hourly_curves": {
                "long": {"floating_min": [-500.0, -1200.0, None]},
                "short": {"floating_min": [-100.0]},
            },
        }

    monkeypatch.setattr(sw, "run_one_trial", fake_run_one_trial)

    run_dd = dd_percent_from_run_one_trial({}, "EURUSD", DF, DT)
    dd = run_dd(6000.0)

    assert dd == pytest.approx(1200.0 / 6000.0 * 100.0)


def test_dd_percent_from_run_one_trial_zero_when_nothing_happened(monkeypatch):
    import python_bridge.loadtest.supervisor_worker as sw
    monkeypatch.setattr(sw, "run_one_trial", lambda *a, **k: {"metrics": {}, "hourly_curves": {}})

    run_dd = dd_percent_from_run_one_trial({}, "EURUSD", DF, DT)
    assert run_dd(5000.0) == 0.0


def test_dd_percent_from_run_one_trial_rejects_explicit_reference_deposit():
    with pytest.raises(ValueError, match="reference_deposit is set by the search"):
        dd_percent_from_run_one_trial({}, "EURUSD", DF, DT, reference_deposit=10000.0)


# --------------------------------------------------------------------------
# dd_percent_from_run_portfolio - adapter wiring, basket path monkeypatched
# --------------------------------------------------------------------------

def test_dd_percent_from_run_portfolio_wires_through_to_compute_metrics(monkeypatch):
    import python_bridge.basket_builder as bb
    import python_bridge.engine.portfolio as portfolio
    import python_bridge.report as report

    configs = {"EURUSD": object()}  # opaque - never inspected below the adapter
    captured = {}

    def fake_build_legs(cfgs, date_from, date_to, **kwargs):
        assert cfgs is configs and date_from == DF and date_to == DT
        return ["FAKE_LEGS"]

    def fake_run_portfolio(legs, deposit=10000.0, **kwargs):
        assert legs == ["FAKE_LEGS"]
        captured["deposit"] = deposit
        return [([], [])]  # one leg, no cycles

    def fake_compute_metrics(all_cycles, reference_deposit=10000.0):
        assert all_cycles == []
        assert reference_deposit == captured["deposit"]
        return {"max_drawdown": 3500.0}

    monkeypatch.setattr(bb, "build_legs_from_configs", fake_build_legs)
    monkeypatch.setattr(portfolio, "run_portfolio", fake_run_portfolio)
    monkeypatch.setattr(report, "compute_metrics", fake_compute_metrics)

    run_dd = dd_percent_from_run_portfolio(configs, DF, DT)
    dd = run_dd(7000.0)

    assert captured["deposit"] == 7000.0
    assert dd == pytest.approx(3500.0 / 7000.0 * 100.0)


# --------------------------------------------------------------------------
# deposit_oversized_caveat - TLAP T06 (docs/TLAP_BACKLOG.md)
# --------------------------------------------------------------------------

def test_deposit_oversized_caveat_silent_within_a_sane_range():
    cfg = _cfg(lots_base_buy=0.02, mult_stop_base_buy=5, max_lot_base_buy=6.0,
               multi_lots_factor_base_buy=1.4, mult_start_base_buy=2,
               grid_step_base_pips_buy=30, max_open_orders_base_buy=10)
    floor = formula_floor_both_sides(cfg, leverage=500, price=1.1, pip_size=0.0001)
    assert deposit_oversized_caveat(cfg, floor * 3, leverage=500, price=1.1, pip_size=0.0001) is None


def test_deposit_oversized_caveat_fires_on_the_forums_million_cents_trap():
    cfg = _cfg(lots_base_buy=0.02, mult_stop_base_buy=5, max_lot_base_buy=6.0,
               multi_lots_factor_base_buy=1.4, mult_start_base_buy=2,
               grid_step_base_pips_buy=30, max_open_orders_base_buy=10)
    caveat = deposit_oversized_caveat(cfg, 1_000_000.0, leverage=500, price=1.1, pip_size=0.0001)
    assert caveat is not None
    assert "AccountGuards" in caveat


def test_deposit_oversized_caveat_respects_a_custom_multiple():
    cfg = _cfg(lots_base_buy=0.02, mult_stop_base_buy=5, max_lot_base_buy=6.0,
               multi_lots_factor_base_buy=1.4, mult_start_base_buy=2,
               grid_step_base_pips_buy=30, max_open_orders_base_buy=10)
    floor = formula_floor_both_sides(cfg, leverage=500, price=1.1, pip_size=0.0001)
    # 5x the floor: fires with a tight multiple, silent with a loose one
    assert deposit_oversized_caveat(
        cfg, floor * 5, leverage=500, price=1.1, pip_size=0.0001, oversized_multiple=3.0,
    ) is not None
    assert deposit_oversized_caveat(
        cfg, floor * 5, leverage=500, price=1.1, pip_size=0.0001, oversized_multiple=20.0,
    ) is None
