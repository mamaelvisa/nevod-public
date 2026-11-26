# -*- coding: utf-8 -*-
"""Heal a full window's hole from a SIDE window that already covers it
(2026-08-04): the Denya preflight refused USDJPY 2022-06..2026-07 over a
2184h hole 2026-03-31..2026-07-01, while USDJPY_2026-03-15..2026-08-04 -
fetched the same morning - holds 9.2M ticks across exactly that stretch.
tick_manager.backfill_history had built the side window instead of
extending the full one, so a fresh refetch never closed the hole.

Uses tick_cache.splice_into_gap (the ONLY sanctioned merge path: strictly
inside the gap, resolution-aware, no exact-time dedupe) and rewrites the
full window + its quality file; mmap sidecars are dropped so they rebuild.

  python -X utf8 scripts/splice_side_windows.py USDJPY [--apply]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "tick_cache")

from python_bridge import tick_cache  # noqa: E402


def blocking_gaps(qpath: str):
    q = json.load(open(qpath, encoding="utf-8"))
    out = []
    for g in q.get("gaps") or []:
        h = g.get("duration_hours") or 0
        if h > (120.0 if g.get("holiday") else 48.0):
            out.append(g)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("symbol")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    sym = args.symbol

    fulls = sorted(glob.glob(os.path.join(CACHE, f"{sym}_2022-*.parquet")))
    if not fulls:
        sys.exit(f"{sym}: нет полного окна с 2022")
    full = fulls[-1]
    qpath = full + ".quality.json"
    gaps = blocking_gaps(qpath) if os.path.exists(qpath) else []
    if not gaps:
        print(f"{sym}: блокирующих дыр нет")
        return

    sides = [p for p in glob.glob(os.path.join(CACHE, f"{sym}_20*.parquet"))
             if p != full]
    if not sides:
        sys.exit(f"{sym}: нет боковых окон-доноров")

    df = pd.read_parquet(full)
    before_rows = len(df)
    print(f"{sym}: полное окно {len(df):,} тиков, блокирующих дыр {len(gaps)}")
    total_added = 0
    for g in gaps:
        gs, ge = pd.Timestamp(g["start"]), pd.Timestamp(g["end"])
        got = None
        for sp in sides:
            s = pd.read_parquet(sp)
            inside = s[(s["time"] > gs) & (s["time"] < ge)]
            if len(inside) > (0 if got is None else len(got)):
                got, src = inside, sp
        if got is None or got.empty:
            print(f"  дыра {gs.date()}..{ge.date()} ({g['duration_hours']:.0f}ч): "
                  f"донора НЕТ - остаётся")
            continue
        print(f"  дыра {gs.date()}..{ge.date()} ({g['duration_hours']:.0f}ч): "
              f"+{len(got):,} тиков из {os.path.basename(src)[:40]}")
        total_added += len(got)
        if args.apply:
            # splice_into_gap FILTERS the DONOR frame down to the rows that
            # legally belong inside the gap - it does NOT merge. Feeding it
            # the concatenation of full+donor returns only those interior
            # rows, i.e. it DESTROYS the full window (learned the hard way
            # 2026-08-04: 88.2M -> 5.6M ticks, restored by refetch).
            fill = tick_cache.splice_into_gap(got, gs, ge, second_base=False)
            df = pd.concat([df, fill], ignore_index=True)
    if not args.apply:
        print(f"  ИТОГО доступно к вливанию: {total_added:,} тиков (--apply)")
        return
    df = df.sort_values("time", kind="stable").reset_index(drop=True)
    # SAFETY RAIL: a heal may only ADD rows. Any shrink means the merge
    # logic mis-fired - refuse to write (the 2026-08-04 destruction would
    # have been caught here).
    if len(df) < before_rows:
        sys.exit(f"ОТКАЗ: строк стало МЕНЬШЕ ({before_rows:,} -> {len(df):,}) "
                 f"- лечение не может уменьшать файл, запись отменена")
    tmp = full + ".splice.tmp"
    df.to_parquet(tmp, index=False)
    os.replace(tmp, full)
    for side in glob.glob(full + ".*"):
        if side.endswith((".npy", ".sha256")):
            os.remove(side)          # sidecars rebuild on next load
    # rewrite the quality report from the healed frame, exactly the way
    # the cache writer does it (detect_gaps -> _quality_from_gaps)
    base = os.path.basename(full).split("_")
    d_from, d_to = pd.Timestamp(base[1]), pd.Timestamp(base[2])
    gaps2 = tick_cache.detect_gaps(df["time"].values)
    tick_cache._write_quality(
        full, tick_cache._quality_from_gaps(sym, gaps2, d_from, d_to))
    print(f"  ЗАПИСАНО: {len(df):,} тиков; сайдкары удалены (пересоберутся)")
    print("  ПРОВЕРЬ: python -X utf8 scripts/gap_inventory.py " + sym)


if __name__ == "__main__":
    main()
