"""Direct port of logic/calc/calc_gap.mqh::is_gap().

distance_points/step_points are both already in points (mirrors the MQL call
sites, which pass layer_market::to_points(...) results, not raw pips) -
gap_min_pips is converted to points here via points_per_pip so the caller
never has to think about the pips/points distinction itself.
"""

from __future__ import annotations

from .settings import EngineSettings


def is_gap(s: EngineSettings, distance_points: float, step_points: float, points_per_pip: float) -> bool:
    if s.gap_min_pips != 0:
        return distance_points - step_points >= s.gap_min_pips * points_per_pip
    return distance_points - step_points >= (step_points / 100.0) * s.gap_min_percent
