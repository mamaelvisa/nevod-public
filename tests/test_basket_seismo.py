# -*- coding: utf-8 -*-
"""Basket-level leave-one-out (python_bridge/basket_seismo.py, ROADMAP.md
A3) on a small synthetic 3-leg basket: one leg trends hard one-directional
(a genuine "black sheep" - deep long-side hang, masked by the short side
quietly earning) and two legs oscillate narrowly with frequent TP closes
(calm). Leave-one-out must rank the trending leg's removal as the clear
improvement; removing either calm leg should NOT improve the joint score
(it concentrates the remaining cycles instead). A second, deliberately
concurrent-vs-staggered pair of legs checks dd_episode_correlation()
actually distinguishes overlapping hangs from non-overlapping ones."""

import numpy as np
import pandas as pd

from python_bridge.basket_seismo import (
    basket_leave_one_out,
    dd_episode_correlation,
    joint_cycles,
    joint_seismo_score,
)
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.portfolio import PortfolioLeg, run_portfolio
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
DEPOSIT = 10000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _engine(is_buy, shared_gates, **overrides):
    base = dict(
        lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    base.update(overrides)
    # collect_float_curve defaults True on the base engine (tick_core.py) -
    # basket_seismo needs it explicitly on, spelled out here since
    # multicur_report.py's make_engine_pair overrides the default to False
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=shared_gates, collect_float_curve=True,
    )


def _pair(**overrides):
    gates = GateTimers()
    return _engine(False, gates, **overrides), _engine(True, gates, **overrides)


def _ticks(rows, t0=T0):
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), bid, ask) for s, bid, ask in rows],
        columns=["time", "bid", "ask"],
    )


def _trend_rows(n_hours=6, step_min=1, start=1.1000, drift_per_min=-0.00005,
                spread=2 * PIP, t_offset=0):
    """Monotonic one-directional decline, 1 tick/minute - drives a long
    grid's floating deep underwater (a genuine hang) while its short side
    profits, without ever letting a wide TP catch up."""
    rows = []
    price = start
    t = t_offset
    for _ in range(n_hours * 60 // step_min):
        price += drift_per_min * step_min
        rows.append((t, float(price), float(price + spread)))
        t += step_min * 60
    return rows


def _calm_rows(n_hours=6, step_min=1, start=1.3000, amp=3 * PIP, spread=2 * PIP, seed=1):
    """Narrow random walk - both sides open/close small cycles quickly
    against a small take_proffit, no sustained hang either direction."""
    rng = np.random.default_rng(seed)
    steps = rng.integers(-1, 2, size=n_hours * 60 // step_min) * amp
    bids = start + np.cumsum(steps)
    rows = []
    t = 0
    for b in bids:
        rows.append((t, float(b), float(b + spread)))
        t += step_min * 60
    return rows


def _build_basket(exclude=None):
    """The leave-one-out factory: FRESH engines every call (required -
    engines are stateful and each combination needs its own run), one
    trending "bad" leg + two calm legs."""
    exclude = exclude or set()
    legs = []
    if "BAD" not in exclude:
        se, le = _pair(lots=1.0, grid_step=10, take_proffit=1000, max_open_orders=6)
        legs.append(PortfolioLeg("BAD", se, le, _ticks(_trend_rows())))
    if "CALM1" not in exclude:
        se, le = _pair(lots=0.02, grid_step=16, take_proffit=8, max_open_orders=5)
        legs.append(PortfolioLeg("CALM1", se, le, _ticks(_calm_rows(seed=1, start=1.3000))))
    if "CALM2" not in exclude:
        se, le = _pair(lots=0.02, grid_step=16, take_proffit=8, max_open_orders=5)
        legs.append(PortfolioLeg("CALM2", se, le, _ticks(_calm_rows(seed=2, start=1.5000))))
    return legs


def test_leave_one_out_identifies_black_sheep():
    out = basket_leave_one_out(_build_basket, deposit=DEPOSIT)

    assert out["symbols"] == ["BAD", "CALM1", "CALM2"]
    assert out["full_seismo_score"] > 50.0  # the trending leg's hang dominates

    by_symbol = {r["symbol"]: r for r in out["removals"]}
    # removing the trending leg is the biggest, and only positive, gain
    assert out["black_sheep"] == "BAD"
    assert by_symbol["BAD"]["improvement"] > 30.0
    assert by_symbol["BAD"]["improvement"] == out["removals"][0]["improvement"]
    # removing a calm leg does NOT help - it just concentrates the
    # remaining basket's cycles into fewer legs (no comparable hang to
    # remove), so it must rank strictly behind the real black sheep
    assert by_symbol["CALM1"]["improvement"] < by_symbol["BAD"]["improvement"]
    assert by_symbol["CALM2"]["improvement"] < by_symbol["BAD"]["improvement"]

    # cross-check against a direct joint_seismo_score() call on the same
    # full basket - basket_leave_one_out must not silently transform scores
    full_legs = _build_basket()
    full_results = run_portfolio(full_legs, deposit=DEPOSIT)
    direct = joint_seismo_score(full_legs, full_results, DEPOSIT)
    assert direct["seismo_score"] == out["full_seismo_score"]
    assert direct["hang_depth_max"] > 0.5  # the trending leg's long side dove deep
    assert direct["masked_hang_frac"] > 0.0  # ... while its short side kept earning


def test_joint_cycles_pools_every_leg():
    legs = _build_basket()
    results = run_portfolio(legs, deposit=DEPOSIT)
    pooled = joint_cycles(results)
    assert len(pooled) == sum(len(sc) + len(lc) for sc, lc in results)
    assert pooled  # the calm legs alone guarantee several closed TP cycles


def test_needs_at_least_two_legs():
    import pytest

    with pytest.raises(ValueError):
        basket_leave_one_out(lambda exclude: _build_basket({"CALM1", "CALM2"}))


def test_dd_episode_correlation_distinguishes_concurrent_from_staggered():
    gates_a, gates_b, gates_c = GateTimers(), GateTimers(), GateTimers()
    concurrent_1 = PortfolioLeg(
        "C1", *_pair(lots=1.0, grid_step=10, take_proffit=1000, max_open_orders=6),
        _ticks(_trend_rows()))
    concurrent_2 = PortfolioLeg(
        "C2", *_pair(lots=1.0, grid_step=10, take_proffit=1000, max_open_orders=6),
        _ticks(_trend_rows()))
    # same trend shape, six hours LATER - hangs on its own schedule
    staggered = PortfolioLeg(
        "LATE", *_pair(lots=1.0, grid_step=10, take_proffit=1000, max_open_orders=6),
        _ticks(_trend_rows(t_offset=6 * 3600)))

    legs = [concurrent_1, concurrent_2, staggered]
    run_portfolio(legs, deposit=DEPOSIT)
    corr = dd_episode_correlation(legs, DEPOSIT)

    assert corr["pairwise_jaccard"]["C1/C2"] == 1.0  # identical hang windows
    assert corr["pairwise_jaccard"]["C1/LATE"] == 0.0  # never hang at the same hour
    assert corr["pairwise_jaccard"]["C2/LATE"] == 0.0
    assert corr["hang_hours_concurrent_2plus"] > 0
    assert corr["concurrent_frac_of_hanging_hours"] > 0.0
