"""Direct ports of the three tiered-escalation formulas
(logic/calc/calc_grid_step.mqh, calc_take_profit.mqh's get_pips/get_type,
calc_lot.mqh's get_factor) that determine grid-step, take-profit-target and
lot-multiplier as a function of how many orders are already open.

All three share the exact same shape (is_lvl1/2/3[/4] short-circuit chain,
a "stop" level that caps which lvl the recursion actually uses, a per-level
additive correction) - preserved verbatim per calc_grid_step.mqh's own
comment ("Очень важен порядок проверки условий" - the check order matters)
rather than refactored into one generic helper, so each stays a transparent,
independently-checkable match for its MQL source.
"""

from __future__ import annotations

from .settings import EngineSettings
from ..lot_tiers import LotTierSettings, cumulative_lot_multiplier as _cumulative_lot_multiplier, lot_factor as _lot_factor


def grid_step_pips(s: EngineSettings, lvl: int) -> int:
    """Port of calc_grid_step::get()."""
    if s.grid_stop != 0 and s.grid_stop < lvl:
        lvl = s.grid_stop

    is_lvl1 = s.grid_level != 0 and lvl >= s.grid_level
    is_lvl2 = s.grid_level2 != 0 and is_lvl1 and lvl >= s.grid_level2
    is_lvl3 = s.grid_level3 != 0 and is_lvl2 and lvl >= s.grid_level3

    if is_lvl3:
        result = grid_step_pips(s, lvl - (lvl - s.grid_level3 + 1))
        count = lvl + 1 - s.grid_level3
        result += count * s.grid_level3_add_pips
    elif is_lvl2:
        result = grid_step_pips(s, lvl - (lvl - s.grid_level2 + 1))
        count = lvl + 1 - s.grid_level2
        result += count * s.grid_level2_add_pips
    elif is_lvl1:
        result = s.grid_step + (s.grid_value * (lvl + 1 - s.grid_level))
    else:
        result = s.grid_step

    return result


def tp_type_for(s: EngineSettings, order_count: int) -> str:
    """Port of calc_take_profit::get_type()."""
    is_lvl3 = s.take_proffit_level3 != 0 and order_count >= s.take_proffit_level3
    return "tp_level_without_loss" if is_lvl3 else s.tp_type


def tp_pips(s: EngineSettings, order_count: int, corr_mult: float = 1.0) -> int:
    """Port of calc_take_profit::get_pips(). corr_mult (T-693 S3 take-side) multiplies the
    tier corr terms - 1.0 = neutral, bit for bit."""
    is_lvl1 = s.take_proffit_level1 != 0 and order_count >= s.take_proffit_level1
    is_lvl2 = s.take_proffit_level2 != 0 and order_count >= s.take_proffit_level2
    is_lvl3 = s.take_proffit_level3 != 0 and order_count >= s.take_proffit_level3

    if is_lvl3:
        result = s.take_proffit_level3_fix_pips
    elif is_lvl2:
        lvl1_count = s.take_proffit_level2 - 1
        lvl2_count = order_count - lvl1_count
        result = tp_pips(s, lvl1_count, corr_mult)
        result += lvl2_count * s.take_proffit_level2_corr * corr_mult
    elif is_lvl1:
        take_profit_factor = (s.take_proffit_level1_corr * corr_mult
                              * (order_count + 1 - s.take_proffit_level1))
        result = s.take_proffit + take_profit_factor
    else:
        result = s.take_proffit

    return result


def _tiers(s: EngineSettings, level2_corr_mult: float = 1.0) -> LotTierSettings:
    return LotTierSettings(
        multi_lots_level1=s.multi_lots_level1,
        multi_lots_factor=s.multi_lots_factor,
        multi_lots_level2=s.multi_lots_level2,
        multi_lots_level2_corr=s.multi_lots_level2_corr,
        level2_corr_mult=level2_corr_mult,
        multi_lots_level3=s.multi_lots_level3,
        multi_lots_level3_corr=s.multi_lots_level3_corr,
        mult4=s.mult4,
        mult4_add=s.mult4_add,
        mult_stop=s.mult_stop,
    )


def lot_factor(s: EngineSettings, lvl: int, level2_corr_mult: float = 1.0) -> float:
    """Port of calc_lot::get_factor() - the raw per-level tier value. NOT
    what actually determines lot(lvl)/base_lot for the EA's default
    mult_type - use lot_multiplier() for that."""
    return _lot_factor(_tiers(s, level2_corr_mult), lvl)


def lot_multiplier(s: EngineSettings, lvl: int, level2_corr_mult: float = 1.0) -> float:
    """lot(lvl) / base_lot - port of calc_lot::get()'s dispatch between
    get_by_last_order() (mult_type == "last_order", the EA's default -
    compounds lot_factor() across every level from 2 up to lvl) and
    get_by_min_order() (applies lot_factor(lvl) once). See lot_tiers.py's
    cumulative_lot_multiplier() docstring for why this distinction matters -
    conflating the two silently under-estimates lot size at any lvl > 2 for
    the default mult_type."""
    return _cumulative_lot_multiplier(_tiers(s, level2_corr_mult), lvl, s.mult_type)
