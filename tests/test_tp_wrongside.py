# -*- coding: utf-8 -*-
"""T-107: the [Invalid stops] wrong-side TP machinery, and its named limit.

The EA's ORDER-attached take-profit can go stale: the server refuses a modify
whose new TP sits on the wrong SIDE of the market (for a sell, TP >= ask) -
[Invalid stops] even on a symbol with stops_level=0, because this is a side
check, not a distance check. The EA then closes the basket ITSELF, at market,
one tick later (is_need_close_orders() + timer).

The engine models this for the ADD-LEVEL path (task #105, GBPJPY): a basket
mutation recomputes the TP, _settle_after_mutation() notices the fresh level
already sits past the market and arms a three-stage machine
(_tp_invalid_stage) that closes at MARKET two ticks later with the same-tick
reopen suppressed. That machine had NO tests until 2026-08-19; the contract
tests below pin it.

THE NAMED LIMIT (ENGINE_PARITY, the [Invalid stops] row): the SAME rejection
fires on a CT-TIMER TP re-set with no mutation at all - measured on EURUSD
2025.04.30 23:01:06, six refused modifies 1.13250 -> 1.13260 with ask at
1.13258, EA market-close at 1.13257, while python (whose TP line is virtual
and always fresh) crossed at its own tick price 1.13259 twenty-two seconds
earlier. That path is DELIBERATELY not modelled: the cost is 2 points on 0.02
lots (0.04 USD) once per five-month reference pass, and porting it means
making the order TP stale between ct ticks - perturbing crossing mechanics
that currently match the tester 135/135 baskets with exact entry prices.
These tests do NOT assert tester behaviour on that path; they pin the
engine's CURRENT behaviour so any future modelling of the race is a conscious
rewrite of this file, not an accident.
"""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _engine(**overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
        max_spread=5,
    )
    base.update(overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT,
        is_buy=False,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), bid, ask) for i, (bid, ask) in enumerate(rows)],
        columns=["time", "bid", "ask"],
    )


def test_tp_and_hit_contract_m1_detects_m2_closes():
    """The three-stage contract: stage 2 (armed) -> first evaluation only
    re-detects (the EA's is_need_close_orders() arms its close timer, does
    not close) -> second evaluation closes UNCONDITIONALLY (the EA's timer
    fires without re-checking price) with the same-tick reopen suppressed."""
    eng = _engine()
    eng.run(_ticks([(1.0999, 1.1001)]))          # one sell knee open
    assert len(eng.orders) == 1

    eng._tp_invalid_stage = 2                    # as _settle_after_mutation arms it
    tp, hit = eng._tp_and_hit(2.0)               # price argument irrelevant at M+1
    assert hit is False and eng._tp_invalid_stage == 1

    tp, hit = eng._tp_and_hit(2.0)               # M+2: closes regardless of price
    assert hit is True and eng._tp_invalid_stage == 0
    assert eng._suppress_reopen_once is True


def test_settle_after_mutation_arms_only_past_market():
    """_settle_after_mutation arms the machine ONLY when the freshly
    recomputed TP already sits past the market - the overwhelming majority
    of adds recompute a TP away from price and must stay a no-op."""
    eng = _engine()
    eng.run(_ticks([(1.0999, 1.1001)]))
    tp = eng._tp_price(1.1001)                   # sell TP sits below market

    eng._settle_after_mutation(tp + 10 * PIP)    # market well above TP: normal
    assert eng._tp_invalid_stage == 0

    eng._settle_after_mutation(tp - 1 * PIP)     # market BELOW the sell TP:
    assert eng._tp_invalid_stage == 2            # wrong side -> armed


def test_current_behaviour_fresh_line_crosses_at_tick_price():
    """The advertised divergence itself, pinned as CURRENT behaviour: with no
    mutation, the engine's virtual TP line is always fresh and a crossing
    tick closes at the TICK's market price on the crossing tick - it does
    NOT model the stale order-TP race (refused modify + EA market close one
    tick later). If this test starts failing because someone modelled the
    race, rewrite this file and the ENGINE_PARITY row together."""
    eng = _engine()
    # sell knee 1 at bid 1.1000 -> static TP = wavg - 50 pips = 1.0950
    rows = [(1.0999, 1.1001),
            (1.0960, 1.0962),      # approaching, no cross (ask > 1.0950)
            (1.0946, 1.0948)]      # ask 1.0948 <= 1.0950: crossing tick
    cycles = eng.run(_ticks(rows))
    closed = [c for c in cycles if c.closed]
    assert len(closed) == 1
    assert closed[0].close_reason == "tp"
    # GridCycleResult carries no close_price - the fill price is pinned via
    # PROFIT: sell 0.01 entered at bid 1.0999, so a fill at the crossing
    # TICK's ask (1.0948) yields (1.0999 - 1.0948) * 1000 = 5.10, while a
    # clamped-to-line fill (1.0950) would yield 4.90. And the close lands ON
    # the crossing tick - no refused-modify delay.
    assert closed[0].profit == pytest.approx(5.10, abs=1e-6)
    assert pd.Timestamp(closed[0].close_time) == T0 + pd.Timedelta(seconds=2)
