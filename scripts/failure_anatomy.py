# -*- coding: utf-8 -*-
"""Anatomy of the deep-basket FAILURE: is the risk in TIME, in DEPTH, or in
the SIDE - and which of the three does a config actually control?

WHY THIS QUESTION AND NOT ANOTHER. The 03-04.09 measurements say winners and
losers are indistinguishable on shallow baskets and differ only in the deep
bucket - and there mostly in the SIZE of the rare failure (-916 vs -2770 per
failed basket), far less in its rate (2.5 vs 8.5 percent). Every lever tested
so far tried to predict WHEN a failure comes (calendar, volatility, weekday)
and came out weak. Nobody asked what makes a failure EXPENSIVE. Failure size is
a property of the configuration, not of the market, so it should be
controllable - if we can see what it depends on.

THREE CUTS OF THE SAME CYCLES, each with the base rate beside it:
  * by LIFETIME of the basket (hours open) - if failure rate climbs with age
    faster than with depth, the lever is an age exit, not a depth cap, and it
    keeps the fast deep winners that carry 60 percent of the money;
  * by SIDE - if failures sit on one side, asymmetric lot sizing cuts failure
    size without touching take-profit frequency;
  * by DEPTH - the reference cut, already known to matter.

DISCIPLINE CARRIED OVER FROM THE NIGHT: every bucket prints the number of
DISTINCT calendar days its failures came from. Cards of one catalog trade one
tape and fail on the same days; a thousand "observations" can be four days.

Usage:
    python -X utf8 scripts/failure_anatomy.py
    python -X utf8 scripts/failure_anatomy.py --symbols EURGBP,GBPJPY --deep 7
"""
import argparse
import glob
import io
import json
import os
import random
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYMS = ["EURGBP", "EURCHF", "EURCAD", "EURUSD", "GBPJPY", "AUDCAD", "CADCHF", "USDCAD"]

LIFE_EDGES = [(0, 24, "<1д"), (24, 72, "1-3д"), (72, 168, "3-7д"),
              (168, 336, "1-2нед"), (336, 720, "2-4нед"), (720, 1e9, ">4нед")]


def life_bucket(h):
    for lo, hi, name in LIFE_EDGES:
        if lo <= h < hi:
            return name
    return ">4нед"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(SYMS))
    ap.add_argument("--deep", type=int, default=7)
    ap.add_argument("--cards", type=int, default=200)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "failure_anatomy.txt"))
    a = ap.parse_args()
    random.seed(a.seed)

    # агрегаты: ключ -> [n, n_bad, sum_bad, days_all, days_bad]
    def fresh():
        return defaultdict(lambda: [0, 0, 0.0, set(), set()])
    by_life, by_side, by_depth = fresh(), fresh(), fresh()
    by_life_deep = fresh()           # возраст ТОЛЬКО среди глубоких
    side_by_sym = {}                 # символ -> {side: [n, bad]}
    n_cards = 0
    for sym in [s for s in a.symbols.split(",") if s]:
        files = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "V9_%s_CONS" % sym, "*.json")))
        random.shuffle(files)
        side_by_sym[sym] = defaultdict(lambda: [0, 0])
        for f in files[:a.cards]:
            try:
                d = json.load(io.open(f, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            runs = d.get("test_runs") or []
            if not runs:
                continue
            n_cards += 1
            for c in (runs[0].get("cycles") or []):
                lv, pr, t = c.get("levels"), c.get("profit"), c.get("open_time")
                h, side = c.get("lifetime_hours"), c.get("direction")
                if not isinstance(lv, int) or not isinstance(pr, (int, float)) \
                        or not isinstance(t, str) or not isinstance(h, (int, float)):
                    continue
                bad = c.get("close_reason") != "tp"
                day = (sym, t[:10])

                def put(agg, key):
                    e = agg[key]
                    e[0] += 1
                    e[3].add(day)
                    if bad:
                        e[1] += 1
                        e[2] += pr
                        e[4].add(day)

                put(by_life, life_bucket(h))
                dk = str(lv) if lv < a.deep else "%d+" % a.deep
                put(by_depth, dk)
                sname = {1: "buy", -1: "sell"}.get(side, str(side))
                put(by_side, sname)
                s = side_by_sym[sym][sname]
                s[0] += 1
                s[1] += int(bad)
                if lv >= a.deep:
                    put(by_life_deep, life_bucket(h))

    L = ["АНАТОМИЯ ПРОВАЛА: ВРЕМЯ, ГЛУБИНА ИЛИ СТОРОНА  (%d карточек, глубина >= %d)"
         % (n_cards, a.deep), ""]

    def table(title, agg, order=None):
        L.append(title)
        L.append("%-9s %8s %8s %8s %11s %7s %7s"
                 % ("корзина", "циклов", "провал", "доля", "ср.провал", "дней", "дн.пр"))
        keys = order or sorted(agg, key=lambda k: (len(k), k))
        for k in keys:
            if k not in agg:
                continue
            n, nb, sb, da, db = agg[k]
            L.append("%-9s %8d %8d %7.2f%% %11.0f %7d %7d"
                     % (k, n, nb, 100.0 * nb / n if n else 0.0,
                        sb / nb if nb else 0.0, len(da), len(db)))
        L.append("")

    life_order = [name for _lo, _hi, name in LIFE_EDGES]
    table("1. ПО ВОЗРАСТУ КОРЗИНЫ - все корзины:", by_life, life_order)
    table("1б. ПО ВОЗРАСТУ - ТОЛЬКО ГЛУБОКИЕ (>= %d колен):" % a.deep, by_life_deep, life_order)
    table("2. ПО ГЛУБИНЕ (справочно):", by_depth,
          [str(i) for i in range(1, a.deep)] + ["%d+" % a.deep])
    table("3. ПО СТОРОНЕ:", by_side, ["buy", "sell"])

    L.append("3б. СТОРОНА ПО СИМВОЛАМ (доля провалов; парный счёт - это вердикт):")
    L.append("%-8s %10s %10s %s" % ("символ", "buy", "sell", "хуже"))
    worse = defaultdict(int)
    for sym, d in side_by_sym.items():
        if not d:
            continue
        pb = 100.0 * d["buy"][1] / d["buy"][0] if d["buy"][0] else 0.0
        ps = 100.0 * d["sell"][1] / d["sell"][0] if d["sell"][0] else 0.0
        w = "buy" if pb > ps else ("sell" if ps > pb else "ровно")
        worse[w] += 1
        L.append("%-8s %9.2f%% %9.2f%% %s" % (sym, pb, ps, w))
    L.append("  хуже buy на %d символах, хуже sell на %d, ровно %d"
             % (worse["buy"], worse["sell"], worse["ровно"]))
    L.append("")
    L.append("ЧИТАТЬ ТАК. Возраст: если доля провалов среди ГЛУБОКИХ растёт с")
    L.append("возрастом монотонно и опирается на много разных дней, рычаг - выход")
    L.append("по возрасту, он режет висяки и оставляет быстрые глубокие тейки.")
    L.append("Сторона: если одна сторона хуже на большинстве символов, лот на ней")
    L.append("можно резать отдельно, не трогая частоту тейков. Сначала смотреть")
    L.append("колонку дней: провалы одной корзины с двух дат не значат ничего.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
