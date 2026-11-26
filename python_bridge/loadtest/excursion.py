# -*- coding: utf-8 -*-
"""Price-history excursion profile (task #17 / #22 first brick).

The other half of the viability certificate: viability.analyze() gives a
config's death_distance (how far a monotonic adverse run liquidates it);
this gives the WORST adverse run the real price history actually produced,
so `viability.survives_excursion(result, worst_run)` can certify survival
and skip the sim.

The primitive is a threshold zigzag: decompose the price series into
alternating monotone legs, reversing whenever price pulls back by
`retracement_pips` from the current leg's extreme. The largest UP leg is
the worst adverse run for a SELL grid (adverse = price up); the largest
DOWN leg for a BUY grid. `retracement_pips` is the escape scale - a grid
whose basket would TP on an R-retracement effectively "resets" its run at
R, so the adverse run that matters is measured at R = the config's escape
distance (approx its TP). Cache per symbol.

Cost (corrected 2026-07-21 - this used to say "one O(ticks) pass per
threshold", understating it 12x): a profile is 6 retracements x 2
directions. Under numba those collapse into 2 fused sweeps, ~1.4s for a
37.8M-tick symbol-year; on the pure-python fallback they are 12 real
passes, ~212s. Measurements are in the kernel block below.

This is also the compressed "excursion skeleton" the analytic formula-tester
(#22) replays configs against - zigzag_legs() returns the full alternating
leg sequence, not just the max.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Leg:
    up: bool          # True = an up-leg (low -> high), False = down-leg
    size_pips: float
    start_idx: int
    end_idx: int


def zigzag_legs(prices: np.ndarray, pip_size: float, retracement_pips: float) -> list[Leg]:
    """Threshold zigzag: alternating monotone legs, each ended when price
    retraces `retracement_pips` from the leg's running extreme. Returns legs
    in time order (the final, still-open leg included). O(n), one pass."""
    n = len(prices)
    if n < 2 or retracement_pips <= 0:
        return []
    r = retracement_pips * pip_size
    legs: list[Leg] = []
    # seed direction from the first move exceeding r, else treat as up
    ext_i = 0
    ext_p = prices[0]
    base_i = 0
    base_p = prices[0]
    up: bool | None = None
    for i in range(1, n):
        p = prices[i]
        if up is None:
            if p >= base_p + r:
                up = True; ext_i, ext_p = i, p
            elif p <= base_p - r:
                up = False; ext_i, ext_p = i, p
            else:
                if p > ext_p: ext_i, ext_p = i, p
                if p < base_p: base_i, base_p = i, p  # not yet directional
                # keep the wider of the two as potential extreme
            continue
        if up:
            if p > ext_p:
                ext_i, ext_p = i, p
            elif ext_p - p >= r:
                legs.append(Leg(True, (ext_p - base_p) / pip_size, base_i, ext_i))
                up = False; base_i, base_p = ext_i, ext_p; ext_i, ext_p = i, p
        else:
            if p < ext_p:
                ext_i, ext_p = i, p
            elif p - ext_p >= r:
                legs.append(Leg(False, (base_p - ext_p) / pip_size, base_i, ext_i))
                up = True; base_i, base_p = ext_i, ext_p; ext_i, ext_p = i, p
    if up is not None:
        legs.append(Leg(up, abs(ext_p - base_p) / pip_size, base_i, ext_i))
    return legs


def _max_adverse_run_py(prices: np.ndarray, pip_size: float, retracement_pips: float,
                        adverse_up: bool) -> float:
    """REFERENCE implementation - the definition of the quantity, and what
    the compiled kernels below are tested bit-for-bit against. Kept as the
    fallback for a box where numba won't import (it pins numpy versions
    tightly), so the pruner degrades in SPEED, never in meaning.

    Largest adverse EXCURSION (pips) that persisted without an
    `retracement_pips` escape - the quantity a grid whose basket TPs on an
    R-retracement actually faces. adverse_up=True for a SELL grid (price up
    hurts), False for a BUY grid.

    Drawdown-style, NOT a confirmed-zigzag-leg: within a segment that never
    retraces R from its adverse extreme, the excursion is (adverse extreme -
    base); an R counter-move from the extreme resets the base. This is
    monotonic NON-DECREASING in R (a larger R escapes less often -> larger
    excursions) and never understates an unconfirmed adverse move (the zigzag
    -leg version zeroed a real 150p run at a huge R because its final open
    leg flipped direction) - the safe property for a survival certificate."""
    n = len(prices)
    if n < 2 or retracement_pips <= 0:
        return 0.0
    r = retracement_pips * pip_size
    best = 0.0
    if adverse_up:
        # largest RISE from a base-low, reset by an R drop from the peak
        base = peak = prices[0]
        for p in prices:
            if p <= base:                 # at/below the start low -> no rise yet
                base = peak = p
            else:
                if p > peak:
                    peak = p
                if peak - p >= r:         # R retrace down from the peak -> escape
                    base = peak = p
                if peak - base > best:
                    best = peak - base
    else:
        # largest DROP from a base-high, reset by an R rise from the trough
        base = trough = prices[0]
        for p in prices:
            if p >= base:                 # at/above the start high -> no drop yet
                base = trough = p
            else:
                if p < trough:
                    trough = p
                if p - trough >= r:       # R retrace up from the trough -> escape
                    base = trough = p
                if base - trough > best:
                    best = base - trough
    return best / pip_size


# --- compiled kernels (2026-07-21) ------------------------------------------
# Measured on the real NZDUSD year (37.85M ticks) before writing this:
#   pure python              2.14 M ticks/s -> 211.8s for a symbol-year profile
#   njit, same logic       128.63 M ticks/s ->   3.5s   (60x)
#   njit, all 6 R fused                     ->   1.4s   (151x)
# and the njit result is EQUAL to the python one (`==`, not allclose): same
# float64 ops in the same order, so a certificate does not drift.
#
# Why a loop and not vectorisation: the recurrence carries state (base/extreme
# reset on an R counter-move), so the traversal order IS the definition -
# which is also why parallel=True/prange is wrong here. Parallelism belongs
# one level up, across symbols.
#
# Fusing the thresholds is a separate idea that only pays INSIDE the kernel:
# 12 sweeps (6 retracements x 2 directions) collapse to 2, and we stop being
# memory-bound on repeated passes. In pure python it would not help - there
# the per-iteration interpreter cost dominates and fusing multiplies it.
#
# The import is LAZY: numba costs ~1.5s to import and the campaign spawns a
# process per job, so a module-level import would tax every worker that never
# screens anything. cache=True then persists the compiled artifact
# (__pycache__/*.nbi/.nbc) so only the very first process ever pays the ~1.6s
# compile - note it silently recompiles if that directory is not writable, or
# after a numba/llvmlite version change.
_KERNELS: tuple | None = None


def _kernels():
    """(single, fused) njit kernels, or (None, None) if numba is unavailable."""
    global _KERNELS
    if _KERNELS is not None:
        return _KERNELS
    try:
        from numba import njit
    except Exception:  # noqa: BLE001 - any import/ABI failure means "no numba"
        _KERNELS = (None, None)
        return _KERNELS

    @njit(cache=True)
    def _single(prices, pip_size, r_pips, adverse_up):
        n = prices.shape[0]
        if n < 2 or r_pips <= 0:
            return 0.0
        r = r_pips * pip_size
        best = 0.0
        if adverse_up:
            base = prices[0]
            ext = prices[0]
            for i in range(n):
                p = prices[i]
                if p <= base:
                    base = p
                    ext = p
                else:
                    if p > ext:
                        ext = p
                    if ext - p >= r:
                        base = p
                        ext = p
                    if ext - base > best:
                        best = ext - base
        else:
            base = prices[0]
            ext = prices[0]
            for i in range(n):
                p = prices[i]
                if p >= base:
                    base = p
                    ext = p
                else:
                    if p < ext:
                        ext = p
                    if p - ext >= r:
                        base = p
                        ext = p
                    if base - ext > best:
                        best = base - ext
        return best / pip_size

    @njit(cache=True)
    def _fused(prices, pip_size, r_pips_arr, adverse_up):
        n = prices.shape[0]
        k = r_pips_arr.shape[0]
        best = np.zeros(k)
        # guard BEFORE touching prices[0]: njit does not bounds-check, so on
        # an empty array that read is out of bounds, not an IndexError
        if n < 2:
            return best
        base = np.empty(k)
        ext = np.empty(k)
        for j in range(k):
            base[j] = prices[0]
            ext[j] = prices[0]
        for i in range(n):
            p = prices[i]
            for j in range(k):
                r = r_pips_arr[j] * pip_size
                if r <= 0:
                    continue
                if adverse_up:
                    if p <= base[j]:
                        base[j] = p
                        ext[j] = p
                    else:
                        if p > ext[j]:
                            ext[j] = p
                        if ext[j] - p >= r:
                            base[j] = p
                            ext[j] = p
                        if ext[j] - base[j] > best[j]:
                            best[j] = ext[j] - base[j]
                else:
                    if p >= base[j]:
                        base[j] = p
                        ext[j] = p
                    else:
                        if p < ext[j]:
                            ext[j] = p
                        if p - ext[j] >= r:
                            base[j] = p
                            ext[j] = p
                        if base[j] - ext[j] > best[j]:
                            best[j] = base[j] - ext[j]
        return best / pip_size

    _KERNELS = (_single, _fused)
    return _KERNELS


def _as_kernel_input(prices: np.ndarray) -> np.ndarray:
    """Contiguous float64 - anything else makes numba compile a second,
    slower signature for the same call site."""
    return np.ascontiguousarray(prices, dtype=np.float64)


def max_adverse_run(prices: np.ndarray, pip_size: float, retracement_pips: float,
                    adverse_up: bool) -> float:
    """Compiled when numba is available, else the reference python loop.
    Both return the same float - see _max_adverse_run_py for the definition."""
    single, _ = _kernels()
    if single is None:
        return _max_adverse_run_py(prices, pip_size, retracement_pips, adverse_up)
    return float(single(_as_kernel_input(prices), float(pip_size),
                        float(retracement_pips), bool(adverse_up)))


def max_adverse_runs(prices: np.ndarray, pip_size: float, retracements,
                     adverse_up: bool) -> dict:
    """All retracements at once: ONE sweep under numba, or the plain loop of
    per-threshold calls without it. {retracement_pips: worst_run_pips}."""
    rs = tuple(retracements)
    _, fused = _kernels()
    if fused is None:
        return {r: max_adverse_run(prices, pip_size, r, adverse_up) for r in rs}
    out = fused(_as_kernel_input(prices), float(pip_size),
                np.asarray(rs, dtype=np.float64), bool(adverse_up))
    return {r: float(v) for r, v in zip(rs, out)}


@dataclass(frozen=True)
class ExcursionProfile:
    symbol: str
    retracements: tuple[float, ...]
    max_up: dict[float, float]     # retracement_pips -> largest up-run pips
    max_down: dict[float, float]

    def worst_adverse(self, retracement_pips: float, adverse_up: bool) -> float:
        """The worst adverse run to compare against a config whose escape
        (TP) retracement is ~retracement_pips. A LARGER threshold merges legs
        through small pullbacks -> a LARGER (>=) run, so max_up/down are
        non-decreasing in the threshold. For a SURVIVAL certificate (never
        underestimate the adverse run the grid faces) snap UP to the nearest
        listed threshold >= requested; fall back to the largest listed."""
        table = self.max_up if adverse_up else self.max_down
        cands = [r for r in self.retracements if r >= retracement_pips]
        key = min(cands) if cands else max(self.retracements)
        return table[key]


def build_profile(prices: np.ndarray, pip_size: float, symbol: str,
                  retracements=(10.0, 20.0, 30.0, 50.0, 100.0, 200.0)) -> ExcursionProfile:
    """One pass per threshold over the price series (close-side mid is fine
    for a screen). Cache this per symbol/window - screening a config is then
    an O(1) lookup + the O(levels) viability.analyze()."""
    prices = _as_kernel_input(prices)   # convert once, not once per threshold
    up = max_adverse_runs(prices, pip_size, retracements, True)
    dn = max_adverse_runs(prices, pip_size, retracements, False)
    return ExcursionProfile(symbol, tuple(retracements), up, dn)


def profile_for_symbol(symbol, date_from, date_to,
                       retracements=(10.0, 20.0, 30.0, 50.0, 100.0, 200.0),
                       require_cache=True) -> ExcursionProfile:
    """Load a symbol's cached ticks and build its ExcursionProfile off the
    mid price. Heavy-ish (one mmap load + O(ticks) per threshold), so this is
    what a caller memoizes per (symbol, window) - the per-config screen is
    then free. No disk cache here on purpose: the caller (survivor_rounds /
    the optimizer) already owns a run-scoped cache and knows its window."""
    from .. import tick_cache
    df = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to, require_cache=require_cache)
    pip_size = tick_cache.load_pip_size(symbol)
    mid = ((df["bid"].to_numpy() + df["ask"].to_numpy()) * 0.5)
    return build_profile(mid, pip_size, symbol, retracements)
