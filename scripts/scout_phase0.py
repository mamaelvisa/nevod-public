# -*- coding: utf-8 -*-
"""Scout theory, PHASE 0 — the ANALYTIC scout (knowledge/SCOUT_FRAMEWORK.md;
user 2026-08-02: a live demo-bot copy is probably needless — calculations
should suffice).

State machine over minute extremes (no engine, no bot):
- a "cycle" anchors at a running maximum; depth k = how many full `step`s
  price has fallen from that anchor (grid-knee analog);
- at the FIRST touch of each depth k the analytic scout records the
  grid's bet at knee k: what happens first from the touch price — a
  retrace UP by one step (grid add closes at profit analog) or a further
  fall by one step (basket deepens);
- the cycle re-anchors when price makes a new high above the anchor
  (basket closed analog).

NULL: for a random walk P(up S before down S) = 0.5 exactly (gambler's
ruin), independent of depth k. Any systematic deviation BY DEPTH is the
mean-reversion edge the scout idea would monetize. Wilson CIs; per-year
split = OOS robustness; per-pair = transfer.

  python -X utf8 scripts/scout_phase0.py --symbol EURUSD --step-pips 20
  python -X utf8 scripts/scout_phase0.py --symbol XAUUSD --step-pct 0.5
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import adverse_runs, tick_cache  # noqa: E402

D_FROM = datetime(2022, 6, 1)
D_TO = datetime(2026, 7, 28)
MAX_K = 12


def hazard_tables(times, high, low, step: float):
    """Scout bets == discrete hazard of zigzag swing lengths.

    With the grid-like cycle reset "close on a one-step retrace", the
    knee-k bet (retrace one step before deepening one step, first arrival
    at depth k) wins exactly iff the S-threshold zigzag swing terminates
    in [k, k+1) steps given it reached k — the discrete hazard of the
    swing-length distribution. So Phase 0 needs no state machine at all:
    reuse the validated adverse_runs.zigzag and take hazards. Down-swings
    are the buy-grid's bets, up-swings the sell-grid's.

    The random-walk intuition says ~50% per step; the exact null for a
    continuous path with a running-min ratchet is subtle, so the honest
    null is EMPIRICAL: the same estimator over a GBM surrogate with the
    same per-minute volatility (--gbm)."""
    swings = adverse_runs.zigzag(times, high, low, step)
    years = {}
    for s in swings:
        L = s.extent / step
        y = int(str(s.end_time)[:4])
        years.setdefault((s.direction, y), []).append(L)
    return years


def print_hazards(by, direction: int, label: str):
    import numpy as _np
    ys = sorted({y for (d, y) in by if d == direction})
    all_l = _np.concatenate([by[(direction, y)] for y in ys]) if ys else _np.empty(0)
    print(f"\n--- {label}: hazard = P(swing ENDS at step k | reached k); "
          f"win for the grid ---")
    print(f"{'k':>3} {'ALL':>18} " + " ".join(f"{y:>12}" for y in ys))
    for k in range(1, MAX_K + 1):
        at = ((all_l >= k) & (all_l < k + 1)).sum()
        n = (all_l >= k).sum()
        if n < 5:
            break
        lo_, hi_ = wilson(int(at), int(n))
        cells = []
        for y in ys:
            a = _np.asarray(by[(direction, y)])
            nn = (a >= k).sum()
            aa = ((a >= k) & (a < k + 1)).sum()
            cells.append(f"{aa/nn*100:5.1f}({nn:5d})" if nn >= 5 else " " * 12)
        print(f"{k:>3} {at/n*100:5.1f} [{lo_*100:4.1f}-{hi_*100:4.1f}]({n:6d}) "
              + " ".join(cells))


def run_state_machine(times, high, low, step: float, log_space: bool):
    """One bet per FIRST arrival at each new max depth k of a cycle.

    The price path is reduced to integer level crossings below the cycle
    anchor (the running high): position pos = full steps below anchor.
    Knee-k bet = the direction of the NEXT crossing after the path first
    reaches depth k: up (k -> k-1, the grid's one-step retrace) = WIN,
    down (k -> k+1) = LOSS — exactly the one-step race whose random-walk
    probability is 50% at every k (gambler's ruin null).

    Minute bars lose the intrabar crossing order; resolution is
    DOWN-FIRST within a bar (all crossings reachable by the bar low are
    applied before any up-crossing by the bar high), which can only turn
    ambiguous wins into losses — a bias AGAINST the scout, documented and
    acceptable: at step >> typical minute range multi-crossing bars are
    rare. A cycle re-anchors when the bar high exceeds the anchor with
    the path fully unwound (pos == 0)."""
    years = (times.astype("datetime64[Y]").astype(np.int64) + 1970)
    n = len(high)
    anchor = high[0]
    pos = 0
    max_k = 0
    pending = None    # depth awaiting its deciding next crossing
    results = []
    for i in range(1, n):
        h, l = high[i], low[i]
        y = years[i]
        # 1) all DOWN crossings reachable by this bar's low
        d = int((anchor - l) // step)
        if d > pos:
            if pending is not None:
                results.append((y, pending, 0))   # next move was down
                pending = None
            # passing through new depths settles each as an immediate loss
            # except the deepest reached, which becomes the pending bet
            for k in range(max_k + 1, min(d, MAX_K) + 1):
                if k < d:
                    results.append((y, k, 0))
                else:
                    pending = k
            pos = d
            max_k = max(max_k, d)
        # 2) UP crossings reachable by this bar's high
        if pos > 0:
            u = int((anchor - h) // step) + (1 if (anchor - h) % step > 0 else 0)
            u = max(u, 0)
            if u < pos:
                if pending is not None:
                    results.append((y, pending, 1))   # next move was up
                    pending = None
                pos = u
        # 3) full unwind + new high: new cycle anchor
        if pos == 0 and h > anchor:
            anchor = h
            max_k = 0
    return results


def wilson(w: int, n: int):
    if n == 0:
        return float("nan"), float("nan")
    p = w / n
    z = 1.96
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - half, c + half


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--step-pips", type=float, default=0.0)
    ap.add_argument("--step-pct", type=float, default=0.0)
    ap.add_argument("--gbm", action="store_true",
                    help="also print the GBM-surrogate null (same per-minute vol)")
    args = ap.parse_args()

    times, high, low = adverse_runs.load_minute_series(args.symbol, D_FROM, D_TO)
    if args.step_pct:
        step = math.log1p(args.step_pct / 100.0)
        high, low = np.log(high), np.log(low)
        step_lbl = f"{args.step_pct:g}%"
    else:
        pip = tick_cache.load_pip_size(args.symbol)
        step = args.step_pips * pip
        step_lbl = f"{args.step_pips:g}p"

    by = hazard_tables(times, high, low, step)
    total = sum(len(v) for v in by.values())
    print(f"[scout0] {args.symbol} step={step_lbl}: {total} swings")
    print_hazards(by, -1, "DOWN swings (buy-grid bets)")
    print_hazards(by, 1, "UP swings (sell-grid bets)")

    if args.gbm:
        # GBM surrogate: minute closes ~ (high+low)/2 increments resampled
        # as iid normal with the same std; extremes approximated by the
        # close path itself (no intraminute range) - the null estimator
        # must run on the same construction to be comparable, so the real
        # series gets the same close-only treatment here
        mid = (high + low) / 2.0
        inc = np.diff(mid)
        rng = np.random.default_rng(42)
        synth = np.r_[mid[0], mid[0] + np.cumsum(
            rng.standard_normal(len(inc)) * inc.std())]
        by_r = hazard_tables(times, mid, mid, step)
        by_s = hazard_tables(times, synth, synth, step)
        print("\n=== close-only real (comparable construction) ===")
        print_hazards(by_r, -1, "DOWN close-only real")
        print("\n=== GBM surrogate null ===")
        print_hazards(by_s, -1, "DOWN GBM null")


if __name__ == "__main__":
    main()
