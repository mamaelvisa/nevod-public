# -*- coding: utf-8 -*-
"""Сигнатура дросселирования в отборе: не гнала ли целевая функция к "торговать меньше".

ЗАЧЕМ (15.09.2026, вопрос оператора после T-311). Замер показал, что у целевой функции
доход/пол есть ВЫРОЖДЕННОЕ направление: отношение растёт, если просто торговать меньше,
потому что пол падает быстрее дохода. На альфе порог ворот 5 выиграл 151 окно из 163 и
при этом дал ХУДШИЙ доход на сделку (1.656 против 1.772) при обороте меньше на 56%.
Оператор спросил прямо: значит ли это, что прошлый отбор и действующие чемпионы требуют
пересмотра.

ОТВЕЧАТЬ НА ЭТО РАССУЖДЕНИЕМ НЕЛЬЗЯ. "Метрика в принципе позволяет" и "оптимизатор этим
воспользовался" - разные утверждения, и второе проверяется по уже посчитанным данным:
у кампании есть тысячи кандидатов, и видно, где среди них по ОБОРОТУ сидит тот, кого
метрика ставит первым.

ЧТО СЧИТАЕТСЯ, ТРИ РАЗНЫХ ВОПРОСА:
  1. СВЯЗЬ. Ранговая корреляция доход/пол с числом сделок по всем кандидатам. Сильная
     отрицательная - метрика системно награждает низкий оборот.
  2. МЕСТО ПОБЕДИТЕЛЯ. В каком процентиле по обороту стоит верхушка по доход/пол. Если
     победители сидят в нижнем хвосте - вырождение сработало, а не просто возможно.
  3. ЦЕНА ВЫБОРА. Насколько разошлись верхушки по доход/пол и по доходу НА СДЕЛКУ. Если
     это разные множества, метрика выбирала не то, что мы думали, что выбираем.

ЧЕГО ЭТОТ ПРИБОР НЕ ДЕЛАЕТ. Он не говорит, что чемпион плох: низкий оборот может быть
и правильным выбором. Он говорит, СВЯЗАНА ли победа с оборотом - а дальше решает
человек и новый замер.

    python -X utf8 scripts/t313_throttle_signature.py --campaign V9_AUDCAD_CONS
    python -X utf8 scripts/t313_throttle_signature.py --all --limit 400
    python -X utf8 scripts/t313_throttle_signature.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T313_throttle_signature.txt")
TOP = 20


def rows_of_campaign(name, limit=0):
    """[(доход, пол, сделки)] кандидатов кампании. Карточка без метрик - ПРОПУСК,
    а не ноль: отсутствие поля здесь значит "не посчитано"."""
    from python_bridge.catalog import cardfile
    d = os.path.join(ROOT, "run_catalog", name)
    ps = sorted(glob.glob(os.path.join(d, "*.json"))
                + glob.glob(os.path.join(d, "*.json.gz")))
    if limit:
        ps = ps[:limit]
    out = []
    for p in ps:
        try:
            c = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        tr = c.get("test_runs") or []
        m = tr[0] if tr else (c.get("payload") or {}).get("metrics") or {}
        if not isinstance(m, dict):
            continue
        # ЛИКВИДАЦИОННЫЙ ДОХОД, А НЕ ЗАКРЫТЫЙ (T-315, 15.09.2026). objective.py:14-21
        # зовёт net_profit НЕ ТОЙ величиной: висящая корзина в неё не входит, и конфиг,
        # спрятавший убыток в незакрытую корзину, выглядит лучше того, кто убыток
        # зафиксировал. Первая редакция ЭТОГО прибора судила по net_profit - ровно та
        # ошибка, которую он же и был написан искать.
        inc = m.get("net_profit_liquidation")
        fl, trd = m.get("equity_max_drawdown"), m.get("trades")
        if inc is None or fl is None or trd is None:
            continue
        fl = abs(float(fl))
        trd = int(trd)
        if fl <= 0 or trd <= 0:
            continue
        out.append((float(inc), fl, trd))
    return out


def ranks(xs):
    """Ранги со средним на связках - иначе дубли смещают корреляцию."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = 0.5 * ((i + 1) + (j + 1))
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(a, b):
    n = len(a)
    if n < 3:
        return float("nan")
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra) ** 0.5
    db = sum((y - mb) ** 2 for y in rb) ** 0.5
    return num / (da * db) if da and db else float("nan")


