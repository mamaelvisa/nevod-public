# -*- coding: utf-8 -*-
"""T-272 пункт 2: старая цель и новая дают РАЗНЫЙ порядок ног - или замена не нужна.

ВОПРОС. Отбор шёл по доход/пол ОТДЕЛЬНОЙ ноги. Кампания показала, что мишень не та:
нога теряет деньги в 12-32% годов, а корзина в 0.4%, потому что ноги теряют в РАЗНЫЕ
годы, и целевая функция ноги этой развязки не видит вовсе. Но прежде чем менять цель,
надо показать, что она вообще меняет ПОРЯДОК: если обе цели ранжируют ноги одинаково,
замена - косметика.

ДВЕ ЦЕЛИ, ПОСЧИТАННЫЕ ОДНОЙ ФОРМУЛОЙ КАПИТАЛА, чтобы сравнивались цели, а не формулы:
  СТАРАЯ  - доходность ноги В ОДИНОЧКУ: доход(S) / капитал({S}) / годы;
  НОВАЯ   - ВКЛАД В КОРЗИНУ: доходность(все) - доходность(все без S), где капитал
            обеих корзин ПЕРЕСЧИТАН по совместной кривой, а не вычтен. Вычитание
            вместо пересчёта уже однажды дало ошибку в 10 пунктов (поймано 11.09).
Капитал везде - t268_mutual_aid.joint_capital: худший час СУММЫ часовых кривых плюс
половина пиковой маржи, с запасом 1.25.

ДОХОД БЕРЁТСЯ ЛИКВИДАЦИОННЫЙ (T-315, 16.09). Закрытая прибыль циклов - НЕ ТА величина:
нога, спрятавшая убыток в незакрытую корзину, выглядела бы по ней лучше той, что убыток
зафиксировала. Здесь ликвидационный доход собирается честно: закрытые циклы ПЛЮС
плавающая на последнем часе окна, то есть то, что осталось бы при закрытии всего.

ЧТО ЗНАЧИТ ОТВЕТ. Совпали порядки - менять цель незачем, старая уже отбирает то же.
Разошлись - названо ЧИСЛОМ, насколько: ранговая корреляция, число совпавших мест и
глубина топа, потому что отбор берёт ВЕРХУШКУ, а не весь список.

table:ok - здесь НЕ таблица прогонов и не сравнение рук одной карточки, а сравнение
двух ПОРЯДКОВ на одном и том же наборе ног; парного счёта по окнам у порядка не
бывает, его мера - ранговая корреляция и совпавшие места (та же форма, что у
t295_profile_pair). Колонки числителя и знаменателя разложены явно.

    python -X utf8 scripts/t272_objective_rank.py --profile alfa
    python -X utf8 scripts/t272_objective_rank.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
YEAR = 365.25 * 86400.0


def liquidation_income(legs: dict, syms=None) -> tuple:
    """(ликвидационный доход, сделок) по набору ног.

    Закрытые циклы ПЛЮС плавающая на последнем часе - иначе это net_profit, который
    objective.py:14-21 сам называет не той величиной.
    """
    inc, n, floating = 0.0, 0, 0.0
    for s, v in legs.items():
        if syms is not None and s not in syms:
            continue
        for _t, p in v["cycles"]:
            inc += float(p)
            n += 1
        hrs = v.get("hours") or []
        if hrs:
            floating += float(hrs[-1][1])
    return (inc + floating, n)


def period_income(legs: dict, syms, lo: int, hi: int) -> float:
    """Ликвидационный доход за ПЕРИОД, а не за всё окно.

    Закрытые циклы внутри периода ПЛЮС ПРИРАЩЕНИЕ плавающей: floating(hi) -
    floating(lo). Без приращения год, в который корзина утонула и не закрылась,
    выглядел бы прибыльным - это та же подмена величины, что и net_profit, только
    нарезанная по годам.
    """
    inc = 0.0
    for s, v in legs.items():
        if syms is not None and s not in syms:
            continue
        for t, p in v["cycles"]:
            if lo <= t < hi:
                inc += float(p)
        hrs = v.get("hours") or []
        fl_lo = fl_hi = 0.0
        for e, fl, _mg in hrs:
            if e <= lo:
                fl_lo = float(fl)
            if e < hi:
                fl_hi = float(fl)
        inc += fl_hi - fl_lo
    return inc


def calendar_years(legs: dict) -> list:
    """Границы календарных лет, покрытых кривыми: [(lo, hi, 'YYYY')]."""
    import datetime as dt
    lo = hi = None
    for v in legs.values():
        for e, _fl, _mg in (v.get("hours") or []):
            lo = e if lo is None or e < lo else lo
            hi = e if hi is None or e > hi else hi
    if lo is None:
        return []
    a = dt.datetime.utcfromtimestamp(lo).replace(month=1, day=1, hour=0, minute=0,
                                                 second=0, microsecond=0)
    out = []
    while int(a.replace(tzinfo=dt.timezone.utc).timestamp()) < hi:
        b = a.replace(year=a.year + 1)
        out.append((int(a.replace(tzinfo=dt.timezone.utc).timestamp()),
                    int(b.replace(tzinfo=dt.timezone.utc).timestamp()),
                    a.strftime("%Y")))
        a = b
    return out


def rolling_windows(legs: dict, months_len: int = 12) -> list:
    """Двенадцатимесячные окна с шагом в МЕСЯЦ: [(lo, hi, 'YYYY-MM')].

    ПОЧЕМУ НЕ КАЛЕНДАРНЫЕ ГОДЫ. Их на корпусе всего пять, из них два неполных, и
    "доля убыточных лет" получает разрешение 20% - ноль там значит "ни один из пяти",
    а не "нога не теряет за год". Скользящие окна дают их около сорока, и это та же
    нарезка, которой считает дневной марафон. Окна ПЕРЕКРЫВАЮТСЯ, то есть независимых
    наблюдений среди них примерно 4, и доля - описание корпуса, а не вероятность.
    """
    import datetime as dt
    lo = hi = None
    for v in legs.values():
        for e, _fl, _mg in (v.get("hours") or []):
            lo = e if lo is None or e < lo else lo
            hi = e if hi is None or e > hi else hi
    if lo is None:
        return []
    a = dt.datetime.utcfromtimestamp(lo).replace(day=1, hour=0, minute=0, second=0,
                                                 microsecond=0)
    out = []
    while True:
        y, mth = a.year + (a.month - 1 + months_len) // 12, (a.month - 1 + months_len) % 12 + 1
        b = a.replace(year=y, month=mth)
        s, e = (int(a.replace(tzinfo=dt.timezone.utc).timestamp()),
                int(b.replace(tzinfo=dt.timezone.utc).timestamp()))
        if e > hi:
            break
        out.append((s, e, a.strftime("%Y-%m")))
        a = a.replace(year=a.year + (a.month // 12), month=a.month % 12 + 1)
    return out


def yearly(legs: dict, syms, rolling: bool = True) -> list:
    """[(метка, доходность за годовое окно)] - доход окна на капитал ЭТОГО набора ног.

    Капитал берётся по всему корпусу, а не по окну: он и есть то, что приходится
    держать на счёте всё время, а не переоткрывать каждый январь.
    """
    import t268_mutual_aid as m
    sub = {s: v for s, v in legs.items() if s in syms}
    if not sub:
        return []
    cap = m.joint_capital(sub)
    if not cap:
        return []
    spans = rolling_windows(sub) if rolling else calendar_years(sub)
    return [(name, period_income(sub, set(sub), lo, hi) / cap)
            for lo, hi, name in spans]


def p10(vals: list) -> float:
    """Десятый процентиль линейной интерполяцией - лет мало, ранговый даёт скачки."""
    if not vals:
        return 0.0
    xs = sorted(vals)
    if len(xs) == 1:
        return xs[0]
    pos = 0.10 * (len(xs) - 1)
    i = int(pos)
    frac = pos - i
    j = min(i + 1, len(xs) - 1)
    return xs[i] + (xs[j] - xs[i]) * frac


def span_years(legs: dict, syms=None) -> float:
    lo, hi = None, None
    for s, v in legs.items():
        if syms is not None and s not in syms:
            continue
        for e, _fl, _mg in (v.get("hours") or []):
            lo = e if lo is None or e < lo else lo
            hi = e if hi is None or e > hi else hi
    if lo is None or hi is None or hi <= lo:
        return 0.0
    return (hi - lo) / YEAR


def yield_of(legs: dict, syms) -> tuple:
    """(доходность, доход, капитал, сделок) набора ног как ОДНОГО счёта."""
    import t268_mutual_aid as m
    sub = {s: v for s, v in legs.items() if s in syms}
    if not sub:
        return (0.0, 0.0, 0.0, 0)
    cap = m.joint_capital(sub)
    inc, n = liquidation_income(sub)
    yrs = span_years(sub)
    if not cap or not yrs:
        return (0.0, inc, cap, n)
    return (inc / cap / yrs, inc, cap, n)


def spearman(a: list, b: list) -> float:
    """Ранговая корреляция без scipy: связей в наших данных нет, ранг простой."""
    n = len(a)
    if n < 2:
        return 0.0
    ra = {v: i for i, v in enumerate(sorted(a, reverse=True))}
    rb = {v: i for i, v in enumerate(sorted(b, reverse=True))}
    d2 = sum((ra[a[i]] - rb[b[i]]) ** 2 for i in range(n))
    return 1.0 - 6.0 * d2 / (n * (n * n - 1))


def measure(legs: dict) -> dict:
    """По каждой ноге: старая цель, новая цель, и всё, из чего они сложены."""
    syms = sorted(legs)
    y_all, inc_all, cap_all, n_all = yield_of(legs, set(syms))
    yr_all = yearly(legs, set(syms))
    rows = []
    for s in syms:
        y_solo, inc_solo, cap_solo, n_solo = yield_of(legs, {s})
        rest = set(syms) - {s}
        y_rest, inc_rest, cap_rest, _n = yield_of(legs, rest)
        yr_solo = yearly(legs, {s})
        rows.append({
            "symbol": s,
            "старая": y_solo, "доход_ноги": inc_solo, "капитал_ноги": cap_solo,
            "сделок": n_solo,
            "новая": y_all - y_rest,
            "доходность_без": y_rest, "капитал_без": cap_rest,
            "доля_капитала": (cap_solo / cap_all) if cap_all else 0.0,
            "p10": p10([v for _y, v in yr_solo]),
            "убыточных_лет": (sum(1 for _y, v in yr_solo if v < 0) / len(yr_solo))
                             if yr_solo else 0.0,
            "годы": yr_solo,
        })
    return {"корзина": {"доходность": y_all, "доход": inc_all, "капитал": cap_all,
                        "сделок": n_all, "ног": len(syms), "лет": span_years(legs),
                        "p10": p10([v for _y, v in yr_all]),
                        "убыточных_лет": (sum(1 for _y, v in yr_all if v < 0) / len(yr_all))
                                         if yr_all else 0.0,
                        "годы": yr_all},
            "ноги": rows}


def ranks(rows: list, key: str) -> list:
    return [r["symbol"] for r in sorted(rows, key=lambda r: -r[key])]


def render(res: dict, profile: str) -> str:
    rows = res["ноги"]
    b = res["корзина"]
    old, new = ranks(rows, "старая"), ranks(rows, "новая")
    rho = spearman([r["старая"] for r in rows], [r["новая"] for r in rows])
    same = sum(1 for i, s in enumerate(old) if new[i] == s)
    L = []
    L.append("ПОРЯДОК НОГ ПОД ДВУМЯ ЦЕЛЯМИ (T-272 пункт 2), профиль %s" % profile)
    L.append("ног %d, лет %.2f, доход корзины ЛИКВИДАЦИОННЫЙ %.0f, капитал %.0f, "
             "доходность %.1f%% годовых"
             % (b["ног"], b["лет"], b["доход"], b["капитал"], 100.0 * b["доходность"]))
    L.append("СТАРАЯ цель: доход ноги / капитал ноги / годы (нога в одиночку)")
    L.append("НОВАЯ цель: доходность корзины МИНУС доходность корзины без этой ноги,")
    L.append("            капитал обеих ПЕРЕСЧИТАН по совместной кривой, а не вычтен")
    L.append("")
    hdr = ("%-8s %10s %6s %12s %12s %8s %10s %6s %9s %9s"
           % ("нога", "СТАРАЯ,%", "место", "доход ноги", "капитал ноги",
              "сделок", "НОВАЯ,пп", "место", "p10,%", "убыт.лет"))
    L.append(hdr)
    L.append("-" * len(hdr))
    for r in sorted(rows, key=lambda r: -r["старая"]):
        L.append("%-8s %10.2f %6d %12.0f %12.0f %8d %10.3f %6d %9.1f %8.0f%%"
                 % (r["symbol"], 100.0 * r["старая"], old.index(r["symbol"]) + 1,
                    r["доход_ноги"], r["капитал_ноги"], r["сделок"],
                    100.0 * r["новая"], new.index(r["symbol"]) + 1,
                    100.0 * r["p10"], 100.0 * r["убыточных_лет"]))
    L.append("-" * len(hdr))
    yrs = b.get("годы", [])
    L.append("КОРЗИНА ЦЕЛИКОМ: p10 %.1f%%, убыточных годовых окон %.0f%% из %d "
             "(у ног медиана %.0f%%)"
             % (100.0 * b.get("p10", 0.0), 100.0 * b.get("убыточных_лет", 0.0), len(yrs),
                100.0 * sorted(r["убыточных_лет"] for r in rows)[len(rows) // 2]))
    L.append("ОКНА СКОЛЬЗЯЩИЕ, 12 месяцев с шагом в месяц, и они ПЕРЕКРЫВАЮТСЯ:")
    L.append("независимых наблюдений среди них около четырёх, доля - описание корпуса,")
    L.append("а не вероятность будущего года.")
    if yrs:
        L.append("худшие окна корзины: %s"
                 % ", ".join("%s %.0f%%" % (y, 100.0 * v)
                             for y, v in sorted(yrs, key=lambda x: x[1])[:4]))
    L.append("")
    L.append("РАНГОВАЯ КОРРЕЛЯЦИЯ ДВУХ ЦЕЛЕЙ: %.2f; мест совпало %d из %d"
             % (rho, same, len(rows)))
    L.append("ГЛУБИНА ТОПА (отбор берёт верхушку, и ломается именно она):")
    for k in range(2, min(7, len(rows) + 1)):
        hit = len(set(old[:k]) & set(new[:k]))
        L.append("  топ-%d: совпало %d из %d%s" % (k, hit, k, "" if hit == k else "   <-- расходятся"))
    L.append("")
    if abs(rho) >= 0.9 and same >= len(rows) - 1:
        L.append("ЧИТАТЬ ТАК: порядки СОВПАЛИ - смена цели косметическая, старая уже")
        L.append("отбирает то же самое, и пункт 2 приёмки T-272 НЕ ВЫПОЛНЕН.")
    else:
        L.append("ЧИТАТЬ ТАК: порядки РАЗОШЛИСЬ - замена цели меняет отбор, а не только")
        L.append("формулировку. Дальше цель обязана пройти честный суд T-271: отбор по")
        L.append("ней на одной половине судится на ДРУГОЙ.")
    return NL.join(L) + NL


def self_test() -> int:
    """Проверяется АРИФМЕТИКА на заведомых числах, а не прогон."""
    assert abs(spearman([3, 2, 1], [3, 2, 1]) - 1.0) < 1e-9
    assert abs(spearman([3, 2, 1], [1, 2, 3]) + 1.0) < 1e-9
    legs = {
        # нога с закрытыми циклами и НУЛЕВОЙ плавающей на конце
        "AAA": {"hours": [(0, -100.0, 40.0), (3600, 0.0, 20.0)], "cycles": [(10, 50.0)]},
        # нога, спрятавшая убыток в незакрытую корзину: циклы в плюс, плавающая в минус
        "BBB": {"hours": [(0, -50.0, 10.0), (3600, -80.0, 10.0)], "cycles": [(20, 60.0)]},
    }
    inc, n = liquidation_income(legs)
    # 50 + 60 закрытых, плюс плавающая последнего часа 0 + (-80)
    assert abs(inc - 30.0) < 1e-9, inc
    assert n == 2, n
    solo, _i, _c, _n = yield_of(legs, {"BBB"})
    # у BBB ликвидационный доход 60 - 80 = -20, то есть ОТРИЦАТЕЛЬНЫЙ
    assert solo < 0, solo
    inc_b, _ = liquidation_income(legs, {"BBB"})
    assert abs(inc_b + 20.0) < 1e-9, inc_b
    # ГОДОВОЙ ДОХОД ОБЯЗАН СЧИТАТЬ ПРИРАЩЕНИЕ ПЛАВАЮЩЕЙ, иначе год, в который корзина
    # утонула и не закрылась, выглядел бы прибыльным - та же подмена, что net_profit
    yl = {"Z": {"hours": [(0, 0.0, 1.0), (86400, -500.0, 1.0)], "cycles": [(100, 40.0)]}}
    assert abs(period_income(yl, {"Z"}, 0, 86401) + 460.0) < 1e-9, \
        period_income(yl, {"Z"}, 0, 86401)
    assert abs(p10([1.0, 2.0, 3.0]) - 1.2) < 1e-9, p10([1.0, 2.0, 3.0])
    assert p10([]) == 0.0 and p10([5.0]) == 5.0
    res = measure(legs)
    assert len(res["ноги"]) == 2 and res["корзина"]["ног"] == 2
    assert "p10" in res["корзина"] and "убыточных_лет" in res["ноги"][0]
    txt = render(res, "тест")
    assert "РАНГОВАЯ КОРРЕЛЯЦИЯ" in txt and "ГЛУБИНА ТОПА" in txt, txt[:300]
    # ЛОЖНОЕ СОВПАДЕНИЕ ОБНАРУЖИВАЕТСЯ: если цели считать одной и той же величиной,
    # вывод обязан сказать "косметическая", а не молчать
    base_row = {"доход_ноги": 1.0, "капитал_ноги": 1.0, "сделок": 1,
                "доходность_без": 0.0, "капитал_без": 0.0, "доля_капитала": 1.0,
                "p10": 0.0, "убыточных_лет": 0.0, "годы": []}
    same_rows = [dict(base_row, symbol="A", **{"старая": 0.3, "новая": 0.3}),
                 dict(base_row, symbol="B", **{"старая": 0.1, "новая": 0.1})]
    t2 = render({"ноги": same_rows,
                 "корзина": {"доходность": 0.2, "доход": 2.0, "капитал": 1.0,
                             "сделок": 2, "ног": 2, "лет": 1.0, "p10": 0.0,
                             "убыточных_лет": 0.0, "годы": []}}, "тест")
    assert "косметическая" in t2, t2[-300:]
    print("самопроверка t272_objective_rank: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="alfa", choices=("robo", "cent", "alfa"))
    ap.add_argument("--drop", default="",
                    help="снять ноги перед отбором, через запятую - так проверяется, "
                         "меняет ли ФИЛЬТР ДОПУСКА T-319 порядок вкладов")
    ap.add_argument("--out", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t268_mutual_aid as m
    legs = m.load_legs(profile=a.profile)
    drop = {s.strip().upper() for s in a.drop.split(",") if s.strip()}
    if drop:
        missing = drop - set(legs)
        if missing:
            raise SystemExit("[T-272] снимать нечего: %s нет в книге %s"
                             % (", ".join(sorted(missing)), a.profile))
        legs = {s: v for s, v in legs.items() if s not in drop}
        print("[T-272] снято по допуску: %s; осталось ног %d"
              % (", ".join(sorted(drop)), len(legs)), flush=True)
    if len(legs) < 3:
        raise SystemExit("[T-272] ног %d - порядок сравнивать не на чем" % len(legs))
    res = measure(legs)
    txt = render(res, a.profile)
    tag = a.profile + ("_без_" + "_".join(sorted(drop)) if drop else "")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T272_objective_rank_%s.txt" % tag)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline=NL) as f:
        f.write(txt)
    if a.json:
        with io.open(a.json, "w", encoding="utf-8", newline=NL) as f:
            json.dump(res, f, ensure_ascii=False, indent=1, default=str)
    print(txt)
    print("отчёт: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
