#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-189: два финалиста целевых функций под издержками - и честный ответ,
хватает ли окон для вывода.

ДВА ВОПРОСА ОДНИМ ПРИБОРОМ, оба от оператора 01.09:

1. «Запускай опыт с издержками». T-155 (живая модель слиппеджа) сама
   отказывает судить: 38 пар из 200, модель будет к январю. Поэтому вместо
   точечной модели - РАЗВЕРТКА по цене сделки: ноги обоих финалистов уже
   несут своп, комиссию и настоящий тиковый спред; неизмеренным остаётся
   слиппедж за сделку. Прибор снимает парный счёт при цене сделки c от нуля
   вверх и находит ЦЕНУ ПЕРЕЛОМА c*, при которой втрое меньший оборот
   consistent_income перевешивает. Затем c* сравнивается с физическим
   якорем: сколько стоит пипс при лоте конфига (pip x contract x lot), и
   порогами по собственным тикам (FINDINGS 23.08: AUDUSD 0.534 пипса,
   GBPUSD 1.130). Если c* лежит за физикой - издержки вопрос не решают.

2. «Не маловато ли трейдов для однозначных выводов?» Ответ по строению
   вердикта: единица счёта - ОКНО, не сделка (медиана сделок 10-112 за окно
   означает лишь, что ДОЛЛАРЫ одного окна - грубая жеребьёвка с хвостом
   alpha ~1.35, где решает одна корзина; именно поэтому суммы запрещены, а
   счёт парный). Прибор печатает: сколько всего парных окон (N), точный
   биномиальный контекст наблюдённого счёта при монетке, и ЗАПАС НА
   ПЕРЕВОРОТ - сколько окон должны сменить знак, чтобы вердикт изменился.
   Запас в одно-два окна называется вслух как «вывод не однозначен».