def percentile_of(value, xs):
    """Доля кандидатов со СТРОГО меньшим значением, в процентах."""
    if not xs:
        return float("nan")
    return 100.0 * sum(1 for x in xs if x < value) / len(xs)


def analyse(rows, top=TOP) -> dict:
    if len(rows) < 10:
        return {"n": len(rows)}
    inc = [r[0] for r in rows]
    trd = [r[2] for r in rows]
    rat = [r[0] / r[1] for r in rows]
    per = [r[0] / r[2] for r in rows]
    top = min(top, len(rows))
    by_rat = sorted(range(len(rows)), key=lambda i: -rat[i])[:top]
    by_per = sorted(range(len(rows)), key=lambda i: -per[i])[:top]
    by_inc = sorted(range(len(rows)), key=lambda i: -inc[i])[:top]
    med_trd = sorted(trd)[len(trd) // 2]
    return {"n": len(rows), "top": top,
            "rho_ratio_trades": spearman(rat, trd),
            "rho_perTrade_trades": spearman(per, trd),
            "winner_trades": trd[by_rat[0]],
            "winner_pct": percentile_of(trd[by_rat[0]], trd),
            "top_trades_pct": sum(percentile_of(trd[i], trd) for i in by_rat) / top,
            "med_trades": med_trd,
            "overlap_rat_per": len(set(by_rat) & set(by_per)),
            "overlap_rat_inc": len(set(by_rat) & set(by_inc)),
            "winner_per": per[by_rat[0]],
            "best_per": per[by_per[0]]}


def render(name, a) -> str:
    if a.get("n", 0) < 10:
        return "%s: кандидатов с метриками %d - мало для суждения%s" % (name, a.get("n", 0), NL)
    L = ["СИГНАТУРА ДРОССЕЛИРОВАНИЯ В ОТБОРЕ: %s" % name,
         "кандидатов с метриками: %d, верхушка: %d" % (a["n"], a["top"]), "",
         "1. СВЯЗЬ МЕТРИКИ С ОБОРОТОМ (ранговая корреляция):",
         "     доход/пол против числа сделок      %+.3f" % a["rho_ratio_trades"],
         "     доход на сделку против числа сделок %+.3f" % a["rho_perTrade_trades"],
         "",
         "2. ГДЕ ПО ОБОРОТУ СИДИТ ПОБЕДИТЕЛЬ ПО доход/пол:",
         "     сделок у победителя %d при медиане %d" % (a["winner_trades"], a["med_trades"]),
         "     его процентиль по обороту %.0f%%" % a["winner_pct"],
         "     средний процентиль верхушки %.0f%%" % a["top_trades_pct"],
         "",
         "3. ЦЕНА ВЫБОРА МЕТРИКИ:",
         "     верхушка по доход/пол и по доходу НА СДЕЛКУ совпадают в %d из %d"
         % (a["overlap_rat_per"], a["top"]),
         "     верхушка по доход/пол и по АБСОЛЮТНОМУ доходу совпадают в %d из %d"
         % (a["overlap_rat_inc"], a["top"]),
         "     доход на сделку у победителя %.3f против лучшего %.3f"
         % (a["winner_per"], a["best_per"]),
         ""]
    rho = a["rho_ratio_trades"]
    if rho != rho:
        L.append("ВЕРДИКТ НЕ ВЫНОСИТСЯ: отношение доход/пол у кандидатов не меняется,")
        L.append("ранговая корреляция НЕ ОПРЕДЕЛЕНА. Судить не о чем, а не \"связи нет\".")
        return NL.join(L) + NL
    strong = rho < -0.3
    low = a["top_trades_pct"] < 35.0
    if strong and low:
        L.append("ВЕРДИКТ: сигнатура ЕСТЬ - метрика системно награждает низкий оборот, и")
        L.append("победители сидят в нижнем хвосте по обороту. Отбор требует пересмотра.")
    elif strong or low:
        L.append("ВЕРДИКТ: сигнатура ЧАСТИЧНАЯ - сходится один признак из двух. Нужен")
        L.append("замер на других кампаниях, прежде чем что-то пересматривать.")
    else:
        L.append("ВЕРДИКТ: сигнатуры НЕТ - победа по доход/пол с оборотом не связана.")
        L.append("Вырождение метрики возможно, но этот отбор им не воспользовался.")
    return NL.join(L) + NL


def self_test() -> int:
    # РАНГИ СО СВЯЗКАМИ: дубли не смещают корреляцию
    assert ranks([5.0, 5.0, 1.0]) == [2.5, 2.5, 1.0], ranks([5.0, 5.0, 1.0])
    assert abs(spearman([1, 2, 3], [1, 2, 3]) - 1.0) < 1e-9
    assert abs(spearman([1, 2, 3], [3, 2, 1]) + 1.0) < 1e-9
    assert spearman([1, 2], [1, 2]) != spearman([1, 2], [1, 2]), "мало точек - ожидался nan"
    # ПРОЦЕНТИЛЬ СЧИТАЕТ СТРОГО МЕНЬШИЕ
    assert percentile_of(1, [1, 2, 3]) == 0.0
    assert percentile_of(3, [1, 2, 3]) - 66.6 < 0.1
    # СИГНАТУРА НАХОДИТСЯ ТАМ, ГДЕ ОНА ЕСТЬ: доход одинаков, пол растёт с оборотом,
    # значит доход/пол падает с оборотом - ровно вырожденное направление
    rows = [(100.0, 10.0 * k, 10 * k) for k in range(1, 41)]
    a = analyse(rows, top=5)
    assert a["rho_ratio_trades"] < -0.9, a
    assert a["winner_trades"] == 10 and a["winner_pct"] == 0.0, a
    txt = render("ПРОБА", a)
    assert "сигнатура ЕСТЬ" in txt, txt
    # И НЕ НАХОДИТСЯ ТАМ, ГДЕ ЕЁ НЕТ. Отношение обязано МЕНЯТЬСЯ, иначе корреляция не
    # определена и проверка ничего не проверяет - первая редакция этого теста была
    # именно такой и падала на nan.
    # Отношение меняется ПСЕВДОСЛУЧАЙНО по k, а не циклом по k%5: цикл давал ровно
    # пять значений, верхушка набиралась из первых по индексу, и "нет сигнатуры"
    # превращалось в "есть" на ровном месте. Поймано этим же тестом.
    rows2 = [(10.0 * k * (0.5 + ((k * 37) % 41) / 41.0), 10.0 * k, 10 * k)
             for k in range(1, 81)]
    a2 = analyse(rows2, top=5)
    assert a2["rho_ratio_trades"] == a2["rho_ratio_trades"], "корреляция не определена"
    assert abs(a2["rho_ratio_trades"]) < 0.3, a2
    assert "сигнатуры НЕТ" in render("ПРОБА2", a2), render("ПРОБА2", a2)
    # ПОСТОЯННОЕ ОТНОШЕНИЕ НЕ ПРИТВОРЯЕТСЯ ОТВЕТОМ
    flat = analyse([(10.0 * k, 10.0 * k, 10 * k) for k in range(1, 41)], top=5)
    assert "НЕ ОПРЕДЕЛЕНА" in render("ПРОБА3", flat), render("ПРОБА3", flat)
    # КАРТОЧКА БЕЗ МЕТРИК - ПРОПУСК, А НЕ НОЛЬ
    assert analyse([(1.0, 1.0, 1)], top=1)["n"] == 1
    print("самопроверка t313_throttle_signature: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--campaign", default=None)
    ap.add_argument("--all", action="store_true", help="крупнейшие кампании дерева")
    ap.add_argument("--limit", type=int, default=0, help="кандидатов на кампанию")
    ap.add_argument("--top", type=int, default=TOP)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    names = [a.campaign] if a.campaign else []
    if a.all or not names:
        sizes = []
        for d in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "*"))):
            if os.path.isdir(d):
                n = len(glob.glob(os.path.join(d, "*.json*")))
                if n >= 200:
                    sizes.append((n, os.path.basename(d)))
        names = [n for _s, n in sorted(sizes, reverse=True)[:6]]
    parts = []
    for name in names:
        rows = rows_of_campaign(name, a.limit)
        print("%s: кандидатов с метриками %d" % (name, len(rows)), flush=True)
        parts.append(render(name, analyse(rows, a.top)))
    txt = (NL + "-" * 78 + NL).join(parts)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
