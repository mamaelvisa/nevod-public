# -*- coding: utf-8 -*-
"""Single source of truth for turning an Optuna trial into a SupervisorConfig
(2026-07-11 search-space expansion) - used by BOTH optimize_supervisor_config.py
(slow, real-MT5) and optimize_supervisor_config_fast.py (fast, Python engine,
the one actually used per LAB_MANUAL.md), replacing their previously
hand-duplicated `objective()`/`_suggest_config()` sampling blocks. One place
to add a field means the two pipelines can no longer silently drift apart.

Only ACTIVE fields get a real `trial.suggest_*()` call - Optuna's own
per-trial cost scales with how many dimensions a trial actually samples, not
with how big TUNABLE_FIELDS is. Most real campaigns vary 2-4 fields (user
2026-07-11: "львиная доля оптимизаций крутит 2-4 параметра"); everything
else is a plain attribute copy from `baseline` (default: EA-shipped values,
or pass SupervisorConfig.load_best(symbol) to explore a few axes around an
already-learned config). suggest_config() never calls trial.suggest_* for a
field outside `active_fields`, so the search space Optuna's sampler actually
has to model is exactly as big as the operator asked for.

Bounds priority per field:
1. SEARCH_BANDS (config.search_band(symbol)) for the 4 pip-denominated
   fields that were ALREADY symbol-segmented before this expansion
   (grid_step_base_pips/take_proffit_base_pips/grid_add_pips_base/
   grid_level2_add_pips_base) - kept exactly as before for campaign
   comparability, not touched by this expansion.
2. LADDER_BANDS for the 4 symbol-agnostic knee-index/coefficient ladder
   fields that already had their own hand-picked band.
3. AUTHOR_RANGES (scripts/harvest_optimization_ranges.py - real ranges the
   original EA author armed in saved .set optimization runs) for every
   other new numeric field.
4. A small hardcoded fallback for fields AUTHOR_RANGES has no entry for
   (hour/minute/day window fields - MQL5 ushort/enum but practically
   0-23/0-59/0-6).
"""
from __future__ import annotations

import math

import re
from typing import TYPE_CHECKING

from .config import (
    AUTHOR_RANGES,
    LADDER_BANDS,
    PER_SIDE_EA_INPUTS,
    PER_SIDE_STATIC_FIELDS,
    SupervisorConfig,
    TUNABLE_FIELDS,
    search_band,
)

if TYPE_CHECKING:
    import optuna

# The 5 DYNAMIC tiered base fields (flow through policy.py's
# build_overrides(), not PER_SIDE_STATIC_FIELDS) -> EA input name, for
# AUTHOR_RANGES lookup on the 3 that aren't already SEARCH_BANDS-covered.
_DYNAMIC_EA_NAMES = {
    "grid_step_base_pips": "GridStep",
    "take_proffit_base_pips": "TakeProffit",
    "multi_lots_factor_base": "Mult",
    "mult_stop_base": "MultStop",
    "max_lot_base": "MaxLotCoef",
}
# Already symbol-segmented via SEARCH_BANDS - keep using that, not AUTHOR_RANGES.
_SEARCH_BAND_DYNAMIC_FIELDS = {"grid_step_base_pips", "take_proffit_base_pips"}
_SEARCH_BAND_STATIC_FIELDS = {"grid_add_pips_base", "grid_level2_add_pips_base"}

# SANE per-field bands that OVERRIDE the raw AUTHOR_RANGES harvest for
# fields whose harvested range is a dangerous artifact (2026-07-29, when
# multi_lots_factor was added to the tuned set): AUTHOR_RANGES["Mult"] is
# (1, 60) - a martingale lot multiplier of 60 blows the deposit in one
# grid (level 5 = 60^4x the base lot). config.py itself declares the sane
# bound multi_lots_factor_min=1.0 / max=3.0; we cap the SEARCH at 2.5 for
# trial efficiency (uniform sampling up to 3.0 wastes trials on
# near-certain margin-prune blowups), covering flat(1.0)..aggressive(2.5)
# incl. the risk-relevant region today's guard/derisk work highlighted.
# take_proffit_level1_corr: AUTHOR_RANGES carries (1, 10) - the community
# never tried a NEGATIVE corr, while the measured optimum is -2 (T-133:
# monotone curve, better than base at 10/10 configs, default +1 sits on the
# wrong side of the axis). The author band cuts off the paying half - the
# same failure T-120 measured on the take band. Both signs stay in the band
# so the sampler can refute the measurement rather than inherit it.
# level1 itself is sampled in a coupled block (0 or 2..cap - OnInit).
_SANE_STATIC_BANDS = {"multi_lots_factor_base": (1.0, 2.5),
                      "take_proffit_level1_corr_base": (-2, 2),
                      # 0 = tier off; 2..5 = tier start (1 is illegal per
                      # OnInit and remapped in the coupled block; 5 <= any
                      # sampled max_open_orders, so the cap never narrows)
                      "take_proffit_level1_base": (0, 5),
                      # T-167: the NOLOSS knee (tier 3 start) and its fix.
                      # AUTHOR_RANGES["TakeProffit_Level2"] is (0, 10) while
                      # the knees T-131 actually measured are 8 / 11 / 14 at
                      # a ceiling of 15 - the author band cuts TWO of the
                      # three measured points off the axis, so the field was
                      # nominally tunable and effectively unsearchable. 15 is
                      # NATIVE_MAX_OPEN_ORDERS' practical ceiling here; the
                      # coupled block below narrows it to this side's own
                      # max_open_orders and to > level1 (OnInit's rule).
                      "take_proffit_level3_base": (0, 15),
                      # ...and its fix in pips: the author band (0, 10)
                      # starts BELOW the legal floor - OnInit demands
                      # fix >= take_profit_control_noloss_fixpips (3 by
                      # default, config.py), so a third of that band was a
                      # guaranteed validate() prune. 3 is also the value
                      # T-131 measured (FIX_PIPS = 3, the floor itself).
                      "take_proffit_level3_fix_pips_base": (3, 10)}

# NEVOD-ONLY EXIT AXES (T-167, 2026-08-26) - bands for the two searchable
# members of the paying exit family. They have no EA input name, hence no
# AUTHOR_RANGES entry, hence no bounds at all before this table: _bounds_for()
# would have raised KeyError and suggest_config() would have died on the first
# trial. Every bound below is a MEASURED point, not a guess.
#
# close_basket_at_floating_money (T-150 threshold ladder, T-160 pairs, T-162
# gold ladder). Measured thresholds and their income-per-floor: 2 -> 0.0664
# (the best of ALL family measurements), 10 -> 0.0547, 30 -> 0.0308, which is
# already back at the base's own 0.0317, i.e. the lever has faded out by 30.
# So the band stops at 10 and does not waste trials on the measured dead zone.
# The LOWER end is 0 and that is not cosmetic: T-162 measured this same lever
# on gold and found it NEGATIVE at every rung (income per floor 0.0136 at the
# base falling monotonically to 0.0067 at 0.1 dollars, worse than base on 9 of
# 10 legs) - a band that cannot express "off" would force a lever the evidence
# says is harmful on that symbol. Sampled on a 0.1 step (see _suggest_one) so
# 0 is actually reachable and so every measured rung - 0.1 / 0.3 / 0.5 / 1 /
# 2 / 10 - is exactly representable.
#
# close_basket_at_level (T-101/T-022 depth table, T-131 knees, T-160 pairs).
# The measured value is 13 against a ceiling of 15, and knees 8 / 11 / 14 were
# all legal and measured in T-131 - so the band must reach the ceiling, and
# the coupled block below caps it at this side's own max_open_orders (a knee
# above the ceiling can never be reached and would be a silent no-op axis).
# 0 = off, the base arm of every one of those sweeps.
_NEVOD_ONLY_BANDS = {"close_basket_at_floating_money_base": (0.0, 10.0),
                     "close_basket_at_level_base": (0, 15)}

# Money-denominated nevod-only axes sampled on a fixed step rather than
# continuously - same argument as lots_base/max_lot_base's volume grid: a
# threshold of 1.9834... dollars is not a different experiment from 2.0, it
# just reads as noise in the card. 0.1 is the finest rung any measurement
# used (T-162's gold ladder bottom).
_MONEY_STEP_FIELDS = {"close_basket_at_floating_money_base": 0.1}

_GLOBAL_EA_NAMES = {
    "candles_for_open_first_order": "CandlesToOpen1Order",
    "candles_for_open_first_order_min_pips": "CandlesToOpen1Order_MinPips",
    "candles_for_open_first_order_max_pips": "CandlesToOpen1Order_MaxPips",
    "vol_candle_max_size": "VolCandleMaxSize",
    "vol_stop_trade_timing": "VolStopTradeTimining",
    "take_profit_control_noloss_fixpips": "TakeProffitControlNoLossFixPips",
    "gap_max_stop_orders": "GapMaxStopOrders",
    "gap_min_distance_from_market": "GapMinDistanceFromMarket",
    "min_time_step": "MinTimeStep",
    # Added 2026-07-12 (GUI request: Setka-name unification) - real EA
    # names confirmed against a real .set file (sets/5-коленные сеты/
    # EA_-_Setka_v1.43_-....set), not guessed: ea_name_for() previously
    # returned None for these even though they ARE real EA inputs (just
    # never added to this table before - unlike the ADX/probe fields,
    # which have no .set line at all, see the module docstring below).
    "gap_control": "GapControl",
    "candles_for_open_first_order_open_close": "CandlesToOpen1Order_OpenClose",
    "revers_signal_to_open_first_order": "ReversSignalToOpen1Order",
    "close_all_orders_daily_hour": "CloseAllOrders_EveryDay_Hour",
    "close_all_orders_daily_minute": "CloseAllOrders_EveryDay_Minute",
    "trade_start_day": "TradeStartDay",
    "trade_start_hour": "TradeStartHour",
    "trade_start_minute": "TradeStartMinute",
    "trade_end_day": "TradeEndDay",
    "trade_end_hour": "TradeEndHour",
    "trade_end_minute": "TradeEndMinute",
}

