# -*- coding: utf-8 -*-
"""Verify a real Setka .set file: convert it (python_bridge/set_converter),
run the interleaved python engines with the FULL native feature set (both
sides' own settings, candle filter, account guards) - and, unless --no-mt5,
dispatch a real MT5 tester pass with the .set's inputs passed VERBATIM as
[TesterInputs] (no supervisor replay, no neutralized filter). This is the
end-to-end fidelity check for tasks #9/#10.

Usage:
    python scripts/verify_set.py "<path to .set>" [--no-mt5]
        [--symbol EURUSD] [--from 2025-01-01] [--to 2025-06-01]
        [--grace-days 90] [--deposit 10000]

Non-EURUSD symbols need a cached spec + ticks first:
    python scripts/symbols.py fetch-spec XAUUSD
    python scripts/symbols.py fetch XAUUSD 2025-01-01 2025-06-01"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np

from python_bridge import symbol_spec, tick_cache
from python_bridge.basket_builder import conversion_rule_for_currency
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.portfolio import ConversionFeed, PortfolioLeg, run_portfolio
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.set_converter import convert_file, parse_set_file, _SECTION_KEY


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("set_path")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--no-mt5", action="store_true")
    ap.add_argument("--mt5-only", action="store_true",
                    help="skip the python side (reuse a previous run's number by eye)")
    ap.add_argument("--date-from", default="2025-01-01")
    ap.add_argument("--date-to", default="2025-06-01")
    ap.add_argument("--grace-days", type=int, default=90)
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--non-strict", action="store_true")
    ap.add_argument("--stop-out-level", type=float, default=50.0,
                    help="стоп-аут тестера, %% (margin_so_so; 0 = отключить модель)")
    ap.add_argument("--static-conversion", action="store_true",
                    help="не подключать конверсионные фиды (старый статичный "
                         "usd_per_unit_per_lot) - для A/B против полного режима")
    args = ap.parse_args()

    date_from = datetime.fromisoformat(args.date_from)
    date_to = datetime.fromisoformat(args.date_to)
    fetch_to = date_to + timedelta(days=args.grace_days)

    conv = convert_file(args.set_path, strict=not args.non_strict)
    print(f"set version: {conv.version}")
    for w in conv.warnings:
        print(f"  WARNING: {w}")

    # judged window semantics: FinalGridDate = date_to (only first orders
    # blocked past it), history runs through the grace period
    final = np.datetime64(date_to.isoformat())
    conv.short_settings.final_stop_trading = final
    conv.long_settings.final_stop_trading = final

    spec = symbol_spec.load(args.symbol)
    pip_size = tick_cache.load_pip_size(args.symbol)
    ticks = tick_cache.load_or_fetch(args.symbol, date_from, fetch_to)

    first_order_bars = None
    n_candles = conv.short_settings.candles_for_open_first_order
    if n_candles:
        tf = f"M{conv.candle_filter_tf_minutes}" if conv.candle_filter_tf_minutes < 60 \
            else f"H{conv.candle_filter_tf_minutes // 60}"
        lookback = date_from - timedelta(minutes=conv.candle_filter_tf_minutes * (n_candles + 400))
        # The broker terminal only serves ~recent M1 history (a 2025 request
        # came back with 1 bar), and the real tester synthesizes intraday
        # bars from ticks anyway - do the same: resample the tick BIDs into
        # the filter timeframe. Warmup note: the first n_candles minutes of
        # the window lack pre-history bars (the tester chart has some) -
        # negligible for a months-long comparison.
        import pandas as pd
        bar_time = ticks["time"].dt.floor(f"{conv.candle_filter_tf_minutes}min")
        agg = ticks.groupby(bar_time)["bid"].agg(["first", "max", "min", "last"])
        first_order_bars = pd.DataFrame({
            "time": agg.index.values,
            "open": agg["first"].to_numpy(),
            "high": agg["max"].to_numpy(),
            "low": agg["min"].to_numpy(),
            "close": agg["last"].to_numpy(),
        })
        print(f"candle filter ON ({n_candles} x {tf}): {len(first_order_bars)} bars "
              f"(resampled from ticks, tester-style)", flush=True)

    gates = GateTimers()

    # Full-fidelity money path (2026-07-19, task #105 item 2): for a
    # non-USD-quote symbol, run a SINGLE-LEG run_portfolio() with the
    # profit-currency ConversionFeed (+ separate margin-currency feed) so
    # every cycle's money converts at deal-time rates - the same verified
    # machinery as the MultiCur basket (ENGINE_PARITY §8.3). Falls back to
    # the static usd_per_unit_per_lot snapshot when the conversion pair's
    # ticks can't be loaded (warned, not silent) or on --static-conversion.
    rule = None
    if not args.static_conversion:
        rule = conversion_rule_for_currency(spec.currency_profit)
    conv_ticks = margin_ticks = margin_rule = None
    if rule is not None:
        try:
            conv_ticks = tick_cache.load_or_fetch(rule[0], date_from, fetch_to)
            margin_rule = conversion_rule_for_currency(spec.currency_margin)
            if margin_rule is not None:
                margin_ticks = tick_cache.load_or_fetch(margin_rule[0], date_from, fetch_to)
        except Exception as e:
            print(f"  WARNING: conversion feed unavailable ({e}) - falling back to the "
                  f"STATIC usd_per_unit_per_lot snapshot (money may drift with the "
                  f"profit-currency rate, see ENGINE_PARITY §8.1)")
            rule = conv_ticks = margin_ticks = margin_rule = None
    native_units = rule is not None
    contract = spec.contract_size if native_units else spec.usd_per_unit_per_lot

    def make(is_buy: bool) -> TickGridEngine:
        settings = conv.long_settings if is_buy else conv.short_settings
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            settings.open_first_order = False
            settings.open_positions = False
        extra = {} if args.symbol == "EURUSD" else {"point_size": spec.point}
        return TickGridEngine(
            settings, pip_size=pip_size, contract_size=contract,
            is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=500, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            first_order_bars=first_order_bars,
            margin_hedged=spec.margin_hedged or None,
            trade_closed_windows=symbol_spec.trade_closed_windows(spec), **extra,
        )

    closed_profit = open_float = 0.0
    if not args.mt5_only:
        short_eng, long_eng = make(False), make(True)
        t0 = time.time()
        if native_units:
            feed = ConversionFeed(ticks=conv_ticks, inverse=rule[1])
            margin_feed = (ConversionFeed(ticks=margin_ticks, inverse=margin_rule[1])
                           if margin_rule is not None else None)
            leg = PortfolioLeg(
                symbol=args.symbol, short_engine=short_eng, long_engine=long_eng,
                ticks=ticks, account_guards=conv.guards, conversion=feed,
                margin_conversion=margin_feed)
            print(f"money path: single-leg portfolio, feeds {rule[0]}"
                  f"{' + ' + margin_rule[0] if margin_rule else ''}")
            short_cycles, long_cycles = run_portfolio(
                [leg], deposit=args.deposit,
                stop_out_level_percent=args.stop_out_level or None)[0]
        else:
            short_cycles, long_cycles = run_interleaved(
                short_eng, long_eng, ticks, account_guards=conv.guards, deposit=args.deposit,
                stop_out_level_percent=args.stop_out_level or None)
        all_cycles = short_cycles + long_cycles
        closed = [c for c in all_cycles if c.closed]
        open_snap = [c for c in all_cycles if not c.closed]
        closed_profit = sum(c.profit for c in closed)
        if short_eng.stopped_out_at is not None:
            print(f"  СТОП-АУТ: тест терминирован {short_eng.stopped_out_at} (как реальный тестер)")
        open_float = sum(c.profit for c in open_snap)
        print(f"\nPY interleaved ({time.time() - t0:.0f}s): closed_cycles={len(closed)} "
              f"closed_profit={closed_profit:+.2f} open_floating={open_float:+.2f} "
              f"liquidation={closed_profit + open_float:+.2f}")
        print(f"  blocked flags at end: short(work={short_eng._is_block_work}) "
              f"long(work={long_eng._is_block_work})")

    if args.no_mt5:
        return

    from python_bridge.optimize_supervisor_config import run_backtest_pass

    kv = parse_set_file(args.set_path)
    lines = [f"{k}={v}" for k, v in kv.items()
             if not _SECTION_KEY.search(k) and k != "FinalGridDate"]
    lines.append(f"FinalGridDate={date_to.strftime('%Y.%m.%d')}")
    lines.append("SupervisorReplayEnabled=false")
    raw_inputs = "\n".join(lines)

    print("\ndispatching real MT5 pass (verbatim .set inputs, Model=4)...")
    result = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol=args.symbol, timeframe="H1",
        date_from=date_from, date_to=fetch_to, replay_file_name="unused.jsonl",
        deposit=args.deposit, currency="USD", leverage=500, model=4,
        timeout_sec=1200, raw_tester_inputs=raw_inputs,
    )
    print(f"REAL MT5 : {result}")
    mt5_profit = result.get("profit")
    if mt5_profit is not None and closed_profit + open_float:
        gap = (mt5_profit - (closed_profit + open_float)) / abs(closed_profit + open_float) * 100
        print(f"profit gap (py liquidation as base): {gap:+.2f}%")


if __name__ == "__main__":
    main()
