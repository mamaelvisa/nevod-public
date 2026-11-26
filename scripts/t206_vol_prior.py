# -*- coding: utf-8 -*-
"""T-206, Layer 1: does volatility BEFORE a deep basket opens say anything
about whether that basket will close at take-profit?

WHY THIS COMES FIRST. T-206 proposes delaying deep knees when volatility is
high. That is a farm experiment costing hours. But the whole idea rests on a
statistical claim that can be checked on cards already on disk: if failing
deep baskets do NOT open in measurably different volatility from succeeding
ones, the condition carries no information and no backtest arm can rescue it.
This is the same order the news work followed - profile first (Layer 1), pause
sweep second (Layer 2).

WHAT IS MEASURED. Every basket that reached DEEP knees is taken from the
catalog, split by how it ended (take-profit vs anything else), and labelled
with the volatility regime at its OPEN time. The regime is CAUSAL by
construction: the realized daily range over the LOOKBACK days BEFORE the open,
expressed as a percentile of that symbol's own history up to that day. Nothing
from the future enters.

THE READING, fixed in advance so the answer cannot be argued afterwards:
  * if the median prior-volatility percentile of FAILED deep baskets is close
    to that of successful ones, the lever is dead before it is built;
  * a separation worth building on has to show up as a monotone failure rate
    across percentile buckets, not as one hot bucket - one bucket out of five
    is what noise looks like when you go looking for it.

Usage:
    python -X utf8 scripts/t206_vol_prior.py
    python -X utf8 scripts/t206_vol_prior.py --symbols EURGBP,GBPJPY --deep 7
"""
import argparse
import glob
import io
import json
import os
import random
import statistics
import sys
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import adverse_runs          # noqa: E402
from python_bridge.catalog import cardfile      # noqa: E402  (T-231: cards may be .json.gz)

D_FROM = datetime(2022, 6, 1)
DEFAULT_SYMBOLS = ["EURGBP", "EURUSD", "EURCHF", "GBPCHF", "CADJPY"]


def daily_range_pct(symbol: str, d_to: datetime):
    """(days, range%) per day - the raw turbulence series for this symbol."""
    times, high, low = adverse_runs.load_minute_series(symbol, D_FROM, d_to)
    days = times.astype("datetime64[D]")
    keys = days.view("i8")
    starts = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
    d_high = np.maximum.reduceat(high, starts)
    d_low = np.minimum.reduceat(low, starts)
    return days[starts], (d_high - d_low) / ((d_high + d_low) / 2) * 100.0


