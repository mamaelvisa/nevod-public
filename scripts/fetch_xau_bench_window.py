# -*- coding: utf-8 -*-
"""Одноразовая закачка тикового окна бенчмарка XAUUSD (STATE: отложенный
бенчмарк): 2022-01-01..2025-04-01 (судимое окно 2022-2024 + 90 дней грейса),
затем npy-сайдкары для mmap-пути.

Чанк = 3 МЕСЯЦА: дефолтные 12 месяцев mt5_feed (калиброваны на EURUSD)
роняют САМ ТЕРМИНАЛ на XAUUSD - 'Terminal: Out of memory' (2026-07-10,
плотность тиков золота в разы выше). Каждый чанк ретраится отдельно
(первый запрос холодной истории отвечает 'Call failed', пока терминал
докачивает свою базу - зонд это уже показал)."""
import os
import sys
import time
from datetime import datetime

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import mt5_feed, tick_cache

SYMBOL = "XAUUSD"
DATE_FROM = datetime(2022, 1, 1)
DATE_TO = datetime(2025, 4, 1)
CHUNK_MONTHS = 3


def main() -> None:
    from dateutil.relativedelta import relativedelta

    t0 = time.time()
    path = tick_cache._cache_path(SYMBOL, DATE_FROM, DATE_TO, tick_cache._DEFAULT_CACHE_DIR)
    print(f"[fetch] {SYMBOL} {DATE_FROM:%Y-%m-%d}..{DATE_TO:%Y-%m-%d} -> {os.path.basename(path)}", flush=True)

    if not os.path.exists(path):
        mt5_feed.connect()
        try:
            chunks = []
            start = DATE_FROM
            while start < DATE_TO:
                end = min(start + relativedelta(months=CHUNK_MONTHS), DATE_TO)
                tc = time.time()
                df = mt5_feed.fetch_ticks_range(SYMBOL, start, end, chunk_months=CHUNK_MONTHS)
                print(f"[chunk] {start:%Y-%m}..{end:%Y-%m}: {len(df)} ticks in {time.time() - tc:.0f}s", flush=True)
                chunks.append(df)
                start = end
            df = pd.concat(chunks, ignore_index=True)
            del chunks
        finally:
            mt5_feed.shutdown()
        tmp = f"{path}.{os.getpid()}.tmp"
        df.to_parquet(tmp, index=False)
        os.replace(tmp, path)
        print(f"[fetch] {len(df)} ticks total in {time.time() - t0:.0f}s", flush=True)
        del df

    t1 = time.time()
    arrays = tick_cache.load_or_fetch_mmap(SYMBOL, DATE_FROM, DATE_TO, require_cache=True)
    times = arrays["time"].values
    print(f"[sidecars] {len(arrays)} ticks, {times[0]}..{times[-1]}, built in {time.time() - t1:.0f}s", flush=True)
    print(f"[done] total {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
