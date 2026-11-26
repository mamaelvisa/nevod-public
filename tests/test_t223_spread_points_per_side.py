# -*- coding: utf-8 -*-
"""T-223 (07.09.2026): spread_points may be SHARED between the two sides of
an interleaved pair only while the spread pad/force pipeline is identical.

share_prepared_arrays() used to hand the short side's spread_points to the
long side on equal point_size alone. But _prepare_run recomputes
spread_points from the PADDED bid/ask arrays whenever spread_pad_pips > 0 or
force_max_spread is set (tick_core._prepare_run), and both are PER-SIDE
settings - so a pair with different pads had the long side reading the short
side's spread out of every gate check, add trigger and pending-bracket
refresh. Not live for the pad-0 champions, but exactly the "the broker never
does this" class CLAUDE.md forbids: the long side traded a spread that was
never quoted to it.

These tests pin both halves of the new condition: different pads -> separate
arrays with the pad actually visible in each; equal pads (pad 0 included, the
determinism reference path) -> still literally the same object, so nothing
about the champions' runs moved.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine, share_prepared_arrays

PIP = 0.0001
POINT = 0.00001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-03-03 08:00:00")


def _settings(pad: float = 0.0, force: bool = False, max_spread: int = 30):
    return EngineSettings(
        lots=0.1, grid_step=10, take_proffit=15, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
        mult_stop=0, max_lot=0.0, max_open_orders=15, vol_candle_max_size=0,
        max_spread=max_spread, max_spread_stop_trading_timing=30,
        spread_pad_pips=pad, force_max_spread=force)


def _tape(n: int = 4_000) -> pd.DataFrame:
    """Deterministic drifting tape with a REAL spread of 2.0 pips (20 points)
    - well below the 30-point max_spread, so a pad is what pushes any side
    over the gate."""
    rng = np.random.default_rng(223)
    mid = 1.1000 + np.cumsum(rng.normal(0.0, 0.2 * PIP, n))
    half = 1.0 * PIP
    return pd.DataFrame({
        "time": T0 + pd.to_timedelta(np.arange(n) * 30, unit="s"),
        "bid": mid - half,
        "ask": mid + half,
    })


def _engine(pad: float = 0.0, force: bool = False, is_buy: bool = True,
            max_spread: int = 30) -> TickGridEngine:
    return TickGridEngine(
        _settings(pad, force, max_spread), pip_size=PIP, contract_size=CONTRACT,
        is_buy=is_buy, point_size=POINT)


def _prepared_pair(short_pad: float, long_pad: float, *,
                   short_force: bool = False, long_force: bool = False,
                   max_spread: int = 30):
    ticks = _tape()
    short = _engine(short_pad, short_force, is_buy=False, max_spread=max_spread)
    long = _engine(long_pad, long_force, is_buy=True, max_spread=max_spread)
    short._prepare_run(ticks)
    long._prepare_run(ticks)
    share_prepared_arrays(short, long)
    return short, long


# --------------------------------------------------------------------------
# the bug: different padding per side


def test_different_pad_gives_each_side_its_own_spread_points():
    """The long side pads by 4 pips, the short side does not. Before T-223
    the long side ended up holding the SHORT side's 20-point array."""
    short, long = _prepared_pair(short_pad=0.0, long_pad=4.0)

    assert short._rt_spread_points is not long._rt_spread_points
    assert not np.array_equal(short._rt_spread_points, long._rt_spread_points)

    # real spread 2.0 pips = 20 points; +4.0 pips of pad = 60 points
    assert np.all(short._rt_spread_points == 20.0)
    assert np.all(long._rt_spread_points == 60.0)

    # the pipeline identity the sharing decision is made on differs too
    assert short._rt_spread_prep_key != long._rt_spread_prep_key


def test_different_pad_lands_on_opposite_sides_of_the_spread_gate():
    """Not just the array - the number the gate compares. The gate threshold
    is max_spread * bit_mult points (tick_core.py:1121), so max_spread 4 on a
    5-digit quote is 40 points: the unpadded side (20) is under it on every
    tick, the 4-pip padded side (60) is over it on every tick. Under the old
    sharing both sides would have read 20 and the padded side would never
    have tripped."""
    short, long = _prepared_pair(short_pad=0.0, long_pad=4.0, max_spread=4)
    thr = 4 * short._bit_mult
    assert thr == 40
    assert short._rt_spread_points.max() <= thr
    assert long._rt_spread_points.min() > thr


