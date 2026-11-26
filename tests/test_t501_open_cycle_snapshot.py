# -*- coding: utf-8 -*-
"""T-501 item 3: the OPEN-cycle snapshot must carry the chunks realized INSIDE the cycle.

THE IDENTITY. Every engine result, whether its last cycle is still open or closed:

    sum(c.profit for c in cycles) == realized_total
                                     + floating of the LIVE orders at the last processed tick
                                     + accrued swap/commission of those live orders

realized_total already holds every MID-cycle realization at the instant it happened - a fuse
bracket (_process_fuse_closes), the T-351 partial exit and the forced close (_force_close_order),
the account-guard bite (bite_worst_order) - and _close_all / _close_remnant_cycle fold the same
chunks into the cycle record through _fuse_realized / _fuse_closed_count. _open_cycle_snapshot
did NOT: a cycle still open at the end of the data reported its live orders only, so
report.compute_metrics' net_profit_liquidation (= net_profit + the open snapshots' profit) lost
the chunks with it. Measured on real ticks 30.09.2026 (FINDINGS T-496.1, docs/tasks.yaml T-501):
-10.15 / -13.08 / -12.35 on 1-, 2-, 3-month AUDCAD pe_at5_n1_tp0 windows, -3.2..-3.7 percent
of |net_profit_liquidation|.

Four paths feed _fuse_realized; each test below drives ONE of them and asserts the identity on
a result whose LAST cycle is open. Two controls pin the other half - closed cycles, and an open
cycle WITHOUT chunks, satisfy the identity on the old code too - so a red test here is the
missing chunk and nothing else. The expected value is computed here from the engine's public
pieces (realized_total, orders, the tape's last tick, engine/costs.order_cost_usd), never from
the function under test. Hermetic: synthetic ticks, no tick_cache, no MT5.

Marked guard like tests/test_t349_bite_records_margin.py and
tests/test_t481_truncation_floor_engine.py: it guards the money metric every judge reads
(objective.py, passport_objective.py read net_profit_liquidation), and it runs in about a second.
"""
import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.costs import CommissionSettings, SwapSettings, order_cost_usd
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import (
    AccountGuards, GateTimers, TickGridEngine, run_interleaved)

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-06 00:00:00")      # Monday
TOL = 1e-6


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15,
                vol_candle_max_size=0, max_spread=30,
                max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy=True, gates=None, costs=False, **overrides):
    kw = {}
    if costs:
        # the recipe's own cost model, so the accrued-cost term of the identity is live
        kw["swap_settings"] = SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.85)
        kw["commission_settings"] = CommissionSettings(percent_of_notional=0.001)
    return TickGridEngine(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
                          is_buy=is_buy, shared_gates=gates,
                          delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), **kw)


def _tape(down=900, flat=400, up=600, step_pips=0.25):
    """A smooth fall, a shelf, a recovery - 30 s per tick, 2-pip spread. The default
    shape is tests/test_t351_partial_exit.py's: the price ends 75 pips below the start,
    the ladder gets deep, and the basket never reaches its take - the last cycle is OPEN."""
    rows, sec, px = [], 0, 1.1000
    for _ in range(down):
        px -= step_pips * PIP
        rows.append((sec, px)); sec += 30
    for _ in range(flat):
        rows.append((sec, px)); sec += 30
    for _ in range(up):
        px += step_pips * PIP
        rows.append((sec, px)); sec += 30
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=s), b, b + 2 * PIP) for s, b in rows],
        columns=["time", "bid", "ask"])


def _live_value(eng):
    """Floating plus accrued costs of the LIVE orders at the last processed tick -
    the same two terms _close_all would realize there, computed independently of
    _open_cycle_snapshot."""
    t = eng._rt_times[-1]
    p = eng._rt_bids[-1] if eng.is_buy else eng._rt_asks[-1]
    value = 0.0
    for o in eng.orders:
        value += ((p - o.open_price) if eng.is_buy else (o.open_price - p)) * eng.contract_size * o.lot
        if eng.swap_settings is not None or eng.commission_settings is not None:
            value += order_cost_usd(
                o.open_time, t, o.open_price, p, o.lot, eng.is_buy,
                eng.point_size, eng.contract_size, eng.swap_settings, eng.commission_settings,
                open_contract_size=eng._entry_contract_size(o), swap_rate_at=eng._swap_rate_at,
                round_to_cents=eng.settings.round_costs_to_cents,
            )
    return value


def _gap(eng, cycles):
    """sum(cycle profits) minus the account's liquidation value. Zero when the books agree;
    on the old code exactly -_fuse_realized of the open cycle."""
    return sum(c.profit for c in cycles) - (eng.realized_total + _live_value(eng))


def _drive(eng, tape):
    """run() without _finish_run: builds the basket and leaves it LIVE, so a test can
    realize a chunk between two phases at exactly the place the engine's own callers do
    (the guard prelude, the stop-out sweep), then let run(resume=True) finish the life
    with the end-of-data snapshot."""
    eng._prepare_run(tape)
    i, n = 0, eng._rt_n
    while i < n:
        i = eng._step_tick(i)


