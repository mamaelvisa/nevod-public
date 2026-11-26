# -*- coding: utf-8 -*-
"""One-shot daytime repair package (2026-07-28): the overnight 2022-depth
backfills came back with EMPTY months (broker refused them during the bulk
fetches - it re-serves them fine on targeted daytime requests, proven by the
July repairs): AUDUSD/USDCAD/USDJPY 2024-11, GBPUSD/EURCAD 2025-05, plus
EURCHF 2023-04 THIN (37% density - not a hole, needs a month refetch+splice).

Empty months ARE month-scale interior holes to detect_gaps, so
repair_window_holes (with the 69fe3a5 covering-window fallback) handles
them; the thin EURCHF month is refetched explicitly and spliced via the
same splice_into_gap discipline (no exact-time dedupe, per the reconcile
lesson). Each repaired window is re-judged by _write_entry_atomic's fresh
quality; density verdicts re-checked at the end."""
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import mt5_feed, tick_cache  # noqa: E402


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


HOLE_REPAIRS = [
    ("AUDUSD", datetime(2022, 1, 1), datetime(2026, 7, 28)),
    ("USDCAD", datetime(2022, 1, 1), datetime(2026, 7, 28)),
    ("USDJPY", datetime(2022, 1, 1), datetime(2026, 7, 28)),
    ("GBPUSD", datetime(2022, 1, 1), datetime(2026, 7, 28)),
    ("EURCAD", datetime(2022, 1, 1), datetime(2026, 7, 28)),
]
THIN_REFETCH = [("EURCHF", datetime(2023, 4, 1), datetime(2023, 5, 1),
                 datetime(2022, 1, 1), datetime(2026, 7, 28))]


def main():
    mt5_feed.connect()
    try:
        for sym, dfrom, dto in HOLE_REPAIRS:
            log(f"--- {sym}: repair_window_holes {dfrom.date()}..{dto.date()}")
            try:
                rep = tick_cache.repair_window_holes(sym, dfrom, dto, progress_cb=log)
                log(f"{sym}: healed={len(rep['healed'])} still_open={len(rep['still_open'])} "
                    f"ticks {rep['ticks_before']:,} -> {rep['ticks_after']:,}")
            except Exception as e:  # noqa: BLE001
                log(f"{sym}: REPAIR FAILED {type(e).__name__}: {e}")

        for sym, mfrom, mto, wfrom, wto in THIN_REFETCH:
            log(f"--- {sym}: thin-month refetch {mfrom.date()}..{mto.date()}")
            try:
                import pandas as pd
                fresh = mt5_feed.fetch_ticks_range(sym, mfrom, mto, progress_cb=log)
                log(f"{sym}: month refetched, {len(fresh):,} ticks")
                path = tick_cache._cache_path(sym, wfrom, wto, tick_cache._DEFAULT_CACHE_DIR)
                if not os.path.exists(path):
                    path = tick_cache._find_covering_window(
                        sym, wfrom, wto, tick_cache.broker_cache_dir(tick_cache._DEFAULT_CACHE_DIR))
                df = pd.read_parquet(path)
                keep = df[(df["time"] < mfrom) | (df["time"] >= mto)]
                if len(fresh) > (len(df) - len(keep)):
                    merged = (pd.concat([keep, fresh[(fresh["time"] >= mfrom) & (fresh["time"] < mto)]],
                                        ignore_index=True)
                              .sort_values("time", kind="stable").reset_index(drop=True))
                    tick_cache._write_entry_atomic(path, merged, sym, wfrom, wto)
                    log(f"{sym}: window rewritten {len(df):,} -> {len(merged):,} rows")
                else:
                    log(f"{sym}: refetch NOT denser ({len(fresh):,} vs "
                        f"{len(df) - len(keep):,} existing) - window untouched")
            except Exception as e:  # noqa: BLE001
                log(f"{sym}: THIN REFETCH FAILED {type(e).__name__}: {e}")
    finally:
        mt5_feed.shutdown()

    log("--- density verdicts after repairs:")
    for sym, dfrom, dto in HOLE_REPAIRS + [(s, w1, w2) for s, _, _, w1, w2 in THIN_REFETCH]:
        try:
            dv = tick_cache.density_verdict(sym, dfrom, dto)
            log(f"{sym}: {dv.get('status')} worst {dv.get('worst_month')} {dv.get('worst_ratio')}")
        except Exception as e:  # noqa: BLE001
            log(f"{sym}: verdict err {e!r}")
    log("REPAIR PACKAGE DONE")


if __name__ == "__main__":
    main()
