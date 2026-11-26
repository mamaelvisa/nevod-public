# -*- coding: utf-8 -*-
"""T-269: пол ноги - это единичный выброс или верхушка плотного ряда?

ВОПРОС ОПЕРАТОРА (10.09.2026), в двух половинах сразу: «как убедиться, что поймавшая
висяк лестница - не ошибка проектирования, а добротная сетка, попавшая на аномальный
рынок? И наоборот: что если наши чемпионы - просто сетки, ещё не словившие свой висяк?»

ПОЧЕМУ ЭТО РЕШАЕТСЯ СЧЁТОМ ЭПИЗОДОВ. Планка ноги считается по ХУДШЕМУ часу
(`t215_plank.py`: (худшее плавающее + пик маржи / 2) x 1.25). Максимум одной выборки -
статистика без доверительного интервала: она одинаково выглядит и когда за ней стоит
один freak, и когда сто похожих погружений. Прибор разбивает ленту на ЭПИЗОДЫ - связные
куски, где просадка держится выше доли порога от пика, - и сравнивает первый со вторым.
Отношение около единицы значит: нога живёт у своего предела постоянно, и «висяк» есть
режим её работы, а не невезение. Отношение в разы значит: планка держится на одном
событии, и доверять ей нельзя.

ЧТО ИЗМЕРЕНО НА 13 НОГАХ (окно 2022-06..2026-07, ~36 000 часов на ногу): худший эпизод
опережает второй всего на 1-70% (медиана 13%), ни у одной ноги не вдвое; к 90% своего
худшего уровня каждая нога подходила от 2 до 10 раз, всего 53 раза на тринадцать ног;
худшие часы разбросаны по всему окну (2022 - пять ног, 2023 - две, 2024 - три, 2025 -
три), то есть это НЕ один режим 2022 года.

ЧЕГО ПРИБОР НЕ ГОВОРИТ - И ЭТО ГЛАВНОЕ. Плотное тело распределения не говорит ничего о
хвосте ЗА наблюдённым максимумом: при индексе хвоста ~1.35 максимум выборки растёт
вместе с её размером. Прибор закрывает вопрос «случайность ли это» и НЕ закрывает
вопрос «насколько дальше может зайти». На второй отвечают сдвиг старта (1 141 холодный
старт марафона) и полоса кошмаров (T-266).

ОГОВОРКА ПРО СЧЁТ: пороги не вложены. Высокий порог рвёт одно длинное погружение на
несколько пересечений, поэтому колонка >=90% читается как «сколько раз подходил
вплотную», а не как подмножество колонки >=75%.

    python -X utf8 scripts/t269_floor_episodes.py
    python -X utf8 scripts/t269_floor_episodes.py --self-test
"""
import argparse
import datetime as dt
import io
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

THETA = 0.25                 # доля пика, ниже которой погружение считается законченным
NEAR = (0.90, 0.75, 0.50, 0.25)
YEARS = 4.15                 # длина ленты, в годах - знаменатель периода повторяемости
HILL_SHARE = 0.25            # какую долю верхних эпизодов берёт оценка хвоста
HILL_MIN = 8                 # меньше восьми точек оценке верить нельзя вовсе


def hill(peaks, k=None):
    """Индекс хвоста alpha по верхним k эпизодам (оценка Хилла) и её ошибка.

    P(X > x) ~ C x^(-alpha). Чем МЕНЬШЕ alpha, тем тяжелее хвост: при alpha < 2
    дисперсии не существует, и наблюдённый максимум - функция длины наблюдения, а
    не свойство рынка. Ошибка оценки alpha/sqrt(k) - на 8-30 точках она огромна,
    поэтому число читается как порядок величины, а не как измерение."""
    xs = sorted([float(x) for x in peaks if x > 0], reverse=True)
    if k is None:
        k = max(HILL_MIN, int(HILL_SHARE * len(xs)))
    if len(xs) <= k + 1:
        return 0.0, 0.0, 0
    s = sum(math.log(xs[i] / xs[k]) for i in range(k))
    if s <= 0:
        return 0.0, 0.0, k
    a = k / s
    return a, a / math.sqrt(k), k


