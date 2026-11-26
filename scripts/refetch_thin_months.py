# -*- coding: utf-8 -*-
"""Refetch-and-splice EVERY registry-thin month of a symbol's widest cached
window (2026-07-28: bulk 2022-depth backfills silently emptied MULTIPLE
months per symbol; worst-month reporting revealed them one at a time, so
repairs must run off the FULL census, not the worst). Census is computed
in-process: per-month parquet counts vs density_registry truth (<85%).

    python -X utf8 scripts/refetch_thin_months.py SYM1 [SYM2 ...] [--from 2022-01-01]

Needs the terminal (mt5_feed). Months whose fresh fetch is not denser than
the cache are left untouched and reported - a broker that will not serve a
month twice is a fact to record, not to hide."""
import argparse
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

from python_bridge import mt5_feed, tick_cache  # noqa: E402


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def thin_months(sym: str, w_from: datetime) -> list:
    reg = json.load(open(os.path.join("tick_cache", "density_registry.json"), encoding="utf-8"))
    w_to = tick_cache.cache_edge(sym, w_from)
    if w_to is None:
        return []
    path = tick_cache._cache_path(sym, w_from, w_to, tick_cache._DEFAULT_CACHE_DIR)
    if not os.path.exists(path):
        path = tick_cache._find_covering_window(
            sym, w_from, w_to, tick_cache.broker_cache_dir(tick_cache._DEFAULT_CACHE_DIR))
    t = pd.read_parquet(path, columns=["time"])["time"]
    per = t.groupby(t.dt.to_period("M")).size()
    out = []
    for mon, rec in (reg.get(sym) or {}).items():
        truth = (rec or {}).get("n") or 0
        have = int(per.get(pd.Period(mon, "M"), 0))
        if truth > 100000 and have / truth < 0.85:
            out.append(mon)
    return sorted(out)


def heal(sym: str, w_from: datetime) -> None:
    months = thin_months(sym, w_from)
    if not months:
        log(f"{sym}: тонких месяцев нет")
        return
    log(f"{sym}: тонкие месяцы {months}")
    w_to = tick_cache.cache_edge(sym, w_from)
    path = tick_cache._cache_path(sym, w_from, w_to, tick_cache._DEFAULT_CACHE_DIR)
    if not os.path.exists(path):
        path = tick_cache._find_covering_window(
            sym, w_from, w_to, tick_cache.broker_cache_dir(tick_cache._DEFAULT_CACHE_DIR))
    df = pd.read_parquet(path)
    changed = False
    for mon in months:
        p = pd.Period(mon, "M")
        mfrom, mto = p.start_time.to_pydatetime(), (p + 1).start_time.to_pydatetime()
        try:
            fresh = mt5_feed.fetch_ticks_range(sym, mfrom, mto, progress_cb=log)
        except Exception as e:  # noqa: BLE001
            log(f"{sym} {mon}: fetch FAILED {type(e).__name__}: {e}")
            continue
        month_fresh = fresh[(fresh["time"] >= mfrom) & (fresh["time"] < mto)]
        old = df[(df["time"] >= mfrom) & (df["time"] < mto)]
        log(f"{sym} {mon}: в кэше {len(old):,}, свежий {len(month_fresh):,}")
        if len(month_fresh) > len(old):
            df = pd.concat([df[(df["time"] < mfrom) | (df["time"] >= mto)], month_fresh],
                           ignore_index=True)
            changed = True
        else:
            log(f"{sym} {mon}: свежий НЕ плотнее - оставлен как есть")
    if changed:
        df = df.sort_values("time", kind="stable").reset_index(drop=True)
        tick_cache._write_entry_atomic(path, df, sym, w_from, w_to)
        log(f"{sym}: окно переписано, {len(df):,} тиков")
    dv = tick_cache.density_verdict(sym, w_from, w_to)
    log(f"{sym}: вердикт {dv.get('status')} worst {dv.get('worst_month')} {dv.get('worst_ratio')}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--from", dest="w_from", default="2022-01-01")
    args = ap.parse_args()
    w_from = datetime.strptime(args.w_from, "%Y-%m-%d")
    mt5_feed.connect()
    try:
        for sym in args.symbols:
            log(f"=== {sym} ===")
            try:
                heal(sym, w_from)
            except Exception as e:  # noqa: BLE001
                log(f"{sym}: HEAL FAILED {type(e).__name__}: {e}")
    finally:
        mt5_feed.shutdown()
    log("THIN REFETCH DONE")


if __name__ == "__main__":
    main()