# The 80 intraday_{first_order,stop_trade}_window{1..10}_{start,end}_
# {hour,minute} fields follow a fixed, mechanical EA-name pattern
# (IntraDay{N}{Start,End}{Hour,Minute} / IntraDayStopTrade{N}{...}, real
# .set file confirmed 2026-07-12) - a regex beats hand-writing 80 dict
# entries and can't typo one of them.
_INTRADAY_FIELD_RE = re.compile(
    r"^intraday_(first_order_window|stop_trade_window)(\d+)_(start|end)_(hour|minute)$")
_INTRADAY_EA_PREFIX = {"first_order_window": "IntraDay", "stop_trade_window": "IntraDayStopTrade"}


def _intraday_ea_name(cfg_field: str) -> str | None:
    m = _INTRADAY_FIELD_RE.match(cfg_field)
    if not m:
        return None
    kind, n, edge, unit = m.groups()
    return f"{_INTRADAY_EA_PREFIX[kind]}{n}{edge.capitalize()}{unit.capitalize()}"
_GUARD_EA_NAMES = {
    "guard_no1order_by_drawdown_percent": "No1Order_ByDrawdownPercent",
    "guard_stop_trade_by_drawdown_percent": "StopTrade_ByDrawdownPercent",
    "guard_stop_trade_by_drawdown_percent_off": "StopTrade_ByDrawdownPercent_Off",
    "guard_stop_trade_by_drawdown_money": "StopTrade_ByDrawdownMoney",
    "guard_stop_trade_by_drawdown_money_off": "StopTrade_ByDrawdownMoney_Off",
    "guard_close_all_by_profit_percent": "CloseAllOrders_ByProfitPercent",
    "guard_close_all_by_profit_money": "CloseAllOrders_ByProfitMoney",
    "guard_close_all_by_drawdown_percent": "CloseAllOrders_ByDrawdownPercent",
    "guard_close_all_by_drawdown_money": "CloseAllOrders_ByDrawdownMoney",
    "guard_bite_by_drawdown_percent": "BiteOrder_ByDrawdownPercent",
    "guard_bite_interval_sec": "BiteOrder_IntervalSec",
}
# Hour/minute/day window fields - not in the .set library's ||-ranges
# (they're almost always all-zero/disabled in real files), MQL5 type is
# ushort/enum but the real domain is a clock/weekday component.
_HOUR_FIELDS_SUFFIX = ("_hour",)
_MINUTE_FIELDS_SUFFIX = ("_minute",)
_DAY_FIELDS_SUFFIX = ("_day",)

# Mirrors trading_block_optimizer.py's own _WEEKLY_WINDOW_FIELDS (not
# imported - that module imports suggest_config FROM here, so importing
# back would be circular; same one-line-duplicate discipline used
# elsewhere in this project for small mirrored constants).
_WEEKLY_WINDOW_FIELDS = ("trade_start_day", "trade_start_hour", "trade_start_minute",
                         "trade_end_day", "trade_end_hour", "trade_end_minute")

_ENUM_CHOICES = {
    "tp_type": ["tp_avg", "tp_level_without_loss"],
    "gap_control": ["no_gap", "inc_lot", "op_stop"],
}

# max_open_orders_base is deliberately excluded from config.PER_SIDE_EA_INPUTS
# (see that dict's own comment in config.py: optimize_supervisor_config.py
# emits B_/S_MaxOpenOrders as an always-explicit dedicated parameter, not
# through per_side_tester_inputs() - re-adding it there would make that
# function ALSO emit a second, redundant B_/S_MaxOpenOrders line). The
# bounds lookup below still needs an EA name for it, so it gets its own
# small mapping instead of reusing PER_SIDE_EA_INPUTS - found 2026-07-12:
# suggest_config(active_fields=("max_open_orders_base_buy", ...)) raised
# KeyError, so "tune everything" (all of TUNABLE_FIELDS) couldn't even be
# tried without crashing on this one field.
_PER_SIDE_BOUNDS_ONLY_EA_NAMES = {"max_open_orders_base": "MaxOpenOrders"}

# Recommended default active set (2026-07-11): NOT arbitrary - ranked by
# scripts/harvest_optimization_ranges.py's n_armed(Y) count, i.e. how often
# the ORIGINAL AUTHOR actually armed each field in a real saved optimization
# run. MaxLotCoef(11)/MinLot(9)/MultStart(9)/GridStep(9)/GridStep_AddPips(8)/
# Mult(6) map to these buy/sell pairs - almost exactly this project's
# pre-expansion default tunable set, which is itself a good sign it was
# already pointed at the right axes.
DEFAULT_ACTIVE_FIELDS = (
    "max_lot_base_buy", "max_lot_base_sell",
    "lots_base_buy", "lots_base_sell",
    "mult_start_base_buy", "mult_start_base_sell",
    "grid_step_base_pips_buy", "grid_step_base_pips_sell",
    # ADDED 2026-07-29 (user directive "б" after spotting TP/mult_stop/
    # multi_lots_factor were FROZEN at defaults 18/6/1.35 across all 600
    # configs): these three core strategy levers were excluded from the
    # author-frequency-ranked set, so every trial ran the same TP, stop,
    # and martingale. multi_lots_factor especially - today's guard/derisk
    # work found per-side martingale reduction is the single best risk
    # lever, yet the optimizer never explored it. Now tuned (multi_lots_
    # factor on a SANE 1.0-2.5 band, see _SANE_STATIC_BANDS).
    "take_proffit_base_pips_buy", "take_proffit_base_pips_sell",
    "mult_stop_base_buy", "mult_stop_base_sell",
    "multi_lots_factor_base_buy", "multi_lots_factor_base_sell",
    # ADDED 2026-08-24 (operator directive 23.08, T-139): the tiered-take
    # axis. corr without level1 is INERT (tiers.py:53 - not read while
    # level1 == 0; the T-138 mini paid for that lesson), so the pair ships
    # together: level1 arms the tier, corr sets its slope.
    "take_proffit_level1_base_buy", "take_proffit_level1_base_sell",
    "take_proffit_level1_corr_base_buy", "take_proffit_level1_corr_base_sell",
    # ADDED 2026-08-30 (T-176 follow-up). The exit family was put into
    # TUNABLE_FIELDS and the epoch v3 stamp was issued - but TUNABLE_FIELDS
    # is only the ALLOWED list; the campaign tunes THIS one. The first real
    # campaign after the merge proved it: 86 cards, each of the four new
    # axes at exactly one value, and that value zero. The worktree mini that
    # "proved" the merge had passed the fields explicitly, so it measured a
    # path no campaign takes. A guard that watches the wrong place is the
    # same failure it exists to prevent - the second time in a day.
)

#: T-176, ИЗМЕРЕНО И ЗАКРЫТО 30.08. Семья выходов ЛЕЖИТ В TUNABLE_FIELDS -
#: то есть искать её МОЖНО, - но по умолчанию она НЕ перебирается, и это
#: сознательное решение по замеру, а не забывчивость.
#:
#: Парные кампании EURCAD на одном окне, отличие только в пространстве:
#: чемпион со старым набором дал 7 окон из 8 вне выборки и медиану +426;
#: чемпион с семьёй выходов удвоил балл на отборе (доход/пол 4.86 -> 8.74) и
#: проиграл ВСЕ десять окон, медиана -525. Причина - целевая функция делит
#: доход на ПОЛ, а семья выходов это рычаги ПОЛА: оптимизатор купил балл,
#: сжав знаменатель.
#:
#: Исправленная функция (capped_income - деньги при потолке пола) помогает,
#: но НЕ ЛЕЧИТ: тот же каталог, чемпион по ней - 4 окна из 10 и медиана -280
#: вместо 0 из 10 и -525. Лучше, и всё равно проигрыш семье.
#:
#: Поэтому: доступ есть у того, кто попросит явно (active_fields=...), а
#: умолчание чистое. Запрет прозой не работает - следующая кампания просто
#: повторит; закрыто кодом. Сторож - tests/test_t176_search_space_live.py.
EXIT_FAMILY_FIELDS = (
    "close_basket_at_floating_money_base_buy",
    "close_basket_at_floating_money_base_sell",
    "close_basket_at_level_base_buy", "close_basket_at_level_base_sell",
    "take_proffit_level3_base_buy", "take_proffit_level3_base_sell",
    "take_proffit_level3_fix_pips_base_buy",
    "take_proffit_level3_fix_pips_base_sell",
)


def _dataclass_field_type(name: str) -> type:
    t = SupervisorConfig.__dataclass_fields__[name].type
    return {"int": int, "float": float, "bool": bool, "str": str}.get(t, float)


