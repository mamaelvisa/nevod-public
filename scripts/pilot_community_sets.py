# -*- coding: utf-8 -*-
"""Pilot batch (user request 2026-07-15: "Давай сначала пилотную партию,
штук 15") for bringing community .set files (sets_tlap_2738/, see
build_set_manifest.py) up to the M1 standard-complete format in the real
RunCatalog/complete_card.py pipeline - the "приведение к эталону" the
user asked for, validated small before the full ~1400-set run.

Scope, per explicit user instructions: "Давай начинай с тикеров, по
которым уже есть тики" - only symbols already in tick_cache/ are
eligible (READY_SYMBOLS below, from a real `ls tick_cache/` check, not a
guess). Sets for other symbols are handled by a later pass that first
downloads/prepares ticks (deferred, not this script).

Field mapping (.set -> SupervisorConfig), confirmed by reading both
sides' source rather than assumed:
- set_converter.convert_file() parses a .set into a pair of EngineSettings
  (short_settings=SELL, long_settings=BUY).
- config.PER_SIDE_STATIC_FIELDS maps 28 SupervisorConfig cfg-base names ->
  EngineSettings field names (ladder/gap/tp-tier fields, plus lots/
  max_open_orders/tp_type). Inverted here to go EngineSettings -> cfg.
- 5 more fields (grid_step, take_proffit, multi_lots_factor, mult_stop,
  max_lot) are "dynamic base" in SupervisorConfig (policy.py rescales them
  every bar by vol_ratio) but direct-name-correspond to cfg's own
  *_base_pips/*_base fields at vol_ratio==1 (a calm-market/static read) -
  same correspondence set_converter.export_to_set's own
  _DYNAMIC_BASE_CFG_PREFIX already relies on for the REVERSE direction.
- use_adx_gate/use_probe/vol_ratio_min/vol_ratio_max (UPDATED task #62/#96
  follow-up, 2026-07-18) are ALL forced to the static/MT5-identical state
  (False/False/1.0/1.0) - this pipeline's cards run in genuine static mode
  now (run_one_trial(static_mode=True) - see process_one() below), so
  "приведение к эталону" means the community author's literal .set
  behavior, not a Nevod-adaptive variant with an unrelated grid geometry.
  Previously ONLY use_adx_gate/use_probe were forced and everything else
  (including GLOBAL fields - trade_start/end_hour, vol_candle_max_size,
  etc.) silently fell back to SupervisorConfig's own dataclass defaults -
  a real incident found live tonight (trade_end_hour defaulted to 12
  instead of a real .set's 23) - now copied explicitly from
  conv.long_settings (_GLOBAL_FIELD_NAMES below; identical on both sides
  by the EA's own one-value-per-bot design for these, set_converter.py's
  _GLOBAL_FIELDS mapping). AccountGuards/schedules still aren't wired
  through run_one_trial (a separate, disclosed limitation - see that
  function's own docstring), unrelated to this fix.

Standard-completion mechanics reused as-is, no reinvention:
- First pass (deposit=10000, ledger_sweep=False, LAB_MANUAL's default
  window 2025-01-01..2025-06-01) is run directly via run_one_trial() with
  the SAME recipe run_fixed_pass.py uses (swap+commission on, stop-out
  check+truncate, 1:500 leverage, 0/0 delay) - this both establishes the
  period run_fixed_pass._existing_period() requires AND already satisfies
  the "no_piggy_bank" standard pass, so complete_card() only has to run
  the remaining 2 (infinite_balance, piggy_bank).
- complete_card() then runs whatever's still missing and promotes the
  card to visibility="catalog".

Notes: python_bridge/notes.py::add_note(), text prefixed with
COMMUNITY_NOTE_MARKER ("[Сет сообщества]", matches gui/static/app.js's
green-highlight convention already shipped) followed by author/date/
permalink/archive_source/description - per user request "К каждому сету
добавь в заметки ник автора/дату публикации... ссылки на сет/отчет в
архиве".

Usage:
    python scripts/pilot_community_sets.py [--n 15] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import traceback
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS_DIR)  # complete_card.py / run_fixed_pass.py live here, not a package

from python_bridge import config, notes, provenance, symbol_spec  # noqa: E402
from python_bridge.catalog.store import RunCatalog  # noqa: E402
from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402
from python_bridge.set_converter import SetSanityError, SetValueError, convert_file  # noqa: E402
from complete_card import complete_card  # noqa: E402

SETS_DIR = os.path.join(ROOT, "sets_tlap_2738")
MANIFEST_PATH = os.path.join(SETS_DIR, "_manifest.json")

READY_SYMBOLS = {
    "AUDNZD", "EURCAD", "EURGBP", "EURJPY", "EURUSD", "GBPUSD", "USDCAD", "USDJPY", "XAUUSD",
}

WINDOW_FROM = "2025-01-01"
WINDOW_TO = "2025-06-01"
GRACE_PERIOD_DAYS = 21  # matches run_one_trial's own grace_period_days below - a single source of
                        # truth so process_community_sets_batch.py's proactive gap-verification step
                        # checks the EXACT same [WINDOW_FROM, WINDOW_TO+GRACE_PERIOD_DAYS] window
                        # run_one_trial will actually touch, not a window that happens to look similar.

COMMUNITY_NOTE_MARKER = "[Сет сообщества]"

# EngineSettings field -> SupervisorConfig cfg-base name (without _buy/_sell).
_EA_FIELD_TO_CFG_BASE: dict[str, str] = {
    eng_field: cfg_base for cfg_base, eng_field in config.PER_SIDE_STATIC_FIELDS.items()
}
_EA_FIELD_TO_CFG_BASE.update({
    "grid_step": "grid_step_base_pips",
    "take_proffit": "take_proffit_base_pips",
    "multi_lots_factor": "multi_lots_factor_base",
    "mult_stop": "mult_stop_base",
    "max_lot": "max_lot_base",
})

# GLOBAL EngineSettings fields (task #62/#96 follow-up, 2026-07-18 - a real
# incident, not hypothetical: a probe script reusing this function tonight
# silently ran python with trade_end_hour=12/vol_candle_max_size=15
# (SupervisorConfig's own dataclass defaults) instead of a real .set's
# trade_end_hour=23/vol_candle_max_size=0, because this function only ever
# copied PER-SIDE fields - identical on both sides by the EA's own design
# (conv.long_settings and conv.short_settings carry the same value for
# each of these, see set_converter.py's _GLOBAL_FIELDS mapping), so reading
# them off long_settings alone is enough. SupervisorConfig field name ->
# EngineSettings attribute name (both sides read the same names here).
_GLOBAL_FIELD_NAMES = (
    "min_time_step", "vol_candle_max_size", "vol_stop_trade_timing",
    "candles_for_open_first_order", "candles_for_open_first_order_open_close",
    "candles_for_open_first_order_min_pips", "candles_for_open_first_order_max_pips",
    "revers_signal_to_open_first_order",
    "trade_start_day", "trade_start_hour", "trade_start_minute",
    "trade_end_day", "trade_end_hour", "trade_end_minute",
    "take_profit_control_noloss_fixpips",
    # task #105 follow-up (2026-07-18): MaxSpread/MaxSpreadStopTradingTimining
    # share their name between EngineSettings (conv.long_settings) and
    # SupervisorConfig, so they're safe to copy via this generic hasattr/
    # getattr loop like every other name above - see config.py's own
    # max_spread field docstring for why this was missing (only consumed
    # by static_engine_settings(), never the campaign path).
    "max_spread", "max_spread_stop_trading_timing",
    # task #105 field audit (2026-07-19): GapControl/MinLeverage share
    # their name between EngineSettings and SupervisorConfig too (gap_
    # control was already correctly applied by global_static_overrides(),
    # it just never got POPULATED from a real .set here; min_leverage is
    # a brand new SupervisorConfig field, see its own docstring).
    "gap_control", "min_leverage",
)


def build_supervisor_config_dict(conv) -> dict:
    """SupervisorConfig-shaped sparse dict from a SetConversion - see
    module docstring for the field-mapping reasoning.

    use_adx_gate/use_probe forced False AND vol_ratio_min/max forced 1.0
    (task #62/#96 follow-up, 2026-07-18): every one of this pipeline's
    cards is now built in genuine static/MT5-identical mode (user's
    explicit choice - "приведение к эталону" means the community author's
    literal .set, not a Nevod-adaptive variant of it). Recording the
    vol_ratio pin explicitly here (not just relying on run_one_trial's
    static_mode=True to bypass it at runtime) is what lets the catalog's
    own mt5_compatible check see these cards as genuinely compatible -
    see search_space.setka_incompatibility_reasons()."""
    cfg: dict = {"use_adx_gate": False, "use_probe": False,
                 "vol_ratio_min": 1.0, "vol_ratio_max": 1.0,
                 # OpenFirstOrderTF/VolCandleTF (task #105, 2026-07-19):
                 # SetConversion (not conv.long_settings) already parses
                 # these into candle_filter_tf_minutes/vol_candle_tf_minutes
                 # - both previously computed and then silently dropped on
                 # the floor, so every .set ran the candle filter and the
                 # vol-check's own candle-range on a hardcoded M1 regardless
                 # of its own declared timeframe (confirmed harmless for
                 # sets that happen to declare M1 - the common case - but a
                 # real, silent misbehavior for any other value).
                 "candle_filter_tf_minutes": conv.candle_filter_tf_minutes,
                 "vol_candle_tf_minutes": conv.vol_candle_tf_minutes,
                 # GapMaxStopOrders/GapMinDistanceFromMarket (task #105 field
                 # audit, 2026-07-19): SupervisorConfig's fields for these
                 # are named gap_max_stop_orders/gap_min_distance_from_market
                 # (NOT gap_max_order_stop/gap_min_pips_from_market, the
                 # EngineSettings/conv.long_settings names) - the generic
                 # hasattr/getattr loop below can't bridge a name change, so
                 # this needs an explicit copy, same as candle_filter_tf_
                 # minutes above. global_static_overrides() (config.py)
                 # already correctly maps these SupervisorConfig fields BACK
                 # onto EngineSettings' real names - only the .set-import
                 # direction was missing.
                 "gap_max_stop_orders": conv.long_settings.gap_max_order_stop,
                 "gap_min_distance_from_market": conv.long_settings.gap_min_pips_from_market,
                 # TradeSell/TradeBuy (task #105 field audit, 2026-07-19):
                 # top-level SetConversion fields (not conv.long_settings -
                 # there's no native EngineSettings equivalent; the closest
                 # concept, open_positions, is a separate supervisor-only
                 # remote-control field - see static_engine_settings()'s own
                 # comment for the full mapping). Previously parsed by
                 # set_converter.py and then never consumed anywhere in this
                 # pipeline - only scripts/verify_set.py's standalone script
                 # respected them.
                 "trade_sell": conv.trade_sell,
                 "trade_buy": conv.trade_buy}
    for name in _GLOBAL_FIELD_NAMES:
        if hasattr(conv.long_settings, name):
            v = getattr(conv.long_settings, name)
            if v is not None:
                cfg[name] = v
    for side_name, settings in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        for eng_field, cfg_base in _EA_FIELD_TO_CFG_BASE.items():
            if not hasattr(settings, eng_field):
                continue
            v = getattr(settings, eng_field)
            if v is not None:
                cfg[f"{cfg_base}_{side_name}"] = v
    # AccountGuards block (2026-07-20 fix): this builder read
    # conv.long_settings/short_settings + a few top-level fields but NEVER
    # conv.guards, so every account-level guard (CloseAllOrders_ByDrawdown
    # Money/Percent, StopTrade_ByDrawdown*, No1Order_ByDrawdownPercent,
    # BiteOrder) was silently dropped to SupervisorConfig's 0/off default.
    # A community set with a money/percent drawdown stop was then backtested
    # WITHOUT it - the engine implements the guard, only this import step
    # missed it - so python held losing baskets the real EA cuts and
    # systematically overstated profit. YEAR_VERIFY exposed it: python far
    # more optimistic than MT5 on exactly the 17/39 sets carrying a non-zero
    # CloseAllOrders_ByDrawdownMoney, parity where the threshold was never
    # reached (CADCHF 17000 on a $10k account). Every AccountGuards field
    # maps 1:1 onto a SupervisorConfig "guard_"+name.
    for gname, gfield in conv.guards.__dataclass_fields__.items():
        v = getattr(conv.guards, gname)
        if v == gfield.default:
            continue
        sc_name = f"guard_{gname}"
        if hasattr(config.SupervisorConfig, sc_name):
            cfg[sc_name] = v
    # CloseAllOrders_EveryDay (2026-07-20 fix, same class as the guards
    # above): EngineSettings stores the parsed daily-close as a
    # close_all_orders_daily_time (hour, minute) tuple, but SupervisorConfig
    # splits it into two scalar fields (config.py:502) and this builder
    # carried NEITHER - a set with a daily basket-close ran in python
    # without it (the engine implements it: gating.should_force_close_daily
    # / tick_core_fast._daily_close_idx). Name mismatch (tuple vs 2 scalars)
    # is exactly why the generic _GLOBAL_FIELD_NAMES loop can't bridge it,
    # like gap_max_stop_orders above.
    daily = getattr(conv.long_settings, "close_all_orders_daily_time", None)
    if daily:
        cfg["close_all_orders_daily_hour"] = daily[0]
        cfg["close_all_orders_daily_minute"] = daily[1]
    # IntraDay schedule windows (2026-07-20, same drop class): the converter
    # parses these into EngineSettings LIST fields (list of (sh,sm,eh,em)),
    # but SupervisorConfig holds them as per-slot scalars
    # (intraday_first_order_window{n}_*, config.intraday_first_order_windows()
    # reads them back) - so, like the guards/daily-close, the generic loops
    # never bridged the shape change and a set's intraday windows ran as OFF.
    # NB: the trade_pauses / new_position_pauses families still have NO
    # SupervisorConfig home at all (needs new fields) - tracked separately.
    for list_field, slot_base in (
            ("intraday_first_order_windows", "intraday_first_order_window"),
            ("intraday_stop_trade_windows", "intraday_stop_trade_window")):
        windows = getattr(conv.long_settings, list_field, None) or []
        for n, (sh, sm, eh, em) in enumerate(windows, start=1):
            if not hasattr(config.SupervisorConfig, f"{slot_base}{n}_start_hour"):
                break  # more windows than SupervisorConfig slots (10) - stop
            cfg[f"{slot_base}{n}_start_hour"] = sh
            cfg[f"{slot_base}{n}_start_minute"] = sm
            cfg[f"{slot_base}{n}_end_hour"] = eh
            cfg[f"{slot_base}{n}_end_minute"] = em
    # Absolute-datetime pause intervals (TradePause/NewPositionPause, 2026-07-20,
    # last members of the schedule family with no SupervisorConfig home before
    # today). conv.long_settings holds them as (np.datetime64, np.datetime64)
    # pairs; emit ISO-8601 strings so the campaign's plain json.dump(cfg)
    # doesn't choke on a numpy datetime (is_within_any_pause normalizes each
    # bound through pd.Timestamp, so the string form runs identically).
    for pause_field in ("trade_pauses", "new_position_pauses"):
        pauses = getattr(conv.long_settings, pause_field, None) or []
        if pauses:
            cfg[pause_field] = [[str(start), str(end)] for start, end in pauses]
    return cfg


def _catalog_dir(symbol: str) -> str:
    return os.path.join(ROOT, "run_catalog", f"{symbol}_community")


def _note_text(entry: dict) -> str:
    parts = [
        COMMUNITY_NOTE_MARKER,
        f"автор: {entry.get('author') or 'неизвестен'}",
        f"дата публикации: {entry.get('date') or 'неизвестна'}",
    ]
    if entry.get("permalink"):
        parts.append(f"тема/пост: {entry['permalink']}")
    if entry.get("archive_source"):
        parts.append(f"из архива: {entry['archive_source']}")
    if entry.get("description"):
        parts.append(f"описание автора: {entry['description']}")
    parts.append(f"файл: {entry['filename']}")
    return "\n".join(parts)


def pick_pilot(manifest: list[dict], n: int) -> list[dict]:
    """n entries, round-robin across READY_SYMBOLS for variety, restricted
    to symbol_confidence == "high" (accuracy matters more than speed here
    per the user's own framing - a pilot validating the PIPELINE doesn't
    need to also gamble on ambiguous symbol detection)."""
    by_symbol: dict[str, list[dict]] = {}
    for e in manifest:
        if e.get("symbol") in READY_SYMBOLS and e.get("symbol_confidence") == "high":
            by_symbol.setdefault(e["symbol"], []).append(e)
    for lst in by_symbol.values():
        random.Random(42).shuffle(lst)

    picked: list[dict] = []
    symbols = sorted(by_symbol)
    i = 0
    while len(picked) < n and symbols:
        sym = symbols[i % len(symbols)]
        if by_symbol[sym]:
            picked.append(by_symbol[sym].pop())
        else:
            symbols.remove(sym)
            continue
        i += 1
    return picked


def process_one(entry: dict, dry_run: bool) -> dict:
    """Returns a result dict: {filename, symbol, status, run_id?, error?}."""
    filename = entry["filename"]
    symbol = entry["symbol"]
    set_path = os.path.join(SETS_DIR, filename)

    try:
        conv = convert_file(set_path, strict=False)
    except (SetValueError, SetSanityError, ValueError) as e:
        return {"filename": filename, "symbol": symbol, "status": "convert_failed", "error": str(e)}

    cfg_dict = build_supervisor_config_dict(conv)

    if dry_run:
        return {"filename": filename, "symbol": symbol, "status": "dry_run_ok",
                "warnings": conv.warnings, "unknown": conv.unknown}

    catalog = RunCatalog(_catalog_dir(symbol))
    run_id = None
    try:
        # Duplicate-set guard (user request 2026-07-15): "каждый сет должен
        # быть уникален... отклонять с варнингом" - two community authors
        # (or the same one reposting) can easily produce byte-identical
        # SupervisorConfig dicts from different .set files; find_by_param_
        # hash() is this catalog's OWN existing dedup lookup (scoped to
        # this symbol's _community catalog, since each symbol gets its own
        # RunCatalog instance/registry - see _catalog_dir()), reused as-is
        # rather than re-implemented.
        existing = catalog.find_by_param_hash(cfg_dict)
        if existing:
            return {"filename": filename, "symbol": symbol, "status": "duplicate",
                    "error": f"config already in catalog as run_id(s) {existing} - skipped, not re-added"}

        try:
            spec = symbol_spec.load(symbol)
            broker = spec.broker_label()
        except Exception:  # noqa: BLE001 - broker label is metadata, never fatal to the pass itself
            broker = ""
        fingerprint = provenance.engine_fingerprint(engine="pilot-community-sets")

        run_id = catalog.create_run(
            symbol, "BS", cfg_dict, use_probe=False,
            broker=broker, provenance=fingerprint, visibility="catalog",
        )

        dt_from = datetime.strptime(WINDOW_FROM, "%Y-%m-%d")
        dt_to = datetime.strptime(WINDOW_TO, "%Y-%m-%d")
        result = run_one_trial(
            cfg_dict, symbol, dt_from, dt_to,
            reference_deposit=10000.0, grace_period_days=GRACE_PERIOD_DAYS,
            check_stop_out=True, truncate_at_stop_out=True,
            account_leverage=500, use_ledger_sweep=False,
            enable_swap=True, enable_commission=True,
            delay_min_ms=0, delay_max_ms=0,
            static_mode=True,
        )
        metrics = result["metrics"]
        if result.get("stop_out") is not None:
            metrics["stop_out"] = result["stop_out"]
        # T-073: кривые приезжают в result и раньше не переносились в карточку.
        if result.get("hourly_curves"):
            metrics["hourly_curves"] = result["hourly_curves"]
        catalog.add_test_result(
            run_id, engine="python", period=(WINDOW_FROM, WINDOW_TO),
            metrics=metrics, warnings=result.get("warnings"),
            deposit=10000.0, ledger_sweep=False,
            tick_cache_sha256=result.get("tick_cache_sha256"),
        )

        todo = complete_card(catalog, run_id, symbol)

        note_text = _note_text(entry)
        if conv.warnings:
            note_text += "\n\nпредупреждения конвертации: " + "; ".join(conv.warnings)
        notes.add_note(run_id, note_text)

        return {"filename": filename, "symbol": symbol, "status": "ok", "run_id": run_id,
                "extra_passes_run": len(todo)}
    except Exception as e:  # noqa: BLE001 - one bad set must not abort the batch
        # "битые прогоны удаляй" (user, 2026-07-15): a card created but never
        # reaching a complete/notated state is cruft, not a useful partial
        # record - remove it rather than leaving a half-formed entry in the
        # shared catalog.
        if run_id is not None:
            try:
                catalog.delete_run(run_id)
            except Exception:  # noqa: BLE001 - cleanup best-effort, don't mask the real error
                pass
        # Real architectural gap found live (2026-07-15, AUDUSD set
        # 103895_Alelel): a .set with balance-scaled lot sizing
        # (CurrencyForMinLot/CurrencyFor001Lot != 0, mapped to
        # EngineSettings.currency_for_min_lot) needs run_interleaved()'s
        # cross-side account context to size lots at all -
        # supervisor_worker.py's run_one_trial() (what this whole pipeline
        # uses) runs each side SEQUENTIALLY/independently instead (its own
        # comment: "not run_interleaved"), so tick_core.py refuses loudly
        # rather than silently mis-sizing. Zeroing the field out to dodge
        # this would silently trade a DIFFERENT strategy than the author
        # published - dishonest, not a fix. Flagged with its own status
        # instead of a generic run_failed so it's clearly "not supported by
        # this pipeline yet", not "broken" - a real follow-up (route these
        # through the slow interleaved engine, same as scripts/
        # verify_set.py) rather than something to retry blindly.
        if "needs the interleaved account context" in str(e):
            return {"filename": filename, "symbol": symbol, "status": "unsupported_interleaved_only",
                    "error": f"{e!r}"}
        return {"filename": filename, "symbol": symbol, "status": "run_failed",
                "error": f"{e!r}", "traceback": traceback.format_exc()}
    finally:
        catalog.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=15)
    ap.add_argument("--dry-run", action="store_true",
                     help="convert + build config only, no catalog/engine calls")
    args = ap.parse_args()

    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    pilot = pick_pilot(manifest, args.n)
    print(f"pilot batch: {len(pilot)} sets across "
          f"{sorted({e['symbol'] for e in pilot})}", flush=True)

    results = []
    for i, entry in enumerate(pilot, 1):
        print(f"[{i}/{len(pilot)}] {entry['symbol']}: {entry['filename']}", flush=True)
        r = process_one(entry, args.dry_run)
        results.append(r)
        if r["status"] == "ok":
            print(f"  OK run_id={r['run_id']} (+{r['extra_passes_run']} passes)", flush=True)
        else:
            print(f"  {r['status'].upper()}: {r.get('error')}", flush=True)

    ok = sum(1 for r in results if r["status"] in ("ok", "dry_run_ok"))
    print(f"\ndone: {ok}/{len(results)} succeeded", flush=True)
    for r in results:
        if r["status"] not in ("ok", "dry_run_ok"):
            print(f"  FAILED {r['filename']}: {r['status']} - {r.get('error')}", flush=True)

    out_path = os.path.join(SETS_DIR, "_pilot_result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"results written -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
