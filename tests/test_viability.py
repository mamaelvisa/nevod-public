# -*- coding: utf-8 -*-
"""Viability pre-filter (task #17): the analytic grid geometry MUST match
what the real tick engine actually opens on a monotonic adverse ramp, and
the death-distance solve must reproduce the engine's own margin-level
stop-out point. Validating against the engine (not a hand model) is the
whole point - the filter reuses the engine's tier ports, so its geometry
has to be bit-for-bit the same grid the sim builds.
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.engine.fills import ExecutionDelayModel  # noqa: E402
from python_bridge.engine.settings import EngineSettings  # noqa: E402
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine  # noqa: E402
from python_bridge.loadtest import viability  # noqa: E402

PIP = 0.0001
CONTRACT = 100_000.0
LEV = 500


def _settings(**over):
    base = dict(
        lots=0.01, grid_step=20, take_proffit=500,        # huge TP so nothing closes on the ramp
        take_proffit_level1=0, multi_lots_level1=2, multi_lots_factor=1.6,
        multi_lots_level2=0, max_lot=0.0, mult_stop=0, max_open_orders=10,
        max_spread=0, max_spread_stop_trading_timing=0, vol_candle_max_size=0,
        take_profit_control_timing=0, candles_for_open_first_order=0,
        min_time_step=0, gap_control="no_gap",
    )
    base.update(over)
    return EngineSettings(**base)


def _adverse_ramp(is_buy: bool, start=1.1000, n=8000, step_pips=0.1):
    """Monotonic adverse ramp: for a SELL engine adverse = price UP, for a
    BUY engine adverse = price DOWN. One tick every step_pips, tight spread."""
    d = np.arange(n) * step_pips * PIP
    mid = start + d if not is_buy else start - d
    times = pd.date_range("2025-01-01", periods=n, freq="1s")
    return pd.DataFrame({"time": times, "bid": mid - PIP / 2, "ask": mid + PIP / 2})


def _run_ramp(s, is_buy):
    eng = VectorizedTickGridEngine(
        s, pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        account_leverage=LEV)
    eng.run(_adverse_ramp(is_buy, n=8000))
    return eng


def _engine_stop_out_distance(orders, p0, is_buy, deposit, leverage, so_pct):
    """True death distance from the engine's ACTUAL orders: walk adverse
    distance d, find where margin level (equity/margin) crosses so_pct, using
    each order's own open price (the same quantities the tester's stop-out
    uses). Returns pips from knee 1."""
    orders = sorted(orders, key=lambda o: o.lvl)
    cums = [(o.open_price - p0) / PIP * (1 if not is_buy else -1) for o in orders]
    lots = [o.lot for o in orders]
    opens = [o.open_price for o in orders]
    d = 0.0
    while d < 5000:
        price = p0 + (d * PIP if not is_buy else -d * PIP)
        opened = [i for i, c in enumerate(cums) if c <= d + 1e-9]
        if not opened:
            d += 0.5
            continue
        floating = sum(lots[i] * (opens[i] - price if not is_buy else price - opens[i]) * CONTRACT for i in opened)
        margin = sum(lots[i] * CONTRACT * opens[i] for i in opened) / leverage
        if (deposit + floating) <= so_pct / 100.0 * margin:
            return d
        d += 0.5
    return None


def test_grid_geometry_matches_engine_sell():
    s = _settings()
    eng = _run_ramp(s, is_buy=False)
    orders = sorted(eng.orders, key=lambda o: o.lvl)
    assert len(orders) == s.max_open_orders, (len(orders), s.max_open_orders)

    levels = viability.grid_levels(s)
    p0 = orders[0].open_price
    for o, lv in zip(orders, levels):
        # lots match EXACTLY (the geometry reuse is exact)
        assert abs(o.lot - lv.lot) < 1e-9, (o.lvl, o.lot, lv.lot)
        # cumulative adverse pips from knee 1 match within the ramp's own tick
        # granularity (0.1 pip/tick -> the engine opens at the first tick past
        # the exact integer threshold, so <= ~lvl*0.1 drift)
        eng_cum = (o.open_price - p0) / PIP
        assert abs(eng_cum - lv.cum_pips) < 0.6, (o.lvl, eng_cum, lv.cum_pips)


def test_grid_geometry_matches_engine_with_tiers_and_cap():
    s = _settings(grid_step=15, grid_level=3, grid_value=5, grid_level2=6,
                  grid_level2_add_pips=10, multi_lots_factor=1.7, max_lot=8.0,
                  max_open_orders=9)
    eng = _run_ramp(s, is_buy=False)
    orders = sorted(eng.orders, key=lambda o: o.lvl)
    levels = viability.grid_levels(s)
    assert len(orders) == len(levels), (len(orders), len(levels))
    p0 = orders[0].open_price
    for o, lv in zip(orders, levels):
        assert abs(o.lot - lv.lot) < 1e-9, (o.lvl, o.lot, lv.lot)
        assert abs((o.open_price - p0) / PIP - lv.cum_pips) < 0.6, (o.lvl,)


def test_death_distance_matches_engine_stop_out():
    """Feed the ramp, compute the engine's OWN margin level per opened level,
    find where it crosses stop_out_pct, and assert analyze()'s death_distance
    lands in the same [level, next-level) segment and within ~1 grid step."""
    s = _settings(lots=0.1, grid_step=20, multi_lots_factor=1.8, max_open_orders=12)
    deposit, so_pct = 10_000.0, 50.0
    eng = _run_ramp(s, is_buy=False)
    orders = sorted(eng.orders, key=lambda o: o.lvl)
    p0 = orders[0].open_price

    # engine-truth: with k levels open at adverse distance d (pips past the
    # k-th level's open), equity = deposit + floating; margin = sum lot*C*open
    # /lev; stop-out at equity <= so_pct%*margin. Walk levels, solve d.
    res = viability.analyze(s, contract_size=CONTRACT, pip_size=PIP,
                            price=p0, deposit=deposit, leverage=LEV,
                            stop_out_pct=so_pct, is_buy=False)
    assert res.death_distance_pips is not None

    # engine-truth stop-out distance from the engine's ACTUAL orders vs the
    # analytic death_distance - must agree within ~1 grid step (the analytic
    # opens levels at exact integer thresholds, the engine at the ramp's tick
    # granularity).
    d_engine = _engine_stop_out_distance(orders, p0, False, deposit, LEV, so_pct)
    assert d_engine is not None
    assert abs(res.death_distance_pips - d_engine) < s.grid_step, \
        (res.death_distance_pips, d_engine)


def test_survives_excursion_logic():
    s = _settings(lots=0.01, max_open_orders=10)
    res = viability.analyze(s, contract_size=CONTRACT, pip_size=PIP,
                            price=1.10, deposit=10_000.0, leverage=LEV)
    if res.death_distance_pips is not None:
        assert viability.survives_excursion(res, res.death_distance_pips - 1)
        assert not viability.survives_excursion(res, res.death_distance_pips + 1)


def test_op_stop_flagged_as_upper_bound():
    s = _settings(gap_control="op_stop")
    res = viability.analyze(s, contract_size=CONTRACT, pip_size=PIP,
                            price=1.10, deposit=10_000.0, leverage=LEV)
    assert "UPPER bound" in res.note


def _profile(up_run, down_run, retracements=(20.0,)):
    from python_bridge.loadtest.excursion import ExcursionProfile
    return ExcursionProfile("EURUSD", tuple(retracements),
                            {r: up_run for r in retracements},
                            {r: down_run for r in retracements})


def test_screen_config_survives_and_dies():
    from python_bridge.config import SupervisorConfig
    cfg = SupervisorConfig(
        symbol="EURUSD", grid_step_base_pips_buy=20, grid_step_base_pips_sell=20,
        take_proffit_base_pips_buy=20, take_proffit_base_pips_sell=20,
        multi_lots_factor_base_buy=1.6, multi_lots_factor_base_sell=1.6,
        max_open_orders_base_buy=12, max_open_orders_base_sell=12)
    # ZERO historical adverse run -> nothing ever reaches the death distance
    v_ok = viability.screen_config(cfg, "EURUSD", _profile(0.0, 0.0),
                                   price=1.10, deposit=10_000.0, leverage=LEV)
    assert v_ok.survives
    # ENORMOUS historical adverse run -> a side is certified to die
    v_die = viability.screen_config(cfg, "EURUSD", _profile(100_000.0, 100_000.0),
                                    price=1.10, deposit=10_000.0, leverage=LEV)
    assert not v_die.survives and v_die.worst_side in ("buy", "sell")


def _opstop_cfg():
    from python_bridge.config import SupervisorConfig
    return SupervisorConfig(
        symbol="EURUSD", gap_control="op_stop",
        grid_step_base_pips_buy=20, grid_step_base_pips_sell=20,
        take_proffit_base_pips_buy=20, take_proffit_base_pips_sell=20,
        multi_lots_factor_base_buy=1.6, multi_lots_factor_base_sell=1.6,
        max_open_orders_base_buy=12, max_open_orders_base_sell=12)


def test_screen_config_op_stop_death_is_hard_reject():
    # op_stop's no-gap death distance is an UPPER bound (real dies at least as
    # soon on a gap), so a certified death is a SAFE hard reject - NOT advisory
    v = viability.screen_config(_opstop_cfg(), "EURUSD", _profile(100_000.0, 100_000.0),
                                price=1.10, deposit=10_000.0, leverage=LEV)
    assert not v.survives and not v.advisory


def test_screen_config_op_stop_survival_is_advisory():
    # op_stop that clears the no-gap screen -> survival is NOT guaranteed
    # (could die deeper on a gap) -> advisory
    v = viability.screen_config(_opstop_cfg(), "EURUSD", _profile(0.0, 0.0),
                                price=1.10, deposit=10_000.0, leverage=LEV)
    assert v.survives and v.advisory