def _bounds_for(cfg_field: str, symbol: str) -> tuple[float, float]:
    """(lo, hi) for a numeric SupervisorConfig field - see module docstring
    for the priority chain."""
    is_side = cfg_field.endswith("_buy") or cfg_field.endswith("_sell")
    base = cfg_field[:-4] if cfg_field.endswith("_buy") else (
        cfg_field[:-5] if cfg_field.endswith("_sell") else cfg_field)

    if is_side:
        if base in _SANE_STATIC_BANDS:
            return _SANE_STATIC_BANDS[base]
        # T-167: nevod-only exit axes have no EA name and so no AUTHOR_RANGES
        # entry - their bands come from the measurements, see _NEVOD_ONLY_BANDS
        if base in _NEVOD_ONLY_BANDS:
            return _NEVOD_ONLY_BANDS[base]
        if base in _SEARCH_BAND_DYNAMIC_FIELDS or base in _SEARCH_BAND_STATIC_FIELDS:
            return search_band(symbol)[base]
        if base in LADDER_BANDS:
            return LADDER_BANDS[base]
        if base in _DYNAMIC_EA_NAMES:
            return AUTHOR_RANGES[_DYNAMIC_EA_NAMES[base]]
        if base in PER_SIDE_EA_INPUTS:
            ea_name = PER_SIDE_EA_INPUTS[base]
            if ea_name in AUTHOR_RANGES:
                return AUTHOR_RANGES[ea_name]
        if base in _PER_SIDE_BOUNDS_ONLY_EA_NAMES:
            return AUTHOR_RANGES[_PER_SIDE_BOUNDS_ONLY_EA_NAMES[base]]
        raise KeyError(f"no bounds known for per-side field {cfg_field!r} (base {base!r})")

    if cfg_field in _GLOBAL_EA_NAMES and _GLOBAL_EA_NAMES[cfg_field] in AUTHOR_RANGES:
        return AUTHOR_RANGES[_GLOBAL_EA_NAMES[cfg_field]]
    if cfg_field in _GUARD_EA_NAMES and _GUARD_EA_NAMES[cfg_field] in AUTHOR_RANGES:
        return AUTHOR_RANGES[_GUARD_EA_NAMES[cfg_field]]
    if cfg_field.endswith(_HOUR_FIELDS_SUFFIX):
        return (0, 23)
    if cfg_field.endswith(_MINUTE_FIELDS_SUFFIX):
        return (0, 59)
    if cfg_field.endswith(_DAY_FIELDS_SUFFIX):
        return (0, 6)  # MQL day-of-week: 0=Sunday..6=Saturday
    raise KeyError(f"no bounds known for global field {cfg_field!r}")


def ea_name_for(cfg_field: str) -> str | None:
    """Real EA input name for a TUNABLE_FIELDS entry (e.g. "GridStep" for
    "grid_step_base_pips_buy") - reuses the exact per-side/global/guard
    lookup chain _bounds_for() uses, so a caller that wants a field's
    real-EA identity (python_bridge/staged_search.py's author-armed
    importance proxy, I1 meta-optimization design 2026-07-12) never needs a
    second table that could drift from the bounds one.

    Returns None only for fields with genuinely NO real .set-file
    counterpart: the ADX pair (adx_trend_threshold/adx_release_threshold/
    use_adx_gate) and the probe fields (probe_level_threshold/
    probe_cut_multiplier) are Nevod-only synthetic knobs invented on the
    Python side - confirmed 2026-07-12 by grepping every .set file this
    repo has for ADX/probe input names and finding none. Joined 2026-08-26
    (T-167) by the two searchable exit axes, close_basket_at_floating_money_
    base_* and close_basket_at_level_base_*: the real Setka v1.43 has no
    such input OR behaviour, so returning None here is what keeps the .set
    export honest now that the optimizer is allowed to choose them - the
    export gate reads setka_incompatibility_reasons(), which reports both,
    and static_engine_settings() zeroes them regardless. Every other field
    now resolves to a real name, including IntraDay windows (regex, see
    _intraday_ea_name()) and the boolean/enum globals added 2026-07-12 -
    Callers should treat None as "no real Setka parameter, don't show a
    checkbox for it" (param_catalog(), the GUI's picker), not an error."""
    is_side = cfg_field.endswith("_buy") or cfg_field.endswith("_sell")
    base = cfg_field[:-4] if cfg_field.endswith("_buy") else (
        cfg_field[:-5] if cfg_field.endswith("_sell") else cfg_field)

    if is_side:
        if base in _DYNAMIC_EA_NAMES:
            return _DYNAMIC_EA_NAMES[base]
        if base in PER_SIDE_EA_INPUTS:
            return PER_SIDE_EA_INPUTS[base]
        if base in _PER_SIDE_BOUNDS_ONLY_EA_NAMES:
            return _PER_SIDE_BOUNDS_ONLY_EA_NAMES[base]
        return None

    if cfg_field in _GLOBAL_EA_NAMES:
        return _GLOBAL_EA_NAMES[cfg_field]
    if cfg_field in _GUARD_EA_NAMES:
        return _GUARD_EA_NAMES[cfg_field]
    intraday = _intraday_ea_name(cfg_field)
    if intraday:
        return intraday
    return None


def _suggest_one(trial: "optuna.Trial", cfg_field: str, symbol: str,
                 field_bounds: "dict | None" = None):
    if cfg_field in ("candles_for_open_first_order_open_close", "revers_signal_to_open_first_order",
                     "use_adx_gate"):
        return trial.suggest_categorical(cfg_field, [True, False])

    base = cfg_field[:-4] if cfg_field.endswith("_buy") else (
        cfg_field[:-5] if cfg_field.endswith("_sell") else cfg_field)
    for enum_name, choices in _ENUM_CHOICES.items():
        if base.startswith(enum_name):
            return trial.suggest_categorical(cfg_field, choices)

    py_type = _dataclass_field_type(cfg_field)
    lo, hi = _bounds_for(cfg_field, symbol)
    # operator-supplied bounds from the GUI parameter picker (2026-07-25) OVERRIDE
    # AUTHOR_RANGES for this field - a real narrowing/widening of the sampled
    # interval, not the old display-only Старт/Конец. Guarded: both ends present
    # and lo<=hi (a degenerate/inverted entry falls back to AUTHOR_RANGES rather
    # than crashing optuna). int fields still sample as int over the override.
    if field_bounds and cfg_field in field_bounds:
        clo, chi = field_bounds[cfg_field]
        if clo is not None and chi is not None and clo <= chi:
            lo, hi = clo, chi
    if py_type is int:
        return trial.suggest_int(cfg_field, int(lo), int(hi))
    # VOLUME-QUANTIZED fields (2026-07-27, user-approved): lots_base /
    # max_lot_base execute through NormalizeLots on the broker's 0.01 volume
    # step, so every sample inside one step is the SAME trade - continuous
    # sampling burned trials on synonyms (all lots_base in [0.010, 0.0199]
    # trade 0.01) and the raw floats (0.014665...) read as nonsense in the
    # config. Sample straight on the executable grid; param_hash/dedup now
    # collapse synonyms too. Broker census: volume_step=0.01 on all 28 pairs.
    if base in ("lots_base", "max_lot_base"):
        qlo = max(0.01, round(float(lo) / 0.01) * 0.01)
        qhi = max(qlo, round(float(hi) / 0.01) * 0.01)
        return trial.suggest_float(cfg_field, qlo, qhi, step=0.01)
    # T-167: money-denominated nevod-only axes on their measured step, so
    # "off" (0.0) is actually drawable and the measured rungs land exactly
    # (see _MONEY_STEP_FIELDS).
    if base in _MONEY_STEP_FIELDS:
        step = _MONEY_STEP_FIELDS[base]
        qlo = round(float(lo) / step) * step
        qhi = max(qlo, round(float(hi) / step) * step)
        return trial.suggest_float(cfg_field, qlo, qhi, step=step)
    return trial.suggest_float(cfg_field, float(lo), float(hi))


