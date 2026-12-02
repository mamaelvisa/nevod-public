from __future__ import annotations

import dataclasses
import json
import math
import os
from dataclasses import dataclass

# ============================================================================
# Search-space expansion (2026-07-11, user request): buy/sell independently
# tunable + every field the EA ITSELF marks optimizable (MQL5 `input`, not
# `sinput`) - see logic/defines.mqh. Scope was derived directly from the EA
# source, not guessed:
#   - per-side split boundary = exactly what ReflectSellSettingsToBuy
#     switches (set_converter._SIDE_FIELDS/_SIDE_ENUM_FIELDS), MINUS fields
#     the author marked `sinput` despite the S_/B_ prefix: OpenFirstOrder
#     (:31,33 - the STATIC starting value; the supervisor's own dynamic
#     kill-switch on this same field is unaffected), PauseOnClose (:39,40),
#     CalcLotType/mult_type (:97,148 - a real, non-obvious exclusion: the
#     author never lets an optimizer choose last_order vs min_order).
#   - new GLOBAL (not per-side - the EA has ONE field for the whole bot,
#     splitting it in Python would produce a config nothing can deploy or
#     verify) additions: gap_control (:187), the whole candle-filter cluster
#     (:179-183 - engine/candle.py already implements it correctly,
#     MT5-tick-parity-verified 07.07, just never wired into
#     supervisor_worker.py until now), vol_candle_max_size/
#     vol_stop_trade_timing (:202-203), take_profit_control_noloss_fixpips
#     (:292 - TakeProffitControlTiming itself stays excluded, :290 is
#     sinput), close_all_orders_daily_time (:284-285), IntraDay*/
#     IntraDayStopTrade* daily windows (:232-247,:266-281 - input; UNLIKE
#     TradePause*/NewPositionPause*, :216-229,:249-263, which are sinput and
#     stay excluded), and AccountGuards' 11 numeric fields (:57-77 - input;
#     the sole boolean CloseAllOrders_ByDrawdown_StopTrade, :73, is sinput).
# Still excluded: max_spread/max_spread_stop_trading_timing (EA marks them
# `input`, but this project already overrides them in every backtest pass
# for comparability - keeping that established practice), min_time_step
#   CORRECTION 2026-08-14: that "overrides them in every backtest pass" is
#   TRUE only of the static .set path (per_side_tester_inputs). The campaign
#   verify path sends _GLOBAL_EA_INPUTS, which has NO entry for
#   max_spread_stop_trading_timing - so the tester runs the EA's shipped
#   default while python ran its own, and the two disagreed (30 vs 60) for as
#   long as the field has existed. Fixed by matching the default; the honest
#   fix would be to SEND it, which is a bigger change and is not done here.
#   DONE 2026-08-15 (T-071), and it was one line. The 08-14 correction also
#   mis-stated the mechanism: the tester does NOT run "the EA's shipped
#   default", it runs the PREVIOUS PASS's panel value - so matching defaults
#   made the two sides agree by coincidence, revocable by any .set pass in
#   between. The library carries 30 in 1328 lines against 60 in 304, i.e. the
#   likeliest leftover was the value the entry itself called the bug.
# (low priority, near-always 0 in real sets), everything sinput.
#
# Bounds for the new fields come from scripts/harvest_optimization_ranges.py
# - 31 of 99 real .set files carry MT5's own `Field=value||start||step||
# stop||Y_N` genetic-optimization suffix, i.e. ranges the ORIGINAL AUTHOR
# actually configured, not a guess (same spirit as the SEARCH_BANDS/
# LADDER_BANDS 2026-07-10 calibration, one step more authoritative). A few
# harvested numbers were clearly typos in someone's file (e.g. an "hour"
# field ranging to 120) - those fields fall back to defines.mqh's own
# valid_*() constraints instead of the harvested range.
# ============================================================================

# IntraDay{1-10}/IntraDayStopTrade{1-10} - all 10 of the EA's window slots
# per family (2026-07-12: expanded from 2 - defines.mqh declares these via
# a #define macro invoked input_intraday(1)..(10)/input_stoptrade(1)..(10),
# not 2). Generated instead of hand-listed so this and the matching
# dataclass fields (SupervisorConfig, below) can't silently drift apart.
_INTRADAY_WINDOW_FIELDS = tuple(
    f"{family}_window{n}_{suffix}"
    for family in ("intraday_first_order", "intraday_stop_trade")
    for n in range(1, 11)
    for suffix in ("start_hour", "start_minute", "end_hour", "end_minute")
)

# Fields optimize_supervisor_config.py is allowed to search over, and the
# only ones load_best() will pull from a saved setka_best_config_<symbol>.json.
# Kept here (not duplicated in the search script) so the two can't drift.
# This is the FULL catalog of what's technically tunable - a real campaign
# should almost never sample all of it at once (see suggest_config's
# active_fields - most real optimizations vary 2-4 fields; sampling
# everything makes Optuna's job intractable). Grouped to mirror
# EngineSettings' own section comments.
TUNABLE_FIELDS = (
    # --- regime detection (direction-agnostic - ADX/vol_ratio read one
    # shared price series, not per-side; stays un-split on purpose) ---
    "adx_trend_threshold",
    "adx_release_threshold",
    "use_adx_gate",  # ROADMAP.md V5 (2026-07-11) - a real on/off switch, not just detuned thresholds
    "probe_level_threshold",
    "probe_cut_multiplier",

    # --- per-side DYNAMIC tiered base values (flow through policy.py's
    # build_overrides(), scaled by vol_ratio every bar - buy/sell now read
    # independently) ---
    "grid_step_base_pips_buy", "grid_step_base_pips_sell",
    "take_proffit_base_pips_buy", "take_proffit_base_pips_sell",
    "multi_lots_factor_base_buy", "multi_lots_factor_base_sell",
    "mult_stop_base_buy", "mult_stop_base_sell",
    "max_lot_base_buy", "max_lot_base_sell",

    # --- per-side STATIC fields (PER_SIDE_STATIC_FIELDS below - reach the
    # engine as base EngineSettings constructor overrides, fixed for the
    # whole backtest, exactly like the original 6 ladder fields did) ---
    "grid_add_pips_base_buy", "grid_add_pips_base_sell",
    "grid_level2_start_base_buy", "grid_level2_start_base_sell",
    "grid_level2_add_pips_base_buy", "grid_level2_add_pips_base_sell",
    "mult_start_base_buy", "mult_start_base_sell",
    "multi_lots_level2_start_base_buy", "multi_lots_level2_start_base_sell",
    "multi_lots_level2_corr_base_buy", "multi_lots_level2_corr_base_sell",
    "grid_level_base_buy", "grid_level_base_sell",
    "grid_level3_base_buy", "grid_level3_base_sell",
    "grid_level3_add_pips_base_buy", "grid_level3_add_pips_base_sell",
    "grid_stop_base_buy", "grid_stop_base_sell",
    "take_proffit_level1_base_buy", "take_proffit_level1_base_sell",
    "take_proffit_level1_corr_base_buy", "take_proffit_level1_corr_base_sell",
    "take_proffit_level2_base_buy", "take_proffit_level2_base_sell",
    "take_proffit_level2_corr_base_buy", "take_proffit_level2_corr_base_sell",
    "take_proffit_level3_base_buy", "take_proffit_level3_base_sell",
    "take_proffit_level3_fix_pips_base_buy", "take_proffit_level3_fix_pips_base_sell",
    "multi_lots_level3_base_buy", "multi_lots_level3_base_sell",
    "multi_lots_level3_corr_base_buy", "multi_lots_level3_corr_base_sell",
    "mult4_base_buy", "mult4_base_sell",
    "mult4_add_base_buy", "mult4_add_base_sell",
    "gap_min_pips_base_buy", "gap_min_pips_base_sell",
    "gap_min_percent_base_buy", "gap_min_percent_base_sell",
    "gap_lot_koef_base_buy", "gap_lot_koef_base_sell",
    "gap_last_order_koef_base_buy", "gap_last_order_koef_base_sell",
    "currency_for_min_lot_base_buy", "currency_for_min_lot_base_sell",
    "lots_base_buy", "lots_base_sell",
    "max_open_orders_base_buy", "max_open_orders_base_sell",
    "tp_type_base_buy", "tp_type_base_sell",

    # --- NEVOD-ONLY EXIT AXES (T-167, 2026-08-26) ------------------------
    # The two measured members of the paying exit family. They are per-side
    # STATIC fields with NO EA counterpart at all (see PER_SIDE_STATIC_FIELDS
    # below) - being searchable does NOT make them exportable: ea_name_for()
    # still returns None, static_engine_settings() still zeroes them, and
    # setka_incompatibility_reasons() still stamps any config that sets them.
    # "Do not carry into a .set" and "do not search" are different rules;
    # only the first one was ever justified by evidence.
    #
    # WHY THEY ARE HERE NOW. T-153's axis census named the structural defect
    # in as many words: the whole paying exit family sat outside this tuple,
    # so a campaign could only ever search geometry (step/take/knees) while
    # every lever that actually measured well was reachable only by a
    # hand-written A/B sweep. The numbers that pay: close_basket_at_floating_
    # money at 2 dollars is the best single lever of ALL family measurements
    # (income per floor 0.0664 vs 0.0317 for the base, hangs 73 of 170 vs
    # 116, T-150 over 510 runs, re-confirmed as the strongest single arm by
    # T-160's pair sweep); close_basket_at_level at 13 of a 15 ceiling holds
    # the hang-frequency record (18.2% of quarters vs 69.4%, T-101/T-022).
    #
    # WHY THE OLD EXCLUSION EXPIRED. Т80 excluded them deliberately, and the
    # reason was a REPORTING requirement of that task ("show WHY that k -
    # a depth -> hang-share -> price table, not a maximum found by search").
    # That report has since been paid for (T-101's depth table, T-131's knee
    # sweep, T-150's threshold ladder, T-162's gold ladder). The mechanism is
    # documented; what is missing now is the opposite thing - the ability of
    # a campaign to combine these exits with the geometry it is already
    # tuning, which no A/B sweep can do.
    "close_basket_at_floating_money_base_buy", "close_basket_at_floating_money_base_sell",
    "close_basket_at_level_base_buy", "close_basket_at_level_base_sell",
    # DELIBERATELY still absent: reopen_after_depth_close_{hours,steps}_base
    # and the T-134 take_profit_decay_* pair. Not an oversight - no
    # measurement names a range for any of them, and a made-up band is the
    # one thing this expansion must not do (a search over an invented
    # interval produces a number nobody can trace to evidence).

    # --- new GLOBAL fields (one shared value for both sides, matching the
    # real EA - see the module docstring above) ---
    "gap_control",
    "candles_for_open_first_order",
    "candles_for_open_first_order_open_close",
    "candles_for_open_first_order_min_pips",
    "candles_for_open_first_order_max_pips",
    "revers_signal_to_open_first_order",
    "vol_candle_max_size",
    "vol_stop_trade_timing",
    "take_profit_control_noloss_fixpips",
    "close_all_orders_daily_hour",
    "close_all_orders_daily_minute",
    # gap ladder shape + weekly trade window (2026-07-11 identity-audit
    # follow-up): the ENGINE already implements both correctly, at the
    # EA's own shipped defaults (engine/settings.py) - these were simply
    # never reachable from SupervisorConfig, and never force-emitted to a
    # real MT5 verification pass (same stale-Settings-tab risk class as
    # the ReflectSellSettingsToBuy incident - see per_side_tester_inputs'
    # docstring).
    "gap_max_stop_orders",
    "gap_min_distance_from_market",
    "min_time_step",
    "trade_start_day",
    "trade_start_hour",
    "trade_start_minute",
    "trade_end_day",
    "trade_end_hour",
    "trade_end_minute",
    # all 10 of the EA's window slots per family (2026-07-12: expanded
    # from 2 - see _INTRADAY_WINDOW_FIELDS below), generated rather than
    # hand-listed (80 near-identical names) to keep the two in lockstep
    # with the dataclass fields above.
    *_INTRADAY_WINDOW_FIELDS,

    # --- AccountGuards (account-level, combined floating P&L - not
    # per-side by EA design, see engine/tick_core.py's AccountGuards) ---
    "guard_no1order_by_drawdown_percent",
    "guard_stop_trade_by_drawdown_percent",
    "guard_stop_trade_by_drawdown_percent_off",
    "guard_stop_trade_by_drawdown_money",
    "guard_stop_trade_by_drawdown_money_off",
    "guard_close_all_by_profit_percent",
    "guard_close_all_by_profit_money",
    "guard_close_all_by_drawdown_percent",
    "guard_close_all_by_drawdown_money",
    "guard_bite_by_drawdown_percent",
    "guard_bite_interval_sec",
)

# EA field -> harvested (lo, hi) from scripts/harvest_optimization_ranges.py
# (31/99 real .set files' MT5-native `||start||step||stop||Y_N` suffixes,
# 2026-07-11). Keyed by the bare EA input name (no S_/B_ prefix) so one
# entry covers both sides. Fields the harvester found no range for, or
# whose harvested range was implausible (e.g. an "hour" going to 120 -
# someone's file has a unit slip), fall back to defines.mqh's own
# valid_*()-style bounds instead (hand-picked below).
AUTHOR_RANGES: dict[str, tuple[float, float]] = {
    "CandlesToOpen1Order": (0, 30),
    "CandlesToOpen1Order_MaxPips": (0, 700),
    "CandlesToOpen1Order_MinPips": (0, 700),
    "CloseAllOrders_ByDrawdownMoney": (0, 40_000),
    "CloseAllOrders_ByDrawdownPercent": (0, 100),
    "CurrencyFor001Lot": (0, 4_000_000),
    "CurrencyForMinLot": (0, 1_000_000),
    "GapLastOrderKoef": (2, 20),
    "GapLotKoef": (0.5, 5),
    "GapMaxStopOrders": (1, 15),
    "GapMinDistanceFromMarket": (0, 50),
    "GapMinPercent": (0, 10),
    "GapMinPips": (5, 600),
    "Grid3": (0, 13),
    "Grid3Add": (0, 30),
    "GridLevel": (0, 60),
    "GridStep": (1, 3000),
    "GridStep_AddPips": (1, 1000),
    "GridStep_Level2": (2, 100),
    "GridStep_Level2_AddPips": (1, 200),
    "GridStop": (0, 10),
    # MaxLotCoef/MinLot (2026-07-15, STATE.md's "DEFAULT_ACTIVE_FIELDS
    # margin-prunes ~100%" finding): the harvested ranges used to be
    # (0,1000)/(0.01,30) - both massively wider than what
    # margin_check.check_both_sides() (worst-case margin AND worst-case
    # FLOATING LOSS, 50%-of-deposit safety fraction, $10k/1:500 account)
    # actually survives. This was NOT primarily a "values past the engine's
    # SUP_MAX_MAX_LOT_COEF=50 clamp get silently clamped, wasting budget"
    # problem as first assumed - EMPIRICALLY CALIBRATED (a real 500-trial
    # TPE sweep through suggest_config()+check_both_sides(), see git log
    # for the exact script): even lots_base=0.05 (5x the EA-shipped 0.01
    # default) already fails at ANY max_lot; the true safe boundary for
    # lots_base sits around 0.02, an order of magnitude tighter than the
    # engine's own SUP_MAX_LOTS=1.0 safety ceiling (engine/settings.py) -
    # that ceiling is a hard backstop, not a sampling target. max_lot_base
    # tolerates much more range once lots_base is reined in. These two
    # numbers (0.01-0.02 / 0-15) were the calibration's own finding, not
    # copied from any existing constant - confirmed empirically to bring
    # the DEFAULT_ACTIVE_FIELDS pass rate from ~0% to ~31% (500-trial
    # TPE run) at EURUSD/$10k/1:500. Re-calibrate if AUTHOR_RANGES, the
    # engine's clamps, or the account assumptions ever change.
    "MaxLotCoef": (0, 15),
    "MaxOpenOrders": (5, 160),
    "MinLot": (0.01, 0.02),
    # MinTimeStep: no harvested range (near-always 0 in the real .set
    # library - config.py's own field comment) - hand-picked, generous
    # enough for "seconds between level-adds" to matter without being
    # absurd (an hour would make the ladder barely move).
    "MinTimeStep": (0, 3600),
    "Mult": (1, 60),
    "Mult3": (0, 14),
    "Mult3Add": (0, 0.1),
    "MultCorr": (-1, 30),
    "MultLevel2": (0, 110),
    "MultLevel3": (0, 10),
    "MultStart": (0, 30),
    "MultStop": (0, 37),
    "MultСorrLevel3": (0, 0.1),
    "TakeProffit": (1, 150),
    "TakeProffitControlNoLossFixPips": (3, 30),
    "TakeProffitType": (0, 1),
    "TakeProffit_Level1": (1, 200),
    "TakeProffit_Level1Corr": (1, 10),
    "TakeProffit_Level1_5": (0, 10),
    "TakeProffit_Level1_5Corr": (0, 10),
    "TakeProffit_Level2": (0, 10),
    "TakeProffit_Level2FixPips": (0, 10),
    "VolCandleMaxSize": (0, 800),
    "VolStopTradeTimining": (60, 1320),
    # guards - harvested ranges were mostly degenerate (0,0)/(0,10): the
    # sampled 31 files almost never armed these, they just recorded the
    # Tester's own field-type ceiling. Widened by hand to something a real
    # risk-management search could plausibly explore, capped well inside
    # the EA's own int/double ranges - not blindly trusting a (0,0)
    # observation as "nobody would ever want more than 0 here".
    "No1Order_ByDrawdownPercent": (0, 80),
    "StopTrade_ByDrawdownPercent": (0, 80),
    "StopTrade_ByDrawdownPercent_Off": (0, 80),
    "StopTrade_ByDrawdownMoney": (0, 40_000),
    "StopTrade_ByDrawdownMoney_Off": (0, 40_000),
    "CloseAllOrders_ByProfitPercent": (0, 100),
    "CloseAllOrders_ByProfitMoney": (0, 40_000),
    "BiteOrder_ByDrawdownPercent": (0, 80),
    "BiteOrder_IntervalSec": (30, 600),
}

