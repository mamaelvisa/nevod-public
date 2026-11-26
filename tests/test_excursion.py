# -*- coding: utf-8 -*-
"""Excursion profile (task #17/#22): the threshold zigzag must decompose a
price path into the right alternating legs, and max_adverse_run must pick
the largest leg in the losing direction."""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.loadtest import excursion  # noqa: E402

PIP = 0.0001


def _path(swings_pips, start=1.1000, step=0.2):
    """Build a fine price path visiting each cumulative swing level in pips
    (linearly interpolated at `step`-pip resolution)."""
    pts = [start]
    cur = start
    for target_pips in swings_pips:
        target = start + target_pips * PIP
        n = max(1, int(abs(target - cur) / (step * PIP)))
        pts.extend(np.linspace(cur, target, n + 1)[1:])
        cur = target
    return np.array(pts)


def test_zigzag_extracts_known_legs():
    # cumulative levels (pips): 0 -> +50 -> +10 -> +90 -> -20
    prices = _path([50, 10, 90, -20])
    legs = excursion.zigzag_legs(prices, PIP, retracement_pips=15.0)
    # expect: up 50, down 40, up 80, down 110 (final open)
    sizes = [(lg.up, round(lg.size_pips)) for lg in legs]
    assert (True, 50) in sizes
    assert (False, 40) in sizes
    assert (True, 80) in sizes
    assert (False, 110) in sizes


def test_max_adverse_run_picks_largest_leg():
    prices = _path([50, 10, 90, -20])
    # sell grid (adverse = up): largest up-leg = 80
    assert round(excursion.max_adverse_run(prices, PIP, 15.0, adverse_up=True)) == 80
    # buy grid (adverse = down): largest down-leg = 110
    assert round(excursion.max_adverse_run(prices, PIP, 15.0, adverse_up=False)) == 110


def test_small_retracements_ignored_below_threshold():
    # 100-pip up-run with tiny 5-pip wobbles must stay ONE leg at R=15
    prices = _path([20, 15, 40, 35, 60, 55, 100])
    legs = excursion.zigzag_legs(prices, PIP, retracement_pips=15.0)
    ups = [lg.size_pips for lg in legs if lg.up]
    assert max(ups) >= 99  # the whole 100-pip run survives as one up-leg


def test_monotonic_run_is_one_leg():
    prices = _path([200])
    assert round(excursion.max_adverse_run(prices, PIP, 20.0, adverse_up=True)) == 200
    assert excursion.max_adverse_run(prices, PIP, 20.0, adverse_up=False) == 0.0


def test_profile_lookup_conservative():
    prices = _path([50, 10, 90, -20, 30, -80])
    prof = excursion.build_profile(prices, PIP, "TEST", retracements=(10.0, 30.0, 60.0))
    # survival certificate snaps UP to the nearest listed threshold >= R (a
    # larger threshold merges legs -> a >= run -> an upper bound, conservative)
    assert prof.worst_adverse(45.0, adverse_up=True) == prof.max_up[60.0]
    assert prof.worst_adverse(30.0, adverse_up=True) == prof.max_up[30.0]
    # max run is NON-DECREASING in the threshold (bigger R merges legs)
    assert prof.max_up[60.0] >= prof.max_up[30.0] >= prof.max_up[10.0] - 1e-9
    assert all(v >= 0 for v in prof.max_down.values())


# --- compiled kernels vs the reference loop (2026-07-21) --------------------
# The njit kernels exist purely for speed (measured 60x single / 151x fused
# on a 37.8M-tick symbol-year). A certificate that changed value under
# compilation would be worse than a slow one, so equality here is EXACT
# (==), not approximate - same float64 ops in the same order.

def _rng_path(n=60_000, seed=7):
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0, PIP * 0.7, n)
    steps[::997] *= 25.0          # occasional shocks -> deep, gappy runs
    return 1.1000 + np.cumsum(steps)


def test_numba_kernel_matches_the_reference_bit_for_bit():
    prices = _rng_path()
    for r in (10.0, 37.5, 200.0):
        for up in (True, False):
            ref = excursion._max_adverse_run_py(prices, PIP, r, up)
            got = excursion.max_adverse_run(prices, PIP, r, up)
            assert got == ref, f"r={r} up={up}: {got!r} != {ref!r}"


def test_fused_sweep_matches_per_threshold():
    prices = _rng_path(seed=11)
    rs = (10.0, 20.0, 30.0, 50.0, 100.0, 200.0)
    for up in (True, False):
        fused = excursion.max_adverse_runs(prices, PIP, rs, up)
        for r in rs:
            assert fused[r] == excursion._max_adverse_run_py(prices, PIP, r, up)


def test_python_fallback_is_used_when_numba_is_unavailable(monkeypatch):
    """numba pins numpy versions tightly; if it ever fails to import the
    pruner must get SLOWER, not wrong."""
    monkeypatch.setattr(excursion, "_KERNELS", (None, None))
    prices = _rng_path(n=5_000, seed=3)
    assert excursion.max_adverse_run(prices, PIP, 25.0, True) == \
        excursion._max_adverse_run_py(prices, PIP, 25.0, True)
    rs = (15.0, 40.0)
    assert excursion.max_adverse_runs(prices, PIP, rs, False) == \
        {r: excursion._max_adverse_run_py(prices, PIP, r, False) for r in rs}


def test_kernel_handles_degenerate_input():
    for arr in (np.array([1.1000]), np.array([], dtype=float)):
        assert excursion.max_adverse_run(arr, PIP, 10.0, True) == 0.0
        # the FUSED kernel must guard before reading prices[0] - njit does
        # not bounds-check, so an empty array would read out of bounds
        assert excursion.max_adverse_runs(arr, PIP, (10.0, 50.0), True) ==             {10.0: 0.0, 50.0: 0.0}
    prices = _rng_path(n=2_000, seed=5)
    assert excursion.max_adverse_run(prices, PIP, 0.0, True) == 0.0