def suggest_config(
    trial: "optuna.Trial",
    symbol: str,
    timeframe: str,
    use_probe: bool,
    active_fields: tuple[str, ...] = DEFAULT_ACTIVE_FIELDS,
    baseline: SupervisorConfig | None = None,
    field_bounds: "dict | None" = None,
    field_overrides: "dict | None" = None,
) -> SupervisorConfig:
    """Builds ONE trial's SupervisorConfig: every field in active_fields
    gets a real trial.suggest_*() call (so Optuna's sampler only ever models
    those dimensions); everything else is copied from `baseline` (default:
    SupervisorConfig(symbol, timeframe) - the EA's own shipped defaults).
    Pass SupervisorConfig.load_best(symbol) as baseline to explore a few
    axes around an already-learned config instead of from scratch.

    Unknown field names in active_fields raise immediately (typo guard - a
    silently-ignored field name would optimize a smaller space than the
    operator asked for without any error).

    field_bounds ({cfg_field: (lo, hi)}, 2026-07-25 GUI picker): per-field
    operator overrides of the sampled numeric interval, replacing the
    AUTHOR_RANGES default. Honored by the generic numeric fields (via
    _suggest_one) AND by the start-side / independent ranges of the coupled
    blocks (weekly + intraday start_hour/start_day, probe_level/cut); the
    coupled END fields stay start-relative (their range is derived, not an
    independent bound). ADX is archived (_ARCHIVED_FIELDS) so it is not offered.

    field_overrides ({cfg_field: value}, 2026-07-25 GUI "Значение"): pin a
    NON-optimized field to an operator value (bool/enum/number) instead of the
    baseline default - applied to cfg right after the baseline copy, skipping
    any field that is itself active (those get sampled)."""
    unknown = set(active_fields) - set(TUNABLE_FIELDS)
    if unknown:
        raise ValueError(f"active_fields contains unknown field(s): {sorted(unknown)} "
                          f"(not in config.TUNABLE_FIELDS)")

    base = baseline if baseline is not None else SupervisorConfig(symbol=symbol, timeframe=timeframe)
    cfg = SupervisorConfig(**{f.name: getattr(base, f.name)
                              for f in SupervisorConfig.__dataclass_fields__.values()
                              if f.name not in ("symbol", "timeframe")},
                           symbol=symbol, timeframe=timeframe)
    cfg.use_probe = use_probe

    active = set(active_fields)

    # baseline "Значение" overrides (2026-07-25 GUI picker, --field-overrides):
    # pin a NON-optimized field to an operator-chosen value (e.g. gap_control=
    # op_stop) instead of the baseline default. Active fields are skipped (they
    # get sampled), unknown names ignored.
    if field_overrides:
        for _fn, _fv in field_overrides.items():
            if _fn in SupervisorConfig.__dataclass_fields__ and _fn not in active:
                setattr(cfg, _fn, _fv)

    # honor a picker custom bound on a coupled/special field where it does not
    # break the field's ordering (start-side + independent ranges); the coupled
    # END fields stay start-relative. Returns (lo, hi) coerced to the defaults'
    # types so suggest_int keeps getting ints.
    def _b(name, lo, hi):
        if field_bounds and name in field_bounds:
            clo, chi = field_bounds[name]
            if clo is not None and chi is not None and clo <= chi:
                return type(lo)(clo), type(hi)(chi)
        return lo, hi

    # coupled END field: honor the custom UPPER bound but keep the start-relative
    # lower bound (end >= start), so a custom bound narrows an end range without
    # breaking the ordering. Clamped to >= lo so optuna never gets hi<lo.
    def _bhi(name, lo, default_hi):
        hi = default_hi
        if field_bounds and name in field_bounds:
            _, chi = field_bounds[name]
            if chi is not None:
                hi = type(default_hi)(chi)
        return max(lo, hi)

    # adx_trend/release_threshold keep the existing hysteresis-gap coupling
    # (sampling them fully independently wastes trials on adx_release >=
    # adx_trend, which validate() then prunes) whenever EITHER is active.
    if "adx_trend_threshold" in active or "adx_release_threshold" in active:
        cfg.adx_trend_threshold = trial.suggest_float("adx_trend_threshold", 20.0, 40.0)
        gap = trial.suggest_float("adx_hysteresis_gap", 3.0, 10.0)
        cfg.adx_release_threshold = cfg.adx_trend_threshold - gap

    _handled_separately = {"adx_trend_threshold", "adx_release_threshold",
                           "probe_level_threshold", "probe_cut_multiplier"}

    # Same wasted-trial problem as adx above, for the weekly trade window
    # (trading_block_optimizer.py's DEFAULT_BLOCK_FIELDS): sampling all 6
    # fields fully independently means validate()'s day/hour/minute
    # ordering checks (config.py, 2026-07-16 task #68 - the real EA's
    # OnInit requires end_day>=start_day, and same-day end_hour>=
    # start_hour/end_minute>start_minute) prune a large fraction of
    # trials, which starved trading_block_optimizer's search of any real
    # variation in practice. Only kicks in when ALL 6 are active together
    # (the only real caller today) - any OTHER partial combination keeps
    # sampling independently exactly as before.
    _weekly_coupled = active.issuperset(_WEEKLY_WINDOW_FIELDS)
    if _weekly_coupled:
        cfg.trade_start_day = trial.suggest_int("trade_start_day", *_b("trade_start_day", 0, 6))
        cfg.trade_end_day = trial.suggest_int(
            "trade_end_day", cfg.trade_start_day, _bhi("trade_end_day", cfg.trade_start_day, 6))
        cfg.trade_start_hour = trial.suggest_int("trade_start_hour", *_b("trade_start_hour", 0, 23))
        if cfg.trade_start_day == cfg.trade_end_day:
            cfg.trade_end_hour = trial.suggest_int(
                "trade_end_hour", cfg.trade_start_hour, _bhi("trade_end_hour", cfg.trade_start_hour, 23))
            if cfg.trade_start_hour == cfg.trade_end_hour:
                cfg.trade_start_minute = trial.suggest_int("trade_start_minute", *_b("trade_start_minute", 0, 58))
                cfg.trade_end_minute = trial.suggest_int(
                    "trade_end_minute", cfg.trade_start_minute + 1,
                    _bhi("trade_end_minute", cfg.trade_start_minute + 1, 59))
            else:
                cfg.trade_start_minute = trial.suggest_int("trade_start_minute", *_b("trade_start_minute", 0, 59))
                cfg.trade_end_minute = trial.suggest_int("trade_end_minute", *_b("trade_end_minute", 0, 59))
        else:
            cfg.trade_end_hour = trial.suggest_int("trade_end_hour", *_b("trade_end_hour", 0, 23))
            cfg.trade_start_minute = trial.suggest_int("trade_start_minute", *_b("trade_start_minute", 0, 59))
            cfg.trade_end_minute = trial.suggest_int("trade_end_minute", *_b("trade_end_minute", 0, 59))
        _handled_separately.update(_WEEKLY_WINDOW_FIELDS)

    # Same fix for any fully-active intraday window slot (both families,
    # any of the 10 slots) - config.py's same task #68 pass added an
    # end_hour>=start_hour (and same-hour end_minute>=start_minute) check
    # there too.
    for family in ("intraday_first_order", "intraday_stop_trade"):
        for n in range(1, 11):
            prefix = f"{family}_window{n}"
            suffixes = (f"{prefix}_start_hour", f"{prefix}_start_minute",
                        f"{prefix}_end_hour", f"{prefix}_end_minute")
            if not active.issuperset(suffixes):
                continue
            sh = trial.suggest_int(f"{prefix}_start_hour", *_b(f"{prefix}_start_hour", 0, 23))
            eh = trial.suggest_int(f"{prefix}_end_hour", sh, _bhi(f"{prefix}_end_hour", sh, 23))
            if sh == eh:
                sm = trial.suggest_int(f"{prefix}_start_minute", *_b(f"{prefix}_start_minute", 0, 59))
                em = trial.suggest_int(f"{prefix}_end_minute", sm, _bhi(f"{prefix}_end_minute", sm, 59))
            else:
                sm = trial.suggest_int(f"{prefix}_start_minute", *_b(f"{prefix}_start_minute", 0, 59))
                em = trial.suggest_int(f"{prefix}_end_minute", *_b(f"{prefix}_end_minute", 0, 59))
            cfg.__setattr__(f"{prefix}_start_hour", sh)
            cfg.__setattr__(f"{prefix}_end_hour", eh)
            cfg.__setattr__(f"{prefix}_start_minute", sm)
            cfg.__setattr__(f"{prefix}_end_minute", em)
            _handled_separately.update(suffixes)

    # Same wasted-trial problem as adx/weekly/intraday above - and by far the
    # most expensive instance of it. Prune census over T13's ten CADJPY folds
    # (2026-08-07): 1180 of 1485 trials, 79.5% of the entire optimization
    # budget, died on this ONE rule, leaving ~28 real evaluations per
    # 150-trial fold and a Pareto front of 3 points. The EA's OnInit requires
    # MultStop <= MaxOpenOrders (config.py: "can never actually be reached"),
    # but max_open_orders_base is a BOUNDS-ONLY field - never sampled, so it
    # sits at the baseline's 15 - while mult_stop draws from AUTHOR_RANGES
    # (0, 37). Only 16 of 38 values are feasible per side, so both sides
    # survive with probability (16/38)^2 = 18%, which is exactly the 18.5%
    # completion rate the census measured. Bound the draw by this side's own
    # max_open_orders instead of drawing then pruning - the same
    # start-relative idiom the weekly/intraday windows already use, and NOT a
    # clamp (clamping would pile ~60% of the mass onto max_open_orders itself
    # and quietly bias the search toward "never stop early").
    # ...and for that cap to mean anything it has to be THIS trial's cap.
    # max_open_orders_base is read by FOUR coupled blocks below (mult_stop/
    # mult_start, the level1 tier start, T-167's level3 knee and its ladder
    # cutoff), each of them via getattr(cfg, ...) - but when the field is
    # itself active it used to be drawn later, in the generic loop, so every
    # one of those blocks capped against the BASELINE ceiling and the trial
    # ended up with a knee above its own ceiling (T-167 test caught exactly
    # that: close_basket_at_level=12 against max_open_orders=6, a knee no
    # basket can ever reach - the silent no-op axis this task exists to
    # prevent). Draw it first, once, and let the blocks below read it.
    for _side in ("buy", "sell"):
        _fn = f"max_open_orders_base_{_side}"
        if _fn in active and _fn not in _handled_separately:
            setattr(cfg, _fn, _suggest_one(trial, _fn, symbol, field_bounds))
            _handled_separately.add(_fn)

    # T-180: lots_base FIRST, then max_lot_base BOUNDED BY IT - same ordering
    # argument as max_open_orders above, and the same failure it prevents.
    #
    # max_lot is a dimensionless COEFFICIENT, but the engine rounds the
    # product max_lot * lots_base onto the broker's 0.01 volume grid
    # (tick_core.py:686-688 then _normalize_lot). When the product lands
    # below half a step it normalizes to 0.00, and EVERY martingale add on
    # that side books a ZERO-VOLUME order: the side stops trading while its
    # phantom orders still occupy max_open_orders slots and still advance the
    # level counter that widens the grid.
    #
    # This was not exotic, it was the norm: of 2 251 scored cards in
    # V6_EURCAD_V2, 957 (43 percent) carried such a side - and among the TOP
    # 100 by income/floor it was 100 OF 100. The objective actively hunted
    # them, because a side that does not trade has no drawdown, so the floor
    # is small and the ratio is high. Eleven of the twenty champions we had
    # already judged were degenerate this way.
    #
    # Bound the draw instead of drawing then pruning (the idiom used above
    # for mult_stop): the lowest coefficient whose product still normalizes
    # to at least one volume step.
    for _side in ("buy", "sell"):
        _lots_fn = f"lots_base_{_side}"
        if _lots_fn in active and _lots_fn not in _handled_separately:
            setattr(cfg, _lots_fn, _suggest_one(trial, _lots_fn, symbol,
                                                field_bounds))
            _handled_separately.add(_lots_fn)
        _ml_fn = f"max_lot_base_{_side}"
        if _ml_fn not in active or _ml_fn in _handled_separately:
            continue
        _lots = getattr(cfg, _lots_fn, None)
        _lo, _hi = _bounds_for(_ml_fn, symbol)
        if _lots and float(_lots) > 0:
            # need normalize(coef * lots) >= 0.01, i.e. coef >= 0.005 / lots
            # (half-up rounding), taken onto the same 0.01 coefficient grid
            _need = 0.005 / float(_lots)
            _lo = max(float(_lo), math.ceil(_need / 0.01) * 0.01)
        if _hi is not None and _lo > float(_hi):
            _lo = float(_hi)                      # полоса вырождена - берём край
        _qlo = max(0.01, round(_lo / 0.01) * 0.01)
        _qhi = max(_qlo, round(float(_hi) / 0.01) * 0.01)
        setattr(cfg, _ml_fn,
                trial.suggest_float(_ml_fn, _qlo, _qhi, step=0.01))
        _handled_separately.add(_ml_fn)

    for _side in ("buy", "sell"):
        _moo = getattr(cfg, f"max_open_orders_base_{_side}", None)
        if not isinstance(_moo, int) or _moo <= 0:
            continue
        for _fam in ("mult_stop_base", "mult_start_base"):
            _fn = f"{_fam}_{_side}"
            if _fn not in active or _fn in _handled_separately:
                continue
            _lo, _hi = _b(_fn, *_bounds_for(_fn, symbol))
            _lo, _hi = int(_lo), min(int(_hi), _moo)
            if _hi < _lo:
                # an operator bound entirely above max_open_orders: honor the
                # HARD rule, not the soft preference, and stay valid
                _lo = _hi = _moo
            setattr(cfg, _fn, trial.suggest_int(_fn, _lo, _hi))
            _handled_separately.add(_fn)

    # T-139 (operator directive 23.08): tiered-take start. The real EA's
    # OnInit demands take_proffit_level1 == 0 (tier off) OR > 1 and
    # <= max_open_orders - a naive band would emit the illegal 1 and
    # run_one_trial refuses the whole config. Sample 0..min(5, side cap)
    # and remap 1 -> 2, the earliest legal tier start, where corr bites
    # hardest (tiers.py: tp(n) = take + corr*(n + 1 - level1) from
    # n >= level1). The 1/(hi+1) extra mass on 2 is acknowledged and
    # preferred over a validity prune that would waste the trial.
    for _side in ("buy", "sell"):
        _fn = f"take_proffit_level1_base_{_side}"
        if _fn not in active or _fn in _handled_separately:
            continue
        _moo = getattr(cfg, f"max_open_orders_base_{_side}", None)
        _cap = _moo if isinstance(_moo, int) and _moo > 0 else 5
        _dlo, _dhi = _bounds_for(_fn, symbol)   # declared band, ONE source
        _lo, _hi = _b(_fn, int(_dlo), min(int(_dhi), _cap))
        _v = trial.suggest_int(_fn, int(_lo), max(int(_lo), int(_hi)))
        setattr(cfg, _fn, 2 if _v == 1 else _v)
        _handled_separately.add(_fn)

    # T-167, the NOLOSS knee (tier 3 start) and its fix in pips. Same shape
    # as the level1 block above and for the same reason: OnInit demands
    # take_proffit_level3 == 0 (tier off) OR > take_proffit_level1 and
    # <= max_open_orders, and a naive draw over the band would hand
    # run_one_trial an invalid config instead of a measurement. Runs AFTER
    # the level1 block so it reads the value this very trial just chose.
    for _side in ("buy", "sell"):
        _moo = getattr(cfg, f"max_open_orders_base_{_side}", None)
        _cap = _moo if isinstance(_moo, int) and _moo > 0 else 15
        _l1 = getattr(cfg, f"take_proffit_level1_base_{_side}", 0) or 0
        _fn = f"take_proffit_level3_base_{_side}"
        if _fn in active and _fn not in _handled_separately:
            _dlo, _dhi = _bounds_for(_fn, symbol)
            _lo, _hi = _b(_fn, int(_dlo), min(int(_dhi), _cap))
            _v = trial.suggest_int(_fn, int(_lo), max(int(_lo), int(_hi)))
            if _v != 0 and _v <= _l1:
                # a positive draw expresses "tier 3 ON" - repair it up to the
                # first LEGAL knee rather than letting the trial die, exactly
                # like the ladder repair below. If no legal knee fits under
                # the ceiling, the honest answer is "off", not a clamp onto
                # the ceiling itself (that would pile mass on one value).
                _v = _l1 + 1 if _l1 + 1 <= _cap else 0
            setattr(cfg, _fn, int(_v))
            _handled_separately.add(_fn)
        _fnf = f"take_proffit_level3_fix_pips_base_{_side}"
        if _fnf in active and _fnf not in _handled_separately:
            _dlo, _dhi = _bounds_for(_fnf, symbol)
            _lo, _hi = _b(_fnf, int(_dlo), int(_dhi))
            # OnInit's floor is the GLOBAL noloss fix, which a campaign may
            # itself be tuning - read it off cfg rather than assuming the 3
            # the band was written against.
            _floor = getattr(cfg, "take_profit_control_noloss_fixpips", 3) or 0
            _lo = max(int(_lo), int(_floor))
            setattr(cfg, _fnf, trial.suggest_int(_fnf, _lo, max(_lo, int(_hi))))
            _handled_separately.add(_fnf)

    # T-167, the ladder cutoff (close_basket_at_level). Nevod-only, so there
    # is no OnInit rule to satisfy - but a knee ABOVE this side's own
    # max_open_orders can never be reached by a basket, which would make the
    # axis look busy in the journal while doing nothing. Cap it at the
    # ceiling for the same reason mult_stop is capped above: a silent no-op
    # axis is the failure this whole task exists to prevent.
    for _side in ("buy", "sell"):
        _fn = f"close_basket_at_level_base_{_side}"
        if _fn not in active or _fn in _handled_separately:
            continue
        _moo = getattr(cfg, f"max_open_orders_base_{_side}", None)
        _cap = _moo if isinstance(_moo, int) and _moo > 0 else 15
        _dlo, _dhi = _bounds_for(_fn, symbol)
        _lo, _hi = _b(_fn, int(_dlo), min(int(_dhi), _cap))
        setattr(cfg, _fn, trial.suggest_int(_fn, int(_lo), max(int(_lo), int(_hi))))
        _handled_separately.add(_fn)

    for field_name in active_fields:
        if field_name in _handled_separately:
            continue  # handled above/below as coupled pairs or probe-gated
        setattr(cfg, field_name, _suggest_one(trial, field_name, symbol, field_bounds))

    if use_probe and ("probe_level_threshold" in active or "probe_cut_multiplier" in active):
        if "probe_level_threshold" in active:
            cfg.probe_level_threshold = trial.suggest_int(
                "probe_level_threshold", *_b("probe_level_threshold", 1, 8))
        if "probe_cut_multiplier" in active:
            cfg.probe_cut_multiplier = trial.suggest_float(
                "probe_cut_multiplier", *_b("probe_cut_multiplier", 0.2, 0.9))

    # LADDER STRUCTURAL REPAIR (2026-07-28, live prune storm): the EA requires
    # GridStep_Level2 = 0 (off) or STRICTLY above GridLevel, but the sampler
    # draws the two independently - ~25% of the first 500 ladder trials burned
    # as validate() prunes on exactly this rule. A positive draw expresses
    # "level2 ON", so repair it up to the first VALID rung instead of letting
    # the trial die (0 stays 0 = off).
    for _side in ("buy", "sell"):
        _l2 = getattr(cfg, f"grid_level2_start_base_{_side}", None)
        _gl = getattr(cfg, f"grid_level_base_{_side}", None)
        _moo = getattr(cfg, f"max_open_orders_base_{_side}", None) or 15
        if isinstance(_l2, (int, float)) and isinstance(_gl, (int, float)):
            if 0 < _l2 <= _gl:
                _l2 = int(_gl) + 1
            # the EA's OnInit also caps Level2 starts at MaxOpenOrders
            # (2026-07-28, mode-A campaign prune census)
            if _l2 > _moo:
                _l2 = int(_moo)
            setattr(cfg, f"grid_level2_start_base_{_side}", int(_l2))
        # MultLevel2 twin (same OnInit rule, same prune census): 0=off, or
        # STRICTLY above MultStart and <= MaxOpenOrders
        _ml2 = getattr(cfg, f"multi_lots_level2_start_base_{_side}", None)
        _ms = getattr(cfg, f"mult_start_base_{_side}", None)
        if isinstance(_ml2, (int, float)) and isinstance(_ms, (int, float)):
            if 0 < _ml2 <= _ms:
                _ml2 = int(_ms) + 1
            if _ml2 > _moo:
                _ml2 = int(_moo)
            setattr(cfg, f"multi_lots_level2_start_base_{_side}", int(_ml2))

    return cfg


