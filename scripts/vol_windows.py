# -*- coding: utf-8 -*-
"""Turn "volatility is high" into a SCHEDULE the engine already understands.

WHY THIS EXISTS. python_bridge/config.py carries `new_position_pauses` and
`trade_pauses` as plain lists of [start, end) intervals - the mechanism used
for news pauses. So a volatility-conditional pause needs NO engine change at
all: the condition is evaluated here, offline, and handed over as dates. That
matters because the engine-side alternative (a depth-aware gate in
_can_add_level) is five files deep and leaks through the gap-ladder path.

WHAT MAKES THIS HONEST. The condition is CAUSAL: a day is marked hot from the
volatility of the days BEFORE it, ranked against history that also ends before
it. The engine therefore never sees a decision that used its own future. The
same function backs the T-207 precursor screen, where high prior volatility
came out as the only candidate all eight symbols agreed on (2.16x more outlier
days above the 80th percentile, 0.70x below the 20th).

AND THE CONTROL COMES FROM THE SAME PLACE. `--random` emits intervals with the
IDENTICAL count and length, placed at random days. Without that arm a backtest
cannot tell "the condition carries information" from "we simply traded less" -
and that is the difference the whole experiment is about.

Usage:
    python -X utf8 scripts/vol_windows.py --symbol EURGBP --above 80
    python -X utf8 scripts/vol_windows.py --symbol EURGBP --above 80 --random 7
"""
import argparse
import io
import json
import os
import random
import sys
from datetime import datetime, timedelta

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import adverse_runs           # noqa: E402
from t206_vol_prior import prior_percentile      # noqa: E402

D_FROM = datetime(2022, 6, 1)


def hot_days(symbol: str, d_to: datetime, lookback: int, above: float,
             below: float | None, count: int | None = None):
    """Дни с признаком. `count` берёт N САМЫХ крайних вместо порога.

    ЗАЧЕМ COUNT. Порог по процентилю НЕ симметричен: против расширяющейся
    истории «выше 80-го» дало 45 дней из 1069 (4.2 процента), а «ниже 20-го» -
    467 (43.7). Сравнивать такие руки значит мерить не условие, а объём
    незаторгованного времени. С count все руки одного размера, и различает их
    ровно то, ЧТО за дни, а не сколько.
    """
    times, high, low = adverse_runs.load_minute_series(symbol, D_FROM, d_to)
    days = times.astype("datetime64[D]")
    keys = days.view("i8")
    starts = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
    day_list = days[starts]
    d_high = np.maximum.reduceat(high, starts)
    d_low = np.minimum.reduceat(low, starts)
    rng = (d_high - d_low) / ((d_high + d_low) / 2) * 100.0
    pct = prior_percentile(day_list, rng, lookback)
    ok = ~np.isnan(pct)
    if count is not None:
        idx = np.flatnonzero(ok)
        order = idx[np.argsort(pct[idx])]
        pick = order[:count] if below is not None else order[::-1][:count]
        mask = np.zeros(len(pct), dtype=bool)
        mask[pick] = True
    elif below is not None:
        mask = (pct < below) & ok
    else:
        mask = (pct > above) & ok
    return [str(d) for d in day_list[mask]], len(day_list)


def to_intervals(days):
    """Каждый горячий день - интервал [00:00 того дня, 00:00 следующего)."""
    out = []
    for d in days:
        a = datetime.strptime(d, "%Y-%m-%d")
        out.append([a.strftime("%Y-%m-%d 00:00"),
                    (a + timedelta(days=1)).strftime("%Y-%m-%d 00:00")])
    out.sort()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--lookback", type=int, default=5)
    ap.add_argument("--above", type=float, default=80.0)
    ap.add_argument("--below", type=float, default=None,
                    help="если задан, берутся ТИХИЕ дни ниже этого процентиля")
    ap.add_argument("--to", default="2026-07-15")
    ap.add_argument("--count", type=int, default=None,
                    help="взять N САМЫХ крайних дней вместо порога - так руки "
                         "получаются одного размера и сравнимы")
    ap.add_argument("--random", type=int, default=None, metavar="SEED",
                    help="контрольная рука: столько же дней, но случайных")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    d_to = datetime.strptime(a.to, "%Y-%m-%d")

    days, n_all = hot_days(a.symbol, d_to, a.lookback, a.above, a.below, a.count)
    if a.count is not None:
        tag = ("quiet" if a.below is not None else "hot") + "N%d" % a.count
    else:
        tag = "quiet%d" % a.below if a.below is not None else "hot%d" % a.above
    if a.random is not None:
        # ТА ЖЕ ЧАСТОТА, ДРУГИЕ ДНИ - это и есть нулевая рука.
        rnd = random.Random(a.random)
        _all, _ = hot_days(a.symbol, d_to, a.lookback, -1.0, None, None)
        pool = [d for d in _all]
        days = sorted(rnd.sample(pool, min(len(days), len(pool))))
        tag += "_rnd%d" % a.random

    iv = to_intervals(days)
    out = a.out or os.path.join(ROOT, "scratch", "vol_windows",
                                "%s_%s.json" % (a.symbol, tag))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(
        json.dumps({"symbol": a.symbol, "tag": tag, "lookback": a.lookback,
                    "above": a.above, "below": a.below, "to": a.to,
                    "days": len(days), "days_total": n_all,
                    "share_pct": round(100.0 * len(days) / n_all, 2) if n_all else 0.0,
                    "intervals": iv}, ensure_ascii=False, indent=1))
    print("%s %s: %d дней из %d (%.1f процента), интервалов %d -> %s"
          % (a.symbol, tag, len(days), n_all,
             100.0 * len(days) / n_all if n_all else 0.0, len(iv), out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
