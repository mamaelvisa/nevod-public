"""Speed step 2B: the fast engine's piecewise-analytic floating curve
(engine/floating_segments.py) must be BIT-IDENTICAL to the dense per-tick
curve - both through the compatibility property (materialize) and through
ffill_values(), which must reproduce stop_out.forward_fill_series()
exactly, including duplicate-timestamp blocks and delay-model gaps."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.floating_segments import FloatingSegments
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.stop_out import forward_fill_series
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP_SIZE = 0.0001
CONTRACT_SIZE = 100_000.0


def _random_walk_ticks(n=4000, seed=7, start=1.1000, vol=0.00004, dup_every=0):
    rng = np.random.default_rng(seed)
    mid = start + rng.normal(0, vol, n).cumsum()
    spread = 0.00002
    times = pd.date_range("2025-01-01", periods=n, freq="500ms").to_numpy()
    if dup_every:
        # collapse every k-th timestamp onto its predecessor to exercise the
        # duplicate-timestamp ffill semantics on realistic engine runs
        times[dup_every::dup_every] = times[dup_every - 1::dup_every][: len(times[dup_every::dup_every])]
        times = np.sort(times)
    return pd.DataFrame({"time": times, "bid": mid - spread / 2, "ask": mid + spread / 2})


def _settings():
    return EngineSettings(
        lots=0.01, grid_step=80, take_proffit=40, take_proffit_level1=0,
        multi_lots_level1=3, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=8,
        take_profit_control_timing=30, take_profit_control_noloss_fixpips=5,
    )


@pytest.mark.parametrize("is_buy", [True, False])
@pytest.mark.parametrize("dup_every", [0, 7])
def test_fast_curve_matches_slow_bitexact(is_buy, dup_every):
    ticks = _random_walk_ticks(n=5000, seed=11, dup_every=dup_every)
    slow = TickGridEngine(
        _settings(), PIP_SIZE, CONTRACT_SIZE, is_buy,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
    )
    fast = VectorizedTickGridEngine(
        _settings(), PIP_SIZE, CONTRACT_SIZE, is_buy,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
    )
    slow.run(ticks)
    fast.run(ticks)

    # 1. same recorded ticks as the reference engine; values agree to float
    #    noise only (the slow engine sums per order, the fast engine has
    #    always used the aggregated contract*(p*L - W) form - the two float
    #    paths were never bit-identical, cycles are the exact contract)
    st, sv = slow.floating_pnl_curve.times, slow.floating_pnl_curve.values
    ft, fv = fast.floating_pnl_curve.times, fast.floating_pnl_curve.values
    assert np.array_equal(st, ft)
    assert np.allclose(sv, fv, rtol=0, atol=1e-9)

    # 2. ffill_floating == forward_fill_series of the materialized curve,
    #    BIT-exact (this is the invariant the streaming consumers rely on),
    #    over the whole timeline and over chunked sub-ranges (chunk edges
    #    inside duplicate-timestamp blocks too)
    times = ticks["time"].values
    expected = forward_fill_series(fast.floating_pnl_curve, times)
    got_full = fast.ffill_floating(0, len(times))
    assert np.array_equal(expected, got_full)

    for lo, hi in [(0, 1234), (1234, 2500), (2500, len(times)), (17, 18)]:
        assert np.array_equal(expected[lo:hi], fast.ffill_floating(lo, hi))

    # 3. point queries (truncate_cycles_at_breach path)
    for probe in [times[0], times[100], times[-1], times[3000]]:
        exp_idx = int(np.searchsorted(ft, probe, side="right")) - 1
        exp = float(fv[exp_idx]) if exp_idx >= 0 else 0.0
        assert fast.floating_at_time(probe) == exp


def test_literal_and_gap_semantics_synthetic():
    """Hand-built segments: linear + gap + literal + duplicate timestamps,
    checked against forward_fill_series of the materialized curve."""
    times = np.array([0, 1, 2, 2, 2, 5, 6, 8, 9, 9], dtype="datetime64[s]").astype("datetime64[ns]")
    prices = np.array([1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9])

    seg = FloatingSegments(contract_size=10.0, is_buy=True)
    seg.add_range(0, 3, 0.02, 0.021)      # ticks 0-2 linear
    # gap: ticks 3-4 unrecorded (delay-model style)
    seg.add_tick(5, 111.0)                # literal run
    seg.add_tick(6, 112.0)
    # gap: tick 7 unrecorded
    seg.add_range(8, 10, 0.0, 0.0)        # flat zeros
    seg.finalize()

    curve = seg.materialize(times, prices)
    expected = forward_fill_series(curve, times)
    got = seg.ffill_values(times, prices, 0, len(times))
    assert np.array_equal(expected, got)

    # chunk edge straddling the duplicate-timestamp block at ticks 2-4
    assert np.array_equal(expected[0:3], seg.ffill_values(times, prices, 0, 3))
    assert np.array_equal(expected[3:10], seg.ffill_values(times, prices, 3, 10))

    # ticks before the first record read the first record's value
    seg2 = FloatingSegments(contract_size=10.0, is_buy=False)
    seg2.add_range(4, 6, 0.05, 0.06)
    seg2.finalize()
    curve2 = seg2.materialize(times, prices)
    expected2 = forward_fill_series(curve2, times)
    got2 = seg2.ffill_values(times, prices, 0, len(times))
    assert np.array_equal(expected2, got2)
    assert seg2.value_at_time(times, prices, times[0]) == 0.0  # before first record


@pytest.mark.parametrize("dup_every", [0, 7])
def test_streaming_consumers_match_legacy(dup_every):
    """detect_stop_out_streaming and equity_metrics_streaming vs the legacy
    full-array paths, on a real two-engine run with chunk boundaries forced
    mid-run (chunk=777)."""
    import pandas as pd

    from python_bridge.engine.equity import (
        build_equity_curve, equity_metrics_streaming, ulcer_index,
    )
    from python_bridge.engine.stop_out import detect_stop_out, detect_stop_out_streaming

    ticks = _random_walk_ticks(n=5000, seed=23, dup_every=dup_every)
    times = ticks["time"].values
    engines = {}
    cycles = {}
    for side, is_buy in (("long", True), ("short", False)):
        e = VectorizedTickGridEngine(
            _settings(), PIP_SIZE, CONTRACT_SIZE, is_buy,
            delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
        )
        cycles[side] = e.run(ticks)
        engines[side] = e

    legacy_breach = detect_stop_out(
        times=times, deposit=100.0,  # tiny deposit so a breach actually fires
        long_pnl_curve=engines["long"].floating_pnl_curve,
        long_margin_curve=engines["long"].margin_curve,
        short_pnl_curve=engines["short"].floating_pnl_curve,
        short_margin_curve=engines["short"].margin_curve,
        long_cycles=cycles["long"], short_cycles=cycles["short"],
    )
    stream_breach = detect_stop_out_streaming(
        times=times, deposit=100.0,
        long_engine=engines["long"], short_engine=engines["short"],
        long_cycles=cycles["long"], short_cycles=cycles["short"],
        chunk=777,
    )
    if legacy_breach is None:
        assert stream_breach is None
    else:
        assert stream_breach is not None
        assert stream_breach.time == legacy_breach.time
        assert stream_breach.combined_equity_usd == legacy_breach.combined_equity_usd
        assert stream_breach.combined_margin_usd == legacy_breach.combined_margin_usd
        assert stream_breach.margin_level_percent == legacy_breach.margin_level_percent

    # no-breach case must agree too
    assert detect_stop_out_streaming(
        times=times, deposit=1_000_000.0,
        long_engine=engines["long"], short_engine=engines["short"],
        long_cycles=cycles["long"], short_cycles=cycles["short"],
        chunk=777,
    ) is None

    all_cycles = cycles["long"] + cycles["short"]
    closed = sorted((c for c in all_cycles if c.closed), key=lambda c: c.close_time)
    from python_bridge.engine.stop_out import forward_fill_series as _ffs
    combined = _ffs(engines["long"].floating_pnl_curve, times) + _ffs(engines["short"].floating_pnl_curve, times)
    equity = build_equity_curve(pd.Series(combined, index=times), closed, 10000.0)
    legacy_ui = ulcer_index(equity)
    legacy_max_dd = float((equity.cummax() - equity).max())

    stream = equity_metrics_streaming(
        times, engines["long"], engines["short"], all_cycles, 10000.0, chunk=777,
    )
    assert stream["max_dd_abs"] == legacy_max_dd  # order-independent -> bit-exact
    assert stream["ulcer_index"] == pytest.approx(legacy_ui, rel=1e-9)

    from python_bridge.engine.equity import _initial_ref_drawdown_episodes
    legacy_ref_dd = _initial_ref_drawdown_episodes(equity.to_numpy(), 10000.0)
    assert stream["initial_equity_drawdown_episodes"] == legacy_ref_dd["episodes"]
    assert stream["initial_equity_drawdown_max"] == legacy_ref_dd["max"]  # bit-exact
    assert stream["initial_equity_drawdown_avg"] == pytest.approx(legacy_ref_dd["avg"], rel=1e-9)


@pytest.mark.parametrize("chunk", [1, 2, 3, 4, 7, 1000])
def test_ref_drawdown_accumulator_matches_vectorized_at_every_chunk_size(chunk):
    """_RefDrawdownAccumulator vs _initial_ref_drawdown_episodes on a
    synthetic curve engineered to straddle chunk boundaries every possible
    way at small chunk sizes: a dip closing exactly ON a boundary, a dip
    still open AT a boundary, back-to-back dips with one bar of recovery
    between them, and never-recovers-by-the-end."""
    from python_bridge.engine.equity import (
        _initial_ref_drawdown_episodes, _RefDrawdownAccumulator,
    )

    reference = 10000.0
    values = np.array([
        10500, 9300, 9600, 10000, 8000, 9000, 14000, 13200,  # two closed dips
        9999, 10500,                                          # one-bar dip
        9500, 9000, 8500,                                     # open at the end
    ], dtype=np.float64)

    expected = _initial_ref_drawdown_episodes(values, reference)

    acc = _RefDrawdownAccumulator(reference)
    for lo in range(0, len(values), chunk):
        acc.update(values[lo:lo + chunk])
    got = acc.finish()

    assert got["episodes"] == expected["episodes"]
    assert got["max"] == expected["max"]
    assert got["avg"] == pytest.approx(expected["avg"], rel=1e-9)


@pytest.mark.parametrize("is_buy", [True, False])
def test_hourly_extremes_match_bruteforce(is_buy):
    """hourly_floating_extremes vs a brute-force per-tick ffill grouped by
    hour (no duplicate timestamps in the fixture, so per-tick ffill equals
    the raw recorded values plus gap holds - exactly the semantics the
    piece-based extremes implement)."""
    ticks = _random_walk_ticks(n=6000, seed=31)
    times = ticks["time"].values
    fast = VectorizedTickGridEngine(
        _settings(), PIP_SIZE, CONTRACT_SIZE, is_buy,
        delay_model=ExecutionDelayModel(min_ms=50, max_ms=200, seed=1),
    )
    fast.run(ticks)

    hour_edges = np.arange(
        times[0].astype("datetime64[h]"),
        times[-1].astype("datetime64[h]") + np.timedelta64(2, "h"),
        np.timedelta64(1, "h"),
    ).astype(times.dtype)
    edge_idx = np.searchsorted(times, hour_edges)

    vmin, vmax, vclose = fast.hourly_floating_extremes(edge_idx)

    dense = fast.ffill_floating(0, len(times))
    for h in range(len(edge_idx) - 1):
        lo, hi = int(edge_idx[h]), int(edge_idx[h + 1])
        if lo >= hi:
            assert np.isnan(vmin[h]) and np.isnan(vmax[h]) and np.isnan(vclose[h])
            continue
        seg = dense[lo:hi]
        assert vmin[h] == seg.min()
        assert vmax[h] == seg.max()
        assert vclose[h] == seg[-1]


def test_empty_segments():
    times = np.array([0, 1], dtype="datetime64[s]").astype("datetime64[ns]")
    prices = np.array([1.0, 1.1])
    seg = FloatingSegments(contract_size=10.0, is_buy=True)
    seg.finalize()
    assert np.array_equal(seg.ffill_values(times, prices, 0, 2), np.zeros(2))
    assert seg.value_at_time(times, prices, times[1]) == 0.0
    assert len(seg.materialize(times, prices)) == 0
