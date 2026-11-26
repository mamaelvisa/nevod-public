# -*- coding: utf-8 -*-
"""T-204: does ranking cards by the DEEP-BASKET bucket transfer forward better
than ranking them by total profit?

WHY THIS EXISTS (measured 2026-09-03, 1378 cards / 312 030 closed baskets across
8 symbols): profitable and unprofitable configs are INDISTINGUISHABLE on baskets
of 1..6 knees - 1.80 vs 1.85, 4.62 vs 4.45, 22.76 vs 17.26 per cycle. The whole
difference sits in the 7+ bucket: +91.77 per cycle for winners, -160.73 for
losers. Losers' shallow trading is profitable (+79 768); their entire loss is
made in deep baskets (-207 667 against a -127 898 net).

So a score that sums TOTAL profit spends ~90 percent of its weight (by cycle
count) on cycles that carry no signal at all. The claim under test: a score that
reads only the deep bucket separates configs on a smaller sample, i.e. cheaper.

HOW IT IS TESTED, and why this way. Each card's own cycles are split in TIME at
the midpoint of its window: the first half scores the card, the second half
judges it. No new runs - the catalogs already hold everything. Three ranks
compete on identical cards:

  full     - total profit in the first half        (the incumbent's proxy)
  deep     - profit of cycles with >= DEEP knees   (the claim)
  shallow  - profit of cycles with <= 3 knees      (the CONTROL: if the finding
             is right this one must rank close to nothing, and if it ranks as
             well as the others the finding is wrong)

The verdict is PAIRED per symbol (won / lost / tied), per the project's standing
rule; the pooled medians are reference only. Every table carries a cycle count,
also per standing rule - a rank that picks cards trading three times as much is
not the same rank at equal profit.

HONEST COST OF THE METHOD, reported by the script itself: the deep rank is
UNDEFINED for a card whose first half contains no deep basket. That fraction is
printed, because a score that cannot rank a third of the field is not free.

Usage:
    python -X utf8 scripts/t204_bucket_rank.py                 # all 8 symbols
    python -X utf8 scripts/t204_bucket_rank.py --symbols EURGBP,EURUSD
    python -X utf8 scripts/t204_bucket_rank.py --cards 300 --top 25
"""
import argparse
import datetime
import glob
import io
import json
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
SYMS = ["EURGBP", "EURCHF", "EURCAD", "EURUSD", "GBPJPY", "AUDCAD", "CADCHF", "USDCAD"]
DEEP = 7
SHALLOW = 3


def load_card(path):
    """Return (cycles, run_id) or None.

    Cycles are (open_time, levels, profit, close_time); close_time is None for
    a basket still open at the end of the run. It is kept because the split is
    in TIME (split_in_time): without it a deep basket opened early and closed
    after the midpoint was scored in the first half (T-505, rv-drivers-3 H5)."""
    try:
        d = cardfile.read_json(path)
    except (OSError, ValueError, EOFError):
        return None
    runs = d.get("test_runs") or []
    if not runs:
        return None
    cy = []
    for c in (runs[0].get("cycles") or []):
        t, lv, pr = c.get("open_time"), c.get("levels"), c.get("profit")
        ct = c.get("close_time")
        if c.get("closed") is False or not isinstance(ct, str):
            ct = None
        if isinstance(t, str) and isinstance(lv, int) and isinstance(pr, (int, float)):
            cy.append((t, lv, pr, ct))
    if not cy:
        return None
    cy.sort(key=lambda c: c[:3])
    return cy, cardfile.stem(path)


def _ts(s):
    return datetime.datetime.fromisoformat(str(s)[:19])


def split_in_time(cycles):
    """(first, second) as lists of (open_time, levels, profit), cut in TIME.

    The window runs from the first open to the last close; its midpoint is the
    boundary. A basket belongs to the half in which it CLOSED - its profit is
    known only then - so a deep basket opened in week 1 and closed after the
    midpoint is judged, not scored. A basket without close_time (open at the end
    of the run) belongs to the second half."""
    t0 = min(_ts(c[0]) for c in cycles)
    t1 = max(_ts(c[3] or c[0]) for c in cycles)
    mid = t0 + (t1 - t0) / 2
    first = [c[:3] for c in cycles if c[3] is not None and _ts(c[3]) < mid]
    second = [c[:3] for c in cycles if c[3] is None or _ts(c[3]) >= mid]
    return first, second


def score(cycles, kind):
    if kind == "full":
        return sum(p for _t, _l, p in cycles)
    if kind == "deep":
        return sum(p for _t, l, p in cycles if l >= DEEP)
    return sum(p for _t, l, p in cycles if l <= SHALLOW)


