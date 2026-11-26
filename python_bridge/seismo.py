"""Seismo-score: how "seismically dangerous" a run's balance behavior is
(user's 2026-07-08 spec). A grid config can post a great-looking balance
curve while (1) one side's basket HANGS deep underwater and the opposite
side quietly earns the headline profit, (2) the growth tempo is ragged -
the lion's share earned in one month, then flat, and/or (3) the profit was
really made by two-three dangerous (deep) grids. This module turns the
per-side hourly curves persisted since task #9 (hourly_curves in every
catalog document) plus the closed-cycle list into transparent components
and one 0-100 screening scalar.

The score is a SCREENING heuristic, not a fitted model: every component is
kept in the output so the analysis can re-weight without recomputation.
Higher = more dangerous. Default weights: 40 hang / 30 tempo / 30
concentration.
"""

from __future__ import annotations

import numpy as np

HANG_MILD = 0.10    # side floating <= -10% of deposit counts as "hanging"
HANG_SEVERE = 0.25  # ... <= -25%: severe


def _hang_components(hourly_curves: dict, deposit: float) -> dict:
    depth_max = 0.0
    hours_total = 0
    hours_mild = 0
    hours_severe = 0
    hours_masked = 0

    sides = [s for s in ("long", "short") if s in hourly_curves]
    if sides:
        n = len(hourly_curves[sides[0]]["hour_epoch"])
        hours_total = n
        fmin = {s: np.array([np.nan if v is None else v for v in hourly_curves[s]["floating_min"]],
                            dtype=np.float64) for s in sides}
        fclose = {s: np.array([np.nan if v is None else v for v in hourly_curves[s]["floating_close"]],
                              dtype=np.float64) for s in sides}
        for s in sides:
            depth = -fmin[s] / deposit  # positive = underwater fraction of deposit
            depth_max = max(depth_max, float(np.nanmax(depth)) if np.isfinite(depth).any() else 0.0)
        mild_any = np.zeros(n, dtype=bool)
        severe_any = np.zeros(n, dtype=bool)
        masked = np.zeros(n, dtype=bool)
        for s in sides:
            hanging = -fmin[s] / deposit >= HANG_MILD
            hanging &= np.isfinite(fmin[s])
            mild_any |= hanging
            severe_any |= hanging & (-fmin[s] / deposit >= HANG_SEVERE)
            other = [o for o in sides if o != s]
            if other:
                oc = fclose[other[0]]
                masked |= hanging & np.isfinite(oc) & (oc >= 0.0)
        hours_mild = int(mild_any.sum())
        hours_severe = int(severe_any.sum())
        hours_masked = int(masked.sum())

    frac = lambda h: round(h / hours_total, 4) if hours_total else 0.0
    return {
        "hang_depth_max": round(depth_max, 4),
        "hang_hours_frac_10": frac(hours_mild),
        "hang_hours_frac_25": frac(hours_severe),
        "masked_hang_frac": frac(hours_masked),
    }


def _tempo_components(cycles: list) -> dict:
    """Monthly profit shares over CLOSED cycles: max share and a
    Herfindahl-style evenness index (1/n_months = perfectly even, 1.0 =
    everything in one month). Only meaningful when total profit > 0."""
    closed = [c for c in cycles if getattr(c, "closed", None) or (isinstance(c, dict) and c.get("closed"))]

    def _profit(c):
        return c["profit"] if isinstance(c, dict) else c.profit

    def _month(c):
        t = c["close_time"] if isinstance(c, dict) else c.close_time
        return str(np.datetime64(t, "M"))

    total = sum(_profit(c) for c in closed)
    if not closed or total <= 0:
        return {"max_month_share": None, "months_hhi": None, "n_months": 0}

    by_month: dict[str, float] = {}
    for c in closed:
        by_month[_month(c)] = by_month.get(_month(c), 0.0) + _profit(c)
    pos = np.array([v for v in by_month.values() if v > 0], dtype=np.float64)
    shares = pos / pos.sum()
    return {
        "max_month_share": round(float(shares.max()), 4),
        "months_hhi": round(float((shares ** 2).sum()), 4),
        "n_months": len(by_month),
    }


def _concentration_components(cycles: list) -> dict:
    closed = [c for c in cycles if getattr(c, "closed", None) or (isinstance(c, dict) and c.get("closed"))]

    def _profit(c):
        return c["profit"] if isinstance(c, dict) else c.profit

    def _levels(c):
        return c["levels"] if isinstance(c, dict) else c.levels

    total = sum(_profit(c) for c in closed)
    if not closed or total <= 0:
        return {"top3_cycle_share": None, "deep_cycle_share": None, "n_cycles": len(closed)}

    profits = sorted((_profit(c) for c in closed), reverse=True)
    top3 = sum(profits[:3]) / total
    deep = sum(_profit(c) for c in closed if _levels(c) >= 4) / total
    return {
        "top3_cycle_share": round(float(top3), 4),
        "deep_cycle_share": round(float(deep), 4),
        "n_cycles": len(closed),
    }


def seismo_components(hourly_curves: dict, cycles: list, reference_deposit: float) -> dict:
    """All components + the combined 0-100 score. cycles may be
    GridCycleResult objects (worker) or the catalog documents' dicts
    (scripts/seismo_report.py) - both shapes are accepted."""
    out = {}
    out.update(_hang_components(hourly_curves or {}, reference_deposit))
    out.update(_tempo_components(cycles or []))
    out.update(_concentration_components(cycles or []))

    # --- combined score (transparent, re-weightable) ------------------------
    # hang: depth capped at 50% of deposit, scaled by how long it hung;
    # below the mild threshold it's normal grid breathing, not a hang
    if out["hang_depth_max"] < HANG_MILD:
        hang = 0.0
    else:
        hang = min(out["hang_depth_max"] / 0.50, 1.0) \
            * (0.5 + 0.5 * min(out["hang_hours_frac_10"] * 4.0, 1.0))
    # tempo: max_month_share of 0.2 (5 even months) -> 0; 1.0 -> 1
    mms = out["max_month_share"]
    tempo = max(0.0, (mms - 0.2) / 0.8) if mms is not None else 0.0
    # concentration: top3 share of 0.25 -> 0; 1.0 -> 1
    t3 = out["top3_cycle_share"]
    conc = max(0.0, (t3 - 0.25) / 0.75) if t3 is not None else 0.0

    out["seismo_score"] = round(40.0 * hang + 30.0 * tempo + 30.0 * conc, 1)
    return out