# Boolean toggles suggest_config()/_suggest_one() samples via
# suggest_categorical([True, False]) rather than a numeric range - listed
# here too so param_catalog() (below) can mark them "choices", not "no
# bounds known" (a missing bounds entry would otherwise be indistinguishable
# from "this field genuinely has no evidence").
_BOOL_CHOICE_FIELDS = ("candles_for_open_first_order_open_close",
                       "revers_signal_to_open_first_order", "use_adx_gate")

# The 4 coupled/probe-gated fields suggest_config() samples with its own
# hardcoded literal bounds (see the coupling comment above and the
# probe-gated block) instead of going through _bounds_for() - duplicated
# here so param_catalog() can report accurate bounds for them too.
# adx_release_threshold has no bounds of its own (it's DERIVED as
# adx_trend_threshold - a 3..10 gap sampled separately) - the range shown
# here is the resulting reachable interval, for display purposes only.
_SPECIAL_BOUNDS = {
    "adx_trend_threshold": (20.0, 40.0),
    "adx_release_threshold": (10.0, 37.0),
    "probe_level_threshold": (1, 8),
    "probe_cut_multiplier": (0.2, 0.9),
}

# ADX archived 2026-07-25 (user: эффективность не доказана, работы много -
# отложено как не срочное). The engine/config code stays (dormant), but these
# fields are NOT offered in the parameter picker so nobody selects them for
# tuning; GUI campaigns also force the ADX gate OFF (adx_gate=false). Un-archive
# by dropping this set + restoring the Реализм checkbox if ADX is ever revisited.
_ARCHIVED_FIELDS = ("adx_trend_threshold", "adx_release_threshold", "use_adx_gate")


