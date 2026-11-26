# -*- coding: utf-8 -*-
"""T-030: hour-of-entry P&L and side asymmetry, from ready cards, zero runs.

Two cheap questions from Т44 (07.08), both answerable from the `cycles`
arrays the cards already carry (open_time, direction, profit, closed):

  * HOURS. The grid lives on mean reversion; reversion is said to be
    stronger in the Asian session and weaker at the London open. Split
    realized P&L by the hour a cycle was ENTERED. The SUM per hour carries
    the hangs born in that hour (a hang's loss attaches to its entry);
    the MEDIAN per cycle shows the typical closure, which is take-profit
    driven and nearly always positive - both are printed because they
    answer different halves ("when do we lose" vs "when do we earn").
  * SIDES. Buy and sell are optimized independently; on a trending pair
    one side may systematically feed the other. Measured two ways: the
    correlation of MONTHLY realized P&L of the two sides inside each
    config, and the per-side totals against the side the swap sign
    favours (tick_cache/<SYMBOL>/spec.json carries swap_long/swap_short;
    the carry-favoured side is the one with the higher swap).

Both are computed PER CONFIG (the catalog aggregate is a mixture - the
22.08 lesson); the report gives sign counts and medians across configs.

Clock: open_time is tape time (broker EET, UTC+2/+3). Session buckets are
named in that clock: rollover 23-01, Asia 02-09, London 10-14, NY 15-22.

    python -X utf8 scripts/t030_hours_sides.py --self-test
    python -X utf8 scripts/t030_hours_sides.py --cards run_catalog/T40A_EURCAD/fold6_IS --symbol EURCAD
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics as st
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

#: session buckets in tape clock (EET), inclusive hour lists
SESSIONS = {
    "rollover 23-01": [23, 0, 1],
    "азия 02-09": list(range(2, 10)),
    "лондон 10-14": list(range(10, 15)),
    "нью-йорк 15-22": list(range(15, 23)),
}

MIN_CYCLES = 100          # per config, for the hour table
MIN_MONTHS = 6            # per config, for the side correlation


def load_cards(cards_dir: str) -> list:
    """One record per card: list of (hour, month_key, direction, profit, closed)."""
    out = []
    for p in cardfile.card_paths(os.path.join(ROOT, cards_dir)) + cardfile.card_paths(os.path.join(ROOT, cards_dir, "*")):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        runs = doc.get("test_runs") or []
        if not runs:
            continue
        cyc = runs[0].get("cycles")
        if not isinstance(cyc, list) or not cyc:
            continue
        rows = []
        for c in cyc:
            if not isinstance(c, dict) or not c.get("open_time"):
                continue
            try:
                t = datetime.fromisoformat(str(c["open_time"])[:19])
            except ValueError:
                continue
            rows.append((t.hour, f"{t.year}-{t.month:02d}",
                         int(c.get("direction") or 0),
                         float(c.get("profit") or 0.0),
                         bool(c.get("closed"))))
        if rows:
            out.append(rows)
    return out


def swap_sides(symbol: str):
    """(swap_long, swap_short, favoured_direction) from the cache spec.
    favoured = +1 (buy) if swap_long > swap_short, -1 (sell) otherwise;
    None when the spec is absent."""
    p = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    try:
        s = cardfile.read_json(p)
        sl, ss = float(s["swap_long"]), float(s["swap_short"])
    except (OSError, ValueError, KeyError):
        return None
    return sl, ss, (1 if sl > ss else -1)


def pearson(xs: list, ys: list):
    n = len(xs)
    if n < 3:
        return None
    mx, my = st.mean(xs), st.mean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def hour_stats(rows: list) -> dict:
    """hour -> (sum_profit_incl_open, closed_profits list, n)."""
    out = {h: [0.0, [], 0] for h in range(24)}
    for h, _m, _d, p, closed in rows:
        cell = out[h]
        cell[0] += p
        cell[2] += 1
        if closed:
            cell[1].append(p)
    return out


def side_series(rows: list):
    """(monthly buy P&L, monthly sell P&L, months) aligned by month."""
    months = sorted({m for _h, m, _d, _p, _c in rows})
    buy = {m: 0.0 for m in months}
    sell = {m: 0.0 for m in months}
    for _h, m, d, p, _c in rows:
        (buy if d > 0 else sell)[m] += p
    return [buy[m] for m in months], [sell[m] for m in months], months


def report(cards_dir: str, symbol: str) -> int:
    cards = load_cards(cards_dir)
    if not cards:
        print(f"ОТКАЗ: в {cards_dir} нет карточек с open_time в cycles")
        return 2
    cards = [r for r in cards if len(r) >= MIN_CYCLES]
    if not cards:
        print(f"ОТКАЗ: в {cards_dir} ни одного конфига с >= {MIN_CYCLES} циклами")
        return 2
    n_cyc = sum(len(r) for r in cards)
    print("=" * 72)
    print(f"ЧАСЫ ВХОДА И СТОРОНЫ, {cards_dir}  ({symbol})")
    print("=" * 72)
    print(f"конфигов {len(cards)} (порог {MIN_CYCLES} циклов), циклов {n_cyc}; "
          f"часы - ЛЕНТЫ (EET)")

    # --- hours ---
    per_cfg = [hour_stats(r) for r in cards]
    print("\nПО ЧАСУ ВХОДА (знак суммы ПО КОНФИГАМ; сумма несёт висяков):")
    print("  час   конфигов+   медиана суммы   медиана типового цикла")
    for h in range(24):
        sums = [hs[h][0] for hs in per_cfg if hs[h][2] >= 10]
        meds = []
        for hs in per_cfg:
            if len(hs[h][1]) >= 10:
                meds.append(st.median(hs[h][1]))
        if not sums:
            continue
        pos = sum(1 for s in sums if s > 0)
        med_m = f"{st.median(meds):8.2f}" if meds else "       -"
        print(f"  {h:3d}   {pos:3d}/{len(sums):<3d}   {st.median(sums):11.1f}"
              f"      {med_m}")

    print("\nПО СЕССИЯМ (сумма на конфиг, знак по конфигам):")
    for name, hours in SESSIONS.items():
        sums = [sum(hs[h][0] for h in hours) for hs in per_cfg]
        pos = sum(1 for s in sums if s > 0)
        print(f"  {name:<16} {pos:3d}/{len(sums):<3d} положительных, "
              f"медиана {st.median(sums):10.1f}")
    # Asia vs London per config, typical closed cycle
    asia, london = SESSIONS["азия 02-09"], SESSIONS["лондон 10-14"]
    wins = ties = tot = 0
    for hs in per_cfg:
        a = [p for h in asia for p in hs[h][1]]
        l = [p for h in london for p in hs[h][1]]
        if len(a) < 30 or len(l) < 30:
            continue
        tot += 1
        da, dl = st.median(a), st.median(l)
        if da > dl:
            wins += 1
        elif da == dl:
            ties += 1
    print(f"\n  Типовой цикл азии лучше лондонского у {wins}/{tot} конфигов "
          f"(равно {ties}) - медианы закрытых, порог 30 циклов на сессию.")

    # --- sides ---
    print("\nСТОРОНЫ:")
    corrs, buy_beats, per_side = [], 0, []
    for r in cards:
        b, s, months = side_series(r)
        if len(months) >= MIN_MONTHS:
            c = pearson(b, s)
            if c is not None:
                corrs.append(c)
        tb, ts = sum(x[3] for x in r if x[2] > 0), \
            sum(x[3] for x in r if x[2] <= 0)
        per_side.append((tb, ts))
        if tb > ts:
            buy_beats += 1
    if corrs:
        neg = sum(1 for c in corrs if c < 0)
        print(f"  корреляция помесячных P&L сторон: медиана "
              f"{st.median(corrs):+.3f}, отрицательна у {neg}/{len(corrs)} "
              f"конфигов (порог {MIN_MONTHS} мес)")
    print(f"  buy лучше sell по сумме у {buy_beats}/{len(per_side)} конфигов; "
          f"медиана buy {st.median([b for b, _ in per_side]):.1f}, "
          f"sell {st.median([s for _, s in per_side]):.1f}")
    sw = swap_sides(symbol)
    if sw is None:
        print(f"  спека tick_cache/{symbol}/spec.json недоступна - сторона "
              f"дифференциала не судится")
    else:
        sl, ss, fav = sw
        fav_name = "buy" if fav > 0 else "sell"
        fav_wins = sum(1 for tb, ts in per_side
                       if (tb > ts) == (fav > 0))
        print(f"  своп long {sl} / short {ss} -> дифференциал кормит "
              f"{fav_name}; эта сторона лучше по P&L у "
              f"{fav_wins}/{len(per_side)} конфигов")
    print("\n  Карточки - чемпионы поиска: это СВЯЗЬ на их населении, не "
          "доказанная причина.")
    return 0


def self_test() -> int:
    rows = [(2, "2025-01", 1, 10.0, True), (2, "2025-01", -1, -4.0, True),
            (10, "2025-02", 1, 6.0, True), (10, "2025-02", -1, 2.0, True),
            (23, "2025-03", 1, -100.0, False)]
    hs = hour_stats(rows)
    assert hs[2][0] == 6.0 and hs[2][2] == 2 and hs[2][1] == [10.0, -4.0]
    assert hs[23][0] == -100.0 and hs[23][1] == []   # open cycle: sum only
    b, s, months = side_series(rows)
    assert months == ["2025-01", "2025-02", "2025-03"]
    assert b == [10.0, 6.0, -100.0] and s == [-4.0, 2.0, 0.0]
    assert pearson([1, 2, 3], [2, 4, 6]) == pytest_approx(1.0)
    assert pearson([1, 2, 3], [6, 4, 2]) == pytest_approx(-1.0)
    assert pearson([1, 1, 1], [1, 2, 3]) is None
    sw = swap_sides("AUDUSD")
    if sw is not None:                      # spec present on this machine
        sl, ss, fav = sw
        assert fav == (1 if sl > ss else -1)
    print("самопроверка t030_hours_sides: OK")
    return 0


def pytest_approx(x, eps=1e-9):
    class _A:
        def __eq__(self, other):
            return abs(other - x) < eps
    return _A()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cards", help="каталог карточек")
    ap.add_argument("--symbol", help="символ для спеки свопа")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    default = [("run_catalog/T58_EURCHF/fold8_IS", "EURCHF"),
               ("run_catalog/T40A_EURCAD/fold6_IS", "EURCAD"),
               ("run_catalog/T025_FX_VC0", "GBPUSD"),
               ("run_catalog/PARETO3_AUDUSD", "AUDUSD")]
    pairs = [(a.cards, a.symbol or "?")] if a.cards else default
    rc = 0
    for d, s in pairs:
        rc = max(rc, report(d, s))
        print()
    return rc


if __name__ == "__main__":
    sys.exit(main())
