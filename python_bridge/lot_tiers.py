"""Direct port of logic/calc/calc_lot.mqh's get_factor() - the tiered
martingale-multiplier formula. Kept standalone (not part of the bigger
python_bridge/engine/ port planned separately) because margin_check.py needs
it right now for a cheap, MT5-free pre-flight check, well before the full
grid engine exists.

Order of the is_lvlN short-circuit chain matters (mirrors the MQL comment
in calc_lot.mqh: "Очень важен порядок проверки условий") - preserved
verbatim rather than reformulated.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class LotTierSettings:
    multi_lots_level1: int = 3      # S_MultStart / B_MultStart default
    multi_lots_factor: float = 1.4  # S_Mult / B_Mult default
    multi_lots_level2: int = 11
    multi_lots_level2_corr: float = 0.02
    level2_corr_mult: float = 1.0    # T-693 S3: the account-stress multiplier (1.0 = neutral)
    multi_lots_level3: int = 0      # 0 = disabled
    multi_lots_level3_corr: float = 0.0
    mult4: int = 0                  # 0 = disabled
    mult4_add: float = 0.0
    mult_stop: int = 0              # 0 = uncapped


def _is_lvl1(s: LotTierSettings, order_count: int) -> bool:
    return s.multi_lots_level1 != 0 and order_count >= s.multi_lots_level1


def _is_lvl2(s: LotTierSettings, order_count: int) -> bool:
    return s.multi_lots_level2 != 0 and _is_lvl1(s, order_count) and order_count >= s.multi_lots_level2


def _is_lvl3(s: LotTierSettings, order_count: int) -> bool:
    return s.multi_lots_level3 != 0 and _is_lvl2(s, order_count) and order_count >= s.multi_lots_level3


def _is_lvl4(s: LotTierSettings, order_count: int) -> bool:
    return s.mult4 != 0 and _is_lvl3(s, order_count) and order_count >= s.mult4


def cumulative_lot_multiplier(s: LotTierSettings, lvl: int, mult_type: str = "last_order") -> float:
    """lot(lvl) / base_lot - i.e. what to multiply the base lot by to get the
    actual lot at this level. NOT the same thing as lot_factor(s, lvl)
    directly except for the (non-default) "min_order" mult_type.

    Ported from calc_lot::get()/get_by_last_order()/get_by_min_order(): the
    base order (lvl==1) is never multiplied at all. For every other level,
    the EA's default mult_type (calc_lot_type_last_order, S_CalcLotType)
    COMPOUNDS lot_factor() across every level from 2 up to lvl - each new
    level's lot is the previous level's lot times that level's factor, not
    a single factor applied to the base lot. get_by_min_order() (the other,
    non-default mode) does apply lot_factor(lvl) just once - this was the
    (wrong, for the default mode) behavior margin_check.py used before this
    function existed, which silently under-estimated worst-case margin for
    any lvl > 2 since real growth compounds geometrically, e.g. with a flat
    1.4 factor: lvl 2 -> x1.4, lvl 3 -> x1.4*1.4=x1.96, lvl 4 -> x2.744, ...
    not x1.4 flat for every level past multi_lots_level1.
    """
    if lvl <= 1:
        return 1.0

    if mult_type == "last_order":
        result = 1.0
        for i in range(1, lvl):
            result *= lot_factor(s, i + 1)
        return result

    return lot_factor(s, lvl)  # "min_order" mode


def lot_factor(s: LotTierSettings, lvl: int) -> float:
    if s.mult_stop != 0 and s.mult_stop < lvl:
        lvl = s.mult_stop

    if _is_lvl4(s, lvl):
        result = lot_factor(s, lvl - (lvl - s.mult4 + 1))
        count = lvl + 1 - s.mult4
        result += count * s.mult4_add
    elif _is_lvl3(s, lvl):
        result = lot_factor(s, lvl - (lvl - s.multi_lots_level3 + 1))
        count = lvl + 1 - s.multi_lots_level3
        result += count * s.multi_lots_level3_corr
    elif _is_lvl2(s, lvl):
        result = lot_factor(s, lvl - (lvl - s.multi_lots_level2 + 1))
        count = lvl + 1 - s.multi_lots_level2
        result += count * s.multi_lots_level2_corr * s.level2_corr_mult
    elif _is_lvl1(s, lvl):
        result = s.multi_lots_factor
    else:
        result = 1.0

    return result
