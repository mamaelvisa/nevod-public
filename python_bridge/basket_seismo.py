# -*- coding: utf-8 -*-
"""Basket-level seismic resistance: leave-one-out "black sheep" detection
(ROADMAP.md A3, the "which set, if removed, most improves the joint curve"
question - project nickname "паршивая овца", scenario #3/#10). Extends
seismo.py's PER-RUN danger score to a BASKET run over run_portfolio()
(python_bridge/engine/portfolio.py): given a multi-symbol shared-account
basket, (1) score the joint curve the same way seismo_components() scores
one run, (2) re-run the basket with each leg excluded in turn and rank legs
by how much their removal improves the joint score, (3) measure whether
different legs' drawdown episodes overlap in time (real diversification
failure) or are staggered (diversification actually working).

This module does NOT build PortfolioLeg objects from a catalog query - that
is ROADMAP.md B1's job ("generalizing run_portfolio for arbitrary N-set
baskets"), not yet built. basket_leave_one_out() takes a LEG FACTORY
(a callable) from its caller instead, for one unavoidable reason: engines
are stateful (orders/cycles/curves accumulate as run_portfolio steps
through the tape), so the SAME PortfolioLeg/engine objects cannot be reused
across the N+1 runs this analysis needs (the full basket, then once per
excluded leg) - each run needs FRESH engines built the same way
scripts/multicur_report.py's build_legs() already does. The factory
signature is build_legs(exclude) -> list[PortfolioLeg], where exclude is
None/empty for the full basket or a set of leg symbols to leave out.

Every leg's engines MUST be constructed with collect_float_curve=True (the
default in engine/tick_core.py's TickGridEngine.__init__, but
addon_grids.make_engine_pair - what multicur_report.py actually calls -
overrides that default to False for production runs, since its own
reporting path uses report.py's equity_stream instead). This module reads
the dense per-tick floating_pnl_curve after the run to build the joint
hourly curve seismo_components() needs; without it there is nothing to
read. Collecting the curve roughly matches curves.py's documented per-leg
memory cost (~300MB/engine at 18.6M ticks) - fine for a deliberate
leave-one-out analysis over a handful of legs, not something to turn on in
a mass optimization campaign's workers.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from .engine.curves import curve_arrays
from .engine.portfolio import PortfolioLeg, run_portfolio
from .seismo import HANG_MILD, seismo_components

LegFactory = Callable[[set[str] | None], list[PortfolioLeg]]


def _hour_grid(legs: list[PortfolioLeg]) -> np.ndarray:
    """One shared hourly edge grid spanning every leg's tick window - same
    construction as remote_worker.py's per-run hour_edges, just over the
    union of all legs instead of one symbol's own tape."""
    starts = [leg.ticks["time"].values[0] for leg in legs if len(leg.ticks)]
    ends = [leg.ticks["time"].values[-1] for leg in legs if len(leg.ticks)]
    if not starts:
        raise ValueError("_hour_grid: every leg has an empty tick stream")
    dtype = legs[0].ticks["time"].values.dtype
    t_min = min(starts)
    t_max = max(ends)
    return np.arange(
        np.datetime64(t_min, "h"),
        np.datetime64(t_max, "h") + np.timedelta64(2, "h"),
        np.timedelta64(1, "h"),
    ).astype(dtype)


def _hourly_bucket_stats(times: np.ndarray, values: np.ndarray,
                         edge_idx: np.ndarray, n_buckets: int) -> tuple:
    """(min, max, close) per hour bucket from a DENSE per-tick curve
    (times ascending, one point per visited tick - what the reference
    TickGridEngine records with collect_float_curve=True). NaN in a bucket
    with zero ticks (market closed / leg not yet live), exactly like the
    fast engine's hourly_floating_extremes contract seismo.py's
    _hang_components already tolerates. O(n_buckets) python loop - cheap
    at basket-analysis scale (thousands of hours), not run per campaign
    worker."""
    f_min = np.full(n_buckets, np.nan)
    f_max = np.full(n_buckets, np.nan)
    f_close = np.full(n_buckets, np.nan)
    for b in range(n_buckets):
        lo, hi = edge_idx[b], edge_idx[b + 1]
        if hi > lo:
            seg = values[lo:hi]
            f_min[b] = seg.min()
            f_max[b] = seg.max()
            f_close[b] = seg[-1]
    return f_min, f_max, f_close


def _leg_side_extremes(engine, hour_edges: np.ndarray, n_buckets: int, symbol: str, side: str):
    times, values = curve_arrays(engine.floating_pnl_curve)
    if len(times) == 0:
        raise ValueError(
            f"leg {symbol} {side}: empty floating_pnl_curve - build engines with "
            "collect_float_curve=True and run_portfolio() before scoring the basket")
    edge_idx = np.searchsorted(times, hour_edges)
    return _hourly_bucket_stats(times, values, edge_idx, n_buckets)


