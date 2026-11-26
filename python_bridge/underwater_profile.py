# -*- coding: utf-8 -*-
"""Underwater profile - the CHRONIC-float counterpart to seismo and
pit_profile (user insight, 2026-07-30: "seismo 15, а эквити годами плавает,
не сильно, но почти всегда"). seismo's hang component only counts a side
floating <= -10% of deposit (HANG_MILD); pit_profile only sees REALIZED
dents after a guard force-closes. Neither reports the shallow-but-persistent
state a grid naturally sits in - floating slightly negative almost all the
time, below the -10% radar. That chronic float is the shallow-but-constant
twin of the deep-but-occasional hang: it ties up free margin, keeps true
equity below balance, and is the seedbed a real regime shift grows a deep
hang from.

Pure post-hoc from a card's hourly_curves (combined floating_close per
hour, both sides summed) - no engine, retroactive to any finished run,
exactly like pit_profile works off cycles[]. floating_close is the
end-of-hour mark; floating_min feeds the worst-case only.

Headline metrics per run:
  pct_underwater        - % of hours the combined float sits below ~0
  median_depth_pct      - typical depth WHEN underwater (% of deposit)
  p90_depth_pct         - 90th-percentile underwater depth
  worst_float_pct       - deepest intra-hour float (floating_min)
  longest_spell_hours   - longest UNBROKEN underwater stretch
  underwater_score      - time-weighted chronic severity (see _score)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

# a float this shallow is just tick noise / spread, not "underwater"
_ZERO_EPS_PCT = 0.05   # 0.05% of deposit


@dataclass
class UnderwaterProfile:
    run_id: str | None
    deposit: float
    hours: int
    pct_underwater: float          # % of hours below ~0
    median_depth_pct: float        # typical depth when underwater, % deposit
    p90_depth_pct: float
    worst_float_pct: float         # deepest intra-hour (floating_min)
    longest_spell_hours: int       # longest unbroken underwater run
    underwater_score: float        # chronic severity headline
    below_seismo_pct: float        # % time deeper than seismo's -10% (overlap)

    def as_dict(self) -> dict:
        return asdict(self)


def _combined(hourly_curves: dict, key: str) -> np.ndarray | None:
    if not hourly_curves:
        return None
    series = []
    for s in hourly_curves.values():
        arr = s.get(key)
        if not arr:
            continue
        series.append(np.array([np.nan if v is None else float(v) for v in arr], dtype=float))
    if not series:
        return None
    n = min(len(a) for a in series)
    return np.nansum([a[:n] for a in series], axis=0)


def _longest_spell(mask: np.ndarray) -> int:
    """Longest run of consecutive True in a boolean array."""
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        if cur > best:
            best = cur
    return int(best)


def profile_curves(hourly_curves: dict, deposit: float,
                   run_id: str | None = None) -> UnderwaterProfile | None:
    """Builds the underwater profile from a card's hourly_curves. None when
    the card carries no usable curves (vacuumed / older-era)."""
    close = _combined(hourly_curves, "floating_close")
    if close is None or len(close) == 0:
        return None
    fmin = _combined(hourly_curves, "floating_min")
    n = len(close)
    eps = deposit * _ZERO_EPS_PCT / 100.0
    under = close < -eps
    pct_uw = float(under.mean()) * 100.0
    if under.any():
        depths_pct = -close[under] / deposit * 100.0
        median_depth = float(np.median(depths_pct))
        p90_depth = float(np.percentile(depths_pct, 90))
    else:
        median_depth = p90_depth = 0.0
    worst = float(-(fmin if fmin is not None else close).min()) / deposit * 100.0
    longest = _longest_spell(under)
    below_seismo = float((close < -0.10 * deposit).mean()) * 100.0
    # chronic severity: time-fraction x typical depth, in "%-deposit x time"
    # units - a run underwater 80% of the time at -3% scores 2.4; one at -20%
    # scores 16. Rewards catching the shallow-but-constant AND the deep.
    score = round(pct_uw / 100.0 * median_depth, 2)
    return UnderwaterProfile(
        run_id=run_id, deposit=deposit, hours=n,
        pct_underwater=round(pct_uw, 1),
        median_depth_pct=round(median_depth, 2),
        p90_depth_pct=round(p90_depth, 2),
        worst_float_pct=round(worst, 2),
        longest_spell_hours=longest,
        underwater_score=score,
        below_seismo_pct=round(below_seismo, 1),
    )


def profile_card(path: str) -> UnderwaterProfile | None:
    """Convenience: load a catalog card and profile its hourly_curves."""
    import json
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    tr = (doc.get("test_runs") or [{}])[0]
    m = tr.get("metrics", tr) or {}
    hc = m.get("hourly_curves")
    if not hc:
        return None
    return profile_curves(hc, float(tr.get("deposit") or m.get("deposit") or 10000.0),
                          run_id=doc.get("run_id") or doc.get("center_run_id"))