def _assert_open_with_chunks(eng, cycles, what):
    last = cycles[-1]
    assert not last.closed, "%s: the last cycle is not open - the fixture does not load the path" % what
    assert eng._fuse_closed_count > 0 and eng._fuse_realized != 0.0, (
        "%s: no chunk was realized inside the open cycle" % what)
    gap = _gap(eng, cycles)
    assert abs(gap) < TOL, (
        "%s: sum(cycle profits) - (realized_total + live value) = %.2f "
        "(the open cycle's _fuse_realized is %.2f, %d chunk(s)) - the open snapshot lost them"
        % (what, gap, eng._fuse_realized, eng._fuse_closed_count))
    assert last.levels == len(eng.orders) + eng._fuse_closed_count, (
        "%s: snapshot levels %d, live %d + realized %d - the depth of the open cycle is "
        "counted differently from _close_all's" % (what, last.levels, len(eng.orders),
                                                    eng._fuse_closed_count))


# --- controls: without a mid-cycle chunk the identity holds on any code -----------------

def test_control_closed_cycles_and_a_chunkless_open_tail_hold_the_identity():
    eng = _engine()
    cycles = eng.run(_tape(down=300, flat=100, up=900))   # -75 pips, then +225: takes hit
    assert any(c.closed for c in cycles), "control tape closed no cycle - nothing to compare"
    assert eng._fuse_closed_count == 0
    assert abs(_gap(eng, cycles)) < TOL


def test_control_open_cycle_without_chunks_holds_the_identity():
    eng = _engine(costs=True)
    cycles = eng.run(_tape(down=600, flat=100, up=0))
    assert not cycles[-1].closed and eng._fuse_closed_count == 0
    assert abs(_gap(eng, cycles)) < TOL


# --- path 1: the T-351 partial exit, through run() -------------------------------------

def test_partial_exit_chunk_is_in_the_open_snapshot():
    eng = _engine(partial_exit_close_deepest=2, partial_exit_at_level=5)
    cycles = eng.run(_tape())
    assert eng._partial_exit_count > 0, "the lever did not fire - the tape does not load the path"
    _assert_open_with_chunks(eng, cycles, "partial exit")


# --- path 2: the account-guard bite, through run_interleaved ---------------------------

def test_guard_bite_chunk_is_in_the_open_snapshot():
    # 7.5 hours of fall; dd% >= 1 within the first two hours, the bite interval of 4 h
    # lets the guard bite the long side exactly once before the tape ends
    tape = _tape(down=900, flat=0, up=0)
    gates = GateTimers()
    short = _engine(is_buy=False, gates=gates)
    long = _engine(is_buy=True, gates=gates)
    guards = AccountGuards(bite_by_drawdown_percent=1.0, bite_interval_sec=4 * 3600)
    s_cycles, l_cycles = run_interleaved(short, long, tape, account_guards=guards,
                                         deposit=10_000.0, stop_out_level_percent=50.0)
    assert long._fuse_closed_count == 1, (
        "the bite fired %d times, the fixture wants exactly one" % long._fuse_closed_count)
    _assert_open_with_chunks(long, l_cycles, "guard bite")
    # the side that only ever closed by take keeps the identity as well
    assert abs(_gap(short, s_cycles)) < TOL


# --- path 3: the fuse bracket of an op_stop rung (terminal-side close) -----------------

def test_fuse_bracket_chunk_is_in_the_open_snapshot():
    tape = _tape(down=300, flat=200, up=0)
    head, tail = tape.iloc[:300].copy(), tape.iloc[300:].copy()
    eng = _engine(costs=True)
    _drive(eng, head)
    assert len(eng.orders) >= 3, "the head did not build a ladder"
    victim = eng.orders[-1]
    t = head["time"].values[-1]
    px = round(victim.open_price - 2 * PIP, 5)
    victim.fuse_tp = px          # the bracket the terminal closes this rung at on its own
    assert eng._process_fuse_closes(t, px) is True
    cycles = eng.run(tail, resume=True)
    _assert_open_with_chunks(eng, cycles, "fuse bracket")


# --- path 4: a forced close of one position, and the T-465 deal twin -------------------

def test_forced_close_chunk_is_in_the_open_snapshot_and_its_deal_twin():
    tape = _tape(down=300, flat=200, up=0)
    head, tail = tape.iloc[:300].copy(), tape.iloc[300:].copy()
    eng = _engine()
    # T-465: the per-deal twin wired at a constant contract - deal money equals static
    # money, so the twin must land on the very same number, chunk included
    eng._deal_rate_at = lambda when: CONTRACT
    _drive(eng, head)
    victim = eng.orders[-1]
    t = head["time"].values[-1]
    p = float(head["bid"].values[-1])
    chunk = eng._force_close_order(victim, t, p, reason="stop_out")
    assert chunk != 0.0
    cycles = eng.run(tail, resume=True)
    _assert_open_with_chunks(eng, cycles, "forced close")
    last = cycles[-1]
    assert last.profit_deal is not None and abs(last.profit_deal - last.profit) < TOL, (
        "profit_deal %r against profit %.2f - the deal twin does not carry the chunk"
        % (last.profit_deal, last.profit))
