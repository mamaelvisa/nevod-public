# -*- coding: utf-8 -*-
"""Pit profile - the balance-curve counterpart to seismo (user insight,
2026-07-27 night): an account guard like CloseAllOrdersByDrawdownMoney CUTS
the floating-drawdown episodes seismo measures, so seismo turns green while
the BALANCE curve grows staircase pits of realized losses. Seismo is not
wrong - it measures shaking; this measures the dents the shaking left after
being force-realized.

Pure post-hoc: works from the cycles[] already stored in every catalog card
(close_time + profit), no engine involvement, applicable retroactively to
any finished campaign. A pit is a drawdown of the RECONSTRUCTED balance
curve (deposit + cumsum of closed-cycle profits, ordered by close_time):
it opens when balance drops below its running high, bottoms at the local
trough, and closes when the running high is regained (or never - an
unrecovered tail). Guard-tagging: if the cycle at a pit's deepest step
carries close_reason other than "tp", the pit is attributed to that reason
(older cards store None for force closes; this campaign's cards are ~all
"tp", so attribution is best-effort by design).

Key aggregates per run:
    pit_count           pits deeper than min_depth (default 1% of deposit)
    worst_pit / _pct    deepest pit in $ and % of deposit
    pit_cost            sum of pit depths, $ - total staircase damage
    pit_cost_ratio      pit_cost / gross_gain (share of climbing eaten by pits)
    max_recovery_days   longest high-to-high healing time among recovered pits
    unrecovered         final deficit vs the last balance high (open pit tail)
    pit_score           0-100 composite for quick table scanning (higher = worse):
                        50%% depth term (worst_pit_pct vs 30%% of deposit cap)
                        + 30%% cost term (pit_cost_ratio vs 1.0 cap)
                        + 20%% healing term (max_recovery_days vs 90d cap)
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict

import numpy as np


@dataclass
class Pit:
    start: str          # last moment at the running high
    bottom: str         # deepest point
    end: str | None     # recovery moment; None = never recovered
    depth: float        # $ from running high to bottom
    depth_pct: float    # depth / deposit * 100
    recovery_days: float | None
    reason: str | None  # close_reason of the deepest step, if not "tp"


@dataclass
class PitProfile:
    run_id: str | None
    deposit: float
    pit_count: int
    worst_pit: float
    worst_pit_pct: float
    pit_cost: float
    pit_cost_ratio: float
    max_recovery_days: float | None
    unrecovered: float
    pit_score: float
    pits: list = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["pits"] = [asdict(p) if isinstance(p, Pit) else p for p in self.pits]
        return d


def profile_cycles(cycles: list[dict], deposit: float,
                   run_id: str | None = None,
                   min_depth_pct: float = 1.0) -> PitProfile:
    """Builds the pit profile from a card's cycles[] list."""
    rows = [(c.get("close_time"), float(c.get("profit") or 0.0), c.get("close_reason"))
            for c in (cycles or [])
            if c.get("closed") and c.get("close_time") is not None]
    rows.sort(key=lambda r: r[0])
    if not rows:
        return PitProfile(run_id, deposit, 0, 0.0, 0.0, 0.0, 0.0, None, 0.0, 0.0)

    t = np.array([np.datetime64(r[0]) for r in rows])
    profits = np.array([r[1] for r in rows], dtype=float)
    reasons = [r[2] for r in rows]
    bal = deposit + np.cumsum(profits)
    gross_gain = float(profits[profits > 0].sum()) or 1.0
    min_depth = deposit * min_depth_pct / 100.0

    pits: list[Pit] = []
    run_high = deposit
    high_i = -1              # index of the step where the running high was set
    in_pit = False
    bottom_i = -1
    bottom_v = None
    for i in range(len(bal)):
        if bal[i] >= run_high:
            if in_pit:
                depth = run_high - bottom_v
                if depth >= min_depth:
                    rec_days = float((t[i] - t[high_i]) / np.timedelta64(1, "D")) if high_i >= 0 else None
                    reason = reasons[bottom_i] if reasons[bottom_i] not in (None, "tp") else (
                        None if reasons[bottom_i] == "tp" else reasons[bottom_i])
                    pits.append(Pit(str(t[high_i]) if high_i >= 0 else str(t[0]),
                                    str(t[bottom_i]), str(t[i]),
                                    round(depth, 2), round(100 * depth / deposit, 2),
                                    round(rec_days, 1) if rec_days is not None else None,
                                    reason))
                in_pit = False
            run_high = bal[i]
            high_i = i
        else:
            if not in_pit:
                in_pit = True
                bottom_i, bottom_v = i, bal[i]
            elif bal[i] < bottom_v:
                bottom_i, bottom_v = i, bal[i]
    unrecovered = 0.0
    if in_pit:
        depth = run_high - bottom_v
        unrecovered = round(float(run_high - bal[-1]), 2)
        if depth >= min_depth:
            reason = reasons[bottom_i] if reasons[bottom_i] not in (None, "tp") else None
            pits.append(Pit(str(t[high_i]) if high_i >= 0 else str(t[0]),
                            str(t[bottom_i]), None,
                            round(depth, 2), round(100 * depth / deposit, 2),
                            None, reason))

    worst = max((p.depth for p in pits), default=0.0)
    cost = sum(p.depth for p in pits)
    recs = [p.recovery_days for p in pits if p.recovery_days is not None]
    max_rec = max(recs) if recs else None
    depth_term = min(1.0, (worst / deposit) / 0.30)          # 30% of deposit caps the term
    cost_term = min(1.0, (cost / gross_gain))                # pits ate all climbing = cap
    heal_term = min(1.0, (max_rec or 0.0) / 90.0)            # a quarter-year healing = cap
    score = round(100 * (0.5 * depth_term + 0.3 * cost_term + 0.2 * heal_term), 1)
    return PitProfile(run_id, deposit, len(pits), round(worst, 2),
                      round(100 * worst / deposit, 2), round(cost, 2),
                      round(cost / gross_gain, 3), max_rec, unrecovered, score,
                      pits)


def profile_card(path: str, min_depth_pct: float = 1.0) -> PitProfile | None:
    """Pit profile of a catalog card's newest test_run (None when the card
    has no usable cycles - pruned/errored trials)."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for tr in reversed(doc.get("test_runs") or []):
        if tr.get("error") or not tr.get("cycles"):
            continue
        deposit = float(tr.get("deposit") or 10000.0)
        return profile_cycles(tr["cycles"], deposit,
                              run_id=doc.get("run_id"), min_depth_pct=min_depth_pct)
    return None
