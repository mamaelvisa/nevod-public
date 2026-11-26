# -*- coding: utf-8 -*-
"""Second-pass repairs (2026-07-28): the '0% of broker truth' months are not
TIME holes - they hold a trickle of ticks, so detect_gaps/repair_window_holes
see nothing to heal (proven live: AUDUSD healed=0 with registry 0%). The cure
is the THIN treatment: refetch the whole month fresh and splice-replace it in
the 2022 window, exactly like EURCHF 2023-04 in pass one."""
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import mt5_feed, tick_cache  # noqa: E402


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


W_FROM = datetime(2022, 1, 1)
MONTHS = [
    ("AUDUSD", datetime(2024, 11, 1), datetime(2024, 12, 1)),
    ("USDCAD", datetime(2024, 11, 1), datetime(2024, 12, 1)),
    ("USDJPY", datetime(2024, 11, 1), datetime(2024, 12, 1)),
    ("GBPUSD", datetime(2025, 5, 1), datetime(2025, 6, 1)),
    ("EURCAD", datetime(2025, 5, 1), datetime(2025, 6, 1)),
    # pass-1's EURCHF leg died resolving the window: its backfill finished
    # BEFORE midnight so the window key ends 07-27, not the hardcoded 07-28.
    # Window ends are now resolved per symbol via cache_edge below.
    ("EURCHF", datetime(2023, 4, 1), datetime(2023, 5, 1)),
]


def main():
    import pandas as pd
    mt5_feed.connect()
    try:
        for sym, mfrom, mto in MONTHS:
            log(f"--- {sym}: месяц {mfrom.date()}..{mto.date()}")
            try:
                w_to = tick_cache.cache_edge(sym, W_FROM)
                if w_to is None:
                    log(f"{sym}: нет 2022-окна в кэше - пропуск"); continue
                fresh = mt5_feed.fetch_ticks_range(sym, mfrom, mto, progress_cb=log)
                path = tick_cache._cache_path(sym, W_FROM, w_to, tick_cache._DEFAULT_CACHE_DIR)
                if not os.path.exists(path):
                    path = tick_cache._find_covering_window(
                        sym, W_FROM, w_to, tick_cache.broker_cache_dir(tick_cache._DEFAULT_CACHE_DIR))
                if path is None:
                    log(f"{sym}: окно не разрешилось - пропуск"); continue
                df = pd.read_parquet(path)
                keep = df[(df["time"] < mfrom) | (df["time"] >= mto)]
                old_month = len(df) - len(keep)
                month_fresh = fresh[(fresh["time"] >= mfrom) & (fresh["time"] < mto)]
                log(f"{sym}: месяц в кэше {old_month:,} тиков, свежий {len(month_fresh):,}")
                if len(month_fresh) > old_month:
                    merged = (pd.concat([keep, month_fresh], ignore_index=True)
                              .sort_values("time", kind="stable").reset_index(drop=True))
                    tick_cache._write_entry_atomic(path, merged, sym, W_FROM, w_to)
                    log(f"{sym}: окно переписано {len(df):,} -> {len(merged):,}")
                else:
                    log(f"{sym}: свежий НЕ плотнее - оставляю как есть (брокер снова не отдал)")
            except Exception as e:  # noqa: BLE001
                log(f"{sym}: FAILED {type(e).__name__}: {e}")
    finally:
        mt5_feed.shutdown()

    log("--- вердикты плотности:")
    for sym, _, _ in MONTHS:
        try:
            dv = tick_cache.density_verdict(sym, W_FROM, tick_cache.cache_edge(sym, W_FROM) or W_FROM)
            log(f"{sym}: {dv.get('status')} worst {dv.get('worst_month')} {dv.get('worst_ratio')}")
        except Exception as e:  # noqa: BLE001
            log(f"{sym}: verdict err {e!r}")
    log("PASS2 DONE")


if __name__ == "__main__":
    main()
