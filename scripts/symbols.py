# -*- coding: utf-8 -*-
"""Broker symbol tools (task #20/#25):

    python scripts/symbols.py list [--filter FOREX]   - все тикеры брокера
    python scripts/symbols.py spec EURUSD             - спецификация тикера
    python scripts/symbols.py fetch XAUUSD 2025-01-01 2025-06-01 [--grace-days 90]
                                                      - докачать тики в кэш
                                                        (+ mmap-сайдкары)

list: mt5.symbols_get() - имя, путь группы, спред, digits, свопы,
tick_value. spec: подробная спецификация одного символа (то, что позже
ляжет в SymbolSpec #19). fetch: tick_cache.load_or_fetch - идемпотентно,
повторный вызов читает кэш.
"""
import argparse
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list")
    p_list.add_argument("--filter", default="", help="подстрока имени/группы (регистронезависимо)")
    p_spec = sub.add_parser("spec")
    p_spec.add_argument("symbol")
    p_fspec = sub.add_parser("fetch-spec", help="сохранить спецификацию в tick_cache/<символ>/spec.json (для движка и FARMNODE)")
    p_fspec.add_argument("symbol")
    p_fetch = sub.add_parser("fetch")
    p_fetch.add_argument("symbol")
    p_fetch.add_argument("date_from")
    p_fetch.add_argument("date_to")
    p_fetch.add_argument("--grace-days", type=int, default=90)
    args = ap.parse_args()

    from python_bridge import mt5_feed
    mt5_feed.connect()
    try:
        import MetaTrader5 as mt5
        if args.cmd == "list":
            flt = args.filter.lower()
            rows = [s for s in mt5.symbols_get()
                    if flt in s.name.lower() or flt in (s.path or "").lower()]
            print(f"{'symbol':<14}{'digits':>7}{'spread':>7}{'swapL':>8}{'swapS':>8}"
                  f"{'tick_val':>9}{'contract':>10}  path")
            for s in sorted(rows, key=lambda x: x.path or ""):
                print(f"{s.name:<14}{s.digits:>7}{s.spread:>7}{s.swap_long:>8.2f}{s.swap_short:>8.2f}"
                      f"{s.trade_tick_value:>9.3f}{s.trade_contract_size:>10.0f}  {s.path}")
            print(f"\n{len(rows)} symbols")
        elif args.cmd == "fetch-spec":
            from python_bridge import symbol_spec
            spec = symbol_spec.fetch_from_broker(args.symbol)
            print(f"saved tick_cache/{args.symbol}/spec.json: contract={spec.contract_size} "
                  f"digits={spec.digits} swap {spec.swap_long}/{spec.swap_short} "
                  f"tick_value={spec.tick_value} profit_ccy={spec.currency_profit}")
            print("NB: своп-ставки спеки — стартовая точка; перед бит-паритетом "
                  "решить их по реальному проходу (прецедент EURUSD: спека 2.5, тестер 2.85)")
            # T-023: движок считает своп ФОРМУЛОЙ ПУНКТОВ безусловно. Символ с
            # другим режимом даст правдоподобное и бессмысленное число, и
            # ничего не упадёт. Сказать это надо ЗДЕСЬ, в момент, когда символ
            # заводят, а не в документе, который прочитают потом.
            if spec.swap_mode != 1:
                print()
                print(f"!! ВНИМАНИЕ: swap_mode={spec.swap_mode}, а движок умеет "
                      f"только 1 (POINTS).")
                print("   Прогоны по этому символу НЕДОСТОВЕРНЫ по издержкам "
                      "до закрытия T-023.")
                print("   Подробности: ENGINE_PARITY.md §8.5; перепись кэша - "
                      "scripts/swap_mode_census.py --list")
        elif args.cmd == "spec":
            s = mt5.symbol_info(args.symbol)
            if s is None:
                raise SystemExit(f"{args.symbol}: not found (try list)")
            for k in ("name", "path", "digits", "point", "spread", "trade_contract_size",
                      "volume_min", "volume_step", "volume_max", "trade_stops_level",
                      "trade_freeze_level", "swap_mode", "swap_long", "swap_short",
                      "swap_rollover3days", "trade_tick_value", "trade_tick_size",
                      "currency_base", "currency_profit", "currency_margin"):
                print(f"  {k} = {getattr(s, k)}")
        else:  # fetch
            from python_bridge import tick_cache
            date_from = datetime.fromisoformat(args.date_from)
            date_to = datetime.fromisoformat(args.date_to) + timedelta(days=args.grace_days)
            mt5.symbol_select(args.symbol, True)  # ensure Market Watch visibility
            pip = tick_cache.load_pip_size(args.symbol)
            ticks = tick_cache.load_or_fetch(args.symbol, date_from, date_to)
            print(f"{args.symbol}: {len(ticks)} ticks cached "
                  f"({ticks['time'].iloc[0]} .. {ticks['time'].iloc[-1]}), pip={pip}")
            print("напоминание: для кампаний с FARMNODE прогнать sync_cache")
    finally:
        mt5_feed.shutdown()


if __name__ == "__main__":
    main()
