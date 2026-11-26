# -*- coding: utf-8 -*-
"""Диагностический зонд (task #105, deep-dive второго расходящегося цикла,
2026-07-18): запускает candle_probe.ex5 (см. candle_probe.mq5 в корне
проекта) реальным тестером на GBPJPY, чтобы построчно залогировать
CopyHigh/CopyLow(shift=0) формирующегося M1-бара на каждом тике -
проверка гипотезы "тестер MT5 берёт OHLC текущего бара из ОТДЕЛЬНОГО,
более грубого источника котировок, а не строит его вживую из реплеиных
тиков" (CORE_LOG.md, "DEEP-DIVE: second divergent cycle...").

  python scripts/dispatch_candle_probe.py
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from python_bridge.optimize_supervisor_config import run_backtest_pass
from python_bridge.write_command import common_files_dir

# Окно второго расходящегося SELL-цикла (open 2025-01-09 10:10, level 4
# divergence: real 194.514 @19:06:58, python read a clean 21-point candle
# at 19:06 - тот самый минутный бар). Немного шире с обеих сторон.
SYMBOL = "GBPJPY"
DATE_FROM = datetime(2025, 1, 9)
DATE_TO = datetime(2025, 1, 10)
LOG_WINDOW_START_MIN = 18 * 60 + 55   # 18:55
LOG_WINDOW_END_MIN = 19 * 60 + 15     # 19:15
LOG_FILE_NAME = "candle_probe_log.csv"


def main() -> None:
    result_csv = os.path.join(common_files_dir(), LOG_FILE_NAME)
    if os.path.exists(result_csv):
        os.remove(result_csv)

    raw_inputs = (
        f"LogWindowStartMin={LOG_WINDOW_START_MIN}\n"
        f"LogWindowEndMin={LOG_WINDOW_END_MIN}\n"
        f"LogFileName={LOG_FILE_NAME}\n"
    )

    result = run_backtest_pass(
        seq=int(time.time() * 1000),
        ea_name="candle_probe",
        symbol=SYMBOL,
        timeframe="M1",
        date_from=DATE_FROM,
        date_to=DATE_TO,
        replay_file_name="unused.jsonl",
        deposit=10000.0,
        currency="USD",
        leverage=500,
        model=4,
        timeout_sec=300,
        raw_tester_inputs=raw_inputs,
    )
    print("bridge result:", result)

    if os.path.exists(result_csv):
        with open(result_csv, encoding="cp1251", errors="replace") as f:
            lines = f.readlines()
        print(f"probe log: {len(lines)} lines -> {result_csv}")
        for l in lines[:5]:
            print("  ", l.rstrip())
        print("  ...")
        for l in lines[-5:]:
            print("  ", l.rstrip())
    else:
        print("!! probe log file not found:", result_csv)


if __name__ == "__main__":
    main()
