# -*- coding: utf-8 -*-
"""T-526, part 2A: three RULES of selection judged by where their pick stands on the OTHER era.

Part 1 (scripts/t526_floor_transfer.py) found that the order of the candidates by the floor and by the income carries between eras far more often than their ratio does. This
instrument turns that into the question a campaign asks: pick ONE candidate on era A by a rule, then look where it stands among the other candidates on era B. The rules:

  R  the best yearly ratio on A (today's practice);
  F  the lowest floor on A among the candidates whose income is not below the pool median (an income gate);
  I  the highest income on A among the candidates whose floor is not above the pool median (a floor gate).

The STANDING of a pick on B is the share of the OTHER candidates it beats (a tie counts half). A random pick stands at 0.5 on average, so the standing carries its own control. The
verdict is PAIRED by cell (leg, direction): won / lost / tied against the control and against another rule; sums and medians are reference only. The income and the floor standings
are printed apart (which half of the ratio moved), and so are the trades of the pick against the pool median (a ratio bought with more trades is not the same ratio).

The champion is in NEITHER set: the campaign chose it on the whole window, so on one of the two eras it is an in-sample comparator (constitution: the comparator must be built on the
same half as the arms). The gates are the pool MEDIAN - one value fixed before the count; the quartile gates are printed as reference and take no part in the verdict (a threshold
found by search is not allowed without the pre-check). Both directions of every split are cells of their own and are reported apart.

Predictions of T-526 (predict_1002e, g1-g6) are scored by number at the end of the report. No new runs: the cells are the cached metrics of T-509.

    python -X utf8 scripts/t526_selectors.py                       # prints and writes docs/reports/T526_selectors.txt
    python -X utf8 scripts/t526_selectors.py --legs USDJPY,AUDCAD
    python -X utf8 scripts/t526_selectors.py --self-test
"""
# table:ok - the table judges selection rules by the standing of their pick, paired by cell; the decomposition and the trades are columns of it, not a lever run
import argparse
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD")
ERAS = ("early", "mid", "ours")
DIRECTIONS = (("early", "mid"), ("mid", "early"), ("early", "ours"), ("ours", "early"), ("mid", "ours"), ("ours", "mid"))
EXCLUDE = ("champion", "noop")
RULES = (("R", "годовое отношение (нынешняя практика)"), ("F", "пол первым, ворота по доходу"), ("I", "доход первым, ворота по полу"))
MIN_POOL = 8                    # fewer candidates than this make a standing meaningless
GATE_Q = 0.5                    # the verdict's gate: the pool median, fixed before the count


