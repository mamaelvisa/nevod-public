# -*- coding: utf-8 -*-
"""T-412: ПЛАТИТ ЛИ НЕПЕРЕСЕЧЕНИЕ ВАЛЮТ - ОТ СОВМЕСТНОСТИ К КАПИТАЛУ.

ЕДИНСТВЕННОЕ, ЧТО ВЫЖИЛО 21.09. За сутки закрыты лента против висяка,
золото как предвестник, календарь ЦБ, веса между ногами, предельная цена
ноги и критерий бремени переноса. Устояла [[T-408]]: общая валюта
объясняет одновременность просадок, +0.140 против +0.033, p 0.0001.

НО СОВМЕСТНОСТЬ - ЕЩЁ НЕ ДЕНЬГИ, и именно этому день и научил. Здесь
проверяется перевод: становится ли непересечение валют ЭКОНОМИЕЙ КАПИТАЛА.

МЕРА ОДНА НА ТРИ ЗАДАЧИ. Требуемый капитал считается формулой [[T-411]]:

    нужно = max по t [ доля_стоп_аута * маржа(t) - реализованная(t)
                       - плавающая(t) ]

для корзины маржа и плавающая СУММИРУЮТСЯ по ногам. Экономия - отношение
требуемого капитала корзины к СУММЕ одиночных. Ноль повторов валют - это
"непересекающаяся" корзина; при восьми валютах такая не длиннее ЧЕТЫРЁХ ног,
и это ограничение названо числом, а не обойдено.

ЧТО ЗАФИКСИРОВАНО ДО СЧЁТА (docs/tasks.yaml, T-412):
  * ОБА РЕЖИМА СЧЁТА - накопление и вывод прибыли: T-411 показал разницу в 3.45
    раза, и правило состава может быть верно только в одном;
  * НУЛЬ - перестановка ВАЛЮТНЫХ ЯРЛЫКОВ по ногам (идиома T-408);
  * ПЛАЦЕБО ОБЯЗАТЕЛЬНО - признаки состава БЕЗ валют. Урок T-409: величина
    проходит тест не тем, чем думает автор.

ЗАПУСК:
    python -X utf8 scripts/t412_currency_disjoint.py --self-test
    python -X utf8 scripts/t412_currency_disjoint.py
"""
import argparse
import io
import itertools
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T412_currency_disjoint.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T412_currency_disjoint.json")

SIZES = (2, 3, 4, 5, 6, 8)      # ПРЕДЗАЯВЛЕНО: до и ПОСЛЕ четырёх
SAMPLES = 3000                  # корзин каждого размера, когда всех слишком много
PERMS = 5000
SEED = 20260922
STOPOUT = 0.50


def ccy(symbol: str) -> tuple:
    s = str(symbol).upper()[:6]
    return (s[:3], s[3:6])


def overlap_count(names, mapping=None) -> int:
    """Сколько ПОВТОРОВ валют в корзине.

    Ноль - все валюты разные. Мера именно повторов, а не числа различных:
    у корзины из k ног валют 2k с повторами, и повтор - это и есть скрытое
    удвоение ставки.
    """
    m = mapping or {}
    seen, rep = {}, 0
    for s in names:
        for c in (m.get(s) or ccy(s)):
            seen[c] = seen.get(c, 0) + 1
            if seen[c] > 1:
                rep += 1
    return rep


def basket_need(idx, realized, flo, mar, stopout=STOPOUT) -> float:
    """Требуемый капитал КОРЗИНЫ: маржа и плавающая сложены по ногам."""
    import numpy as np
    f = flo[idx, :].sum(axis=0)
    g = mar[idx, :].sum(axis=0)
    r = realized[idx, :].sum(axis=0)
    need = stopout * g - r - f
    need = need[g > 0]
    return float(np.max(need)) if len(need) else 0.0


