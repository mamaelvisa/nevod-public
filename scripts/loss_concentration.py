# -*- coding: utf-8 -*-
"""Is the damage CONCENTRATED in a few periods, or spread evenly?

    python -X utf8 scripts/loss_concentration.py
    python -X utf8 scripts/loss_concentration.py --catalog run_catalog/T11_CAP_FX

This bounds, from above, the entire "regime filter" line of work before a
single filter is built (user + assistant, 2026-08-06):

  * damage concentrated in a handful of periods -> a detector that skips
    them has enormous leverage, and building one is worth real effort;
  * damage spread evenly -> no filter can help, because there is no small
    set of periods to avoid, and the direction closes for an hour's work
    instead of a month's.

THE TRAP THIS TOOL EXISTS TO AVOID: measuring only the loss tail. A grid's
profit is ALSO lumpy, and a filter that removes the worst months usually
removes the best ones too - they are the same volatile regimes seen from
opposite sides. So both tails are measured, and the verdict turns on
whether losses are concentrated MORE than gains. If the two concentrate
equally, "avoid the bad months" is just "trade less" wearing a disguise.

Source: sub_periods in campaign cards (monthly over the window). Monthly
granularity is coarse for intraday filters but exactly right for the
regime question, which is what bounds the direction.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def monthly(card: dict, metric: str) -> list[tuple[str, float]]:
    m = (card.get("payload") or card).get("metrics") or {}
    out = []
    for sp in m.get("sub_periods") or []:
        v = sp.get(metric)
        if not isinstance(v, (int, float)):
            continue
        per = sp.get("period")
        label = (per[0][:7] if isinstance(per, (list, tuple)) and per
                 else str(per)[:7])
        out.append((label, float(v)))
    return out


def concentration(vals: list[float], sign: int) -> dict:
    """Share of the total NEGATIVE (sign=-1) or POSITIVE (sign=+1) mass
    contributed by the worst/best K% of periods."""
    side = [v for v in vals if (v < 0 if sign < 0 else v > 0)]
    total = sum(side)
    n = len(vals)
    if not side or not total or not n:
        return {}
    ordered = sorted(side) if sign < 0 else sorted(side, reverse=True)
    out = {"periods": len(side), "total": total}
    for pct in (5, 10, 20):
        k = max(1, round(n * pct / 100))
        out[pct] = sum(ordered[:k]) / total * 100.0
        out[f"n{pct}"] = k
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog",
                                                      "T11_CAP_FX"))
    ap.add_argument("--metric", default="net_profit",
                    help="net_profit (realized in the month) by default; "
                         "net_profit_liquidation double-counts open floating "
                         "across months, so it is NOT a per-month series")
    ap.add_argument("--only", nargs="*", default=[],
                    help="substring filter on card names, e.g. capbase")
    args = ap.parse_args()

    cards = sorted(glob.glob(os.path.join(args.catalog, "*.json")))
    if args.only:
        cards = [p for p in cards
                 if any(s in os.path.basename(p) for s in args.only)]
    if not cards:
        sys.exit(f"нет карт в {args.catalog}")

    print(f"КОНЦЕНТРАЦИЯ УБЫТКА (метрика {args.metric}, помесячно)\n")
    print(f"{'карта':22} {'мес':>4} {'минус':>5} {'итог':>10} "
          f"{'худшие 5%':>10} {'10%':>7} {'20%':>7} | "
          f"{'лучшие 5%':>10} {'10%':>7} {'20%':>7}")
    rows = []
    for p in cards:
        card = json.load(open(p, encoding="utf-8"))
        series = monthly(card, args.metric)
        if not series:
            continue
        vals = [v for _, v in series]
        loss = concentration(vals, -1)
        gain = concentration(vals, +1)
        name = os.path.basename(p)[:-5]
        if not loss:
            # ZERO losing months is a finding, not a row to drop: it says
            # the damage is not in the realized series at all
            print(f"{name:22} {len(vals):4d} {0:5d} {sum(vals):10.0f} "
                  f"{'нет убыточных месяцев вовсе':>44}")
            continue
        if not gain:
            continue
        print(f"{name:22} {len(vals):4d} {loss['periods']:5d} "
              f"{sum(vals):10.0f} {loss[5]:9.0f}% {loss[10]:6.0f}% "
              f"{loss[20]:6.0f}% | {gain[5]:9.0f}% {gain[10]:6.0f}% "
              f"{gain[20]:6.0f}%")
        rows.append((name, series, loss, gain))

    if not rows:
        sys.exit("ни в одной карте нет помесячной разбивки (sub_periods)")

    # the verdict turns on the GAP between the two tails
    print("\nРАЗРЫВ ХВОСТОВ (убыток минус прибыль в тех же долях):")
    print(f"{'карта':22} {'на 5%':>8} {'на 10%':>8} {'на 20%':>8}  вывод")
    for name, _s, loss, gain in rows:
        d5, d10, d20 = loss[5] - gain[5], loss[10] - gain[10], loss[20] - gain[20]
        if d10 > 25:
            verdict = "убыток КОНЦЕНТРИРОВАН сильнее - фильтр имеет рычаг"
        elif d10 < -25:
            verdict = "прибыль концентрирована сильнее - фильтр съест доход"
        else:
            verdict = "хвосты сопоставимы - фильтр = просто «торговать меньше»"
        print(f"{name:22} {d5:+7.0f}% {d10:+7.0f}% {d20:+7.0f}%  {verdict}")

    # counterfactual: what removing the worst months would actually buy
    print("\nЕСЛИ БЫ ХУДШИЕ МЕСЯЦЫ НЕ ТОРГОВАЛИСЬ (идеальное предвидение!):")
    print(f"{'карта':22} {'как есть':>10} {'без 1':>10} {'без 3':>10} {'без 5':>10}")
    for name, series, _l, _g in rows:
        vals = sorted(v for _, v in series)
        tot = sum(vals)
        print(f"{name:22} {tot:10.0f} {tot - sum(vals[:1]):10.0f} "
              f"{tot - sum(vals[:3]):10.0f} {tot - sum(vals[:5]):10.0f}")
    print("\nчитать: последняя таблица - ПОТОЛОК, недостижимый предел любого "
          "фильтра (он предполагает идеальное предвидение худших месяцев). "
          "Если даже этот потолок не переводит ногу в уверенный плюс, "
          "режимный фильтр не спасёт - искать эдж надо в другом месте.")


if __name__ == "__main__":
    main()