def _ok(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def quantile(xs, q: float) -> float:
    """Linear-interpolation quantile (q in 0..1) of a list."""
    s = sorted(xs)
    if not s:
        raise ValueError("empty")
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def standing(v: float, others, higher_better: bool = True):
    """The share of `others` that `v` beats; a tie counts half. None when there is nobody to beat."""
    others = list(others)
    if not others:
        return None
    s = 0.0
    for o in others:
        if o == v:
            s += 0.5
        elif ((v > o) if higher_better else (v < o)):
            s += 1.0
    return s / len(others)


def pool(table: dict, a: str, b: str) -> list:
    """The candidates that have finite income, floor and yearly ratio in BOTH eras; the champion and the no-op out. Sorted by name (the tie-break of every rule)."""
    names = []
    for nm, v in table.items():
        if nm in EXCLUDE:
            continue
        if all(e in v and all(_ok(v[e].get(k)) for k in ("income", "floor", "yearly")) for e in (a, b)):
            names.append(nm)
    return sorted(names)


def choose(table: dict, names: list, a: str, rule: str, q: float = GATE_Q) -> str:
    """The pick of `rule` on era `a` among `names`. R: best yearly ratio. F: lowest floor among those with income at or above the q-quantile of the pool's income. I: highest income
    among those with floor at or below the (1 - q)-quantile of the pool's floor. Ties go to the first name in sorted order."""
    inc = {nm: table[nm][a]["income"] for nm in names}
    flo = {nm: table[nm][a]["floor"] for nm in names}
    yr = {nm: table[nm][a]["yearly"] for nm in names}
    if rule == "R":
        return min(names, key=lambda nm: (-yr[nm], nm))
    if rule == "F":
        gate = quantile(list(inc.values()), q)
        ok = [nm for nm in names if inc[nm] >= gate]
        return min(ok, key=lambda nm: (flo[nm], nm))
    if rule == "I":
        gate = quantile(list(flo.values()), 1.0 - q)
        ok = [nm for nm in names if flo[nm] <= gate]
        return min(ok, key=lambda nm: (-inc[nm], nm))
    raise ValueError("unknown rule %r" % rule)


def judge(table: dict, names: list, b: str, pick: str) -> dict:
    """Where `pick` stands on era `b` among the others: the standing by ratio, by income and by floor (all oriented so that higher is better), the raw numbers, and the trades of the pick
    against the pool median."""
    others = [nm for nm in names if nm != pick]
    t = table[pick][b]
    d = {"pick": pick, "yearly": t["yearly"], "income": t["income"], "floor": t["floor"], "trades": t.get("trades"),
         "s_yearly": standing(t["yearly"], [table[o][b]["yearly"] for o in others], True),
         "s_income": standing(t["income"], [table[o][b]["income"] for o in others], True),
         "s_floor": standing(t["floor"], [table[o][b]["floor"] for o in others], False),
         "pool_median_yearly": statistics.median([table[nm][b]["yearly"] for nm in names])}
    tr = [table[nm][b].get("trades") for nm in names]
    tr = [x for x in tr if _ok(x)]
    med = statistics.median(tr) if tr else None
    d["trades_ratio"] = (t["trades"] / med) if (_ok(t.get("trades")) and med and med > 0) else None
    return d


def cells_of(tabs: dict, q: float = GATE_Q) -> list:
    """One cell per (leg, direction): the pool size and, per rule, the pick judged on the target era. Cells with fewer than MIN_POOL candidates are left out."""
    out = []
    for leg, tab in tabs.items():
        for a, b in DIRECTIONS:
            names = pool(tab, a, b)
            if len(names) < MIN_POOL:
                continue
            row = {"leg": leg, "dir": (a, b), "n": len(names)}
            for rule, _ in RULES:
                row[rule] = judge(tab, names, b, choose(tab, names, a, rule, q))
            out.append(row)
    return out


def vs_control(cells: list, rule: str, key: str = "s_yearly") -> tuple:
    """(above 0.5, below 0.5, exactly 0.5) of the standing of `rule` over the cells: the pick against a random pick."""
    w = sum(1 for c in cells if c[rule][key] is not None and c[rule][key] > 0.5)
    l = sum(1 for c in cells if c[rule][key] is not None and c[rule][key] < 0.5)
    return w, l, len(cells) - w - l


def paired(cells: list, x: str, y: str, key: str = "s_yearly") -> tuple:
    """(x better, y better, tied) over the cells; a coincident pick has an equal standing and is a tie."""
    w = l = t = 0
    for c in cells:
        dx, dy = c[x][key], c[y][key]
        if dx is None or dy is None or abs(dx - dy) < 1e-12:
            t += 1
        elif dx > dy:
            w += 1
        else:
            l += 1
    return w, l, t


def share(w: int, l: int):
    return w / float(w + l) if (w + l) else None


def hit_rate(cells: list, rule: str, key: str = "s_yearly"):
    w, _l, _t = vs_control(cells, rule, key)
    return w / float(len(cells)) if cells else None


def strata(cells: list, per_leg: dict, rule: str) -> dict:
    """The hit rate of `rule` (standing by ratio above 0.5) split by the part-1 pre-check of the SAME direction: the ratio allowed or not; floor AND income allowed or not."""
    ratio_yes, ratio_no, both_yes, both_no = [], [], [], []
    for c in cells:
        res = per_leg.get(c["leg"], {}).get(c["dir"])
        if res is None:
            continue
        (ratio_yes if res["yearly"]["allowed"] else ratio_no).append(c)
        (both_yes if (res["floor"]["allowed"] and res["income"]["allowed"]) else both_no).append(c)
    return {"ratio_yes": ratio_yes, "ratio_no": ratio_no, "both_yes": both_yes, "both_no": both_no}


def exante(cells: list, per_leg: dict, rule: str = "R") -> dict:
    """EXPLORATORY, named after the cells had been seen: the part-1 pre-check of the HISTORY pair (early, mid) - it never touches our tape - against where the rule's pick from early and from
    mid stands on OUR tape. One row per leg that has both cells; the tallies are (cells, standing above 0.5) for the legs whose gate is allowed and for the others."""
    by = {(c["leg"], c["dir"]): c for c in cells}
    rows = []
    for leg, dec in per_leg.items():
        ce, cm, g = by.get((leg, ("early", "ours"))), by.get((leg, ("mid", "ours"))), dec.get(("early", "mid"))
        if ce is None or cm is None or g is None:
            continue
        rows.append({"leg": leg, "gate": bool(g["yearly"]["allowed"]), "s_early": ce[rule]["s_yearly"], "s_mid": cm[rule]["s_yearly"]})

    def tally(sel):
        vals = [v for r in sel for v in (r["s_early"], r["s_mid"]) if v is not None]
        return len(vals), sum(1 for v in vals if v > 0.5)
    return {"rows": rows, "yes": tally([r for r in rows if r["gate"]]), "no": tally([r for r in rows if not r["gate"]])}


def h1_verdict(row: dict) -> str:
    """The forward check of predict_1002f for ONE leg (a row of exante): with the history gate allowed both picks must stand above 0.5 on our tape (h1); without it there is no forecast (h2)."""
    if not row["gate"]:
        return "ворота по (early, mid) НЕ разрешены: прогноза нет (h2); положения %s / %s справкой" % (_num(row["s_early"]), _num(row["s_mid"]))
    ok = all(v is not None and v > 0.5 for v in (row["s_early"], row["s_mid"]))
    return "ворота РАЗРЕШЕНЫ: h1 %s (R из early %s, из mid %s на ours)" % ("СБЫЛОСЬ" if ok else "ПРОМАХ", _num(row["s_early"]), _num(row["s_mid"]))


def median_of(cells: list, rule: str, key: str):
    xs = [c[rule][key] for c in cells if c[rule].get(key) is not None and _ok(c[rule][key])]
    return statistics.median(xs) if xs else None


def score(cells: list, per_leg: dict) -> list:
    """The pre-registered predictions of T-526 (predict_1002e, g1-g6) against the cells."""
    n = len(cells)
    out = []
    w1, _l1, _t1 = vs_control(cells, "F")
    need1 = int(round(29 * n / 48.0))
    out.append(("g1 F: положение по отношению выше 0.5 не менее чем в %d ячейках из %d" % (need1, n), "СБЫЛОСЬ" if w1 >= need1 else "ПРОМАХ: %d" % w1))
    w2, l2, t2 = paired(cells, "F", "R")
    sh2 = share(w2, l2)
    out.append(("g2 парно F против R: F больше и доля не менее 55% ячеек без ничьей", "СБЫЛОСЬ" if (w2 > l2 and sh2 is not None and sh2 >= 0.55) else "ПРОМАХ: F %d, R %d, ничьих %d" % (w2, l2, t2)))
    st = strata(cells, per_leg, "R")
    ya, na = hit_rate(st["ratio_yes"], "R"), hit_rate(st["ratio_no"], "R")
    gap = (ya - na) if (ya is not None and na is not None) else None
    out.append(("g3 предпроверка согласуется: доля попаданий R там, где отношение разрешено, выше доли в остальных не менее чем на 10 п.п.",
                "СБЫЛОСЬ" if (gap is not None and gap >= 0.10) else "ПРОМАХ: %s и %s, разрыв %s" % (("%.0f%%" % (100 * ya)) if ya is not None else "-", ("%.0f%%" % (100 * na)) if na is not None else "-",
                                                                                                    ("%+.0f п.п." % (100 * gap)) if gap is not None else "-")))
    w4, l4, t4 = paired(cells, "F", "R", "s_floor")
    sh4 = share(w4, l4)
    out.append(("g4 пол выбранного F лучше пола выбранного R не менее чем в 60% ячеек без ничьей", "СБЫЛОСЬ" if (sh4 is not None and sh4 >= 0.60) else "ПРОМАХ: F %d, R %d, ничьих %d" % (w4, l4, t4)))
    med5 = median_of(cells, "F", "trades_ratio")
    out.append(("g5 медиана отношения сделок выбранного F к медиане набора между 0.5 и 1.2", "СБЫЛОСЬ" if (med5 is not None and 0.5 <= med5 <= 1.2) else "ПРОМАХ: %s" % (("%.2f" % med5) if med5 is not None else "-")))
    w6, l6, t6 = paired(cells, "I", "F")
    sh6 = share(w6, l6)
    out.append(("g6 I выигрывает у F не более чем в 40% ячеек без ничьей", "СБЫЛОСЬ" if (sh6 is not None and sh6 <= 0.40) else "ПРОМАХ: I %d, F %d, ничьих %d" % (w6, l6, t6)))
    return out


def _pct(x) -> str:
    return ("%3.0f%%" % (100.0 * x)) if x is not None else "  - "


def _num(x, spec="%.2f") -> str:
    return (spec % x) if x is not None else "-"


def render(cells: list, per_leg: dict, tabs: dict, legs=None, source: str = "pool") -> str:
    import provenance
    legs = list(legs or tabs.keys())
    n = len(cells)
    fresh = source == "fresh"
    L = [("T-528 ЭТАП 0Б: ТРИ ПРАВИЛА ОТБОРА (R, F, I), СУДИМЫЕ ПО ТОМУ, ГДЕ ИХ ВЫБОР СТОИТ НА ДРУГОЙ ЭПОХЕ, НА СВЕЖЕМ СЛУЧАЙНОМ НАБОРЕ (прибор T-526 части 2А, источник fresh)" if fresh else
          "T-526 ЧАСТЬ 2А: ТРИ ПРАВИЛА ОТБОРА, СУДИМЫЕ ПО ТОМУ, ГДЕ ИХ ВЫБОР СТОИТ НА ДРУГОЙ ЭПОХЕ"),
         provenance.stamp(profile=("кэши метрик свежего набора (logs/t509/metrics_fresh_<нога>.json), 60 случайных кандидатов на пару без ворот и отбора (сид 1004), чемпион исключён, эпохи early/mid Dukascopy и ours" if fresh else
                                   "кэши метрик T-509 (logs/t509/metrics_<нога>.json), кандидаты пула паспортной кампании без чемпиона, эпохи early/mid Dukascopy и ours"),
                          units={"положение": "доля ОСТАЛЬНЫХ кандидатов, которых выбранный обошёл на целевой эпохе (ничья - половина); случайный выбор стоит на 0.5",
                                 "ворота": "медиана набора по эпохе выбора, одно значение до счёта"},
                          window="early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15",
                          source="scripts/t526_selectors.py" + (" --source fresh" if fresh else "")), ""]
    L.append("ПРАВИЛА: " + "; ".join("%s - %s" % (k, d) for k, d in RULES) + ". Ячейка = (нога, направление A -> B): выбор на A, суд на B. Ячеек %d, ног %d, размер набора %s-%s." % (
        n, len(legs), min((c["n"] for c in cells), default=0), max((c["n"] for c in cells), default=0)))
    L.append("")
    L.append("1. КАЖДОЕ ПРАВИЛО ПРОТИВ СЛУЧАЙНОГО ВЫБОРА (положение по годовому отношению на целевой эпохе выше 0.5 - выиграло, ниже - проиграло)")
    L.append("   %-4s | %5s | %-24s | %-6s | %-34s | %s" % ("", "ячеек", "выше / ниже / ровно 0.5", "доля", "медианы положения: отношение / доход / пол", "медиана сделок к набору"))
    for rule, _ in RULES:
        w, l, t = vs_control(cells, rule)
        L.append("   %-4s | %5d | %-24s | %-6s | %-34s | %s" % (rule, n, "%d / %d / %d" % (w, l, t), _pct(hit_rate(cells, rule)).strip(),
                                                                "%s / %s / %s" % (_num(median_of(cells, rule, "s_yearly")), _num(median_of(cells, rule, "s_income")), _num(median_of(cells, rule, "s_floor"))),
                                                                _num(median_of(cells, rule, "trades_ratio")) + "x"))
    L.append("")
    L.append("2. ПАРНОЕ СРАВНЕНИЕ ПРАВИЛ ПО ЯЧЕЙКАМ (выбор X лучше / выбор Y лучше / ничья; ничья - в том числе совпавший выбор). Вердикт - счёт по отношению; доход и пол - РАЗЛОЖЕНИЕ: какая половина сдвинулась")
    L.append("   %-10s | %-26s | %-26s | %-26s" % ("пара X : Y", "по отношению", "по доходу (положение)", "по полу (положение)"))
    for x, y in (("F", "R"), ("I", "R"), ("F", "I")):
        cols = []
        for key in ("s_yearly", "s_income", "s_floor"):
            w, l, t = paired(cells, x, y, key)
            cols.append("%d / %d / %d  (доля X %s)" % (w, l, t, _pct(share(w, l)).strip()))
        L.append("   %-10s | %-26s | %-26s | %-26s" % ("%s : %s" % (x, y), cols[0], cols[1], cols[2]))
    L.append("")
    L.append("3. ОБЕ СТОРОНЫ КАЖДОГО РАЗДЕЛЕНИЯ ОТДЕЛЬНО (доля ячеек с положением по отношению выше 0.5; ног в направлении %d)" % len(legs))
    L.append("   %-14s | %-10s | %-10s | %-10s" % ("направление", "R", "F", "I"))
    for d in DIRECTIONS:
        sub = [c for c in cells if c["dir"] == d]
        L.append("   %-14s | %-10s | %-10s | %-10s" % ("%s -> %s" % d, *("%d из %d" % (vs_control(sub, r)[0], len(sub)) for r, _ in RULES)))
    L.append("")
    L.append("4. ПО НОГАМ (в скольких направлениях из шести положение по отношению выше 0.5; справа парный счёт по отношению: выбор первого правила лучше / хуже / ничья)")
    L.append("   %-8s | %-6s | %-6s | %-6s | %-12s | %-12s" % ("нога", "R", "F", "I", "F : R", "I : F"))
    for leg in legs:
        sub = [c for c in cells if c["leg"] == leg]
        if sub:
            L.append("   %-8s | %-6s | %-6s | %-6s | %-12s | %-12s" % (leg, *("%d из %d" % (vs_control(sub, r)[0], len(sub)) for r, _ in RULES), "%d / %d / %d" % paired(sub, "F", "R"), "%d / %d / %d" % paired(sub, "I", "F")))
    L.append("")
    L.append("5. СОГЛАСУЕТСЯ ЛИ ПРЕДПРОВЕРКА С ИСХОДОМ (ворота части 1 того же направления: rho больше 0.4 и drift/spread меньше 1.0)")
    sr = strata(cells, per_leg, "R")
    for rule, label in (("R", "R, ворота по ОТНОШЕНИЮ"),):
        L.append("   %s: разрешено в %d ячейках - попаданий %s; не разрешено в %d - попаданий %s" % (label, len(sr["ratio_yes"]), _pct(hit_rate(sr["ratio_yes"], rule)).strip(), len(sr["ratio_no"]), _pct(hit_rate(sr["ratio_no"], rule)).strip()))
    for rule in ("F", "I"):
        L.append("   %s, ворота по ПОЛУ И ДОХОДУ вместе: разрешены в %d ячейках - попаданий %s; иначе в %d - попаданий %s" % (rule, len(sr["both_yes"]), _pct(hit_rate(sr["both_yes"], rule)).strip(), len(sr["both_no"]), _pct(hit_rate(sr["both_no"], rule)).strip()))
    L.append("")
    L.append("6. СПРАВКА, В ВЕРДИКТЕ НЕ УЧАСТВУЕТ: другие ворота (доля попаданий по отношению; порог не подбирался, значения заданы заранее и печатаются все)")
    for q in (0.25, 0.75):
        alt = cells_of(tabs, q)
        L.append("   ворота на квантиле %.2f пула: F %s, I %s (ячеек %d)" % (q, _pct(hit_rate(alt, "F")).strip(), _pct(hit_rate(alt, "I")).strip(), len(alt)))
    L.append("")
    L.append("7. ЯЧЕЙКИ (положение: отношение / доход / пол, сделки выбранного к медиане набора; для сверки счёта)")
    L.append("   %-8s %-14s %3s | %-24s | %-24s | %-24s" % ("нога", "направление", "n", "R", "F", "I"))
    for c in cells:
        cols = []
        for rule, _ in RULES:
            d = c[rule]
            cols.append("%s/%s/%s %s" % (_num(d["s_yearly"]), _num(d["s_income"]), _num(d["s_floor"]), (_num(d["trades_ratio"], "%.1f") + "x") if d["trades_ratio"] is not None else "-"))
        L.append("   %-8s %-14s %3d | %-24s | %-24s | %-24s" % (c["leg"], "%s -> %s" % c["dir"], c["n"], *cols))
    L.append("")
    ex = exante(cells, per_leg)
    L.append("8. РАЗВЕДКА, НЕ ПРЕДСКАЗАНА ЗАРАНЕЕ (названа ПОСЛЕ просмотра ячеек): ворота годового отношения по паре ИСТОРИИ (early, mid) - они не трогают нашу ленту - против того, где выбор правила R из early и из mid")
    L.append("   стоит на НАШЕЙ ленте. В разделе 5 ворота и исход считаны на одних и тех же ячейках (согласие, не прогноз); здесь исход судится на эпохе, которой в воротах нет.")
    L.append("   %-8s | %-22s | %-18s | %-18s" % ("нога", "ворота (early, mid)", "R из early на ours", "R из mid на ours"))
    for r in ex["rows"]:
        L.append("   %-8s | %-22s | %-18s | %-18s" % (r["leg"], "РАЗРЕШЕНЫ" if r["gate"] else "нет", _num(r["s_early"]), _num(r["s_mid"])))
    ky, hy = ex["yes"]
    kn, hn = ex["no"]
    registered = set(legs) == set(LEGS)
    if registered:
        L.append("   ворота разрешены у ног, дающих %d ячеек: положение выше 0.5 в %d; не разрешены (%d ячеек): в %d. Это описание восьми ног, не проверка: проверка - новые ноги (predict_1002f)." % (ky, hy, kn, hn))
    else:
        L.append("   ворота разрешены у ног, дающих %d ячеек: положение выше 0.5 в %d; не разрешены (%d ячеек): в %d." % (ky, hy, kn, hn))
        L.append("   ПРОВЕРКА ВПЕРЁД (predict_1002f, правило выведено на восьми ногах): h1 - у ноги с РАЗРЕШЁННЫМИ воротами обе ячейки R выше 0.5; h2 - без разрешения прогноза нет, промаха быть не может.")
        for r in ex["rows"]:
            L.append("      %-8s %s" % (r["leg"], h1_verdict(r)))
    L.append("")
    if registered:
        L.append("ПРЕДСКАЗАНИЯ T-526 ЧАСТИ 2А (predict_1002e, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
        for what, res in score(cells, per_leg):
            L.append("   (%s) - %s" % (what, res))
    else:
        L.append("ПРЕДСКАЗАНИЯ T-526 ЧАСТИ 2А (predict_1002e, g1-g6) записаны для восьми ног; для набора ног %s не считаются, здесь действует только проверка вперёд раздела 8." % ", ".join(legs))
    if fresh:
        L.append("ГРАНИЦА КОРПУСА: %d пар из пилота (не десять), три эпохи на ДВУХ лентах (early и mid - Dukascopy, ours - лента Робо, провайдер смешан с эпохой), 60 случайных конфигов на пару, чемпион исключён; ячейки одной ноги зависимы (симметрия направлений), поэтому счёт по ячейкам читается вместе со счётом по ногам (раздел 4); %d ячеек - направление, не доказательство. Предсказание по этому набору записано до счёта в задаче T-528 (predict_1004w)." % (len(legs), n))
        return "\n".join(L) + "\n"
    L.append("ГРАНИЦА КОРПУСА: восемь ног, три эпохи на ДВУХ лентах (early и mid - Dukascopy, ours - лента Робо, провайдер смешан с эпохой, T-530 dn-01 D3); ячейки одной ноги зависимы (симметрия направлений), поэтому счёт по ячейкам читается вместе со счётом по ногам (раздел 4).")
    return "\n".join(L) + "\n"


LEGS9 = LEGS + ("GBPNZD",)
FRESH_LEGS = ("USDJPY", "NZDCHF", "GBPCAD")          # the pairs of the T-528 stage 0b pilot, the only ones with a fresh set
MULTI_RULES = (("A", "среднее двух эпох выбора (стандартизовано в эре)"), ("M", "наименьшее из двух эпох выбора (maximin)"), ("S", "одна эпоха: нынешняя практика"))


def pool3(table: dict) -> list:
    """The candidates with finite income, floor and yearly ratio in ALL THREE eras (the champion and the no-op out), sorted by name: the pool every fold of the multi-era test shares."""
    names = []
    for nm, v in table.items():
        if nm in EXCLUDE:
            continue
        if all(e in v and all(_ok(v[e].get(k)) for k in ("income", "floor", "yearly")) for e in ERAS):
            names.append(nm)
    return sorted(names)


def multi_pick(table: dict, names: list, train, rule: str):
    """The pick of a MULTI-ERA rule: A - the largest mean, M - the largest minimum, of the yearly ratios on the training eras, each STANDARDISED inside its era (median and IQR: a level shift
    common to the candidates is not a price of transfer). S - the largest RAW yearly ratio on ONE era (`train` is a single era name): today's practice. None when an era has no spread."""
    if rule == "S":
        return min(names, key=lambda nm: (-table[nm][train]["yearly"], nm))
    import t509_rank_transfer as T509
    z = {}
    for e in train:
        zz = T509._z([table[nm][e]["yearly"] for nm in names])
        if zz is None:
            return None
        z[e] = dict(zip(names, zz))
    if rule == "A":
        return min(names, key=lambda nm: (-sum(z[e][nm] for e in train) / float(len(train)), nm))
    if rule == "M":
        return min(names, key=lambda nm: (-min(z[e][nm] for e in train), nm))
    raise ValueError("unknown rule %r" % rule)


def fold_cells(tabs: dict) -> list:
    """One cell per (leg, HELD-OUT era): the rules A and M pick on the two other eras, S (today's practice) on the single era 'ours' (on 'mid' when 'ours' is the held-out one), and every pick
    is judged on the held-out era among the other candidates. The champion is in no set."""
    out = []
    for leg, tab in tabs.items():
        names = pool3(tab)
        if len(names) < MIN_POOL:
            continue
        for held in ERAS:
            train = tuple(e for e in ERAS if e != held)
            base = "ours" if held != "ours" else "mid"
            picks = {r: multi_pick(tab, names, train, r) for r in ("A", "M")}
            if any(p is None for p in picks.values()):
                continue
            row = {"leg": leg, "held": held, "train": train, "n": len(names), "base": base}
            for r, p in picks.items():
                row[r] = judge(tab, names, held, p)
            row["S"] = judge(tab, names, held, multi_pick(tab, names, base, "S"))
            out.append(row)
    return out


def score_multi(cells: list, per_leg: dict) -> list:
    """The pre-registered predictions of T-526 part 2C (predict_1002g, m1-m6) against the fold cells."""
    n = len(cells)
    out = []
    need = int(round(17 * n / 27.0))
    w1 = vs_control(cells, "A")[0]
    out.append(("m1 A: положение по отношению выше 0.5 не менее чем в %d ячейках из %d" % (need, n), "СБЫЛОСЬ" if w1 >= need else "ПРОМАХ: %d" % w1))
    w2 = vs_control(cells, "M")[0]
    out.append(("m2 M: то же, не менее %d из %d" % (need, n), "СБЫЛОСЬ" if w2 >= need else "ПРОМАХ: %d" % w2))
    sub = [c for c in cells if c["held"] in ("early", "mid")]
    w3, l3, t3 = paired(sub, "A", "S")
    sh3 = share(w3, l3)
    out.append(("m3 парно A против S на отложенных early и mid: A больше и доля не менее 55% ячеек без ничьей", "СБЫЛОСЬ" if (w3 > l3 and sh3 is not None and sh3 >= 0.55) else "ПРОМАХ: A %d, S %d, ничьих %d" % (w3, l3, t3)))
    w4, l4, t4 = paired(cells, "M", "A")
    sh4 = share(w4, l4)
    out.append(("m4 парно M против A: доля M не более 50% ячеек без ничьей", "СБЫЛОСЬ" if (sh4 is not None and sh4 <= 0.50) else "ПРОМАХ: M %d, A %d, ничьих %d" % (w4, l4, t4)))
    ours = [c for c in cells if c["held"] == "ours"]
    allowed = [c for c in ours if per_leg.get(c["leg"], {}).get(("early", "mid"), {}).get("yearly", {}).get("allowed")]
    other = [c for c in ours if c not in allowed]
    ha, ho = vs_control(allowed, "A")[0], vs_control(other, "A")[0]
    out.append(("m5 на отложенной ours A выше 0.5 не менее чем у 2 из %d пар с воротами истории и не более чем у 4 из %d остальных" % (len(allowed), len(other)),
                "СБЫЛОСЬ" if (ha >= min(2, len(allowed)) and ho <= 4) else "ПРОМАХ: у пар с воротами %d из %d, у остальных %d из %d" % (ha, len(allowed), ho, len(other))))
    mid = [c for c in cells if c["held"] == "mid"]
    over = [(c["leg"], r, c[r]["yearly"]) for c in mid for r in ("A", "M") if c[r]["yearly"] >= 0.8]
    out.append(("m6 ни один выбор A или M на отложенной mid не даёт абсолютного годового отношения 0.8 и выше", "СБЫЛОСЬ" if not over else "ПРОМАХ: " + ", ".join("%s %s %.2f" % x for x in over)))
    return out


def render_multi(cells: list, per_leg: dict, legs, source: str = "pool") -> str:
    import provenance
    n = len(cells)
    fresh = source == "fresh"
    L = [("T-528 ЭТАП 0Б: ОТБОР ПО ДВУМ ЭПОХАМ, СУДИМЫЙ НА ТРЕТЬЕЙ, НА СВЕЖЕМ СЛУЧАЙНОМ НАБОРЕ (прибор T-526 части 2С, источник fresh)" if fresh else
          "T-526 ЧАСТЬ 2С: ОТБОР ПО НЕСКОЛЬКИМ ЭПОХАМ, СУДИМЫЙ НА ТРЕТЬЕЙ (вопрос оператора 02.10: кампания оптимизации на всей истории)"),
         provenance.stamp(profile=("кэши метрик свежего набора (logs/t509/metrics_fresh_<нога>.json), 60 случайных кандидатов на пару без ворот и отбора (сид 1004), чемпион исключён, эпохи early/mid Dukascopy и ours" if fresh else
                                   "кэши метрик T-509 (logs/t509/metrics_<нога>.json), наборы кандидатов пула паспортной кампании без чемпиона, эпохи early/mid Dukascopy и ours"),
                          units={"положение": "доля ОСТАЛЬНЫХ кандидатов, которых выбранный обошёл на ОТЛОЖЕННОЙ эпохе (ничья - половина); случайный выбор стоит на 0.5",
                                 "выбор": "A, M - по двум другим эпохам на значениях, стандартизованных в эре; S - по одной эпохе на сыром годовом отношении"},
                          window="early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15",
                          source="scripts/t526_selectors.py --multiera" + (" --source fresh" if fresh else "")), ""]
    L.append("ПРАВИЛА: " + "; ".join("%s - %s" % (k, d) for k, d in MULTI_RULES) + ". Ячейка = (нога, ОТЛОЖЕННАЯ эпоха): выбор по двум другим, суд на отложенной; S выбирает по 'ours' (для отложенной ours - по 'mid'). Ячеек %d, ног %d." % (n, len(legs)))
    L.append("")
    L.append("1. КАЖДОЕ ПРАВИЛО ПРОТИВ СЛУЧАЙНОГО ВЫБОРА (положение по годовому отношению на отложенной эпохе выше 0.5 - выиграло)")
    L.append("   %-4s | %5s | %-24s | %-6s | %-34s | %s" % ("", "ячеек", "выше / ниже / ровно 0.5", "доля", "медианы положения: отношение / доход / пол", "медиана сделок к набору"))
    for rule, _ in MULTI_RULES:
        w, l, t = vs_control(cells, rule)
        L.append("   %-4s | %5d | %-24s | %-6s | %-34s | %s" % (rule, n, "%d / %d / %d" % (w, l, t), _pct(hit_rate(cells, rule)).strip(),
                                                                "%s / %s / %s" % (_num(median_of(cells, rule, "s_yearly")), _num(median_of(cells, rule, "s_income")), _num(median_of(cells, rule, "s_floor"))),
                                                                _num(median_of(cells, rule, "trades_ratio")) + "x"))
    L.append("")
    L.append("2. ПАРНОЕ СРАВНЕНИЕ (выбор X лучше / выбор Y лучше / ничья); вердикт - по отношению, доход и пол - разложение")
    L.append("   %-34s | %-26s | %-26s | %-26s" % ("пара X : Y, ячейки", "по отношению", "по доходу (положение)", "по полу (положение)"))
    sub = [c for c in cells if c["held"] in ("early", "mid")]
    for label, cs, x, y in (("A : S, отложенные early и mid", sub, "A", "S"), ("A : S, все ячейки", cells, "A", "S"), ("M : A, все ячейки", cells, "M", "A"), ("M : S, отложенные early и mid", sub, "M", "S")):
        cols = []
        for key in ("s_yearly", "s_income", "s_floor"):
            w, l, t = paired(cs, x, y, key)
            cols.append("%d / %d / %d  (доля X %s)" % (w, l, t, _pct(share(w, l)).strip()))
        L.append("   %-34s | %-26s | %-26s | %-26s" % (label + " (%d)" % len(cs), cols[0], cols[1], cols[2]))
    L.append("")
    L.append("3. ТРИ ОТЛОЖЕННЫЕ ЭПОХИ ОТДЕЛЬНО (в скольких из %d пар положение по отношению выше 0.5)" % len(legs))
    L.append("   %-14s | %-8s | %-8s | %-8s" % ("отложена", "A", "M", "S"))
    for held in ERAS:
        cs = [c for c in cells if c["held"] == held]
        L.append("   %-14s | %-8s | %-8s | %-8s" % (held, *("%d из %d" % (vs_control(cs, r)[0], len(cs)) for r, _ in MULTI_RULES)))
    L.append("")
    L.append("4. ПО НОГАМ (в скольких из трёх отложенных эпох положение выше 0.5; ворота истории (early, mid) части 1)")
    L.append("   %-8s | %-6s | %-6s | %-6s | %-s" % ("нога", "A", "M", "S", "ворота (early, mid)"))
    for leg in legs:
        cs = [c for c in cells if c["leg"] == leg]
        if cs:
            gate = per_leg.get(leg, {}).get(("early", "mid"), {}).get("yearly", {}).get("allowed")
            L.append("   %-8s | %-6s | %-6s | %-6s | %s" % (leg, *("%d из %d" % (vs_control(cs, r)[0], len(cs)) for r, _ in MULTI_RULES), "РАЗРЕШЕНЫ" if gate else "нет"))
    L.append("")
    L.append("5. ЯЧЕЙКИ (положение: отношение / доход / пол, сделки к набору; в скобках абсолютное годовое отношение выбора на отложенной эпохе)")
    L.append("   %-8s %-9s %3s | %-30s | %-30s | %-30s" % ("нога", "отложена", "n", "A", "M", "S"))
    for c in cells:
        cols = []
        for rule, _ in MULTI_RULES:
            d = c[rule]
            cols.append("%s/%s/%s %s (%s)" % (_num(d["s_yearly"]), _num(d["s_income"]), _num(d["s_floor"]), (_num(d["trades_ratio"], "%.1f") + "x") if d["trades_ratio"] is not None else "-", _num(d["yearly"])))
        L.append("   %-8s %-9s %3d | %-30s | %-30s | %-30s" % (c["leg"], c["held"], c["n"], *cols))
    L.append("")
    if fresh:
        L.append("ПРЕДСКАЗАНИЯ T-526 ЧАСТИ 2С записаны для пула и здесь НЕ считаются; предсказание по свежему набору записано до счёта в задаче T-528 (predict_1004y) и судится там по числам этого отчёта.")
        L.append("ГРАНИЦА КОРПУСА: %d пар из пилота (не десять), три эпохи на ДВУХ лентах (early и mid - Dukascopy, ours - лента Робо, провайдер смешан с эпохой), ячейки пары зависимы (читать вместе с разделом 4), 60 случайных конфигов на пару, чемпион исключён; %d ячеек - направление, не доказательство." % (len(legs), n))
        return "\n".join(L) + "\n"
    L.append("ПРЕДСКАЗАНИЯ T-526 ЧАСТИ 2С (predict_1002g, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, res in score_multi(cells, per_leg):
        L.append("   (%s) - %s" % (what, res))
    L.append("ГРАНИЦА КОРПУСА: девять пар, три эпохи на ДВУХ лентах (early и mid - Dukascopy, ours - лента Робо, провайдер смешан с эпохой, T-530 dn-01 D3), ячейки пары зависимы (читать вместе с разделом 4); наборы по 24-30 конфигов одного пула, чемпион исключён (внутривыборочный на одной из эпох).")
    L.append("СИЛА ВЫВОДА ПРО maximin (поправка T-530, dn-01 D6 и dn-05 F5): против одной эпохи 11 - 3 (p 0.057 двусторонний), против среднего 13 - 6 (p 0.17); 9 зависимых пар, правило выбрано ПОСЛЕ промаха m4, а M и S различаются и информацией (две эпохи против одной), не только правилом: это зацепка для проверки вперёд, не доказанный критерий.")
    return "\n".join(L) + "\n"


def collect(legs, source: str = "pool") -> tuple:
    import t526_floor_transfer as P1
    per_leg, tabs = P1.collect(legs, source)
    return per_leg, tabs


def _synthetic(rnd, n=20):
    """A leg whose candidates differ by a hidden 'quality' that the FLOOR reveals in every era (a rank-preserving floor) and the INCOME does not (unrelated between eras)."""
    table = {}
    for i in range(n):
        base = rnd.uniform(1000, 9000)
        table["c%02d" % i] = {e: {"floor": base * (1.0 + 2 * k) * rnd.uniform(0.97, 1.03), "income": rnd.uniform(500, 3000), "trades": 100 + i, "yearly": None} for k, e in enumerate(ERAS)}
        for e in ERAS:
            table["c%02d" % i][e]["yearly"] = table["c%02d" % i][e]["income"] / table["c%02d" % i][e]["floor"]
    table["champion"] = {e: {"floor": 1.0, "income": 1e9, "trades": 1, "yearly": 1e9} for e in ERAS}   # an in-sample monster that must stay out of both sets
    return table


def self_test() -> int:
    import random
    import t526_floor_transfer as P1
    # standing: strict, ties count half, orientation
    assert standing(5, [1, 2, 3, 4], True) == 1.0 and standing(0, [1, 2, 3, 4], True) == 0.0
    assert standing(2.5, [1, 2, 3, 4], True) == 0.5 and standing(2, [1, 2, 3], True) == 0.5
    assert standing(1, [2, 3, 4], False) == 1.0 and standing(5, [2, 3, 4], False) == 0.0
    assert standing(1, [], True) is None
    assert abs(quantile([1, 2, 3, 4], 0.5) - 2.5) < 1e-12 and quantile([7], 0.9) == 7 and quantile([0, 10], 0.25) == 2.5

    # the three rules on a hand-made pool on which they all pick differently
    def cell(inc, fl, tr=1):
        return {"income": inc, "floor": fl, "yearly": inc / fl, "trades": tr}
    tab = {"a": {"early": cell(90.0, 90.0)}, "b": {"early": cell(40.0, 10.0)}, "c": {"early": cell(50.0, 20.0)}, "d": {"early": cell(5.0, 1.0)}}
    nm = sorted(tab)
    assert choose(tab, nm, "early", "R") == "d"                       # ratios 1.0, 4.0, 2.5, 5.0
    assert choose(tab, nm, "early", "F") == "c"                       # income median 45 keeps a and c; the lower floor of the two is c
    assert choose(tab, nm, "early", "I") == "b"                       # floor median 15 keeps b and d; the higher income of the two is b
    assert choose(tab, nm, "early", "F", 0.25) == "b"                 # a looser gate (income 31.25 and up) keeps a, b, c: the lowest floor is b
    j = judge(tab, nm, "early", "d")                                  # d stands against a, b, c
    assert j["s_yearly"] == 1.0 and j["s_income"] == 0.0 and j["s_floor"] == 1.0 and j["trades_ratio"] == 1.0, j
    try:
        choose(tab, nm, "early", "X")
        raise SystemExit("an unknown rule must raise")
    except ValueError:
        pass
    # the pool: only candidates with finite numbers in BOTH eras, never the champion
    both = {"a": {"early": cell(1.0, 1.0), "mid": cell(1.0, 1.0)}, "b": {"early": cell(1.0, 1.0)}, "c": {"early": cell(1.0, 1.0), "mid": {"income": 1.0, "floor": float("nan"), "yearly": 1.0}},
            "champion": {"early": cell(9.0, 1.0), "mid": cell(9.0, 1.0)}, "d": {"early": cell(2.0, 1.0), "mid": cell(2.0, 1.0)}}
    assert pool(both, "early", "mid") == ["a", "d"], pool(both, "early", "mid")
    # paired and against the control, on hand-made standings
    cs = [{"R": {"s_yearly": 0.7}, "F": {"s_yearly": 0.6}}, {"R": {"s_yearly": 0.4}, "F": {"s_yearly": 0.6}}, {"R": {"s_yearly": 0.5}, "F": {"s_yearly": 0.5}}]
    assert vs_control(cs, "R") == (1, 1, 1) and vs_control(cs, "F") == (2, 0, 1)
    assert paired(cs, "F", "R") == (1, 1, 1) and paired(cs, "R", "F") == (1, 1, 1)
    assert share(3, 1) == 0.75 and share(0, 0) is None
    # a synthetic world: the floor keeps its order between eras, the income does not -> the floor-first rule must find low floors on the other era and R/I must do worse on the floor
    rnd = random.Random(11)
    tabs = {"S%d" % i: _synthetic(rnd) for i in range(6)}
    cells = cells_of(tabs)
    assert len(cells) == 36 and all(c["n"] == 20 for c in cells), len(cells)
    assert all(c[r]["pick"] != "champion" for c in cells for r, _ in RULES), "the champion leaked into a set"
    assert median_of(cells, "F", "s_floor") >= 0.85, median_of(cells, "F", "s_floor")
    wf, lf, _tf = paired(cells, "F", "I", "s_floor")
    assert wf > lf, (wf, lf)                                           # F takes the lowest floor, I only a low one
    per_leg = {leg: P1.decompose(tab) for leg, tab in tabs.items()}
    assert all(per_leg[leg][d]["floor"]["allowed"] for leg in per_leg for d in DIRECTIONS), "the synthetic floor must pass the gate everywhere"
    sc = score(cells, per_leg)
    assert [s[0][:2] for s in sc] == ["g1", "g2", "g3", "g4", "g5", "g6"], sc
    txt = render(cells, per_leg, tabs, list(tabs))
    assert "ПРЕДСКАЗАНИЯ T-526 ЧАСТИ 2А" in txt and "ПАРНОЕ СРАВНЕНИЕ" in txt and "ГРАНИЦА КОРПУСА" in txt and "РАЗВЕДКА, НЕ ПРЕДСКАЗАНА" in txt
    assert "%%" not in txt, "a literal double percent reached the report"
    # the exploratory forecast: leg A has the history gate allowed (both picks above 0.5 on ours), leg B has not (one above, one below), leg C lacks the mid cell and is skipped

    def fc(leg, d, s):
        return {"leg": leg, "dir": d, "n": 20, "R": {"s_yearly": s}}
    fake = [fc("A", ("early", "ours"), 0.8), fc("A", ("mid", "ours"), 0.6), fc("B", ("early", "ours"), 0.9), fc("B", ("mid", "ours"), 0.2), fc("C", ("early", "ours"), 0.7)]

    def gate(ok):
        return {("early", "mid"): {"yearly": {"allowed": ok}}}
    ex = exante(fake, {"A": gate(True), "B": gate(False), "C": gate(True)})
    assert [r["leg"] for r in ex["rows"]] == ["A", "B"] and ex["yes"] == (2, 2) and ex["no"] == (2, 1), ex
    # the forward check of one leg: allowed and both above 0.5 - kept; allowed and one below - missed; not allowed - no forecast, no miss
    assert "h1 СБЫЛОСЬ" in h1_verdict({"leg": "A", "gate": True, "s_early": 0.8, "s_mid": 0.6})
    assert "h1 ПРОМАХ" in h1_verdict({"leg": "A", "gate": True, "s_early": 0.8, "s_mid": 0.5})
    assert "прогноза нет" in h1_verdict({"leg": "B", "gate": False, "s_early": 0.9, "s_mid": 0.2}) and "ПРОМАХ" not in h1_verdict({"leg": "B", "gate": False, "s_early": 0.9, "s_mid": 0.2})
    # a leg set other than the registered eight prints the forward check and NOT the g1-g6 scoring (those predictions were written for the eight)
    legs_new = ["S0", "S1"]
    cells_new = [c for c in cells if c["leg"] in legs_new]
    txt2 = render(cells_new, {k: per_leg[k] for k in legs_new}, {k: tabs[k] for k in legs_new}, legs_new)
    assert "ПРОВЕРКА ВПЕРЁД (predict_1002f" in txt2 and "не считаются" in txt2 and "(g1 " not in txt2 and "(g6 " not in txt2, txt2[-900:]
    # part 2C: the multi-era picks equal a brute-force argmax of the mean / the minimum of the standardised ratios on the training eras (property over random tables), S is the raw argmax of one era
    import t509_rank_transfer as T509
    rr = random.Random(3)
    for _ in range(25):
        names3 = ["c%02d" % i for i in range(12)]
        tb = {nm: {e: {"income": 1.0, "floor": 1.0, "trades": 5, "yearly": rr.uniform(-1, 2)} for e in ERAS} for nm in names3}
        for train in (("early", "mid"), ("early", "ours"), ("mid", "ours")):
            zs = {e: dict(zip(names3, T509._z([tb[nm][e]["yearly"] for nm in names3]))) for e in train}
            assert multi_pick(tb, names3, train, "A") == max(names3, key=lambda nm: (sum(zs[e][nm] for e in train) / 2.0, -names3.index(nm)))
            assert multi_pick(tb, names3, train, "M") == max(names3, key=lambda nm: (min(zs[e][nm] for e in train), -names3.index(nm)))
        assert multi_pick(tb, names3, "ours", "S") == max(names3, key=lambda nm: (tb[nm]["ours"]["yearly"], -names3.index(nm)))
    assert multi_pick({"a": {"early": {"yearly": 1.0}}, "b": {"early": {"yearly": 1.0}}, "c": {"early": {"yearly": 1.0}}, "d": {"early": {"yearly": 1.0}}}, ["a", "b", "c", "d"], ("early",), "A") is None   # no spread: no pick
    # a world where the candidates keep their quality between eras (plus noise): the multi-era picks stand high on the held-out era; a world where the eras are unrelated: they stand near 0.5
    sig, noi = {}, {}
    for i in range(6):
        ts, tn = {}, {}
        for k in range(24):
            q = rr.uniform(0, 3)
            ts["c%02d" % k] = {e: {"income": 100.0 * (1 + q), "floor": 100.0, "trades": 10, "yearly": q + rr.gauss(0, 0.25)} for e in ERAS}
            tn["c%02d" % k] = {e: {"income": 100.0, "floor": 100.0, "trades": 10, "yearly": rr.gauss(0, 1.0)} for e in ERAS}
        ts["champion"] = {e: {"income": 1e9, "floor": 1.0, "trades": 1, "yearly": 1e9} for e in ERAS}
        sig["L%d" % i], noi["L%d" % i] = ts, tn
    fs, fn = fold_cells(sig), fold_cells(noi)
    assert len(fs) == 18 and all(c[r]["pick"] != "champion" for c in fs for r in ("A", "M", "S")), len(fs)
    assert median_of(fs, "A", "s_yearly") >= 0.85 and median_of(fs, "M", "s_yearly") >= 0.8, (median_of(fs, "A", "s_yearly"), median_of(fs, "M", "s_yearly"))
    assert 0.25 <= median_of(fn, "A", "s_yearly") <= 0.75, median_of(fn, "A", "s_yearly")
    assert all(c["train"] == tuple(e for e in ERAS if e != c["held"]) and c["base"] == ("ours" if c["held"] != "ours" else "mid") for c in fs)
    gates = {leg: {("early", "mid"): {"yearly": {"allowed": i < 2}}} for i, leg in enumerate(sig)}
    scm = score_multi(fs, gates)
    assert [x[0][:2] for x in scm] == ["m1", "m2", "m3", "m4", "m5", "m6"], scm
    tm = render_multi(fs, gates, list(sig))
    assert "ПРЕДСКАЗАНИЯ T-526 ЧАСТИ 2С" in tm and "ТРИ ОТЛОЖЕННЫЕ ЭПОХИ" in tm and "%%" not in tm
    # the fresh source (T-528): the same folds, a report of its own, the pool predictions NOT scored on it, and the source reaches the metrics
    tf = render_multi(fs, gates, list(sig), "fresh")
    assert "СВЕЖЕМ СЛУЧАЙНОМ НАБОРЕ" in tf and "записаны для пула и здесь НЕ считаются" in tf and "(m1 " not in tf and "СИЛА ВЫВОДА ПРО maximin" not in tf and "%%" not in tf, tf[-700:]
    assert "СВЕЖЕМ" not in tm and "(m1 " in tm, "the pool report must stay as it was"
    seen = []
    real = T509.metrics
    T509.metrics = lambda sym, log=print, source="pool": (seen.append(source), sig["L0"])[1]
    try:
        collect(["L0"], "fresh")
        collect(["L0"])
    finally:
        T509.metrics = real
    assert seen == ["fresh", "pool"], seen
    # part 2A on the fresh set: its own title and corpus limit, the pool report untouched, the pool predictions never scored on three pilot pairs
    cells3 = [c for c in cells if c["leg"] in ("S0", "S1", "S2")]
    t3 = {k: tabs[k] for k in ("S0", "S1", "S2")}
    p3 = {k: per_leg[k] for k in ("S0", "S1", "S2")}
    tf2 = render(cells3, p3, t3, list(t3), "fresh")
    tp2 = render(cells3, p3, t3, list(t3))
    assert "НА СВЕЖЕМ СЛУЧАЙНОМ НАБОРЕ" in tf2 and "predict_1004w" in tf2 and "восемь ног" not in tf2 and "%%" not in tf2, tf2[-500:]
    assert "СВЕЖЕМ" not in tp2 and "восемь ног" in tp2, "the pool 2A report must stay as it was"
    print("самопроверка t526_selectors: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--legs", default=None, help="comma list; default the eight legs of part 2A, nine with --multiera")
    ap.add_argument("--multiera", action="store_true", help="part 2C: rules A and M pick on two eras and are judged on the third (docs/reports/T526_multiera.txt)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--source", choices=("pool", "fresh"), default="pool",
                    help="candidate set: pool = the passport campaign's pool of T-509 (default, unchanged); fresh = the T-528 stage 0b random set (part 2A and --multiera; default legs USDJPY,NZDCHF,GBPCAD)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    default_legs = ",".join(FRESH_LEGS if a.source == "fresh" else (LEGS9 if a.multiera else LEGS))
    legs = [x for x in (a.legs or default_legs).split(",") if x]
    per_leg, tabs = collect(legs, a.source)
    if a.multiera:
        a.out = a.out or os.path.join(ROOT, "docs", "reports", "T528_selectors_fresh.txt" if a.source == "fresh" else "T526_multiera.txt")
        txt = render_multi(fold_cells(tabs), per_leg, legs, a.source)
    else:
        a.out = a.out or os.path.join(ROOT, "docs", "reports", "T528_selectors2a_fresh.txt" if a.source == "fresh" else "T526_selectors.txt")
        cells = cells_of(tabs)
        txt = render(cells, per_leg, tabs, legs, a.source)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