def build(verbose=True):
    """Матрицы нога x час: плавающая, маржа, реализованная в двух режимах."""
    import numpy as np
    import t399_gross_summary as G
    import t400_leg_weights as W
    import t411_ledger_floor as L

    legs, cards, head = G.load_legs(verbose=verbose)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    hours, F, M, sel = W.build_matrix(legs, names)
    leg_names = [l["symbol"] if isinstance(l, dict) else str(l) for l in sel]

    n = len(leg_names)
    R_acc = np.zeros((n, len(hours)), dtype=float)
    R_swp = np.zeros((n, len(hours)), dtype=float)
    for i, l in enumerate(sel):
        cyc = l["cycles"] or []
        bad = sum(1 for c in cyc if not L.close_epoch(c))
        if cyc and bad > 0.05 * len(cyc):
            raise SystemExit(
                "[t412] у %s не читается время закрытия у %d циклов из %d"
                % (leg_names[i], bad, len(cyc)))
        R_acc[i] = L.realized_curve(cyc, hours, "накопление")
        R_swp[i] = L.realized_curve(cyc, hours, "вывод")
    return dict(names=leg_names, hours=hours, F=F, M=M,
                R_acc=R_acc, R_swp=R_swp, cards=cards, book=book,
                window=window, legs=sel)


def sample_baskets(n, k, limit, seed=SEED):
    """Все корзины размера k, либо случайная выборка без повторов."""
    total = 1
    for i in range(k):
        total = total * (n - i) // (i + 1)
    if total <= limit:
        return list(itertools.combinations(range(n), k)), total, True
    rng = random.Random(seed + k)
    seen = set()
    while len(seen) < limit:
        seen.add(tuple(sorted(rng.sample(range(n), k))))
    return sorted(seen), total, False


def measure(B, k, limit=SAMPLES):
    """[(индексы, повторов, экономия_накопление, экономия_вывод, сумма)]."""
    import numpy as np
    names, F, M = B["names"], B["F"], B["M"]
    n = len(names)
    solo_acc = np.array([basket_need([i], B["R_acc"], F, M) for i in range(n)])
    solo_swp = np.array([basket_need([i], B["R_swp"], F, M) for i in range(n)])
    combos, total, full = sample_baskets(n, k, limit)
    rows = []
    for c in combos:
        idx = list(c)
        sa, ss = float(solo_acc[idx].sum()), float(solo_swp[idx].sum())
        if sa <= 0 or ss <= 0:
            continue
        na = basket_need(idx, B["R_acc"], F, M)
        ns = basket_need(idx, B["R_swp"], F, M)
        rows.append({"idx": idx,
                     "names": [names[i] for i in idx],
                     "rep": overlap_count([names[i] for i in idx]),
                     "save_acc": 1.0 - na / sa,
                     "save_swp": 1.0 - ns / ss,
                     "need_acc": na, "need_swp": ns,
                     "solo_acc": sa, "solo_swp": ss})
    return rows, total, full


def label_null(rows, names, key, perms=PERMS, seed=SEED):
    """Нуль перестановкой ВАЛЮТНЫХ ЯРЛЫКОВ по ногам (идиома T-408)."""
    import numpy as np
    import t396_tape_predicts as TP
    real = {s: ccy(s) for s in names}
    y = [r[key] for r in rows]

    def stat(mapping):
        x = [overlap_count(r["names"], mapping) for r in rows]
        if len(set(x)) < 2:
            return float("nan")
        return TP.spearman(x, y)

    obs = stat(real)
    labels = [real[s] for s in names]
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        sh = labels[:]
        rng.shuffle(sh)
        v = stat(dict(zip(names, sh)))
        if v == v:
            null.append(v)
    hits = sum(1 for v in null if v <= obs)      # ждём ОТРИЦАТЕЛЬНУЮ связь
    return {"obs": obs, "perms": len(null),
            "null_median": float(np.median(null)) if null else float("nan"),
            "null_lo": min(null) if null else float("nan"),
            "p": (hits + 1.0) / (len(null) + 1.0)}