# Category + within-category order matching a REAL Setka v1.43 .set file's
# own field order and section grouping (ground truth: sets/5-коленные
# сеты/EA_-_Setka_v1.43_-_20180512_-_GBPUSD_M1_1K_83_Y-37___RF1.35_
# #617Y_1.1.16-09.05.18_t2444_5cr_StopDD-1900-va40pud.set, read directly
# 2026-07-12 - GUI request "порядок как в setka, с разбивкой на
# категории"). Bare EA names (no S_/B_ prefix) - the same name serves both
# the _sell and _buy TUNABLE_FIELDS entry; _setka_sort_key() below places
# the _sell one first within a category, matching the real file's
# SELL-block-then-BUY-block layout, not simple alphabetical/declared order.
#
# Fields the real .set file has but TUNABLE_FIELDS doesn't expose
# (TradeSell/TradeBuy/MagicNumber/AddComment/ReflectSellSettingsToBuy/
# S_B_OpenFirstOrder/S_B_CloseAllOrders/S_B_PauseOnClose/CurrencyBlock/
# OpenFirstOrderTF/VolCandleTF - the last two deliberately excluded per
# this module's own docstring, timeframe selection) are simply absent
# here - this table only needs to RANK what this project actually exposes.
#
# BiteOrder_ByDrawdownPercent/IntervalSec are NOT in the v1.43 reference
# file - a later EA revision added them (real, confirmed via .opt caches
# under sets/ referencing "Setka v1.54") - placed at the end of the guards
# category since that's their obvious home; NOT verified against a real
# v1.54 .set line position (none exists in this repo to check against).
_SETKA_ORDER: tuple[tuple[str, str], ...] = (
    ("Фильтры входа", "MaxSpread"),
    ("Фильтры входа", "MaxSpreadStopTradingTimining"),
    ("Фильтры входа", "MinLeverage"),
    ("Фильтры входа", "MinTimeStep"),
    ("Фильтры входа", "MaxTradePairs"),
    ("Контроль по просадке (guards)", "No1Order_ByDrawdownPercent"),
    ("Контроль по просадке (guards)", "StopTrade_ByDrawdownPercent"),
    ("Контроль по просадке (guards)", "StopTrade_ByDrawdownPercent_Off"),
    ("Контроль по просадке (guards)", "StopTrade_ByDrawdownMoney"),
    ("Контроль по просадке (guards)", "StopTrade_ByDrawdownMoney_Off"),
    ("Контроль по просадке (guards)", "CloseAllOrders_ByProfitPercent"),
    ("Контроль по просадке (guards)", "CloseAllOrders_ByProfitMoney"),
    ("Контроль по просадке (guards)", "CloseAllOrders_ByDrawdownPercent"),
    ("Контроль по просадке (guards)", "CloseAllOrders_ByDrawdownMoney"),
    ("Контроль по просадке (guards)", "BiteOrder_ByDrawdownPercent"),
    ("Контроль по просадке (guards)", "BiteOrder_IntervalSec"),
    ("Сетка", "MaxOpenOrders"),
    ("Сетка", "GridStep"),
    ("Сетка", "GridLevel"),
    ("Сетка", "GridStep_AddPips"),
    ("Сетка", "GridStep_Level2"),
    ("Сетка", "GridStep_Level2_AddPips"),
    ("Сетка", "Grid3"),
    ("Сетка", "Grid3Add"),
    ("Сетка", "GridStop"),
    ("Лот", "CurrencyForMinLot"),
    ("Лот", "MinLot"),
    ("Лот", "Mult"),
    ("Лот", "MultStart"),
    ("Лот", "MultLevel2"),
    ("Лот", "MultCorr"),
    ("Лот", "MultLevel3"),
    ("Лот", "MultСorrLevel3"),  # real file has a mangled/Cyrillic-C name - kept verbatim
    ("Лот", "Mult3"),
    ("Лот", "Mult3Add"),
    ("Лот", "MultStop"),
    ("Лот", "MaxLotCoef"),
    ("Тейк-профит", "TakeProffitType"),
    ("Тейк-профит", "TakeProffit"),
    ("Тейк-профит", "TakeProffit_Level1"),
    ("Тейк-профит", "TakeProffit_Level1Corr"),
    ("Тейк-профит", "TakeProffit_Level1_5"),
    ("Тейк-профит", "TakeProffit_Level1_5Corr"),
    ("Тейк-профит", "TakeProffit_Level2"),
    ("Тейк-профит", "TakeProffit_Level2FixPips"),
    ("Вход без индикатора", "CandlesToOpen1Order"),
    ("Вход без индикатора", "CandlesToOpen1Order_OpenClose"),
    ("Вход без индикатора", "CandlesToOpen1Order_MinPips"),
    ("Вход без индикатора", "CandlesToOpen1Order_MaxPips"),
    ("Вход без индикатора", "ReversSignalToOpen1Order"),
    ("Гэпы", "GapControl"),
    ("Гэпы", "GapMaxStopOrders"),
    ("Гэпы", "GapMinDistanceFromMarket"),
    ("Гэпы", "GapMinPips"),
    ("Гэпы", "GapMinPercent"),
    ("Гэпы", "GapLotKoef"),
    ("Гэпы", "GapLastOrderKoef"),
    ("Фильтр объёма", "VolCandleMaxSize"),
    ("Фильтр объёма", "VolStopTradeTimining"),
    ("Расписание: неделя", "TradeStartDay"),
    ("Расписание: неделя", "TradeStartHour"),
    ("Расписание: неделя", "TradeStartMinute"),
    ("Расписание: неделя", "TradeEndDay"),
    ("Расписание: неделя", "TradeEndHour"),
    ("Расписание: неделя", "TradeEndMinute"),
) + tuple(
    ("Расписание: окна первого входа", f"IntraDay{n}{edge}{unit}")
    for n in range(1, 11) for edge in ("Start", "End") for unit in ("Hour", "Minute")
) + tuple(
    ("Расписание: остановка торговли", f"IntraDayStopTrade{n}{edge}{unit}")
    for n in range(1, 11) for edge in ("Start", "End") for unit in ("Hour", "Minute")
) + (
    ("Расписание: закрытие всех", "CloseAllOrders_EveryDay_Hour"),
    ("Расписание: закрытие всех", "CloseAllOrders_EveryDay_Minute"),
    ("Прочее", "TakeProffitControlTiming"),
    ("Прочее", "TakeProffitControlNoLossFixPips"),
    ("Прочее", "FinalGridDate"),
    ("Прочее", "GlobalParamsUpdateTiming"),
    ("Прочее", "LogVerbose"),
)
_SETKA_CATEGORY_BY_EA_NAME = {ea: cat for cat, ea in _SETKA_ORDER}
_SETKA_INDEX_BY_EA_NAME = {ea: i for i, (_cat, ea) in enumerate(_SETKA_ORDER)}
NEVOD_ONLY_CATEGORY = "Nevod-only (нет в Setka)"


def _setka_sort_key(field: str, ea_name: str | None) -> tuple:
    """(category_rank, side_rank, name_rank) - side_rank puts a per-side
    field's _sell entry before its _buy entry within the same category,
    matching the real .set file's SELL-block-then-BUY-block layout."""
    if ea_name is None:
        return (len(_SETKA_ORDER) + 1, 0, field)
    side_rank = 1 if field.endswith("_buy") else 0
    name_rank = _SETKA_INDEX_BY_EA_NAME.get(ea_name, len(_SETKA_ORDER))
    return (name_rank, side_rank, field)


def setka_category(field: str, ea_name: str | None) -> str:
    """Category label matching the real .set file's own section grouping
    - NEVOD_ONLY_CATEGORY for the fields with no real EA representation
    at all (ADX/probe, plus the T-167 exit axes - see ea_name_for()'s
    docstring), "Прочее (без категории)" for the (should be none, safety
    net) case of a field with a real EA name this table hasn't been taught
    to place yet. The picker showing a field under this heading is exactly
    the visible half of the export-honesty rule: it is searchable AND it
    has no .set line, and both halves are true at once."""
    if ea_name is None:
        return NEVOD_ONLY_CATEGORY
    return _SETKA_CATEGORY_BY_EA_NAME.get(ea_name, "Прочее (без категории)")


