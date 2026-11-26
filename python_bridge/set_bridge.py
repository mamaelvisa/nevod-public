# -*- coding: utf-8 -*-
"""Bridge a real .set (via set_converter) into a SupervisorConfig cfg_dict, so a
hand-tuned set can run through the SAME machinery as an optimizer config -
loadtest/supervisor_worker.run_one_trial and, through it, the cross-machine
dispatch.run_jobs. This is what lets a study of real sets be a first-class
dispatched job (auto-placed across local+FARMNODE, self-sized to free RAM) instead
of a hand-launched, hand-placed ad-hoc pool.

The mapping is the INVERSE of config.py's forward path
(SupervisorConfig -> EngineSettings): PER_SIDE_STATIC_FIELDS,
SupervisorConfig.account_guards(), and global_static_overrides() are all
inverted programmatically here, so a new field added to either side of that
forward path is a one-line follow-up, not a silent divergence. The cfg is built
for the STATIC path (run_one_trial static_mode=True -> static_engine_settings):
no ATR/vol rescaling and no ADX/schedule layer, i.e. the config's own geometry
reaches the engine byte-for-byte, matching a raw run_interleaved on the
converter's EngineSettings. use_adx_gate is forced False (static_mode requires
it). Verified by scripts/parity_set_bridge.py.
"""
from __future__ import annotations

import dataclasses


# SupervisorConfig per-side base-field root -> EngineSettings attr, for the 5
# fields that are DYNAMIC (vol-scaled) in the adaptive path but come straight
# from *_base_{side} in static mode (config.py static_engine_settings()).
_DYNAMIC_BASE = {
    "grid_step_base_pips": "grid_step",
    "take_proffit_base_pips": "take_proffit",
    "multi_lots_factor_base": "multi_lots_factor",
    "mult_stop_base": "mult_stop",
    "max_lot_base": "max_lot",
}

# global (both-sides-shared) SupervisorConfig field -> EngineSettings attr,
# inverse of config.global_static_overrides() (the ones a .set actually carries;
# note gap_max_stop_orders <-> EngineSettings.gap_max_order_stop name swap).
_GLOBAL = {
    "max_spread": "max_spread",
    "max_spread_stop_trading_timing": "max_spread_stop_trading_timing",
    "candles_for_open_first_order": "candles_for_open_first_order",
    "candles_for_open_first_order_open_close": "candles_for_open_first_order_open_close",
    "candles_for_open_first_order_min_pips": "candles_for_open_first_order_min_pips",
    "candles_for_open_first_order_max_pips": "candles_for_open_first_order_max_pips",
    "revers_signal_to_open_first_order": "revers_signal_to_open_first_order",
    "gap_control": "gap_control",
    "gap_max_stop_orders": "gap_max_order_stop",
    # volatility filter #1 (VolCandleMaxSize/VolStopTradeTimining/VolCandleTF).
    # MUST carry these: without them a bridged cfg falls back to SupervisorConfig
    # defaults (max_size=15) and silently ENABLES the filter on a set that has it
    # off (=0) - invisible on a calm EURUSD window, but on gold a 15-pip threshold
    # trips on nearly every M1 bar. VolBlockBothDirection=true is already modelled
    # by the shared vol_until gate (blocks both sides); VolFromLevel=1 is a no-op.
    "vol_candle_max_size": "vol_candle_max_size",
    "vol_stop_trade_timing": "vol_stop_trade_timing",
    "vol_candle_tf_minutes": "vol_candle_timeframe_minutes",
    # take-profit no-loss control + gap ladder shape + weekly trade window +
    # daily close + intraday windows (all global in the EA). Several are renamed
    # cfg-field -> EngineSettings-attr (gap_min_distance_from_market ->
    # gap_min_pips_from_market). The _assert_bridge_complete() guard below is the
    # real backstop: it fails loud on ANY field a set carries that this map
    # misses, so the map can never again silently default one.
    "take_profit_control_noloss_fixpips": "take_profit_control_noloss_fixpips",
    "gap_min_distance_from_market": "gap_min_pips_from_market",
    "min_time_step": "min_time_step",
    "trade_start_day": "trade_start_day",
    "trade_start_hour": "trade_start_hour",
    "trade_start_minute": "trade_start_minute",
    "trade_end_day": "trade_end_day",
    "trade_end_hour": "trade_end_hour",
    "trade_end_minute": "trade_end_minute",
    "close_all_orders_daily_hour": "close_all_orders_daily_hour",
    "close_all_orders_daily_minute": "close_all_orders_daily_minute",
}


def config_dict_from_conversion(conv, symbol: str) -> dict:
    """conv = set_converter.convert_file(path, strict=False). Returns a cfg_dict
    ready for SupervisorConfig(**cfg)/run_one_trial(static_mode=True)."""
    from .config import PER_SIDE_STATIC_FIELDS

    cfg: dict = {"symbol": symbol, "use_adx_gate": False}

    for side, s in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        for root, eng in _DYNAMIC_BASE.items():
            cfg[f"{root}_{side}"] = getattr(s, eng)
        for root, eng in PER_SIDE_STATIC_FIELDS.items():
            cfg[f"{root}_{side}"] = getattr(s, eng)

    cfg["trade_buy"] = conv.trade_buy
    cfg["trade_sell"] = conv.trade_sell

    # globals live identically on both sides in the converter output; read buy
    gl = conv.long_settings
    for cfg_field, eng in _GLOBAL.items():
        if hasattr(gl, eng):
            cfg[cfg_field] = getattr(gl, eng)

    # account guards: inverse of SupervisorConfig.account_guards() - every
    # AccountGuards field maps to cfg.guard_<field>
    for f in dataclasses.fields(conv.guards):
        cfg[f"guard_{f.name}"] = getattr(conv.guards, f.name)

    _assert_bridge_complete(conv, cfg)
    return cfg


# EngineSettings fields that are NOT sourced from the SupervisorConfig field
# maps (run-context set by the caller, not by the .set) - excluded from the
# completeness check.
_NON_SET_FIELDS = {"final_stop_trading"}


def _assert_bridge_complete(conv, cfg: dict) -> None:
    """FAIL-LOUD completeness guard. Rebuild each side's EngineSettings from the
    bridged cfg via the real forward path (static_engine_settings) and diff it
    field-by-field against the converter's own EngineSettings. Any mismatch means
    the bridge SILENTLY DEFAULTED a field the .set actually declares (the class of
    bug the vol-filter/trade-window omissions were) - raise with the exact list
    instead of running a wrong config. This makes silent hardcoding impossible."""
    import numpy as np
    from .config import SupervisorConfig

    sc = SupervisorConfig(**cfg)
    final = np.datetime64("2000-01-01")
    problems = []
    for side, direct in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        bridged = sc.static_engine_settings(side, final)
        for f in dataclasses.fields(direct):
            if f.name in _NON_SET_FIELDS:
                continue
            dv, bv = getattr(direct, f.name), getattr(bridged, f.name)
            if dv != bv:
                problems.append(f"{side}.{f.name}: set={dv!r} bridged={bv!r}")
    if problems:
        raise ValueError(
            "set_bridge is INCOMPLETE - these .set fields do not survive the "
            "bridge (add them to a field map in set_bridge.py):\n  "
            + "\n  ".join(problems))


def config_dict_from_set(set_path: str, symbol: str, strict: bool = False) -> dict:
    """Convenience: convert a .set file and bridge it in one call."""
    from .set_converter import convert_file
    return config_dict_from_conversion(convert_file(set_path, strict=strict), symbol)
