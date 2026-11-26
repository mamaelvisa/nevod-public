# -*- coding: utf-8 -*-
"""Диагностический зонд (task #105, определение точного тикового потока
тестера, 2026-07-19): запускает flea_probe.ex5 (см. flea_probe.mq5 в корне)
реальным Model=4 тестером на GBPJPY за ВЕСЬ январь 2025 и сохраняет:

  - Common\\Files\\flea_ticks.csv - каждый тик, который тестер подал в
    OnTick (time_msc,bid,ask) - эталонный поток для питон-движка;
  - Common\\Files\\flea_bars.csv - каждый ЗАКРЫТЫЙ M1-бар глазами
    CopyRates(shift=1) - точные входы свечного фильтра реального EA.

После пасса оба файла снапшотятся в scripts/_flea_probe_ticks.csv /
scripts/_flea_probe_bars.csv (следующий пасс перезапишет Common\\Files).

Parameterised 2026-07-22 (core #108 UPDATE 14): the same probe answers "do
the Tester's own M1 bars match ours" for ANY symbol/window, and that question
came back on AUDNZD - a one-point difference in a bar endpoint on 2024-07-01
decides that job's whole year. Snapshot names default to the symbol so a new
probe cannot silently overwrite the GBPJPY ground truth.

  python scripts/dispatch_flea_probe.py
  python scripts/dispatch_flea_probe.py --symbol AUDNZD --from 2024-07-01 --to 2024-07-02
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from python_bridge.optimize_supervisor_config import run_backtest_pass
from python_bridge.write_command import common_files_dir

SYMBOL = "GBPJPY"
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 2, 1)
TICK_FILE = "flea_ticks.csv"
BAR_FILE = "flea_bars.csv"
SNAP_DIR = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default=SYMBOL)
    ap.add_argument("--from", dest="date_from", default=DATE_FROM.strftime("%Y-%m-%d"))
    ap.add_argument("--to", dest="date_to", default=DATE_TO.strftime("%Y-%m-%d"))
    ap.add_argument("--first-shift", type=int, default=3,
                    help="the EA's merged-candle first_shift "
                         "(= CandlesToOpen1Order); the probe logs the size it "
                         "computes with these exact shifts, per closed bar")
    ap.add_argument("--end-shift", type=int, default=1)
    ap.add_argument("--tag", default=None,
                    help="snapshot suffix; defaults to the symbol (the GBPJPY "
                         "snapshots are ground truth for §3.0.1 - do not clobber)")
    args = ap.parse_args()

    symbol = args.symbol
    date_from = datetime.strptime(args.date_from, "%Y-%m-%d")
    date_to = datetime.strptime(args.date_to, "%Y-%m-%d")
    tag = args.tag or symbol
    snaps = {TICK_FILE: f"_flea_probe_ticks_{tag}.csv",
             BAR_FILE: f"_flea_probe_bars_{tag}.csv"}
    print(f"probe: {symbol} {date_from:%Y-%m-%d} -> {date_to:%Y-%m-%d}", flush=True)

    for name in (TICK_FILE, BAR_FILE):
        path = os.path.join(common_files_dir(), name)
        if os.path.exists(path):
            os.remove(path)

    # every input emitted explicitly - the tester panel inherits whatever a
    # pass omits (see the 2026-07-20 contamination fix in year_verify_campaign)
    raw_inputs = (
        f"TickFileName={TICK_FILE}\n"
        f"BarFileName={BAR_FILE}\n"
        f"MergedFirstShift={args.first_shift}\n"
        f"MergedEndShift={args.end_shift}\n"
    )

    result = run_backtest_pass(
        seq=int(time.time() * 1000),
        ea_name="flea_probe",
        symbol=symbol,
        timeframe="M1",
        date_from=date_from,
        date_to=date_to,
        replay_file_name="unused.jsonl",
        deposit=10000.0,
        currency="USD",
        leverage=500,
        model=4,
        timeout_sec=3600,
        raw_tester_inputs=raw_inputs,
    )
    print("bridge result:", result, flush=True)

    for name, snap in snaps.items():
        src = os.path.join(common_files_dir(), name)
        if os.path.exists(src):
            dst = os.path.join(SNAP_DIR, snap)
            shutil.copyfile(src, dst)
            print(f"snapshot: {dst} ({os.path.getsize(dst)} bytes)", flush=True)
        else:
            print(f"!! missing: {src}", flush=True)


if __name__ == "__main__":
    main()