def setka_incompatibility_reasons(cfg: "SupervisorConfig") -> list[str]:
    """Real Setka-export compatibility check (2026-07-12, GUI request) -
    NOT a placeholder: `set_converter.py::export_to_set()`'s own docstring
    already documents that a vanilla .set is inherently static and can't
    express this project's ADX-gated/probe-gated behavior. use_adx_gate
    defaults to True (config.py, "a real on/off switch, not just detuned
    thresholds" - policy.py:28 `if cfg.use_adx_gate and reading.is_trending:
    ...` actually branches on it) - so THE COMMON CASE is genuinely
    incompatible, not a rare edge case; this isn't padding the check to
    look thorough. use_probe defaults to False, so most cards clear that
    half. The two adx_*_threshold / two probe_* VALUE fields only matter
    while their gate is on - an unused gate's leftover threshold values
    don't make an otherwise-vanilla config incompatible.

    vol_ratio_min/max (added task #62/#96 follow-up, 2026-07-18 - a real
    incident, not a hypothetical: this exact gap let a GBPJPY card look
    "MT5-compatible" by the old two-field check while diverging from a
    real MT5 dispatch by -95%): policy.py::build_overrides() rescales
    grid_step/take_proffit/multi_lots_factor by an ATR-driven vol_ratio in
    EVERY call that isn't short-circuited by the ADX kill-switch -
    use_adx_gate=False does NOT disable this (policy.py's own comment says
    so explicitly). Default bounds (0.5, 3.0) leave real room to drift a
    config's actual behavior away from its nominal .set values, so this is
    exactly as much "the common case, not an edge case" as use_adx_gate's
    own default. Compatible only when vol_ratio_min == vol_ratio_max ==
    1.0 - a genuinely pinned, no-op range - not merely equal-to-each-other
    (a fixed-but-nonzero ratio still doesn't match the .set's own values
    unless that ratio is exactly 1.0).

    Returns an EMPTY list when compatible (falsy - `if reasons:` reads
    naturally as "has a problem"), never raises - a config missing these
    attributes entirely (shouldn't happen, SupervisorConfig always sets
    them) would be a bug to surface as a 500, not silently swallowed here."""
    return [text for _kind, text in _incompatibility_items(cfg)]


# --- ДВА ПУТИ В СОВЕТНИК, И ОНИ НЕСОВМЕСТИМЫ ПО-РАЗНОМУ (T-104, 2026-08-17) --
#
# Экспорт `.set` статичен: всё, что меняется от интервала к интервалу, теряется
# при нём по построению. Но у проекта есть ВТОРОЙ путь - расписание: precompute
# пишет jsonl, bridge_replay его грузит, bridge_apply применяет. Мост перевозит
# РОВНО СЕМЬ полей на сторону (bridge_command.mqh:18-26): open_positions,
# open_first_order, grid_step, take_proffit, multi_lots_factor, mult_stop,
# max_lot.
#
# Отсюда доказуемое, а не глазомерное деление. `policy.build_overrides()`
# возвращает ровно этот набор, поэтому ЛЮБОЙ механизм, чей эффект проходит
# через неё, расписанием переносится: ADX-гейт правит open_positions
# (policy.py:44), пробный режим - grid_step и multi_lots_factor (:86-105),
# вольт-адаптивное масштабирование - grid_step/take_proffit/multi_lots_factor.
# А механизмы Т80 (закрытие корзины по глубине и ворота повторного входа)
# через build_overrides НЕ ПРОХОДЯТ вовсе - это поведение, которого у советника
# нет, и никакое расписание его не передаст.
#
# ЦЕНА ПУТАНИЦЫ, ради которой это заведено: 16.08 сверка штормового окна была
# объявлена «мис-специфицированной по построению» на основании этой функции, и
# разбор T-091 встал на сутки. Сверка шла через расписание, советник загрузил
# 861 строку и применял их - сравнение было честным.
CARRIED_BY_REPLAY = "carried"   # эффект целиком в семи полях моста
EA_LACKS_ENTIRELY = "absent"    # поведения нет у советника вовсе


def _incompatibility_items(cfg: "SupervisorConfig") -> list[tuple[str, str]]:
    """(вид, текст) для каждой причины. Вид говорит, переносится ли она
    расписанием; текст - тот же, что был, чтобы вывод не менялся."""
    reasons: list[tuple[str, str]] = []
    if getattr(cfg, "use_adx_gate", False):
        reasons.append((CARRIED_BY_REPLAY,
                        "ADX-гейт включён (use_adx_gate=True) - у Setka нет такого входа, "
                        "поведение при входе в тренд изменится после экспорта"))
    if getattr(cfg, "use_probe", False):
        reasons.append((CARRIED_BY_REPLAY,
                        "Пробный режим включён (use_probe=True) - у Setka нет такого входа"))
    vol_ratio_min = getattr(cfg, "vol_ratio_min", None)
    vol_ratio_max = getattr(cfg, "vol_ratio_max", None)
    if not (vol_ratio_min == 1.0 and vol_ratio_max == 1.0):
        reasons.append((CARRIED_BY_REPLAY,
            f"Волатильность-адаптивное масштабирование сетки/TP включено "
            f"(vol_ratio_min={vol_ratio_min}, vol_ratio_max={vol_ratio_max}, "
            f"не зафиксировано в 1.0) - у Setka нет такого механизма, GridStep/TakeProffit/"
            f"MultLots будут отличаться от указанных в .set значений"
        ))
    # Т80 (2026-08-14): the basket-depth trigger and its re-entry gate have NO
    # counterpart in the real Setka v1.43 at all - not a detuned input, a
    # behaviour the bot does not have. This is what puts the mark IN THE CARD
    # (the catalog's mt5_compatible column, the /compat endpoint) and refuses
    # the .set export, rather than leaving it a comment in the engine. Note
    # static_engine_settings() ALSO zeroes these three, so a genuinely static
    # leg can never reach here with them set; this branch is what catches the
    # adaptive/campaign path, which is where the feature actually runs.
    for side in ("buy", "sell"):
        if getattr(cfg, f"close_basket_at_level_base_{side}", 0):
            reasons.append((EA_LACKS_ENTIRELY,
                f"Закрытие корзины по глубине включено "
                f"(close_basket_at_level_base_{side}="
                f"{getattr(cfg, f'close_basket_at_level_base_{side}')}) - у Setka нет "
                f"такого поведения, прогон НЕ тождествен реальному боту (Т80)"))
        for name, human in (("reopen_after_depth_close_hours", "задержкой"),
                            ("reopen_after_depth_close_steps", "откатом цены")):
            if getattr(cfg, f"{name}_base_{side}", 0):
                reasons.append((EA_LACKS_ENTIRELY,
                    f"Ворота повторного входа с {human} включены "
                    f"({name}_base_{side}={getattr(cfg, f'{name}_base_{side}')}) - "
                    f"у Setka нет такого механизма (Т80)"))
        # T-134: age-driven take decay - same nevod-only class as Т80. BOTH
        # fields mark the card: frac without after_hours is inert, but a
        # nevod-only knob being set at all is what the propagation guard
        # (test_field_propagation_guard) demands be visible in the card.
        for name in ("take_profit_decay_after_hours", "take_profit_decay_frac"):
            if getattr(cfg, f"{name}_base_{side}", 0):
                reasons.append((EA_LACKS_ENTIRELY,
                    f"Убывающий по времени тейк включён "
                    f"({name}_base_{side}="
                    f"{getattr(cfg, f'{name}_base_{side}')}) - "
                    f"у Setka нет такого механизма (T-134)"))
        # T-362: закрытие корзины по ВОЗРАСТУ. Поле существует с 19.09, а
        # причины несовместимости у него не было - то есть карточка с
        # включённым возрастным закрытием считалась переносимой в MT5 и
        # могла уехать в рассылку .set молча. Найдено 23.09 красным
        # test_field_propagation_guard на master, починено здесь заодно:
        # класс тот же, что у T-415, и правило одно.
        if getattr(cfg, f"close_basket_at_age_hours_base_{side}", 0):
            reasons.append((EA_LACKS_ENTIRELY,
                f"Закрытие корзины по возрасту включено "
                f"(close_basket_at_age_hours_base_{side}="
                f"{getattr(cfg, f'close_basket_at_age_hours_base_{side}')}) - "
                f"у Setka нет такого механизма (T-362)"))
        # T-613 stage A: условный тейк-ярус - тот же nevod-only класс, та же
        # причина несовместимости (урок T-362: без записи карточка молча
        # считалась переносимой в .set).
        if (getattr(cfg, f"take_proffit_level_age_hours_base_{side}", 0)
                or getattr(cfg, f"take_proffit_level_age_tier_base_{side}", 0)):
            reasons.append((EA_LACKS_ENTIRELY,
                f"Условный тейк-ярус включён "
                f"(take_proffit_level_age_hours_base_{side}="
                f"{getattr(cfg, f'take_proffit_level_age_hours_base_{side}')}, "
                f"take_proffit_level_age_tier_base_{side}="
                f"{getattr(cfg, f'take_proffit_level_age_tier_base_{side}')}) - "
                f"у Setka нет такого механизма (T-613 stage A)"))
        # T-415: накопленный своп в линии безубытка - тот же nevod-only
        # класс. Нейтраль тут СТРОКА "off", а не ноль: и "cost_only", и
        # "both" уводят карточку от советника, у которого своп в линию не
        # попадает вовсе (у открытой позиции MT5 отдаёт его нулём).
        if getattr(cfg, f"noloss_swap_mode_base_{side}", "off") != "off":
            reasons.append((EA_LACKS_ENTIRELY,
                f"Накопленный своп в линии безубытка включён "
                f"(noloss_swap_mode_base_{side}="
                f"{getattr(cfg, f'noloss_swap_mode_base_{side}')}) - "
                f"у Setka своп в линию не входит (T-415)"))
        # T-151: money-close of the basket - same nevod-only class: the real
        # Setka v1.43 has no such input or behaviour at all.
        if getattr(cfg, f"close_basket_at_floating_money_base_{side}", 0):
            reasons.append((EA_LACKS_ENTIRELY,
                f"Закрытие корзины по плавающей прибыли за вычетом издержек "
                f"включено (close_basket_at_floating_money_base_{side}="
                f"{getattr(cfg, f'close_basket_at_floating_money_base_{side}')}) - "
                f"у Setka нет такого поведения (T-151)"))
        # T-351: частичный выход - тот же nevod-only класс. Проверяется НЕ
        # истинностью, а отличием от нейтрального значения: у множителя
        # тейка нейтраль 1.0, и ноль там означает безубыток, а не выкл.
        for name, neutral in (("partial_exit_close_deepest", 0),
                              ("partial_exit_at_level", 0),
                              ("partial_exit_after_hours", 0.0),
                              ("partial_exit_require_both", False),
                              ("partial_exit_take_factor", 1.0)):
            value = getattr(cfg, f"{name}_base_{side}", neutral)
            if value != neutral:
                reasons.append((EA_LACKS_ENTIRELY,
                    f"Частичный выход из корзины включён ({name}_base_{side}"
                    f"={value}) - у Setka нет такого поведения (T-351)"))
        # T-514: selective risk-off - the same nevod-only class: Setka has neither
        # gate windows nor a reaction to a heavy book. The neutral value is zero
        # on both thresholds; either threshold alone also marks the card, so a
        # half-set config cannot reach the catalog looking like an honest one.
        # (The reason strings stay Russian: they are what the operator reads.)
        for name in ("riskoff_book_lots", "riskoff_keep_lots"):
            value = getattr(cfg, f"{name}_base_{side}", 0.0)
            if value:
                reasons.append((EA_LACKS_ENTIRELY,
                    f"Избирательный риск-офф включён ({name}_base_{side}"
                    f"={value}) - у Setka нет такого поведения (T-514)"))
    # T-514: the gate windows are GLOBAL, not per side - one reason per config.
    if getattr(cfg, "riskoff_windows", None):
        reasons.append((EA_LACKS_ENTIRELY,
            f"Окна тревоги избирательного риск-офф заданы (riskoff_windows, "
            f"{len(cfg.riskoff_windows)} шт.) - у Setka нет такого поведения (T-514)"))
    # T-693 S3: the account-stress lot-slope switch is GLOBAL too - one reason.
    if getattr(cfg, "account_dd_lot_stress_percent", 0.0) > 0:
        reasons.append((EA_LACKS_ENTIRELY,
            f"Стресс-наклон глубокого лота включён "
            f"(account_dd_lot_stress_percent="
            f"{getattr(cfg, 'account_dd_lot_stress_percent')}, "
            f"account_dd_lot_stress_factor="
            f"{getattr(cfg, 'account_dd_lot_stress_factor')}) - "
            f"у Setka нет такого поведения (T-693 note_1129s3design)"))
    # T-693 S3 take-side: the same class, one reason.
    if getattr(cfg, "account_dd_take_stress_percent", 0.0) > 0:
        reasons.append((EA_LACKS_ENTIRELY,
            f"Стресс-наклон падающего тейка включён "
            f"(account_dd_take_stress_percent="
            f"{getattr(cfg, 'account_dd_take_stress_percent')}, "
            f"account_dd_take_stress_factor="
            f"{getattr(cfg, 'account_dd_take_stress_factor')}) - "
            f"у Setka нет такого поведения (T-693 note_1130s3take)"))
    return reasons