def has_deep(cycles):
    return any(l >= DEEP for _t, l, _p in cycles)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(SYMS))
    ap.add_argument("--cards", type=int, default=400,
                    help="cards sampled per symbol")
    ap.add_argument("--top", type=int, default=20,
                    help="size of the top set each rank picks")
    ap.add_argument("--min-cycles", type=int, default=20,
                    help="minimum cycles required in EACH half")
    ap.add_argument("--seed", type=int, default=204)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "T204_bucket_rank.txt"))
    a = ap.parse_args()
    random.seed(a.seed)
    syms = [s for s in a.symbols.split(",") if s]

    kinds = ("full", "deep", "shallow")
    per_sym, skipped = [], []
    for sym in syms:
        files = cardfile.card_paths(os.path.join(ROOT, "run_catalog",
                                                 "V9_%s_CONS" % sym))
        if not files:
            skipped.append((sym, "нет каталога"))
            continue
        random.shuffle(files)
        cards, no_deep = [], 0
        for f in files[:a.cards]:
            got = load_card(f)
            if not got:
                continue
            cy, rid = got
            first, second = split_in_time(cy)
            if len(first) < a.min_cycles or len(second) < a.min_cycles:
                continue
            if not has_deep(first):
                no_deep += 1
                continue
            cards.append({
                "id": rid,
                "in": {kd: score(first, kd) for kd in kinds},
                # leading fractions of the IN-SAMPLE half, for the efficiency arm
                "frac": {fr: {kd: score(first[:max(1, int(len(first) * fr))], kd)
                              for kd in ("full", "deep")}
                         for fr in (0.25, 0.5, 1.0)},
                "out": sum(p for _t, _l, p in second),
                "n_out": len(second),
                "n_in": len(first),
            })
        if len(cards) < a.top * 3:
            skipped.append((sym, "карточек после фильтра %d, нужно >= %d"
                            % (len(cards), a.top * 3)))
            continue
        row = {"sym": sym, "cards": len(cards), "no_deep": no_deep}
        for kd in kinds:
            top = sorted(cards, key=lambda c: c["in"][kd], reverse=True)[:a.top]
            row[kd] = {
                "out_med": statistics.median(c["out"] for c in top),
                "out_mean": sum(c["out"] for c in top) / len(top),
                "cyc_med": statistics.median(c["n_out"] for c in top),
                "neg": sum(1 for c in top if c["out"] <= 0),
            }
        row["field_med"] = statistics.median(c["out"] for c in cards)

        # ---- sample efficiency: the question the mini-run exposed ----
        # deep and full pick nearly the SAME cards on the whole first half -
        # which is what the 03.09 finding predicts, since the deep bucket IS
        # most of total profit. So the payoff is not a better verdict but the
        # SAME verdict from less tape. Here each rank is recomputed on a
        # leading FRACTION of the first half and judged on the untouched
        # second half; the reference is full at fraction 1.0.
        ref = [c["id"] for c in
               sorted(cards, key=lambda c: c["in"]["full"], reverse=True)[:a.top]]
        refset = set(ref)
        row["eff"] = {}
        for frac in (0.25, 0.5, 1.0):
            got = {}
            for kd in ("full", "deep"):
                ranked = sorted(cards, key=lambda c: c["frac"][frac][kd],
                                reverse=True)[:a.top]
                got[kd] = {
                    "out_med": statistics.median(c["out"] for c in ranked),
                    "hit": len(refset & {c["id"] for c in ranked}),
                }
            row["eff"][frac] = got
        row["overlap_full_deep"] = len(
            refset & {c["id"] for c in
                      sorted(cards, key=lambda c: c["in"]["deep"],
                             reverse=True)[:a.top]})
        per_sym.append(row)

    if not per_sym:
        print("нечего судить: ни один символ не прошёл фильтр")
        for s, why in skipped:
            print("  %-8s %s" % (s, why))
        return 1

    L = []
    L.append("T-204: ПЕРЕНОС ВПЕРЁД ТРЁХ РАНГОВ - полный профит против глубокого ведра")
    L.append("")
    L.append("Карточка делится ПО ВРЕМЕНИ пополам: первая половина ранжирует,")
    L.append("вторая судит. Новых прогонов нет - всё из готовых каталогов.")
    L.append("  full    - профит первой половины целиком (прокси штатной цели)")
    L.append("  deep    - профит корзин глубиной >= %d колен (проверяемое)" % DEEP)
    L.append("  shallow - профит корзин <= %d колен (КОНТРОЛЬ: должен быть слаб)" % SHALLOW)
    L.append("Верхушка %d карточек, отбор по каждому рангу, судится медианой" % a.top)
    L.append("профита ВТОРОЙ половины. Колонка циклов обязательна: ранг, берущий")
    L.append("втрое больше сделок при том же профите, - это не тот же ранг.")
    L.append("")
    L.append("%-8s %6s %8s %9s %9s %9s %8s %8s %8s"
             % ("символ", "карт", "поле", "full", "deep", "shallow",
                "ц.full", "ц.deep", "ц.shal"))
    for r in per_sym:
        L.append("%-8s %6d %8.0f %9.0f %9.0f %9.0f %8.0f %8.0f %8.0f"
                 % (r["sym"], r["cards"], r["field_med"],
                    r["full"]["out_med"], r["deep"]["out_med"], r["shallow"]["out_med"],
                    r["full"]["cyc_med"], r["deep"]["cyc_med"], r["shallow"]["cyc_med"]))
    L.append("")

    # ---- PAIRED verdict, the ruling ----
    L.append("ПАРНЫЙ ВЕРДИКТ (это и есть решение; медианы выше - справка):")
    for x, y in (("deep", "full"), ("deep", "shallow"), ("full", "shallow")):
        w = sum(1 for r in per_sym if r[x]["out_med"] > r[y]["out_med"])
        l = sum(1 for r in per_sym if r[x]["out_med"] < r[y]["out_med"])
        t = len(per_sym) - w - l
        L.append("  %-8s против %-8s: выигрывает %d, проигрывает %d, ничьих %d  (из %d символов)"
                 % (x, y, w, l, t, len(per_sym)))
    L.append("")
    beat = sum(1 for r in per_sym if r["deep"]["out_med"] > r["field_med"])
    L.append("  deep бьёт МЕДИАНУ ПОЛЯ на %d символах из %d" % (beat, len(per_sym)))
    beatf = sum(1 for r in per_sym if r["full"]["out_med"] > r["field_med"])
    L.append("  full бьёт МЕДИАНУ ПОЛЯ на %d символах из %d" % (beatf, len(per_sym)))
    L.append("")

    # ---- the arm that actually matters after the mini-run ----
    L.append("СКОЛЬКО ЛЕНТЫ НУЖНО КАЖДОМУ РАНГУ (эталон - full на всей первой")
    L.append("половине; hit = сколько карточек эталонной верхушки из %d угадано):" % a.top)
    L.append("%-8s %10s %8s %10s %8s"
             % ("доля", "full hit", "full мед", "deep hit", "deep мед"))
    for frac in (0.25, 0.5, 1.0):
        fh = statistics.median(r["eff"][frac]["full"]["hit"] for r in per_sym)
        dh = statistics.median(r["eff"][frac]["deep"]["hit"] for r in per_sym)
        fm = statistics.median(r["eff"][frac]["full"]["out_med"] for r in per_sym)
        dm = statistics.median(r["eff"][frac]["deep"]["out_med"] for r in per_sym)
        L.append("%-8.2f %10.1f %8.0f %10.1f %8.0f" % (frac, fh, fm, dh, dm))
    L.append("")
    for frac in (0.25, 0.5):
        w = sum(1 for r in per_sym
                if r["eff"][frac]["deep"]["hit"] > r["eff"][frac]["full"]["hit"])
        l = sum(1 for r in per_sym
                if r["eff"][frac]["deep"]["hit"] < r["eff"][frac]["full"]["hit"])
        L.append("  на доле %.2f: deep угадывает эталон лучше на %d символах, хуже на %d, ничьих %d"
                 % (frac, w, l, len(per_sym) - w - l))
    ov = statistics.median(r["overlap_full_deep"] for r in per_sym)
    L.append("")
    L.append("  пересечение верхушек full и deep на ПОЛНОЙ первой половине: %.1f из %d"
             % (ov, a.top))
    L.append("  (высокое пересечение - это НЕ провал: глубокое ведро и есть")
    L.append("   большая часть полного профита, значит ранги обязаны совпадать.")
    L.append("   Выгода не в лучшем вердикте, а в ТОМ ЖЕ вердикте с меньшей ленты.)")
    L.append("")

    nd = sum(r["no_deep"] for r in per_sym)
    tot = sum(r["cards"] for r in per_sym) + nd
    L.append("ЧЕСТНАЯ ЦЕНА МЕТОДА: у %d карточек из %d (%.0f%%) в первой половине"
             % (nd, tot, 100.0 * nd / tot if tot else 0.0))
    L.append("НЕТ ни одной глубокой корзины - глубокий ранг для них не определён")
    L.append("и они выброшены из сравнения ЦЕЛИКОМ, для всех трёх рангов.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: если deep бьёт full парно - вывод 03.09 о разбавлении")
    L.append("сигнала подтверждён, и цель надо чинить. Если shallow не отстаёт от")
    L.append("обоих - вывод НЕВЕРЕН: значит переносится не глубина, а что-то общее")
    L.append("для всей карточки, и разница вёдер была следствием, а не причиной.")
    if skipped:
        L.append("")
        L.append("не судились: " + "; ".join("%s (%s)" % (s, w) for s, w in skipped))

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    print("отчёт: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
