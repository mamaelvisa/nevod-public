# -*- coding: utf-8 -*-
"""Т80, приёмочная таблица: глубина -> доля висяков -> что стоит на кону.

The operator's acceptance criterion for close_basket_at_level, stated twice:
the knee k is CHOSEN FROM THE STATISTICS, per instrument - the report must
show WHY that k, not present a blindly optimised maximum. This is that
report, built from catalog cards only (cycles[] with direction / levels /
closed / profit) - no engine code touched, safe to run beside live work.

For every depth d the table answers three questions:
  дошло       how many baskets ever reached knee d (levels >= d);
  висяки      how many of those never closed - P(hang | reached d) is the
              toxicity classifier this whole task is built on;
  на кону     what closing at d would trade: the realized profit of baskets
              that went that deep and STILL closed in plus (forfeited), vs
              the loss of the hangs (avoided).

HONEST LIMIT, do not read the last column as a price tag: cards carry each
basket's FINAL outcome, not its floating loss at the moment knee d was hit -
so "forfeited profit" is exact, but the cost of booking the cut itself needs
the A/B replay (close_basket_at_level k vs baseline on the same quarters).
This table picks the NEIGHBOURHOOD of k for that A/B; it does not replace it.

    python -X utf8 scripts/t80_depth_stats.py                    # champions
    python -X utf8 scripts/t80_depth_stats.py --cards run_catalog/T42_XAUUSD_1M/fold7_IS
    python -X utf8 scripts/t80_depth_stats.py --run-id 73730c78 --cards ...
"""
import argparse
import glob
import io
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The instruments the operator's statistics were quoted for: gold champion
# fold + the two frozen FX champions T72 is transferring to.
DEFAULT_SOURCES = [
    # whole catalogs, not champion folds: one fold can carry zero hangs
    # (fold7_IS does) and the whole point of the table is the hang tail
    ("XAUUSD (весь T42)", os.path.join("run_catalog", "T42_XAUUSD_1M"), None),
    ("EURCAD (весь T3)", os.path.join("run_catalog", "T3_EURCAD"), None),
    ("GBPJPY (весь T13R)", os.path.join("run_catalog", "T13R_GBPJPY"), None),
]

OUT_DIR = os.path.join(ROOT, "run_catalog", "T80_DEPTH_STATS")


def load_cycles(card_dir, run_id=None):
    """All cycles from every card under the dir (or the one matching run_id).

    Recursive on purpose: a single fold's champion card holds ~9k baskets
    and can carry ZERO hangs (fold7_IS does - its hang quarters live in
    other folds), which reads as "no toxicity anywhere" and is exactly the
    silent-absence trap. The 766-of-720 831 statistic came from 60 cards
    across the whole catalog; the table needs the same base.
    """
    pattern = os.path.join(ROOT, card_dir, "**", "*.json")
    out = []
    for p in glob.glob(pattern, recursive=True):
        if run_id and run_id not in os.path.basename(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
        except Exception:                                     # noqa: BLE001
            continue
        for tr in doc.get("test_runs") or []:
            if tr.get("engine") == "mt5":
                continue                    # python cycles only, apples to apples
            for c in tr.get("cycles") or []:
                if c.get("levels"):
                    out.append(c)
    return out


def table(cycles):
    """Rows keyed by depth d: reached / hangs / profit at stake."""
    max_d = max(c["levels"] for c in cycles)
    rows = []
    for d in range(1, max_d + 1):
        reached = [c for c in cycles if c["levels"] >= d]
        if not reached:
            continue
        hangs = [c for c in reached if not c.get("closed")]
        closed_plus = [c for c in reached if c.get("closed") and c.get("profit", 0) > 0]
        rows.append({
            "d": d,
            "reached": len(reached),
            "hangs": len(hangs),
            "p_hang": 100.0 * len(hangs) / len(reached),
            "forfeit_n": len(closed_plus),
            "forfeit_sum": sum(c.get("profit", 0.0) for c in closed_plus),
            "avoid_sum": sum(c.get("profit", 0.0) for c in hangs),
        })
    return rows


def render(name, cycles, buf):
    total = len(cycles)
    hang_total = sum(1 for c in cycles if not c.get("closed"))
    w = buf.write
    w(f"\n=== {name}: корзин {total:,}, висяков {hang_total} "
      f"({100.0 * hang_total / total:.4f}%) ===\n")
    w("  d   дошло до d   висяков  P(висяк|дошло)   закрылось в плюс   упущено при отсечке   убыток висяков\n")
    for r in table(cycles):
        # only print the tail where the decision lives, plus anchor rows
        if r["d"] > 5 or r["hangs"]:
            w(f" {r['d']:>2}   {r['reached']:>10,}   {r['hangs']:>7}   "
              f"{r['p_hang']:>12.3f}%   {r['forfeit_n']:>16,}   "
              f"{r['forfeit_sum']:>19,.0f}   {r['avoid_sum']:>14,.0f}\n")
    w("\n  ЧИТАТЬ ТАК. 'Упущено при отсечке' - реализованная прибыль корзин,\n"
      "  которые дошли до d и ВСЁ ЖЕ закрылись в плюс: отсечка на d их\n"
      "  прибыль отдаёт. 'Убыток висяков' - то, что отсечка снимает со стола.\n"
      "  Стоимость САМОЙ отсечки (плавающая в момент касания d) в карточках\n"
      "  не лежит - её даёт только A/B с close_basket_at_level. Таблица\n"
      "  выбирает ОКРЕСТНОСТЬ k для A/B, а не заменяет его.\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Т80: статистика токсичности по глубине")
    ap.add_argument("--cards", action="append",
                    help="каталог карточек (можно несколько раз); по умолчанию чемпионы")
    ap.add_argument("--run-id", help="ограничиться одной карточкой")
    ap.add_argument("--out", default=None,
                    help="куда положить отчёт; по умолчанию канонический "
                         "run_catalog/T80_DEPTH_STATS/report.txt. ЗАДАВАТЬ "
                         "ВСЕГДА, когда считаешь по своему --cards: иначе "
                         "прогон по шести карточкам молча затирает таблицу, "
                         "посчитанную по 806 (поймано на себе 14.08)")
    a = ap.parse_args(argv)

    sources = ([(d, d, a.run_id) for d in a.cards] if a.cards else DEFAULT_SOURCES)
    buf = io.StringIO()
    buf.write("Т80: глубина корзины как классификатор токсичности\n")
    buf.write("(циклы из карточек питона; сторонам buy/sell даны отдельные строки,\n"
              " когда расходятся заметно)\n")
    for name, card_dir, run_id in sources:
        cycles = load_cycles(card_dir, run_id)
        if not cycles:
            buf.write(f"\n=== {name}: карточек с циклами не найдено в {card_dir} ===\n")
            continue
        render(name, cycles, buf)
        # per-side split only when the sides differ visibly
        for side, tag in ((1, "buy"), (-1, "sell")):
            sub = [c for c in cycles if c.get("direction") == side]
            if sub and sum(1 for c in sub if not c.get("closed")):
                render(f"{name} [{tag}]", sub, buf)

    text = buf.getvalue()
    print(text)
    if a.out:
        out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    else:
        os.makedirs(OUT_DIR, exist_ok=True)
        out = os.path.join(OUT_DIR, "report.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
