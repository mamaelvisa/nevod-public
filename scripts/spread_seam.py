# -*- coding: utf-8 -*-
"""Find SEAMS in a symbol's spread history - months where the cost of
trading jumps by a factor no market delivers.

    python -X utf8 scripts/spread_seam.py
    python -X utf8 scripts/spread_seam.py --symbols XAUUSD EURUSD --jump 2.5

WHY THIS MATTERS MORE THAN IT SOUNDS (found 2026-08-06, user's question
"the spread fell 8x - isn't that underrated?"):

Gold's median spread runs 0.17-0.27 through 2022 and then drops to
0.01-0.09 between January and February 2023 - eighteen-fold, in one month,
after seven months inside a narrow band. Markets do not do that. A flat
pre-period followed by a step is the signature of history stitched from
two sources, the earlier one carrying a reconstructed spread nobody ever
paid.

Consequences, in ascending order of seriousness:
  * every backtest crossing the seam overpays on the early segment, so its
    results are pessimistic and NOT comparable with later ones;
  * "edge decay" measured across a seam is partly a COST-regime change
    wearing the costume of market drift;
  * conclusions from spread-sensitive configurations are worth exactly as
    much as the spread data under them. A one-order/one-take-profit probe
    is almost pure spread economics - if it was measured across a seam,
    its verdict has to be re-earned on clean data.

So: know where your seams are BEFORE quoting a number measured across one.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tick_cache")
NAME = re.compile(r"^([A-Z0-9]{6})_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_")


def widest(symbols: list[str]) -> dict:
    best: dict = {}
    for p in glob.glob(os.path.join(CACHE, "*.parquet")):
        if p.endswith("_rates.parquet"):
            continue
        m = NAME.match(os.path.basename(p))
        if not m or (symbols and m.group(1) not in symbols):
            continue
        sym, size = m.group(1), os.path.getsize(p)
        if sym not in best or size > best[sym][1]:
            best[sym] = (p, size)
    return best


def monthly_spread(path: str, samples: int) -> pd.DataFrame:
    f = pq.ParquetFile(path)
    n = f.metadata.num_row_groups
    rows = []
    for i in range(0, n, max(1, n // max(samples, 1))):
        try:
            d = f.read_row_group(i, columns=["time", "bid", "ask"]).to_pandas()
        except Exception:      # noqa: BLE001
            continue
        mid = (d["bid"].values + d["ask"].values) / 2.0
        sp = d["ask"].values - d["bid"].values
        ok = mid > 0
        if ok.sum() < 1000:
            continue
        rows.append({"month": pd.Timestamp(d["time"].iloc[0]).strftime("%Y-%m"),
                     "abs": float(np.median(sp[ok])),
                     "pct": float(np.median(sp[ok]) / np.median(mid[ok]) * 100)})
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).groupby("month").median(numeric_only=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", nargs="*", default=[])
    ap.add_argument("--samples", type=int, default=60)
    ap.add_argument("--jump", type=float, default=2.5,
                    help="month-over-month ratio that counts as a seam")
    args = ap.parse_args()

    wins = widest(args.symbols)
    if not wins:
        sys.exit("нет подходящих окон в кэше")

    verdicts = []
    for sym, (path, _sz) in sorted(wins.items()):
        df = monthly_spread(path, args.samples)
        if len(df) < 6:
            print(f"{sym}: мало месяцев ({len(df)}) - пропуск")
            continue
        pct = df["pct"].values
        months = list(df.index)
        seams = []
        for i in range(1, len(pct)):
            if pct[i - 1] <= 0 or pct[i] <= 0:
                continue
            r = pct[i] / pct[i - 1]
            if r >= args.jump or r <= 1 / args.jump:
                seams.append((months[i], r, pct[i - 1], pct[i]))
        # the seam that matters is the BIG one with a stable run before it
        worst = max(seams, key=lambda s: max(s[1], 1 / s[1])) if seams else None
        verdicts.append((sym, months[0], months[-1], len(seams), worst))
        tag = ""
        if worst:
            factor = max(worst[1], 1 / worst[1])
            tag = (f"  крупнейший разрыв {worst[0]}: "
                   f"{worst[2]:.4f}% -> {worst[3]:.4f}% ({factor:.0f}x)")
        print(f"{sym}: месяцев {len(df)} ({months[0]}..{months[-1]}), "
              f"разрывов {len(seams)}{tag}", flush=True)

    big = [v for v in verdicts if v[4] and max(v[4][1], 1 / v[4][1]) >= 5]
    if big:
        print("\nШВЫ >5x - данные ДО них считать отдельным режимом издержек:")
        for sym, _a, _b, _n, w in sorted(big, key=lambda v: v[4][0]):
            print(f"  {sym:8} {w[0]}  {w[2]:.4f}% -> {w[3]:.4f}%")
        dates = [w[0] for *_x, w in big]
        common = max(set(dates), key=dates.count)
        if dates.count(common) > 1:
            print(f"\nОБЩАЯ ДАТА у {dates.count(common)} инструментов: {common}. "
                  f"Совпадение по нескольким символам - это смена ИСТОЧНИКА "
                  f"данных, а не рыночное событие.")
    else:
        print("\nшвов >5x не найдено")
    print("\nчитать: любой вывод, снятый на окне ЧЕРЕЗ шов, надо перепроверять "
          "на чистом сегменте - особенно если конфигурация чувствительна к "
          "спреду (один ордер + тейк это почти чистая экономика спреда).")


if __name__ == "__main__":
    main()
