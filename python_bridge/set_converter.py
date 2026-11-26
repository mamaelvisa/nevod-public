# -*- coding: utf-8 -*-
"""Setka .set file -> clone config converter (task #9, 2026-07-09).

Parses the EA's preset files (MT4/MT5, cp1251 or utf-16) into a pair of
per-side EngineSettings + AccountGuards for run_interleaved(). Faithful to
defines.mqh's defines_get_settings():
- bs_reflect: the BUY side takes B_* only when ReflectSellSettingsToBuy is
  FALSE; SELL always takes S_* (defines.mqh:839).
- pips inputs stay RAW (the engine multiplies by bit_multiplier at use).
- naming trap: the EA's TakeProffit_Level1_5 is the python engine's
  take_proffit_level2 tier and TakeProffit_Level2 is level3 (see
  ENGINE_PARITY §1); S_/B_MultСorrLevel3 contains a CYRILLIC С.
- datetimes (FinalGridDate, TradePause/NewPositionPause) are epoch seconds,
  0 = MIN_DATE = disabled.

VERSIONS (user guidance 2026-07-09): newer bots renamed inputs
(CurrencyForMinLot -> CurrencyFor001Lot, NotUsedBalance -> NotUsedCurrency)
and added the v1.54 MM block (UseBalanceForMM, UsedCurrencyPercent) - all
mapped here. Anything else unknown is COLLECTED, and convert(strict=True)
refuses when an unknown key carries a non-trivial value - newer/forked bots
(RSI-CCI, R321) have entry filters this clone does not implement at all,
so silently dropping their inputs would produce confidently wrong runs.
The version fingerprint is read from the section-header pseudo-keys
(e.g. main_settings_1_43_1010_11_29_22_04_2017 -> "1.43 build 1010")."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from .engine.settings import EngineSettings
from .engine.tick_core import AccountGuards

_SECTION_KEY = re.compile(r"_(\d+)_(\d+)_(\d+)_\d+_\d+_\d+_\d+_\d+$")

# Заголовки групп входов ДРУГИХ версий бота (комьюнити-сеты 2026-07-09):
# 1.44 пишет `main_settings_1_44=`, ревизии - `..._1_43_R314=`, шаблоны -
# `..._MAJOR_VER_MINOR_VER=`. Матчим по известным именам групп, НЕ по
# голому `_\d+_\d+$` - иначе съедятся содержательные ключи вида
# B_TakeProffit_Level1_5.
_SECTION_HEADER = re.compile(
    r"^(?:main_settings|set_info|buy_lot_settings|buy_step_settings|buy_tp_settings|"
    r"sell_lot_settings|sell_step_settings|sell_tp_settings|gap_settings|filters_part|"
    r"other_settings|money_management|levels_settings|sheduler_settings|sheduler_\w+_settings|"
    r"trade_control_by_drawdown|vol_filter\d*_settings|without_indicator_settings)"
    r"(?:_MAJOR_VER_MINOR_VER|_\d+_\d+(?:_R\d+)?)?$"
)
# MT4-формат .set: `Name,F=` (флаг оптимизации) и `Name,1/,2/,3=`
# (start/step/stop перебора) сопровождают базовую строку `Name=` -
# для торговли значим только базовый ключ.
_MT4_OPT_SUFFIX = re.compile(r",\s*(?:F|1|2|3)$")

# MT5 ENUM_TIMEFRAMES -> minutes (chart-period constants above M30 are
# bit-packed: 0x4000 | hours etc.)
_TF_TO_MINUTES = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 10: 10, 12: 12, 15: 15,
                  20: 20, 30: 30, 16385: 60, 16386: 120, 16387: 180, 16388: 240,
                  16390: 360, 16392: 480, 16396: 720, 16408: 1440}

_GAP_CONTROL = {0: "no_gap", 1: "inc_lot", 2: "op_stop"}

# FarPendingOrdersDelete (v1.52+, TLAP T12 2026-07-17): numeric codes are
# an ASSUMPTION - the reference MQL tree predates the feature (no enum
# declaration to read), so 0-3 follow the vendor doc's own dropdown
# listing order (knowledge/setka_v154_param_table.txt:336-361). 0 is
# certain (delete_none, the documented default and the only value the
# converter accepted at all before this port); a nonzero import carries a
# warning naming this assumption so a future A/B against a real v1.52+
# binary knows to re-check the mapping first.
_FAR_PENDING_DELETE = {0: "delete_none", 1: "delete_all_always",
                       2: "delete_far_on_max_open_orders", 3: "delete_near_on_max_open_orders"}
_MULT_TYPE = {0: "last_order", 1: "min_order"}
_TP_TYPE = {0: "tp_avg", 1: "tp_level_without_loss"}

# per-side EA input (without the S_/B_ prefix) -> EngineSettings field.
# Values are converted by the target dataclass field's type.
_SIDE_FIELDS = {
    "MaxOpenOrders": "max_open_orders",
    "GridStep": "grid_step",
    "GridLevel": "grid_level",
    "GridStep_AddPips": "grid_value",
    "GridStep_Level2": "grid_level2",
    "GridStep_Level2_AddPips": "grid_level2_add_pips",
    "Grid3": "grid_level3",
    "Grid3Add": "grid_level3_add_pips",
    "GridStop": "grid_stop",
    "CurrencyForMinLot": "currency_for_min_lot",
    "CurrencyFor001Lot": "currency_for_min_lot",   # newer bots' name
    "MinLot": "lots",
    "Mult": "multi_lots_factor",
    "MultStart": "multi_lots_level1",
    "MultLevel2": "multi_lots_level2",
    "MultCorr": "multi_lots_level2_corr",
    "MultLevel3": "multi_lots_level3",
    "MultСorrLevel3": "multi_lots_level3_corr",    # NB Cyrillic С, as in defines.mqh
    "Mult3": "mult4",
    "Mult3Add": "mult4_add",
    "MultStop": "mult_stop",
    "MaxLotCoef": "max_lot",
    "TakeProffit": "take_proffit",
    "TakeProffit_Level1": "take_proffit_level1",
    "TakeProffit_Level1Corr": "take_proffit_level1_corr",
    "TakeProffit_Level1_5": "take_proffit_level2",       # naming trap (§1)
    "TakeProffit_Level1_5Corr": "take_proffit_level2_corr",
    "TakeProffit_Level2": "take_proffit_level3",
    "TakeProffit_Level2FixPips": "take_proffit_level3_fix_pips",
    "GapMinPips": "gap_min_pips",
    "GapMinPercent": "gap_min_percent",
    "GapLotKoef": "gap_lot_koef",
    "GapLastOrderKoef": "gap_last_order_koef",
    "OpenFirstOrder": "open_first_order",
    "PauseOnClose": "pause_on_close_in_sec",
}
_SIDE_ENUM_FIELDS = {
    "CalcLotType": ("mult_type", _MULT_TYPE),
    "TakeProffitType": ("tp_type", _TP_TYPE),
}

# T-600 E1 (18.10.2026): per-side EA inputs whose UNIT is not the engine field's. The EA builds
# `pause_on_close_in_sec = 60 * bs(PauseOnClose)` (logic/defines.mqh:849), so the .set carries MINUTES while
# EngineSettings.pause_on_close_in_sec is SECONDS. Import multiplies by this factor; config.per_side_tester_inputs
# divides on the way out (and refuses a value that is not whole minutes). Until the fix a community set's
# PauseOnClose=15 paused the clone for 15 s where the EA pauses 15 min: 60 times too short, for every set that
# carries a nonzero value (19 of the 2708 sets of the library; no live bot and no champion does).
_EA_UNIT_TO_ENGINE = {"PauseOnClose": 60}

# Inverse of _SIDE_FIELDS (EngineSettings field -> canonical EA input name),
# for export_to_set()'s "dynamic base" fields (grid_step/take_proffit/
# multi_lots_factor/mult_stop/max_lot/max_open_orders) - config.py's own
# per_side_tester_inputs() deliberately does NOT cover these six (they are
# DYNAMIC there, re-derived every bar by policy.py from cfg's *_base_buy/
# *_base_sell values - see config.py's PER_SIDE_STATIC_FIELDS comments), so
# export_to_set has to pull their EA-input name from THIS side of the
# mapping instead of hand-writing it a second time (see this project's own
# 2026-07-11 ReflectSellSettingsToBuy incident, config.py's module
# docstring, for why two independent copies of a field-name mapping is a
# real, previously-realized bug class here). setdefault + dict iteration
# order means the FIRST ea_name inserted for a given field wins - for
# "currency_for_min_lot" (both CurrencyForMinLot and the newer CurrencyFor
# 001Lot map to it) that is CurrencyForMinLot, the same canonical spelling
# config.py's own PER_SIDE_EA_INPUTS already emits.
_ENGINE_FIELD_TO_EA_NAME: dict[str, str] = {}
for _ea_name, _eng_field in _SIDE_FIELDS.items():
    _ENGINE_FIELD_TO_EA_NAME.setdefault(_eng_field, _ea_name)
del _ea_name, _eng_field

# global inputs applied to BOTH sides' EngineSettings
_GLOBAL_FIELDS = {
    "MaxSpread": "max_spread",
    "MaxSpreadStopTradingTimining": "max_spread_stop_trading_timing",
    "MinLeverage": "min_leverage",
    "MinTimeStep": "min_time_step",
    "GapMaxStopOrders": "gap_max_order_stop",
    "GapMinDistanceFromMarket": "gap_min_pips_from_market",
    "VolCandleMaxSize": "vol_candle_max_size",
    "VolStopTradeTimining": "vol_stop_trade_timing",
    "CandlesToOpen1Order": "candles_for_open_first_order",
    "CandlesToOpen1Order_OpenClose": "candles_for_open_first_order_open_close",
    "CandlesToOpen1Order_MinPips": "candles_for_open_first_order_min_pips",
    "CandlesToOpen1Order_MaxPips": "candles_for_open_first_order_max_pips",
    "ReversSignalToOpen1Order": "revers_signal_to_open_first_order",
    "TradeStartDay": "trade_start_day",
    "TradeStartHour": "trade_start_hour",
    "TradeStartMinute": "trade_start_minute",
    "TradeEndDay": "trade_end_day",
    "TradeEndHour": "trade_end_hour",
    "TradeEndMinute": "trade_end_minute",
    "TakeProffitControlTiming": "take_profit_control_timing",
    "TakeProffitControlNoLossFixPips": "take_profit_control_noloss_fixpips",
    # v1.54 MM block (release notes 2026-07-09)
    "NotUsedCurrency": "not_used_currency",
    "NotUsedBalance": "not_used_currency",   # pre-1.54 name
    "UseBalanceForMM": "use_balance_for_mm",
    "UsedCurrencyPercent": "used_currency_percent",
}

_GUARD_FIELDS = {
    "No1Order_ByDrawdownPercent": "no1order_by_drawdown_percent",
    "StopTrade_ByDrawdownPercent": "stop_trade_by_drawdown_percent",
    "StopTrade_ByDrawdownPercent_Off": "stop_trade_by_drawdown_percent_off",
    "StopTrade_ByDrawdownMoney": "stop_trade_by_drawdown_money",
    "StopTrade_ByDrawdownMoney_Off": "stop_trade_by_drawdown_money_off",
    "CloseAllOrders_ByProfitPercent": "close_all_by_profit_percent",
    "CloseAllOrders_ByProfitMoney": "close_all_by_profit_money",
    "CloseAllOrders_ByDrawdownPercent": "close_all_by_drawdown_percent",
    "CloseAllOrders_ByDrawdownMoney": "close_all_by_drawdown_money",
    "CloseAllOrders_ByDrawdown_StopTrade": "close_all_by_drawdown_stop_trade",
    "BiteOrder_ByDrawdownPercent": "bite_by_drawdown_percent",
    "BiteOrder_IntervalSec": "bite_interval_sec",
}

# harmless in a lab run - consumed without mapping or warning
_IGNORED = {
    "MagicNumber", "AddComment", "LogVerbose", "GlobalParamsUpdateTiming",
    "ReflectSellSettingsToBuy", "TradeSell", "TradeBuy", "GapControl",
    "OpenFirstOrderTF", "VolCandleTF", "FinalGridDate",
    # The supervisor bridge/replay control inputs (T-111, 2026-08-18):
    # export_to_set() now carries them because global_tester_inputs() sends
    # them to every pass (an inherited BridgeEnabled=true would make the EA
    # poll a command file mid-backtest), and a round-tripped export must
    # parse back. They steer the bridge, not the trading logic - a .set
    # with them is the same strategy as one without.
    "SupervisorBridgeEnabled", "SupervisorCommandFileName",
    "SupervisorCommandPollingSec", "SupervisorReplayEnabled",
    "SupervisorReplayFileName",
    "CloseAllOrders_EveryDay_Hour", "CloseAllOrders_EveryDay_Minute",
    "No1Order_ByDrawdownPercent_Off",
    # unsupported-but-known (warned about separately when non-default)
    "MaxTradePairs", "CurrencyBlock",
    # косметика чужих/новых версий - на торговлю не влияет (2026-07-09)
    "ShowComments", "ShowCommentsParam", "set_name", "set_author",
    "set_pair", "set_version", "//",
}

# Входы НОВЫХ версий бота (1.44/R314+, комьюнити-сеты 2026-07-09), у
# которых известно ВЫКЛЮЧЕННОЕ значение: при нём фича мертва и сет
# конвертируется честно (с warning); любое другое значение - обычный
# strict-отказ, фича реально меняет торговлю и не портирована.
_TRIVIAL_OK: dict[str, set[str]] = {
    "ReverseDeals": {"false", "0"},
    "VirtualTester": {"false", "0"},
    "NewPositionPauseNewYearDayStart": {"0"},
    "NewPositionPauseNewYearDayEnd": {"0"},
    "B_TestMinLot": {"0", "0.0"},
    "S_TestMinLot": {"0", "0.0"},
    # FarPendingOrdersDelete moved OUT of this trivial-off table 2026-07-17
    # (TLAP T12) - all 4 modes now convert for real via _FAR_PENDING_DELETE.
    "LevelForBuy": {"0"},
    "LevelForSell": {"0"},
    "LevelForBuy_MoveKoafInPercentByTP": {"0"},
    "LevelForSell_MoveKoafInPercentByTP": {"0"},
    "LevelNoFirstOrderBuy": {"0"},
    "LevelNoFirstOrderSell": {"0"},
    "B_CloseOrders_ByDrawdown_For001Lot": {"0", "0.0"},
    "S_CloseOrders_ByDrawdown_For001Lot": {"0", "0.0"},
    # совпадает с поведением 1.43: вол-кулдаун глобальный на обе стороны,
    # действует с первого колена
    "VolBlockBothDirection": {"true", "1"},
    "VolFromLevel": {"1"},
}

# Флаги, мёртвые при выключенном родительском фильтре: (родитель, его
# выключенное значение) - тогда любое значение флага не влияет на торговлю.
_DEAD_IF_PARENT_OFF: dict[str, tuple[str, float]] = {
    "CandlesToOpen1Order_OneWay": ("CandlesToOpen1Order", 0.0),
    "VolFromLevel": ("VolCandleMaxSize", 0.0),
    "VolBlockBothDirection": ("VolCandleMaxSize", 0.0),
}
# unsupported: warn when non-default (portfolio-level / live-only)
_UNSUPPORTED_NONZERO = {"MaxTradePairs", "CurrencyBlock"}


@dataclass
class SetConversion:
    version: str | None
    raw: dict
    short_settings: EngineSettings
    long_settings: EngineSettings
    guards: AccountGuards
    trade_sell: bool
    trade_buy: bool
    final_grid_date: object            # np.datetime64 | None
    candle_filter_tf_minutes: int
    vol_candle_tf_minutes: int
    warnings: list = field(default_factory=list)
    unknown: list = field(default_factory=list)


def parse_set_file(path: str) -> dict:
    """Raw Name -> value-string dict. Handles utf-16 (MT5 saves) and cp1251
    (the historical community files); strips MT5 optimizer suffixes
    (`value||start||step||stop||Y`)."""
    with open(path, "rb") as f:
        blob = f.read()
    if blob[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = blob.decode("utf-16")
    else:
        try:
            text = blob.decode("utf-8")
            if "�" in text:
                raise UnicodeDecodeError("utf-8", blob, 0, 1, "replacement chars")
        except UnicodeDecodeError:
            text = blob.decode("cp1251")
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if _MT4_OPT_SUFFIX.search(key):
            continue  # MT4-оптимизационный суффикс - торгует базовый Name=
        out[key] = value.split("||")[0].strip()
    return out


def _detect_version(kv: dict) -> str | None:
    for key in kv:
        m = _SECTION_KEY.search(key)
        if m:
            return f"{m.group(1)}.{m.group(2)} build {m.group(3)}"
    return None


class SetValueError(ValueError):
    """A .set input carries a value the EA itself could never parse
    (letters in numerals, garbage bytes). Always fatal - silently falling
    back to a DEFAULT for a mistyped MultiLotsFactor would trade a
    different grid than the user asked for (financial risk)."""


class SetSanityError(ValueError):
    """A .set input parses but is absurd (knee 1000, negative step).
    strict=True refuses; strict=False downgrades to warnings."""


# EA inputs that ReflectSellSettingsToBuy must NOT mirror. This is not an
# inference - defines.mqh declares TWO macros and uses them deliberately:
#   :838  #define bs( name )         ( is_buy ? B_##name : S_##name )
#   :839  #define bs_reflect( name ) ( is_buy && !ReflectSellSettingsToBuy ? B_##name : S_##name )
# and EXACTLY three per-side fields are assigned with the non-reflecting bs():
#   :845 close_all_orders   :847 open_first_order   :849 pause_on_close_in_sec
# Everything else (grid geometry, lots, TP tiers, gap params) goes through
# bs_reflect. This converter reflected all of them, which turned AUDCHF_s4's
# S_OpenFirstOrder=false + B_OpenFirstOrder=true + reflect=true into "both
# sides false", i.e. a config that trades nothing - while the real tester
# pass on that .set opened 9 BUY baskets (core #108, 2026-07-22).


# EA inputs that ReflectSellSettingsToBuy must NOT mirror. Not an inference -
# defines.mqh declares TWO macros and picks between them deliberately:
#   :838  #define bs( name )         ( is_buy ? B_##name : S_##name )
#   :839  #define bs_reflect( name ) ( is_buy && !ReflectSellSettingsToBuy ? B_##name : S_##name )
# and EXACTLY three per-side fields are assigned with the non-reflecting bs():
#   :845 close_all_orders    :847 open_first_order    :849 pause_on_close_in_sec
# Everything else (grid geometry, lots, TP tiers, gap params) goes through
# bs_reflect. This converter reflected all of them, which turned AUDCHF_s4's
# S_OpenFirstOrder=false + B_OpenFirstOrder=true + reflect=true into "both
# sides false" - a config that trades nothing - while the real tester pass on
# that same .set opened 9 BUY baskets (core #108, 2026-07-22).
_NEVER_REFLECTED = {"CloseAllOrders", "OpenFirstOrder", "PauseOnClose"}


def _coerce(value: str, target_type):
    if target_type is bool:
        return value.lower() in ("true", "1")
    if target_type is int:
        return int(float(value))
    if target_type is float:
        return float(value)
    return value


def _coerce_kv(key: str, value: str, target_type):
    try:
        out = _coerce(value, target_type)
    except (ValueError, TypeError) as e:
        tname = getattr(target_type, "__name__", str(target_type))
        raise SetValueError(f"{key}={value!r}: not a valid {tname}") from e
    if isinstance(out, float) and not np.isfinite(out):
        raise SetValueError(f"{key}={value!r}: non-finite number")
    return out


def _int_kv(key: str, value: str) -> int:
    return _coerce_kv(key, value, int)


def _epoch(value: str, key: str = "?"):
    ts = _int_kv(key, value)
    return np.datetime64(ts, "s") if ts > 0 else None


# Value-sanity bounds for parsed EngineSettings (both sides). Calibrated
# against the FULL library scan 2026-07-11 (99+ sets): the wild really
# uses NEGATIVE Level2_AddPips down to -1500 (step shrink at deep knees),
# multipliers up to 37.4 (working XAU sets, MT5-verified in wave #32) and
# max_lot 1881. Bounds are typo-catchers («колено 1000», mult 1e6), not
# style police - every library set MUST pass.
# field -> (lo, hi) inclusive.
_SANITY_BOUNDS: dict[str, tuple[float, float]] = {
    "max_open_orders": (1, 100),
    "lots": (0.001, 100.0),
    "multi_lots_factor": (0.01, 100.0),
    "grid_step": (1, 100_000),
    "take_proffit": (1, 100_000),
    "mult_stop": (0, 200),
    "max_lot": (0.0, 100_000.0),
    "grid_value": (-10_000, 10_000),
    "grid_level2_add_pips": (-10_000, 10_000),
    "multi_lots_level2_corr": (-10.0, 10.0),
    "max_spread": (0, 100_000),
}


def sanity_check(settings: EngineSettings, side: str) -> list[str]:
    """Absurd-but-parseable values («колено 1000»). Returns issue strings."""
    issues = []
    for f_name, (lo, hi) in _SANITY_BOUNDS.items():
        v = getattr(settings, f_name)
        if v is None:
            continue
        if not (lo <= v <= hi):
            issues.append(f"{side}: {f_name}={v!r} outside sane [{lo}..{hi}]")
    return issues


def convert(kv: dict, strict: bool = True) -> SetConversion:
    version = _detect_version(kv)
    # Fresh-chart-attach semantics (2026-07-20, YEAR_VERIFY triage): a key
    # the .set omits is NOT "feature off" - on a real chart/tester the EA
    # uses its compiled input default. convert()'s hardcoded fallbacks
    # silently disagreed with those defaults for a whole family of filters
    # (CandlesToOpen1Order: EA 3 / py 0 - the candle filter simply OFF in
    # python; MaxSpread: EA 5 / py none - no spread gate at all;
    # VolStopTradeTimining: EA 60 / py none), so 12 of the 39 verbatim
    # community sets ran a materially different strategy in python than the
    # EA runs. Overlaying the incoming kv on the EA source-default surface
    # makes every downstream `kv.get(...)` read exactly what a real attach
    # would. FinalGridDate is excluded: its compiled default (2020.12.30)
    # is a stale author artifact, and callers treat "absent" as "no final
    # grid stop" - overlaying it would silently arm the stop for every set
    # that never mentions it.
    orig_keys = set(kv)
    ea_base = dict(ea_full_input_defaults_ini())
    ea_base.pop("FinalGridDate", None)
    kv = {**ea_base, **kv}
    warnings: list[str] = []
    unknown: list[str] = []
    consumed: set[str] = set()
    field_types = {f.name: f.type for f in EngineSettings.__dataclass_fields__.values()}
    # dataclass field types come through as strings under future-annotations
    py_types = {"int": int, "float": float, "bool": bool, "str": str}

    def coerce_for(field_name: str, value: str, key: str):
        t = EngineSettings.__dataclass_fields__[field_name].type
        t = py_types.get(t, t if isinstance(t, type) else float)
        return _coerce_kv(key, value, t)

    def side_kwargs(prefix: str, reflect: bool) -> dict:
        # SELL always reads S_*; BUY reads B_* only when reflect is off
        use = "S_" if (prefix == "B_" and reflect) else prefix
        kwargs = {}
        for ea_name, field_name in _SIDE_FIELDS.items():
            # ReflectSellSettingsToBuy mirrors the sell side's GEOMETRY onto
            # buy (step/lots/TP/...), NOT its direction switch. Proven on
            # AUDCHF_s4 (core #108, 2026-07-22), whose .set carries
            # S_OpenFirstOrder=false + B_OpenFirstOrder=true + reflect=true:
            # reflecting the switch made this converter resolve BOTH sides to
            # False, i.e. a config that trades nothing at all - while the real
            # tester pass on that exact .set opened 9 BUY baskets. The EA
            # honours B_OpenFirstOrder. (Reflect is an input of the release5
            # build; it does not exist in logic/ at all, so its scope is
            # established from that pass's behaviour, not from source.)
            p = prefix if ea_name in _NEVER_REFLECTED else use
            k = p + ea_name
            if k in kv:
                v = coerce_for(field_name, kv[k], k)
                if ea_name in _EA_UNIT_TO_ENGINE:
                    v = v * _EA_UNIT_TO_ENGINE[ea_name]
                kwargs[field_name] = v
        for ea_name, (field_name, mapping) in _SIDE_ENUM_FIELDS.items():
            k = use + ea_name
            if k in kv:
                code = _int_kv(k, kv[k])
                if code not in mapping:
                    raise SetValueError(f"{k}={kv[k]!r}: unknown enum code "
                                        f"(valid: {sorted(mapping)})")
                kwargs[field_name] = mapping[code]
        # mark BOTH prefixes consumed so reflect-mode B_* keys don't land
        # in `unknown`
        for ea_name in list(_SIDE_FIELDS) + list(_SIDE_ENUM_FIELDS):
            for p in ("S_", "B_"):
                if p + ea_name in kv:
                    consumed.add(p + ea_name)
        return kwargs

    reflect = kv.get("ReflectSellSettingsToBuy", "false").lower() in ("true", "1")

    common: dict = {}
    for ea_name, field_name in _GLOBAL_FIELDS.items():
        if ea_name in kv:
            common[field_name] = coerce_for(field_name, kv[ea_name], ea_name)
            consumed.add(ea_name)
    if "GapControl" in kv:
        gc = _int_kv("GapControl", kv["GapControl"])
        if gc not in _GAP_CONTROL:
            raise SetValueError(f"GapControl={kv['GapControl']!r}: unknown enum code")
        common["gap_control"] = _GAP_CONTROL[gc]
    if "FarPendingOrdersDelete" in kv:
        raw_fpd = kv["FarPendingOrdersDelete"].strip().lower()
        fpd = 0 if raw_fpd == "false" else _int_kv("FarPendingOrdersDelete", kv["FarPendingOrdersDelete"])
        if fpd not in _FAR_PENDING_DELETE:
            raise SetValueError(f"FarPendingOrdersDelete={kv['FarPendingOrdersDelete']!r}: unknown enum code")
        common["far_pending_orders_delete"] = _FAR_PENDING_DELETE[fpd]
        consumed.add("FarPendingOrdersDelete")
        if fpd != 0:
            warnings.append(
                f"FarPendingOrdersDelete={fpd} ({_FAR_PENDING_DELETE[fpd]}): prose-derived v1.52+ "
                f"feature - the numeric-code mapping follows the vendor doc's listing order (no MQL "
                f"source available to confirm), and the behavior itself is not MT5-A/B-verifiable "
                f"with the current pre-1.46 release5 binary"
            )
    if "FinalGridDate" in kv:
        common["final_stop_trading"] = _epoch(kv["FinalGridDate"], "FinalGridDate")
        fgd = common["final_stop_trading"]
        if fgd is not None:
            # TLAP T01 (docs/TLAP_BACKLOG.md): the forum's own recurring
            # silent trap - a stale FinalGridDate quietly stops all NEW
            # grids from opening (existing ones keep running to their own
            # TP/stop) with no error anywhere. Only a WARNING, never a
            # strict refusal: this project routinely backtests historical
            # windows where "in the past relative to wall-clock now" is
            # completely normal and correct (e.g. FinalGridDate=1609286400,
            # a real 2020 date, is the EA's own shipped default) - the trap
            # only bites LIVE deployment, which is exactly what this checks
            # for without breaking any historical-backtest fixture.
            now = np.datetime64(datetime.now(timezone.utc).replace(tzinfo=None), "s")
            if fgd < now:
                warnings.append(
                    f"FinalGridDate={kv['FinalGridDate']} is in the past (as of now) - if this "
                    f"set is meant for LIVE trading it will silently refuse to open any new grid; "
                    f"harmless for a historical backtest of a past window"
                )
            elif fgd < now + np.timedelta64(int(timedelta(days=365).total_seconds()), "s"):
                warnings.append(
                    f"FinalGridDate={kv['FinalGridDate']} is less than 12 months from now - "
                    f"will need updating before this set goes stale for live trading"
                )
    h = _int_kv("CloseAllOrders_EveryDay_Hour", kv.get("CloseAllOrders_EveryDay_Hour", "0"))
    m = _int_kv("CloseAllOrders_EveryDay_Minute", kv.get("CloseAllOrders_EveryDay_Minute", "0"))
    if h or m:
        common["close_all_orders_daily_time"] = (h, m)

    # schedules 1-10
    # TLAP T03 (docs/TLAP_BACKLOG.md): the forum's root cause (v1.43 vs
    # v1.44 retest divergence being stale scheduler defaults left over
    # from a PREVIOUS load in the live terminal) doesn't literally apply
    # here - set_converter parses one .set fresh each time, no carried-
    # forward terminal state to go stale. The closest REAL analogous
    # silent trap in THIS pipeline: a pause with only Start OR only End
    # set (the other left at 0/MIN_DATE) is silently DROPPED with no
    # warning at all (the `if s and e and ...` gate below requires BOTH) -
    # the author almost certainly meant to set a real pause and forgot
    # the other half, not "no pause at all".
    npp, tpp = [], []
    for n in range(1, 11):
        s, e = kv.get(f"NewPositionPause{n}Start"), kv.get(f"NewPositionPause{n}End")
        consumed.update(k for k in (f"NewPositionPause{n}Start", f"NewPositionPause{n}End") if k in kv)
        s_epoch = _epoch(s, f"NewPositionPause{n}Start") if s else None
        e_epoch = _epoch(e, f"NewPositionPause{n}End") if e else None
        if s_epoch is not None and e_epoch is not None:
            npp.append((s_epoch, e_epoch))
        elif (s_epoch is None) != (e_epoch is None):
            warnings.append(
                f"NewPositionPause{n}Start/End is only half-filled (Start={s!r}, End={e!r}) - "
                f"dropped entirely, not applied as a partial pause"
            )
        s, e = kv.get(f"TradePause{n}Start"), kv.get(f"TradePause{n}End")
        consumed.update(k for k in (f"TradePause{n}Start", f"TradePause{n}End") if k in kv)
        s_epoch = _epoch(s, f"TradePause{n}Start") if s else None
        e_epoch = _epoch(e, f"TradePause{n}End") if e else None
        if s_epoch is not None and e_epoch is not None:
            tpp.append((s_epoch, e_epoch))
        elif (s_epoch is None) != (e_epoch is None):
            warnings.append(
                f"TradePause{n}Start/End is only half-filled (Start={s!r}, End={e!r}) - "
                f"dropped entirely, not applied as a partial pause"
            )
    if npp:
        common["new_position_pauses"] = npp
    if tpp:
        common["trade_pauses"] = tpp
    for list_field, ea_base in (("intraday_first_order_windows", "IntraDay"),
                                ("intraday_stop_trade_windows", "IntraDayStopTrade")):
        windows = []
        for n in range(1, 11):
            parts = [kv.get(f"{ea_base}{n}{suffix}", "0")
                     for suffix in ("StartHour", "StartMinute", "EndHour", "EndMinute")]
            consumed.update(f"{ea_base}{n}{suffix}"
                            for suffix in ("StartHour", "StartMinute", "EndHour", "EndMinute")
                            if f"{ea_base}{n}{suffix}" in kv)
            sh, sm, eh, em = (_int_kv(f"{ea_base}{n}", p) for p in parts)
            if any((sh, sm, eh, em)):
                windows.append((sh, sm, eh, em))
                # Mirrors SupervisorConfig.validate()'s check_intrade/
                # check_intraday_stop_trade rule (defines.mqh, task #68) -
                # EndHour must be >= StartHour, same-hour EndMinute >=
                # StartMinute - applied here too since a raw imported .set
                # can be fed straight to the engine without ever passing
                # through SupervisorConfig.validate() at all.
                if eh < sh or (eh == sh and em < sm):
                    warnings.append(
                        f"{ea_base}{n} window {sh:02d}:{sm:02d}-{eh:02d}:{em:02d} ends before it "
                        f"starts - the real EA's OnInit would reject this outright"
                    )
        if windows:
            common[list_field] = windows

    guards_kwargs = {}
    for ea_name, g_field in _GUARD_FIELDS.items():
        if ea_name in kv:
            t = type(getattr(AccountGuards(), g_field))
            guards_kwargs[g_field] = _coerce_kv(ea_name, kv[ea_name], t)
            consumed.add(ea_name)

    # VolCandleTF (task #105, 2026-07-19, the EURCHF 64-vs-38-cycle root
    # cause): this field sat in _IGNORED ("consumed without mapping") while
    # EngineSettings.vol_candle_timeframe_minutes silently kept its M1
    # default - so every DIRECT-EngineSettings consumer (verify_set.py,
    # run_interleaved probes, the vol-gate study) ran the vol filter on M1
    # bars regardless of the .set's declared TF. A VolCandleTF=5 .set's
    # real EA blocks on M5 ranges (5-min bars routinely exceed a 50-point
    # cap that 1-min bars almost never reach) - python opened 64 cycles
    # where real opened 38. The cfg_dict path already threads
    # conv.vol_candle_tf_minutes (2026-07-19 field audit); this puts the
    # SAME value on the per-side EngineSettings so both pathways agree.
    common["vol_candle_timeframe_minutes"] = _TF_TO_MINUTES.get(
        int(float(kv.get("VolCandleTF", "1"))), 1)

    # side settings (reflect handled inside)
    short_kwargs = {**common, **side_kwargs("S_", reflect)}
    long_kwargs = {**common, **side_kwargs("B_", reflect)}

    # a file with NO recognized EA inputs is not a Setka .set at all -
    # returning silently-default settings would "trade" a grid the user
    # never wrote (garbage/foreign files decode fine as cp1251). Checked
    # only AFTER side_kwargs marked S_/B_ keys consumed.
    if not (consumed & orig_keys):
        raise SetValueError("no known Setka EA inputs found - not a Setka .set file?")
    short_settings = EngineSettings(**short_kwargs)
    long_settings = EngineSettings(**long_kwargs)
    guards = AccountGuards(**guards_kwargs)

    # value sanity («колено 1000», отрицательный шаг): strict refuses,
    # non-strict converts but SHOUTS in warnings
    sanity = sanity_check(short_settings, "SELL") + sanity_check(long_settings, "BUY")
    if sanity:
        if strict:
            raise SetSanityError("; ".join(sanity)
                                 + " - re-run with strict=False if this is intentional")
        warnings.extend(sanity)

    # warnings / unknowns
    if float(kv.get("No1Order_ByDrawdownPercent_Off", "0")) > 0:
        warnings.append("No1Order_ByDrawdownPercent_Off is set, but that input is a NO-OP in the "
                        "EA itself (the latch is written and logged, never read by any gate)")
    for name in _UNSUPPORTED_NONZERO:
        if float(kv.get(name, "0") or 0) != 0:
            warnings.append(f"{name}={kv[name]} is portfolio-level and not simulated (single-pair lab)")
    for side_switch in ("S_CloseAllOrders", "B_CloseAllOrders"):
        consumed.add(side_switch)
        if kv.get(side_switch, "false").lower() in ("true", "1"):
            warnings.append(f"{side_switch}=true is a manual close-now switch - ignored")
    if kv.get("OpenFirstOrderTF") and int(float(kv["OpenFirstOrderTF"])) not in _TF_TO_MINUTES:
        warnings.append(f"OpenFirstOrderTF={kv['OpenFirstOrderTF']} is not a known timeframe constant")
    if kv.get("VolCandleTF") and int(float(kv["VolCandleTF"])) not in _TF_TO_MINUTES:
        warnings.append(f"VolCandleTF={kv['VolCandleTF']} is not a known timeframe constant - "
                        f"vol filter falls back to M1 bars")

    for key in kv:
        if key not in orig_keys:
            continue  # injected by the EA-defaults overlay -> known by construction
        if key in consumed or key in _IGNORED or _SECTION_KEY.search(key) \
                or _SECTION_HEADER.match(key):
            continue
        val = kv[key].strip().lower()
        if key in _TRIVIAL_OK and val in _TRIVIAL_OK[key]:
            warnings.append(f"{key}={kv[key]} - вход новой версии в выключенном "
                            f"положении, на торговлю не влияет")
            continue
        if key in _DEAD_IF_PARENT_OFF:
            parent, off = _DEAD_IF_PARENT_OFF[key]
            if float(kv.get(parent, "0") or 0) == off:
                warnings.append(f"{key}={kv[key]} мёртв: родительский фильтр "
                                f"{parent} выключен")
                continue
        unknown.append(key)
    if unknown:
        msg = ("unknown inputs (newer/forked bot version?): " + ", ".join(sorted(unknown)))
        if strict:
            raise ValueError(msg + " - re-run with strict=False to convert the known subset")
        warnings.append(msg)

    return SetConversion(
        version=version,
        raw=kv,
        short_settings=short_settings,
        long_settings=long_settings,
        guards=guards,
        trade_sell=kv.get("TradeSell", "true").lower() in ("true", "1"),
        trade_buy=kv.get("TradeBuy", "true").lower() in ("true", "1"),
        final_grid_date=common.get("final_stop_trading"),
        candle_filter_tf_minutes=_TF_TO_MINUTES.get(int(float(kv.get("OpenFirstOrderTF", "1"))), 1),
        vol_candle_tf_minutes=_TF_TO_MINUTES.get(int(float(kv.get("VolCandleTF", "1"))), 1),
        warnings=warnings,
        unknown=unknown,
    )


def convert_file(path: str, strict: bool = True) -> SetConversion:
    return convert(parse_set_file(path), strict=strict)


# SupervisorConfig base-field name (without the _buy/_sell suffix) for each
# of export_to_set's six "dynamic base" EngineSettings fields - see
# _ENGINE_FIELD_TO_EA_NAME's docstring above for why these aren't covered
# by config.py's per_side_tester_inputs().
_DYNAMIC_BASE_CFG_PREFIX = {
    "grid_step": "grid_step_base_pips",
    "take_proffit": "take_proffit_base_pips",
    "multi_lots_factor": "multi_lots_factor_base",
    "mult_stop": "mult_stop_base",
    "max_lot": "max_lot_base",
    "max_open_orders": "max_open_orders_base",
}


def export_to_set(cfg) -> str:
    """P3 (ROADMAP.md's P section): serializes a SupervisorConfig (cfg
    parameter typed loosely - python_bridge.config.SupervisorConfig - to
    avoid a set_converter <-> config circular import, same reasoning as
    _GAP_CONTROL_CODES's independent copy in config.py) into native Setka
    .set file TEXT. The reverse of parse_set_file/convert - much simpler
    than that direction on purpose: no version-fork detection, no
    sanity-checking of untrusted input, just serialization of a config this
    project already trusts (SupervisorConfig.validate() is the caller's
    job, not this function's).

    REUSES config.py's own MT5-emission mapping (per_side_tester_inputs/
    candle_filter_tester_inputs/global_tester_inputs - the exact functions
    optimize_supervisor_config.py already trusts to translate every
    SupervisorConfig field to its real EA input name for a live MT5 verify
    pass) instead of re-deriving the S_/B_ prefix convention here a second
    time - see config.py's module docstring for the 2026-07-11
    ReflectSellSettingsToBuy incident that made "two independent copies of
    the same field-name mapping" a real, previously-realized bug class in
    this codebase, not a hypothetical one worth re-risking.

    SCOPE / KNOWN LIMITATION: a native .set is inherently STATIC - the real
    EA has no notion of this clone's ADX/vol_ratio regime-adaptive scaling
    (policy.py's build_overrides(), which re-derives grid_step/take_proffit/
    multi_lots_factor/mult_stop/max_lot EVERY BAR from cfg's own *_base_buy/
    *_base_sell fields, scaled by the current vol_ratio). That live
    adaptation only exists via this project's own SupervisorReplay bridge
    extension (precompute_backtest_overrides.py + a modified EA build) or a
    running supervisor process - neither is expressible in a vanilla .set,
    and a vanilla .set loaded into a stock Setka EA will simply trade the
    STATIC values below, unscaled, for the whole run. What gets exported is
    the CALM-MARKET baseline (vol_ratio == 1, i.e. cfg's own *_base_buy/
    *_base_sell values verbatim) - the same "starting" values the engine
    multiplies by vol_ratio at runtime. config.py's per_side_tester_inputs()
    deliberately excludes exactly these six fields (grid_step/take_proffit/
    multi_lots_factor/mult_stop/max_lot/max_open_orders - see
    PER_SIDE_STATIC_FIELDS' own comments: they're DYNAMIC there, not static
    constructor overrides), so their EA input names are pulled from
    set_converter's own _ENGINE_FIELD_TO_EA_NAME (the inverse of
    _SIDE_FIELDS) instead.

    ALWAYS emits ReflectSellSettingsToBuy=false and both S_/B_ prefixes
    explicitly (this clone always treats buy/sell independently - matches
    per_side_tester_inputs' own "always explicit" convention; see that
    function's docstring for the real MT5 incident that made this the rule
    project-wide) and TradeSell=true/TradeBuy=true (SupervisorConfig has no
    per-side trade-enable flag - both sides always trade in this clone).

    NOT exported (SupervisorConfig has no equivalent field, so there is
    nothing to translate - the exported .set simply carries the EA's own
    shipped default for these, exactly like an untouched TesterInputs field
    would): FinalGridDate (final_stop_trading is a run-time argument to
    SupervisorConfig.base_engine_settings(), never a config field itself),
    MaxSpread/MaxSpreadStopTradingTimining/MinLeverage (this project
    overrides MaxSpread separately in every backtest pass - see config.py's
    module docstring), TakeProffitControlTiming (sinput, excluded on
    purpose), the v1.54 NotUsedCurrency/UseBalanceForMM/UsedCurrencyPercent
    MM block, NewPositionPause*/TradePause* schedules (sinput, excluded),
    and mult_type (S_/B_CalcLotType - config.py's module docstring: the
    author never lets an optimizer choose this, so SupervisorConfig has no
    field for it at all and every export runs at the EA's own default).

    Round-trip contract (tests/test_set_converter.py's
    test_export_round_trip_*): parsing this function's own output back
    through convert() reconstructs every field this function actually
    emits, on both sides - covered field-by-field in the test, not just
    eyeballed."""
    from .config import candle_filter_tester_inputs, global_tester_inputs, per_side_tester_inputs

    kv: dict[str, object] = {
        "ReflectSellSettingsToBuy": "false",
        "TradeSell": "true",
        "TradeBuy": "true",
    }
    kv.update(per_side_tester_inputs(cfg))
    kv.update(candle_filter_tester_inputs(cfg))
    kv.update(global_tester_inputs(cfg))

    for eng_field, cfg_prefix in _DYNAMIC_BASE_CFG_PREFIX.items():
        ea_name = _ENGINE_FIELD_TO_EA_NAME[eng_field]
        for side, prefix in (("buy", "B_"), ("sell", "S_")):
            kv[f"{prefix}{ea_name}"] = getattr(cfg, f"{cfg_prefix}_{side}")

    return "".join(f"{key}={value}\n" for key, value in kv.items())


_EA_INPUT_RE = None
_EA_DEFAULTS_CACHE: dict | None = None


def ea_input_defaults(defines_path: str | None = None) -> dict[str, str]:
    """The EA's own compiled input defaults, parsed from logic/defines.mqh's
    INPUT/input/sinput declarations -> {ea_input_name: default_literal}.

    Why this exists (2026-07-20, YEAR_VERIFY triage): a .set file omits any
    key the author left at default, and there are TWO different fallbacks
    for such keys - python's converter used SupervisorConfig/EngineSettings
    defaults, while a real MT5 tester pass keeps whatever the tester panel
    REMEMBERED from the previous pass (SetSettings2 pastes only the listed
    lines; unlisted inputs silently inherit the last pass's values - the
    campaign's USDCHF_s1 pass ran with a stale S_Grid3=9 from an unrelated
    set, failed the EA's defines_validate(), and produced a 0-trade pass
    that python "diverged" from by +$25k). The ONLY honest baseline for a
    missing key is the EA's source-declared default - what a fresh chart
    attach would use. Verification passes must emit EVERY input explicitly
    (this map overlaid with the .set's own keys), and the converter's
    fallback defaults are cross-checked against this map by
    tests/test_ea_input_defaults.py."""
    global _EA_DEFAULTS_CACHE
    if _EA_DEFAULTS_CACHE is not None and defines_path is None:
        return _EA_DEFAULTS_CACHE
    path = defines_path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "logic", "defines.mqh")
    raw = open(path, "rb").read()
    text = None
    for enc in ("utf-16", "cp1251", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    if text is None:
        raise SetValueError(f"cannot decode {path}")
    out: dict[str, str] = {}
    # INPUT is the EA's own macro alias for `input` (defines.mqh); sinput =
    # non-optimizable input. Strip a trailing inline comment from the value.
    for m in re.finditer(r"^\s*(?:INPUT|input|sinput)\s+[\w:]+\s+(\w+)\s*=\s*([^;]+);",
                         text, re.M | re.I):
        name, value = m.group(1), m.group(2).strip()
        value = re.sub(r"//.*$", "", value).strip()
        out[name] = value
    if not out:
        raise SetValueError(f"no input declarations found in {path}")
    if defines_path is None:
        _EA_DEFAULTS_CACHE = out
    return out


# Symbolic default literals in defines.mqh -> the numeric/string form the
# tester's inputs INI actually takes (community .set files confirm the
# encoding: booleans as true/false, enums as their integer value).
_EA_LITERAL_TO_INI = {
    "EXT_STRING_EMPTY": "",
    "calc_lot_type_last_order": "0",   # logic/enum/enum_calc_lot_type.mqh
    "tp_level_without_loss": "1",      # enum_take_profit_calc_type: tp_avg=0, this=1
    "op_stop": "2",                    # enum_gap_control_type: no_gap=0, inc_lot=1, op_stop=2
    "day_of_week_t_sunday": "0",       # logic/scheduler.mqh
    "day_of_week_t_saturday": "6",
    "PERIOD_M1": "1",                  # ENUM_TIMEFRAMES
    "MIN_DATE": "0",                   # datetime epoch
}


def ea_full_input_defaults_ini() -> dict[str, str]:
    """COMPLETE EA input surface in tester-INI form: the regex-visible
    defines.mqh declarations (ea_input_defaults) translated to INI literals,
    plus the macro-generated scheduler families (input_new_position_pause /
    input_tradepause / input_intraday / input_intraday_stop_trade, 10 each)
    the plain regex can't see. A verification pass that overlays a .set on
    top of THIS map and emits every line leaves the tester panel no input
    to silently inherit from the previous pass - the YEAR_VERIFY
    contamination class (see ea_input_defaults' docstring)."""
    out = {}
    for name, lit in ea_input_defaults().items():
        v = _EA_LITERAL_TO_INI.get(lit, lit)
        if v.startswith("D'"):
            v = "0"  # FinalGridDate-style datetime literal; callers override it anyway
        out[name] = v.strip('"')
    out.pop("FinalGridDate", None)  # caller supplies per run; never the stale 2020 default
    for n in range(1, 11):
        out[f"NewPositionPause{n}Start"] = "0"
        out[f"NewPositionPause{n}End"] = "0"
        out[f"TradePause{n}Start"] = "0"
        out[f"TradePause{n}End"] = "0"
        for fam in ("IntraDay", "IntraDayStopTrade"):
            out[f"{fam}{n}StartHour"] = "0"
            out[f"{fam}{n}StartMinute"] = "0"
            out[f"{fam}{n}EndHour"] = "0"
            out[f"{fam}{n}EndMinute"] = "0"
    # the project's own bridge inputs are dispatched explicitly by every
    # caller (SupervisorReplayEnabled etc.) - exclude them from "EA surface"
    for k in ("SupervisorBridgeEnabled", "SupervisorCommandFileName",
              "SupervisorCommandPollingSec", "SupervisorReplayEnabled",
              "SupervisorReplayFileName"):
        out.pop(k, None)
    return out


def full_surface_for_tester(set_path: str) -> dict[str, str]:
    """The ONE sanctioned way to build a tester pass's input paste from a
    .set: the EA's complete source-default surface overlaid with the .set's
    values - ONLY for keys the EA actually has.

    2026-07-26 incident (gap-classification session): the previous pattern
    (`overlay everything _SECTION_KEY doesn't match`) let the R314-family
    sets' section-comment keys (`main_settings_1_43_R314=<Cyrillic text>`)
    leak 21 mojibake lines into the SetSettings2 paste - _SECTION_KEY's
    regex only knows the date-style suffix. 19 of 97 YEAR_VERIFY baselines
    were corrupted this way: the CHFJPY_s5 pass silently ran WITHOUT its
    set's CloseAllOrders_ByDrawdownMoney=2450 guard (its input echo showed a
    neighboring set's MagicNumber/MaxSpread), manufacturing a +143% "gap"
    that was neither a coin-flip nor engine logic. Whitelisting against the
    EA's own input surface is immune to every comment-style variant, present
    and future. Keys the .set carries that release5 does NOT have are
    reported (loudly) and dropped - they could not be applied anyway."""
    full = ea_full_input_defaults_ini()
    kv = parse_set_file(set_path)
    dropped_real = []
    for k, v in kv.items():
        if k in full:
            full[k] = v
        elif (k != "set_name" and not _SECTION_KEY.search(k)
              and not any(ord(ch) > 127 for ch in str(v))):
            dropped_real.append(k)  # ascii value + not a known comment = suspicious
    if dropped_real:
        print(f"[set_converter] {os.path.basename(set_path)}: {len(dropped_real)} set key(s) "
              f"unknown to the EA surface, NOT emitted: {dropped_real[:8]}", flush=True)
    return full