def random_label_null(rows, names, draws=400, seed=777):
    """Плацебо как РАСПРЕДЕЛЕНИЕ, а не один розыгрыш.

    Первая версия отчёта брала ОДНУ случайную раздачу ярлыков и сравнивала
    с ней. Это одно наблюдение, а не нуль: при двадцати одной ноге
    случайный признак легко ложится на настоящий порядок качества ног, и
    тот единственный розыгрыш дал -0.157 при наблюдённых -0.159 - то есть
    выглядел как приговор, не будучи им. Здесь раздач много, и вопрос
    ставится правильно: КАКАЯ ДОЛЯ произвольных признаков состава
    объясняет экономию не хуже валютного (22.09.2026).
    """
    import random as _r
    import numpy as np
    import t396_tape_predicts as TP
    y = [r["save_acc"] for r in rows]
    obs = TP.spearman([r["rep"] for r in rows], y)
    rng = _r.Random(seed)
    null = []
    for _ in range(draws):
        tag = {s: rng.random() for s in names}
        v = TP.spearman([sum(tag[s] for s in r["names"]) for r in rows], y)
        if v == v:
            null.append(v)
    arr = np.array(null)
    return {"obs": obs, "draws": len(null),
            "median": float(np.median(arr)),
            "q05": float(np.percentile(arr, 5)),
            "min": float(arr.min()),
            "share_as_strong": float((arr <= obs).mean())}


def half_matrices(B, lo, hi):
    """F, M and both realized curves of ONE half as a window of its own: the realized
    balance restarts at the half, built from the cycles CLOSED inside it (a fresh account)."""
    import numpy as np
    import t411_ledger_floor as L
    hours = np.asarray(B["hours"])
    cols = (hours >= lo) & (hours < hi)
    hh = hours[cols]
    n = len(B["names"])
    R_acc = np.zeros((n, len(hh)), dtype=float)
    R_swp = np.zeros((n, len(hh)), dtype=float)
    for i, l in enumerate(B["legs"]):
        cyc = [c for c in (l["cycles"] or []) if lo <= L.close_epoch(c) < hi]
        R_acc[i] = L.realized_curve(cyc, hh, "накопление")
        R_swp[i] = L.realized_curve(cyc, hh, "вывод")
    return B["F"][:, cols], B["M"][:, cols], R_acc, R_swp


