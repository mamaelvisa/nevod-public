"""Combines TickGridEngine.floating_pnl_curve (mark-to-market P&L on
whatever's currently open, per tick) with ledger.py's run_ledger() output
(active_balance, which only moves at cycle close) into one normalized
equity curve, and scores it with the Ulcer Index - the "seismic activity"
metric the user asked for (2026-07-05): unlike max_drawdown (single worst
point only), Ulcer Index penalizes both the depth AND duration of every
drawdown episode, in one scalar suitable for screening thousands of runs
without looking at a single chart.

Normalized against reference_deposit (fixed), not the naturally-drifting
running balance - this is exactly why the withdrawal ledger matters here:
without it, a big early win would inflate the denominator for the rest of
the curve and understate how painful a later drawdown really was relative
to the account size actually at risk.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .curves import curve_arrays
from .ledger import run_ledger
from .orders import GridCycleResult


def build_equity_curve(
    floating_pnl_curve,
    cycles: list[GridCycleResult],
    reference_deposit: float,
) -> pd.Series:
    """floating_pnl_curve accepts an engine's CurveBuffer (the native
    format since 2026-07-07 - see engine/curves.py), a sparse list[tuple]
    (small hand-built test fixtures) or a pre-aligned
    pd.Series (time index, one entry per source point) - the latter exists
    so a caller combining two full-tick-density curves (see
    loadtest/supervisor_worker.py) can stay in compact numpy/pandas arrays
    the whole way through instead of boxing tens of millions of (time,
    float) tuples into a Python list just to unzip them right back here -
    found 2026-07-07 as a real, self-inflicted multi-GB regression on the
    very first campaign run to use this equity-curve path at scale."""
    if isinstance(floating_pnl_curve, pd.Series):
        if floating_pnl_curve.empty:
            return pd.Series(dtype=float)
        floating_df = pd.DataFrame({
            "time": floating_pnl_curve.index.values,
            "floating_pnl": floating_pnl_curve.values,
        })
    else:
        times, floating = curve_arrays(floating_pnl_curve)
        if len(times) == 0:
            return pd.Series(dtype=float)
        floating_df = pd.DataFrame({"time": times, "floating_pnl": floating})

    closed = sorted((c for c in cycles if c.closed), key=lambda c: c.close_time)
    floating_df = floating_df.sort_values("time")

    if not closed:
        floating_df["active_balance"] = reference_deposit
        merged = floating_df
    else:
        ledger_steps = run_ledger(closed, reference_deposit)
        ledger_df = pd.DataFrame({
            "time": [s.close_time for s in ledger_steps],
            "active_balance": [s.active_balance for s in ledger_steps],
        }).sort_values("time")
        ledger_df["time"] = ledger_df["time"].astype(floating_df["time"].dtype)

        merged = pd.merge_asof(floating_df, ledger_df, on="time", direction="backward")
        merged["active_balance"] = merged["active_balance"].fillna(reference_deposit)

    merged["equity"] = merged["active_balance"] + merged["floating_pnl"]
    return merged.set_index("time")["equity"]


def ulcer_index(equity: pd.Series) -> float:
    """sqrt(mean(drawdown_pct^2)) over the whole curve - 0 for a curve that
    never dips below its running peak."""
    if equity.empty:
        return 0.0

    running_max = equity.cummax()
    drawdown_pct = (equity - running_max) / running_max * 100.0
    return float(np.sqrt((drawdown_pct ** 2).mean()))


def martin_ratio(total_profit: float, equity: pd.Series) -> float:
    """profit / Ulcer Index - a recovery_factor-style scalar that
    specifically punishes ragged/"seismic" equity, not just deep-but-brief
    drawdowns that a plain max_drawdown-based ratio would treat the same as
    a long grinding one."""
    ui = ulcer_index(equity)
    return total_profit / ui if ui > 0 else float("inf")


def _initial_ref_drawdown_episodes(values: np.ndarray, reference: float) -> dict:
    """Episodes of `values` dipping below the FIXED `reference` point (not a
    running peak like ulcer_index/max_drawdown use) - depth = reference -
    episode minimum. Mirrors report._mt5_extras's balance-curve dips loop,
    but vectorized (np.minimum.reduceat, same reduceat-across-a-gap trick
    candle_bars_from_ticks uses: reducing from one episode's start to the
    NEXT episode's start also sweeps in the intervening ABOVE-reference
    stretch, but every value there is >= reference so it can never pull the
    segment minimum down - safe to include) since this runs on tick-density
    equity curves, not a few thousand cycle-close points.

    User request (2026-07-11): MT5's own equity drawdown is measured from a
    running peak, which smears the picture once profits accumulate on the
    account - this measures against the account's actual starting capital
    instead, symmetric to the existing initial_balance_drawdown_* metrics."""
    if len(values) == 0:
        return {"max": 0.0, "avg": 0.0, "episodes": 0}
    below = values < reference
    if not below.any():
        return {"max": 0.0, "avg": 0.0, "episodes": 0}
    starts = np.flatnonzero(np.diff(below.astype(np.int8)) == 1) + 1
    if below[0]:
        starts = np.concatenate(([0], starts))
    seg_min = np.minimum.reduceat(values, starts)
    dips = reference - seg_min
    return {"max": float(dips.max()), "avg": float(dips.mean()), "episodes": int(len(dips))}


class _RefDrawdownAccumulator:
    """Incremental counterpart of _initial_ref_drawdown_episodes for
    equity_metrics_streaming's chunked walk - an episode can straddle a
    chunk boundary, so this carries (below_carry, cur_min) across update()
    calls instead of ever materializing the full curve."""

    def __init__(self, reference: float):
        self.reference = reference
        self.below_carry = False
        self.cur_min = 0.0
        self.max = 0.0
        self.sum = 0.0
        self.count = 0

    def _close(self, dip_min: float) -> None:
        dip = self.reference - dip_min
        self.max = max(self.max, dip)
        self.sum += dip
        self.count += 1

    def update(self, equity: np.ndarray) -> None:
        n = len(equity)
        if n == 0:
            return
        below = equity < self.reference
        starts = list(np.flatnonzero(np.diff(below.astype(np.int8)) == 1) + 1)
        ends = list(np.flatnonzero(np.diff(below.astype(np.int8)) == -1) + 1)
        if below[0]:
            starts = [0] + starts
        if below[-1]:
            ends = ends + [n]
        seg_min = (np.minimum.reduceat(equity, np.array(starts, dtype=np.int64))
                  if starts else np.array([]))
        runs = list(zip(starts, ends, seg_min.tolist()))

        i = 0
        if self.below_carry:
            if below[0]:
                s, e, m = runs[0]
                merged_min = min(self.cur_min, m)
                if e == n and below[-1]:
                    self.cur_min = merged_min  # still open at chunk end
                else:
                    self._close(merged_min)
                    self.below_carry = False
                i = 1
            else:
                self._close(self.cur_min)  # carried episode closed at chunk start
                self.below_carry = False

        for s, e, m in runs[i:]:
            if e == n and below[-1]:
                self.below_carry = True
                self.cur_min = m
            else:
                self._close(m)

    def finish(self) -> dict:
        if self.below_carry:
            self._close(self.cur_min)
            self.below_carry = False
        return {"max": self.max, "avg": (self.sum / self.count) if self.count else 0.0,
                "episodes": self.count}


def equity_metrics_streaming(
    times: np.ndarray,
    long_engine,
    short_engine,
    cycles: list[GridCycleResult],
    reference_deposit: float,
    chunk: int = 2_000_000,
    long_factor=None,
    short_factor=None,
    liquidated_at=None,
) -> dict:
    """The equity-curve scalars ({"ulcer_index", "max_dd_abs"}) computed in
    fixed-size chunks straight off the engines' segment representation
    (speed step 2B) - never materializing the full-length combined curve
    that build_equity_curve() + ulcer_index() needed (~10 full-tick float64
    arrays at 18.6M ticks each).

    Value-level bit-exactness vs the old path: every per-tick equity value
    is computed with the same float expressions in the same order
    (active_balance + (long + short) floating, ffill semantics identical -
    see FloatingSegments.ffill_values), and running-max / max-drawdown are
    order-independent, so max_dd_abs is BIT-IDENTICAL to the old
    (running_max - equity).max(). Only the Ulcer sum-of-squares crosses
    chunk boundaries (chunked sums vs one pairwise mean), which moves
    ulcer/martin by ~1e-12 relative - the gate's contract for these two
    metrics is a 1e-9 tolerance since 2026-07-08 (user-approved). The
    initial_equity_drawdown_* trio (2026-07-11, user request) is
    order-independent by construction (episode boundaries/minima don't
    depend on chunking - see _RefDrawdownAccumulator) so it's bit-exact
    against the single-shot curve path, not just approximate.

    long_factor / short_factor (T-465, 2026-09-27): None - every caller but
    one - leaves every number bit-identical. The fast conversion worker path
    passes Callable[[datetime64 array], ndarray], the contemporaneous-over-
    static conversion ratio at each tick, because there the balance side of
    the equity is built from cycles already priced at their deal rates and a
    static-marked floating beside it mixes units inside one sum (the farm's
    fast card of the EURCAD champion read its floor 5756.36 that way). Each
    side's floating is scaled by its own ratio (bid/ask pick per side) before
    the two are added. Per TICK, not per day: a floor sits where the
    conversion pair moves - EURCAD's is on a 45-pip USDCAD jump within one
    hour, which a day's (or an hour's) opening rate does not see.

    liquidated_at (T-481, 2026-09-28): None - every caller without a truncated
    stop-out - leaves every number bit-identical. Otherwise the instant a
    truncated stop-out liquidated the account (stop_out.truncate_cycles_at_
    breach): `cycles` then already BOOK both baskets closed at that instant at
    their floating value there and hold no cycle opened later, so from that
    tick on the account is flat and each side's floating reads zero. The raw
    engines keep simulating the unconstrained run past the breach; adding their
    floating to a balance that already holds the breach loss counted that loss
    twice (T58_EURUSD fold0 4bb33e1c, deposit 10 000: floor 25 737 with the
    truncation against 16 270 without it and 9 866 real at the breach). The
    cut is at the first tick AT OR AFTER the instant - the same tick the
    booked loss enters the balance (ffill_indices is left-inclusive), so the
    breach tick reads the real equity there and not a double count of it."""
    n = len(times)
    if n == 0:
        return {"ulcer_index": 0.0, "max_dd_abs": 0.0,
                "initial_equity_drawdown_max": 0.0, "initial_equity_drawdown_avg": 0.0,
                "initial_equity_drawdown_episodes": 0}

    closed = sorted((c for c in cycles if c.closed), key=lambda c: c.close_time)
    if closed:
        steps = run_ledger(closed, reference_deposit)
        bal_times = np.array([s.close_time for s in steps], dtype=times.dtype)
        bal_values = np.array([s.active_balance for s in steps], dtype=np.float64)
    else:
        bal_times = np.empty(0, dtype=times.dtype)
        bal_values = np.empty(0, dtype=np.float64)

    running_max = -np.inf
    sum_sq = 0.0
    count = 0
    max_dd_abs = 0.0
    ref_dd = _RefDrawdownAccumulator(reference_deposit)

    from .stop_out import ffill_indices, side_floating_chunk  # stop_out does not import equity

    # T-481: first tick of the flat (liquidated) account, n when there is none
    flat_from = n if liquidated_at is None else int(np.searchsorted(
        times, np.datetime64(liquidated_at).astype(times.dtype), side="left"))

    for lo in range(0, n, chunk):
        hi = min(lo + chunk, n)
        # same addition order as the old forward_fill(long) + forward_fill(short)
        fl_long = side_floating_chunk(long_engine, times, lo, hi)
        fl_short = side_floating_chunk(short_engine, times, lo, hi)
        if long_factor is not None:
            fl_long = fl_long * long_factor(times[lo:hi])
        if short_factor is not None:
            fl_short = fl_short * short_factor(times[lo:hi])
        floating = fl_long + fl_short
        if flat_from < hi:
            # a fresh array (the sum above), never an engine's own buffer
            floating[max(flat_from - lo, 0):] = 0.0

        if len(bal_times):
            idx = ffill_indices(bal_times, times[lo:hi])
            balance = np.where(idx >= 0, bal_values[np.clip(idx, 0, None)], reference_deposit)
        else:
            balance = np.full(hi - lo, reference_deposit)

        equity = balance + floating
        rm = np.maximum(np.maximum.accumulate(equity), running_max)
        running_max = float(rm[-1])

        dd_pct = (equity - rm) / rm * 100.0
        sum_sq += float(np.sum(dd_pct ** 2))
        count += hi - lo
        max_dd_abs = max(max_dd_abs, float((rm - equity).max()))
        ref_dd.update(equity)

    ref_stats = ref_dd.finish()
    return {
        "ulcer_index": float(np.sqrt(sum_sq / count)),
        "initial_equity_drawdown_max": ref_stats["max"],
        "initial_equity_drawdown_avg": ref_stats["avg"],
        "initial_equity_drawdown_episodes": ref_stats["episodes"],
        "max_dd_abs": max_dd_abs,
    }


def hourly_floating_extremes_converted(engine, times: np.ndarray, edge_idx: np.ndarray,
                                       factor, chunk: int = 2_000_000):
    """(min, max, close) of ONE side's floating P&L per bucket (edge_idx: tick
    indices, len = buckets + 1), every tick's static mark first scaled by
    factor(tick time) - the fast-conversion twin of the engine's
    hourly_floating_extremes (T-465, 2026-09-27).

    The static twin is analytic: inside a linear segment the value is monotone
    in the price, so its extremes sit at the price extremes. A rate that moves
    tick by tick breaks that, so here every tick is evaluated, chunk by chunk,
    through side_floating_chunk - the same forward-filled values the equity
    floor (equity_metrics_streaming with a factor) reads, so the card's hourly
    curves and its floor describe one and the same equity. Buckets without a
    tick stay NaN, as in the static twin; close is the bucket's last tick."""
    from .stop_out import side_floating_chunk  # stop_out does not import equity
    edges = np.asarray(edge_idx, dtype=np.int64)
    nh = len(edges) - 1
    vmin = np.full(nh, np.nan)
    vmax = np.full(nh, np.nan)
    vclose = np.full(nh, np.nan)
    n = len(times)
    for lo in range(0, n, chunk):
        hi = min(lo + chunk, n)
        vals = side_floating_chunk(engine, times, lo, hi) * factor(times[lo:hi])
        # pieces = the chunk cut at every bucket edge inside it; one piece per
        # non-empty bucket, so the bucket ids below are unique within a chunk
        starts = np.unique(np.concatenate(([lo], edges[(edges > lo) & (edges < hi)])))
        rel = starts - lo
        b = np.searchsorted(edges, starts, side="right") - 1
        vmin[b] = np.fmin(vmin[b], np.minimum.reduceat(vals, rel))
        vmax[b] = np.fmax(vmax[b], np.maximum.reduceat(vals, rel))
        vclose[b] = vals[np.append(rel[1:], hi - lo) - 1]
    return vmin, vmax, vclose