def replay_incompatibility_reasons(cfg: "SupervisorConfig") -> list[str]:
    """Что НЕ переносится РАСПИСАНИЕМ - то есть чем несовместим проход через
    precompute/bridge_replay, а не экспорт `.set`.

    Пустой список означает: геометрия и переключатели доедут до советника
    интервал в интервал, и сравнение с MT5 на этом пути ЧЕСТНОЕ, сколько бы
    причин ни назвал `setka_incompatibility_reasons` (тот судит экспорт).

    Непустой означает настоящую беду: у советника нет такого ПОВЕДЕНИЯ, и
    никакое расписание его не передаст."""
    return [text for kind, text in _incompatibility_items(cfg)
            if kind == EA_LACKS_ENTIRELY]


def replay_carried_reasons(cfg: "SupervisorConfig") -> list[str]:
    """Причины, которые расписание ПЕРЕВОЗИТ. Нужны, чтобы сверка могла о них
    сказать вслух, а не умолчать: конфиг всё ещё не экспортируется в `.set`,
    и знать об этом надо, даже когда проход честен."""
    return [text for kind, text in _incompatibility_items(cfg)
            if kind == CARRIED_BY_REPLAY]


def compat_flags_from_fields(use_adx_gate, use_probe, vol_ratio_min, vol_ratio_max) -> dict:
    """Thin wrapper around setka_incompatibility_reasons() for callers that
    only have raw catalog fields (a SQLite row, a doc["config"] dict), not a
    full SupervisorConfig object (task #62/#96 follow-up, 2026-07-18 - the
    batch "mt5_compat" check the catalog's own comments have been waiting
    for, see gui/server.py's GET /api/catalog/<name>/cards and
    catalog/query.py's _row_for_match()). Uses the SAME canonical function
    as the per-card /compat endpoint and the real .set export gate - one
    compatibility rule, not a second, divergent implementation of it.

    Returns {"mt5_compatible": bool, "mt5_compat_reasons": str} - reasons
    joined with "; " (empty string when compatible), matching how every
    other catalog column here is a flat, directly-renderable value."""
    from types import SimpleNamespace
    shim = SimpleNamespace(
        use_adx_gate=bool(use_adx_gate), use_probe=bool(use_probe),
        vol_ratio_min=vol_ratio_min, vol_ratio_max=vol_ratio_max,
    )
    reasons = setka_incompatibility_reasons(shim)
    return {"mt5_compatible": not reasons, "mt5_compat_reasons": "; ".join(reasons)}


def param_catalog(symbol: str, baseline: "SupervisorConfig | None" = None) -> list[dict]:
    """Full TUNABLE_FIELDS descriptor list for an MT5-style optimization
    parameter picker (2026-07-12, GUI request: "как в MT5 - выбрать
    параметр, текущее значение, старт, шаг, конец диапазона"). One row per
    field: `field` (SupervisorConfig attribute name), `ea_name` (real EA
    input name via ea_name_for(), None when there's no clean 1:1 mapping),
    `current` (the value `baseline` - default: EA-shipped SupervisorConfig(
    symbol) - actually holds today), `type` ("int"/"float"/"bool"/"str"),
    and for numeric fields `lo`/`hi` (the same bounds suggest_config() would
    use) with `choices=None`; for boolean/categorical fields `lo`/`hi` are
    None and `choices` lists the real allowed values instead - a numeric
    range picker doesn't apply to an on/off toggle or an enum like tp_type.

    Reuses suggest_config()'s own bounds-resolution chain (_bounds_for(),
    _ENUM_CHOICES, the special-cased coupled/probe fields above) rather
    than re-deriving field classification - this list can't silently drift
    from what an actual campaign would sample. A field _bounds_for() has no
    entry for (rare - mostly brand-new AccountGuards fields with no
    AUTHOR_RANGES evidence yet) gets lo=hi=None too, same "not sampled
    without evidence" honesty field_importance_proxy() already applies.

    Each row also carries `setka_name` (the real B_/S_-prefixed .set-file
    input name, e.g. "S_GridStep" - None for the 5 Nevod-only fields) and
    `category` (real .set-file section label, see _SETKA_ORDER/
    setka_category() - GUI request 2026-07-12: names and ordering
    unified with Setka's own .set-file layout). The returned list is
    SORTED by that real order (_setka_sort_key()), not TUNABLE_FIELDS'
    own declaration order - callers that need TUNABLE_FIELDS order
    directly should iterate that tuple themselves instead."""
    base = baseline if baseline is not None else SupervisorConfig(symbol=symbol, timeframe="H1")
    rows = []
    for field in TUNABLE_FIELDS:
        if field in _ARCHIVED_FIELDS:
            continue  # ADX archived (see _ARCHIVED_FIELDS) - not offered in the picker
        current = getattr(base, field)
        py_type = _dataclass_field_type(field)
        ea_name = ea_name_for(field)
        setka_name = None
        if ea_name is not None:
            if field.endswith("_sell"):
                setka_name = f"S_{ea_name}"
            elif field.endswith("_buy"):
                setka_name = f"B_{ea_name}"
            else:
                setka_name = ea_name
        row: dict = {
            "field": field,
            "ea_name": ea_name,
            "setka_name": setka_name,
            "category": setka_category(field, ea_name),
            "current": current,
            "type": {int: "int", float: "float", bool: "bool", str: "str"}.get(py_type, "float"),
            "lo": None, "hi": None, "choices": None,
        }
        if field in _BOOL_CHOICE_FIELDS or py_type is bool:
            row["choices"] = [True, False]
        else:
            base_name = field[:-4] if field.endswith("_buy") else (
                field[:-5] if field.endswith("_sell") else field)
            enum_match = next((name for name in _ENUM_CHOICES if base_name.startswith(name)), None)
            if enum_match:
                row["choices"] = _ENUM_CHOICES[enum_match]
            elif field in _SPECIAL_BOUNDS:
                row["lo"], row["hi"] = _SPECIAL_BOUNDS[field]
            else:
                try:
                    row["lo"], row["hi"] = _bounds_for(field, symbol)
                except KeyError:
                    pass
        rows.append(row)
    rows.sort(key=lambda r: _setka_sort_key(r["field"], r["ea_name"]))
    return rows
