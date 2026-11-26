#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-199: поле депозит x мульт и МИНИМАЛЬНЫЙ ЖИЗНЕСПОСОБНЫЙ ДЕПОЗИТ.

ВОПРОС ОПЕРАТОРА, дословно: "двигаться от 10000 на уменьшение, подбирая
минимальное значение депозита для камикадзе". Отчёт xau_kamikaze печатает
таблицу, отсортированную по доходу, - на неё этот вопрос не ложится: там
верхняя строка может быть одной удачной эпохой, а нужен ПОРОГ по оси.

ЧТО СЧИТАЕТСЯ ЖИЗНЕСПОСОБНЫМ. Три условия разом, и все три обязательны:
  1. EV положителен. Иначе клетка просто теряет деньги;
  2. разорений в месяц НИЖЕ ПОРОГА ВЫВОДА p* = 5.62 процента (r = 4.5, L =
     0.8, та же арифметика, что у T-200): при большей частоте вывод 4.5
     процента в месяц не переживает череду сливов, и "будничный слив"
     становится разорением счёта;
  3. ЛЕСТНИЦА РАБОТАЛА - depth_max больше единицы. Клетка, где второе колено
     не открылось, меряет EV одиночного ордера, а не сетки: маржа обрубила
     мульт, и число в ней про другое.

ПРОВЕРКА, БЕЗ КОТОРОЙ ПЛЮС НИЧЕГО НЕ ЗНАЧИТ. У золота и FX хвост тяжёлый
(alpha около 1.35: среднее есть, дисперсии нет), поэтому положительный EV,
сделанный ОДНИМ годом из четырёх, - это розыгрыш хвоста, а не оценка. Судья
считает долю лучшего года в сумме и метит клетку флагом !1y, когда один год
даёт больше 80 процентов итога. Такая клетка не может быть ответом на вопрос
"какой депозит брать".

    python -X utf8 scripts/t199_judge.py --symbol EURGBP
    python -X utf8 scripts/t199_judge.py --symbol EURGBP --all-symbols
    python -X utf8 scripts/t199_judge.py --self-test