# SupervisorConfig per-side static field base-name -> EngineSettings field.
# "Static" = reaches the engine as a base EngineSettings constructor
# override (fixed for the whole backtest), same mechanism the original 6
# ladder fields used (PLAN_CORE §3) - now generalized to every static
# per-side field the EA marks `input` (see module docstring). Actual
# SupervisorConfig attributes are f"{base_name}_buy"/f"{base_name}_sell".
PER_SIDE_STATIC_FIELDS = {
    "grid_add_pips_base": "grid_value",                        # S_/B_GridStep_AddPips
    "grid_level2_start_base": "grid_level2",                   # S_/B_GridStep_Level2
    "grid_level2_add_pips_base": "grid_level2_add_pips",       # S_/B_GridStep_Level2_AddPips
    "mult_start_base": "multi_lots_level1",                    # S_/B_MultStart
    "multi_lots_level2_start_base": "multi_lots_level2",       # S_/B_MultLevel2
    "multi_lots_level2_corr_base": "multi_lots_level2_corr",   # S_/B_MultCorr
    "grid_level_base": "grid_level",                           # S_/B_GridLevel
    "grid_level3_base": "grid_level3",                         # S_/B_Grid3
    "grid_level3_add_pips_base": "grid_level3_add_pips",       # S_/B_Grid3Add
    "grid_stop_base": "grid_stop",                             # S_/B_GridStop
    "take_proffit_level1_base": "take_proffit_level1",         # S_/B_TakeProffit_Level1
    "take_proffit_level1_corr_base": "take_proffit_level1_corr",  # S_/B_TakeProffit_Level1Corr
    "take_proffit_level2_base": "take_proffit_level2",         # S_/B_TakeProffit_Level1_5 (naming trap)
    "take_proffit_level2_corr_base": "take_proffit_level2_corr",  # S_/B_TakeProffit_Level1_5Corr
    "take_proffit_level3_base": "take_proffit_level3",         # S_/B_TakeProffit_Level2
    "take_proffit_level3_fix_pips_base": "take_proffit_level3_fix_pips",  # S_/B_TakeProffit_Level2FixPips
    "multi_lots_level3_base": "multi_lots_level3",             # S_/B_MultLevel3
    "multi_lots_level3_corr_base": "multi_lots_level3_corr",   # S_/B_MultСorrLevel3 (cyrillic С)
    "mult4_base": "mult4",                                     # S_/B_Mult3
    "mult4_add_base": "mult4_add",                             # S_/B_Mult3Add
    "gap_min_pips_base": "gap_min_pips",                       # S_/B_GapMinPips
    "gap_min_percent_base": "gap_min_percent",                 # S_/B_GapMinPercent
    "gap_lot_koef_base": "gap_lot_koef",                       # S_/B_GapLotKoef
    "gap_last_order_koef_base": "gap_last_order_koef",         # S_/B_GapLastOrderKoef
    "currency_for_min_lot_base": "currency_for_min_lot",       # S_/B_CurrencyForMinLot
    "lots_base": "lots",                                       # S_/B_MinLot
    "max_open_orders_base": "max_open_orders",                 # S_/B_MaxOpenOrders
    # Т80 (2026-08-14): NEVOD-ONLY, no EA counterpart at all. Present here
    # because the engine has to receive them, and DELIBERATELY absent from
    # PER_SIDE_EA_INPUTS below for the same reason max_open_orders_base is -
    # except that for these there is no separate emission either, because
    # there is no EA input to emit. A run with any of them non-zero is not
    # MT5-identical and says so through setka_incompatibility_reasons().
    "close_basket_at_level_base": "close_basket_at_level",
    "reopen_after_depth_close_hours_base": "reopen_after_depth_close_hours",
    "reopen_after_depth_close_steps_base": "reopen_after_depth_close_steps",
    "take_profit_decay_after_hours_base": "take_profit_decay_after_hours",  # T-134
    "take_profit_decay_frac_base": "take_profit_decay_frac",                # T-134
    "noloss_swap_mode_base": "noloss_swap_mode",                            # T-415
    "close_basket_at_floating_money_base": "close_basket_at_floating_money",
    "close_basket_at_age_hours_base": "close_basket_at_age_hours",          # T-362  # T-151
    "take_proffit_level_age_hours_base": "take_proffit_level_age_hours",    # T-613 stage A
    "take_proffit_level_age_tier_base": "take_proffit_level_age_tier",      # T-613 stage A
    "partial_exit_close_deepest_base": "partial_exit_close_deepest",        # T-351
    "partial_exit_at_level_base": "partial_exit_at_level",                  # T-351
    "partial_exit_after_hours_base": "partial_exit_after_hours",            # T-351
    "partial_exit_require_both_base": "partial_exit_require_both",          # T-351
    "partial_exit_take_factor_base": "partial_exit_take_factor",            # T-351
    # T-514 (NEVOD-ONLY, no EA counterpart): the per-side thresholds of the
    # selective risk-off lever. The windows are GLOBAL and travel through
    # global_static_overrides() like trade_pauses, not through this map.
    "riskoff_book_lots_base": "riskoff_book_lots",                          # T-514
    "riskoff_keep_lots_base": "riskoff_keep_lots",                          # T-514
    "tp_type_base": "tp_type",                                 # S_/B_TakeProffitType (enum)
    # task #105 field audit (2026-07-19): these three were parsed correctly
    # into conv.long_settings/short_settings all along, but had ZERO
    # representation anywhere in SupervisorConfig - not even as a plain
    # static field - so static_engine_settings() either hardcoded a
    # constant (open_first_order=True, unconditionally) or the value
    # simply never reached the engine at all (mult_type, pause_on_close_
    # in_sec). All three are deliberately excluded from TUNABLE_FIELDS
    # (see that tuple's own module-docstring rationale) - that exclusion
    # is about the OPTIMIZER never choosing them, not about a real .set's
    # own declared value being thrown away, which is what was actually
    # happening.
    "open_first_order_base": "open_first_order",               # S_/B_OpenFirstOrder
    "pause_on_close_base": "pause_on_close_in_sec",             # S_/B_PauseOnClose
    "mult_type_base": "mult_type",                              # S_/B_CalcLotType (enum)
}

# EA per-side input name (without the S_/B_ prefix) per static field - for
# emitting real [TesterInputs] lines in MT5 verification passes (inverse of
# set_converter._SIDE_FIELDS/_SIDE_ENUM_FIELDS for exactly these fields).
# max_open_orders_base is DELIBERATELY absent here (it's still a real key of
# PER_SIDE_STATIC_FIELDS, used for engine construction) - optimize_supervisor_
# config.py emits S_/B_MaxOpenOrders separately from per_side_tester_inputs()
# (which now ALSO emits every field unconditionally - see that function's
# docstring for the real incident that made "always explicit, never
# diff-based" the rule for this whole file's [TesterInputs] emission).
PER_SIDE_EA_INPUTS = {
    "grid_add_pips_base": "GridStep_AddPips",
    "grid_level2_start_base": "GridStep_Level2",
    "grid_level2_add_pips_base": "GridStep_Level2_AddPips",
    "mult_start_base": "MultStart",
    "multi_lots_level2_start_base": "MultLevel2",
    "multi_lots_level2_corr_base": "MultCorr",
    "grid_level_base": "GridLevel",
    "grid_level3_base": "Grid3",
    "grid_level3_add_pips_base": "Grid3Add",
    "grid_stop_base": "GridStop",
    "take_proffit_level1_base": "TakeProffit_Level1",
    "take_proffit_level1_corr_base": "TakeProffit_Level1Corr",
    "take_proffit_level2_base": "TakeProffit_Level1_5",
    "take_proffit_level2_corr_base": "TakeProffit_Level1_5Corr",
    "take_proffit_level3_base": "TakeProffit_Level2",
    "take_proffit_level3_fix_pips_base": "TakeProffit_Level2FixPips",
    "multi_lots_level3_base": "MultLevel3",
    "multi_lots_level3_corr_base": "MultСorrLevel3",
    "mult4_base": "Mult3",
    "mult4_add_base": "Mult3Add",
    "gap_min_pips_base": "GapMinPips",
    "gap_min_percent_base": "GapMinPercent",
    "gap_lot_koef_base": "GapLotKoef",
    "gap_last_order_koef_base": "GapLastOrderKoef",
    "currency_for_min_lot_base": "CurrencyForMinLot",
    "lots_base": "MinLot",
    "tp_type_base": "TakeProffitType",
    # task #105 field audit (2026-07-19) - see PER_SIDE_STATIC_FIELDS' own
    # comment for why these exist. Deliberately excluded from TUNABLE_FIELDS
    # (not searchable), but still real static per-side .set values that
    # must be emitted explicitly like everything else here, or a real MT5
    # dispatch risks the exact stale-Settings-tab class of bug this
    # function's own docstring already warns about for every OTHER field.
    "open_first_order_base": "OpenFirstOrder",
    # UNIT (T-600 E1): the config field is SECONDS (the engine's), the EA input is MINUTES (defines.mqh:849,
    # `60 * bs(PauseOnClose)`); per_side_tester_inputs divides and refuses a value that is not whole minutes.
    "pause_on_close_base": "PauseOnClose",
    "mult_type_base": "CalcLotType",
}

# The five PRIMARY per-side inputs (T-041, 2026-08-15). SupervisorConfig base
# field -> EA input name, same S_/B_ prefix convention as PER_SIDE_EA_INPUTS.
# S_/B_MaxOpenOrders is NOT here: run_backtest_pass emits it from its own
# max_open_orders argument, and a second copy in this dict would put a
# DUPLICATE key in the [TesterInputs] blob.
#
# WHY THIS EXISTS, and why "they are dynamic" was never a reason not to send
# them. These five are re-derived every bar by policy.build_overrides() and
# ride to the EA in schedule rows, so nobody emitted a base value. But a
# schedule row is not always in effect:
#   * the run's very first tick always trades base settings - bridge_replay::
#     process() runs from post_tick_handler, AFTER the tick's trading logic
#     (engine/schedule.py's APPLY TIMING note);
#   * ScheduleCursor/bridge_replay apply ONLY the row the cursor LANDS on and
#     never the rows it jumped over, and a trending kill-switch row omits all
#     five (policy.build_overrides' early return), so the five keep whatever
#     they had until a FULL row is landed on.
# For that stretch the EA used whatever the already-open Tester Settings tab
# happened to hold. python modelled it as "the EA's shipped defaults"
# (EngineSettings 16/14/1.4) - and that premise is FALSE, measured off a real
# agent log 2026-08-15: the XAUUSD storm-window pass of 2026-08-14 19:53 ran
# with S_/B_GridStep=22, TakeProffit=21/22, Mult=1.50/1.43, MultStop=0,
# MaxLotCoef=0.00 - EURUSD campaign-v5 plateau values left in the panel by an
# earlier pass, on a GOLD config whose own step is 144/237. The panel does not
# hold the EA's source defaults, it holds THE PREVIOUS PASS. So the fallback
# was not merely un-sent, it was order-dependent on run history.
#
# Sending them removes the wild card: the EA's OnInit value becomes the
# config's own calm-market baseline (vol_ratio == 1), which is exactly what
# set_converter.export_to_set() has always written into a .set, and what
# base_engine_settings() now hands the python engine. Both sides then fall
# back to the SAME declared numbers instead of to two different accidents.
_DYNAMIC_BASE_EA_INPUTS = {
    "grid_step_base_pips": "GridStep",
    "take_proffit_base_pips": "TakeProffit",
    "multi_lots_factor_base": "Mult",
    "mult_stop_base": "MultStop",
    "max_lot_base": "MaxLotCoef",
}


def per_side_engine_overrides(cfg: "SupervisorConfig", side: str) -> dict:
    """EngineSettings constructor overrides for cfg's static per-side
    fields, for ONE side ("buy" or "sell") - both workers build their base
    EngineSettings through this, once per side."""
    assert side in ("buy", "sell")
    return {eng_field: getattr(cfg, f"{cfg_field}_{side}")
            for cfg_field, eng_field in PER_SIDE_STATIC_FIELDS.items()}


def per_side_margin_overrides(cfg: "SupervisorConfig", side: str) -> dict:
    """margin_check's ladder= dict for one side, WITHOUT multi_lots_level1/
    lots/max_open_orders (those are margin_check's own explicit arguments -
    passing them twice would TypeError)."""
    d = per_side_engine_overrides(cfg, side)
    for k in ("multi_lots_level1", "lots", "max_open_orders"):
        d.pop(k, None)
    return d


_TP_TYPE_CODES = {"tp_avg": 0, "tp_level_without_loss": 1}
#: T-415: режимы свопа в линии безубытка. "off" - как у советника.
_NOLOSS_SWAP_MODES = frozenset(("off", "cost_only", "both"))
_MULT_TYPE_CODES = {"last_order": 0, "min_order": 1}  # S_/B_CalcLotType
# Sanity ceiling for max_open_orders_base_{side} (task #105, 2026-07-19) -
# matches set_converter.py's own _SANITY_BOUNDS["max_open_orders"]=(1,100)
# exactly (a typo-catcher, not a real EA-enforced limit - see validate()'s
# own comment at its use site for why NATIVE_MAX_OPEN_ORDERS=15 was the
# wrong constant to reuse here).
_MAX_OPEN_ORDERS_SANITY_CEILING = 100


# --- T-180: the lot cap is a COEFFICIENT, and it can round the ladder to zero
#
# `max_lot_base_<side>` is not a lot, it is a multiplier of the side's own base
# lot: the engine caps a knee at `max_lot * base` and then rounds the result
# onto the volume grid ONCE (engine/tick_core.py:686-688 -> :626-627,
# `np.floor(lot * 10**lot_exp + 0.5) / 10**lot_exp` with `lot_exp = 2`,
# engine/settings.py:89 - a hard default nothing in this project ever
# overrides). So a cap BELOW ONE lands inside the rounding quantum and changes
# the ladder's SHAPE, not its size: max_lot 0.28 with lots 0.01 gives a ceiling
# of 0.0028 -> 0.00, and fourteen knees of fifteen are added with ZERO volume.
# A real broker refuses a zero-volume order (volume_min); this engine adds it
# to the basket (tick_core.py:1416-1439, pendings :2332), where it holds a
# slot of max_open_orders and advances the level counter the grid step is
# computed from - it WIDENS THE GRID WITHOUT CARRYING RISK, and the config's
# floor comes out understated. The floor is the denominator of income/floor,
# the capital plank and the leg-release gate, so the bias is not cosmetic.
#
# WHY A REPLICA AND NOT AN IMPORT. The engine's rule is a METHOD on
# TickGridEngine (`self.settings.lot_exp`), not a module-level function, and
# importing `python_bridge.engine.tick_core` costs ~0.9 s and 400 numpy/pandas
# submodules - too much for a validator that runs on every optuna trial.
# The replica is pinned to the engine's own helper by
# tests/test_t180_zero_lot.py over a grid of values; if the engine's rounding
# ever changes, that test fails here first.
LOT_EXP = 2                       # decimal places of the volume grid (0.01)


def normalize_lot(lot: float, lot_exp: int = LOT_EXP) -> float:
    """The engine's own half-up rounding onto the volume grid, replicated.

    Half-UP, not truncation: 0.005 -> 0.01, 0.0049 -> 0.00. Kept as
    `floor(x*scale + 0.5)/scale` - the exact form of engine/tick_core.py:626-627
    - rather than round()/Decimal, which round half to EVEN and would disagree
    with the engine on every exact midpoint."""
    scale = 10 ** lot_exp
    return math.floor(lot * scale + 0.5) / scale


def zero_lot_sides(cfg: "SupervisorConfig") -> list[tuple[str, float, float]]:
    """Sides whose ladder ceiling rounds to 0.00 lots: [(side, cap, lots), ...].

    `max_lot_base == 0` means UNCAPPED in this project (validate() says so in
    its own message, tests/test_config.py::test_accepts_zero_max_lot_as_uncapped
    pins it, and the engine only applies the cap when `max_lot != 0.0`) - such a
    side is NOT degenerate and must never be reported here.

    Returns an empty list when every side can trade its own ladder, so
    `if zero_lot_sides(cfg):` reads as "has a dead side"."""
    out: list[tuple[str, float, float]] = []
    for side in ("buy", "sell"):
        cap = getattr(cfg, f"max_lot_base_{side}", None)
        lots = getattr(cfg, f"lots_base_{side}", None)
        if cap is None or lots is None:
            continue
        try:
            cap, lots = float(cap), float(lots)
        except (TypeError, ValueError):
            continue        # a malformed value is _type_problems()' business
        if cap <= 0.0 or lots <= 0.0:
            continue        # 0 = uncapped; a non-positive base is its own error
        if normalize_lot(cap * lots) == 0.0:
            out.append((side, cap, lots))
    return out


def _pause_on_close_minutes(seconds, field: str) -> int:
    """T-600 E1: SupervisorConfig/EngineSettings hold the pause after a cycle close in SECONDS, the EA input
    PauseOnClose is MINUTES (defines.mqh:849: pause_on_close_in_sec = 60 * PauseOnClose). A value that is not a
    whole number of minutes cannot be written into a .set or a tester pass, and rounding it would emit a
    different pause than the one the clone ran - so it is refused."""
    if seconds % 60:
        raise ValueError(f"{field}={seconds!r} s is not a whole number of minutes: the EA input PauseOnClose is "
                         f"in MINUTES (defines.mqh:849), a tester pass or a .set cannot carry it")
    return int(seconds // 60)


def per_side_tester_inputs(cfg: "SupervisorConfig") -> dict[str, dict[str, object]]:
    """{"S_InputName": value, "B_InputName": value, ...} for EVERY static
    per-side field, on BOTH sides - ALWAYS emitted explicitly (2026-07-11,
    a real MT5 pass caught this: NOT diff-based like a first draft of this
    function was). A diff-based version left S_MultLevel2 unset when a
    trial only touched S_MultStart - the already-open Tester Settings tab
    then supplied whatever value was left over from an EARLIER, unrelated
    test (4, in the incident), and MultStart(5) > MultLevel2(4) violated
    the EA's own OnInit consistency check ("S_MultLevel2 = 0 or
    (S_MultStart > 0 and S_MultLevel2 > S_MultStart and S_MultLevel2 <=
    S_MaxOpenOrders)") - defines_validate() failed, the pass silently ran
    to completion with ZERO trades instead of erroring loudly. Same root
    cause and same fix as MaxOpenOrders/the candle filter cluster - an
    already-open Settings tab must never be trusted to hold a sane value
    for anything this project's own config didn't just explicitly set.
    tp_type_base/mult_type_base are converted to their real int enum codes
    (TakeProffitType/CalcLotType respectively); open_first_order_base (a
    bool) is converted to a lowercase "true"/"false" string, matching
    every other bool EA input this project emits (e.g. CloseAllOrders_
    ByDrawdown_StopTrade in _build_settings_blob) - a bare Python bool
    would format as "True"/"False" (capitalized) via the plain f-string
    the caller uses, which is not valid MQL5 .set syntax.

    Since T-041 (2026-08-15) this ALSO emits the five PRIMARY per-side inputs
    (_DYNAMIC_BASE_EA_INPUTS: GridStep/TakeProffit/Mult/MultStop/MaxLotCoef)
    at the config's own calm-market baseline. See that dict's comment for the
    real agent log that proved the old "the panel holds the EA's shipped
    defaults" premise false. S_/B_MaxOpenOrders stays out - run_backtest_pass
    emits it separately and a duplicate key would land in the blob."""
    out: dict[str, object] = {}
    for cfg_field, input_name in PER_SIDE_EA_INPUTS.items():
        for side, prefix in (("buy", "B_"), ("sell", "S_")):
            v = getattr(cfg, f"{cfg_field}_{side}")
            if cfg_field == "tp_type_base":
                v = _TP_TYPE_CODES[v]
            elif cfg_field == "mult_type_base":
                v = _MULT_TYPE_CODES[v]
            elif cfg_field == "open_first_order_base":
                v = "true" if v else "false"
            elif cfg_field == "pause_on_close_base":
                v = _pause_on_close_minutes(v, f"{cfg_field}_{side}")
            out[f"{prefix}{input_name}"] = v
    for cfg_field, input_name in _DYNAMIC_BASE_EA_INPUTS.items():
        for side, prefix in (("buy", "B_"), ("sell", "S_")):
            out[f"{prefix}{input_name}"] = getattr(cfg, f"{cfg_field}_{side}")
    return out


# str <-> int enum codes for the two GLOBAL enum EA inputs (matches
# set_converter._GAP_CONTROL's mapping exactly - kept independent rather
# than imported to avoid a set_converter <-> config circular import).
_GAP_CONTROL_CODES = {"no_gap": 0, "inc_lot": 1, "op_stop": 2}

# SupervisorConfig field -> EA input name, for the new (2026-07-11) GLOBAL
# fields that are plain scalars (diff-based emission, like PER_SIDE_EA_INPUTS -
# every one of these has its SupervisorConfig default EQUAL to the EA's
# shipped default, so an untouched config emits nothing for them; see the
# module docstring for why the candle filter cluster is handled separately,
# unconditionally, instead).
# Inverse of set_converter._TF_TO_MINUTES (minutes -> ENUM_TIMEFRAMES), for
# emitting VolCandleTF to the tester (T-110). Kept next to the map that uses
# it; the parsing direction lives in set_converter.py.
_MINUTES_TO_TF = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 10: 10, 12: 12, 15: 15,
                  20: 20, 30: 30, 60: 16385, 120: 16386, 180: 16387,
                  240: 16388, 360: 16390, 480: 16392, 720: 16396, 1440: 16408}

