# -*- coding: utf-8 -*-
"""Зонд своп-ставок тестера (2026-07-10): один ордер BUY-only (или
SELL-only) на неделю, без доливок/TP/гардов/фильтров. Профит прогона =
пипсы(вход->end-of-test) + комиссия + СВОП. Пипсы и вход берём из
агент-лога (deal-строки), комиссия считается, остаток = чистый своп;
ночи по календарю costs.swap_nights -> ставка пунктов/ночь.

Прецедент, зачем это нужно: EURUSD short по спеке 2.5, тестер начислял
2.85 (решено разложением реальных циклов 09.07). GBPUSD/XAUUSD ставки
из спеки не проверялись - гэпы волны −5.7% (GBPUSD) и систематика
смертельных XAUUSD указывают сюда.

  python scripts/probe_swap_rates.py SYMBOL buy|sell BASE_SET
"""
from __future__ import annotations

import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from python_bridge.engine.costs import swap_nights
from python_bridge.optimize_supervisor_config import run_backtest_pass
from python_bridge.set_converter import parse_set_file

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SECTION = re.compile(r"_(\d+)_(\d+)")

DATE_FROM = datetime(2025, 1, 6)
DATE_TO = datetime(2025, 1, 14)
AGENT_LOGS = [r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3000\logs",
              r"<MT5_TESTER_HOME>\Tester\Agent-127.0.0.1-3001\logs"]


def probe(symbol: str, side: str, base_set: str, contract: float, point: float,
          lot: float = 0.1) -> None:
    kv = parse_set_file(base_set)
    is_buy = side == "buy"
    over = {
        "TradeBuy": "1" if is_buy else "0",
        "TradeSell": "0" if is_buy else "1",
        "CandlesToOpen1Order": "0",
        "MaxSpread": "100000",
        "VolCandleMaxSize": "0",
        "MinTimeStep": "0",
        "GapControl": "0",
        "CloseAllOrders_ByDrawdownMoney": "0",
        "CloseAllOrders_ByDrawdownPercent": "0",
        "CloseAllOrders_ByProfitMoney": "0",
        "CloseAllOrders_ByProfitPercent": "0",
        "CloseAllOrders_ByDrawdown_StopTrade": "false",
        "StopTrade_ByDrawdownPercent": "0", "StopTrade_ByDrawdownPercent_Off": "0",
        "StopTrade_ByDrawdownMoney": "0", "StopTrade_ByDrawdownMoney_Off": "0",
        "No1Order_ByDrawdownPercent": "0", "No1Order_ByDrawdownPercent_Off": "0",
        "CloseAllOrders_EveryDay_Hour": "0", "CloseAllOrders_EveryDay_Minute": "0",
        "TakeProffitControlTiming": "0",
        # одна нога достигается гигантским шагом (MaxOpenOrders НЕ трогаем:
        # родная валидация требует GridLevel/MultStart <= MaxOpenOrders)
        "S_GridStep": "30000", "B_GridStep": "30000",
        "S_TakeProffit": "30000", "B_TakeProffit": "30000",
        "S_TakeProffitType": "0", "B_TakeProffitType": "0",
        "S_CalcLotType": "0", "B_CalcLotType": "0",
        "S_CurrencyForMinLot": "0", "B_CurrencyForMinLot": "0",
        "S_MinLot": f"{lot:.2f}", "B_MinLot": f"{lot:.2f}",
        "S_MaxLotCoef": "0", "B_MaxLotCoef": "0",
        "TradeStartDay": "0", "TradeEndDay": "6",
        "TradeStartHour": "0", "TradeStartMinute": "0",
        "TradeEndHour": "23", "TradeEndMinute": "59",
    }
    kv.update(over)
    lines = [f"{k}={v}" for k, v in kv.items() if not _SECTION.search(k) and k != "FinalGridDate"]
    lines.append("FinalGridDate=2099.01.01")
    lines.append("SupervisorReplayEnabled=false")

    result = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol=symbol, timeframe="H1",
        date_from=DATE_FROM, date_to=DATE_TO, replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=600, raw_tester_inputs="\n".join(lines),
    )
    profit = result["profit"]
    trades = result.get("trades")
    print(f"{symbol} {side}: profit={profit} trades={trades}")

    # агент-лог: открывающая сделка и end-of-test закрытие
    log = None
    for d in AGENT_LOGS:
        p = os.path.join(d, datetime.now().strftime("%Y%m%d") + ".log")
        if os.path.exists(p):
            log = p
    deal_re = re.compile(
        rf"Trades\t(\d{{4}}\.\d{{2}}\.\d{{2}} \d{{2}}:\d{{2}}:\d{{2}})\s+deal #\d+ (buy|sell) ([\d.]+) {symbol} at ([\d.]+) done")
    deals = []
    for line in open(log, encoding="utf-16", errors="replace"):
        m = deal_re.search(line)
        if m:
            deals.append((m.group(1), m.group(2), float(m.group(3)), float(m.group(4))))
    # последние 2 сделки этого зонда: вход своей стороной + закрытие встречной
    entry = next(d for d in reversed(deals) if d[1] == side)
    close = deals[-1] if deals[-1][1] != side else None
    if close is None:
        print("  !! закрытие не найдено"); return
    open_ts = datetime.strptime(entry[0], "%Y.%m.%d %H:%M:%S")
    close_ts = datetime.strptime(close[0], "%Y.%m.%d %H:%M:%S")
    pips = ((close[3] - entry[3]) if is_buy else (entry[3] - close[3])) * contract * entry[2]
    comm = -(entry[3] + close[3]) * contract * entry[2] * 0.001 / 100.0
    nights = swap_nights(open_ts, close_ts)
    swap = profit - pips - comm
    rate = swap / (entry[2] * nights * point * contract) if nights else float("nan")
    print(f"  вход {entry[0]} @{entry[3]} лот {entry[2]}; закрытие {close[0]} @{close[3]}")
    print(f"  пипсы={pips:+.2f} комиссия={comm:+.2f} ночей={nights}")
    print(f"  => своп={swap:+.2f}  СТАВКА={rate:+.3f} пунктов/ночь")


if __name__ == "__main__":
    sym, side, base = sys.argv[1], sys.argv[2], sys.argv[3]
    specs = {"GBPUSD": (100_000.0, 0.00001), "XAUUSD": (100.0, 0.01), "EURUSD": (100_000.0, 0.00001)}
    c, p = specs[sym]
    probe(sym, side, base, c, p)