def return_years(alpha, t, years=YEARS):
    """Период повторяемости события, которое в t раз сильнее наблюдённого максимума.

    Из P(X > tM) / P(X > M) = t^(-alpha) следует: если максимум набран за `years`,
    то событие в t раз больше приходит раз в years * t^alpha. Вся разница между
    тяжёлым и лёгким хвостом сидит в этой степени: при alpha=1.35 удвоение стоит
    11 лет ожидания, при alpha=3 - тридцать четыре."""
    return years * (t ** alpha) if alpha > 0 else 0.0


def episodes(vals, peak, theta=THETA):
    """Связные погружения выше theta x peak: [(пик, epoch пика)], по убыванию пика."""
    out = []
    cur = None
    for t, r in vals:
        if r > theta * peak:
            if cur is None or r > cur[0]:
                cur = (r, t)
            continue
        if cur is not None:
            out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    return sorted(out, key=lambda e: -e[0])


def leg_row(sym, hours, card_floor=0.0):
    """Строка ноги: пик просадки, второй эпизод, отношение, сколько раз подходил."""
    vals = [(int(t), -float(fl)) for t, fl, _mg in hours]
    peak = max((v for _, v in vals), default=0.0)
    eps = episodes(vals, peak) if peak > 0 else []
    second = eps[1][0] if len(eps) > 1 else 0.0
    third = eps[2][0] if len(eps) > 2 else 0.0
    a, se, k = hill([e[0] for e in eps])
    return {
        "symbol": sym, "floor": peak, "floor_card": card_floor,
        "alpha": a, "alpha_se": se, "hill_k": k,
        "years_x2": return_years(a, 2.0) if a else 0.0,
        "episodes": len(eps), "second": second,
        "ratio2": (peak / second) if second else 0.0,
        "ratio3": (peak / third) if third else 0.0,
        "worst_date": (dt.datetime.utcfromtimestamp(eps[0][1]).strftime("%Y-%m-%d")
                       if eps else ""),
        "near": ([len(episodes(vals, peak, th)) for th in NEAR] if peak > 0
                 else [0] * len(NEAR)),
    }


