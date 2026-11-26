# -*- coding: utf-8 -*-
"""Tick census: what tick density does the TESTER actually see for a
symbol/window (from the terminal's own .tkc base)? (2026-07-27, user:
'брокер пере-отдаёт тоньше - может псевдоботом попробовать какое будет
качество?')

Runs tick_census.ex5 (no-op EA counting OnTick per calendar month) via
tester_control, then prints each month next to:
  - the density registry's broker-truth floor (max ever seen),
  - the py cache's own per-month counts for the same window.

Interpretation: census ~= py fresh thin re-serve  => the broker genuinely
serves less now and the TESTER eats the same thin feed - a fuller legacy
py file is BETTER history than a fresh MT5 run would use. census ~= full
registry truth => the thinness is on our fetch path only. Model=4
synthesizes ticks where real ones are absent - check the pass's OOS
coverage before trusting a suspiciously HIGH month.

Usage: python scripts/probe_tick_census.py USDCAD [--from 2024-07-01 --to 2025-07-01]
"""
import argparse
import os
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402
from python_bridge.optimize_supervisor_config import run_backtest_pass  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol")
    ap.add_argument("--date-from", default="2024-07-01")
    ap.add_argument("--date-to", default="2025-07-01")
    a = ap.parse_args()
    d1 = datetime.strptime(a.date_from, "%Y-%m-%d")
    d2 = datetime.strptime(a.date_to, "%Y-%m-%d")

    result = run_backtest_pass(
        seq=int(time.time()), ea_name="tick_census", symbol=a.symbol, timeframe="H1",
        date_from=d1, date_to=d2, replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=1800, raw_tester_inputs="",
    )
    months = result.get("months") or {}
    if not months:
        print(f"no census months in result: {result}")
        return 1

    registry = tick_cache.load_density_registry().get(a.symbol, {})

    # py cache per-month counts for the same window (widest covering entry)
    py_counts = {}
    try:
        df = tick_cache.load_or_fetch(a.symbol, d1, d2, require_cache=True)
        m_keys = df["time"].values.astype("datetime64[M]")
        uniq, cnt = np.unique(m_keys, return_counts=True)
        py_counts = {str(u): int(c) for u, c in zip(uniq, cnt)}
    except Exception as e:  # noqa: BLE001
        print(f"[census] py cache side unavailable: {e}")

    print(f"\n=== {a.symbol} tick census {a.date_from}..{a.date_to} "
          f"(tester .tkc view; dup_bid={result.get('dup_bid')}) ===")
    print(f"{'month':<9}{'tester':>12}{'py cache':>12}{'registry':>12}{'test/reg':>9}{'py/reg':>8}")
    for mkey in sorted(months):
        t = months[mkey]
        p = py_counts.get(mkey)
        r = (registry.get(mkey) or {}).get("n")
        tr = f"{t / r:.0%}" if r else "-"
        pr = f"{(p or 0) / r:.0%}" if (r and p) else "-"
        print(f"{mkey:<9}{t:>12,}{(p if p is not None else 0):>12,}{(r if r else 0):>12,}{tr:>9}{pr:>8}")
    cov = result.get("tick_coverage")
    if cov and not cov.get("ok"):
        print(f"[census] ВНИМАНИЕ: часть окна на синтетике (OOS): {cov.get('absent_minutes')} мин, "
              f"целых дней {cov.get('absent_whole_days')} - завышает счётчик этих месяцев")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