def disjoint_rank(B) -> dict:
    """Приёмка, пункт 6 (27.09): ВСЕ непересекающиеся четвёрки перебором, а не из выборки,
    и предпроверка отбора лучшей из них - переносится ли её экономия с половины на половину.
    Множество, из которого отбирают, - сами непересекающиеся четвёрки (ворота структурные,
    законные); мера - та же формула T-411 в обоих режимах денег."""
    import rank_signal as RS
    import t399_gross_summary as G
    names = B["names"]
    n = len(names)
    quads = [list(c) for c in itertools.combinations(range(n), 4)
             if overlap_count([names[i] for i in c]) == 0]
    months = sorted({k for l in B["legs"] for k in (l.get("monthly") or {})})
    mid_key = months[len(months) // 2]
    lo, mid = int(B["hours"][0]), G.month_epoch(mid_key)
    hi = int(B["hours"][-1]) + 1
    halves = {"A": half_matrices(B, lo, mid), "B": half_matrices(B, mid, hi)}
    rows = []
    for q in quads:
        r = {"names": [names[i] for i in q]}
        for h, (F, M, Ra, Rs) in halves.items():
            for mode, R in (("acc", Ra), ("swp", Rs)):
                solo = sum(basket_need([i], R, F, M) for i in q)
                need = basket_need(q, R, F, M)
                r["%s_%s" % (mode, h)] = (1.0 - need / solo) if solo > 0 else float("nan")
        rows.append(r)
    out = {"total_quads": n * (n - 1) * (n - 2) * (n - 3) // 24, "disjoint": len(rows),
           "mid": mid_key, "rows": rows, "signal": {}, "picks": {}}
    for mode, label in (("swp", "копилка"), ("acc", "накопление")):
        ok = [r for r in rows if r["%s_A" % mode] == r["%s_A" % mode] and r["%s_B" % mode] == r["%s_B" % mode]]
        a = [r["%s_A" % mode] for r in ok]
        b = [r["%s_B" % mode] for r in ok]
        out["signal"][mode] = RS.signal(a, b, "экономия четвёрки, %s, A против B" % label) if len(ok) >= 4 else None
        picks = {}
        for sel, jud in (("A", "B"), ("B", "A")):
            if not ok:
                continue
            best = max(ok, key=lambda r: r["%s_%s" % (mode, sel)])  # rank:ok - the pick itself is what the pre-check above judges
            order = sorted(ok, key=lambda r: -r["%s_%s" % (mode, jud)])  # rank:ok - place of the pick on the judging half
            picks["%s->%s" % (sel, jud)] = {"names": best["names"], "sel": best["%s_%s" % (mode, sel)],
                                             "jud": best["%s_%s" % (mode, jud)],
                                             "place": order.index(best) + 1, "of": len(ok)}
        out["picks"][mode] = picks
    return out


def run(samples=SAMPLES, perms=PERMS, verbose=True) -> tuple:
    """table:ok - таблица про то, платит ли непересечение валют КАПИТАЛОМ;
    контрольной руки нет по построению, контроль здесь - перестановка
    валютных ярлыков и батарея плацебо без валют."""
    import numpy as np
    import costbook
    import provenance
    import t396_tape_predicts as TP
    from t409_reach_vs_target import partial_rho

    B = build(verbose=verbose)
    names = B["names"]

    L = []
    A = L.append
    A("T-412: ПЛАТИТ ЛИ НЕПЕРЕСЕЧЕНИЕ ВАЛЮТ - ОТ СОВМЕСТНОСТИ К КАПИТАЛУ")
    A("=" * 100)
    A(provenance.stamp(
        profile=str(B["book"]),
        units={"ног": len(names), "часов": len(B["hours"]),
               "корзин на размер": samples, "перестановок": perms},
        window="%s..%s" % (B["window"][0], B["window"][1]),
        source="карточки паспортных кампаний: циклы + часовые кривые"))
    A(costbook.header_line(B["cards"]))
    A("")
    A("ЧТО ЗДЕСЬ ПРОВЕРЯЕТСЯ. T-408 нашёл, что ноги с общей валютой тонут")
    A("вместе. Это ещё не деньги. Здесь тот же признак ставится против")
    A("ЭКОНОМИИ КАПИТАЛА: во сколько раз корзине нужно меньше, чем сумме её")
    A("ног поодиночке. Мера - формула T-411, одна на три задачи.")
    A("")
    A("ВАЛЮТ ВОСЕМЬ, ПОЭТОМУ НЕПЕРЕСЕКАЮЩАЯСЯ КОРЗИНА НЕ ДЛИННЕЕ ЧЕТЫРЁХ НОГ.")
    A("Это названо ДО счёта и есть предсказание (4): если выигрыш исчезает")
    A("за четырьмя ногами, правило - другое имя для потолка T-402.")
    A("")

    out_rows, tables = {}, []
    A("ЭКОНОМИЯ ПРОТИВ ПОВТОРОВ ВАЛЮТ, ПО РАЗМЕРАМ КОРЗИНЫ")
    A("-" * 100)
    A("   %-5s %8s %7s %9s %9s %10s %10s %9s"
      % ("ног", "корзин", "всего", "повт 0", "повт max",
         "rho накоп", "rho копил", "p накоп"))
    for k in SIZES:
        if k > len(names):
            continue
        rows, total, full = measure(B, k, samples)
        if len(rows) < 30:
            continue
        rep = [r["rep"] for r in rows]
        zero = sum(1 for x in rep if x == 0)
        ra = TP.spearman(rep, [r["save_acc"] for r in rows])
        rs = TP.spearman(rep, [r["save_swp"] for r in rows])
        nl_ = label_null(rows, names, "save_acc", perms=perms)
        tables.append({"k": k, "n": len(rows), "total": total, "full": full,
                       "zero_rep": zero, "max_rep": max(rep),
                       "rho_acc": ra, "rho_swp": rs, "null": nl_})
        out_rows[k] = rows
        A("   %-5d %8d %7d %9d %9d %+10.3f %+10.3f %9.4f"
          % (k, len(rows), total, zero, max(rep), ra, rs, nl_["p"]))
    A("")
    A("   'повт 0' - сколько корзин БЕЗ повторов валют; 'всего' - сколько их")
    A("   существует (если больше выборки, взята случайная без повторов).")
    A("   rho ОТРИЦАТЕЛЬНАЯ означает: больше повторов - меньше экономия.")
    A("")

    # ---- частная: при равном размере и равной сумме одиночных полов
    A("ГЛАВНЫЙ ТЕСТ: ТА ЖЕ СВЯЗЬ ПРИ РАВНОЙ СУММЕ ОДИНОЧНЫХ ПОЛОВ")
    A("-" * 100)
    A("   Размер уже закреплён (считаем внутри размера). Осталось закрепить")
    A("   КАЧЕСТВО набранных ног: корзина из дешёвых ног экономит иначе, чем")
    A("   из дорогих, и это не про валюты.")
    A("")
    A("   %-5s %8s %12s %14s" % ("ног", "корзин", "сырое", "при равной сумме"))
    part = []
    for k, rows in sorted(out_rows.items()):
        rep = [r["rep"] for r in rows]
        sv = [r["save_acc"] for r in rows]
        so = [r["solo_acc"] for r in rows]
        pr = partial_rho(rep, sv, so)
        part.append({"k": k, "raw": TP.spearman(rep, sv), "partial": pr})
        A("   %-5d %8d %+12.3f %+14.3f"
          % (k, len(rows), TP.spearman(rep, sv), pr))
    A("")

    # ---- плацебо
    A("ПЛАЦЕБО: ПРИЗНАКИ СОСТАВА БЕЗ ВАЛЮТ")
    A("-" * 100)
    A("   Урок T-409: величина проходит тест не тем, чем думает автор.")
    A("   Здесь рядом с повторами валют стоят признаки, в которых валют нет.")
    A("")
    rng = random.Random(SEED)
    tag = {s: rng.random() for s in names}
    A("   %-5s %14s %14s %14s"
      % ("ног", "повторы валют", "сумма полов", "случайный ярлык"))
    plac = []
    for k, rows in sorted(out_rows.items()):
        sv = [r["save_acc"] for r in rows]
        a1 = TP.spearman([r["rep"] for r in rows], sv)
        a2 = TP.spearman([r["solo_acc"] for r in rows], sv)
        a3 = TP.spearman([sum(tag[s] for s in r["names"]) for r in rows], sv)
        plac.append({"k": k, "rep": a1, "solo": a2, "rand": a3})
        A("   %-5d %+14.3f %+14.3f %+14.3f" % (k, a1, a2, a3))
    A("")

    A("   А ТЕПЕРЬ ПЛАЦЕБО КАК РАСПРЕДЕЛЕНИЕ, А НЕ ОДИН РОЗЫГРЫШ")
    A("   Строка выше - ОДНА случайная раздача, то есть одно наблюдение.")
    A("   Правильный вопрос: какая ДОЛЯ произвольных признаков состава")
    A("   объясняет экономию не хуже валютного.")
    A("")
    A("   %-5s %10s %12s %12s %14s"
      % ("ног", "валюты", "медиана", "5%-квантиль", "доля не хуже"))
    rl = []
    for k, rows in sorted(out_rows.items()):
        d = random_label_null(rows, names)
        rl.append({"k": k, **d})
        A("   %-5d %+10.3f %+12.3f %+12.3f %13.3f"
          % (k, d["obs"], d["median"], d["q05"], d["share_as_strong"]))
    worst = max(rl, key=lambda r: r["share_as_strong"])
    A("")
    if worst["share_as_strong"] > 0.05:
        A("   ПЛАЦЕБО ОБЪЯСНЯЕТ ТАК ЖЕ: до %.0f%s произвольных раздач дают"
          % (100 * worst["share_as_strong"], "%"))
        A("   связь не слабее валютной. Значит то, что объясняют повторы")
        A("   валют, объяснимо просто тем, что в корзине попались ХУДШИЕ")
        A("   ноги - а это не про валютную связь.")
    else:
        A("   Валютный признак сильнее произвольного: доля не хуже %.3f."
          % worst["share_as_strong"])
    A("")

    # ---- лучшая непересекающаяся четвёрка
    A("НЕПЕРЕСЕКАЮЩИЕСЯ ЧЕТВЁРКИ: ЛУЧШИЕ И ХУДШИЕ")
    A("-" * 100)
    quads = out_rows.get(4) or []
    dis = [r for r in quads if r["rep"] == 0]
    med_all = float(np.median([r["save_acc"] for r in quads])) if quads else 0.0
    A("   четвёрок в счёте %d, из них без повторов валют %d"
      % (len(quads), len(dis)))
    A("   медианная экономия по ВСЕМ четвёркам %.1f%s" % (100 * med_all, "%"))
    if dis:
        med_dis = float(np.median([r["save_acc"] for r in dis]))
        A("   медианная экономия по НЕПЕРЕСЕКАЮЩИМСЯ %.1f%s, разница %+.1f пп"
          % (100 * med_dis, "%", 100 * (med_dis - med_all)))
        A("")
        A("   %-44s %9s %9s %11s"
          % ("состав", "эк.накоп", "эк.копил", "нужно накоп"))
        for r in sorted(dis, key=lambda x: -x["save_acc"])[:6]:
            A("   %-44s %8.1f%s %8.1f%s %11.0f"
              % ("+".join(r["names"]), 100 * r["save_acc"], "%",
                 100 * r["save_swp"], "%", r["need_acc"]))
        A("   ...")
        for r in sorted(dis, key=lambda x: x["save_acc"])[:3]:
            A("   %-44s %8.1f%s %8.1f%s %11.0f"
              % ("+".join(r["names"]), 100 * r["save_acc"], "%",
                 100 * r["save_swp"], "%", r["need_acc"]))
    A("")

    # ---- пункт 6 приёмки: полный перебор и предпроверка отбора (27.09)
    dr = disjoint_rank(B)
    A("ПУНКТ 6: ВСЕ НЕПЕРЕСЕКАЮЩИЕСЯ ЧЕТВЁРКИ И МОЖНО ЛИ ВЫБИРАТЬ ЛУЧШУЮ")
    A("-" * 100)
    A("   четвёрок из %d ног всего %d, непересекающихся - %d (полный перебор, не выборка)"
      % (len(names), dr["total_quads"], dr["disjoint"]))
    A("   половины окна: A до %s, B с %s; экономия считается на каждой половине как на" % (dr["mid"], dr["mid"]))
    A("   отдельном счёте (реализованное - только циклы, закрытые внутри половины)")
    for mode, label in (("swp", "копилка (правило денег проекта)"), ("acc", "накопление")):
        sg = dr["signal"].get(mode)
        if not sg:
            continue
        A("   %s: rho %+.2f, дрейф к разбросу %.2f - %s" % (label, sg["rho"], sg["ratio"], sg["verdict"]))
        for tag, pk in sorted(dr["picks"].get(mode, {}).items()):
            A("      лучшая на %s: %s, экономия %.1f%s, на %s %.1f%s - место %d из %d"
              % (tag[0], "+".join(pk["names"]), 100 * pk["sel"], "%", tag[-1], 100 * pk["jud"], "%",
                 pk["place"], pk["of"]))
    A("")

    A("ВЕРДИКТ")
    A("-" * 100)
    small = [t for t in tables if t["k"] <= 4]
    big = [t for t in tables if t["k"] > 4]
    ms = float(np.mean([t["rho_acc"] for t in small])) if small else float("nan")
    mb = float(np.mean([t["rho_acc"] for t in big])) if big else float("nan")
    mp = float(np.mean([abs(p["partial"]) for p in part])) if part else float("nan")
    A("   средняя rho: до четырёх ног %+.3f, свыше четырёх %+.3f" % (ms, mb))
    A("   средняя ЧАСТНАЯ при равной сумме одиночных полов %.3f" % mp)
    mw = float(np.mean([t["rho_swp"] for t in tables])) if tables else float("nan")
    A("   под КОПИЛКОЙ (правило денег проекта с 25.09) средняя rho %+.3f по всем размерам:" % mw)
    A("   %s" % ("связи нет и в сыром виде" if abs(mw) < 0.1 else "связь есть и в сыром виде"))
    A("")
    if mp < 0.25:
        A("   НЕ ПЛАТИТ. При равной сумме одиночных полов повторы валют")
        A("   объясняют экономию слабо (%.3f против порога 0.25, названного" % mp)
        A("   до счёта). Связь T-408 настоящая, но в КАПИТАЛ не переводится:")
        A("   состав корзины по валютам рекомендовать нельзя.")
    elif small and big and abs(ms) > 2 * abs(mb):
        A("   ПЛАТИТ ТОЛЬКО ДО ЧЕТЫРЁХ НОГ, и это ровно предсказание (4).")
        A("   Валют восемь, поэтому за четвёркой повторы неизбежны у всех, и")
        A("   правило перестаёт различать. Это НЕ новое знание сверх потолка")
        A("   T-402 - это его объяснение, и говорить надо так.")
    else:
        A("   ПЛАТИТ. Непересечение валют переводится в капитал и держится")
        A("   при равной сумме одиночных полов. Это первый признак состава,")
        A("   известный ДО торговли и подтверждённый деньгами.")
    A("")
    A("   ДОЛГ (владелец T-412, пункт 5 приёмки): кривые складываются АРИФМЕТИЧЕСКИ,")
    A("      а настоящий общий счёт закрывает всё разом и имеет ворота свободной маржи.")
    A("      Проверка движком - отдельным прогоном драйвера T-278; прогон это лечит.")
    A("   ГРАНИЦА КОРПУСА: ноги отобраны кампаниями на ЭТОМ же окне, поэтому")
    A("      абсолютный уровень экономии оптимистичен; сравнение МЕЖДУ")
    A("      корзинами от этого страдает меньше, чем уровень.")

    out = {"book": B["book"], "window": list(B["window"]), "names": names,
           "tables": tables, "partial": part, "placebo": plac,
           "random_label_null": rl,
           "disjoint_quads": [
               {"names": r["names"], "save_acc": r["save_acc"],
                "save_swp": r["save_swp"], "need_acc": r["need_acc"],
                "need_swp": r["need_swp"]}
               for r in sorted(dis, key=lambda x: -x["save_acc"])] if dis else [],
           "median_save_all_quads": med_all,
           "disjoint_rank": {k: v for k, v in dr.items()}}
    return NL.join(L) + NL, out


# -------------------------------------------------------------- самотест --
def self_test() -> int:
    import numpy as np

    # 1. ПОВТОРЫ СЧИТАЮТСЯ, А НЕ РАЗЛИЧНЫЕ ВАЛЮТЫ. Четвёрка из восьми разных
    #    валют даёт ноль; добавь пару с уже занятой валютой - счёт растёт.
    assert overlap_count(["EURUSD", "GBPJPY", "AUDCAD", "NZDCHF"]) == 0
    assert overlap_count(["EURUSD", "EURGBP"]) == 1
    # три пары с EUR дают ДВА повтора: счёт ведётся сверх ПЕРВОГО вхождения
    assert overlap_count(["EURUSD", "EURGBP", "EURCHF"]) == 2
    assert overlap_count(["EURUSD", "GBPUSD"]) == 1

    # 2. ЯРЛЫКИ ПОДМЕНЯЮТСЯ, и это то, что делает нуль
    m = {"EURUSD": ("AUD", "CAD"), "GBPJPY": ("NZD", "CHF")}
    assert overlap_count(["EURUSD", "GBPJPY"], m) == 0
    m2 = {"EURUSD": ("AUD", "CAD"), "GBPJPY": ("AUD", "CHF")}
    assert overlap_count(["EURUSD", "GBPJPY"], m2) == 1

    # 3. ТРЕБУЕМЫЙ КАПИТАЛ КОРЗИНЫ СКЛАДЫВАЕТ МАРЖУ И ПЛАВАЮЩУЮ, И ЭКОНОМИЯ
    #    БЕРЁТСЯ ИМЕННО ОТСЮДА. Две ноги, тонущие в РАЗНЫЕ часы: корзине
    #    нужно столько же, сколько худшей из них, а сумма одиночных вдвое
    #    больше - вот и вся диверсификация, ради которой задача заведена.
    flo = np.array([[-100.0, 0.0], [0.0, -100.0]])
    mar = np.array([[200.0, 200.0], [200.0, 200.0]])
    zero = np.zeros((2, 2))
    solo0 = basket_need([0], zero, flo, mar)
    solo1 = basket_need([1], zero, flo, mar)
    both = basket_need([0, 1], zero, flo, mar)
    assert abs(solo0 - 200.0) < 1e-9, solo0     # 0.5*200 + 100
    assert abs(solo1 - 200.0) < 1e-9, solo1
    assert abs(both - 300.0) < 1e-9, both       # 0.5*400 + 100 (тонет одна)
    assert abs((1.0 - both / (solo0 + solo1)) - 0.25) < 1e-9

    # 4. А ТОНУЩИЕ В ОДИН ЧАС ЭКОНОМИИ НЕ ДАЮТ - проверка, что мера вообще
    #    различает совместность, а не всегда показывает выгоду
    flo2 = np.array([[-100.0, 0.0], [-100.0, 0.0]])
    s0 = basket_need([0], zero, flo2, mar)
    s1 = basket_need([1], zero, flo2, mar)
    b2 = basket_need([0, 1], zero, flo2, mar)
    assert abs(b2 - 400.0) < 1e-9, b2           # 0.5*400 + 200
    assert abs(1.0 - b2 / (s0 + s1)) < 1e-9     # экономии НОЛЬ

    # 5. ВЫБОРКА КОРЗИН: если всех меньше предела - берутся ВСЕ и без повторов
    c, total, full = sample_baskets(6, 3, 1000)
    assert total == 20 and full and len(c) == 20 and len(set(c)) == 20
    c2, total2, full2 = sample_baskets(20, 5, 100)
    assert total2 == 15504 and not full2 and len(c2) == 100 == len(set(c2))

    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--samples", type=int, default=SAMPLES)
    ap.add_argument("--perms", type=int, default=PERMS)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt, js = run(samples=a.samples, perms=a.perms, verbose=not a.quiet)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write(txt)
    sys.stdout.write("%s-> %s%s" % (NL, OUT_TXT, NL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
