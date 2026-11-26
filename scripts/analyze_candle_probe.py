# -*- coding: utf-8 -*-
"""Сравнение candle_probe_log.csv (реальный MT5-тестер, task #105 deep-dive)
с собственным bid-based running cummax/cummin python на ТЕХ ЖЕ тиках -
построчная проверка гипотезы "тестер MT5 берёт OHLC текущего бара из
отдельного, более грубого источника котировок".

  python scripts/analyze_candle_probe.py
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from python_bridge import tick_cache
from python_bridge.write_command import common_files_dir

SYMBOL = "GBPJPY"
CACHE_FROM = datetime(2025, 1, 1)
CACHE_TO = datetime(2025, 2, 1)
LOG_PATH = os.path.join(common_files_dir(), "candle_probe_log.csv")


def main() -> None:
    probe = pd.read_csv(LOG_PATH)
    probe["time"] = pd.to_datetime(probe["time_msc"], unit="ms")
    t0, t1 = probe["time"].min(), probe["time"].max()
    print(f"probe log: {len(probe)} rows, {t0} .. {t1}")

    ticks = tick_cache.load_or_fetch(SYMBOL, CACHE_FROM, CACHE_TO, require_cache=True)
    ticks = ticks[(ticks["time"] >= t0 - pd.Timedelta(minutes=2)) & (ticks["time"] <= t1)]
    ticks = ticks.reset_index(drop=True)
    print(f"tick_cache slice: {len(ticks)} ticks")

    bid = ticks["bid"].to_numpy()
    minute_id = ticks["time"].values.astype("datetime64[m]").astype(np.int64)
    s = pd.Series(bid)
    running_high = s.groupby(minute_id).cummax().to_numpy()
    running_low = s.groupby(minute_id).cummin().to_numpy()
    ref = pd.DataFrame({
        "time": ticks["time"].values,
        "ref_bid": bid,
        "ref_high0": running_high,
        "ref_low0": running_low,
    })

    # merge_asof: for each probe row (an MT5 OnTick timestamp with ms
    # precision), find the tick_cache row at-or-before it (last tick whose
    # price is already reflected in that OnTick call).
    probe_sorted = probe.sort_values("time")
    ref_sorted = ref.sort_values("time")
    merged = pd.merge_asof(probe_sorted, ref_sorted, on="time", direction="backward",
                            tolerance=pd.Timedelta(seconds=2))

    merged["d_high"] = (merged["high0"] - merged["ref_high0"]).round(6)
    merged["d_low"] = (merged["low0"] - merged["ref_low0"]).round(6)

    n = len(merged)
    n_high_match = (merged["d_high"].abs() < 1e-9).sum()
    n_low_match = (merged["d_low"].abs() < 1e-9).sum()
    print(f"\nrows compared: {n}")
    print(f"high0 exact match: {n_high_match} ({100*n_high_match/n:.1f}%)")
    print(f"low0  exact match: {n_low_match} ({100*n_low_match/n:.1f}%)")

    print("\nhigh0 diff value counts (top 10):")
    print(merged["d_high"].value_counts().head(10))
    print("\nlow0 diff value counts (top 10):")
    print(merged["d_low"].value_counts().head(10))

    mism = merged[(merged["d_high"].abs() > 1e-9) | (merged["d_low"].abs() > 1e-9)]
    print(f"\n{len(mism)} mismatched rows. First 30:")
    cols = ["time", "bid", "high0", "ref_high0", "d_high", "low0", "ref_low0", "d_low", "bars"]
    with pd.option_context("display.max_rows", 40, "display.width", 200):
        print(mism[cols].head(30))

    out_path = os.path.join(os.path.dirname(LOG_PATH), "candle_probe_merged.csv")
    merged.to_csv(out_path, index=False)
    print(f"\nfull merged table -> {out_path}")


if __name__ == "__main__":
    main()
