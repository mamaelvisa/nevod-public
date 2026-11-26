# -*- coding: utf-8 -*-
"""Theory 3: which CONFIG parameter sets the SIZE of the rare deep failure?

THE GAP THIS FILLS. Winners' deep failures average -916, losers' -2770 - a
threefold difference on the same catalogs, with identical shallow trading.
Failure size is therefore set by the configuration. Yet every lever tested so
far asked WHEN failures happen (calendar, volatility, weekday) - none asked
WHICH knob makes them cheap. This screen asks exactly that, across every
numeric config field that actually varies in the catalog.

METHOD, AND WHY IT IS NOT A PER-CARD REGRESSION. The first cut asked each
card for >= 3 deep failures and found NO card at all: the failure is so rare
that a card averages 0.57 of them. So the unit here is the FAILED CYCLE, not
the card - every failed deep basket carries the config of its card, and for
each numeric config key the failures are grouped by the key's VALUE and their
mean size compared (top tercile of the key vs bottom tercile), per symbol,
then judged PAIRED. The number of keys screened is printed: picking the best
of sixty is how noise gets published, so the reader sees the denominator.

Usage:
    python -X utf8 scripts/failure_size_drivers.py
    python -X utf8 scripts/failure_size_drivers.py --symbols EURGBP,GBPJPY --top 15
"""
import argparse
import glob
import io
import json
import math
import os
import random
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYMS = ["EURGBP", "EURCHF", "EURCAD", "EURUSD", "GBPJPY", "AUDCAD", "CADCHF", "USDCAD"]


def spearman(xs, ys):
    n = len(xs)
    if n < 8:
        return None

    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in rx))
    sy = math.sqrt(sum((y - my) ** 2 for y in ry))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(rx, ry)) / (sx * sy)


def tercile_groups(pts):
    """(bottom ys, top ys) of (param, profit) pairs, cut only at boundaries between EQUAL param values.

    `pts.sort()` sorted the TUPLES, so inside a tie group of the parameter the profit was the secondary key:
    the bottom tercile took the WORST profits of the boundary group and the top tercile the BEST, and any
    discrete knob with no relation to failure size showed hi - lo > 0 in every symbol (rv-drivers-1 F03,
    30.09.2026: a binary knob gave +342 and 'agree across symbols'). Here whole groups of equal values
    join a side until it holds a third of the points; the profit order never matters. None when one of
    the sides comes out empty."""
    groups = {}
    for x, y in pts:
        groups.setdefault(x, []).append(y)
    xs = sorted(groups)
    third = max(1, len(pts) // 3)
    lo, k = [], 0
    while k < len(xs) and len(lo) < third:
        lo += groups[xs[k]]
        k += 1
    hi, m = [], len(xs) - 1
    while m >= k and len(hi) < third:
        hi += groups[xs[m]]
        m -= 1
    return (lo, hi) if lo and hi else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(SYMS))
    ap.add_argument("--deep", type=int, default=7)
    ap.add_argument("--cards", type=int, default=250)
    ap.add_argument("--min-fails", type=int, default=3,
                    help="карточка входит в регрессию только с этим числом провалов")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "failure_size_drivers.txt"))
    a = ap.parse_args()
    random.seed(a.seed)

    per_sym = {}      # sym -> list of (fail_size, cfg) - ОДНА строка на провал
    for sym in [s for s in a.symbols.split(",") if s]:
        files = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "V9_%s_CONS" % sym, "*.json")))
        random.shuffle(files)
        rows = []
        for f in files[:a.cards]:
            try:
                d = json.load(io.open(f, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            runs = d.get("test_runs") or []
            cfg = d.get("config") or {}
            if not runs or not cfg:
                continue
            for c in (runs[0].get("cycles") or []):
                lv, pr = c.get("levels"), c.get("profit")
                if not isinstance(lv, int) or lv < a.deep or not isinstance(pr, (int, float)):
                    continue
                if c.get("close_reason") != "tp":
                    rows.append((pr, cfg))
        if len(rows) >= 8:
            per_sym[sym] = rows

    keys = set()
    for rows in per_sym.values():
        for k in rows[0][1]:
            vals = [r[1].get(k) for r in rows]
            if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals)                     and len(set(vals)) > 1:
                keys.add(k)
    keys = sorted(keys)

    # для каждого ключа: средний размер провала в ВЕРХНЕЙ трети значений против
    # НИЖНЕЙ, по символам; знак разницы и есть направление
    res = {}
    for k in keys:
        diffs = []
        for sym, rows in per_sym.items():
            pts = [(r[1].get(k), r[0]) for r in rows if isinstance(r[1].get(k), (int, float))]
            if len(set(x for x, _ in pts)) < 2 or len(pts) < 8:
                continue
            ends = tercile_groups(pts)
            if ends is None:
                continue
            lo_ys, hi_ys = ends
            diffs.append(sum(hi_ys) / len(hi_ys) - sum(lo_ys) / len(lo_ys))   # >0: больше параметр - МЯГЧЕ провал
        if len(diffs) >= 3:
            pos = sum(1 for d in diffs if d > 0)
            neg = sum(1 for d in diffs if d < 0)
            res[k] = (sum(diffs) / len(diffs), pos, neg, len(diffs))

    L = ["ЧТО УПРАВЛЯЕТ РАЗМЕРОМ ПРОВАЛА ГЛУБОКОЙ КОРЗИНЫ  (глубина >= %d)" % a.deep, ""]
    L.append("Провалов по символам: %s"
             % ", ".join("%s %d" % (s, len(r)) for s, r in per_sym.items()))
    L.append("Ключей конфига проверено: %d - это знаменатель множественности." % len(keys))
    L.append("")
    L.append("Для каждого ключа: средний убыток провала в ВЕРХНЕЙ трети значений")
    L.append("минус в НИЖНЕЙ, по символам. Разница > 0 значит «больше параметр -")
    L.append("МЯГЧЕ провал». Засчитывается только согласие знака по символам.")
    L.append("")
    L.append("%-40s %9s %7s %7s %s" % ("параметр", "ср.разн", "симв +", "симв -", "вердикт"))
    ordered = sorted(res.items(), key=lambda kv: -abs(kv[1][0]))
    for k, (dd, pos, neg, n) in ordered[:a.top]:
        agree = (pos >= n - 1 and neg == 0) or (neg >= n - 1 and pos == 0)
        verdict = "СОГЛАСЕН по символам (%d)" % n if agree else "не согласен"
        L.append("%-40s %+9.0f %7d %7d  %s" % (k[:40], dd, pos, neg, verdict))
    L.append("")
    L.append("ЧИТАТЬ ТАК: параметр засчитывается, если знак корреляции совпадает")
    L.append("на всех символах кроме одного. Средний rho без такого согласия - это")
    L.append("агрегат, а не находка. Согласованный параметр с |rho| заметно выше")
    L.append("случайного порога - кандидат в целевую функцию: он покупает ДЕШЁВУЮ")
    L.append("смерть, а именно она отличает победителя от проигравшего.")

    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