_GLOBAL_EA_INPUTS = {
    # T-071 (2026-08-15): ОТПРАВЛЯЕТСЯ, наконец. Это тот самый вход, про
    # который 14.08 записали «честная починка - СЛАТЬ его, но это большая
    # правка и здесь не делается» (см. CORRECTION в шапке модуля). Правка
    # оказалась в одну строку, а цена отсрочки - измерима.
    #
    # ЧТО БЫЛО НЕ ТАК С ПРЕЖНЕЙ ПОЧИНКОЙ. Она свела питоновское умолчание к 60,
    # прочитав 60 из лога реального прохода. Но лог показывал не умолчание
    # советника, а СОСТОЯНИЕ ПАНЕЛИ в тот раз: незаданный вход тестер берёт из
    # предыдущего прохода. Собственное умолчание советника - 30
    # (logic/defines.mqh), и библиотека сетов несёт 30 в 1328 строках против 60
    # в 304. То есть стороны совпадали ПО СОВПАДЕНИЮ, и любой .set-проход рядом
    # молча его отменял.
    #
    # Полоса, где расхождение молчит, узкая, и это стоит знать: defines.mqh
    # требует MaxSpread == 0 || MaxSpreadStopTradingTimining >= 30, а MaxSpread
    # этот путь всегда шлёт равным 50 - значит остаток 0..29 роняет
    # defines_validate на OnInit, и проход идёт с НУЛЁМ сделок. Тихо расходятся
    # только остатки >= 30 и != 60.
    "max_spread_stop_trading_timing": "MaxSpreadStopTradingTimining",
    "vol_candle_max_size": "VolCandleMaxSize",
    "vol_stop_trade_timing": "VolStopTradeTimining",
    # T-110 (2026-08-18): the SAME defect class T-071 closed for
    # MaxSpreadStopTradingTimining, found the same way - a diverging real
    # pass. VolCandleTF was never sent, so the tester ran whatever the
    # PREVIOUS pass left on the panel: the 08-18 EURUSD control inherited
    # VolCandleTF=30 from a prior pass, measured the vol filter on an M30
    # candle (its 13:00-13:30 range read 240..283 points against the
    # 150-point cap), sat out a 21-minute pause python never took (python
    # correctly measured the M1 candle: 110..167 points), reopened its SELL
    # cycle at 1.08076 instead of 1.07946 - and that one displaced reopen
    # walked straight into the April tariff runup as a 15-knee hang the
    # python run never had. One unsent input, -999.36 on the tester side.
    # NOTE the unit trap this entry dodges: EngineSettings stores MINUTES,
    # the EA input is ENUM_TIMEFRAMES - numerically equal only up to M30
    # (H1 is 16385, not 60). global_tester_inputs() converts via
    # _MINUTES_TO_TF below; a plain field copy would silently send 60.
    "vol_candle_tf_minutes": "VolCandleTF",
    "take_profit_control_noloss_fixpips": "TakeProffitControlNoLossFixPips",
    "gap_max_stop_orders": "GapMaxStopOrders",
    "gap_min_distance_from_market": "GapMinDistanceFromMarket",
    "min_time_step": "MinTimeStep",
    # T-111 (2026-08-18): parsed since the task #105 field audit, modelled by
    # the engine's margin gate - and never SENT, so the tester ran whatever
    # the previous pass left on the panel.
    "min_leverage": "MinLeverage",
    "trade_start_day": "TradeStartDay",
    "trade_start_hour": "TradeStartHour",
    "trade_start_minute": "TradeStartMinute",
    "trade_end_day": "TradeEndDay",
    "trade_end_hour": "TradeEndHour",
    "trade_end_minute": "TradeEndMinute",
}

# T-111 (2026-08-18): everything below is sent as a CONSTANT, and the reason
# each constant is what it is gets one line here, because "sent" without "why
# this value" is how the next drift starts. Background: an input this project
# does not send is NOT defaulted by the tester - it is inherited from whatever
# the PREVIOUS pass left on the panel. Three real incidents in one month:
# ReflectSellSettingsToBuy (2026-07-11), MaxSpreadStopTradingTimining (T-071),
# VolCandleTF (T-110, one inherited input = -999.36 on the EURUSD control).
# The set-difference against the EA's own 268-input panel dump is pinned by
# tests/test_config.py::test_every_panel_input_is_sent_or_named - a NEW panel
# field will fail that test until someone names a decision for it here.
_T111_FIXED_EA_INPUTS: dict[str, object] = {
    # Python always models both sides unless the config says otherwise;
    # TradeBuy/TradeSell themselves are sent from the config (see
    # global_tester_inputs) - listed here only so the census test knows
    # they are deliberate.
    # Bridge mode: verify/campaign passes are REPLAY passes. The replay pair
    # (SupervisorReplayEnabled/FileName) is sent by run_backtest_pass's hard
    # block; an inherited BridgeEnabled=true from a live-driver experiment
    # would make the EA poll a command file mid-backtest.
    "SupervisorBridgeEnabled": "false",
    "SupervisorCommandFileName": "",
    "SupervisorCommandPollingSec": 2,
    # The EA polls the replay schedule once per GlobalParamsUpdateTiming
    # seconds; every verified pass ran at 60, and an inherited 5 would apply
    # schedule rows at a different moment within the bar.
    "GlobalParamsUpdateTiming": 60,
    # The ct-timer period the whole TP mechanic runs on. EngineSettings
    # models 90 (its own default == the EA's shipped default) and
    # SupervisorConfig carries no field for it, so 90 is what python
    # ALWAYS simulates on the campaign path.
    "TakeProffitControlTiming": 90,
    # LogVerbose is not trade-relevant but it is FORENSICS-relevant: every
    # per-knee line, panel dump and vol-pause message this project's
    # comparisons read exists only at 2. An inherited 0 would blind
    # t091_entry_match and the T-110-style investigations silently.
    "LogVerbose": 2,
    "MagicNumber": 1110,   # single-EA tester context; pinned, not trusted
    "AddComment": "",
    # Gates python does not model; 0/false is "off", which is exactly what
    # the engine simulates. An inherited nonzero would silently strangle
    # entries (MaxTradePairs/CurrencyBlock) or force-close a side
    # (S_/B_CloseAllOrders).
    "MaxTradePairs": 0,
    "CurrencyBlock": 0,
    "B_CloseAllOrders": "false",
    "S_CloseAllOrders": "false",
}
# The 40 scheduler-pause datetimes (TradePause1..10 / NewPositionPause1..10,
# Start/End) - sinput, unmodelled by python, 0 = window disabled.
for _n in range(1, 11):
    for _fam in ("TradePause", "NewPositionPause"):
        _T111_FIXED_EA_INPUTS[f"{_fam}{_n}Start"] = 0
        _T111_FIXED_EA_INPUTS[f"{_fam}{_n}End"] = 0