ПАРА ЗДЕСЬ ПРЯМАЯ: income_per_floor против consistent_income НА ОДНОМ окне
одного символа (не каждый против семьи по отдельности - транзитивность
через семью слабее прямой пары). Ноги уже посчитаны судами T-187, прибор
ничего не считает заново.
"""
import argparse
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

def _discover_symbols():
    """Символы, у которых отсужены ОБА финалиста - вселенная растёт сама.

    Захардкоженные восемь были честны 01.09 днём; к ночи расширение довело
    consistent_income до 15 символов, и список обязан расти без правки кода
    - иначе широкая вселенная молча судилась бы узкой (класс "декоративного
    вливания", T-167).
    """
    base = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE")
    out = []
    try:
        names = os.listdir(base)
    except OSError:
        return ()
    for d in names:
        if d.startswith("V9_") and d.endswith("_CONS"):
            sym = d[3:-5]
            if "V6_%s_V2" % sym in names:
                out.append(sym)
    return tuple(sorted(out))


SYMBOLS = _discover_symbols() or ("AUDCAD", "CADCHF", "EURCAD", "EURUSD",
                                  "GBPCHF", "GBPJPY", "GBPUSD", "NZDCAD")
A_CAT, A_NAME = "V6_%s_V2", "income_per_floor"
B_CAT, B_NAME = "V9_%s_CONS", "consistent_income"

# Развертка цены сделки, доллары США за одну сделку (вход+выход вместе).
COST_GRID = (0.0, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0)


def legs_of(catalog: str):
    """{окно: (деньги, сделки)} по строкам чемпиона в суде каталога."""
    p = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE", catalog,
                     "runs.json")
    if not os.path.exists(p):
        return None
    try:
        meta = json.load(io.open(os.path.join(
            ROOT, "run_catalog", "T159_V2_JUDGE", catalog, "champion.json"),
            encoding="utf-8"))
        champ = meta.get("champion")
    except (OSError, ValueError):
        return None
    out = {}
    for r in json.load(io.open(p, encoding="utf-8")):
        if r.get("champion") != champ or r.get("error"):
            continue
        liq = r.get("net_profit_liquidation")
        if liq is None:
            continue
        out[tuple(r["window"])] = (float(liq), float(r.get("trades") or 0.0))
    return out or None


def paired(a: dict, b: dict, cost_per_trade: float):
    """Парные разницы (a минус b) при цене сделки c; счёт и запас."""
    common = sorted(set(a) & set(b))
    diffs = []
    for w in common:
        da = a[w][0] - cost_per_trade * a[w][1]
        db = b[w][0] - cost_per_trade * b[w][1]
        diffs.append(da - db)
    wins_a = sum(1 for d in diffs if d > 0)
    ties = sum(1 for d in diffs if d == 0)
    return {"n": len(diffs), "wins_a": wins_a, "ties": ties,
            "wins_b": len(diffs) - wins_a - ties, "diffs": diffs}


def binom_two_sided(k: int, n: int) -> float:
    """Точный двусторонний биномиальный p при монетке. Малые n - честно."""
    if n == 0:
        return 1.0
    def pmf(i):
        return math.comb(n, i) * 0.5 ** n
    p_obs = pmf(k)
    return min(1.0, sum(pmf(i) for i in range(n + 1) if pmf(i) <= p_obs + 1e-15))


def flip_margin(wins_a: int, n: int) -> int:
    """Сколько окон должны сменить знак, чтобы большинство перевернулось."""
    need = n // 2 + 1          # окон для большинства
    if wins_a >= need:
        return wins_a - need + 1
    return need - wins_a


def pip_anchor(symbol: str, lots: float) -> float:
    """Доллары за один пипс хода при данном лоте (контракт 100k).

    Для JPY-пар пипс 0.01 и валюта котировки - иена: берём грубый курс 145
    иен за доллар, и это называется вслух - якорь нужен порядком величины,
    а не центом."""
    pip = 0.01 if symbol.endswith("JPY") else 0.0001
    usd_per_quote = (1.0 / 145.0) if symbol.endswith("JPY") else 1.0
    return pip * 100000.0 * lots * usd_per_quote


def champion_lot(catalog: str) -> float:
    """Базовый лот чемпиона - для якоря цены пипса."""
    try:
        meta = json.load(io.open(os.path.join(
            ROOT, "run_catalog", "T159_V2_JUDGE", catalog, "champion.json"),
            encoding="utf-8"))
        champ = (meta.get("champion") or "")[:8]
    except (OSError, ValueError):
        return 0.01
    cat_dir = os.path.join(ROOT, "run_catalog", catalog)
    try:
        for path in cardfile.card_paths(cat_dir):
            if champ and champ in os.path.basename(path):
                c = cardfile.read_json(path)
                cfg = c.get("config") or {}
                return max(float(cfg.get("lots_base_buy") or 0.01),
                           float(cfg.get("lots_base_sell") or 0.01))
    except (OSError, ValueError):                  # T-525 (dw-12 D-F2): a damaged .json.gz is a CardReadError (ValueError) since cardfile names it; the champion lot falls back to the default
        pass
    return 0.01


def report() -> int:
    rows_a, rows_b = {}, {}
    missing = []
    for s in SYMBOLS:
        a, b = legs_of(A_CAT % s), legs_of(B_CAT % s)
        if a is None or b is None:
            missing.append(s)
            continue
        rows_a[s], rows_b[s] = a, b
    print("ОПЫТ ИЗДЕРЖЕК: %s против %s, прямые пары окно-к-окну" %
          (A_NAME, B_NAME))
    print("=" * 78)
    if missing:
        print("БЕЗ СУДА (не входят в счёт):", ", ".join(missing))

    # --- развертка по цене сделки, все символы вместе -------------------
    print()
    print("%10s %8s %8s %8s %12s" % ("цена сделки", "окна A+", "окна B+",
                                     "ничьи", "p (монетка)"))
    crossover = None
    base = None
    for c in COST_GRID:
        tot_n = tot_a = tot_t = 0
        for s in rows_a:
            pr = paired(rows_a[s], rows_b[s], c)
            tot_n += pr["n"]; tot_a += pr["wins_a"]; tot_t += pr["ties"]
        wins_b = tot_n - tot_a - tot_t
        p = binom_two_sided(tot_a, tot_n - tot_t)
        if c == 0.0:
            base = (tot_a, wins_b, tot_n)
        if crossover is None and wins_b > tot_a:
            crossover = c
        print("%9.2f$ %8d %8d %8d %12.3f" % (c, tot_a, wins_b, tot_t, p))

    # --- широта вердикта: разбивка по символам --------------------------
    # Вердикт парный по окнам; эта таблица отвечает на другой вопрос -
    # не куплен ли счёт двумя-тремя символами. Сделки - медиана за окно
    # (правило: таблица результатов без колонки сделок не таблица).
    print()
    print("РАЗБИВКА ПО СИМВОЛАМ (при цене 0.00$ и 0.20$; сделки - медианы A/B):")
    print("  %-8s %5s %10s %10s %14s" % ("символ", "окон", "0$ A+/B+",
                                         "0.2$ A+/B+", "сд/окно A/B"))
    b_major_0 = 0
    for s in sorted(rows_a):
        p0 = paired(rows_a[s], rows_b[s], 0.0)
        p2 = paired(rows_a[s], rows_b[s], 0.2)
        common = sorted(set(rows_a[s]) & set(rows_b[s]))
        med = lambda xs: sorted(xs)[len(xs) // 2] if xs else 0.0
        ta = med([rows_a[s][w][1] for w in common])
        tb = med([rows_b[s][w][1] for w in common])
        if p0["wins_b"] > p0["wins_a"]:
            b_major_0 += 1
        print("  %-8s %5d %10s %10s %14s" %
              (s, p0["n"], "%d/%d" % (p0["wins_a"], p0["wins_b"]),
               "%d/%d" % (p2["wins_a"], p2["wins_b"]),
               "%.0f/%.0f" % (ta, tb)))
    print("  При нуле издержек %s большинство у B на %d символах из %d." %
          (A_NAME + " против:", b_major_0, len(rows_a)))

    # --- ответ про достаточность ---------------------------------------
    tot_a, wins_b, tot_n = base
    fm = flip_margin(tot_a, tot_n)
    print()
    print("ОТВЕТ ПРО ДОСТАТОЧНОСТЬ (вопрос оператора 01.09):")
    print("  Единица счёта - ОКНО, не сделка: доллары одного окна - жеребьёвка")
    print("  с хвостом alpha ~1.35 (решает одна корзина), поэтому суммы")
    print("  запрещены, а счёт парный. Сделки в таблице - медиана за окно,")
    print("  они мера ОБОРОТА (издержек), не выборки.")
    print("  Парных окон всего: %d (%d символов с судами обеих функций)."
          % (tot_n, len(rows_a)))
    print("  Счёт при нулевой цене: %d против %d; при монетке такой счёт" %
          (tot_a, wins_b))
    print("  или острее выпадает с p=%.3f." % binom_two_sided(tot_a, tot_n))
    print("  ЗАПАС НА ПЕРЕВОРОТ: %d окон - вывод %s." %
          (fm, "устойчив" if fm >= 5 else
           "НЕ однозначен, нужен добор окон"))
    print()
    print("  Окна одного символа делят режим рынка - это НЕ независимые")
    print("  испытания; p выше - ориентир, не приговор. Лекарство от малого")
    print("  N - ширина: она ВЗЯТА ночью 01-02.09, вселенная доведена с 8")
    print("  до %d символов; следующий добор N - только новыми кварталами."
          % len(rows_a))

    # --- физический якорь ----------------------------------------------
    print()
    print("ФИЗИЧЕСКИЙ ЯКОРЬ цены сделки (пипс при лоте чемпиона):")
    for s in sorted(rows_a):
        lot_a = champion_lot(A_CAT % s)
        lot_b = champion_lot(B_CAT % s)
        print("  %-8s пипс стоит %5.2f$ (A, лот %.2f) / %5.2f$ (B, лот %.2f)"
              % (s, pip_anchor(s, lot_a), lot_a,
                 pip_anchor(s, lot_b), lot_b))
    print("  Порог по собственным тикам (FINDINGS 23.08): AUDUSD 0.534 пипса,")
    print("  GBPUSD 1.130 - то есть реалистичная цена сделки порядка")
    print("  0.05-0.25$ на лотах 0.01-0.02, слиппедж сверх спреда - меньше.")
    if crossover is None:
        print()
        print("ПЕРЕЛОМА НЕТ до %.0f$ за сделку: оборот вопрос НЕ решает." %
              COST_GRID[-1])
    else:
        print()
        print("ЦЕНА ПЕРЕЛОМА: ~%.2f$ за сделку - сравнить с якорем выше." %
              crossover)
    return 0


def self_test() -> int:
    # парная арифметика: издержки вычитаются из ОБОИХ, пропорционально сделкам
    a = {("w1",): (100.0, 100.0), ("w2",): (50.0, 100.0)}
    b = {("w1",): (90.0, 10.0), ("w2",): (60.0, 10.0)}
    p0 = paired(a, b, 0.0)
    assert (p0["wins_a"], p0["wins_b"]) == (1, 1)
    # при цене 0.2$ оборотистый A теряет 20$, тихий B теряет 2$ - переворот
    p2 = paired(a, b, 0.2)
    assert (p2["wins_a"], p2["wins_b"]) == (0, 2), p2
    # ничья не приписывается никому
    pt = paired({("w",): (10.0, 5.0)}, {("w",): (10.0, 5.0)}, 0.0)
    assert pt["ties"] == 1 and pt["wins_a"] == 0 and pt["wins_b"] == 0
    # биномиальный контекст: крайний счёт при монетке редок, ровный - нет
    assert binom_two_sided(10, 10) < 0.01
    assert binom_two_sided(5, 10) > 0.9
    assert binom_two_sided(0, 0) == 1.0
    # запас на переворот: 43 из 63 - большинство с запасом 12; 32 из 63 - запас 1
    assert flip_margin(43, 63) == 12
    assert flip_margin(32, 63) == 1
    assert flip_margin(20, 63) == 12   # меньшинству не хватает 12
    # якорь пипса: мажор 0.01 лота = 0.10$; JPY-пара со скидкой на курс
    assert abs(pip_anchor("EURUSD", 0.01) - 0.10) < 1e-9
    assert 0.05 < pip_anchor("GBPJPY", 0.01) < 0.10
    print("самопроверка t189_cost_experiment: OK (издержки бьют по обороту, "
          "ничьи ничьи, биномиал честен на краях, запас переворота считается "
          "с обеих сторон, якорь пипса в порядке величины)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    return report()


if __name__ == "__main__":
    raise SystemExit(main())
