# -*- coding: utf-8 -*-
"""Seed the tick-density registry from data already proven dense (2026-07-26).

The registry (tick_cache/density_registry.json) normally fills itself at every
genuine fresh broker download (mt5_feed.fetch_ticks_range hook). This one-time
seeder bootstraps it from the 2026-07-26 warm-up's ground truth so the gate is
armed IMMEDIATELY, without waiting for organic re-downloads:

  - the warm-up log carries the broker's true per-window totals for all 29
    campaign symbols (each a genuine fresh download);
  - a py cache entry whose own total matches that truth within 2% is
    PROVEN dense -> its per-full-month counts are trustworthy truth and are
    folded into the registry (max-semantics);
  - a thin entry (the 5 refetch targets) is skipped here - the refetch
    itself records truth through the fetch hook / its fresh parquet can be
    seeded by re-running this after it lands.

Idempotent (max-semantics), read-only w.r.t. tick data. Usage:
    python scripts/seed_density_registry.py
"""
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

from python_bridge import tick_cache  # noqa: E402

WARM_LOG = os.path.join(ROOT, "logs", "warm_terminal_bases.log")
D_FROM = datetime(2024, 7, 1)
D_TO = datetime(2025, 7, 6)
MATCH_TOL = 0.02


def main() -> int:
    truth = {}
    for line in open(WARM_LOG, encoding="utf-8", errors="replace"):
        m = re.search(r"\[\d+/\d+\] (\w+): OK ([\d,]+) ticks", line)
        if m:
            truth[m.group(1)] = int(m.group(2).replace(",", ""))
    if not truth:
        print("no warm-up truth found - nothing to seed")
        return 1
    seeded = skipped = 0
    for sym in sorted(truth):
        path = tick_cache._cache_path(sym, D_FROM, D_TO, tick_cache._DEFAULT_CACHE_DIR)
        if not (os.path.exists(path) and tick_cache._parquet_ok(path)):
            print(f"{sym:8s} no exact-window entry - skip")
            skipped += 1
            continue
        times = pd.read_parquet(path, columns=["time"])["time"].values
        ratio = len(times) / truth[sym]
        if abs(1 - ratio) > MATCH_TOL:
            print(f"{sym:8s} entry {len(times):,} vs truth {truth[sym]:,} "
                  f"(ratio {ratio:.3f}) - NOT proven dense, skip")
            skipped += 1
            continue
        n = tick_cache.record_density(sym, times, D_FROM, D_TO,
                                      source="seed_from_warmup_2026-07-26")
        print(f"{sym:8s} PROVEN dense (ratio {ratio:.3f}) - {n} month(s) recorded")
        seeded += 1
    print(f"\nseeded {seeded} symbol(s), skipped {skipped}; registry: "
          f"{tick_cache._density_registry_path()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
