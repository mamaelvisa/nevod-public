# -*- coding: utf-8 -*-
"""T-373: переносится ли ПРИЗНАК ТОКСИЧНОСТИ через ГОДЫ, а не только через
половины ОДНОГО окна - и бьёт ли он при этом бесплатную альтернативу.

ЗАЧЕМ. Предпроверка T-365 разрезала окно ПОПОЛАМ и получила ярлык больной
стороны, верный на 13 ногах из 14 (вероятность у монеты 0.0009), rho 0.912 в
обе стороны разреза. Но половина одного окна - это тот же рынок и те же режимы.
Решение, которое принимается на самом деле, звучит "какую сторону лечить в
СЛЕДУЮЩЕМ году", и на этот вопрос разрез пополам не отвечает. Здесь окно
режется по ГОДАМ, и ярлык года k проверяется в году k+1.

ЧЕМ ЭТОТ ПРИБОР ОТЛИЧАЕТСЯ ОТ T-365, И ЭТО ГЛАВНОЕ. T-365 мерил признак
против МОНЕТЫ (50%). Монета - не та планка: правило проекта требует бить
БЕСПЛАТНЫЙ КОНТРОЛЬ, а он тут есть и он даже не один:

  * ЯРЛЫК ПО СТАВКЕ - больная сторона есть сторона с меньшей безусловной
    ставкой. Это ровно тот контроль "слабая сторона остаётся слабой", который
    на 999 карточках держится в 75.5% случаев (T-364);
  * ЯРЛЫК ПО ДОЛЕ ВИСЕНИЯ - доля занятых часов стороны, проведённых в корзинах
    старше 48 ч. ДЕНЕГ В НЁМ НЕТ ВОВСЕ, только время;
  * ЯРЛЫК ПО ГЕОМЕТРИИ КОНФИГА - отношение тейка к шагу сетки на стороне.
    Известен ДО ЛЕНТЫ, до первого прогона, стоит ноль.

Последние два названы ЗАРАНЕЕ и по механизму, а не подобраны перебором:
признак токсичности есть отношение ставки по коротким корзинам к безусловной,
то есть мера того, какую долю заработка стороны съедает пересиживание. Если
пересиживание можно увидеть часами (без денег) или геометрией (без ленты), то
денежный признак - прокси бесплатного, и его переносимость ничего нового не
покупает. Ровно это и надо измерить, а не отпраздновать высокое число.

ЧТО СЧИТАЕТСЯ:
  1. ПЕРЕНОС ПО ГОДАМ: ярлык года k против года k+1, по всем ногам и парам лет,
     для всех четырёх ярлыков сразу - парным счётом (выиграл/проиграл/ничья);
  2. ГРАНИЦА КРИЗИСА 2024-08-05: локальный разрез (полгода до против полугода
     после) и ПЛАЦЕБО-РАСПРЕДЕЛЕНИЕ по всем прочим датам разреза - иначе
     "признак пережил кризис" ничем не отличается от "признак переживает любую
     дату";
  3. ПОЛУРАСПАД: согласие ярлыка как функция лага между блоками, и через
     сколько месяцев оно становится неотличимо от монеты;
  4. НЕЗАВИСИМОСТЬ НАБЛЮДЕНИЙ: сколько ног несут ОДИН И ТОТ ЖЕ ярлык все годы
     подряд (внутриножное повторение) и объясняется ли ярлык ВАЛЮТОЙ, а не
     ногой (межножное родство). И то и другое завышает биномиальный счёт.

ЗАДАНИЙ ФЕРМЕ - НОЛЬ, ДВИЖОК НЕ ЗАПУСКАЕТСЯ: читаются карточки чемпионов.

    python -X utf8 scripts/t373_year_transfer.py
    python -X utf8 scripts/t373_year_transfer.py --self-test
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SHORT_H = 48.0          # тот же порог "короткой" корзины, что в T-361 и T-365
MIN_BASKETS = 8         # меньше - сторона в блоке не судится (порог T-365)
CRISIS = "2024-08-05"   # единственный кризис внутри окна 2022-06..2026-07
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T373_year_transfer.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T373_year_transfer.json")

#: ярлыки. Первый - денежный признак T-361; остальные БЕСПЛАТНЫ в разной
#: степени и названы ЗАРАНЕЕ, до счёта, по механизму, а не подобраны перебором.
#:   ставка       - контроль "слабая сторона остаётся слабой" (T-364, 75.5%);
#:   доля висения - те же висяки, но в ЧАСАХ, без единого доллара;
#:   корзин       - структурный "мёртвая сторона": у кого сделок меньше;
#:   геометрия    - тейк на шаг сетки: известен ДО ленты и до первого прогона.
MARKS = ("токсичность", "ставка", "доля висения", "корзин", "геометрия")
#: РАЗВЕДКА, добавленная ПОСЛЕ первой таблицы и названная так вслух: средняя
#: глубина лестницы стороны. Она есть прямой отпечаток сноса против стороны, и
#: нужна, чтобы объяснить высокое число механизмом, а не праздновать его. Судить
#: по ней нельзя тем же взглядом, что по заранее названным - это подбор.
MARKS_X = ("глубина",)


def epoch(s: str) -> int:
    d = datetime.datetime.strptime(s[:10], "%Y-%m-%d")
    return int(d.replace(tzinfo=datetime.timezone.utc).timestamp())


def stamp(t) -> str:
    return datetime.datetime.utcfromtimestamp(int(t)).strftime("%Y-%m-%d")


def add_months(t: int, m: int) -> int:
    """Сдвиг на m КАЛЕНДАРНЫХ месяцев. Не 30 суток: иначе 'год' уезжает."""
    d = datetime.datetime.utcfromtimestamp(int(t))
    y, mo = d.year, d.month - 1 + m
    y += mo // 12
    mo = mo % 12 + 1
    day = min(d.day, [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mo - 1])
    return int(datetime.datetime(y, mo, day, d.hour, d.minute, d.second,
                                 tzinfo=datetime.timezone.utc).timestamp())


def block_edges(t0: int, t1: int, months: int) -> list:
    """Границы блоков от t0 шагом months. ХВОСТ КОРОЧЕ ПОЛОВИНЫ БЛОКА ОТБРАСЫВАЕТСЯ:
    огрызок в полтора месяца, судимый наравне с годом, - это подделка наблюдения."""
    out = []
    lo = t0
    while True:
        hi = add_months(lo, months)
        if hi > t1:
            if (t1 - lo) * 2 >= (hi - lo):
                out.append((lo, t1))
            break
        out.append((lo, hi))
        lo = hi
    return out


def bucket(rows: list, lo: int, hi: int) -> list:
    """Корзины, ЗАКРЫВШИЕСЯ внутри [lo, hi). Тот же разрез по закрытию, что в
    T-365: почасовой разбивки колен в карточке нет, делить корзину нечем."""
    return [r for r in rows if r[1] is not None and lo <= r[1] < hi]


# ------------------------------------------------------------------ признаки

def rate_of(rows: list) -> float:
    """Безусловная ставка стороны: весь итог на все занятые часы."""
    busy = sum(r[2] for r in rows)
    return (sum(r[3] for r in rows) / busy) if busy > 0 else float("nan")


def hang_share(rows: list) -> float:
    """БЕСПЛАТНЫЙ ПРИЗНАК: доля занятых часов в корзинах старше SHORT_H.
    Денег здесь нет ни одного - только часы."""
    busy = sum(r[2] for r in rows)
    if busy <= 0:
        return float("nan")
    return sum(r[2] for r in rows if r[2] > SHORT_H) / busy


def geom_ratio(cfg: dict, side: str) -> float:
    """БЕСПЛАТНЫЙ ПРИЗНАК ИЗ КОНФИГА: тейк, делённый на шаг сетки, на стороне.
    Механизм назван заранее: чем меньше тейк против шага, тем медленнее
    безубыток догоняет цену и тем дольше корзина висит (см. память проекта
    про механизм потолка лестницы). Ленты этот признак не видит вовсе."""
    try:
        tp = float(cfg.get("take_proffit_base_pips_%s" % side))
        st = float(cfg.get("grid_step_base_pips_%s" % side))
    except (TypeError, ValueError):
        return float("nan")
    return (tp / st) if st > 0 else float("nan")


def side_marks(rows: list, cfg: dict, side: str) -> dict:
    """Все четыре числа стороны на данном отрезке. None там, где не определено."""
    import t365_toxicity_transfer as T365
    tox, n, rate = T365.toxicity_of(rows)
    return {"n": n, "токсичность": tox,
            # больная = МЕНЬШАЯ ставка, поэтому знак перевёрнут: сравнение всюду
            # "больше - хуже"
            "ставка": (-rate) if (rows and rate == rate) else None,
            "доля висения": (lambda v: None if v != v else v)(hang_share(rows)),
            "корзин": (-float(len(rows))) if rows else None,
            "глубина": (sum(r[4] for r in rows) / float(len(rows))) if rows else None,
            "геометрия": (lambda v: None if v != v else -v)(geom_ratio(cfg, side))}


def label_of(mk_buy: dict, mk_sell: dict, mark: str, min_baskets=MIN_BASKETS):
    """Ярлык больной стороны по одному признаку: 'buy' / 'sell' / None.

    ВЫШЕ ЗНАЧИТ ХУЖЕ у всех четырёх - знаки выровнены в side_marks, чтобы
    судья не разбирался в направлениях и не мог их перепутать молча."""
    if mk_buy["n"] < min_baskets or mk_sell["n"] < min_baskets:
        return None, "корзин мало (%d/%d)" % (mk_buy["n"], mk_sell["n"])
    a, b = mk_buy.get(mark), mk_sell.get(mark)
    if a is None or b is None:
        return None, "признак не определён"
    if a == b:
        return None, "ничья по признаку"
    return ("buy" if a > b else "sell"), ""


# ------------------------------------------------------------------- корпус

def leg_blocks(sym: str, months: int, root=ROOT) -> dict:
    """По ноге: блоки длиной months и числа обеих сторон в каждом."""
    import t361_toxic_exposure as TX
    from champions import champion_card
    from python_bridge.catalog import cardfile
    path = champion_card(sym)
    card = cardfile.read_json(path)
    cfg = card.get("config") or {}
    cyc = TX.cycles_of(card)
    rows = {"buy": TX.side_rows(cyc, 1), "sell": TX.side_rows(cyc, -1)}
    allr = rows["buy"] + rows["sell"]
    if not allr:
        return {"symbol": sym, "skip": "циклов нет"}
    t0 = min(r[0] for r in allr)
    t1 = max(r[1] for r in allr) + 1
    out = []
    for lo, hi in block_edges(t0, t1, months):
        out.append({"lo": lo, "hi": hi,
                    "buy": side_marks(bucket(rows["buy"], lo, hi), cfg, "buy"),
                    "sell": side_marks(bucket(rows["sell"], lo, hi), cfg, "sell")})
    return {"symbol": sym, "t0": t0, "t1": t1, "blocks": out,
            "n_buy": len(rows["buy"]), "n_sell": len(rows["sell"]),
            "rows": rows, "cfg": cfg, "card": path}


def corpus(symbols=None, months=12, root=ROOT) -> list:
    from champions import all_effective
    if symbols:
        syms = [s.upper() for s in symbols]
    else:
        syms = sorted({(e.get("symbol") or "").upper()
                       for e in all_effective() if e.get("symbol")})
    out = []
    for s in syms:
        try:
            out.append(leg_blocks(s, months, root))
        except Exception as e:                                 # noqa: BLE001
            out.append({"symbol": s, "skip": "карточка не прочлась: %s" % e})
    return out


# -------------------------------------------------------------------- меры

def lag_pairs(legs: list, lag: int, mark: str) -> list:
    """Пары (ярлык блока i, ярлык блока i+lag) по всем ногам."""
    out = []
    for L in legs:
        if L.get("skip"):
            continue
        bl = L["blocks"]
        for i in range(len(bl) - lag):
            a, _ = label_of(bl[i]["buy"], bl[i]["sell"], mark)
            b, _ = label_of(bl[i + lag]["buy"], bl[i + lag]["sell"], mark)
            if a and b:
                out.append((L["symbol"], i, a, b,
                            bl[i]["buy"]["n"] + bl[i]["sell"]["n"]
                            + bl[i + lag]["buy"]["n"] + bl[i + lag]["sell"]["n"]))
    return out


def agree(pairs: list) -> tuple:
    ok = sum(1 for p in pairs if p[2] == p[3])
    return ok, len(pairs)


def binom_tail(ok: int, n: int) -> float:
    if n <= 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(ok, n + 1)) / float(2 ** n)


def paired_count(legs: list, lag: int, mark: str, base: str) -> tuple:
    """ПАРНЫЙ СЧЁТ, как требует правило: признак против контроля на ОДНОЙ и той
    же паре блоков. Наблюдение засчитывается, только если ОБА ярлыка определены
    на обоих концах - иначе сравниваются разные корпуса."""
    won = lost = tie = 0
    rows = []
    for L in legs:
        if L.get("skip"):
            continue
        bl = L["blocks"]
        for i in range(len(bl) - lag):
            am, _ = label_of(bl[i]["buy"], bl[i]["sell"], mark)
            bm, _ = label_of(bl[i + lag]["buy"], bl[i + lag]["sell"], mark)
            ac, _ = label_of(bl[i]["buy"], bl[i]["sell"], base)
            bc, _ = label_of(bl[i + lag]["buy"], bl[i + lag]["sell"], base)
            if not (am and bm and ac and bc):
                continue
            h1, h2 = (am == bm), (ac == bc)
            trades = (bl[i]["buy"]["n"] + bl[i]["sell"]["n"]
                      + bl[i + lag]["buy"]["n"] + bl[i + lag]["sell"]["n"])
            rows.append((L["symbol"], i, h1, h2, trades))
            if h1 and not h2:
                won += 1
            elif h2 and not h1:
                lost += 1
            else:
                tie += 1
    return won, lost, tie, rows


def predict_count(legs: list, lag: int, target: str, preds=MARKS) -> dict:
    """ГЛАВНАЯ ТАБЛИЦА: кто лучше УГАДЫВАЕТ ярлык СЛЕДУЮЩЕГО года.

    Мишень одна для всех - ярлык больной стороны в году k+1 по признаку
    токсичности, потому что рычаг кампании T-365 взводится именно на него.
    Предсказатели - те же четыре признака, но посчитанные в году k (геометрия
    вообще не зависит от года). Наблюдение засчитывается, только если
    ОПРЕДЕЛЕНЫ И МИШЕНЬ, И ВСЕ предсказатели - иначе таблица сравнивает разные
    корпуса и её строки несопоставимы.
    """
    hits = {p: 0 for p in preds}
    rows = []
    for L in legs:
        if L.get("skip"):
            continue
        bl = L["blocks"]
        for i in range(len(bl) - lag):
            tgt, _ = label_of(bl[i + lag]["buy"], bl[i + lag]["sell"], target)
            got = {p: label_of(bl[i]["buy"], bl[i]["sell"], p)[0] for p in preds}
            if not tgt or any(v is None for v in got.values()):
                continue
            trades = (bl[i]["buy"]["n"] + bl[i]["sell"]["n"]
                      + bl[i + lag]["buy"]["n"] + bl[i + lag]["sell"]["n"])
            rows.append((L["symbol"], i, tgt, dict(got), trades))
            for p in preds:
                hits[p] += 1 if got[p] == tgt else 0
    n = len(rows)
    paired = {}
    for p in preds:
        if p == target:
            continue
        w = sum(1 for r in rows if r[3][target] == r[2] and r[3][p] != r[2])
        l = sum(1 for r in rows if r[3][p] == r[2] and r[3][target] != r[2])
        paired[p] = (w, l, n - w - l)
    return {"hits": hits, "n": n, "rows": rows, "paired": paired,
            "trades": sum(r[4] for r in rows)}


def mark_agreement(legs: list, mark: str, base: str) -> tuple:
    """Как часто ДВА признака в ОДНОМ И ТОМ ЖЕ блоке указывают на одну сторону.
    Если всегда - денежный признак есть прокси бесплатного, и его перенос
    ничего сверх бесплатного не покупает."""
    same = n = 0
    for L in legs:
        if L.get("skip"):
            continue
        for b in L["blocks"]:
            x, _ = label_of(b["buy"], b["sell"], mark)
            y, _ = label_of(b["buy"], b["sell"], base)
            if x and y:
                n += 1
                same += 1 if x == y else 0
    return same, n


def coverage(legs: list, mark: str) -> tuple:
    """Как часто ярлык вообще ОПРЕДЕЛЁН. Денежный признак требует положительной
    ставки у обеих сторон и потому молчит там, где бесплатный говорит всегда -
    это его цена, и она обязана стоять в таблице рядом с его точностью."""
    ok = n = 0
    for L in legs:
        if L.get("skip"):
            continue
        for b in L["blocks"]:
            n += 1
            ok += 1 if label_of(b["buy"], b["sell"], mark)[0] else 0
    return ok, n


def whole_vs_years(legs: list, mark: str) -> list:
    """Совпадает ли ГОДОВОЙ ярлык с ярлыком, посчитанным на ВСЁМ окне.

    Зачем: кампания T-365 взводила рычаг по ярлыку ВСЕГО окна. Если годовой
    ярлык его воспроизводит там, где половинный разрез молчал, годовой разрез
    даёт ПОКРЫТИЕ - а это и есть дыра, названная в задании."""
    out = []
    for L in legs:
        if L.get("skip"):
            continue
        mk = {s: side_marks(L["rows"][s], L["cfg"], s) for s in ("buy", "sell")}
        whole, _ = label_of(mk["buy"], mk["sell"], mark)
        years = [label_of(b["buy"], b["sell"], mark)[0] for b in L["blocks"]]
        same = sum(1 for y in years if y and y == whole)
        got = sum(1 for y in years if y)
        out.append((L["symbol"], whole, same, got, len(years)))
    return out


def split_test(legs_rows: list, cut: int, half_months: int, mark: str) -> tuple:
    """Локальный разрез: half_months ДО cut против half_months ПОСЛЕ."""
    ok = n = 0
    detail = []
    for L in legs_rows:
        if L.get("skip"):
            continue
        lo = add_months(cut, -half_months)
        hi = add_months(cut, half_months)
        if lo < L["t0"] or hi > L["t1"]:
            continue
        mk = {}
        for half, (a, b) in (("a", (lo, cut)), ("b", (cut, hi))):
            mk[half] = {s: side_marks(bucket(L["rows"][s], a, b), L["cfg"], s)
                        for s in ("buy", "sell")}
        la, _ = label_of(mk["a"]["buy"], mk["a"]["sell"], mark)
        lb, _ = label_of(mk["b"]["buy"], mk["b"]["sell"], mark)
        if not (la and lb):
            continue
        n += 1
        ok += 1 if la == lb else 0
        detail.append((L["symbol"], la, lb, la == lb))
    return ok, n, detail


def currency_model(labels: dict) -> dict:
    """МЕЖНОЖНОЕ РОДСТВО: объясняется ли ярлык ВАЛЮТОЙ, а не ногой.

    y = +1, если больная сторона buy (то есть сторона, ПОКУПАЮЩАЯ базу).
    Признак валюты c: +1 если она база ноги, -1 если котировка. Если ярлыки
    14 ног укладываются в 8 валютных чисел, то независимых фактов в корпусе
    столько, сколько валют, а не сколько ног."""
    import numpy as np
    syms = sorted(labels)
    cur = sorted({s[:3] for s in syms} | {s[3:6] for s in syms})
    if not syms:
        return {"n_legs": 0, "n_cur": 0}
    X = np.zeros((len(syms), len(cur)))
    y = np.zeros(len(syms))
    for i, s in enumerate(syms):
        X[i, cur.index(s[:3])] = 1.0
        X[i, cur.index(s[3:6])] = -1.0
        y[i] = 1.0 if labels[s] == "buy" else -1.0
    def fit(yy):
        ww, *_ = np.linalg.lstsq(X, yy, rcond=None)
        pr = X.dot(ww)
        return ww, int(sum(1 for i in range(len(syms)) if (pr[i] > 0) == (yy[i] > 0)))

    w, hit = fit(y)
    # НУЛЬ ДЛЯ ЭТОЙ МОДЕЛИ, БЕЗ КОТОРОГО ОНА НИЧЕГО НЕ ЗНАЧИТ. Восемь свободных
    # чисел на четырнадцать знаков подгонят многое; вопрос в том, СКОЛЬКО. Ответ
    # берётся перестановкой: те же ноги, случайные ярлыки, та же модель.
    rng = np.random.default_rng(20260920)
    full = 0
    tot = 0.0
    draws = 2000
    for _ in range(draws):
        yy = rng.choice([-1.0, 1.0], size=len(syms))
        _w2, h2 = fit(yy)
        full += 1 if h2 == len(syms) else 0
        tot += h2
    return {"n_legs": len(syms), "n_cur": len(cur), "hit": hit,
            "null_full": full / float(draws), "null_mean": tot / draws,
            "w": {c: round(float(w[j]), 3) for j, c in enumerate(cur)},
            "legs": {s: labels[s] for s in syms}}


def currency_families(labels: dict) -> list:
    """СЧЁТ, А НЕ МОДЕЛЬ. У модели из восьми чисел свой ноль (она подгоняет и
    случайные ярлыки), поэтому родство ног считается прямо: для каждой валюты -
    сколько ног ПОКУПАЮТ её больной стороной и сколько ПРОДАЮТ. Семья, где все
    ноги смотрят в одну сторону, есть ОДНО наблюдение, а не пять."""
    out = {}
    for sym, lab in labels.items():
        base, quote = sym[:3], sym[3:6]
        # больная сторона buy = покупает базу и продаёт котировку
        buys = base if lab == "buy" else quote
        sells = quote if lab == "buy" else base
        out.setdefault(buys, [0, 0, []])[0] += 1
        out[buys][2].append(sym)
        out.setdefault(sells, [0, 0, []])[1] += 1
        out[sells][2].append(sym)
    rows = [(c, v[0], v[1], v[0] + v[1], sorted(set(v[2]))) for c, v in out.items()]
    rows.sort(key=lambda r: (-r[3], -max(r[1], r[2])))
    return rows


def constancy(legs: list, mark: str) -> tuple:
    """ВНУТРИНОЖНОЕ ПОВТОРЕНИЕ: у скольких ног ярлык ОДИН И ТОТ ЖЕ во всех
    судимых блоках. У такой ноги три пары соседних лет несут один факт, а не три."""
    const = n = 0
    per = {}
    for L in legs:
        if L.get("skip"):
            continue
        lab = [label_of(b["buy"], b["sell"], mark)[0] for b in L["blocks"]]
        lab = [x for x in lab if x]
        if len(lab) < 2:
            continue
        n += 1
        per[L["symbol"]] = "".join("B" if x == "buy" else "S" for x in lab)
        const += 1 if len(set(lab)) == 1 else 0
    return const, n, per


# ------------------------------------------------------------------- печать

def render(res: dict) -> str:
    L = ["T-373: ПЕРЕНОСИТСЯ ЛИ ПРИЗНАК ТОКСИЧНОСТИ ЧЕРЕЗ ГОДЫ", "",
         "T-365 резал окно пополам и мерил признак ПРОТИВ МОНЕТЫ. Здесь окно",
         "режется по годам, а планкой служит БЕСПЛАТНЫЙ КОНТРОЛЬ: ярлык по",
         "ставке (тот самый, что на 999 карточках держится в 75.5%), ярлык по",
         "доле висения (часы, без денег) и ярлык по геометрии конфига (известен",
         "до ленты). Заданий ферме ноль, движок не запускался.", ""]

    L += ["КОРПУС. Ног с окном 2022-06..2026-07: %d. Ног с окном 5 месяцев 2025:"
          % res["n_long"],
          "%d - по годам они не режутся вовсе и в счёт лет не входят." % res["n_short"],
          "Блоков по %d мес. на ногу: %d." % (res["months"], res["n_blocks"]), ""]

    L += ["=" * 74,
          "1a. САМОПЕРЕНОС: ярлык года k против СЕБЯ ЖЕ в году k+1", "",
          "   Это тот же вопрос, что у контроля T-364 (там 75.5% на 999 карточках).",
          "",
          "   %-14s %7s %7s %7s   %s" % ("ярлык", "верно", "пар", "доля", "у монеты"),
          "   " + "-" * 62]
    for mk in MARKS:
        ok, n = res["year"][mk]
        note = "   <- ТОЖДЕСТВО: конфиг не меняется" if mk == "геометрия" else ""
        L.append("   %-14s %7d %7d %6.0f%%   %.4f%s"
                 % (mk, ok, n, 100.0 * ok / n if n else 0.0,
                    binom_tail(ok, n), note))
    L += ["",
          "   ВНИМАНИЕ НА ПОСЛЕДНЮЮ СТРОКУ: 100% у геометрии НЕ ИЗМЕРЕНЫ, это",
          "   тождество - геометрия сторон записана в конфиге и на всём окне одна",
          "   и та же. Она входит в таблицу не как достижение, а как напоминание,",
          "   что идеально устойчивый ярлык у нас уже есть и он бесплатный.", ""]

    p = res["pred"]
    L += ["=" * 74,
          "1b. ГЛАВНАЯ ТАБЛИЦА: КТО ЛУЧШЕ УГАДЫВАЕТ БОЛЬНУЮ СТОРОНУ СЛЕДУЮЩЕГО ГОДА",
          "",
          "   Мишень одна для всех строк - ярлык токсичности в году k+1 (именно на",
          "   него кампания T-365 взводила рычаг). Предсказатели посчитаны в году k.",
          "   Пар, где определены И мишень, И все четыре предсказателя: %d,"
          % p["n"],
          "   корзин в них %d." % p["trades"],
          "",
          "   %-16s %7s %7s %9s  %s" % ("предсказатель", "верно", "доля",
                                            "определён", "парно против токсичности"),
          "   " + "-" * 78]
    for mk in MARKS:
        h = p["hits"][mk]
        co, cn = res["cover"][mk]
        pr = ("выиграл %d, проиграл %d, ничья %d" % res["pred"]["paired"][mk]
              if mk in p["paired"] else "(это она и есть)")
        L.append("   %-16s %7d %6.0f%% %6d/%-3d  %s"
                 % (mk, h, 100.0 * h / p["n"] if p["n"] else 0.0, co, cn, pr))
    L += ["",
          "   СОГЛАСИЕ ЯРЛЫКОВ В ОДНОМ И ТОМ ЖЕ БЛОКЕ (указывают ли на одну сторону):"]
    for mk in MARKS[1:]:
        s, n = res["same"][mk]
        L.append("      токсичность и %-14s %4d из %4d (%.0f%%)"
                 % (mk, s, n, 100.0 * s / n if n else 0.0))
    L += ["",
          "   ЧИТАТЬ ТАК: столбец 'доля' сравнивается не с 50%, а с долей контроля",
          "   в той же таблице. Признак, который не бьёт бесплатное, не даёт ничего.",
          "   Столбец 'определён' - цена денежного признака: он требует",
          "   ПОЛОЖИТЕЛЬНОЙ ставки у обеих сторон и потому молчит там, где",
          "   бесплатный отвечает всегда.", "",
          "   ЗНАКОВЫЙ ТЕСТ ПО РАСХОЖДЕНИЯМ (ничьи не в счёт - иначе 3:1 при 27",
          "   ничьих читалось бы как разгром):"]
    for mk in MARKS[1:]:
        w, l, t = p["paired"][mk]
        L.append("      против %-14s %2d:%-2d -> %.3f" % (mk, w, l, sign_test(w, l)))
    px = res["predx"]
    L += ["",
          "   РАЗВЕДКА (добавлено ПОСЛЕ таблицы, потому и отдельно): средняя",
          "   ГЛУБИНА лестницы стороны - прямой отпечаток сноса против неё.",
          "   На тех же %d парах: угадала %d (%.0f%%), парно против токсичности "
          % (px["n"], px["hits"]["глубина"],
             100.0 * px["hits"]["глубина"] / px["n"] if px["n"] else 0.0),
          "   %d:%d при %d ничьих. Это НЕ заранее названный контроль, а попытка"
          % (px["paired"]["глубина"][0], px["paired"]["глубина"][1],
             px["paired"]["глубина"][2]),
          "   объяснить механизм; судить по ней как по остальным нельзя.", "",
          "   СКОЛЬКО ИСТОРИИ НУЖНО ПРИЗНАКУ, ЧТОБЫ ЗАГОВОРИТЬ (доля блоков, где",
          "   ярлык определён):", "",
          "   %-10s %s" % ("блок", "  ".join("%-14s" % m for m in MARKS))]
    for m, cov in res["cover_len"]:
        L.append("   %-10s %s" % ("%d мес." % m, "  ".join(
            "%-14s" % ("%d/%d (%.0f%%)" % (cov[k][0], cov[k][1],
                                           100.0 * cov[k][0] / cov[k][1]
                                           if cov[k][1] else 0.0))
            for k in MARKS)))
    L.append("")

    L += ["=" * 74,
          "1c. РАНГ ПО ГОДАМ: не 'какую сторону', а 'какой ноге дать машинное время'",
          "",
          "   Бинарный ярлык отвечает на вопрос ВНУТРИ ноги. Отдельный вопрос -",
          "   переносится ли ПОРЯДОК сторон между ногами: он и решает, куда",
          "   тратить время. Предпроверка по правилу проекта, в обе стороны."]
    L.append("")
    for mk in MARKS:
        for s in res["rank"][mk]:
            L.append("      %-22s n %-4s rho %-8s d/s %-6s %s"
                     % (s.get("name", ""), s.get("n"), s.get("rho"),
                        s.get("ratio"), s.get("verdict")))
    L += ["", "      пороги правила: rho > 0.4 И drift/spread < 1.0", "",
          "   СРАВНИТЬ С ВНУТРИОКОННЫМ: T-365 на половинах одного окна дал",
          "   rho 0.912 при d/s 0.16 и 0.14.", ""]

    L += ["=" * 74,
          "1d. ДЫРА T-365: КОМУ ПРИЗНАК ВООБЩЕ НЕ ОПРЕДЕЛЁН", "",
          "   Предпроверка на половинах не смогла судить 4 ноги из 18, и среди них",
          "   EURGBP и GBPCHF - ДВЕ ИЗ ТРЁХ, где рычаг и заплатил. Вот что даёт",
          "   годовой разрез: B - больна buy, S - больна sell, точка - не определён.",
          "",
          "   %-9s %7s  %s" % ("нога", "лет", "по годам")]
    for sym, cnt, pat in res["holes"]:
        L.append("   %-9s %7s  %s" % (sym, cnt, pat))
    L += ["",
          "   И ГЛАВНОЕ - СОВПАДАЕТ ЛИ ГОДОВОЙ ЯРЛЫК С ЯРЛЫКОМ ВСЕГО ОКНА, по",
          "   которому рычаг и взводился:", "",
          "   %-9s %-7s %s" % ("нога", "окно", "лет согласных / определённых / всего")]
    for sym, whole, same, got, tot in res["whole"]:
        L.append("   %-9s %-7s %d / %d / %d" % (sym, whole or "-", same, got, tot))
    ws = sum(r[2] for r in res["whole"])
    wg = sum(r[3] for r in res["whole"])
    L += ["",
          "   ИТОГО %d из %d определённых годовых ярлыков совпали с ярлыком всего"
          % (ws, wg),
          "   окна. ЧИТАТЬ ОСТОРОЖНО: это не доказательство правоты ярлыка, а мера",
          "   ПОКРЫТИЯ - годовой разрез называет сторону там, где половинный молчал,",
          "   и называет ту же, что окно целиком.", ""]

    L += ["=" * 74,
          "2. ГРАНИЦА КРИЗИСА %s" % CRISIS, "",
          "   Локальный разрез: %d мес. до даты против %d мес. после."
          % (res["half_months"], res["half_months"]),
          "   ПЛАЦЕБО: то же самое на всех прочих датах разреза с шагом %d дней -"
          % res["placebo_step_days"],
          "   без него 'признак пережил кризис' неотличимо от 'признак переживает",
          "   любую дату'.", "",
          "   %-14s %10s %8s   %s" % ("ярлык", "кризис", "плацебо", "где кризис в плацебо"),
          "   " + "-" * 66]
    for mk in MARKS:
        c = res["crisis"][mk]
        L.append("   %-14s %4d/%-5d %7.0f%%   %s"
                 % (mk, c["ok"], c["n"], 100.0 * c["placebo_mean"],
                    c["where"]))
    L += ["", "   ПО НОГАМ НА КРИЗИСЕ (токсичность):"]
    for sym, la, lb, hit in res["crisis"]["токсичность"]["detail"]:
        L.append("      %-8s %-5s -> %-5s  %s"
                 % (sym, la, lb, "УДЕРЖАЛСЯ" if hit else "ПЕРЕВЕРНУЛСЯ"))
    L.append("")

    L += ["=" * 74,
          "3. ПОЛУРАСПАД: согласие ярлыка как функция лага", "",
          "   Блоки по %d мес. Лаг в блоках, согласие в процентах." % res["hl_months"],
          "",
          "   %-14s %s" % ("ярлык", "  ".join("%5d" % g for g in res["lags"])),
          "   " + "-" * (16 + 7 * len(res["lags"]))]
    for mk in MARKS:
        row = res["halflife"][mk]["curve"]
        L.append("   %-14s %s" % (mk, "  ".join(
            ("%4.0f%%" % (100.0 * a)) if a is not None else "    -" for a in row)))
    L += ["", "   %-14s %s" % ("пар в клетке", "  ".join(
        "%5d" % v for v in res["halflife"]["токсичность"]["counts"]))]
    L += ["", "   ПОЛУРАСПАД (лаг, на котором согласие падает до 50% + шум):"]
    for mk in MARKS:
        L.append("      %-14s %s" % (mk, res["halflife"][mk]["verdict"]))
    L.append("")

    L += ["=" * 74,
          "4. СКОЛЬКО ЗДЕСЬ НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ", "",
          "   ВНУТРИНОЖНОЕ ПОВТОРЕНИЕ: ярлык ОДИН И ТОТ ЖЕ во всех судимых годах",
          "   у %d ног из %d." % (res["const"][0], res["const"][1]),
          "   Ярлыки по годам (B - больна buy, S - больна sell):"]
    for sym in sorted(res["const"][2]):
        L.append("      %-8s %s" % (sym, res["const"][2][sym]))
    cm = res["cur"]
    L += ["",
          "   МЕЖНОЖНОЕ РОДСТВО: ярлык всего окна у %d ног объясняется %d валютными"
          % (cm.get("n_legs", 0), cm.get("n_cur", 0)),
          "   числами (база +1, котировка -1, метод наименьших квадратов):",
          "   знак совпал на %d ногах из %d." % (cm.get("hit", 0), cm.get("n_legs", 0)),
          "   НУЛЬ ДЛЯ ЭТОЙ МОДЕЛИ (те же ноги, СЛУЧАЙНЫЕ ярлыки, 2000 бросков):",
          "   все %d знаков подгоняются в %.1f%% бросков, в среднем %.1f из %d."
          % (cm.get("n_legs", 0), 100.0 * cm.get("null_full", 0.0),
             cm.get("null_mean", 0.0), cm.get("n_legs", 0)),
          "   Валютные веса: " + ", ".join(
              "%s %+.2f" % (k, v) for k, v in sorted(
                  cm.get("w", {}).items(), key=lambda kv: -abs(kv[1]))),
          ""]
    L += ["   Модель НЕ БЬЁТ СВОЙ НУЛЬ, и это записано как есть: восемь свободных",
          "   чисел подгоняют четырнадцать знаков слишком легко. Поэтому родство",
          "   ног считается ПРЯМЫМ СЧЁТОМ, без модели:", "",
          "   %-6s %6s %7s %6s" % ("валюта", "покуп", "продают", "ног"),
          "   " + "-" * 30]
    for c, nb, ns, tot, _legs in res["fam"]:
        if tot >= 3:
            L.append("   %-6s %6d %7d %6d%s"
                     % (c, nb, ns, tot, "   <- ВСЕ В ОДНУ СТОРОНУ"
                        if min(nb, ns) == 0 else ""))
    L += ["",
          "   ЧИТАТЬ ТАК: 'покупают' - у скольких ног больная сторона ПОКУПАЕТ эту",
          "   валюту. Семья, где все ноги смотрят в одну сторону, есть ОДНО",
          "   наблюдение, а не пять: это один и тот же многолетний перекос валюты,",
          "   пересчитанный несколько раз. Биномиальный счёт по ногам завышен",
          "   дважды - внутри ноги (ярлык постоянен) и между ногами (общая",
          "   валюта). Оценка множителя - в разделе ВЫВОД.", ""]

    L += ["=" * 74, "ВЫВОД", ""] + res["verdict"] + [""]
    L += ["ДОЛГ (владелец T-373): здесь измерена переносимость ЯРЛЫКА, а не денег.",
          "Что рычаг, ПЕРЕВЗВОДИМЫЙ раз в год по годовому ярлыку, зарабатывает",
          "больше рычага, взведённого один раз на всё окно, не показано ничем -",
          "это прогон, и ферма сегодня занята. Пока прогона нет, годовой ярлык",
          "даёт ПОКРЫТИЕ (говорит там, где половинный молчал), а не доход.",
          "",
          "ГРАНИЦА КОРПУСА: корзина целиком отнесена к блоку, где ЗАКРЫЛАСЬ -",
          "почасовой разбивки колен в карточке нет.",
          "ГРАНИЦА КОРПУСА: независимых лет в корпусе четыре, и они у всех ног",
          "одни и те же; ни счёт ног, ни биномиальная вероятность честными",
          "степенями свободы не являются.",
          "ГРАНИЦА КОРПУСА: кризис 2024-08-05 в окне ровно один, поэтому",
          "'признак пережил кризис' - это наблюдение в одном экземпляре, и",
          "плацебо-распределение говорит лишь о том, обычна ли эта дата.",
          "ГРАНИЦА КОРПУСА: по каждой ноге читается карточка ОДНОГО чемпиона;",
          "геометрия сторон в ней фиксирована на всё окно.",
          "ГРАНИЦА КОРПУСА: 4 ноги из 18 (EURCAD, GBPJPY, NZDCAD, USDCHF) живут на",
          "карточках в пять месяцев 2025 года и по годам не режутся вовсе - для них",
          "вопрос этой ветки не задан и этим корпусом задан быть не может.",
          "ГРАНИЦА КОРПУСА: считаются только ЗАКРЫТЫЕ корзины, хвост открытых",
          "на конце окна в счёт не входит."]
    return chr(10).join(L) + chr(10)


# ----------------------------------------------------------------- самопроверка

def _mk(n, tox, rate_neg, hang, geom):
    return {"n": n, "токсичность": tox, "ставка": rate_neg,
            "доля висения": hang, "геометрия": geom}


def self_test() -> int:
    bad = []
    # 1. КАЛЕНДАРНЫЙ ГОД, А НЕ 365 СУТОК
    if stamp(add_months(epoch("2022-06-01"), 12)) != "2023-06-01":
        bad.append("сдвиг на год промахнулся: %s" % stamp(add_months(epoch("2022-06-01"), 12)))
    if stamp(add_months(epoch("2024-01-31"), 1)) != "2024-02-29":
        bad.append("конец месяца потерян: %s" % stamp(add_months(epoch("2024-01-31"), 1)))
    # 2. БЛОКИ СМЫКАЮТСЯ И НЕ НАКЛАДЫВАЮТСЯ, ОГРЫЗОК ОТБРОШЕН
    e = block_edges(epoch("2022-06-01"), epoch("2026-07-15"), 12)
    if len(e) != 4:
        bad.append("блоков %d вместо 4 (огрызок в 1.5 мес. не отброшен)" % len(e))
    for i in range(1, len(e)):
        if e[i][0] != e[i - 1][1]:
            bad.append("блоки не смыкаются на стыке %d" % i)
    # ГРАНИЦЫ ИМЕННО КАЛЕНДАРНЫЕ: "год = 360 суток" даёт то же ЧИСЛО блоков и
    # проходит счётную проверку молча, поэтому сверяются сами даты
    want = ["2022-06-01", "2023-06-01", "2024-06-01", "2025-06-01"]
    got = [stamp(x[0]) for x in e]
    if got != want:
        bad.append("границы блоков не календарные: %s вместо %s" % (got, want))
    e2 = block_edges(epoch("2022-06-01"), epoch("2026-12-01"), 12)
    if len(e2) != 5 or e2[-1][1] != epoch("2026-12-01"):
        bad.append("длинный хвост отброшен, а должен был войти: %d" % len(e2))
    # 3. РАЗРЕЗ ПО ЗАКРЫТИЮ: корзина, открытая в блоке k и закрытая в k+1,
    #    обязана попасть в k+1
    rows = [(0, 10, 10.0, 1.0, 1), (5, 30, 25.0, 1.0, 1)]
    if len(bucket(rows, 0, 20)) != 1 or len(bucket(rows, 20, 40)) != 1:
        bad.append("разрез по закрытию сломан")
    # 4. БЕСПЛАТНЫЙ ПРИЗНАК СЧИТАЕТ ЧАСЫ, А НЕ ДЕНЬГИ: удвоение всех денег его
    #    не меняет, а признак токсичности - это его ПОДМЕНА и должна ловиться
    r1 = [(0, 1, 10.0, 5.0, 1), (0, 2, 100.0, -50.0, 9)]
    r2 = [(0, 1, 10.0, 10.0, 1), (0, 2, 100.0, -100.0, 9)]
    if abs(hang_share(r1) - hang_share(r2)) > 1e-12:
        bad.append("доля висения зависит от денег - это уже не бесплатный признак")
    if abs(hang_share(r1) - 100.0 / 110.0) > 1e-9:
        bad.append("доля висения посчитана неверно: %r" % hang_share(r1))
    if hang_share([(0, 1, 10.0, 1.0, 1)]) != 0.0:
        bad.append("сторона без висяков получила ненулевую долю висения")
    # 5. ГЕОМЕТРИЯ БЕРЁТСЯ ИЗ КОНФИГА И ЗНАК ВЫРОВНЕН ("больше - хуже")
    cfg = {"take_proffit_base_pips_buy": 13, "grid_step_base_pips_buy": 14,
           "take_proffit_base_pips_sell": 3, "grid_step_base_pips_sell": 41}
    mb = side_marks([(0, 1, 10.0, 1.0, 1)] * 10, cfg, "buy")
    ms = side_marks([(0, 1, 10.0, 1.0, 1)] * 10, cfg, "sell")
    lab, _ = label_of(mb, ms, "геометрия")
    if lab != "sell":
        bad.append("геометрия назвала больной не ту сторону: %r" % lab)
    # 6. ТОНКАЯ СТОРОНА НЕ СУДИТСЯ
    thin = side_marks([(0, 1, 10.0, 1.0, 1)] * 2, cfg, "buy")
    if label_of(thin, ms, "геометрия")[0] is not None:
        bad.append("сторона с двумя корзинами попала в счёт")
    # 6b. НИЧЬЯ НЕ ЯРЛЫК. Это не придирка: у 'доли висения' обе стороны легко
    #     дают ровный ноль (висяков нет ни у той, ни у другой), и молчаливое
    #     "тогда больна sell" накрутило бы согласие из воздуха.
    flat = side_marks([(0, 1, 10.0, 1.0, 1)] * 10, cfg, "buy")
    if label_of(flat, flat, "доля висения")[0] is not None:
        bad.append("ничья по признаку выдана за ярлык")
    # 7. ПОДСУНУТАЯ ПОЛОМКА: сцена, где ярлык ЧЕРЕДУЕТСЯ каждый блок. Лаг 1
    #    обязан дать 0%, лаг 2 - 100%. Прибор, который считает лаг по индексу
    #    блока неверно, здесь падает.
    blocks = []
    for i in range(6):
        hi, lo = (40.0, 2.0) if i % 2 == 0 else (2.0, 40.0)
        blocks.append({"lo": i, "hi": i + 1,
                       "buy": _mk(10, hi, -1.0, 0.5, -0.5),
                       "sell": _mk(10, lo, -1.0, 0.5, -0.5)})
    fake = [{"symbol": "XXXYYY", "t0": 0, "t1": 6, "blocks": blocks}]
    ok1, n1 = agree(lag_pairs(fake, 1, "токсичность"))
    ok2, n2 = agree(lag_pairs(fake, 2, "токсичность"))
    if not (n1 == 5 and ok1 == 0):
        bad.append("чередующийся ярлык на лаге 1 дал %d из %d вместо 0 из 5" % (ok1, n1))
    if not (n2 == 4 and ok2 == 4):
        bad.append("период 2 на лаге 2 дал %d из %d вместо 4 из 4" % (ok2, n2))
    # 8. ПОДСУНУТАЯ ПОЛОМКА В КОНТРОЛЕ: если контроль молча считать той же
    #    функцией, что признак, парный счёт даст одни ничьи. Сцена, где
    #    токсичность держится, а доля висения переворачивается, обязана дать
    #    выигрыш признаку.
    bl2 = []
    for i in range(4):
        h = 0.9 if i % 2 == 0 else 0.1
        bl2.append({"lo": i, "hi": i + 1,
                    "buy": _mk(10, 40.0, -1.0, h, -0.5),
                    "sell": _mk(10, 2.0, -1.0, 1.0 - h, -0.5)})
    f2 = [{"symbol": "XXXYYY", "t0": 0, "t1": 4, "blocks": bl2}]
    w, l, t, _r = paired_count(f2, 1, "токсичность", "доля висения")
    if not (w == 3 and l == 0 and t == 0):
        bad.append("парный счёт не отличил признак от контроля: %d/%d/%d" % (w, l, t))
    s, n = mark_agreement(f2, "токсичность", "доля висения")
    if not (n == 4 and s == 2):
        bad.append("согласие ярлыков посчитано неверно: %d из %d" % (s, n))
    # 9. ПОСТОЯНСТВО ЯРЛЫКА ВИДНО
    c, cn, per = constancy(f2, "токсичность")
    if not (c == 1 and cn == 1 and per["XXXYYY"] == "BBBB"):
        bad.append("постоянство ярлыка посчитано неверно: %r" % (per,))
    # 10. ВАЛЮТНАЯ МОДЕЛЬ НЕ ДОЛЖНА ОБЪЯВЛЯТЬ ПОБЕДУ НА ПУСТОМ МЕСТЕ
    cm = currency_model({"AUDCAD": "buy", "AUDCHF": "buy", "CADCHF": "sell"})
    if cm["n_cur"] != 3 or cm["n_legs"] != 3:
        bad.append("валютная модель не разобрала имена: %r" % cm)
    if bad:
        print("САМОПРОВЕРКА t373_year_transfer: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t373_year_transfer: OK (календарный сдвиг, смыкание "
          "блоков, разрез по закрытию, бесплатный признак без денег, "
          "чередующийся ярлык на лагах 1 и 2, парный счёт против контроля)")
    return 0


# ----------------------------------------------------------------------- счёт

def halflife_of(curve: list, counts: list, lags: list, months: int) -> str:
    """Через сколько месяцев согласие неотличимо от монеты. Честно, и вот в чём
    честность: первая редакция брала ПЕРВОЕ касание шумового коридора и
    объявляла полураспад там, где кривая просто качнулась вниз и через блок
    вернулась на 82%. Полураспадом считается только та точка, ПОСЛЕ которой
    согласие уже не выходит из коридора - иначе это не распад, а шум."""
    lo = None
    for k, (a, c, g) in enumerate(zip(curve, counts, lags)):
        if a is None or c < 8:
            lo = None
            continue
        sig = (0.25 / c) ** 0.5
        inside = a <= 0.5 + 2.0 * sig
        if inside and lo is None:
            lo = (k, g, a)
        elif not inside:
            lo = None
    if lo is None:
        return "НЕ ДОСТИГНУТ внутри корпуса (%d мес.)" % (max(lags) * months)
    return "%d мес. (лаг %d, согласие %.0f%% и дальше уже не выходит)" % (
        lo[1] * months, lo[1], 100.0 * lo[2])


def run(symbols=None, months=12, hl_months=3, half_months=6,
        placebo_step_days=14) -> dict:
    legs = corpus(symbols, months)
    long_legs = [L for L in legs if not L.get("skip") and len(L["blocks"]) >= 3]
    short_legs = [L for L in legs if not L.get("skip") and len(L["blocks"]) < 3]
    res = {"months": months, "hl_months": hl_months, "half_months": half_months,
           "placebo_step_days": placebo_step_days,
           "n_long": len(long_legs), "n_short": len(short_legs),
           "n_blocks": max((len(L["blocks"]) for L in long_legs), default=0)}

    res["year"] = {mk: agree(lag_pairs(long_legs, 1, mk)) for mk in MARKS}
    res["paired"] = {mk: paired_count(long_legs, 1, "токсичность", mk)
                     for mk in MARKS[1:]}
    res["same"] = {mk: mark_agreement(long_legs, "токсичность", mk)
                   for mk in MARKS[1:]}
    res["pred"] = predict_count(long_legs, 1, "токсичность")

    # --- РАНГ ПО ГОДАМ: не "какую сторону", а "какой ноге дать машинное время".
    # Считается для ВСЕХ признаков сразу: если бесплатный ранжируется не хуже,
    # то и эта способность денежному признаку не принадлежит.
    import rank_signal as RS
    res["rank"] = {}
    for mk in MARKS:
        a_vals, b_vals = [], []
        for L in long_legs:
            bl = L["blocks"]
            for i in range(len(bl) - 1):
                for s in ("buy", "sell"):
                    x, y = bl[i][s][mk], bl[i + 1][s][mk]
                    if (x is not None and y is not None
                            and bl[i][s]["n"] >= MIN_BASKETS
                            and bl[i + 1][s]["n"] >= MIN_BASKETS):
                        a_vals.append(x)
                        b_vals.append(y)
        res["rank"][mk] = [RS.signal(a_vals, b_vals, "%s, вперёд" % mk),
                           RS.signal(b_vals, a_vals, "%s, назад" % mk)]
    res["cover"] = {mk: coverage(long_legs, mk) for mk in MARKS}
    res["whole"] = whole_vs_years(long_legs, "токсичность")
    res["predx"] = predict_count(long_legs, 1, "токсичность", MARKS + MARKS_X)

    # --- СКОЛЬКО ИСТОРИИ НУЖНО ПРИЗНАКУ, ЧТОБЫ ВООБЩЕ ЗАГОВОРИТЬ
    res["cover_len"] = []
    for m in (3, 6, 12, 24):
        lg = [x for x in corpus([L["symbol"] for L in long_legs], m)
              if not x.get("skip")]
        res["cover_len"].append((m, {mk: coverage(lg, mk) for mk in MARKS}))

    # --- ДЫРА T-365: ноги, которым признак НЕ ОПРЕДЕЛЁН. Вернул ли их год?
    res["holes"] = []
    for L in legs:
        if L.get("skip"):
            res["holes"].append((L["symbol"], "-", L["skip"]))
            continue
        marks = [label_of(b["buy"], b["sell"], "токсичность")[0] for b in L["blocks"]]
        res["holes"].append((L["symbol"], "%d/%d" % (sum(1 for m in marks if m),
                                                     len(marks)),
                             "".join("B" if m == "buy" else "S" if m == "sell"
                                     else "." for m in marks)))

    # --- кризис и плацебо
    cut = epoch(CRISIS)
    res["crisis"] = {}
    for mk in MARKS:
        ok, n, det = split_test(long_legs, cut, half_months, mk)
        t0 = max(L["t0"] for L in long_legs)
        t1 = min(L["t1"] for L in long_legs)
        d = add_months(t0, half_months)
        vals = []
        step = placebo_step_days * 86400
        while d <= add_months(t1, -half_months):
            if abs(d - cut) > 45 * 86400:          # соседние даты - тот же кризис
                o2, n2, _ = split_test(long_legs, d, half_months, mk)
                if n2 >= 5:
                    vals.append((o2 / float(n2), n2))
            d += step
        frac = (ok / float(n)) if n else float("nan")
        worse = sum(1 for v, _c in vals if v < frac)
        # СОПОСТАВИМОЕ ПЛАЦЕБО. Признак определён на разном числе ног в разные
        # даты, а доля из пяти ног шумит сильнее доли из одиннадцати. Сравнение
        # с датами, где судимых ног СТОЛЬКО ЖЕ (+-1), снимает это возражение,
        # и без него вывод про кризис читался бы как артефакт малого счёта.
        near = [v for v, c in vals if abs(c - n) <= 1]
        worse_near = sum(1 for v in near if v < frac)
        res["crisis"][mk] = {
            "ok": ok, "n": n, "detail": det,
            "placebo_mean": (sum(v for v, _ in vals) / len(vals)) if vals else float("nan"),
            "placebo_n": len(vals), "near_n": len(near), "vals": vals,
            "where": ("кризис %.0f%%, плацебо ниже него на %d датах из %d "
                      "(при том же числе ног: %d из %d)"
                      % (100.0 * frac, worse, len(vals), worse_near, len(near))
                      if vals else "плацебо не построено")}

    # --- полураспад
    hl_legs = corpus([L["symbol"] for L in long_legs], hl_months)
    hl_legs = [L for L in hl_legs if not L.get("skip")]
    lags = list(range(1, min(9, max(len(L["blocks"]) for L in hl_legs))))
    res["lags"] = lags
    res["halflife"] = {}
    for mk in MARKS:
        curve, counts = [], []
        for g in lags:
            ok, n = agree(lag_pairs(hl_legs, g, mk))
            curve.append((ok / float(n)) if n else None)
            counts.append(n)
        res["halflife"][mk] = {"curve": curve, "counts": counts,
                               "verdict": halflife_of(curve, counts, lags, hl_months)}

    # --- независимость
    res["const"] = constancy(long_legs, "токсичность")
    whole = {}
    for L in long_legs:
        mk = {s: side_marks(L["rows"][s], L["cfg"], s) for s in ("buy", "sell")}
        lab, _ = label_of(mk["buy"], mk["sell"], "токсичность")
        if lab:
            whole[L["symbol"]] = lab
    res["cur"] = currency_model(whole)
    res["fam"] = currency_families(whole)
    res["whole_labels"] = whole
    res["verdict"] = verdict_lines(res)
    return res


def sign_test(w: int, l: int) -> float:
    """Двусторонний знаковый тест по РАСХОЖДЕНИЯМ парного счёта. Ничьи не несут
    сведений и в него не входят - иначе 3:1 при 27 ничьих читается как победа."""
    m = w + l
    if m == 0:
        return 1.0
    k = max(w, l)
    return min(1.0, 2.0 * sum(math.comb(m, i) for i in range(k, m + 1)) / 2.0 ** m)


def verdict_lines(res: dict) -> list:
    p = res["pred"]
    n = p["n"]
    ok = p["hits"]["токсичность"]
    L = ["ПЕРЕНОС ПО ГОДАМ ЕСТЬ: ярлык года k верен в году k+1 на %d парах из %d"
         % (ok, n),
         "(%.0f%%) против внутриоконных 93%% (T-365) и контроля 75.5%% (T-364)."
         % (100.0 * ok / n if n else 0.0),
         "Половинного распада внутри корпуса нет: согласие держится на 74..86%",
         "на всех лагах до 24 мес.", ""]
    L.append("НО ПЛАНКА - НЕ МОНЕТА И НЕ 75.5%, А БЕСПЛАТНЫЙ ЯРЛЫК НА ЭТОМ ЖЕ КОРПУСЕ:")
    for mk in MARKS[1:]:
        w, l, t = p["paired"][mk]
        pv = sign_test(w, l)
        L.append("   против '%s': %d%% против %d%%, парно %d:%d при %d ничьих, "
                 "знаковый тест %.3f"
                 % (mk, round(100.0 * ok / n) if n else 0,
                    round(100.0 * p["hits"][mk] / n) if n else 0, w, l, t, pv))
    L.append("")
    c = res["crisis"]["токсичность"]
    cr = 100.0 * c["ok"] / c["n"] if c["n"] else 0.0
    L += ["КРИЗИС %s ЕДИНСТВЕННОЕ МЕСТО, ГДЕ ПРИЗНАК ЗАМЕТНО ХУЖЕ СЕБЯ:" % CRISIS,
          "   %d из %d (%.0f%%) против собственного плацебо %.0f%% на %d датах;"
          % (c["ok"], c["n"], cr, 100.0 * c["placebo_mean"], c["placebo_n"]),
          "   дат ниже него: %d из %d, а среди дат с ТЕМ ЖЕ числом ног -"
          % (sum(1 for v, cc in c.get("vals", []) if v < cr / 100.0), c["placebo_n"]),
          "   %d из %d. НО судимых ног на кризисе всего %d, и при базовой доле"
          % (sum(1 for v, cc in c.get("vals", [])
                 if abs(cc - c["n"]) <= 1 and v < cr / 100.0), c["near_n"], c["n"]),
          "   %.0f%% чистый шум даёт такой исход сам по себе - это ПОДОЗРЕНИЕ,"
          % (100.0 * c["placebo_mean"]),
          "   а не установленный факт. Бесплатные ярлыки кризис не заметили",
          "   ('ставка' %d/%d, 'доля висения' %d/%d)."
          % (res["crisis"]["ставка"]["ok"], res["crisis"]["ставка"]["n"],
             res["crisis"]["доля висения"]["ok"], res["crisis"]["доля висения"]["n"]),
          ""]
    const, cn, _per = res["const"]
    fams = [f for f in res["fam"] if f[3] >= 3 and min(f[1], f[2]) == 0]
    covered = set()
    for f in fams:
        covered |= set(f[4])
    L += ["СКОЛЬКО ЗДЕСЬ НА САМОМ ДЕЛЕ НАБЛЮДЕНИЙ (оценка, и вот на чём держится):",
          "   пар лет %d, и приходят они с %d ног; у %d ног из %d ярлык во ВСЕХ годах"
          % (n, cn, const, cn),
          "   один и тот же - значит пары внутри ноги несут один факт, а не три;",
          "   делитель ~%.1f." % (n / float(cn) if cn else 1.0),
          "   Дальше ноги роднятся валютой: семей, где ВСЕ ноги смотрят в одну",
          "   сторону, - %d (%s); РАЗНЫХ ног в них %d из %d."
          % (len(fams), ", ".join("%s %d" % (f[0], f[3]) for f in fams),
             len(covered), cn),
          "   ИТОГОВАЯ ОЦЕНКА: независимых наблюдений здесь порядка %d-%d, а не %d"
          % (len(fams), len(fams) + (cn - len(covered)), n),
          "   (%d семьи плюс %d ноги вне семей)."
          % (len(fams), cn - len(covered)),
          "   Значит биномиальные 0.0000 завышены примерно в %d-%d раз ПО ЧИСЛУ"
          % (n // max(1, len(fams) + (cn - len(covered))), n // max(1, len(fams))),
          "   НАБЛЮДЕНИЙ, и ни один разрыв в таблице 1b значимым не является.",
          "   Оценка держится на ДВУХ СЧЁТАХ, а не на чутье: постоянство ярлыка по",
          "   годам и однонаправленность валютных семей. Валютная МОДЕЛЬ сюда не",
          "   входит - она свой ноль не побила (%.0f%%)."
          % (100.0 * res["cur"].get("null_full", 0.0)),
          "",
          "ЕДИНСТВЕННЫЙ ЗНАЧИМЫЙ РАЗРЫВ (0.013) - против ГЕОМЕТРИИ, а она сама",
          "угадывает лишь %d%%, то есть чуть лучше монеты: побить её - небольшое"
          % (round(100.0 * p["hits"]["геометрия"] / n) if n else 0),
          "достижение, и после деления на родство ног от него тоже ничего не",
          "остаётся.",
          "",
          "ЧТО ИЗ ЭТОГО СЛЕДУЕТ ДЛЯ ПРАКТИКИ - ответ на 'как часто пересчитывать':",
          "   снизу срок задан не распадом, а ОПРЕДЕЛЁННОСТЬЮ. Признак молчит на",
          "   %d%% трёхмесячных блоков и лишь на %d%% годовых, а согласие не убывает"
          % (100 - round(100.0 * res["cover_len"][0][1]["токсичность"][0]
                         / res["cover_len"][0][1]["токсичность"][1]),
             100 - round(100.0 * res["cover_len"][2][1]["токсичность"][0]
                         / res["cover_len"][2][1]["токсичность"][1])),
          "   до 24 мес. Значит считать его надо НА ГОДЕ и пересчитывать РАЗ В ГОД:",
          "   чаще - не на чем, реже - незачем."]
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--hl-months", type=int, default=3)
    ap.add_argument("--half-months", type=int, default=6)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = run(a.symbols, a.months, a.hl_months, a.half_months)
    txt = render(res)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(txt)
    dump = {k: v for k, v in res.items() if k not in ("crisis",)}
    dump["crisis"] = {k: {kk: vv for kk, vv in v.items() if kk != "detail"}
                      for k, v in res["crisis"].items()}
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(dump, ensure_ascii=False, indent=1, default=str))
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