def prior_percentile(day_list, rng, lookback: int):
    """For each day: percentile (0..100) of the mean range over the PRIOR
    `lookback` days, ranked against every earlier such value. Causal - day i
    uses days < i only, and is ranked against history that also ends before i.
    """
    n = len(rng)
    prior = np.full(n, np.nan)
    csum = np.concatenate([[0.0], np.cumsum(rng)])
    for i in range(lookback, n):
        prior[i] = (csum[i] - csum[i - lookback]) / lookback
    pct = np.full(n, np.nan)
    for i in range(lookback + 30, n):          # need history to rank against
        hist = prior[lookback:i]
        hist = hist[~np.isnan(hist)]
        if len(hist) < 30:
            continue
        pct[i] = 100.0 * (hist < prior[i]).sum() / len(hist)
    return pct


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    ap.add_argument("--deep", type=int, default=7)
    ap.add_argument("--lookback", type=int, default=5, help="дней в мере волатильности")
    ap.add_argument("--cards", type=int, default=250)
    ap.add_argument("--to", default="2026-07-15")
    ap.add_argument("--seed", type=int, default=206)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T206_vol_prior.txt"))
    a = ap.parse_args()
    random.seed(a.seed)
    d_to = datetime.strptime(a.to, "%Y-%m-%d")

    L = ["T-206 СЛОЙ 1: ГОВОРИТ ЛИ ВОЛАТИЛЬНОСТЬ ДО ОТКРЫТИЯ О СУДЬБЕ ГЛУБОКОЙ КОРЗИНЫ",
         "",
         "Мера ПРИЧИННАЯ по построению: средний дневной размах за %d дней ДО" % a.lookback,
         "открытия корзины, взятый как процентиль истории того же символа,",
         "заканчивающейся раньше этого дня. Ничего из будущего не входит.",
         "Глубокой считается корзина от %d колен." % a.deep,
         "",
         "%-8s %7s %8s %8s   %5s  %5s %6s"
         % ("символ", "глубок", "медиана", "медиана", "раз-", "дней", "дней"),
         "%-8s %7s %8s %8s   %5s  %5s %6s"
         % ("", "корзин", "у тейка", "у провала", "рыв", "всего", "с пров"),
         ]
    pooled = {"tp": [], "bad": []}
    buckets = {}
    for sym in [s for s in a.symbols.split(",") if s]:
        try:
            day_list, rng = daily_range_pct(sym, d_to)
        except Exception as e:                 # noqa: BLE001
            L.append("%-8s нет ленты (%s)" % (sym, type(e).__name__))
            continue
        pct = prior_percentile(day_list, rng, a.lookback)
        idx = {int(d): i for i, d in enumerate(day_list.view("i8"))}

        # cardfile.card_paths sees .json and .json.gz once each; the '*.json' glob reported a gzipped
        # catalog as "нет каталога" (rv-shared-4 H9, 30.09.2026)
        files = cardfile.card_paths(os.path.join(ROOT, "run_catalog", "V9_%s_CONS" % sym))
        if not files:
            L.append("%-8s нет каталога" % sym)
            continue
        random.shuffle(files)
        tp, bad = [], []
        sym_days, sym_bad_days = set(), set()
        for f in files[:a.cards]:
            try:
                d = cardfile.read_json(f)
            except (OSError, ValueError):
                continue
            for tr in (d.get("test_runs") or []):
                for c in (tr.get("cycles") or []):
                    lv, t = c.get("levels"), c.get("open_time")
                    if not isinstance(lv, int) or lv < a.deep or not isinstance(t, str):
                        continue
                    key = int(np.datetime64(t[:10], "D").view("i8"))
                    i = idx.get(key)
                    if i is None or np.isnan(pct[i]):
                        continue
                    (tp if c.get("close_reason") == "tp" else bad).append(float(pct[i]))
                    sym_days.add(t[:10])
                    if c.get("close_reason") != "tp":
                        sym_bad_days.add(t[:10])
                    b = min(4, int(pct[i] // 20))
                    e = buckets.setdefault(b, [0, 0, set(), set()])
                    e[0] += 1
                    e[2].add((sym, t[:10]))
                    if c.get("close_reason") != "tp":
                        e[1] += 1
                        e[3].add((sym, t[:10]))
        if not tp and not bad:
            L.append("%-8s нет глубоких корзин с покрытием" % sym)
            continue
        pooled["tp"] += tp
        pooled["bad"] += bad
        m_tp = statistics.median(tp) if tp else float("nan")
        m_bad = statistics.median(bad) if bad else float("nan")
        # ДНИ ПО СИМВОЛУ - ЭТО И ЕСТЬ ВЫБОРКА. Карточки одного каталога
        # торгуют одну ленту и валятся в одни и те же дни: 640 "наблюдений"
        # EURGBP оказались 44 днями, из них 7 плохих. Сравнивать медианы, не
        # видя этой колонки, значит спорить о числе, которого нет.
        L.append("%-8s %7d %8.1f %8.1f   %+5.1f  %5d %6d"
                 % (sym, len(tp) + len(bad), m_tp, m_bad, m_bad - m_tp,
                    len(sym_days), len(sym_bad_days)))

    L.append("")
    if pooled["tp"] and pooled["bad"]:
        mt = statistics.median(pooled["tp"])
        mb = statistics.median(pooled["bad"])
        L.append("ВСЕ СИМВОЛЫ ВМЕСТЕ: медиана процентиля у тейка %.1f, у провала %.1f, "
                 "разрыв %+.1f" % (mt, mb, mb - mt))
        L.append("глубоких корзин %d, из них провалов %d (%.1f процента)"
                 % (len(pooled["tp"]) + len(pooled["bad"]), len(pooled["bad"]),
                    100.0 * len(pooled["bad"]) / (len(pooled["tp"]) + len(pooled["bad"]))))
    L.append("")
    L.append("ДОЛЯ ПРОВАЛОВ ПО КОРЗИНАМ ПРОЦЕНТИЛЯ (монотонность важнее величины):")
    # КОЛОНКА РАЗЛИЧНЫХ ДАТ - ГЛАВНАЯ, А НЕ СПРАВОЧНАЯ. Карточки одного
    # каталога НЕ независимы: они торгуют одну и ту же ленту и проваливаются в
    # ОДНИ И ТЕ ЖЕ дни, поэтому один плохой день даёт десятки коррелированных
    # "наблюдений" и рисует любую долю. Первый прогон 04.09 дал 38.8 процента
    # провалов в корзине 20-40 при нулях в двух соседних - почерк скученности,
    # а не закономерности. Считать надо ДНИ, а не корзины.
    L.append("%-12s %8s %8s %8s %7s %7s"
             % ("процентиль", "корзин", "провалов", "доля", "дней", "дн.пров"))
    for b in sorted(buckets):
        n, nb, days, bad_days = buckets[b]
        L.append("%-12s %8d %8d %7.1f%% %7d %7d"
                 % ("%d-%d" % (b * 20, b * 20 + 20), n, nb,
                    100.0 * nb / n if n else 0.0, len(days), len(bad_days)))
    L.append("")
    L.append("ЧИТАТЬ ТАК: сперва смотреть КОЛОНКУ ДНЕЙ. Если провалы корзины")
    L.append("собраны с двух-трёх дат, доля в ней не значит ничего, сколько бы")
    L.append("корзин там ни лежало. Дальше: разрыв медиан около нуля И немонотонная доля провалов")
    L.append("значат, что условие не несёт информации - рычаг мёртв до постройки,")
    L.append("и прогоны на ферме тратить не на что. Монотонный рост доли провалов")
    L.append("по процентилю - основание строить руку задержки, и наклон этой")
    L.append("кривой сразу даёт порог, который иначе пришлось бы угадывать.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
