# -*- coding: utf-8 -*-
"""Screen every cached instrument by the BARRIER: what share of a day's
travel one entry+exit costs.

    python -X utf8 scripts/barrier_screen.py
    python -X utf8 scripts/barrier_screen.py --groups 30 --min-days 200

barrier = median(spread) / median(daily range), both in % of price.

Why this and not "spread in pips": a grid lives off price moving BACK AND
FORTH inside the day. What matters is not the absolute cost of a round
trip but its cost RELATIVE to the movement available to pay for it. Pips
cannot compare a 5-digit FX pair with a 3-digit metal at all - that scale
made gold's spread read as "2500 -> 700" before this was fixed (T16).

Measured so far: XAUUSD 0.10%, EURUSD 0.18%, XAGUSD 0.71%. The whole
cached universe has never been screened - we trade the pairs we happen to
have, not the ones where the mechanics start from the best ground.

A LOW BARRIER IS NECESSARY, NOT SUFFICIENT. Gold has the best barrier of
the three and its kamikaze branch still loses at every cap and deposit
(T18). This ranks candidates and disqualifies the hopeless; it never
promises profit.

STABILITY MATTERS AS MUCH AS LEVEL: silver's barrier sat at 1.8-2.5% for
two straight quarters of 2025. A pair whose barrier triples for half a
year is not tradeable on a fixed geometry, whatever its median says.

Sampling: reads a spread of row groups rather than whole files - medians
converge long before the last tick, and a full read of 25 symbols would
fight the running campaigns for the same disk.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tick_cache")
NAME = re.compile(r"^([A-Z0-9]{6})_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_")


def widest() -> dict:
    """The widest cached window per symbol (the one a study would use)."""
    best: dict = {}
    for p in glob.glob(os.path.join(CACHE, "*.parquet")):
        if p.endswith("_rates.parquet"):
            continue
        m = NAME.match(os.path.basename(p))
        if not m:
            continue
        sym = m.group(1)
        days = (datetime.fromisoformat(m.group(3))
                - datetime.fromisoformat(m.group(2))).days
        if sym not in best or days > best[sym][1]:
            best[sym] = (p, days)
    return best


def measure(path: str, groups: int, min_days: int = 100) -> dict | str:
    """Measurement, or a STRING explaining why there is none.

    Returning a reason instead of None matters: the first version printed
    "мало данных" for every failure, so XAUUSD - 302M ticks across 289 row
    groups, plenty of data - looked identical to a symbol that genuinely
    has none (2026-08-06). A screen that cannot say WHY it dropped an
    instrument will quietly drop the best one.
    """
    f = pq.ParquetFile(path)
    n_rg = f.metadata.num_row_groups
    if not n_rg:
        return "нет групп строк"
    # ADAPTIVE: keep pulling groups until enough distinct days accumulate.
    # Tick density varies ~100x across instruments (a 1M-tick group is 9
    # days of gold but weeks of a thin cross), so a fixed group count
    # samples wildly different spans.
    frames, days_seen, read_err = [], 0, 0
    step = max(1, n_rg // max(groups, 1))
    for i in range(0, n_rg, step):
        try:
            t = f.read_row_group(i, columns=["time", "bid", "ask"]).to_pandas()
        except Exception:      # noqa: BLE001 - one bad group must not kill the row
            read_err += 1
            continue
        frames.append(t)
        days_seen += t["time"].dt.floor("D").nunique()
        if days_seen >= min_days * 1.5 and len(frames) >= groups:
            break
    if not frames:
        return f"ни одна группа не прочиталась ({read_err} ошибок)"
    df = pd.concat(frames, ignore_index=True)
    mid = (df["bid"].values + df["ask"].values) / 2.0
    spread = df["ask"].values - df["bid"].values
    ok = mid > 0
    if ok.sum() < 1000:
        return f"годных тиков {int(ok.sum())} - слишком мало"
    mid, spread = mid[ok], spread[ok]
    day = df["time"].values[ok].astype("datetime64[D]")
    s = pd.Series(mid)
    hi = s.groupby(day).max().values
    lo = s.groupby(day).min().values
    md = s.groupby(day).mean().values
    good = md > 0
    rng = (hi[good] - lo[good]) / md[good] * 100.0
    if len(rng) < 20:
        return f"дней с данными {len(rng)} - слишком мало"
    # per-quarter barrier, for the stability column
    q = pd.PeriodIndex(pd.to_datetime(df["time"].values[ok]), freq="Q")
    qb = []
    for _, idx in pd.Series(range(len(mid))).groupby(q).groups.items():
        idx = np.asarray(idx)
        if len(idx) < 5000:
            continue
        tq = spread[idx][spread[idx] > 0]
        if len(tq) < 500:
            continue        # quarter is almost all zero-spread - not usable
        sp_q = float(np.median(tq) / np.median(mid[idx]) * 100.0)
        d_q = day[idx]
        sq = pd.Series(mid[idx])
        h_, l_, m_ = (sq.groupby(d_q).max().values, sq.groupby(d_q).min().values,
                      sq.groupby(d_q).mean().values)
        g = m_ > 0
        if g.sum() < 5:
            continue
        r_q = float(np.median((h_[g] - l_[g]) / m_[g] * 100.0))
        if r_q > 0:
            qb.append(sp_q / r_q * 100.0)
    # ZERO-SPREAD TICKS ARE EXCLUDED FROM THE COST, EVERYWHERE. You cannot
    # trade at a zero spread - it is tick plumbing (one side updated and the
    # values coincided), not a quotable price. Leaving them in put EURUSD
    # top of the ranking at 0.00%: they are ~10% of ticks overall, and in a
    # thinly sampled recent quarter they can carry the median outright.
    # Excluding them also removes the matching ~10% optimism the engine
    # inherits by filling on such ticks (T23).
    tradeable = spread[spread > 0]
    if len(tradeable) < 500:
        return f"торгуемых котировок {len(tradeable)} - почти все нулевые"
    spread_pct = float(np.median(tradeable) / np.median(mid) * 100.0)
    range_pct = float(np.median(rng))
    # RECENT barrier, not just the lifetime one. Broker conditions moved a
    # lot over these windows - gold's spread fell 8x between 2022Q2 and
    # today - so a full-window median measures HISTORY while a deployment
    # decision needs the ground as it is now. The last two quarters are the
    # number to act on; the lifetime median is context.
    recent = float(np.median(qb[-2:])) if len(qb) >= 2 else (
        qb[-1] if qb else float("nan"))
    # ZERO-SPREAD TICKS: JUDGE BY CLUSTERING, NOT BY COUNT.
    # First attempt flagged anything above 2% zeros and threw out 16 of 28
    # instruments including EURUSD - the pairs this lab actually trades.
    # Looking instead of guessing showed two different phenomena:
    #   EURUSD  9.7% zeros, SCATTERED (median gap 3 ticks, 12% consecutive)
    #   EURJPY 39.9% zeros, CLUSTERED (83% consecutive, one solid block
    #           covering 10-14 Apr 2025)
    # A lone tick where bid == ask is ordinary tick plumbing - only one side
    # updated and the values coincided. A CONTIGUOUS RUN of them is a broken
    # stretch of history. So the discriminator is how they sit, not how many.
    zero = spread <= 0
    zero_share = float(zero.mean())
    consecutive = 0.0
    if zero.any():
        idx = np.flatnonzero(zero)
        consecutive = float((np.diff(idx) == 1).mean()) if len(idx) > 1 else 0.0
    return {"spread_pct": spread_pct, "range_pct": range_pct,
            "barrier": spread_pct / range_pct * 100.0,
            "recent": recent,
            "days": len(rng), "ticks": len(mid),
            "zero_share": zero_share, "zero_run": consecutive,
            "suspect": (spread_pct <= 0 or zero_share > 0.30
                        or (zero_share > 0.10 and consecutive > 0.50)),
            "q_worst": max(qb) if qb else float("nan"),
            "q_n": len(qb)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--groups", type=int, default=24,
                    help="row groups sampled per file (medians converge fast)")
    ap.add_argument("--min-days", type=int, default=100,
                    help="skip windows with fewer sampled days than this")
    args = ap.parse_args()

    wins = widest()
    if not wins:
        sys.exit(f"нет parquet в {CACHE}")
    print(f"инструментов в кэше: {len(wins)}, читаю по {args.groups} групп строк\n")
    rows, dropped = [], []
    for sym, (path, days) in sorted(wins.items()):
        try:
            r = measure(path, args.groups, args.min_days)
        except Exception as e:      # noqa: BLE001
            dropped.append((sym, f"не прочитался: {e!r}"))
            print(f"  {sym}: не прочитался ({e!r})", flush=True)
            continue
        if isinstance(r, str):
            dropped.append((sym, r))
            print(f"  {sym}: {r}", flush=True)
            continue
        if r["days"] < args.min_days:
            dropped.append((sym, f"дней {r['days']} < {args.min_days}"))
            print(f"  {sym}: дней {r['days']} < {args.min_days} - пропуск",
                  flush=True)
            continue
        r["symbol"] = sym
        r["window_days"] = days
        rows.append(r)
        flag = "  ПОДОЗРИТЕЛЬНО" if r["suspect"] else ""
        print(f"  {sym}: барьер {r['barrier']:.2f}%{flag}", flush=True)

    suspect = [r for r in rows if r["suspect"]]
    rows = [r for r in rows if not r["suspect"]]
    rows.sort(key=lambda x: (x["recent"] if x["recent"] == x["recent"]
                             else x["barrier"]))
    print("\nРЕЙТИНГ ПО СВЕЖЕМУ БАРЬЕРУ (ниже = дешевле единица возможности)")
    print(f"{'символ':8} {'свежий':>8} {'за окно':>8} {'худший кв':>10} "
          f"{'дневной ход':>12} {'спред,%цены':>12} {'дней':>6}")
    for r in rows:
        print(f"{r['symbol']:8} {r['recent']:7.2f}% {r['barrier']:7.2f}% "
              f"{r['q_worst']:9.2f}% {r['range_pct']:11.3f}% "
              f"{r['spread_pct']:11.4f}% {r['days']:6d}")

    if rows:
        best, worst = rows[0], rows[-1]
        print(f"\nлучший: {best['symbol']} ({best['recent']:.2f}%), "
              f"худший: {worst['symbol']} ({worst['recent']:.2f}%) - "
              f"разброс {worst['recent'] / best['recent']:.0f}x")
        print("«свежий» = медиана двух последних кварталов, «за окно» = за все "
              "годы. Расхождение между ними это НЕ шум, а изменившиеся условия "
              "брокера (у золота спред упал в 8 раз с 2022). Решение принимать "
              "по свежему; окно нужно, чтобы видеть, откуда пришли.")

    if suspect:
        print("\nИСКЛЮЧЕНЫ КАК ДЕФЕКТ ДАННЫХ (нулевые котировки идут СПЛОШНЫМ "
              "куском - это битый участок, а не дешёвая торговля):")
        for r in sorted(suspect, key=lambda x: x["symbol"]):
            print(f"  {r['symbol']:8} нулевых {r['zero_share'] * 100:.1f}%, "
                  f"из них подряд {r['zero_run'] * 100:.0f}%, "
                  f"спред {r['spread_pct']:.4f}% цены")
    if dropped:
        print("\nНЕ ИЗМЕРЕНЫ (с причиной - «мало данных» на всё подряд "
              "скрывало бы, что пропущен лучший инструмент):")
        for sym, why in dropped:
            print(f"  {sym:8} {why}")
    print("\nчитать: НИЗКИЙ БАРЬЕР НЕОБХОДИМ, НО НЕ ДОСТАТОЧЕН - у золота он "
          "лучший, а камикадзе-ветка убыточна при любом капе и депозите "
          "(Т18). Колонка «худший кв» дисквалифицирует не хуже среднего "
          "уровня: геометрия фиксирована, а барьер, утроившийся на полгода, "
          "съест её целиком (серебро, 2025H1).")


if __name__ == "__main__":
    main()