def joint_hourly_curves(legs: list[PortfolioLeg]) -> dict:
    """Aggregate per-side hourly floating curves across ALL legs of an
    already-run portfolio basket into the SAME shape seismo_components()
    consumes for one run: {"long": {...}, "short": {...}} on one shared
    hour grid. "long"/"short" here mean the basket-wide long book vs the
    basket-wide short book (every leg's long_engine summed, every leg's
    short_engine summed) - the joint-curve analog of seismo.py's original
    question ("does one side's basket hang deep while the other side
    quietly earns the headline profit"), just asked of the whole account
    instead of one symbol's grid.

    Aggregation rule: floating_close sums exactly across legs (it IS the
    account's real exposure at that hour, same as run_portfolio's own
    _floating_all()). floating_min/floating_max are SAFETY-BIASED
    approximations: summing each leg's own per-hour minimum is a lower
    bound on the true joint minimum at any single tick (every leg's
    floating at any tick is >= that leg's hour-minimum, so the sum at any
    tick is >= the sum of the per-leg minima) - this OVERSTATES how deep
    the joint book could have hung, never understates it, which is the
    right direction to err for a danger-screening metric (see this
    project's "small bugs = financial risk" policy). A leg with no ticks
    in a given hour (deferred start, already stopped out, market closed)
    contributes 0 floating for that hour, not NaN - it genuinely has zero
    exposure then, unlike the single-run case where a whole-market NaN
    hour means "no data anywhere to look at"."""
    if not legs:
        raise ValueError("joint_hourly_curves needs at least one leg")
    hour_edges = _hour_grid(legs)
    n = len(hour_edges) - 1
    hour_epoch = hour_edges[:-1].astype("datetime64[s]").astype("int64").tolist()

    out = {}
    for side_name, attr in (("long", "long_engine"), ("short", "short_engine")):
        f_min = np.zeros(n)
        f_max = np.zeros(n)
        f_close = np.zeros(n)
        for leg in legs:
            leg_min, leg_max, leg_close = _leg_side_extremes(
                getattr(leg, attr), hour_edges, n, leg.symbol, side_name)
            f_min += np.nan_to_num(leg_min, nan=0.0)
            f_max += np.nan_to_num(leg_max, nan=0.0)
            f_close += np.nan_to_num(leg_close, nan=0.0)
        out[side_name] = {
            "hour_epoch": hour_epoch,
            "floating_min": [round(float(v), 2) for v in f_min],
            "floating_max": [round(float(v), 2) for v in f_max],
            "floating_close": [round(float(v), 2) for v in f_close],
            "margin_close": [0.0] * n,  # not read by seismo_components' scoring
        }
    return out


def joint_cycles(results: list[tuple[list, list]]) -> list:
    """Flatten run_portfolio()'s per-leg (short_cycles, long_cycles) list
    into the single closed-cycle list seismo_components()'s tempo/
    concentration components expect - exactly how multicur_report.py's own
    account_metrics already pools cycles across legs for compute_metrics()."""
    return [c for short_cycles, long_cycles in results for c in short_cycles + long_cycles]


def joint_seismo_score(legs: list[PortfolioLeg], results: list[tuple[list, list]],
                       reference_deposit: float) -> dict:
    """The basket's joint seismo_components() - same 0-100 scalar and
    component breakdown as a single run, computed over the joint curve/
    cycles instead of one engine pair's. Reuses seismo.py's scoring math
    unchanged; only the inputs are basket-shaped."""
    return seismo_components(joint_hourly_curves(legs), joint_cycles(results), reference_deposit)


