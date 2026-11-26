# -*- coding: utf-8 -*-
"""Fetch tick windows for the Старик MultiCur portfolio report (task
2026-07-11): EURJPY / USDJPY / EURCAD / USDCAD / EURGBP, 2025-01-01..
2025-08-30 (6-month judged window + grace), 3-month chunks (the 12-month
default crashed the terminal itself on dense symbols - 2026-07-10).
EURUSD and GBPUSD (conversion feed for EURGBP) are already cached.
Resumable per symbol: existing parquet is skipped."""
import os
import sys
import time
from datetime import datetime

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import mt5_feed, tick_cache

SYMBOLS = ["USDJPY", "EURJPY", "USDCAD", "EURCAD", "EURGBP"]
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 8, 30)
CHUNK_MONTHS = 3


def fetch_one(symbol: str) -> None:
    from dateutil.relativedelta import relativedelta

    t0 = time.time()
    path = tick_cache._cache_path(symbol, DATE_FROM, DATE_TO, tick_cache._DEFAULT_CACHE_DIR)
    if not os.path.exists(path):
        chunks = []
        start = DATE_FROM
        while start < DATE_TO:
            end = min(start + relativedelta(months=CHUNK_MONTHS), DATE_TO)
            tc = time.time()
            df = mt5_feed.fetch_ticks_range(symbol, start, end, chunk_months=CHUNK_MONTHS)
            print(f"[{symbol}] chunk {start:%Y-%m}..{end:%Y-%m}: {len(df)} ticks "
                  f"in {time.time() - tc:.0f}s", flush=True)
            chunks.append(df)
            start = end
        df = pd.concat(chunks, ignore_index=True)
        del chunks
        tmp = f"{path}.{os.getpid()}.tmp"
        df.to_parquet(tmp, index=False)
        os.replace(tmp, path)
        print(f"[{symbol}] {len(df)} ticks total in {time.time() - t0:.0f}s", flush=True)
        del df
    t1 = time.time()
    arrays = tick_cache.load_or_fetch_mmap(symbol, DATE_FROM, DATE_TO, require_cache=True)
    print(f"[{symbol}] sidecars: {len(arrays)} ticks, built in {time.time() - t1:.0f}s",
          flush=True)


def main() -> None:
    t0 = time.time()
    mt5_feed.connect()
    try:
        for symbol in SYMBOLS:
            fetch_one(symbol)
    finally:
        mt5_feed.shutdown()
    print(f"[done] all symbols in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