_GUARD_EA_INPUTS = {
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


def candle_filter_tester_inputs(cfg: "SupervisorConfig") -> dict[str, object]:
    """The first-order candle filter cluster, ALWAYS emitted explicitly
    (not diff-based like everything else here) - the SupervisorConfig lab
    default (0, disabled) deliberately does NOT equal the EA's shipped
    default (3, enabled - see engine/settings.py's candles_for_open_first_
    order comment), so silently omitting it when untouched would risk the
    already-open Tester Settings tab carrying a stale nonzero value from a
    PRIOR pass (same reasoning as MaxOpenOrders - see per_side_tester_
    inputs' docstring for the real incident that generalized this to
    every new-field emission function). Same value on both sides (the
    real EA has one filter for the whole bot, see the module docstring)."""
    return {
        "CandlesToOpen1Order": cfg.candles_for_open_first_order,
        "CandlesToOpen1Order_OpenClose": str(cfg.candles_for_open_first_order_open_close).lower(),
        "CandlesToOpen1Order_MinPips": cfg.candles_for_open_first_order_min_pips,
        "CandlesToOpen1Order_MaxPips": cfg.candles_for_open_first_order_max_pips,
        "ReversSignalToOpen1Order": str(cfg.revers_signal_to_open_first_order).lower(),
    }


def global_tester_inputs(cfg: "SupervisorConfig") -> dict[str, object]:
    """Every other new (2026-07-11) GLOBAL field, ALWAYS emitted explicitly
    (not diff-based - see per_side_tester_inputs' docstring for the real
    incident that made this the rule for every new-field emission
    function, not just this one) - gap_control (enum), vol_candle_*,
    take_profit_control_noloss_fixpips, close-all-daily, IntraDay windows,
    AccountGuards. Does NOT include the candle filter - see
    candle_filter_tester_inputs()."""
    out: dict[str, object] = {"GapControl": _GAP_CONTROL_CODES[cfg.gap_control]}

    for cfg_field, input_name in {**_GLOBAL_EA_INPUTS, **_GUARD_EA_INPUTS}.items():
        out[input_name] = getattr(cfg, cfg_field)

    # VolCandleTF is stored as MINUTES on the config but the EA input is an
    # ENUM_TIMEFRAMES value - equal numbers up to M30, then 60 min = 16385
    # (PERIOD_H1) etc. _MINUTES_TO_TF is the inverse of set_converter's
    # _TF_TO_MINUTES; an unmapped minute count refuses loudly rather than
    # shipping a number the EA would reject (or worse, reinterpret).
    minutes = cfg.vol_candle_tf_minutes
    if minutes not in _MINUTES_TO_TF:
        raise ValueError(
            f"vol_candle_tf_minutes={minutes} has no ENUM_TIMEFRAMES "
            f"equivalent - refusing to send a wrong VolCandleTF (T-110)")
    out["VolCandleTF"] = _MINUTES_TO_TF[minutes]

    # T-111: OpenFirstOrderTF is LITERALLY the same defect class T-110 closed
    # for VolCandleTF - the first-order candle filter's timeframe, stored on
    # the config as MINUTES (candle_filter_tf_minutes, default 1 = M1, which
    # is what candle_bars_from_ticks resamples for the engine), sent as
    # ENUM_TIMEFRAMES, never sent before, inherited from the panel.
    cf_minutes = cfg.candle_filter_tf_minutes
    if cf_minutes not in _MINUTES_TO_TF:
        raise ValueError(
            f"candle_filter_tf_minutes={cf_minutes} has no ENUM_TIMEFRAMES "
            f"equivalent - refusing to send a wrong OpenFirstOrderTF (T-111)")
    out["OpenFirstOrderTF"] = _MINUTES_TO_TF[cf_minutes]

    # T-111: the per-side master switches, from the config's own fields (a
    # .set-derived config may honestly run one-sided); an inherited false
    # would silently kill a side - the same failure shape as the 2026-07-11
    # ReflectSellSettingsToBuy incident.
    out["TradeBuy"] = "true" if cfg.trade_buy else "false"
    out["TradeSell"] = "true" if cfg.trade_sell else "false"

    out.update(_T111_FIXED_EA_INPUTS)

    out["CloseAllOrders_EveryDay_Hour"] = cfg.close_all_orders_daily_hour
    out["CloseAllOrders_EveryDay_Minute"] = cfg.close_all_orders_daily_minute

    for family, ea_prefix in (("intraday_first_order", "IntraDay"),
                              ("intraday_stop_trade", "IntraDayStopTrade")):
        for n in range(1, 11):  # all 10 EA slots (2026-07-12: was 2)
            for suffix, ea_suffix in (("start_hour", "StartHour"), ("start_minute", "StartMinute"),
                                      ("end_hour", "EndHour"), ("end_minute", "EndMinute")):
                cfg_field = f"{family}_window{n}_{suffix}"
                out[f"{ea_prefix}{n}{ea_suffix}"] = getattr(cfg, cfg_field)

    return out


# Backward-compat aliases (PLAN_CORE §3, pre-2026-07-11 name) - the original
# 6 ladder fields are a subset of PER_SIDE_STATIC_FIELDS now that every
# static per-side field uses the same mechanism.
LADDER_STATIC_FIELDS = {k: v for k, v in PER_SIDE_STATIC_FIELDS.items()
                        if k in ("grid_add_pips_base", "grid_level2_start_base",
                                 "grid_level2_add_pips_base", "mult_start_base",
                                 "multi_lots_level2_start_base", "multi_lots_level2_corr_base")}

# Per-symbol Optuna search bands for the two PIP-denominated tunables (task
# #6, 2026-07-10) - shared by optimize_supervisor_config.py and
# optimize_supervisor_config_fast.py the same way TUNABLE_FIELDS is, so the
# two samplers can't drift apart.
#
# Units: the project pip = 10 points on 3/5-digit symbols, 1 point otherwise
# (SymbolSpec.pip_size / layer_account::bit_multiplier). That convention is
# what makes ONE default band cover every FX pair INCLUDING 3-digit JPY
# quotes: the EA author's own usdjpy/eurjpy MultiCur sets sit at grid_step
# 12-16 / TP 12-20 pips - numerically the same band as his eurusd/eurcad/
# usdcad/eurgbp sets (12-20/12-20), because a JPY pip is already point*10 =
# 0.01. Checked against all 99 community .set files 2026-07-10: no FX pair
# (majors, JPY crosses, CAD/NZD/CHF crosses) steps outside ~5-100.
#
# XAUUSD is the genuine exotic: digits=2, so 1 pip = 1 point = $0.01, and
# the author's working gold sets use grid_step 60-100 (230 on the 2.5-year
# "обкатанный" one), TP 28-95 - a 5-10x wider numeric band than FX. The
# user's own stated working range is step 100-200.
SEARCH_BANDS: dict[str, dict[str, tuple[int, int]]] = {
    # the two historical bands are the 2026-07-05 recalibration UNCHANGED
    # (anti-drift: campaigns stay comparable); the two *_add_pips ladder
    # bands (PLAN_CORE §3, sampled only with --tune-ladder) are calibrated
    # from the 99-community-set scan 2026-07-10: FX GridStep_AddPips
    # median 1 / p75 25, Level2_AddPips p75 6 / max 7; XAUUSD AddPips
    # p75 56 / max 161, Level2_AddPips max 41.
    # FX step/take widened 2026-08-24 by operator decision (T-139): the old
    # 8-40/8-25 calibration CUT THE PAYING PART of the take axis - T-120
    # measured tp08 beating the whole in-band family, T-132 put the paying
    # take/step ratio at 0.35-0.5. Old bands kept here for the record:
    # step (8, 40), take (8, 25) - campaigns before this date are NOT
    # comparable to v2 campaigns (a deliberate comparability epoch break).
    # take < 5 is an UPPER estimate by construction (costs 27-57% of gross
    # at tp2, slippage unmodeled - T-120); pickers must read the cost share.
    "FX": {"grid_step_base_pips": (2, 50), "take_proffit_base_pips": (2, 40),
           "grid_add_pips_base": (0, 25), "grid_level2_add_pips_base": (0, 12)},
    "XAUUSD": {"grid_step_base_pips": (60, 240), "take_proffit_base_pips": (20, 100),
               "grid_add_pips_base": (0, 160), "grid_level2_add_pips_base": (0, 60)},
}

# ============================================================================
# T-148: the band-epoch registry - "expansion only as an A/B, never on faith"
# (operator's rule, 2026-08-24; the T26 lesson: search intensity alone makes
# results WORSE). A band change is a comparability break between catalogs,
# so every epoch must carry its date, its grounding task and the EVIDENCE
# (an A/B pair or an edge-detector signal) that justified the move. The
# current SEARCH_BANDS must equal the LAST epoch here - the test refuses a
# band edit that skips this registry, and refuses an epoch without a date
# or basis. Campaigns print the epoch in their header so a catalog's log
# names which search space produced it.
# ============================================================================
BAND_EPOCHS: tuple[dict, ...] = (
    {
        "epoch": "v1",
        "date": "2026-07-05",
        "task": "recalibration 2026-07-05 + ladder adds 2026-07-10",
        "basis": "99-set community library scan (harvest_optimization_ranges)",
        "bands": {
            "FX": {"grid_step_base_pips": (8, 40),
                   "take_proffit_base_pips": (8, 25),
                   "grid_add_pips_base": (0, 25),
                   "grid_level2_add_pips_base": (0, 12)},
            "XAUUSD": {"grid_step_base_pips": (60, 240),
                       "take_proffit_base_pips": (20, 100),
                       "grid_add_pips_base": (0, 160),
                       "grid_level2_add_pips_base": (0, 60)},
        },
    },
    {
        "epoch": "v2",
        "date": "2026-08-24",
        "task": "T-139",
        "basis": ("A/B evidence: T-120 (tp08 beat the whole in-band family; "
                  "band cut the paying part of the take axis) + T-132 "
                  "(paying take/step ratio 0.35-0.5); operator decision 23.08"),
        "bands": SEARCH_BANDS,
    },
    {
        "epoch": "v3",
        "date": "2026-08-30",
        "task": "T-176",
        "basis": ("the PAYING exit family entered the search space: money "
                  "basket take (cbm) and ladder cutoff were absent from "
                  "TUNABLE_FIELDS altogether, while the tiered take and its "
                  "fix-pips drew from bands that cut off two of the three "
                  "measured knees (T-131) and a third of every draw as "
                  "invalid. Measured: paired 60-trial campaigns on one "
                  "symbol gave income/floor 2.0168 on the new space against "
                  "1.6033 on the old, and the old-space champion held all "
                  "four exits at zero because no other value was offered."),
        # Bands themselves are unchanged for the geometry axes - what moved
        # is WHICH axes exist. The epoch still has to be stamped: a campaign
        # that can reach cbm is not comparable with one that cannot, and the
        # 13-symbol v2 rollout was judged before this.
        "bands": SEARCH_BANDS,
    },
)


def current_band_epoch() -> dict:
    """The epoch the current SEARCH_BANDS belongs to (the registry's last)."""
    return BAND_EPOCHS[-1]

# Symbol-agnostic ladder bands (level indices / the level2 multiplier
# correction are knee counts and coefficients, not pips). Same community-set
# scan: MultStart FX 0-13 med 3 / XAU 2-10 med 2; MultLevel2 max 14;
# MultCorr med 0.01 / p75 0.03 (negatives exist in the wild; the band was
# one-sided 0.0..0.05 - the NEGATIVE half added 27.11 per the operator's
# wall-removal order (the falling lot slope, the third tier axis; the engine
# accepts negatives, the T-687 falling take went by hand for the same band
# reason on its own axis).
# mult_start_base floor raised 0->2 (2026-07-16, task #61's live EA probe):
# a real release5.ex5 pass with B_MultStart=0 refused to init at all ("must
# be > 1 и <= MaxOpenOrders" - the EA's own OnInit error) - 0 or 1 would
# have let an unattended optimizer sample a guaranteed-silent-zero-trades
# trial (validate() used to assume 0 meant "tier disabled", matching the
# OTHER ladder fields below - it does NOT for this one, see validate()).
LADDER_BANDS: dict[str, tuple] = {
    "mult_start_base": (2, 8),
    "grid_level2_start_base": (0, 15),
    "multi_lots_level2_start_base": (0, 14),
    "multi_lots_level2_corr_base": (-0.05, 0.05),
}


def search_band(symbol: str) -> dict[str, tuple[int, int]]:
    """Search band for a symbol; startswith so broker-suffixed names
    (XAUUSD.m, XAUUSDb) land on the gold band too. Everything else is FX."""
    sym = symbol.upper()
    for key, band in SEARCH_BANDS.items():
        if key != "FX" and sym.startswith(key):
            return band
    return SEARCH_BANDS["FX"]


# dataclasses do NOT enforce their own type hints at construction or on
# attribute assignment - SupervisorConfig(mult_start_base_buy=1.486) is
# accepted silently by Python even though the real EA field it feeds
# (S_MultStart) is declared `int` in logic/defines.mqh and simply cannot
# hold a fraction. 2026-07-11 fuzz-testing request: garbage input (wrong
# decimal granularity, Cyrillic/CJK text, bools, NaN/Infinity, None) must
# be REJECTED with a clear message, not silently accepted (drifts from
# what the real EA could ever run) or left to crash deep inside the
# engine/MT5-emission pipeline the first time it's used arithmetically.
# The field's own annotation (int/float/bool/str) IS the EA's own type -
# this project already keeps them in lockstep (module docstring above) -
# so reading dataclasses.fields() is authoritative, not a guess.
_TYPE_SAFE_DEFAULT = {"int": 0, "float": 0.0, "bool": False, "str": "", "str | None": None}


def _type_problems(cfg: "SupervisorConfig") -> tuple[list[str], set[str]]:
    """Checks every SupervisorConfig field's runtime value against its own
    declared type. A whole-number float (3.0) is accepted for an `int`
    field - harmless, not what "1.486 must be impossible" is about - but a
    real fraction, a string, a bool, None, or a non-finite float (NaN/
    Infinity) is not. Returns (problem messages, set of bad field names);
    validate() uses the second to rebind a self it can safely run its own
    (type-assuming) range checks against, without this method ever
    raising on its own input - see validate()'s docstring."""
    problems: list[str] = []
    bad: set[str] = set()
    for f in dataclasses.fields(cfg):
        v = getattr(cfg, f.name)
        if f.type == "int":
            ok = isinstance(v, int) and not isinstance(v, bool)
            if not ok and isinstance(v, float) and not isinstance(v, bool) and math.isfinite(v) and v.is_integer():
                ok = True
            if not ok:
                problems.append(f"{f.name} must be a whole number (the EA's own input is int), got {v!r}")
                bad.add(f.name)
        elif f.type == "float":
            ok = isinstance(v, (int, float)) and not isinstance(v, bool)
            if ok and isinstance(v, float) and not math.isfinite(v):
                ok = False
            if not ok:
                problems.append(f"{f.name} must be a real number, got {v!r}")
                bad.add(f.name)
        elif f.type == "bool":
            if not isinstance(v, bool):
                problems.append(f"{f.name} must be true/false, got {v!r}")
                bad.add(f.name)
        elif f.type == "str":
            if not isinstance(v, str):
                problems.append(f"{f.name} must be a string, got {v!r}")
                bad.add(f.name)
        elif f.type == "str | None":
            if v is not None and not isinstance(v, str):
                problems.append(f"{f.name} must be a string or None, got {v!r}")
                bad.add(f.name)
    return problems, bad


# T-600 E3 (18.10.2026): THE LEVERS STATIC MODE SWITCHES OFF - field -> the neutral value static_engine_settings() forces. ONE list: the method splices it in and static_off_levers()
# reads it, so a lever added to static mode is refused by the static TWIN from the same edit. Every one is nevod-only (the real EA has no counterpart) and static mode is the mode that
# claims identity with a .set dispatch. Comments below are the original ones of the method.
STATIC_OFF_LEVERS = {
    # Т80: static mode is the mode that CLAIMS identity with a real
    # .set dispatch, and the real Setka v1.43 has no basket-depth
    # trigger. So static mode DISABLES it outright rather than merely
    # declaring the config incompatible - "MT5-identical" has to be
    # identical, not "identical except for the extra rule". A run
    # that wants the trigger runs the adaptive/campaign path, where
    # per_side_engine_overrides() carries the field through and the
    # card is stamped not-MT5-compatible.
    "close_basket_at_level": 0,
    "reopen_after_depth_close_hours": 0.0,
    "reopen_after_depth_close_steps": 0.0,
    "take_profit_decay_after_hours": 0.0,       # T-134, nevod-only
    "take_profit_decay_frac": 0.0,
    "dd_lot_stress_percent": 0.0,               # T-693 S3, nevod-only
    "dd_lot_stress_factor": 1.0,                # T-693 S3, neutral 1.0
    "dd_take_stress_percent": 0.0,              # T-693 S3 take-side, nevod-only
    "dd_take_stress_factor": 1.0,               # T-693 S3 take-side, neutral 1.0
    "close_basket_at_floating_money": 0.0,      # T-151, nevod-only
    # T-362, nevod-only: the real EA has no age trigger at all, so a
    # run claiming identity with a .set dispatch must not carry one.
    "close_basket_at_age_hours": 0.0,
    # T-613 stage A, nevod-only: the conditional falling tier is a
    # no-EA counterpart, so the mode that claims identity switches it off.
    "take_proffit_level_age_hours": 0.0,
    "take_proffit_level_age_tier": 0,
    # T-351, nevod-only. Static mode is the mode that CLAIMS
    # identity with a real .set dispatch, so the lever is switched
    # off outright - and note the take factor is neutral at 1.0,
    # not at 0.0.
    "partial_exit_close_deepest": 0,
    "partial_exit_at_level": 0,
    "partial_exit_after_hours": 0.0,
    "partial_exit_require_both": False,
    "partial_exit_take_factor": 1.0,
    # T-514, nevod-only: the selective risk-off lever has no EA
    # counterpart, so the mode that claims identity switches it off
    # outright - the gate AND both per-side thresholds.
    "riskoff_windows": [],
    "riskoff_book_lots": 0.0,
    "riskoff_keep_lots": 0.0,
    # T-415, nevod-only: своп в линии безубытка. Статический
    # режим заявляет тождество с рассылкой .set, значит рычаг
    # выключается наотрез.
    "noloss_swap_mode": "off",
}


def static_off_levers(cfg: "SupervisorConfig") -> dict[str, object]:
    """T-600 E3: {"field (side)": armed value} of the nevod-only levers this config CARRIES and static_engine_settings() would switch off without a word.
    Read from the settings the engine is built from (base_engine_settings carries the per-side levers through per_side_engine_overrides) against the neutral value of STATIC_OFF_LEVERS.
    The static TWIN of a champion (scripts/run_fixed_pass.py force_static=True, t485_reserve.run_history(static=True)) refuses when this is not empty: a twin that quietly drops the
    depth close is a different thing wearing the champion's name. Conservative on purpose - a modifier left behind (a re-entry gate without a depth close) is listed too, and the
    author clears it in the patch, which is a lawful way to say that the twin is meant to run without it."""
    out: dict[str, object] = {}
    for side in ("buy", "sell"):
        base = cfg.base_engine_settings(side, None)
        for name, neutral in STATIC_OFF_LEVERS.items():
            v = getattr(base, name)
            if (list(v or []) != list(neutral)) if isinstance(neutral, list) else (v != neutral):
                out[f"{name} ({side})"] = v
    return out


@dataclass
class SupervisorConfig:
    symbol: str
    timeframe: str = "H1"
    bars: int = 300

    # Regime detection (direction-agnostic — ADX measures trend strength only).
    adx_period: int = 14
    adx_trend_threshold: float = 30.0   # enter "trending" regime above this
    adx_release_threshold: float = 25.0  # only leave "trending" below this (hysteresis)
    # V5 (ROADMAP.md, 2026-07-11): a REAL on/off switch for the ADX
    # trend-kill-switch, separate from adx_trend_threshold/adx_release_
    # threshold. Before this field, "off" could only be simulated by
    # setting the thresholds somewhere the gate never actually fires -
    # not a real toggle (confirmed gap, see ROADMAP.md's V5). Default True
    # = today's behavior unchanged. Does NOT touch vol_ratio-based grid/
    # lot scaling (that's ATR-driven, a separate mechanism from the ADX
    # trend gate) - see policy.build_overrides().
    use_adx_gate: bool = True

    # Volatility normalization.
    atr_period: int = 14
    vol_baseline_bars: int = 200   # rolling window for the ATR baseline (median)
    vol_ratio_min: float = 0.5
    vol_ratio_max: float = 3.0

    # Base ("calm market") values — DYNAMIC, flow through policy.py's
    # build_overrides() every bar, scaled by vol_ratio. Buy/sell independent
    # since 2026-07-11 (were one shared value - see module docstring).
    # 2026-07-10: were 250/180 — a 10x unit slip (EA POINTS pasted into a
    # PIP-denominated field; the author's own sets run grid_step 12-20 pips).
    # Mostly dormant on 5-digit FX ("almost never adds"), but on XAUUSD
    # (pip = $0.01) a 250-pip step is an ACTIVE, never-vetted config.
    grid_step_base_pips_buy: int = 25
    grid_step_base_pips_sell: int = 25
    take_proffit_base_pips_buy: int = 18
    take_proffit_base_pips_sell: int = 18
    multi_lots_factor_base_buy: float = 1.35
    multi_lots_factor_base_sell: float = 1.35
    mult_stop_base_buy: int = 6
    mult_stop_base_sell: int = 6
    max_lot_base_buy: float = 8.0
    max_lot_base_sell: float = 8.0

    # Ladder geometry (PLAN_CORE §3, 2026-07-10) + the 2026-07-11 expansion -
    # STATIC native EA inputs, per side since 2026-07-11 (PER_SIDE_STATIC_FIELDS
    # above has the full field->EngineSettings map). Defaults = the EA's
    # shipped input defaults EXACTLY (= EngineSettings defaults) - an
    # untouched config stays bit-identical to every pre-expansion run.
    # ФИН-БЕЗОПАСНОСТЬ: мульт-параметры и лот - главный усилитель стоп-аута;
    # каждое из этих полей проходит validate() И margin-prune (margin_check
    # считает worst-case по полной геометрии лестницы, теперь на каждую
    # сторону отдельно).
    grid_add_pips_base_buy: int = 1
    grid_add_pips_base_sell: int = 1
    grid_level2_start_base_buy: int = 10
    grid_level2_start_base_sell: int = 10
    grid_level2_add_pips_base_buy: int = 6
    grid_level2_add_pips_base_sell: int = 6
    mult_start_base_buy: int = 3
    mult_start_base_sell: int = 3
    multi_lots_level2_start_base_buy: int = 11
    multi_lots_level2_start_base_sell: int = 11
    multi_lots_level2_corr_base_buy: float = 0.02
    multi_lots_level2_corr_base_sell: float = 0.02
    grid_level_base_buy: int = 6
    grid_level_base_sell: int = 6
    grid_level3_base_buy: int = 0             # 0 = tier disabled
    grid_level3_base_sell: int = 0
    grid_level3_add_pips_base_buy: int = 0
    grid_level3_add_pips_base_sell: int = 0
    grid_stop_base_buy: int = 0               # 0 = uncapped
    grid_stop_base_sell: int = 0
    take_proffit_level1_base_buy: int = 6
    take_proffit_level1_base_sell: int = 6
    take_proffit_level1_corr_base_buy: int = 1
    take_proffit_level1_corr_base_sell: int = 1
    take_proffit_level2_base_buy: int = 0     # 0 = disabled
    take_proffit_level2_base_sell: int = 0
    take_proffit_level2_corr_base_buy: int = 0
    take_proffit_level2_corr_base_sell: int = 0
    take_proffit_level3_base_buy: int = 0     # 0 = disabled
    take_proffit_level3_base_sell: int = 0
    take_proffit_level3_fix_pips_base_buy: int = 0
    take_proffit_level3_fix_pips_base_sell: int = 0
    multi_lots_level3_base_buy: int = 0       # 0 = disabled
    multi_lots_level3_base_sell: int = 0
    multi_lots_level3_corr_base_buy: float = 0.0
    multi_lots_level3_corr_base_sell: float = 0.0
    mult4_base_buy: int = 0                   # 0 = disabled
    mult4_base_sell: int = 0
    mult4_add_base_buy: float = 0.0
    mult4_add_base_sell: float = 0.0
    gap_min_pips_base_buy: int = 10
    gap_min_pips_base_sell: int = 10
    gap_min_percent_base_buy: int = 0
    gap_min_percent_base_sell: int = 0
    gap_lot_koef_base_buy: float = 0.5
    gap_lot_koef_base_sell: float = 0.5
    gap_last_order_koef_base_buy: float = 2.0
    gap_last_order_koef_base_sell: float = 2.0
    currency_for_min_lot_base_buy: int = 0    # 0 = fixed lots
    currency_for_min_lot_base_sell: int = 0
    lots_base_buy: float = 0.01
    lots_base_sell: float = 0.01
    max_open_orders_base_buy: int = 15
    max_open_orders_base_sell: int = 15
    # Т80 (2026-08-14): basket-depth trigger and its re-entry gate, PER SIDE.
    # NOT EA inputs - the real Setka v1.43 has no such behaviour, so these
    # never go into _GLOBAL_EA_INPUTS/per_side_tester_inputs, static mode
    # zeroes them, and setka_incompatibility_reasons() reports them. See
    # EngineSettings' own comment for what each one means and why the depth
    # is counted the way cycles[].levels counts it.
    close_basket_at_level_base_buy: int = 0
    close_basket_at_level_base_sell: int = 0
    reopen_after_depth_close_hours_base_buy: float = 0.0
    reopen_after_depth_close_hours_base_sell: float = 0.0
    reopen_after_depth_close_steps_base_buy: float = 0.0
    reopen_after_depth_close_steps_base_sell: float = 0.0
    # T-134: nevod-only time-decay of the take (see EngineSettings comment)
    take_profit_decay_after_hours_base_buy: float = 0.0
    take_profit_decay_after_hours_base_sell: float = 0.0
    take_profit_decay_frac_base_buy: float = 0.0
    take_profit_decay_frac_base_sell: float = 0.0
    # NEVOD-ONLY (T-415). Класть ли НАКОПЛЕННЫЙ СВОП корзины в линию
    # безубытка. "off" - как у советника: у открытой позиции MT5 отдаёт своп
    # входной сделки нулём, поэтому долго висящая корзина закрывается по
    # цели "безубыток плюс отступ" и всё равно в минусе. "cost_only" -
    # член применяется только при ОТРИЦАТЕЛЬНОМ свопе, цель уезжает ОТ
    # рынка. "both" - в обе стороны, но у стороны с положительным свопом
    # цель едет НАВСТРЕЧУ рынку и учащает несмоделированный отказ
    # "Invalid stops", поэтому both несёт UNVERIFIED.
    noloss_swap_mode_base_buy: str = "off"
    # NEVOD-ONLY (T-415). То же для стороны продаж; у неё своп обычно
    # положителен, и режим both двигает цель к рынку - см. ENGINE_PARITY.md.
    noloss_swap_mode_base_sell: str = "off"
    # T-151: nevod-only money-close of the basket at floating profit net of
    # full closing costs (see EngineSettings comment). Same class as above:
    # never an EA input, zeroed by static mode, reported by
    # setka_incompatibility_reasons().
    close_basket_at_floating_money_base_buy: float = 0.0
    close_basket_at_floating_money_base_sell: float = 0.0
    # T-351: nevod-only PARTIAL exit - take the n deepest knees off and leave
    # the rest of the ladder leading breakeven (see the EngineSettings
    # comment). Same class as the four blocks above: never an EA input,
    # neutralised by static mode, reported by setka_incompatibility_reasons.
    # The campaign axes are the arming rule (depth, age or both), n, and the
    # post-exit take factor - deliberately NOT a "which knee" axis: the
    # ladder census of 18.09 showed 58-67% of the ladder sitting on the lot
    # cap, so every deep knee carries the same lot and the DEEPEST one is
    # strictly closest to the market.
    close_basket_at_age_hours_base_buy: float = 0.0
    close_basket_at_age_hours_base_sell: float = 0.0
    take_proffit_level_age_hours_base_buy: float = 0.0        # T-613 stage A
    take_proffit_level_age_hours_base_sell: float = 0.0
    take_proffit_level_age_tier_base_buy: int = 0             # T-613 stage A
    take_proffit_level_age_tier_base_sell: int = 0
    partial_exit_close_deepest_base_buy: int = 0
    partial_exit_close_deepest_base_sell: int = 0
    partial_exit_at_level_base_buy: int = 0
    partial_exit_at_level_base_sell: int = 0
    partial_exit_after_hours_base_buy: float = 0.0
    partial_exit_after_hours_base_sell: float = 0.0
    partial_exit_require_both_base_buy: bool = False
    partial_exit_require_both_base_sell: bool = False
    partial_exit_take_factor_base_buy: float = 1.0
    partial_exit_take_factor_base_sell: float = 1.0
    # T-514: nevod-only SELECTIVE RISK-OFF - while a gate window (riskoff_windows
    # below) is on AND this side's open volume has reached the book threshold,
    # ONE reaction on this side: keep == 0 closes the whole side at market (mode
    # F, close_reason "riskoff"), keep > 0 closes the outermost knees until the
    # volume is <= keep (mode H). Lots, not units: the lab converts. Same class
    # as the blocks above - never an EA input, neutralised by static mode,
    # reported by setka_incompatibility_reasons, refused by the live layer.
    # Deliberately NOT in TUNABLE_FIELDS (no measurement names a band), so
    # catalog.hashing.param_hash is BLIND to them - see CORE_LOG T-514.
    riskoff_book_lots_base_buy: float = 0.0     # T-514: 0 = side off; heavy at open lots >= this
    riskoff_book_lots_base_sell: float = 0.0    # T-514: 0 = side off; heavy at open lots >= this
    riskoff_keep_lots_base_buy: float = 0.0     # T-514: 0 = flatten the side; > 0 = drain to this
    riskoff_keep_lots_base_sell: float = 0.0    # T-514: 0 = flatten the side; > 0 = drain to this
    tp_type_base_buy: str = "tp_level_without_loss"
    tp_type_base_sell: str = "tp_level_without_loss"
    # task #105 field audit (2026-07-19) - see PER_SIDE_STATIC_FIELDS' own
    # comment for why these three exist now. Defaults match EngineSettings'
    # own (open_first_order=True, pause_on_close_in_sec=0, mult_type=
    # "last_order" - the EA's shipped default per settings.py's comment),
    # so any caller that doesn't populate them from a real .set stays
    # byte-identical.
    open_first_order_base_buy: bool = True
    open_first_order_base_sell: bool = True
    pause_on_close_base_buy: int = 0
    pause_on_close_base_sell: int = 0
    mult_type_base_buy: str = "last_order"
    mult_type_base_sell: str = "last_order"

    # Must mirror SUP_MIN/MAX_* in logic/bridge/bridge_command.mqh — values
    # outside these are rejected EA-side anyway, but clamping here avoids
    # sending numbers the EA will just log as rejected.
    # floor lowered 5 -> 2 on 2026-08-24 with the T-139 band widening (the
    # operator's step band starts at 2; a band low under this clamp would
    # sample regions that all collapse to the clamped value - the exact
    # failure tests/test_config.py::test_search_bands_stay_inside_bridge_clamps
    # guards). This is a nevod policy-layer sanity floor, not an EA input;
    # the determinism gate was re-run bit-exact after the change.
    grid_step_min_pips: int = 2
    grid_step_max_pips: int = 2000
    take_proffit_min_pips: int = 1
    take_proffit_max_pips: int = 5000
    multi_lots_factor_min: float = 1.0
    multi_lots_factor_max: float = 3.0

    # --- new GLOBAL fields (2026-07-11) - ONE shared value for both sides,
    # matching the real EA exactly (see module docstring for why these
    # aren't split per side). Defaults = shipped EA defaults where the
    # EA ships the feature ON (gap_control, vol_candle*); the candle
    # filter master switch stays 0 (disabled) per the 2026-07-07 decision -
    # see engine/settings.py's candles_for_open_first_order comment - this
    # project's lab default is filterless, the filter is now reachable
    # for anyone who wants to search over it.
    gap_control: str = "op_stop"
    # GapMaxStopOrders/GapMinDistanceFromMarket (2026-07-11 identity-audit
    # follow-up) - shape the op_stop pending-ladder built in tick_core.py's
    # _build_gap_ladder(). Defaults = the EA's shipped values exactly
    # (engine/settings.py's gap_max_order_stop/gap_min_pips_from_market) -
    # an untouched config stays bit-identical to every pre-audit run.
    gap_max_stop_orders: int = 3          # 0 = no cap on ladder depth
    gap_min_distance_from_market: int = 4
    # MinTimeStep (2026-07-12 identity-audit follow-up) - min seconds
    # between level-adds, gated in engine/gating.py's is_min_time_step_
    # valid() (tick_core.py's _can_add_level). Default = EA shipped value
    # (0 = disabled) - near-always 0 in the real .set library.
    min_time_step: int = 0
    # MaxSpread/MaxSpreadStopTradingTimining (task #105 follow-up,
    # 2026-07-18): stored here ONLY so static_engine_settings() (the
    # "genuinely MT5-identical leg" path - see its own docstring) can pass
    # a real .set's own declared value through to EngineSettings instead
    # of silently keeping its class default (50/30) regardless of what the
    # .set says. base_engine_settings()/global_static_overrides() do NOT
    # read these fields - the campaign/optimization path deliberately
    # overrides max_spread uniformly across every config it tests for
    # cross-config comparability (see this module's docstring, "Still
    # excluded: max_spread..."), and that established practice is
    # unchanged. Found via a real GBPJPY verification gap: a community
    # .set's MaxSpread=4 (40 points) never reached the python engine in
    # static_mode, which kept comparing against the class default of 50
    # (500 points) instead - during a real volatility spike (2025-01-20,
    # GBPJPY), this let python's spread gate stay essentially inert while
    # real MT5's repeatedly tripped, AND inflated _min_distance_from_
    # market's op_stop gap-ladder buffer ~6x (0.54 vs real's own logged
    # 0.08), causing _build_gap_ladder to incorrectly report "not a gap"
    # and fall back to a single plain add ~2 hours later than real - the
    # root cause of a 22-vs-20-level cycle divergence (CORE_LOG.md).
    # Defaults match EngineSettings' own (max_spread=50) so any caller that
    # doesn't populate these from a real .set stays byte-identical to every
    # pre-fix run.
    max_spread: int = 50
    # WAS 30 UNTIL 2026-08-14, AND 30 WAS NOT THE EA'S NUMBER (T82 follow-up).
    # The real EA logs its own pause on every spread rejection, verbatim from
    # a XAUUSD verification pass at the 2023-04-03 session open:
    #     01:00:00  Спред  89 выше разрешенного 50. Пауза 60 сек, до 01:01:00.
    #     01:01:00  Спред 129 выше разрешенного 50. Пауза 60 сек, до 01:02:00.
    # Sixty, not thirty - so after every spread trip python resumed half a
    # minute early and opened baskets the EA did not have yet. On gold that
    # fires at every session open and all through the volatile hours, and it
    # desynchronised the whole basket sequence: python 3 329 baskets / 4 890
    # knees against the tester's 3 355 / 4 912. At 60 s the counts land on the
    # tester almost exactly - 3 357 / 4 919, i.e. 0.06% and 0.14% - which is
    # what identifies 60 as correct rather than merely different.
    #
    # THE MODULE DOCSTRING'S REASON FOR EXCLUDING THIS FIELD IS FALSE for the
    # campaign verify path: it says the project "already overrides them in
    # every backtest pass for comparability", but _GLOBAL_EA_INPUTS carries no
    # entry for it, so verify_catalog_run sends nothing and the EA falls back
    # to ITS shipped default. Two shipped defaults that disagree is exactly
    # the silent-divergence class this project keeps paying for. The static
    # .set path (per_side_tester_inputs) DOES send it and was always fine.
    max_spread_stop_trading_timing: int = 60
    # touch_epsilon (core #108 UPDATE 41, made per-set 2026-07-25): exact-touch
    # ADD-gate tie-break-to-FILL, PER-CONFIG and default OFF (never global -
    # the fleet A/B proved it a coin-flip re-roll elsewhere, decisive only on
    # touch-hinged sets like GBPCAD_s0/s1). Scoped here + applied via
    # global_static_overrides() so a sweep can carry it per-job without the
    # cross-set leakage the NEVOD_TOUCH_EPS env flag caused (UPDATE 43).
    touch_epsilon: bool = False
    # force_max_spread (2026-07-25, user "всегда max spread"): clamp every
    # tradeable tick's spread UP to the max_spread ceiling (never down) - a
    # python-only worst-case execution stress. PER-CONFIG, default OFF. See
    # EngineSettings.force_max_spread for the exact semantics.
    force_max_spread: bool = False
    # spread_pad_pips (#18, 2026-07-25): add N synthetic pips to every tick's
    # real spread - python-only stress, PER-CONFIG, default 0.0. See
    # EngineSettings.spread_pad_pips.
    spread_pad_pips: float = 0.0
    # conv_mark_hourly (core #108 UPDATE 49, 2026-07-26): hourly (vs daily)
    # granularity for the guard/stop-out conversion mark - the CHFJPY_s5
    # intraday-drift residual class. PER-CONFIG, default OFF. See
    # EngineSettings.conv_mark_hourly.
    conv_mark_hourly: bool = False
    # guard_conv_frozen (core #108 U50 - the CHFJPY_s5 root cause): replicate
    # the EA's TOOL_CACHED tick_value - guard conversion frozen at the run's
    # first-tick rate. PER-CONFIG, default OFF. See EngineSettings.
    guard_conv_frozen: bool = False
    # round_costs_to_cents (core #108 task #39): book commission per deal and
    # swap per position rounded to cents, the way the tester/live broker
    # ledger does (probe-verified). PER-CONFIG, DEFAULT ON since 2026-08-18.
    # See EngineSettings.round_costs_to_cents.
    round_costs_to_cents: bool = True
    # mt5_price_rounding (T-091, 2026-08-17): нормировать цены как терминал
    # (десятичное представление в 15 значащих, половина ОТ НУЛЯ), а не
    # питоновским round(). Один пункт тейка на золоте. ПЕР-КОНФИГ, ПО
    # УМОЛЧАНИЮ ВКЛЮЧЁН с 18.08.2026 - эталон детерминизма пересдан под него,
    # а не защищён от него. Работает в паре с round_costs_to_cents.
    # См. EngineSettings.mt5_price_rounding.
    mt5_price_rounding: bool = True
    # MinLeverage (task #105 field audit, 2026-07-19): same silently-
    # dropped-field class as max_spread - conv.long_settings.min_leverage
    # parses correctly (set_converter.py's _GLOBAL_FIELDS) but had no
    # SupervisorConfig field to land in at all, so a .set's real MinLeverage
    # never reached gating.is_leverage_valid(). Applied via
    # global_static_overrides() below (NOT static-only like max_spread -
    # no documented reason exists to hold it fixed across a campaign, and
    # it's rarely nonzero anyway). Default matches EngineSettings' own (0 =
    # disabled).
    min_leverage: int = 0
    # TradeSell/TradeBuy (task #105 field audit, 2026-07-19): the EA's own
    # per-side master trading switch, parsed into conv.trade_sell/trade_buy
    # (SetConversion top-level, not conv.long_settings - it's not a native
    # EngineSettings field, the closest analogue is open_positions, a
    # SEPARATE supervisor remote-control concept - see static_engine_
    # settings()'s own comment for the full mapping rationale). Applied in
    # static_engine_settings() AND, since 2026-09-17 (T-274), in
    # base_engine_settings() as well. The original placement (#105) left the
    # adaptive path on EngineSettings' own True, on the argument that a
    # from-scratch campaign config has no .set to respect; that argument
    # covers configs which never touch the switch, and breaks for the ones
    # that do - a one-tick window let the switched-off side open the tape's
    # first order in 28 measured cards out of 28. See base_engine_settings().
    trade_sell: bool = True
    trade_buy: bool = True
    # OpenFirstOrderTF/VolCandleTF (task #105, 2026-07-19): SetConversion
    # already parses these (candle_filter_tf_minutes/vol_candle_tf_minutes)
    # but neither ever reached SupervisorConfig - build_supervisor_config_
    # dict() (pilot_community_sets.py) now populates them from `conv`
    # directly (they live on SetConversion, not conv.long_settings, so the
    # generic per-name copy loop that handles most global fields can't see
    # them). candle_filter_tf_minutes is consumed directly by supervisor_
    # worker.py's candle_bars_from_ticks() call (it shapes the resample,
    # not an EngineSettings field); vol_candle_tf_minutes flows through
    # global_static_overrides() below into EngineSettings.vol_candle_
    # timeframe_minutes - UNLIKE max_spread, this one is NOT static-only:
    # no documented reason exists to hold a .set's own vol-candle
    # timeframe fixed across a campaign (contrast this module's docstring,
    # "Still excluded: max_spread..."), so it follows vol_candle_max_size/
    # vol_stop_trade_timing's existing placement instead. Defaults (1 = M1)
    # match every existing hardcoded assumption, so any caller that
    # doesn't populate these from a real .set stays byte-identical.
    candle_filter_tf_minutes: int = 1
    vol_candle_tf_minutes: int = 1
    candles_for_open_first_order: int = 0
    candles_for_open_first_order_open_close: bool = True
    candles_for_open_first_order_min_pips: int = 4
    candles_for_open_first_order_max_pips: int = 20
    revers_signal_to_open_first_order: bool = True
    vol_candle_max_size: int = 15
    vol_stop_trade_timing: int = 60
    take_profit_control_noloss_fixpips: int = 3
    close_all_orders_daily_hour: int = 0      # 0/0 = disabled (EngineSettings: None)
    close_all_orders_daily_minute: int = 0
    # Absolute-datetime pause intervals (TradePause{1-10}/NewPositionPause
    # {1-10}Start/End - a set fixes specific calendar ranges, not recurring
    # daily windows; the engine implements them in gating.is_within_any_pause,
    # EngineSettings.trade_pauses/new_position_pauses). Carried as a list of
    # [start, end] ISO-8601 strings (JSON-safe: the campaign json.dumps a cfg
    # without a datetime encoder) - is_within_any_pause normalizes each bound
    # through pd.Timestamp, so strings, np.datetime64 and Timestamps all work.
    # trade_pauses blocks ALL trading; new_position_pauses blocks NEW first
    # orders only. Empty = never paused (the EA's shipped default).
    trade_pauses: list = dataclasses.field(default_factory=list)
    new_position_pauses: list = dataclasses.field(default_factory=list)
    # T-514: the RISK-OFF GATE - [start, end) windows, ISO-8601 NAIVE datetime
    # strings in the tape's own clock, carried exactly like trade_pauses above
    # (list of [start, end] pairs, JSON-safe, one value for both sides) but
    # looked up by bisect, not walked (the lab hands ~150 per year). It is only
    # the gate: the reaction needs riskoff_book_lots_base_* > 0 on a side too,
    # and validate() refuses either half alone. NEVOD-ONLY, static mode zeroes it.
    riskoff_windows: list = dataclasses.field(default_factory=list)  # T-514: [[start, end), ...] naive ISO strings
    # Daily "permit" windows for a NEW cycle's first order - all 10 of the
    # EA's slots (2026-07-12: expanded from 2 - real .set files almost
    # never use more than 1-2, but "crank every handle" means the other
    # 8 must at least be reachable). 0/0/0/0 = that slot disabled.
    intraday_first_order_window1_start_hour: int = 0
    intraday_first_order_window1_start_minute: int = 0
    intraday_first_order_window1_end_hour: int = 0
    intraday_first_order_window1_end_minute: int = 0
    intraday_first_order_window2_start_hour: int = 0
    intraday_first_order_window2_start_minute: int = 0
    intraday_first_order_window2_end_hour: int = 0
    intraday_first_order_window2_end_minute: int = 0
    intraday_first_order_window3_start_hour: int = 0
    intraday_first_order_window3_start_minute: int = 0
    intraday_first_order_window3_end_hour: int = 0
    intraday_first_order_window3_end_minute: int = 0
    intraday_first_order_window4_start_hour: int = 0
    intraday_first_order_window4_start_minute: int = 0
    intraday_first_order_window4_end_hour: int = 0
    intraday_first_order_window4_end_minute: int = 0
    intraday_first_order_window5_start_hour: int = 0
    intraday_first_order_window5_start_minute: int = 0
    intraday_first_order_window5_end_hour: int = 0
    intraday_first_order_window5_end_minute: int = 0
    intraday_first_order_window6_start_hour: int = 0
    intraday_first_order_window6_start_minute: int = 0
    intraday_first_order_window6_end_hour: int = 0
    intraday_first_order_window6_end_minute: int = 0
    intraday_first_order_window7_start_hour: int = 0
    intraday_first_order_window7_start_minute: int = 0
    intraday_first_order_window7_end_hour: int = 0
    intraday_first_order_window7_end_minute: int = 0
    intraday_first_order_window8_start_hour: int = 0
    intraday_first_order_window8_start_minute: int = 0
    intraday_first_order_window8_end_hour: int = 0
    intraday_first_order_window8_end_minute: int = 0
    intraday_first_order_window9_start_hour: int = 0
    intraday_first_order_window9_start_minute: int = 0
    intraday_first_order_window9_end_hour: int = 0
    intraday_first_order_window9_end_minute: int = 0
    intraday_first_order_window10_start_hour: int = 0
    intraday_first_order_window10_start_minute: int = 0
    intraday_first_order_window10_end_hour: int = 0
    intraday_first_order_window10_end_minute: int = 0
    # Daily "pause" windows, gates first orders AND adds - all 10 slots
    # (2026-07-12: expanded from 2, same reasoning as above).
    intraday_stop_trade_window1_start_hour: int = 0
    intraday_stop_trade_window1_start_minute: int = 0
    intraday_stop_trade_window1_end_hour: int = 0
    intraday_stop_trade_window1_end_minute: int = 0
    intraday_stop_trade_window2_start_hour: int = 0
    intraday_stop_trade_window2_start_minute: int = 0
    intraday_stop_trade_window2_end_hour: int = 0
    intraday_stop_trade_window2_end_minute: int = 0
    intraday_stop_trade_window3_start_hour: int = 0
    intraday_stop_trade_window3_start_minute: int = 0
    intraday_stop_trade_window3_end_hour: int = 0
    intraday_stop_trade_window3_end_minute: int = 0
    intraday_stop_trade_window4_start_hour: int = 0
    intraday_stop_trade_window4_start_minute: int = 0
    intraday_stop_trade_window4_end_hour: int = 0
    intraday_stop_trade_window4_end_minute: int = 0
    intraday_stop_trade_window5_start_hour: int = 0
    intraday_stop_trade_window5_start_minute: int = 0
    intraday_stop_trade_window5_end_hour: int = 0
    intraday_stop_trade_window5_end_minute: int = 0
    intraday_stop_trade_window6_start_hour: int = 0
    intraday_stop_trade_window6_start_minute: int = 0
    intraday_stop_trade_window6_end_hour: int = 0
    intraday_stop_trade_window6_end_minute: int = 0
    intraday_stop_trade_window7_start_hour: int = 0
    intraday_stop_trade_window7_start_minute: int = 0
    intraday_stop_trade_window7_end_hour: int = 0
    intraday_stop_trade_window7_end_minute: int = 0
    intraday_stop_trade_window8_start_hour: int = 0
    intraday_stop_trade_window8_start_minute: int = 0
    intraday_stop_trade_window8_end_hour: int = 0
    intraday_stop_trade_window8_end_minute: int = 0
    intraday_stop_trade_window9_start_hour: int = 0
    intraday_stop_trade_window9_start_minute: int = 0
    intraday_stop_trade_window9_end_hour: int = 0
    intraday_stop_trade_window9_end_minute: int = 0
    intraday_stop_trade_window10_start_hour: int = 0
    intraday_stop_trade_window10_start_minute: int = 0
    intraday_stop_trade_window10_end_hour: int = 0
    intraday_stop_trade_window10_end_minute: int = 0

    # Weekly trade window (scheduler.mqh's pre_check_trade_on_week, EA
    # inputs TradeStartDay/Hour/Minute + TradeEndDay/Hour/Minute) - gates
    # ONLY first orders (engine/gating.py's is_within_weekly_trade_window,
    # wired only into is_trade_time_for_first_order, never level-adds -
    # matches the real EA). 2026-07-11 identity-audit follow-up: the
    # engine already implemented this correctly at the EA's shipped
    # defaults (Sun 00:00 -> Sat 12:00); it just wasn't reachable from
    # SupervisorConfig or force-emitted to a real MT5 verification pass.
    # Day: 0=Sunday..6=Saturday (MQL day-of-week numbering).
    trade_start_day: int = 0
    trade_start_hour: int = 0
    trade_start_minute: int = 0
    trade_end_day: int = 6
    trade_end_hour: int = 12
    trade_end_minute: int = 0

    # --- AccountGuards (2026-07-11) - account-level, combined floating P&L,
    # not per-side (see engine/tick_core.py's AccountGuards docstring). All
    # 0 = disabled, matching the EA's shipped .set. ---
    guard_no1order_by_drawdown_percent: float = 0.0
    guard_stop_trade_by_drawdown_percent: float = 0.0
    guard_stop_trade_by_drawdown_percent_off: float = 0.0
    guard_stop_trade_by_drawdown_money: float = 0.0
    guard_stop_trade_by_drawdown_money_off: float = 0.0
    guard_close_all_by_profit_percent: float = 0.0
    guard_close_all_by_profit_money: float = 0.0
    guard_close_all_by_drawdown_percent: float = 0.0
    guard_close_all_by_drawdown_money: float = 0.0
    # when a close-all-by-drawdown fires AND this is set, the EA blocks all
    # future opens PERMANENTLY (tick_core AccountGuards.close_all_by_drawdown
    # _stop_trade). Carried as its own field because the import pipeline
    # otherwise had no SupervisorConfig home for it (the money/percent guard
    # would import but its "and then stop trading" companion would not).
    guard_close_all_by_drawdown_stop_trade: bool = False
    guard_bite_by_drawdown_percent: float = 0.0
    guard_bite_interval_sec: int = 90
    # T-693 S3 (nevod-only, global): the account-stress lot-slope switch.
    account_dd_lot_stress_percent: float = 0.0     # 0 = off
    account_dd_lot_stress_factor: float = 1.0      # 1.0 = neutral
    # T-693 S3 take-side (nevod-only, global): the account-stress take gate.
    account_dd_take_stress_percent: float = 0.0     # 0 = off; the threshold of the JOINT drawdown
    account_dd_take_stress_factor: float = 1.0      # 1.0 = neutral; multiplies the falling take corr under the stress

    poll_interval_sec: int = 5
    ttl_sec: int = 30   # keep this a good multiple of poll_interval_sec
    command_file_name: str | None = None

    # Demo-probe risk sensor (see project memory / conversation notes): a
    # minimal, fixed-parameter grid simulated alongside the real decision,
    # answering "how deep and which way would a grid that started now
    # already be pulling" - a signal tailored to this strategy's own
    # geometry, on top of the generic ADX/vol_ratio regime read.
    use_probe: bool = False
    # Fixed on purpose - the probe is a stable yardstick, not something each
    # trial re-tunes for itself (that would defeat its purpose as a fixed
    # reference instrument). Symmetric by design too - see policy.py.
    # 2026-07-10: same 10x unit slip as the base values above (was 250/180) -
    # a probe grid 10x wider than the market never accumulates levels, so
    # probe-based cuts silently never fired. Any probe campaign run before
    # this date effectively had use_probe=False.
    probe_grid_step_pips: int = 25
    probe_take_profit_pips: int = 18
    probe_multi_lots_factor: float = 1.3
    probe_base_lot: float = 0.01
    # Tunable: how deep the probe has to go before the live side gets cut,
    # and by how much.
    probe_level_threshold: int = 3
    probe_cut_multiplier: float = 0.5

    def account_guards(self):
        """Builds an engine.tick_core.AccountGuards from this config's
        guard_* fields - local import (tick_core.py doesn't import config.py,
        but keeping the dependency one-directional and lazy avoids any risk
        of a future circular import as both modules grow)."""
        from .engine.tick_core import AccountGuards
        return AccountGuards(
            no1order_by_drawdown_percent=self.guard_no1order_by_drawdown_percent,
            stop_trade_by_drawdown_percent=self.guard_stop_trade_by_drawdown_percent,
            stop_trade_by_drawdown_percent_off=self.guard_stop_trade_by_drawdown_percent_off,
            stop_trade_by_drawdown_money=self.guard_stop_trade_by_drawdown_money,
            stop_trade_by_drawdown_money_off=self.guard_stop_trade_by_drawdown_money_off,
            close_all_by_profit_percent=self.guard_close_all_by_profit_percent,
            close_all_by_profit_money=self.guard_close_all_by_profit_money,
            close_all_by_drawdown_percent=self.guard_close_all_by_drawdown_percent,
            close_all_by_drawdown_money=self.guard_close_all_by_drawdown_money,
            close_all_by_drawdown_stop_trade=self.guard_close_all_by_drawdown_stop_trade,
            bite_by_drawdown_percent=self.guard_bite_by_drawdown_percent,
            bite_interval_sec=self.guard_bite_interval_sec,
        )

    def intraday_first_order_windows(self) -> list[tuple[int, int, int, int]]:
        """EngineSettings.intraday_first_order_windows format - only slots
        with a non-all-zero window are included (0/0/0/0 = that slot off).
        All 10 EA slots (2026-07-12: was 2)."""
        out = []
        for n in range(1, 11):
            w = (getattr(self, f"intraday_first_order_window{n}_start_hour"),
                 getattr(self, f"intraday_first_order_window{n}_start_minute"),
                 getattr(self, f"intraday_first_order_window{n}_end_hour"),
                 getattr(self, f"intraday_first_order_window{n}_end_minute"))
            if any(w):
                out.append(w)
        return out

    def intraday_stop_trade_windows(self) -> list[tuple[int, int, int, int]]:
        out = []
        for n in range(1, 11):
            w = (getattr(self, f"intraday_stop_trade_window{n}_start_hour"),
                 getattr(self, f"intraday_stop_trade_window{n}_start_minute"),
                 getattr(self, f"intraday_stop_trade_window{n}_end_hour"),
                 getattr(self, f"intraday_stop_trade_window{n}_end_minute"))
            if any(w):
                out.append(w)
        return out

    def close_all_orders_daily_time(self) -> tuple[int, int] | None:
        if self.close_all_orders_daily_hour == 0 and self.close_all_orders_daily_minute == 0:
            return None
        return (self.close_all_orders_daily_hour, self.close_all_orders_daily_minute)

    def candle_filter_overrides(self) -> dict:
        """EngineSettings constructor overrides for the global candle-filter
        cluster - folded into BOTH sides' base settings identically (the EA
        has one shared value, see module docstring)."""
        return {
            "candles_for_open_first_order": self.candles_for_open_first_order,
            "candles_for_open_first_order_open_close": self.candles_for_open_first_order_open_close,
            "candles_for_open_first_order_min_pips": self.candles_for_open_first_order_min_pips,
            "candles_for_open_first_order_max_pips": self.candles_for_open_first_order_max_pips,
            "revers_signal_to_open_first_order": self.revers_signal_to_open_first_order,
        }

    def global_static_overrides(self) -> dict:
        """Every new GLOBAL field's EngineSettings constructor override,
        folded into BOTH sides' base settings identically."""
        return {
            **self.candle_filter_overrides(),
            "gap_control": self.gap_control,
            "gap_max_order_stop": self.gap_max_stop_orders,
            # max_spread (core bug-hunt #108, 2026-07-21): was static_engine_
            # settings()-ONLY, so every campaign/VERIFICATION run kept the
            # class default 50 (500 points) no matter what the .set declared.
            # The 2026-07-18 fix (see this field's own comment below) closed
            # it for scripts/verify_set.py's path only; YEAR_VERIFY runs the
            # worker WITHOUT --static-mode, so the whole 88-job sweep compared
            # python-at-500-points against MT5-at-the-.set's-own-value. On
            # CHFJPY_s3 that is MaxSpread=3: MT5's spread gate tripped 4553
            # times over the year while python's could not trip at all, and
            # _min_distance_from_market's op_stop ladder anchor was inflated
            # 6x (0.540 vs MT5's own logged 0.070/0.086/0.090/0.098) - every
            # gap ladder landed ~47 pips too shallow. This is NOT the
            # "uniform max_spread for cross-config comparability" the module
            # docstring reserves for the OPTIMIZER: max_spread is not a
            # TUNABLE_FIELD, it is read from the .set. A config not built
            # from a .set keeps SupervisorConfig's default 50, which IS
            # EngineSettings' own default - so this line is a no-op for
            # from-scratch campaign configs and byte-identical to every
            # pre-fix run of them.
            "max_spread": self.max_spread,
            "max_spread_stop_trading_timing": self.max_spread_stop_trading_timing,
            "touch_epsilon": self.touch_epsilon,
            "force_max_spread": self.force_max_spread,
            "spread_pad_pips": self.spread_pad_pips,
            "conv_mark_hourly": self.conv_mark_hourly,
            "guard_conv_frozen": self.guard_conv_frozen,
            "round_costs_to_cents": self.round_costs_to_cents,
            "mt5_price_rounding": self.mt5_price_rounding,
            "gap_min_pips_from_market": self.gap_min_distance_from_market,
            "min_time_step": self.min_time_step,
            "min_leverage": self.min_leverage,
            "vol_candle_max_size": self.vol_candle_max_size,
            "vol_stop_trade_timing": self.vol_stop_trade_timing,
            "vol_candle_timeframe_minutes": self.vol_candle_tf_minutes,
            "take_profit_control_noloss_fixpips": self.take_profit_control_noloss_fixpips,
            "close_all_orders_daily_time": self.close_all_orders_daily_time(),
            "intraday_first_order_windows": self.intraday_first_order_windows(),
            "intraday_stop_trade_windows": self.intraday_stop_trade_windows(),
            "trade_pauses": self.trade_pauses,
            "new_position_pauses": self.new_position_pauses,
            "riskoff_windows": self.riskoff_windows,         # T-514, nevod-only
            "dd_lot_stress_percent": self.account_dd_lot_stress_percent,  # T-693 S3
            "dd_lot_stress_factor": self.account_dd_lot_stress_factor,    # T-693 S3
            "dd_take_stress_percent": self.account_dd_take_stress_percent,  # T-693 S3 take
            "dd_take_stress_factor": self.account_dd_take_stress_factor,    # T-693 S3 take
            "trade_start_day": self.trade_start_day,
            "trade_start_hour": self.trade_start_hour,
            "trade_start_minute": self.trade_start_minute,
            "trade_end_day": self.trade_end_day,
            "trade_end_hour": self.trade_end_hour,
            "trade_end_minute": self.trade_end_minute,
        }

    def base_engine_settings(self, side: str, final_stop_trading) -> "EngineSettings":
        """Builds ONE side's base EngineSettings from this config's static
        fields (per_side_engine_overrides + global_static_overrides), plus
        the mult_stop=0/max_lot=0.0 lab-safety floor and an explicit
        final_stop_trading - the exact assembly loadtest/supervisor_
        worker.py's run_one_trial() used to build inline (as a local
        _make_base closure) before this was pulled out, so every caller
        that needs "a SupervisorConfig turned into an EngineSettings" goes
        through ONE path instead of each writing its own copy that could
        silently drift (see B1/basket_builder.py, which needs the identical
        assembly to build run_portfolio() legs from catalog configs, not a
        second reimplementation of what fields matter).

        side: "buy" or "sell" (per_side_engine_overrides' own convention -
        NOT "long"/"short", which is SettingsSchedule's/engine/schedule.py's
        convention for the SAME two sides).

        final_stop_trading: np.datetime64 - callers pass the ORIGINAL judged
        date_to, never a grace-extended fetch window (final_stop_trading
        only gates NEW first orders, never level-adds or TP closes - see
        run_one_trial's own docstring for why a grid still open at date_to
        must be allowed to keep playing out)."""
        from .engine.settings import EngineSettings
        # mult_stop/max_lot carry the config's OWN base values, not the old
        # 0/0.0 "lab-safety floor" (core #108 UPDATE 34). The floor was inert
        # while every schedule row overwrote both fields and the row values
        # were clamped into acceptance - but rows now follow bridge_apply's
        # real semantics (out-of-range REJECTED, current value keeps), so the
        # base is the fallback the EA itself would keep: the native input.
        # A .set with MaxLotCoef=100 must cap at 100x base like the real EA,
        # not at the supervisor bridge's 50 (schedule row rejected -> this
        # value) and never at 0.0=uncapped (the old floor). For from-scratch
        # campaign configs base==row values anyway, so this is a no-op there.
        #
        # T-041 (2026-08-15): grid_step/take_proffit/multi_lots_factor now come
        # from the config too, for the SAME reason UPDATE 34 moved mult_stop/
        # max_lot here. This base is the value the engine trades whenever no
        # schedule row is in effect - the run's first tick, and any stretch
        # where the cursor has only landed on trending kill-switch rows, which
        # omit all five. It used to be EngineSettings' dataclass defaults
        # (16/14/1.4) on the theory that they equalled the EA's shipped
        # defaults, which is what an un-emitted input would leave in the
        # tester. Two things were wrong with that. The tester does not fall
        # back to the EA's shipped defaults, it keeps THE PREVIOUS PASS's panel
        # values (measured off a real agent log - see _DYNAMIC_BASE_EA_INPUTS).
        # And mult_stop/max_lot had already been moved to config values by
        # UPDATE 34, so the fallback was half-config, half-EA-default and
        # matched neither side of a comparison. Now per_side_tester_inputs()
        # SENDS all five, so the EA's OnInit value is this same number and the
        # two engines fall back together. Callers that want the un-adapted
        # config verbatim already had static_engine_settings(); this method's
        # remaining difference from it is that a schedule may still overwrite
        # these five, which is the whole point of the adaptive path.
        return EngineSettings(
            grid_step=getattr(self, f"grid_step_base_pips_{side}"),
            take_proffit=getattr(self, f"take_proffit_base_pips_{side}"),
            multi_lots_factor=getattr(self, f"multi_lots_factor_base_{side}"),
            mult_stop=getattr(self, f"mult_stop_base_{side}"),
            max_lot=getattr(self, f"max_lot_base_{side}"),
            # TradeBuy/TradeSell ON THE ADAPTIVE PATH TOO (2026-09-17, T-274).
            # Task #105 (2026-07-19) deliberately applied these in
            # static_engine_settings() ONLY, reasoning that a from-scratch
            # campaign config has no .set to respect and this path's
            # open_positions default of True was therefore harmless. That
            # holds while nobody sets the switch explicitly - and stops
            # holding the moment a driver does. Measured cost of the gap:
            # 28 cards out of 28 (11 symbols, two cost books, with and
            # without the spread pad) carried EXACTLY ONE cycle of the
            # side the config had switched off, always the tape's very
            # first, because bridge_replay's first tick runs on the input
            # defaults before the schedule cursor catches up (schedule.py
            # and ENGINE_PARITY's "first tick on the input defaults"). The
            # real EA has no such window: defines_create() reads
            # TradeBuy/TradeSell in OnInit, before tick one. Three of those
            # leaked orders hung for 7-11 months.
            # NOTHING CHANGES FOR A CONFIG THAT LEAVES THE SWITCHES ALONE:
            # both default to True, which is EngineSettings' own default for
            # open_positions, so the settings object is identical field for
            # field and the computed corpus stays comparable.
            open_positions=(self.trade_buy if side == "buy" else self.trade_sell),
            final_stop_trading=final_stop_trading,
            **per_side_engine_overrides(self, side),
            **self.global_static_overrides(),
        )

    def static_engine_settings(self, side: str, final_stop_trading) -> "EngineSettings":
        """Static-mode counterpart of base_engine_settings() (task #62/#96
        follow-up, 2026-07-18 - see ENGINE_PARITY.md's static-vs-adaptive
        principle): the FULL EngineSettings a genuinely MT5-identical,
        schedule-free leg needs. grid_step/take_proffit/multi_lots_factor/
        mult_stop/max_lot come straight from this config's own
        *_base_pips_{side}/*_base_{side} fields - no vol_ratio rescaling, no
        RegimeTracker, no call into policy.py anywhere in this function.
        That is the whole point: a caller building legs this way cannot
        accidentally run the ATR-adaptive layer, because the code path to
        reach it (build_schedule_rows -> policy.build_overrides) is never
        invoked at all - not "happens to net out to vol_ratio=1.0".

        Found 2026-07-18: base_engine_settings() alone is NOT usable as a
        static leg's settings - it deliberately zeroes mult_stop/max_lot as
        a "lab-safety floor" and omits grid_step/take_proffit/
        multi_lots_factor entirely, all five being left for a
        SettingsSchedule row to supply. This method supplies them directly
        instead, via the same replace()+clamp_supervisor_fields() the
        schedule mechanism itself uses (engine/schedule.py::
        SettingsSchedule._apply) - one merge, not partial/chained, since a
        static leg has exactly one settings state for its whole run."""
        from dataclasses import replace
        base = self.base_engine_settings(side, final_stop_trading)
        static_fields = {
            # TradeSell/TradeBuy (task #105 field audit, 2026-07-19): the
            # EA's own master per-side trading switch - "разрешить|
            # запретить открывать [Sell/Buy] ордера и выставлять [Sell/Buy]
            # Stop отложки... в любой момент времени" (vendor v1.54 param
            # table) - i.e. blocks BOTH first orders AND adds/pending
            # stops for that side, matching open_positions' own effect in
            # this engine exactly (checked by both _can_open_first_order
            # and _can_add_level). Previously hardcoded True unconditionally
            # here - conv.trade_sell/trade_buy were parsed correctly by
            # set_converter.py but never consumed anywhere in the
            # run_one_trial path (only scripts/verify_set.py's own
            # standalone script respected them). open_positions is
            # otherwise a SUPERVISOR remote-control field (bridge_apply.mqh)
            # with no connection to the native .set inputs - this is the
            # one place a .set's own TradeSell/TradeBuy value reaches it.
            "open_positions": self.trade_sell if side == "sell" else self.trade_buy,
            # open_first_order is NOT set here anymore (task #105) - it now
            # flows correctly from `base` via per_side_engine_overrides()
            # (PER_SIDE_STATIC_FIELDS' new open_first_order_base entry),
            # sourced from the .set's own S_/B_OpenFirstOrder instead of
            # being hardcoded True regardless of what the .set says.
            "grid_step": getattr(self, f"grid_step_base_pips_{side}"),
            "take_proffit": getattr(self, f"take_proffit_base_pips_{side}"),
            "multi_lots_factor": getattr(self, f"multi_lots_factor_base_{side}"),
            "mult_stop": getattr(self, f"mult_stop_base_{side}"),
            "max_lot": getattr(self, f"max_lot_base_{side}"),
            # task #105 follow-up: a genuinely MT5-identical leg must use
            # the .set's OWN MaxSpread, not the campaign path's fixed
            # override - see this dataclass field's own docstring.
            "max_spread": self.max_spread,
            "max_spread_stop_trading_timing": self.max_spread_stop_trading_timing,
            # the nevod-only levers, switched off outright (the list and the reasons: STATIC_OFF_LEVERS above the class; static_off_levers() reports what it would drop)
            **{k_: (list(v_) if isinstance(v_, list) else v_) for k_, v_ in STATIC_OFF_LEVERS.items()},       # copies: the list must not be shared across sides and calls
        }
        # NO clamp here (core #108 UPDATE 34): every value above is the .set's
        # own NATIVE input, and defines.mqh bounds none of them from above -
        # clamp_supervisor_fields() silently rewrote MaxLotCoef=100 to 50 on
        # the "genuinely MT5-identical" leg, the exact thing this method
        # promises not to do. Supervisor-range enforcement belongs to real
        # bridge override rows (SettingsSchedule._apply -> apply_supervisor_
        # overrides) and optimizer candidates (from_supervisor_config), not
        # to a preset's own declared inputs.
        return replace(base, **static_fields)

    def validate(self) -> list[str]:
        """Mirrors the native EA's own defines_validate() philosophy (see
        logic/defines.mqh's defines_validate()/valid_inte/valid_doub chain)
        for the fields THIS supervisor actually controls.

        Why this exists as a SEPARATE check rather than relying on the
        native one: defines_validate() runs once in OnInit() against
        whatever the native inputs' shipped DEFAULT values are - our
        replay mechanism (bridge_replay.mqh) overrides grid_step/
        take_proffit/mult_stop/multi_lots_factor/max_lot dynamically
        per-bar AFTER OnInit, so the native check never actually sees the
        sampled SupervisorConfig values it's supposedly validating. This
        is the equivalent gate for what actually gets sent.

        Returns a list of human-readable problems - empty means valid.
        Doesn't raise on its own so callers can decide how to react (log,
        prune an optuna trial, etc.) - see optimize_supervisor_config.py's
        objective(), which prunes on any violation alongside margin_check.
        """
        from .margin_check import NATIVE_MAX_OPEN_ORDERS

        problems, bad_fields = _type_problems(self)

        if bad_fields:
            # Rebind self to an arithmetic-safe working copy for every
            # check below - each bad field's problem is already recorded
            # above; the range checks that follow assume numeric/bool/str
            # values and would themselves raise (not just report a
            # problem) on a leftover string/None/NaN, which this method's
            # own docstring promises never happens. Rebinding a parameter
            # name is ordinary Python; the caller's original object is
            # untouched (dataclasses.replace returns a new instance).
            self = dataclasses.replace(self, **{
                f.name: _TYPE_SAFE_DEFAULT.get(f.type, 0)
                for f in dataclasses.fields(self) if f.name in bad_fields
            })

        if self.gap_control not in _GAP_CONTROL_CODES:
            problems.append(
                f"gap_control must be one of {sorted(_GAP_CONTROL_CODES)}, got {self.gap_control!r}"
            )
        for side in ("buy", "sell"):
            tp = getattr(self, f"tp_type_base_{side}")
            if tp not in _TP_TYPE_CODES:
                problems.append(
                    f"tp_type_base_{side} must be one of {sorted(_TP_TYPE_CODES)}, got {tp!r}"
                )
            mt = getattr(self, f"mult_type_base_{side}")
            if mt not in _MULT_TYPE_CODES:
                problems.append(
                    f"mult_type_base_{side} must be one of {sorted(_MULT_TYPE_CODES)}, got {mt!r}"
                )
            poc = getattr(self, f"pause_on_close_base_{side}")
            if poc < 0:
                problems.append(f"pause_on_close_base_{side} must be >= 0, got {poc}")
            # T-415: три значения и только они. Опечатка в строке молча
            # выключила бы рычаг, а замер показал бы "рычаг ничего не даёт".
            nsm = getattr(self, f"noloss_swap_mode_base_{side}")
            if nsm not in _NOLOSS_SWAP_MODES:
                problems.append(
                    f"noloss_swap_mode_base_{side} must be one of "
                    f"{sorted(_NOLOSS_SWAP_MODES)}, got {nsm!r}"
                )

        for side in ("buy", "sell"):
            if getattr(self, f"grid_step_base_pips_{side}") <= 0:
                problems.append(f"grid_step_base_pips_{side} must be > 0, "
                                 f"got {getattr(self, f'grid_step_base_pips_{side}')}")
            if getattr(self, f"take_proffit_base_pips_{side}") <= 0:
                problems.append(f"take_proffit_base_pips_{side} must be > 0, "
                                 f"got {getattr(self, f'take_proffit_base_pips_{side}')}")
            if getattr(self, f"multi_lots_factor_base_{side}") <= 0:
                problems.append(f"multi_lots_factor_base_{side} must be > 0, "
                                 f"got {getattr(self, f'multi_lots_factor_base_{side}')}")

            mult_stop = getattr(self, f"mult_stop_base_{side}")
            max_open = getattr(self, f"max_open_orders_base_{side}")
            if mult_stop < 0:
                problems.append(f"mult_stop_base_{side} must be >= 0, got {mult_stop}")
            elif mult_stop > max_open:
                # mirrors the native EA's own valid_inte(S_MultStop, S_MultStop
                # >= 0 && S_MultStop <= S_MaxOpenOrders) - a mult_stop past
                # this side's OWN max_open_orders can never actually be reached
                problems.append(
                    f"mult_stop_base_{side} ({mult_stop}) exceeds max_open_orders_base_{side} "
                    f"({max_open}) - can never actually be reached"
                )
            # NOT `max_open > NATIVE_MAX_OPEN_ORDERS` (found task #105,
            # 2026-07-19, wiring validate() into run_one_trial for the
            # first time immediately rejected our own real, working GBPJPY
            # .set - S_/B_MaxOpenOrders=38): NATIVE_MAX_OPEN_ORDERS=15 is
            # margin_check.py's own explicit label for it - "shipped
            # DEFAULT value... never supervisor-tunable" - NOT a hard
            # ceiling the real EA enforces. Real community .set files
            # commonly exceed 15. _MAX_OPEN_ORDERS_SANITY_CEILING (100)
            # matches set_converter.py's OWN already-established sanity
            # bound for this exact field - a typo-catcher ("миллиард
            # открытых ордеров"), not style police, same spirit as that
            # module's own _SANITY_BOUNDS docstring.
            if max_open < 1 or max_open > _MAX_OPEN_ORDERS_SANITY_CEILING:
                problems.append(
                    f"max_open_orders_base_{side} must be in [1, {_MAX_OPEN_ORDERS_SANITY_CEILING}], "
                    f"got {max_open}"
                )

            if getattr(self, f"max_lot_base_{side}") < 0:
                problems.append(f"max_lot_base_{side} must be >= 0 (0 = uncapped), "
                                 f"got {getattr(self, f'max_lot_base_{side}')}")
            if getattr(self, f"lots_base_{side}") <= 0:
                problems.append(f"lots_base_{side} must be > 0, got {getattr(self, f'lots_base_{side}')}")

            # T-180 п.1: the cap is a COEFFICIENT, and below one it can round
            # the whole side's ladder to 0.00 lots. Neither field is invalid on
            # its own - it is their PRODUCT that dies on the volume grid, which
            # is why no per-field bound above can catch it and why this check
            # has to exist. Refused here rather than warned about: the run that
            # follows would fill a basket with zero-volume orders a real broker
            # rejects on volume_min, hold slots of max_open_orders with them and
            # report an understated floor - a number nothing downstream can tell
            # from a real one. Reason in Russian and with BOTH numbers in it,
            # because the operator reads this line out of a worker traceback.
            # See zero_lot_sides() above for the mechanism and the measurement.
            for _s, _cap, _lots in zero_lot_sides(self):
                if _s != side:
                    continue
                problems.append(
                    f"max_lot_base_{_s}={_cap:g} x lots_base_{_s}={_lots:g} = {_cap * _lots:g} "
                    f"-> округляется в 0.00 лота: сторона {_s} не может отработать собственную "
                    f"лестницу, её колена добавлялись бы НУЛЕВЫМ объёмом (реальный MT5 отверг бы "
                    f"их по volume_min), занимая слоты max_open_orders и раздвигая сетку без "
                    f"риска - пол такого конфига занижен. Кап это КОЭФФИЦИЕНТ базового лота: "
                    f"нужен max_lot_base_{_s} >= {0.005 / _lots:.4g} при этой базе, либо "
                    f"max_lot_base_{_s}=0 (без капа). T-180"
                )

            # Ladder geometry (PLAN_CORE §3 + 2026-07-11 expansion). Negative
            # values exist in some community .set files (shrinking steps/
            # multipliers) but are excluded from the SEARCH space: a negative
            # step increment can collapse the ladder onto itself and a
            # negative multiplier correction can drive lots below base -
            # neither belongs in an unattended optimizer.
            # gap_min_pips/percent are DISTANCES - a negative one is
            # nonsensical, keep the >= 0 gate. The add/corr fields
            # (grid_*_add_pips, multi_lots_level*_corr, mult4_add) are NOT
            # distances: the vendor v1.54 param table states each "может быть
            # =0, >0 и даже <0" - a negative step/mult CORRECTION is a valid
            # real .set (it slows the ladder's growth). validate() rejecting
            # them (2026-07-19: failed real AUDCHF/AUDJPY/... community sets
            # with MultCorrLevel3=-0.05) was the same too-strict class as the
            # max_open_orders bug from the field audit. The OPTIMIZER's own
            # "don't sample negative corrections" constraint lives in
            # search_space.py / AUTHOR_RANGES, not here - validate() checks
            # EA-correctness, not optimizer desirability.
            for name in ("gap_min_pips_base", "gap_min_percent_base"):
                v = getattr(self, f"{name}_{side}")
                if v < 0:
                    problems.append(f"{name}_{side} must be >= 0, got {v}")

            # GapMinPips/GapMinPercent are MUTUALLY EXCLUSIVE in the real EA
            # (defines.mqh :670-675) - not just each independently >= 0: you
            # cannot have both nonzero at once (the doc's own text confirms
            # this is "the same control, in pips vs in percent", one or the
            # other). GapLotKoef/GapLastOrderKoef (2026-07-16 task #67) had
            # NO check at all before this pass.
            gap_pips = getattr(self, f"gap_min_pips_base_{side}")
            gap_pct = getattr(self, f"gap_min_percent_base_{side}")
            if gap_pips != 0 and gap_pct != 0:
                problems.append(
                    f"gap_min_pips_base_{side} ({gap_pips}) and gap_min_percent_base_{side} "
                    f"({gap_pct}) can't both be nonzero - the real EA treats them as mutually "
                    f"exclusive (pips vs percent form of the same gap-detection threshold)"
                )
            gap_lot_koef = getattr(self, f"gap_lot_koef_base_{side}")
            if gap_lot_koef > 1:
                problems.append(f"gap_lot_koef_base_{side} must be <= 1, got {gap_lot_koef}")
            if getattr(self, f"gap_last_order_koef_base_{side}") < 0:
                problems.append(
                    f"gap_last_order_koef_base_{side} must be >= 0, got "
                    f"{getattr(self, f'gap_last_order_koef_base_{side}')}"
                )

            for name in ("multi_lots_level3_base", "mult4_base"):
                v = getattr(self, f"{name}_{side}")
                if v < 0:
                    problems.append(f"{name}_{side} must be >= 0 (0 = tier disabled), got {v}")
                elif v > max_open:
                    problems.append(
                        f"{name}_{side} ({v}) exceeds max_open_orders_base_{side} ({max_open}) - "
                        f"can never actually be reached"
                    )

            # Everything below this point is transcribed DIRECTLY from the
            # real EA's own OnInit validation (logic/defines.mqh - a
            # UTF-16LE file, invisible to a plain-encoding grep/read, which
            # is why this went unnoticed for so long; decoded and read in
            # full 2026-07-16 after task #61's MultStart live-probe finding
            # prompted checking the actual source instead of guessing).
            # Quoting the exact S_ (sell-side) clauses - B_ mirrors them
            # 1:1:
            #   valid_inte(S_MultStart, S_MultStart>1 && S_MultStart<=S_MaxOpenOrders)
            #   valid_inte(S_MultLevel2, S_MultLevel2==0 ||
            #       (S_MultStart>0 && S_MultLevel2>S_MultStart && S_MultLevel2<=S_MaxOpenOrders))
            #   valid_inte(S_MultLevel3, S_MultLevel3==0 ||
            #       (S_MultLevel2>0 && S_MultLevel3>S_MultLevel2 && S_MultLevel3<=S_MaxOpenOrders))
            #   valid_inte(S_Mult3, S_Mult3==0 ||
            #       (S_MultLevel3>0 && S_Mult3>S_MultLevel3 && S_Mult3<=S_MaxOpenOrders))
            #   valid_inte(S_MultStop, S_MultStop>=0 && S_MultStop<=S_MaxOpenOrders)  <- NO
            #       ordering tie to the tiers above - confirms the earlier guess (before
            #       finding this source) that MultStop isn't relationally constrained was
            #       right, and this dataclass's own default (mult_stop_base=6 <
            #       multi_lots_level2_start_base=11) is genuinely valid, not a latent bug.
            #
            #   valid_inte(S_GridLevel, S_GridLevel==0 ||
            #       (S_GridLevel>1 && S_GridLevel<=S_MaxOpenOrders))  <- NOTE >1, not >0
            #   valid_inte(S_GridStep_Level2, S_GridStep_Level2==0 ||
            #       (S_GridLevel>0 && S_GridStep_Level2>S_GridLevel && S_GridStep_Level2<=S_MaxOpenOrders))
            #   valid_inte(S_Grid3, S_Grid3==0 ||
            #       (S_GridStep_Level2>0 && S_Grid3>S_GridStep_Level2 && S_Grid3<=S_MaxOpenOrders))
            #   valid_inte(S_GridStop, S_GridStop>=0 && S_GridStop<=S_MaxOpenOrders)  <- also
            #       no ordering tie, same as MultStop.
            #
            # Each non-first tier's validity requires the PRECEDING tier to
            # be ACTIVE (>0), not just numerically smaller - a tier cannot
            # be "skipped" (e.g. MultLevel3>0 with MultLevel2==0 is invalid
            # even if MultLevel3 > mult_start_base) - so this checks pairs
            # directly against the immediately preceding field, not a
            # running "highest active so far".
            mult_start = getattr(self, f"mult_start_base_{side}")
            if mult_start <= 1:
                problems.append(f"mult_start_base_{side} must be > 1, got {mult_start} "
                                 f"(the real EA rejects 0 or 1 outright at OnInit)")
            elif mult_start > max_open:
                problems.append(
                    f"mult_start_base_{side} ({mult_start}) exceeds max_open_orders_base_{side} "
                    f"({max_open}) - can never actually be reached"
                )

            prev_name, prev_v = "mult_start_base", mult_start
            for field_name, ea_name in (("multi_lots_level2_start_base", "MultLevel2"),
                                         ("multi_lots_level3_base", "MultLevel3"),
                                         ("mult4_base", "Mult3")):
                v = getattr(self, f"{field_name}_{side}")
                if v != 0 and not (prev_v > 0 and v > prev_v and v <= max_open):
                    problems.append(
                        f"{field_name}_{side} ({v}) must be 0, or > {prev_name}_{side} ({prev_v}) "
                        f"with {prev_name}_{side} itself active (>0) and <= max_open_orders_base_{side} "
                        f"({max_open}) - {ea_name} per the real EA's OnInit validation"
                    )
                prev_name, prev_v = field_name, v

            grid_stop = getattr(self, f"grid_stop_base_{side}")
            if grid_stop < 0 or grid_stop > max_open:
                problems.append(
                    f"grid_stop_base_{side} must be in [0, {max_open}], got {grid_stop}"
                )

            grid_level = getattr(self, f"grid_level_base_{side}")
            if grid_level != 0 and not (grid_level > 1 and grid_level <= max_open):
                problems.append(
                    f"grid_level_base_{side} ({grid_level}) must be 0, or > 1 and "
                    f"<= max_open_orders_base_{side} ({max_open}) - GridLevel per the real EA's "
                    f"OnInit validation"
                )

            prev_name, prev_v = "grid_level_base", grid_level
            for field_name, ea_name in (("grid_level2_start_base", "GridStep_Level2"),
                                         ("grid_level3_base", "Grid3")):
                v = getattr(self, f"{field_name}_{side}")
                if v != 0 and not (prev_v > 0 and v > prev_v and v <= max_open):
                    problems.append(
                        f"{field_name}_{side} ({v}) must be 0, or > {prev_name}_{side} ({prev_v}) "
                        f"with {prev_name}_{side} itself active (>0) and <= max_open_orders_base_{side} "
                        f"({max_open}) - {ea_name} per the real EA's OnInit validation"
                    )
                prev_name, prev_v = field_name, v

            # TakeProffit chain (2026-07-16, task #66) - per defines.mqh
            # (:551-568). NOT a sequential "each tier > the previous active
            # tier" chain like Mult/Grid above: both take_proffit_level2_base
            # (MQL name S_TakeProffit_Level1_5 - a "naming trap", see the
            # PER_SIDE_STATIC_FIELDS comment near this dataclass's top) AND
            # take_proffit_level3_base (MQL S_TakeProffit_Level2) are each
            # compared directly against take_proffit_level1_base - level3
            # is NOT compared against level2 at all in the real source:
            #   valid_inte(S_TakeProffit_Level1, S_TakeProffit_Level1==0 ||
            #       (S_TakeProffit_Level1>1 && S_TakeProffit_Level1<=S_MaxOpenOrders))
            #   valid_inte(S_TakeProffit_Level1_5, S_TakeProffit_Level1_5==0 ||
            #       (S_TakeProffit_Level1_5>S_TakeProffit_Level1 && S_TakeProffit_Level1_5<=S_MaxOpenOrders))
            #   valid_inte(S_TakeProffit_Level2, S_TakeProffit_Level2==0 ||
            #       (S_TakeProffit_Level2>S_TakeProffit_Level1 && S_TakeProffit_Level2<=S_MaxOpenOrders))
            #   valid_inte(S_TakeProffit_Level2FixPips, S_TakeProffit_Level2==0 ||
            #       S_TakeProffit_Level2FixPips>=TakeProffitControlNoLossFixPips)
            # *_Level1Corr/*_Level1_5Corr are valid_tint only (any int, incl.
            # negative - the doc's own comment says the correction "may be
            # >0 or <0"), so no check is added for those.
            tp_level1 = getattr(self, f"take_proffit_level1_base_{side}")
            if tp_level1 != 0 and not (tp_level1 > 1 and tp_level1 <= max_open):
                problems.append(
                    f"take_proffit_level1_base_{side} ({tp_level1}) must be 0, or > 1 and "
                    f"<= max_open_orders_base_{side} ({max_open}) - TakeProffit_Level1 per the "
                    f"real EA's OnInit validation"
                )

            tp_level2 = getattr(self, f"take_proffit_level2_base_{side}")
            if tp_level2 != 0 and not (tp_level2 > tp_level1 and tp_level2 <= max_open):
                problems.append(
                    f"take_proffit_level2_base_{side} ({tp_level2}) must be 0, or > "
                    f"take_proffit_level1_base_{side} ({tp_level1}) and <= max_open_orders_base_{side} "
                    f"({max_open}) - TakeProffit_Level1_5 per the real EA's OnInit validation"
                )

            tp_level3 = getattr(self, f"take_proffit_level3_base_{side}")
            if tp_level3 != 0 and not (tp_level3 > tp_level1 and tp_level3 <= max_open):
                # compared against Level1, NOT Level2 - not a typo, matches
                # the real source exactly (see comment block above)
                problems.append(
                    f"take_proffit_level3_base_{side} ({tp_level3}) must be 0, or > "
                    f"take_proffit_level1_base_{side} ({tp_level1}) and <= max_open_orders_base_{side} "
                    f"({max_open}) - TakeProffit_Level2 per the real EA's OnInit validation"
                )

            tp_level3_fix = getattr(self, f"take_proffit_level3_fix_pips_base_{side}")
            if tp_level3 != 0 and tp_level3_fix < self.take_profit_control_noloss_fixpips:
                problems.append(
                    f"take_proffit_level3_fix_pips_base_{side} ({tp_level3_fix}) must be >= "
                    f"take_profit_control_noloss_fixpips ({self.take_profit_control_noloss_fixpips}) "
                    f"when take_proffit_level3_base_{side} is active - TakeProffit_Level2FixPips "
                    f"per the real EA's OnInit validation"
                )

        if self.adx_release_threshold >= self.adx_trend_threshold:
            problems.append(
                f"adx_release_threshold ({self.adx_release_threshold}) must be < adx_trend_threshold "
                f"({self.adx_trend_threshold}) or the trending regime could never release (no hysteresis band)"
            )

        if self.use_probe:
            if self.probe_level_threshold < 1:
                problems.append(f"probe_level_threshold must be >= 1, got {self.probe_level_threshold}")
            if not (0.0 < self.probe_cut_multiplier <= 1.0):
                problems.append(
                    f"probe_cut_multiplier must be in (0, 1] (a cut should REDUCE exposure), "
                    f"got {self.probe_cut_multiplier}"
                )

        # New GLOBAL fields (2026-07-11): mirrors defines.mqh's valid_inte()
        # chain for these (:654-664,:694-697).
        if self.candles_for_open_first_order < 0:
            problems.append(f"candles_for_open_first_order must be >= 0, got {self.candles_for_open_first_order}")
        if self.candles_for_open_first_order_min_pips < 0:
            problems.append("candles_for_open_first_order_min_pips must be >= 0")
        if self.candles_for_open_first_order_max_pips < 0:
            problems.append("candles_for_open_first_order_max_pips must be >= 0")
        if (self.candles_for_open_first_order_max_pips and self.candles_for_open_first_order_min_pips
                and self.candles_for_open_first_order_max_pips <= self.candles_for_open_first_order_min_pips):
            problems.append(
                "candles_for_open_first_order_max_pips must be > candles_for_open_first_order_min_pips "
                "when both are nonzero"
            )
        if self.vol_candle_max_size < 0:
            problems.append(f"vol_candle_max_size must be >= 0, got {self.vol_candle_max_size}")
        if not (self.vol_stop_trade_timing == 0 or self.vol_stop_trade_timing >= 30):
            problems.append(
                f"vol_stop_trade_timing must be 0 (disabled) or >= 30, got {self.vol_stop_trade_timing}"
            )
        if self.gap_max_stop_orders < 0:
            problems.append(f"gap_max_stop_orders must be >= 0 (0 = no cap), got {self.gap_max_stop_orders}")
        if self.gap_min_distance_from_market < 0:
            problems.append(
                f"gap_min_distance_from_market must be >= 0, got {self.gap_min_distance_from_market}"
            )
        if self.min_time_step < 0:
            problems.append(f"min_time_step must be >= 0 (0 = disabled), got {self.min_time_step}")
        if not (0 <= self.trade_start_day <= 6):
            problems.append(f"trade_start_day must be in [0, 6] (0=Sunday), got {self.trade_start_day}")
        if not (0 <= self.trade_end_day <= 6):
            problems.append(f"trade_end_day must be in [0, 6] (0=Sunday), got {self.trade_end_day}")
        for h_field in ("trade_start_hour", "trade_end_hour"):
            if not (0 <= getattr(self, h_field) <= 23):
                problems.append(f"{h_field} must be in [0, 23], got {getattr(self, h_field)}")
        for m_field in ("trade_start_minute", "trade_end_minute"):
            if not (0 <= getattr(self, m_field) <= 59):
                problems.append(f"{m_field} must be in [0, 59], got {getattr(self, m_field)}")
        if (0 <= self.trade_start_day <= 6 and 0 <= self.trade_end_day <= 6
                and self.trade_start_day > self.trade_end_day):
            # is_within_weekly_trade_window() (engine/gating.py) assumes a
            # non-wrapping start_day <= end_day window - anything else
            # would make first orders NEVER open, silently.
            problems.append(
                f"trade_start_day ({self.trade_start_day}) must be <= trade_end_day "
                f"({self.trade_end_day}) - is_within_weekly_trade_window() doesn't wrap "
                f"across the week boundary, so a reversed window would block every first order"
            )
        # Same-day refinement (defines.mqh :704-729): when start/end fall on
        # the SAME day, the day check above passes trivially but the
        # HOUR:MINUTE pair must still form a real (non-empty, non-reversed)
        # window - the real EA requires start_hour<=end_hour, and if hours
        # are also equal, start_minute STRICTLY < end_minute (a zero-width
        # window is invalid, not just a reversed one).
        if self.trade_start_day == self.trade_end_day:
            if self.trade_start_hour > self.trade_end_hour:
                problems.append(
                    f"trade_start_hour ({self.trade_start_hour}) must be <= trade_end_hour "
                    f"({self.trade_end_hour}) when trade_start_day == trade_end_day"
                )
            elif (self.trade_start_hour == self.trade_end_hour
                    and self.trade_start_minute >= self.trade_end_minute):
                problems.append(
                    f"trade_start_minute ({self.trade_start_minute}) must be < trade_end_minute "
                    f"({self.trade_end_minute}) when trade_start_day == trade_end_day and the hours "
                    f"are equal too - a zero-width same-day window never opens"
                )
        for h_field, m_field in (("close_all_orders_daily_hour", "close_all_orders_daily_minute"),):
            if not (0 <= getattr(self, h_field) <= 23):
                problems.append(f"{h_field} must be in [0, 23], got {getattr(self, h_field)}")
        # CloseAllOrders_EveryDay_Minute's real upper bound is 57, not 59
        # (defines.mqh :773-775 - it's a DURATION-in-minutes field per the
        # vendor doc, not a clock minute; the cap looks arbitrary but is
        # what the real EA's OnInit actually enforces).
        if not (0 <= self.close_all_orders_daily_minute <= 57):
            problems.append(
                f"close_all_orders_daily_minute must be in [0, 57], got "
                f"{self.close_all_orders_daily_minute}"
            )
        for family in ("intraday_first_order", "intraday_stop_trade"):
            for n in range(1, 11):  # all 10 EA slots (2026-07-12: was 2)
                prefix = f"{family}_window{n}"
                for suffix, lo, hi in (("start_hour", 0, 23), ("end_hour", 0, 23),
                                        ("start_minute", 0, 59), ("end_minute", 0, 59)):
                    v = getattr(self, f"{prefix}_{suffix}")
                    if not (lo <= v <= hi):
                        problems.append(f"{prefix}_{suffix} must be in [{lo}, {hi}], got {v}")
                # check_intrade/check_intraday_stop_trade (defines.mqh
                # :393-427, task #68): EndHour must be >= StartHour, and
                # if hours are equal, EndMinute must be >= StartMinute
                # (NON-strict here - unlike the weekly trade window's
                # strict <, an all-zero 0/0/0/0 slot must stay valid since
                # that's how a disabled/unused window slot is represented).
                sh, eh = getattr(self, f"{prefix}_start_hour"), getattr(self, f"{prefix}_end_hour")
                sm, em = getattr(self, f"{prefix}_start_minute"), getattr(self, f"{prefix}_end_minute")
                if eh < sh:
                    problems.append(
                        f"{prefix}_end_hour ({eh}) must be >= {prefix}_start_hour ({sh})"
                    )
                elif eh == sh and em < sm:
                    problems.append(
                        f"{prefix}_end_minute ({em}) must be >= {prefix}_start_minute ({sm}) "
                        f"when {prefix}_start_hour == {prefix}_end_hour"
                    )

        # AccountGuards (2026-07-11, tightened 2026-07-16 task #67 against the
        # real defines.mqh :437-471, not just "can't be negative" - percent
        # fields the EA declares as a PERCENT (not just any float) are capped
        # at 100 there, and the _Off pair's real rule is "==0, or in [0, ON]"
        # - which REQUIRES Off==0 whenever ON==0 too, not just "skip the
        # check when either side is falsy" (the previous `and` short-circuit
        # let e.g. percent=0/percent_off=5 through, which the live EA
        # rejects outright: 5 is not <= 0).
        for name in ("guard_no1order_by_drawdown_percent", "guard_stop_trade_by_drawdown_percent",
                     "guard_close_all_by_profit_percent", "guard_close_all_by_drawdown_percent",
                     "guard_bite_by_drawdown_percent"):
            v = getattr(self, name)
            if not (0 <= v <= 100):
                problems.append(f"{name} must be in [0, 100] (a percent), got {v}")
        for name in ("guard_stop_trade_by_drawdown_money", "guard_close_all_by_profit_money",
                     "guard_close_all_by_drawdown_money"):
            if getattr(self, name) < 0:
                problems.append(f"{name} must be >= 0, got {getattr(self, name)}")

        for on_name, off_name in (("guard_stop_trade_by_drawdown_percent", "guard_stop_trade_by_drawdown_percent_off"),
                                   ("guard_stop_trade_by_drawdown_money", "guard_stop_trade_by_drawdown_money_off")):
            on_v, off_v = getattr(self, on_name), getattr(self, off_name)
            if not (off_v == 0 or (off_v >= 0 and off_v <= on_v)):
                problems.append(
                    f"{off_name} ({off_v}) must be 0, or in [0, {on_name} ({on_v})] - a release "
                    f"threshold above the trip threshold (including a nonzero Off with the trip "
                    f"itself disabled at 0) means the guard could never actually release"
                )

        # BiteOrder_ByDrawdownPercent additionally requires, when active, to
        # be strictly BELOW guard_close_all_by_drawdown_percent (a "bite"
        # trims exposure on the way to the harder CloseAll stop - biting at
        # or past the CloseAll level is nonsensical, CloseAll would already
        # have fired) - unless CloseAll itself is disabled (==0).
        bite = self.guard_bite_by_drawdown_percent
        close_all_dd = self.guard_close_all_by_drawdown_percent
        if not (bite == 0 or close_all_dd == 0 or bite < close_all_dd):
            problems.append(
                f"guard_bite_by_drawdown_percent ({bite}) must be 0, or < "
                f"guard_close_all_by_drawdown_percent ({close_all_dd}) when that guard is active "
                f"- biting at/past the CloseAll level is unreachable, CloseAll fires first"
            )

        # BiteOrder_IntervalSec: ==0 (disabled) or >=30 - not just >=0.
        if not (self.guard_bite_interval_sec == 0 or self.guard_bite_interval_sec >= 30):
            problems.append(
                f"guard_bite_interval_sec must be 0 (disabled) or >= 30, got {self.guard_bite_interval_sec}"
            )

        # T-693 S3: the account-stress lot-slope switch (nevod-only). A HALF-SET
        # config is a silent no-op (the T-514 lesson): a factor off 1.0 without a
        # percent never fires; a percent without the factor changes nothing.
        s3_pct = self.account_dd_lot_stress_percent
        s3_f = self.account_dd_lot_stress_factor
        if not (0.0 <= s3_pct <= 100.0):
            problems.append(
                f"account_dd_lot_stress_percent must be 0..100, got {s3_pct}")
        if s3_f < 0:
            problems.append(
                f"account_dd_lot_stress_factor must be >= 0, got {s3_f}")
        if (s3_pct > 0) != (s3_f != 1.0):
            problems.append(
                f"account_dd_lot_stress_percent ({s3_pct}) and "
                f"account_dd_lot_stress_factor ({s3_f}) must be set together "
                f"(percent > 0 with factor != 1.0) - a half-set is a silent no-op")
        # the take-side sibling (T-693 note_1130s3take): the same half-set rule.
        t3_pct = self.account_dd_take_stress_percent
        t3_f = self.account_dd_take_stress_factor
        if not (0.0 <= t3_pct <= 100.0):
            problems.append(
                f"account_dd_take_stress_percent must be 0..100, got {t3_pct}")
        if t3_f < 0:
            problems.append(
                f"account_dd_take_stress_factor must be >= 0, got {t3_f}")
        if (t3_pct > 0) != (t3_f != 1.0):
            problems.append(
                f"account_dd_take_stress_percent ({t3_pct}) and "
                f"account_dd_take_stress_factor ({t3_f}) must be set together "
                f"(percent > 0 with factor != 1.0) - a half-set is a silent no-op")

        # T-514: selective risk-off (nevod-only). A HALF-SET config is a silent
        # no-op - a gate with no threshold, or a threshold with no gate, never
        # fires - and a silent no-op comes back from a campaign as "the lever
        # does nothing", indistinguishable from a lever that was measured and
        # lost. So each half alone is refused here, loudly, the way
        # run_one_trial's own validate() call refuses every other bad config.
        rk_book = {s: getattr(self, f"riskoff_book_lots_base_{s}") for s in ("buy", "sell")}
        for side in ("buy", "sell"):
            book = rk_book[side]
            keep = getattr(self, f"riskoff_keep_lots_base_{side}")
            if book < 0:
                problems.append(
                    f"riskoff_book_lots_base_{side} must be >= 0 (0 = this side off), got {book}")
            if keep < 0:
                problems.append(
                    f"riskoff_keep_lots_base_{side} must be >= 0 (0 = flatten the side), got {keep}")
            if keep > 0 and not book > 0:
                problems.append(
                    f"riskoff_keep_lots_base_{side} ({keep}) is set while riskoff_book_lots_base_{side} "
                    f"is {book}: the side is off, so the drain target would never be used")
            if book > 0 and keep >= book:
                problems.append(
                    f"riskoff_keep_lots_base_{side} ({keep}) must be below riskoff_book_lots_base_{side} "
                    f"({book}): a drain target at or above the trigger would leave the side armed "
                    f"after the reaction")
            # CHURN FLOOR (independent review of T-514): a book of a couple of first
            # lots is heavy at the second knee of EVERY basket - one first lot, at
            # birth - so the flatten would close the side and the grid reopen it
            # every few ticks for the whole window, and the drain would re-fire at
            # every deeper knee that lifts the volume over the book. The first lot is
            # lots_base_<side>, which the config sees; with balance-scaled lots
            # (currency_for_min_lot_base_<side> > 0) it is only known at run time
            # (the engine's _base_lot), so the check cannot judge that side and the
            # arm builder has to assert it.
            if book > 0 and getattr(self, f"currency_for_min_lot_base_{side}") <= 0:
                from .engine.riskoff import MIN_BOOK_IN_FIRST_LOTS
                first_lot = getattr(self, f"lots_base_{side}")
                floor = MIN_BOOK_IN_FIRST_LOTS * first_lot
                if first_lot > 0 and book < floor - 1e-9:
                    problems.append(
                        f"riskoff_book_lots_base_{side} ({book:g}) must be at least "
                        f"{MIN_BOOK_IN_FIRST_LOTS} x lots_base_{side} ({first_lot:g}) = {floor:g}: a book "
                        f"of a couple of first lots is reached by the second knee of every basket, so the "
                        f"flatten would close the side and the grid reopen it every few ticks for the "
                        f"whole window (the drain would re-fire at every deeper knee that lifts the "
                        f"volume over the book)")
        rk_has_windows = bool(self.riskoff_windows)
        rk_any_book = any(v > 0 for v in rk_book.values())
        if rk_has_windows:
            from .engine.riskoff import window_problems
            problems.extend(window_problems(self.riskoff_windows))
        if rk_has_windows and not rk_any_book:
            problems.append(
                "riskoff_windows is set but neither riskoff_book_lots_base_buy nor _sell is > 0: the "
                "gate has no side to act on, so the run would trade exactly like its control while "
                "its config claims a risk-off lever")
        if rk_any_book and not rk_has_windows:
            problems.append(
                "riskoff_book_lots_base_* is set but riskoff_windows is empty: no gate window ever "
                "opens, so the run would trade exactly like its control while its config claims a "
                "risk-off lever")

        return problems

    @classmethod
    def load_best(cls, symbol: str, timeframe: str = "H1") -> "SupervisorConfig":
        """Loads the per-symbol config learned by optimize_supervisor_config.py
        (setka_best_config_<symbol>.json). RAISES FileNotFoundError when no
        learned config exists — until 2026-07-10 this silently fell back to
        the hardcoded defaults, which meant a typo'd symbol (XAUUSD.m vs
        XAUUSD) or a never-campaigned symbol quietly traded parameters nobody
        chose. The ADX/vol_ratio machinery is reasonably symbol-agnostic by
        construction, but the base pip/lot values are not and need the
        per-symbol search to mean anything; running on raw defaults must be
        an explicit operator decision (supervisor.py --no-learned-config).

        Only fields actually present in the saved JSON's "params" are
        overwritten - a file saved before the 2026-07-11 buy/sell/global
        expansion simply leaves the new fields at their (EA-matching)
        defaults, no error, no silent misread. A saved config from BEFORE
        the expansion used the old symmetric field names (grid_step_base_pips,
        not _buy/_sell) - those old keys are no longer read by TUNABLE_FIELDS
        and are silently ignored; a pre-expansion best-config file effectively
        reverts to symmetric EA defaults on next load_best() unless it is
        re-saved under the new schema. Documented, not auto-migrated."""
        from .write_command import common_files_dir  # local import: load_best is the only thing here that needs it

        cfg = cls(symbol=symbol, timeframe=timeframe)
        path = os.path.join(common_files_dir(), f"setka_best_config_{symbol}.json")

        if not os.path.exists(path):
            raise FileNotFoundError(
                f"no learned config for {symbol!r} ({path}); run an optimization "
                f"campaign first, check the symbol spelling matches the campaign's "
                f"(broker suffix?), or pass --no-learned-config to trade the "
                f"hardcoded defaults deliberately"
            )

        with open(path) as f:
            data = json.load(f)

        cfg.use_probe = data.get("use_probe", False)

        for field in TUNABLE_FIELDS:
            if field in data.get("params", {}):
                setattr(cfg, field, data["params"][field])

        return cfg