def basket_leave_one_out(
    build_legs: LegFactory,
    deposit: float = 10000.0,
    stop_out_level_percent: float | None = None,
    ledger_sweep: bool = False,
) -> dict:
    """Run the full basket, then once more per leg with that leg excluded
    (N+1 run_portfolio() calls for an N-leg basket), and rank legs by how
    much their removal improves (lowers) the joint seismo score - the
    "black sheep" query. Also reports the DD-episode correlation signal
    (dd_episode_correlation()) over the full basket as a complementary,
    non-ranking diagnostic: leave-one-out says WHICH leg to blame, the
    correlation signal says WHETHER the basket's hangs are a coincidence
    of timing (staggered, diversification working) or a shared-timing
    failure (concurrent, diversification NOT working) even before any leg
    is removed.

    build_legs(exclude): see module docstring - a caller-supplied factory
    returning FRESH PortfolioLeg objects (fresh engines, collect_float_
    curve=True) for the basket, leaving out the symbols in `exclude`
    (None/empty = full basket). This function drives and scores the runs;
    it does not know how to construct engines from a catalog entry (B1,
    not yet built).

    Returns {"symbols": [...], "full_seismo_score": float,
    "full_components": {...}, "removals": [{"symbol", "seismo_score_
    without", "improvement"}, ...] sorted by improvement descending,
    "black_sheep": the top removal's symbol if its improvement is
    positive else None, "dd_correlation": {...}}."""
    full_legs = build_legs(None)
    symbols = [leg.symbol for leg in full_legs]
    if len(symbols) < 2:
        raise ValueError("basket_leave_one_out needs at least 2 legs - nothing to compare "
                          "a single-leg basket's removal against")

    full_results = run_portfolio(full_legs, deposit=deposit,
                                 stop_out_level_percent=stop_out_level_percent,
                                 ledger_sweep=ledger_sweep)
    full_score = joint_seismo_score(full_legs, full_results, deposit)

    removals = []
    for sym in symbols:
        sub_legs = build_legs({sym})
        sub_results = run_portfolio(sub_legs, deposit=deposit,
                                    stop_out_level_percent=stop_out_level_percent,
                                    ledger_sweep=ledger_sweep)
        sub_score = joint_seismo_score(sub_legs, sub_results, deposit)
        removals.append({
            "symbol": sym,
            "seismo_score_without": sub_score["seismo_score"],
            # positive = removing this leg made the joint curve SAFER
            "improvement": round(full_score["seismo_score"] - sub_score["seismo_score"], 1),
        })
    removals.sort(key=lambda r: r["improvement"], reverse=True)

    dd_corr = dd_episode_correlation(full_legs, deposit)

    return {
        "symbols": symbols,
        "full_seismo_score": full_score["seismo_score"],
        "full_components": full_score,
        "removals": removals,
        "black_sheep": removals[0]["symbol"] if removals[0]["improvement"] > 0 else None,
        "dd_correlation": dd_corr,
    }


def dd_episode_correlation(legs: list[PortfolioLeg], deposit: float) -> dict:
    """Do different legs' drawdown ("hang") episodes happen at overlapping
    times (a real diversification failure - the whole basket hangs
    together, one leg's hedge doesn't actually offset another's) or are
    they staggered (real diversification working - only ever one leg deep
    at a time, the others carry the account through it)? Per leg, per
    hour: combine that leg's own long+short floating (same sum-of-minima
    safety-biased approximation as joint_hourly_curves, now summed over
    ONE leg's two sides instead of one side over all legs) and flag the
    hour as "hanging" at seismo.py's HANG_MILD threshold (-10% of
    deposit). Then a plain pairwise Jaccard overlap (intersection/union of
    hanging hours) between every pair of legs, plus the fraction of
    "any leg hanging" hours that had 2+ legs hanging AT ONCE. Deliberately
    simple (per the task spec: a correlation/overlap measure over episode
    time windows, not a fitted statistical model) - legs already run
    through run_portfolio() with collect_float_curve=True, same
    requirement as joint_hourly_curves."""
    if len(legs) < 2:
        raise ValueError("dd_episode_correlation needs at least 2 legs to compare")
    hour_edges = _hour_grid(legs)
    n = len(hour_edges) - 1

    hang_masks: dict[str, np.ndarray] = {}
    for leg in legs:
        total_min = np.zeros(n)
        for attr in ("short_engine", "long_engine"):
            leg_min, _, _ = _leg_side_extremes(
                getattr(leg, attr), hour_edges, n, leg.symbol, attr)
            total_min += np.nan_to_num(leg_min, nan=0.0)
        hang_masks[leg.symbol] = (-total_min / deposit) >= HANG_MILD

    symbols = [leg.symbol for leg in legs]
    pairwise: dict[str, float] = {}
    for i, a in enumerate(symbols):
        for b in symbols[i + 1:]:
            ha, hb = hang_masks[a], hang_masks[b]
            union = int(np.count_nonzero(ha | hb))
            pairwise[f"{a}/{b}"] = round(float(np.count_nonzero(ha & hb)) / union, 4) if union else 0.0

    simultaneous = np.zeros(n, dtype=np.int64)
    for mask in hang_masks.values():
        simultaneous += mask.astype(np.int64)
    any_hang_hours = int(np.count_nonzero(simultaneous > 0))
    concurrent_hours = int(np.count_nonzero(simultaneous >= 2))

    return {
        "pairwise_jaccard": pairwise,
        "mean_pairwise_jaccard": round(float(np.mean(list(pairwise.values()))), 4) if pairwise else 0.0,
        "hang_hours_any_leg": any_hang_hours,
        "hang_hours_concurrent_2plus": concurrent_hours,
        # near 0 = staggered (legs hang at different times, diversification
        # working); near 1 = overlapping (legs hang together, it isn't)
        "concurrent_frac_of_hanging_hours": (
            round(concurrent_hours / any_hang_hours, 4) if any_hang_hours else 0.0),
    }