def test_pad_on_the_short_side_only():
    """Direction matters: share_prepared_arrays copies short -> long, so the
    pad-on-short case used to CORRUPT the unpadded long side (it inherited a
    widened spread that its own settings never asked for)."""
    short, long = _prepared_pair(short_pad=4.0, long_pad=0.0)
    assert np.all(short._rt_spread_points == 60.0)
    assert np.all(long._rt_spread_points == 20.0)


def test_force_max_spread_on_one_side_only():
    """force_max_spread is the second input of the same recompute: it widens
    every tick at or below the ceiling up to EXACTLY max_spread * bit_mult
    points. Same per-side rule."""
    short, long = _prepared_pair(short_pad=0.0, long_pad=0.0, long_force=True,
                                 max_spread=30)
    assert short._rt_spread_points is not long._rt_spread_points
    assert np.all(short._rt_spread_points == 20.0)
    # bit_mult is 10 on a 5-digit quote -> ceiling 30 * 10 = 300 points
    assert np.all(long._rt_spread_points == 30.0 * long._bit_mult)


def test_equal_pads_still_share_one_array():
    """Both sides padded the SAME way: the arrays are bit-identical by
    construction, so the memory-saving share stays (that is the whole point
    of share_prepared_arrays - ~3GB per pair on 100M-tick windows)."""
    short, long = _prepared_pair(short_pad=4.0, long_pad=4.0)
    assert long._rt_spread_points is short._rt_spread_points
    assert np.all(long._rt_spread_points == 60.0)


def test_pad_zero_both_sides_shares_exactly_as_before():
    """The champions' case and the determinism reference path: pad 0, force
    off on both sides -> the same object, no behaviour change."""
    short, long = _prepared_pair(short_pad=0.0, long_pad=0.0)
    assert long._rt_spread_points is short._rt_spread_points


def test_pad_zero_key_is_insensitive_to_max_spread():
    """A side that never entered the pad pipeline read the RAW tape, so its
    key must not carry max_spread/pip_size - otherwise two ordinary sides
    with different MaxSpread rows (perfectly normal in a .set) would stop
    sharing and the 3GB saving would quietly evaporate."""
    ticks = _tape()
    short = _engine(0.0, False, is_buy=False, max_spread=20)
    long = _engine(0.0, False, is_buy=True, max_spread=90)
    short._prepare_run(ticks)
    long._prepare_run(ticks)
    share_prepared_arrays(short, long)
    assert short._rt_spread_prep_key == long._rt_spread_prep_key
    assert long._rt_spread_points is short._rt_spread_points


def test_different_point_size_still_refuses_to_share():
    """The pre-existing half of the condition is untouched."""
    ticks = _tape()
    short = _engine(0.0, False, is_buy=False)
    long = TickGridEngine(_settings(), pip_size=PIP, contract_size=CONTRACT,
                          is_buy=True, point_size=PIP)
    short._prepare_run(ticks)
    long._prepare_run(ticks)
    share_prepared_arrays(short, long)
    assert long._rt_spread_points is not short._rt_spread_points


def test_unprepared_engine_never_inherits_an_array():
    """An engine whose arrays came from somewhere other than _prepare_run
    (live/feed.py publishes them directly) carries no key and must not be
    handed another side's spread by accident."""
    ticks = _tape()
    short = _engine(0.0, False, is_buy=False)
    short._prepare_run(ticks)
    long = _engine(0.0, False, is_buy=True)
    long._rt_spread_points = np.full(len(ticks), 20.0)
    own = long._rt_spread_points
    share_prepared_arrays(short, long)
    assert long._rt_spread_points is own


@pytest.mark.parametrize("pads", [(0.0, 2.0), (2.0, 0.0), (1.0, 3.0)])
def test_run_interleaved_keeps_the_pads_apart(pads):
    """End to end through the real driver: run_interleaved calls
    share_prepared_arrays itself, and after the run each side must still be
    holding the spread its OWN settings produced."""
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers, run_interleaved

    ticks = _tape(1_500)
    gates = GateTimers()

    def mk(pad, is_buy):
        return TickGridEngine(
            _settings(pad), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
            point_size=POINT, shared_gates=gates,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))

    short, long = mk(pads[0], False), mk(pads[1], True)
    run_interleaved(short, long, ticks, deposit=10_000.0)

    expected_short = 20.0 + pads[0] * (PIP / POINT)
    expected_long = 20.0 + pads[1] * (PIP / POINT)
    assert np.all(short._rt_spread_points == expected_short)
    assert np.all(long._rt_spread_points == expected_long)