"""
import argparse
import glob
import math
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
#: ПОРОГ РАЗОРЕНИЯ - ВЕРОЯТНОСТЬ в месяц (T-200: r = 4.5 процента, L = 0.8).
RUIN_CEILING_PER_MONTH = 0.0562
#: А В КАРТОЧКЕ ЛЕЖИТ ЧАСТОТА (сколько разорений на месяц), и это РАЗНЫЕ
#: величины. Первая редакция судьи угадывала единицы по величине числа
#: ("больше единицы - значит проценты") и из-за этого пропустила бы конфиг с
#: ДВУМЯ разорениями в месяц как жизнеспособный. Перевод честный: для потока
#: редких событий с частотой L вероятность хотя бы одного за месяц равна
#: 1 - exp(-L), отсюда предельная частота L* = -ln(1 - p*).
RUIN_RATE_CEILING = -math.log(1 - RUIN_CEILING_PER_MONTH)   # разорений в месяц
YEAR_CONCENTRATION = 0.80

#: Оси скрининга и нестандартные окна в ключе - НЕ стадия 1. Перечислены
#: явно, а не отсеиваются "по длине ключа": ключ - единственное, что отличает
#: клетку сетки от клетки другого опыта, и ошибка здесь смешала бы опыты.
NOT_STAGE1 = ("_w", "_ss", "_msta", "_msto", "_ts", "_ph", "_mlot", "_k", "_lev")


def is_stage1(key: str) -> bool:
    return not any(t in key for t in NOT_STAGE1)


def parse_key(key: str):
    """(депозит, мульт) или None. Депозит в ключе - сотни, либо полные доллары
    с суффиксом x (некруглые); см. xau_kamikaze про схлопывание d3."""
    m = re.search(r"_ml([0-9.]+)_", key)
    d = re.search(r"_d(\d+)(x?)$", key)
    if not (m and d):
        return None
    dep = int(d.group(1)) * (1 if d.group(2) else 100)
    return dep, float(m.group(1))


def year_concentration(s: dict) -> float | None:
    """Доля лучшего года в сумме положительных лет. None, если разбивки нет."""
    by = s.get("ev_by_year")
    if not isinstance(by, dict) or not by:
        return None
    vals = [v for v in by.values() if isinstance(v, (int, float))]
    pos = [v for v in vals if v > 0]
    if not pos or sum(pos) <= 0:
        return None
    return max(pos) / sum(pos)


def viable(s: dict) -> tuple:
    """(жизнеспособна ли, причина отказа). Порядок причин - от грубой к тонкой."""
    if s.get("depth_max", 0) <= 1:
        return False, "лестница не открыла 2-е колено"
    if s.get("ev_pct_of_buyin", -1e9) <= 0:
        return False, "EV отрицателен"
    r = s.get("ruins_per_month")
    if r is None:
        return False, "частота разорений не измерена"
    if r > RUIN_RATE_CEILING:
        return False, "разорений %.2f в месяц выше порога %.3f" % (
            r, RUIN_RATE_CEILING)
    c = year_concentration(s)
    if c is not None and c > YEAR_CONCENTRATION:
        return False, "один год даёт %.0f процентов итога" % (c * 100)
    return True, ""


def load(symbol: str) -> dict:
    out = {}
    cat = os.path.join(ROOT, "run_catalog", "KMK_%s" % symbol)
    for p in cardfile.card_paths(cat):
        key = cardfile.stem(p)
        if not is_stage1(key):
            continue
        pk = parse_key(key)
        if not pk:
            continue
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError, EOFError):
            continue
        s = d.get("summary")
        if isinstance(s, dict):
            out[pk] = s
    return out


def report(symbol: str) -> int:
    cells = load(symbol)
    if not cells:
        print("ОТКАЗ: карточек стадии 1 по %s нет - судить не из чего" % symbol)
        return 3
    deps = sorted({d for d, _ in cells})
    mults = sorted({m for _, m in cells})
    print("=" * 78)
    print("T-199 ПОЛЕ ДЕПОЗИТ x МУЛЬТ: %s, клеток %d из %d"
          % (symbol, len(cells), len(deps) * len(mults)))
    print("=" * 78)
    for title, get, fmt in (
            ("EV, процентов от бай-ина", lambda s: s.get("ev_pct_of_buyin"), "%8.1f"),
            ("разорений в месяц", lambda s: s.get("ruins_per_month"), "%8.2f"),
            ("ордеров (оборот, медиана эпохи)", lambda s: s.get("orders_med"), "%8.0f")):
        print("\n-- %s --" % title)
        print("%9s" % "депозит" + "".join("%8g" % m for m in mults))
        for d in deps:
            line = "%9d" % d
            for m in mults:
                v = get(cells.get((d, m), {}))
                line += (fmt % v) if isinstance(v, (int, float)) else "%8s" % "-"
            print(line)

    print("\n-- ЖИЗНЕСПОСОБНОСТЬ КЛЕТКИ (EV > 0, разорений ниже %.4f в месяц, "
          "лестница открыла 2-е колено, плюс не сделан одним годом) --"
          % RUIN_CEILING_PER_MONTH)
    print("%9s" % "депозит" + "".join("%8g" % m for m in mults))
    ok_by_dep = {}
    for d in deps:
        line = "%9d" % d
        for m in mults:
            s = cells.get((d, m))
            if s is None:
                line += "%8s" % "-"
                continue
            good, _why = viable(s)
            ok_by_dep.setdefault(d, []).append(m if good else None)
            line += "%8s" % ("ДА" if good else ".")
        print(line)

    print("\n-- ПОЧЕМУ ОТКАЗАНО, по клеткам с наибольшим депозитом --")
    for m in mults:
        s = cells.get((max(deps), m))
        if s is None:
            continue
        good, why = viable(s)
        print("   депозит %d, мульт %g: %s" % (max(deps), m,
                                               "жизнеспособна" if good else why))

    live = [d for d in deps if any(x is not None for x in ok_by_dep.get(d, []))]
    print("\n-- ОТВЕТ --")
    if not live:
        print("  МИНИМАЛЬНОГО ЖИЗНЕСПОСОБНОГО ДЕПОЗИТА НЕТ НИ ОДНОГО: ни одна "
              "клетка поля не проходит все три условия.")
        print("  Это ОТВЕТ, а не отсутствие ответа - искать надо не депозит, а "
              "другой механизм.")
        return 1
    dmin = min(live)
    good_mults = [m for m in ok_by_dep[dmin] if m is not None]
    print("  МИНИМАЛЬНЫЙ ЖИЗНЕСПОСОБНЫЙ ДЕПОЗИТ: %d (мульты %s)"
          % (dmin, ", ".join("%g" % m for m in good_mults)))
    print("  жизнеспособны депозиты: %s из проверенных %s"
          % (", ".join(str(d) for d in live), ", ".join(str(d) for d in deps)))
    if dmin == min(deps):
        print("  ВНИМАНИЕ: жив САМЫЙ МАЛЫЙ проверенный депозит - значит порог "
              "НИЖЕ сетки, и ось надо продлить вниз, а не читать этот минимум "
              "как ответ.")
    return 0


def self_test() -> int:
    assert is_stage1("EURGBP_stC_ml4_tpC_d100")
    assert not is_stage1("EURGBP_stC_ml4_tpC_d100_w2506")
    assert not is_stage1("EURGBP_stC_ml4_tpC_d25_ss0.5_msta2_ts0.5")
    assert parse_key("EURGBP_stC_ml12_tpC_d100") == (10000, 12.0)
    assert parse_key("EURGBP_stC_ml4_tpC_d341x") == (341, 4.0)
    assert parse_key("нет мульта_d100") is None
    # ЗДОРОВАЯ КЛЕТКА
    ok, _ = viable({"depth_max": 8, "ev_pct_of_buyin": 20.0,
                    "ruins_per_month": 0.02,
                    "ev_by_year": {"2023": 10, "2024": 12, "2025": 9}})
    assert ok
    # ЛЕСТНИЦА НЕ ОТКРЫЛАСЬ - клетка меряет одиночный ордер
    ok, why = viable({"depth_max": 1, "ev_pct_of_buyin": 99.0,
                      "ruins_per_month": 0.0})
    assert not ok and "2-е колено" in why, why
    # СЛИШКОМ ЧАСТЫЕ РАЗОРЕНИЯ бьют даже плюсовой EV
    ok, why = viable({"depth_max": 5, "ev_pct_of_buyin": 30.0,
                      "ruins_per_month": 0.5})
    assert not ok and "разорений" in why, why
    # И ДВА РАЗОРЕНИЯ В МЕСЯЦ - ТЕМ БОЛЕЕ. Первая редакция угадывала единицы
    # по величине числа ("больше единицы - значит проценты") и пропускала
    # такую клетку как жизнеспособную.
    ok, why = viable({"depth_max": 5, "ev_pct_of_buyin": 30.0,
                      "ruins_per_month": 2.0})
    assert not ok and "разорений" in why, why
    # перевод вероятности в частоту СЧИТАЕТСЯ, а не пишется числом - иначе
    # порог разъедется с вероятностью при первой же её правке
    assert abs(RUIN_RATE_CEILING - 0.05785) < 1e-4, RUIN_RATE_CEILING
    # ПЛЮС, СДЕЛАННЫЙ ОДНИМ ГОДОМ, не считается: alpha около 1.35, это хвост
    ok, why = viable({"depth_max": 6, "ev_pct_of_buyin": 40.0,
                      "ruins_per_month": 0.01,
                      "ev_by_year": {"2023": 1, "2024": 95, "2025": 2}})
    assert not ok and "один год" in why, why
    assert abs(year_concentration({"ev_by_year": {"a": 1, "b": 3}}) - 0.75) < 1e-9
    # отрицательные годы не портят долю: считаем от положительных
    assert year_concentration({"ev_by_year": {"a": -5, "b": 4, "c": 4}}) == 0.5
    assert year_concentration({"ev_by_year": {}}) is None
    print("самопроверка t199_judge: OK (ключи стадии 1 отделены от осей и окон, "
          "депозит круглый и с суффиксом, три условия жизнеспособности бьют "
          "порознь, плюс одного года отвергается, доля года от положительных)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="EURGBP")
    ap.add_argument("--all-symbols", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    syms = (["EURGBP", "EURCHF", "EURCAD", "EURUSD"] if a.all_symbols
            else [a.symbol])
    rc = 0
    for s in syms:
        rc = max(rc, report(s))
        print()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
