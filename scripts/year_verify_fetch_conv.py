# -*- coding: utf-8 -*-
"""Year-verify phase 1: fetch the missing conversion-pair tick years
(serial - parallel IPC fetches are the known thinning-risk pattern)."""
import sys
from datetime import datetime

sys.path.insert(0, r"<REPO>")
from python_bridge import mt5_feed, tick_cache  # noqa: E402

mt5_feed.connect()

PAIRS = ["AUDUSD", "USDCAD", "USDJPY"]
DATE_FROM = datetime(2024, 7, 1)
DATE_TO = datetime(2025, 7, 6)  # DATE_TO + grace

for sym in PAIRS:
    print(f"[fetch] {sym} {DATE_FROM:%Y-%m-%d}..{DATE_TO:%Y-%m-%d}", flush=True)
    df = tick_cache.load_or_fetch(sym, DATE_FROM, DATE_TO)
    print(f"[fetch] {sym}: {len(df)} ticks cached", flush=True)
print("all conversion pairs fetched", flush=True)
