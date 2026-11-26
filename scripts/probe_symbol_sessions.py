# -*- coding: utf-8 -*-
"""Fetch a symbol's QUOTE/TRADE sessions from the tester and write them into
the symbol's spec.json (task T82).

Why: the MetaTrader5 python package has no SymbolInfoSessionTrade
equivalent, so the trade schedule - the thing the tester enforces when it
answers [Market closed] - is unreachable from python. tools/session_probe/
session_probe.mq5 reads it inside a real tester pass and dumps it through
the standard result file; this script dispatches that pass and MERGES the
sessions into tick_cache/<SYMBOL>/spec.json, which symbol_spec.load()
refuses to serve without them (operator's order 13.08.2026: no session
spec -> no run).

The pass itself is tiny (two days, no trading), ~1 min per symbol.

    python -X utf8 scripts/probe_symbol_sessions.py XAUUSD
    python -X utf8 scripts/probe_symbol_sessions.py --all-cached
    python -X utf8 scripts/probe_symbol_sessions.py XAUUSD --show   # не писать
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import symbol_spec  # noqa: E402
from python_bridge.optimize_supervisor_config import run_backtest_pass  # noqa: E402

# A short, boring, definitely-cached window: the probe trades nothing, the
# pass only exists so the EA runs inside the tester where the session API
# answers for the tester's own enforcement.
PROBE_FROM = datetime(2025, 1, 6)
PROBE_TO = datetime(2025, 1, 8)


def probe(symbol: str) -> dict:
    seq = int(time.time())
    result = run_backtest_pass(
        seq, "session_probe", symbol, "H1", PROBE_FROM, PROBE_TO,
        replay_file_name="", raw_tester_inputs="",
        deposit=10000.0, leverage=500, model=4, timeout_sec=600,
    )
    if not isinstance(result, dict) or result.get("probe") != "sessions":
        raise SystemExit(f"{symbol}: зонд вернул не сессии: {str(result)[:200]}")
    if result.get("symbol") != symbol:
        raise SystemExit(f"{symbol}: зонд ответил про {result.get('symbol')!r}")
    return result


def to_minutes(day_sessions: list) -> list:
    """[[from_sec,to_sec],...] -> [[from_min,to_min],...] (to may be 1440)."""
    out = []
    for pair in day_sessions:
        f, t = int(pair[0]), int(pair[1])
        if t <= f:
            continue
        out.append([f // 60, min(t // 60, 1440)])
    return out


def merge_into_spec(symbol: str, result: dict) -> str:
    path = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    if not os.path.exists(path):
        raise SystemExit(f"{symbol}: нет spec.json ({path}) - сначала "
                         f"python scripts/symbols.py fetch-spec {symbol}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["sessions"] = {
        "server": result.get("server"),
        "probed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        # MT5 day enum: 0=Sunday .. 6=Saturday; minutes of server day
        "trade": {str(d): to_minutes(result["trade_sessions"][d]) for d in range(7)},
        "quote": {str(d): to_minutes(result["quote_sessions"][d]) for d in range(7)},
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def show(symbol: str, result: dict) -> None:
    days = ["Вс", "Пн", "Вт", "Ср", "Чт", "Пт", "Сб"]
    print(f"{symbol} ({result.get('server')}):")
    for d in range(7):
        tr = to_minutes(result["trade_sessions"][d])
        qt = to_minutes(result["quote_sessions"][d])
        fmt = lambda ss: ", ".join(f"{a//60:02d}:{a%60:02d}-{b//60:02d}:{b%60:02d}"
                                   for a, b in ss) or "закрыто"
        print(f"  {days[d]}  торговля: {fmt(tr):<28} котировки: {fmt(qt)}")


def main() -> int:
    ap = argparse.ArgumentParser(description="сессии символа из тестера в spec.json")
    ap.add_argument("symbols", nargs="*", help="символы")
    ap.add_argument("--all-cached", action="store_true",
                    help="все символы, у которых есть tick_cache/<S>/spec.json")
    ap.add_argument("--show", action="store_true", help="показать, не писать")
    # СИНТЕТИЧЕСКИЕ ЛЕНТЫ (XAUUSD.bsNN, .inv и прочие склейки): брокер их не
    # знает, опросить нечего. Расписание берётся у исходного символа - лента
    # состоит из ЕГО тиков. Оговорка, которую надо помнить: у склейки даты
    # фиктивные, поэтому окна сессий ложатся на выдуманные часы - ровно тот
    # же класс искажения, что уже задокументирован для свопов и недельного
    # окна (LAB_MANUAL, синтетический кэш). Согласованность лучше, чем
    # молчаливое отсутствие гейта на одном из двух путей.
    ap.add_argument("--inherit-from", metavar="ИСХОДНЫЙ",
                    help="не опрашивать, а взять сессии у другого символа "
                         "(для синтетических склеек)")
    a = ap.parse_args()

    if a.inherit_from:
        src = symbol_spec.load(a.inherit_from)
        if src.sessions is None:
            raise SystemExit(f"{a.inherit_from}: сам без сессий - сначала опросить его")
        donor = dict(src.sessions)
        donor["probed_at"] = (f"inherited from {a.inherit_from} @ "
                              f"{src.sessions.get('probed_at')}")
        for s in a.symbols:
            path = os.path.join(ROOT, "tick_cache", s, "spec.json")
            if not os.path.exists(path):
                print(f"  {s}: нет spec.json - пропускаю")
                continue
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            data["sessions"] = donor
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
            print(f"  {s} <- сессии {a.inherit_from}")
        return 0

    symbols = list(a.symbols)
    if a.all_cached:
        base = os.path.join(ROOT, "tick_cache")
        symbols += sorted(d for d in os.listdir(base)
                          if os.path.isfile(os.path.join(base, d, "spec.json"))
                          and d not in symbols)
    if not symbols:
        raise SystemExit("нет символов (позиционно или --all-cached)")

    for s in symbols:
        res = probe(s)
        show(s, res)
        if not a.show:
            print(f"  -> {merge_into_spec(s, res)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