def render(rows):
    L = ["ПОЛ НОГИ: ЕДИНИЧНЫЙ ВЫБРОС ИЛИ ВЕРХУШКА РЯДА (T-269)",
         "второй эпизод рядом с первым => нога живёт у предела; в разы => планка на одном событии",
         "",
         "%-8s %10s %6s %10s %6s %6s %6s %6s %11s %10s %s" % (
             "нога", "пол", "эпиз", "второй", "1/2", ">=90%", ">=50%",
             "alpha", "+- ошибка", "x2 раз в", "худший час")]
    for r in rows:
        L.append("%-8s %10.0f %6d %10.0f %6.2f %6d %6d %6.2f %11.2f %8.0f лет %s" % (
            r["symbol"], r["floor"], r["episodes"], r["second"], r["ratio2"],
            r["near"][0], r["near"][2], r["alpha"], r["alpha_se"], r["years_x2"],
            r["worst_date"]))
    rs = sorted(r["ratio2"] for r in rows if r["ratio2"])
    if rs:
        years = {}
        for r in rows:
            years[r["worst_date"][:4]] = years.get(r["worst_date"][:4], 0) + 1
        L += ["",
              "худший/второй: медиана %.2f, минимум %.2f, максимум %.2f" % (
                  rs[len(rs) // 2], rs[0], rs[-1]),
              "ног, где худший вдвое дороже второго: %d из %d" % (
                  sum(1 for x in rs if x >= 2.0), len(rs)),
              "год худшего часа: " + ", ".join("%s x%d" % (k, v)
                                               for k, v in sorted(years.items())),
              ""]
        als = sorted(r["alpha"] for r in rows if r["alpha"])
        if als:
            med = als[len(als) // 2]
            L += ["индекс хвоста alpha: медиана %.2f, минимум %.2f, максимум %.2f" % (
                      med, als[0], als[-1]),
                  "при медианной alpha событие в 2 раза сильнее максимума приходит раз в "
                  "%.0f лет, в 3 раза - раз в %.0f" % (return_years(med, 2.0),
                                                       return_years(med, 3.0)),
                  "для сравнения при alpha=1.35 (золото, T-097) это %.0f и %.0f лет" % (
                      return_years(1.35, 2.0), return_years(1.35, 3.0)),
                  ""]
        L += ["ЧИТАТЬ ТАК: отношение около единицы отвечает на вопрос «не совпадение ли",
              "это»; alpha отвечает, насколько дальше рынок может зайти ЗА наблюдённый",
              "максимум. Ошибка оценки alpha/sqrt(k) огромна на 8-30 точках - это порядок",
              "величины, а не измерение; нога с самой тяжёлой alpha и самым коротким рядом",
              "заслуживает отдельного взгляда. Частоту событий даёт история, ГРАНИЦУ",
              "механизма - полоса кошмаров (T-266)."]
    return chr(10).join(L) + chr(10)


def self_test():
    H = 3600
    # ОДИН ВЫБРОС: одно глубокое погружение и одно мелкое - отношение обязано быть большим
    spike = [(0, 0.0, 0.0), (H, 0.0, 0.0), (2 * H, 0.0, 0.0), (3 * H, -100.0, 0.0),
             (4 * H, 0.0, 0.0), (5 * H, -40.0, 0.0), (6 * H, 0.0, 0.0)]
    r = leg_row("SPIKE", spike)
    assert r["floor"] == 100.0 and r["episodes"] == 2, r
    assert r["ratio2"] == 2.5, r
    # ниже порога погружение не открывает эпизод вовсе - иначе шум стал бы «вторым»
    noise = [(0, 0.0, 0.0), (H, -100.0, 0.0), (2 * H, 0.0, 0.0),
             (3 * H, -20.0, 0.0), (4 * H, 0.0, 0.0)]
    assert leg_row("NOISE", noise)["episodes"] == 1, leg_row("NOISE", noise)
    # РЯД: три сравнимых погружения - отношение около единицы
    row = []
    for k, depth in enumerate((100.0, 95.0, 90.0)):
        row += [(k * 3 * H, 0.0, 0.0), (k * 3 * H + H, -depth, 0.0),
                (k * 3 * H + 2 * H, 0.0, 0.0)]
    r2 = leg_row("SERIES", row)
    assert r2["episodes"] == 3 and abs(r2["ratio2"] - 100.0 / 95.0) < 1e-9, r2
    assert r2["ratio3"] > r2["ratio2"] > 1.0, r2
    # ПОРОГ ЗАКРЫВАЕТ ЭПИЗОД: погружение выше четверти пика не отделяется от предыдущего
    glued = leg_row("TINY", [(0, 0.0, 0.0), (H, -100.0, 0.0), (2 * H, -30.0, 0.0),
                             (3 * H, 0.0, 0.0)])
    assert glued["episodes"] == 1, glued
    # ПУСТАЯ НОГА не роняет прибор
    assert leg_row("FLAT", [(0, 0.0, 0.0), (H, 0.0, 0.0)])["floor"] == 0.0
    # ОЦЕНКА ХВОСТА: на чистом Парето(2) Хилл обязан вернуть примерно двойку
    xs = [(1.0 - (i - 0.5) / 4000.0) ** (-1.0 / 2.0) for i in range(1, 4001)]
    a, se, k = hill(xs, k=400)
    assert 1.8 < a < 2.2, (a, se, k)
    assert 0.05 < se < 0.15, se
    # МЕНЬШЕ ЛЁГКОГО ХВОСТА: у Парето(4) оценка обязана быть заметно больше
    xs4 = [(1.0 - (i - 0.5) / 4000.0) ** (-1.0 / 4.0) for i in range(1, 4001)]
    assert hill(xs4, k=400)[0] > 3.4, hill(xs4, k=400)
    # КОРОТКИЙ РЯД ОЦЕНКЕ НЕ ПОДЛЕЖИТ
    assert hill([3.0, 2.0, 1.0]) == (0.0, 0.0, 0)
    # ПЕРИОД ПОВТОРЯЕМОСТИ: тяжёлый хвост ждёт удвоения втрое меньше лёгкого
    assert return_years(1.35, 2.0) < return_years(3.0, 2.0) / 2.0
    assert abs(return_years(2.0, 2.0) - 4.0 * YEARS) < 1e-9
    assert render([r, r2]).count(chr(10)) > 6
    print("самопроверка t269_floor_episodes: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T269_floor_episodes.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    from t268_mutual_aid import load_legs
    legs = load_legs()
    if not legs:
        print("карточек ног не нашлось")
        return 1
    rows = [leg_row(sym, legs[sym]["hours"],
                    float(legs[sym]["plank"].get("floor_curve") or 0.0))
            for sym in sorted(legs)]
    txt = render(rows)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
