# -*- coding: utf-8 -*-
"""T-373: НЕ ПРОКСИ ЛИ ПРИЗНАК ТОКСИЧНОСТИ ЧЕГО-ТО ПРОСТОГО И БЕСПЛАТНОГО.

ЗАЧЕМ. 20.09 признак токсичности T-361 (отношение ставки стороны по КОРОТКИМ
корзинам к её БЕЗУСЛОВНОЙ ставке) прошёл предпроверку переносимости: ярлык
больной стороны, поставленный по первой половине окна, удержался во второй на
13 ногах из 14. Это первый денежный признак проекта, прошедший предпроверку.
Первый вопрос к хорошей новости - не лежало ли то же самое под рукой бесплатно.
Потому что бесплатная альтернатива уже измерена: устойчивость ярлыка "слабая
сторона остаётся слабой" равна 75.5% на 999 карточках (T-364), и любой новый
признак обязан её БИТЬ, иначе он не даёт ничего.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ, И ЭТО РОВНО ТО ЖЕ РЕШЕНИЕ. Одно бинарное решение внутри
ноги: какая из ДВУХ сторон больная. Один и тот же разрез окна пополам, один и
тот же порог по числу корзин. Меняется ТОЛЬКО признак, по которому ставится
ярлык. Соперники бесплатны - все до одного лежат в той же карточке:

    касса стороны за половину, доход с учётом незакрытых корзин, число корзин
    жизнью свыше 720 ч, самая долгая корзина, доля времени с открытой корзиной,
    медианная жизнь корзины.

Плюс две ПОЛОВИНЫ самого признака по отдельности (числитель - ставка по
коротким корзинам, знаменатель - безусловная ставка): если знаменатель один
даёт тот же ярлык, отношение не нужно.

Плюс две ЗАМЕНЫ для дыры, из-за которой 4 ноги из 18 не судятся вовсе (у
стороны в половине окна безусловная ставка не положительна, и отношение к ней
мерой пересиживания не является):
    РАЗНОСТЬ ставок вместо отношения - те же два числа без деления;
    ДОЛЯ ЗАНЯТЫХ ЧАСОВ в корзинах длиннее порога - вообще без денег.
Обе объявлены ДО счёта и ни одна не подобрана под исход: разность есть тот же
числитель и знаменатель, доля часов есть знаменатель самой конструкции.

НАПРАВЛЕНИЕ ЯРЛЫКА У КАЖДОГО ПРИЗНАКА ЗАФИКСИРОВАНО ЗАРАНЕЕ и напечатано в
таблице: меньше денег - больная; дольше висит - больная. Подгонять знак под
ответ нельзя, поэтому знак виден в отчёте.

    python -X utf8 scripts/t373_proxy.py
    python -X utf8 scripts/t373_proxy.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SHORT_H = 48.0                 # тот же порог "короткой" корзины, что в T-361/T-365
LONG_H = 720.0                 # тот же порог "висяка", что в T-364
MIN_BASKETS = 8                # тот же порог, что в T-365: меньше - сторона не судится
BAND = (24.0, 48.0, 96.0, 168.0)
CONTROL_T364 = 0.755           # T-364, 999 карточек: слабая сторона остаётся слабой

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T373_proxy.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T373_proxy.json")

#: сторона, на которой рычаг T-365 ПРИБАВИЛ доход (из docs/reports/T365_band_*.txt)
PAID = {"GBPCHF": "sell", "EURGBP": "buy", "EURCHF": "sell"}

#: ПОДСУНУТЫЕ ПОЛОМКИ для самопроверки: каждая ломает ровно одно место, которое
#: прибор обязан заметить. Включаются только из self_test, не из окружения.
BREAK = {"all_same_key": False,   # все признаки читают одну колонку
         "no_tie_guard": False,   # равные значения молча дают ярлык "buy"
         "occ_no_span": False}    # занятость считается без длины половины

# ключ, подпись, направление ("max"/"min" = больная сторона), род
FEATURES = (
    ("tox", "признак T-361: ставка коротких / безусловная", "max", "признак"),
    ("cash", "(а) реализованная касса стороны за половину", "min", "соперник"),
    ("cash_all", "(б) доход стороны с незакрытыми корзинами", "min", "соперник"),
    ("n_long", "(в) число корзин жизнью свыше 720 ч", "max", "соперник"),
    ("maxh", "(г) самая долгая корзина, ч", "max", "соперник"),
    ("occ", "(д) доля времени с открытой корзиной", "max", "соперник"),
    ("medh", "(е) медианная жизнь корзины, ч", "max", "соперник"),
    ("rate", "ЗНАМЕНАТЕЛЬ: безусловная ставка стороны", "min", "половина"),
    ("rate_s", "ЧИСЛИТЕЛЬ: ставка по коротким корзинам", "max", "половина"),
    ("gap", "ЗАМЕНА: ставка коротких МИНУС безусловная", "max", "замена"),
    ("long_share", "ЗАМЕНА: доля занятых часов в долгих корзинах", "max", "замена"),
)
KEYS = tuple(f[0] for f in FEATURES)
DIRECTION = {f[0]: f[2] for f in FEATURES}
LABEL = {f[0]: f[1] for f in FEATURES}
KIND = {f[0]: f[3] for f in FEATURES}


# ------------------------------------------------------------------ данные --

def rows_of(cycles: list, want: int) -> tuple:
    """(закрытые, незакрытые) корзины стороны: (t0, t1, часы, деньги, колен).

    Закрытые берутся ровно как в T-361 (side_rows), незакрытые нужны ОДНОМУ
    сопернику - доходу стороны с учётом висящего на конце окна.
    """
    import numpy as np
    closed, live = [], []
    for c in cycles:
        if int(c.get("direction") or 0) != want:
            continue
        try:
            t0 = int(np.datetime64(str(c["open_time"])).astype("datetime64[s]").astype("int64"))
        except Exception:                                          # noqa: BLE001
            continue
        p = float(c.get("profit") or 0.0)
        h = float(c.get("lifetime_hours") or 0.0)
        if c.get("closed") and c.get("close_time"):
            try:
                t1 = int(np.datetime64(str(c["close_time"])).astype(
                    "datetime64[s]").astype("int64"))
            except Exception:                                      # noqa: BLE001
                continue
            closed.append((t0, t1, h or max(0.0, (t1 - t0) / 3600.0), p,
                           int(c.get("levels") or 0)))
        else:
            live.append((t0, None, h, p, int(c.get("levels") or 0)))
    closed.sort()
    return closed, live


def feats(rows: list, live: list, span_h: float,
          short_h: float = SHORT_H, long_h: float = LONG_H) -> dict:
    """Все признаки одной стороны в одной половине окна. None = не определён."""
    d = {k: None for k in KEYS}
    d["n"] = len(rows)
    if not rows:
        return d
    busy = sum(r[2] for r in rows)
    P = sum(r[3] for r in rows)
    d["busy"] = busy
    d["cash"] = P
    d["cash_all"] = P + sum(r[3] for r in live)
    d["n_long"] = float(sum(1 for r in rows if r[2] > long_h))
    d["maxh"] = max(r[2] for r in rows)
    lifes = sorted(r[2] for r in rows)
    d["medh"] = lifes[len(lifes) // 2]
    if BREAK["occ_no_span"]:
        d["occ"] = busy
    elif span_h > 0:
        d["occ"] = busy / span_h
    if busy <= 0.0:
        return d
    rate = P / busy
    d["rate"] = rate
    d["long_share"] = sum(r[2] for r in rows if r[2] > short_h) / busy
    short = [r for r in rows if r[2] <= short_h]
    hs = sum(r[2] for r in short)
    if hs > 0.0:
        rate_s = sum(r[3] for r in short) / hs
        d["rate_s"] = rate_s
        d["gap"] = rate_s - rate
        if rate > 0.0:
            # ровно условие T-365: отношение имеет смысл только при
            # ПОЛОЖИТЕЛЬНОЙ безусловной ставке
            d["tox"] = rate_s / rate
    if BREAK["all_same_key"]:
        for k in KEYS:
            d[k] = d["cash"]
    return d


_RAW = {}


def raw_legs(symbols=None) -> list:
    """Корзины и границы половин по каждой ноге. КАРТОЧКА ЧИТАЕТСЯ ОДИН РАЗ:
    полоса порогов пересчитывает признаки, а не перечитывает диск."""
    import t361_toxic_exposure as TX
    from champions import champion_card, all_effective
    from python_bridge.catalog import cardfile
    syms = list(symbols) if symbols else sorted(
        {(e.get("symbol") or "").upper() for e in all_effective() if e.get("symbol")})
    key = tuple(syms)
    if key in _RAW:
        return _RAW[key]
    out = []
    for sym in syms:
        try:
            card = cardfile.read_json(champion_card(sym))
        except Exception as e:                                     # noqa: BLE001
            out.append({"symbol": sym, "skip": "карточка не прочлась: %s" % e})
            continue
        cyc = TX.cycles_of(card)
        if not cyc:
            out.append({"symbol": sym, "skip": "циклов нет"})
            continue
        rows = {}
        for side, want in (("buy", 1), ("sell", -1)):
            rows[side] = rows_of(cyc, want)
        opens = [r[0] for s in rows for r in rows[s][0]]
        closes = [r[1] for s in rows for r in rows[s][0]]
        if not opens or not closes:
            out.append({"symbol": sym, "skip": "нет моментов открытия/закрытия"})
            continue
        t_lo, t_hi = min(opens), max(closes)
        mid = t_lo + (t_hi - t_lo) / 2
        rec = {"symbol": sym, "mid": int(mid), "span_a": (mid - t_lo) / 3600.0,
               "span_b": (t_hi - mid) / 3600.0, "rows": {}}
        for side in ("buy", "sell"):
            closed, live = rows[side]
            # РАЗРЕЗ ПО ЗАКРЫТИЮ - как в T-365; незакрытая корзина принадлежит
            # второй половине, потому что на конце окна она и висит
            rec["rows"][side] = ([r for r in closed if r[1] <= mid],
                                 [r for r in closed if r[1] > mid], live)
        out.append(rec)
    _RAW[key] = out
    return out


def legs_data(symbols=None, short_h: float = SHORT_H) -> list:
    """По каждой ноге: все признаки обеих сторон в обеих половинах окна."""
    out = []
    for rec in raw_legs(symbols):
        if rec.get("skip"):
            out.append({"symbol": rec["symbol"], "skip": rec["skip"]})
            continue
        leg = {"symbol": rec["symbol"], "mid": rec["mid"], "sides": {}}
        for side in ("buy", "sell"):
            a, b, live = rec["rows"][side]
            leg["sides"][side] = {"a": feats(a, [], rec["span_a"], short_h),
                                  "b": feats(b, live, rec["span_b"], short_h)}
        out.append(leg)
    return out


# -------------------------------------------------------------------- суд --

def label(leg: dict, key: str, half: str):
    """Ярлык больной стороны по признаку key в половине half. None = не судится."""
    b = leg["sides"]["buy"][half].get(key)
    s = leg["sides"]["sell"][half].get(key)
    if b is None or s is None:
        return None
    if b == s and not BREAK["no_tie_guard"]:
        return None                    # НИЧЬЯ НЕ ЕСТЬ ОТВЕТ
    if DIRECTION[key] == "max":
        return "buy" if b > s else "sell"
    return "buy" if b < s else "sell"


def thick(leg: dict) -> bool:
    """Тот же порог по числу корзин, что в T-365, иначе счёт несравним."""
    return all(leg["sides"][s][h]["n"] >= MIN_BASKETS
               for s in ("buy", "sell") for h in ("a", "b"))


def coin_tail(ok: int, n: int) -> float:
    if n <= 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(ok, n + 1)) / float(2 ** n)


def judge_key(legs: list, key: str) -> dict:
    """Удержался ли ярлык этого признака при переходе половины."""
    import rank_signal as RS
    hits, miss, legs_ok = [], [], []
    va, vb = [], []
    for L in legs:
        if L.get("skip") or not thick(L):
            continue
        la, lb = label(L, key, "a"), label(L, key, "b")
        if la is None or lb is None:
            continue
        legs_ok.append(L["symbol"])
        (hits if la == lb else miss).append(L["symbol"])
        for side in ("buy", "sell"):
            x, y = L["sides"][side]["a"].get(key), L["sides"][side]["b"].get(key)
            if x is not None and y is not None:
                va.append(float(x))
                vb.append(float(y))
    n = len(legs_ok)
    ok = len(hits)
    sig = RS.signal(va, vb, name=key)
    sig_back = RS.signal(vb, va, name=key + " назад")
    return {"key": key, "n": n, "ok": ok, "hits": hits, "miss": miss,
            "legs": legs_ok, "tail": coin_tail(ok, n),
            "rho": sig.get("rho"), "ratio": sig.get("ratio"),
            "rho_back": sig_back.get("rho"), "ratio_back": sig_back.get("ratio"),
            "rank_ok": bool(sig.get("allowed") and sig_back.get("allowed"))}


def paired(legs: list, key: str, base: str = "tox") -> dict:
    """ПАРНЫЙ СЧЁТ: нога за ногой, кто удержал ярлык - соперник или признак.

    Судятся только ноги, где ОБА признака определены; ноги, где определён
    только соперник, считаются отдельно (это и есть закрытие дыры).
    """
    win = lose = tie = 0
    same_a = same_b = both = 0
    extra_ok = extra_n = 0
    for L in legs:
        if L.get("skip") or not thick(L):
            continue
        ka, kb = label(L, key, "a"), label(L, key, "b")
        ba, bb = label(L, base, "a"), label(L, base, "b")
        if ka is None or kb is None:
            continue
        if ba is None or bb is None:
            extra_n += 1
            extra_ok += 1 if ka == kb else 0
            continue
        both += 1
        same_a += 1 if ka == ba else 0
        same_b += 1 if kb == bb else 0
        h_k, h_b = (ka == kb), (ba == bb)
        if h_k and not h_b:
            win += 1
        elif h_b and not h_k:
            lose += 1
        else:
            tie += 1
    return {"key": key, "win": win, "lose": lose, "tie": tie, "both": both,
            "same_a": same_a, "same_b": same_b,
            "extra_n": extra_n, "extra_ok": extra_ok}


def baskets(legs: list) -> int:
    n = 0
    for L in legs:
        if L.get("skip"):
            continue
        for s in ("buy", "sell"):
            for h in ("a", "b"):
                n += L["sides"][s][h]["n"]
    return n


# ------------------------------------------------------------------ печать --

def render(legs: list, res: dict, band: dict, whole: list) -> str:
    """table:ok - это НЕ таблица результатов прогона: ни одного задания ферме и
    ни одного запуска движка здесь нет, считаются уже готовые карточки. Колонка
    оборота всё равно есть - число корзин, попавших в счёт, - потому что именно
    оно говорит, на чём стоит вердикт."""
    nb = baskets(legs)
    ok_legs = [L["symbol"] for L in legs if not L.get("skip") and thick(L)]
    L = ["T-373: НЕ ПРОКСИ ЛИ ПРИЗНАК ТОКСИЧНОСТИ ЧЕГО-ТО ПРОСТОГО И БЕСПЛАТНОГО",
         "",
         "Одно и то же бинарное решение внутри ноги (какая из двух сторон больная),",
         "один и тот же разрез окна пополам, один и тот же порог по числу корзин.",
         "Меняется ТОЛЬКО признак. Ног в корпусе %d, прошли порог по корзинам %d,"
         % (len(legs), len(ok_legs)),
         "корзин в счёте %d. Заданий ферме - ноль, запусков движка - ноль." % nb,
         "",
         "КОНТРОЛЬ, КОТОРЫЙ ОБЯЗАН БЫТЬ ПОБИТ: устойчивость ярлыка слабой стороны",
         "75.5% на 999 карточках (T-364) и 50% у монеты. Ниже она же пересчитана",
         "на ЭТИХ ногах - строка (а).",
         "",
         "1. ТОТ ЖЕ ЯРЛЫК, РАЗНЫЕ ПРИЗНАКИ",
         "",
         "   %-46s %-7s %4s %5s %7s %8s %8s"
         % ("признак", "больная", "ног", "держ", "монета", "rho впер", "rho наз"),
         "   " + "-" * 92]
    for key, name, direction, kind in FEATURES:
        r = res[key]
        L.append("   %-46s %-7s %4d %5s %7.4f %8s %8s"
                 % (name[:46], "БОЛЬШЕ" if direction == "max" else "МЕНЬШЕ",
                    r["n"], "%d" % r["ok"], r["tail"],
                    ("%+.2f" % r["rho"]) if r["rho"] is not None else "-",
                    ("%+.2f" % r["rho_back"]) if r["rho_back"] is not None else "-"))
    L += ["   " + "-" * 92,
          "   'больная' - у какой из двух сторон значение больше или меньше;",
          "   направление зафиксировано ДО счёта и под ответ не подбиралось;",
          "   'держ' - на скольких ногах ярлык удержался при переходе половины;",
          "   'монета' - вероятность такого или лучшего исхода при бросании монеты;",
          "   rho - ранговая мера по 2 x ног сторонам, это ДРУГОЙ вопрос (порядок",
          "   сторон МЕЖДУ ногами), она здесь для полноты и не решает.",
          "",
          "2. ПАРНЫЙ СЧЁТ ПРОТИВ ПРИЗНАКА, НОГА ЗА НОГОЙ",
          "",
          "   %-46s %6s %6s %6s %8s %7s" % ("соперник", "бьёт", "уступ", "ровно",
                                            "тот же", "вернул"),
          "   " + "-" * 92]
    for key, name, direction, kind in FEATURES:
        if key == "tox":
            continue
        p = res["pair"][key]
        L.append("   %-46s %6d %6d %6d %8s %7s"
                 % (name[:46], p["win"], p["lose"], p["tie"],
                    "%d/%d" % (p["same_a"], p["both"]),
                    "%d/%d" % (p["extra_ok"], p["extra_n"])))
    L += ["   " + "-" * 92,
          "   'бьёт' - ног, где ярлык соперника удержался, а признака нет;",
          "   'уступ' - наоборот; 'ровно' - оба удержали или оба нет;",
          "   'тот же' - на скольких общих ногах соперник называет ТУ ЖЕ сторону",
          "   больной по первой половине (вот это и есть мера 'прокси');",
          "   'вернул' - ноги, где признак НЕ определён, а соперник определён:",
          "   удержался / всего. Это закрытие дыры.",
          ""]
    # --- полоса порога
    L += ["3. УСТОЙЧИВОСТЬ К ПОРОГУ 'КОРОТКОЙ' КОРЗИНЫ", "",
          "   %-8s %6s %6s %8s  %-28s" % ("порог, ч", "ног", "держ", "монета",
                                          "ярлыки против порога 48 ч"),
          "   " + "-" * 72]
    for h in BAND:
        r = band[h]["tox"]
        L.append("   %-8.0f %6d %6d %8.4f  %s"
                 % (h, r["n"], r["ok"], r["tail"], band[h]["same48"]))
    L += ["   " + "-" * 72,
          "   Последняя колонка: на скольких общих ногах ярлык по этому порогу",
          "   совпал с ярлыком по 48 ч (по первой половине окна).",
          "",
          "4. ЧЕМ ЗАКРЫВАЕТСЯ ДЫРА (ноги, которые признак судить не может)", ""]
    nd = [L2["symbol"] for L2 in legs if not L2.get("skip") and thick(L2)
          and (label(L2, "tox", "a") is None or label(L2, "tox", "b") is None)]
    L.append("   Признак не определён на ногах: %s" % (", ".join(nd) or "нет"))
    # ЗАМЕНЫ СРАВНИВАЮТСЯ НЕ ДРУГ С ДРУГОМ, А С БЕСПЛАТНЫМИ: дыру закрывает и
    # простая касса, и знаменатель, и они определены на всех 18 ногах
    for key in ("gap", "long_share", "cash", "rate"):
        p, r = res["pair"][key], res[key]
        L.append("   %-46s вернул %d/%d, всего ног %d, держ %d, монета %.4f"
                 % (LABEL[key][:46], p["extra_ok"], p["extra_n"], r["n"],
                    r["ok"], r["tail"]))
    # --- по ногам, с оборотом
    L += ["",
          "5. ПО НОГАМ: КТО КАКУЮ СТОРОНУ НАЗЫВАЕТ БОЛЬНОЙ (первая половина ->",
          "   вторая; 'корзин' - оборот, на котором стоит строка)", "",
          "   %-8s %7s  %-14s %-14s %-14s %-14s"
          % ("нога", "корзин", "признак", "касса", "медиана жизни", "ЗАМЕНА разность"),
          "   " + "-" * 84]
    for leg in legs:
        if leg.get("skip"):
            L.append("   %-8s %7s  %s" % (leg["symbol"], "-", leg["skip"]))
            continue
        nb_leg = sum(leg["sides"][s][h]["n"] for s in ("buy", "sell")
                     for h in ("a", "b"))
        if not thick(leg):
            L.append("   %-8s %7d  корзин мало - нога не судится"
                     % (leg["symbol"], nb_leg))
            continue
        cells = []
        for key in ("tox", "cash", "medh", "gap"):
            la, lb = label(leg, key, "a"), label(leg, key, "b")
            cells.append("-" if (la is None or lb is None)
                         else "%s->%s %s" % (la[0].upper(), lb[0].upper(),
                                             "+" if la == lb else "ПЕРЕВ"))
        L.append("   %-8s %7d  %-14s %-14s %-14s %-14s"
                 % (leg["symbol"], nb_leg, cells[0], cells[1], cells[2], cells[3]))
    L += ["   " + "-" * 84,
          "   B = buy, S = sell; '+' - ярлык удержался, 'ПЕРЕВ' - перевернулся.",
          "",
          "6. ОКНО ЦЕЛИКОМ - ТО САМОЕ, ЧЕМ РЕШАЛИ T-361 И T-365", "",
          "   %-8s %10s %10s %8s %8s  %-9s %-9s %-6s %s"
          % ("нога", "касса buy", "касса sell", "tox buy", "tox sell",
             "по призн.", "по кассе", "тот же", "платил"),
          "   " + "-" * 92]
    same_w = tot_w = 0
    for row in whole:
        agree = "-"
        if row["sick"] and row["sick_cash"]:
            tot_w += 1
            same_w += 1 if row["sick"] == row["sick_cash"] else 0
            agree = "да" if row["sick"] == row["sick_cash"] else "НЕТ"
        L.append("   %-8s %10.0f %10.0f %8s %8s  %-9s %-9s %-6s %s"
                 % (row["symbol"], row["cash_buy"], row["cash_sell"],
                    ("%.1f" % row["tox_buy"]) if row["tox_buy"] is not None else "-",
                    ("%.1f" % row["tox_sell"]) if row["tox_sell"] is not None else "-",
                    row["sick"] or "-", row["sick_cash"] or "-", agree,
                    row["paid"]))
    paid_rows = [r for r in whole if r["paid"] in ("buy", "sell")]
    L += ["   " + "-" * 92,
          "   ЯРЛЫК ПРИЗНАКА И ЯРЛЫК БЕСПЛАТНОЙ КАССЫ СОВПАЛИ НА %d НОГАХ ИЗ %d."
          % (same_w, tot_w),
          "",
          "   КТО УКАЗАЛ НА СТОРОНУ, ГДЕ РЫЧАГ ЗАПЛАТИЛ (%d ноги, окно целиком):"
          % len(paid_rows)]
    for key, name, direction, kind in FEATURES:
        hit = sum(1 for r in paid_rows if r["label"].get(key) == r["paid"])
        kn = sum(1 for r in paid_rows if r["label"].get(key) is not None)
        L.append("      %-46s %d из %d" % (name[:46], hit, kn))
    L += ["",
          "   'платил' - сторона, на которой рычаг сжатия цели ПРИБАВИЛ доход",
          "   (docs/reports/T365_band_*.txt); прочерк - кампании на этой ноге не было.",
          ""]
    # --- матрица совпадения ярлыков
    mk = ("tox", "cash", "rate", "rate_s", "medh", "long_share", "occ")
    L += ["7. МАТРИЦА СОВПАДЕНИЯ ЯРЛЫКОВ (первая половина окна): два признака,",
          "   называющие одну сторону на всех ногах, суть ОДИН признак", "",
          "   %-12s %s" % ("", " ".join("%-10s" % k for k in mk)),
          "   " + "-" * 86]
    for i in mk:
        cells = []
        for j in mk:
            s, t = res["agree"]["%s|%s" % (i, j)]
            cells.append("%-10s" % ("%d/%d" % (s, t)))
        L.append("   %-12s %s" % (i, " ".join(cells)))
    L += ["   " + "-" * 86,
          "   tox - признак; cash - касса стороны; rate - ЗНАМЕНАТЕЛЬ (безусловная",
          "   ставка); rate_s - ЧИСЛИТЕЛЬ; medh - медианная жизнь; long_share -",
          "   доля занятых часов в долгих корзинах; occ - занятость стороны.",
          "",
          "8. ЗАПАС ЯРЛЫКА: НА ЧЁМ СТОИТ РЕШЕНИЕ (первая половина окна)", "",
          "   %-8s %12s %8s   %12s %8s" % ("нога", "запас призн.", "держ",
                                           "запас кассы", "держ"),
          "   " + "-" * 60]
    rowsm = []
    for leg in legs:
        if leg.get("skip") or not thick(leg):
            continue
        mt, mc = margin(leg, "tox", "a"), margin(leg, "cash", "a")
        # НЕОПРЕДЕЛЁННЫЙ ЯРЛЫК ВО ВТОРОЙ ПОЛОВИНЕ - ЭТО НЕ ПЕРЕВОРОТ: первая
        # редакция печатала EURGBP как перевернувшийся, хотя признак там просто
        # не определён, и это завышало счёт против признака
        def _held(key):
            la, lb = label(leg, key, "a"), label(leg, key, "b")
            return None if (la is None or lb is None) else (la == lb)
        ht, hc = _held("tox"), _held("cash")
        rowsm.append((leg["symbol"], mt, ht, mc, hc))
    for sym, mt, ht, mc, hc in sorted(rowsm, key=lambda r: (r[1] is None, r[1] or 0)):
        L.append("   %-8s %12s %8s   %12s %8s"
                 % (sym, ("%.3f" % mt) if mt is not None else "-",
                    "-" if ht is None else ("+" if ht else "ПЕРЕВ"),
                    ("%.3f" % mc) if mc is not None else "-",
                    "-" if hc is None else ("+" if hc else "ПЕРЕВ")))
    L += ["   " + "-" * 60,
          "   ЗАПАС = |buy - sell| / наибольшее по модулю. Ноль есть ничья,",
          "   единица и больше - стороны разного знака. Прочерк - признак в этой",
          "   половине не определён, и это НЕ переворот. Ярлык при",
          "   запасе в сотые доли есть бросок монеты, каким бы надёжным ни был",
          "   признак в среднем по ногам.",
          ""]
    return chr(10).join(L) + chr(10)


def verdict_lines(res: dict, band: dict, whole: list) -> list:
    """Вывод СЧЁТОМ, а не фразой: кто из бесплатных соперников не хуже признака."""
    t = res["tox"]
    L = ["9. ВЕРДИКТ", ""]
    rivals = [k for k in KEYS if KIND[k] == "соперник" and res[k]["n"] >= 3]
    # СОПЕРНИК СЧИТАЕТСЯ ПОВТОРЯЮЩИМ ПРИЗНАК, только если он и не проиграл
    # парно, и не хуже по доле удержаний. Одного из двух мало: соперник может
    # держать ярлык чаще, называя при этом ДРУГУЮ сторону.
    beat = [k for k in rivals
            if res["pair"][k]["win"] >= res["pair"][k]["lose"]
            and res[k]["ok"] * t["n"] >= t["ok"] * res[k]["n"]]
    L.append("   Признак: %d из %d, монета %.4f." % (t["ok"], t["n"], t["tail"]))
    if beat:
        for k in beat:
            p = res["pair"][k]
            L.append("   НЕ ХУЖЕ И БЕСПЛАТЕН: %s - %d из %d, парно %d:%d, тот же "
                     "ярлык на %d из %d." % (LABEL[k], res[k]["ok"], res[k]["n"],
                                             p["win"], p["lose"], p["same_a"],
                                             p["both"]))
    else:
        best = max(rivals, key=lambda k: (res[k]["ok"] / res[k]["n"])) if rivals else None
        if best:
            p = res["pair"][best]
            L.append("   НИ ОДИН бесплатный соперник не повторяет признак. Лучший "
                     "из них: %s - %d из %d, парно %d:%d, тот же ярлык на %d из %d."
                     % (LABEL[best], res[best]["ok"], res[best]["n"], p["win"],
                        p["lose"], p["same_a"], p["both"]))
    dn, nu = res["rate"], res["rate_s"]
    L.append("   Половины признака: знаменатель %d из %d, числитель %d из %d."
             % (dn["ok"], dn["n"], nu["ok"], nu["n"]))
    same = res["pair"]["rate"]["same_a"], res["pair"]["rate"]["both"]
    L.append("   Знаменатель называет ту же сторону, что признак, на %d из %d "
             "общих ног," % same)
    L.append("   а ту же, что бесплатная касса, - на %d из %d: знаменатель И ЕСТЬ"
             % res["agree"]["rate|cash"])
    pr = res["pair"]["rate"]
    L.append("   бесплатный денежный ярлык. Парно против признака %d:%d при %d "
             "ничьих," % (pr["win"], pr["lose"], pr["tie"]))
    L.append("   плюс %d ноги, которые признак судить не может." % pr["extra_n"])
    paid_rows = [r for r in whole if r["paid"] in ("buy", "sell")]
    hits = ", ".join("%s %d из %d" % (
        k, sum(1 for r in paid_rows if r["label"].get(k) == r["paid"]),
        sum(1 for r in paid_rows if r["label"].get(k) is not None))
        for k in ("tox", "cash", "rate", "rate_s"))
    L.append("   Там, где рычаг ЗАПЛАТИЛ: %s." % hits)
    spread = [band[h]["tox"]["ok"] for h in BAND]
    L.append("   Полоса порога: держ %s на порогах %s ч."
             % ("/".join(str(x) for x in spread),
                "/".join("%.0f" % h for h in BAND)))
    L += ["",
          "   ОГОВОРКИ, И У КАЖДОЙ НАЗВАН РОД:",
          "   ГРАНИЦА КОРПУСА: независимых наблюдений здесь столько, сколько НОГ",
          "   (18), а не сторон; половины взяты из ОДНОГО окна, независимых лет",
          "   нет; ноги делят один рынок, поэтому вероятность монеты завышена в",
          "   пользу любого признака из таблицы, и насколько - этим корпусом не",
          "   установить.",
          "   ГРАНИЦА КОРПУСА: контроль 75.5% из T-364 посчитан на 999 карточках",
          "   ДРУГОЙ популяции (короткие прогоны вперемешку с длинными). На ЭТИХ",
          "   18 ногах тот же бесплатный ярлык держится %d из %d - вот с чем и"
          % (res["cash"]["ok"], res["cash"]["n"]),
          "   надо сравнивать признак, а не с 75.5%.",
          "   ГРАНИЦА КОРПУСА: корзина целиком отнесена к половине, где ЗАКРЫЛАСЬ;",
          "   почасовой разбивки колен в карточке нет.",
          "   ДОЛГ (владелец T-373): где признак и касса называют РАЗНЫЕ стороны",
          "   (%s по всему окну), кампании не было ни одной, и" % ", ".join(
              r["symbol"] for r in whole
              if r["sick"] and r["sick_cash"] and r["sick"] != r["sick_cash"]),
          "   какой из двух ярлыков верен, этим корпусом не решить. Различающий",
          "   опыт - руки сжатия цели на ОБЕИХ сторонах именно этих ног.",
          "   ГРАНИЦА КОРПУСА: сама кампания T-365 дала руки лишь на 5 ногах, и",
          "   прибавку - на 3; сравнение ярлыков по исходу рычага стоит на трёх",
          "   наблюдениях, это не счёт, а указание."]
    return L


# ------------------------------------------------------------ самопроверка --

def _leg(sym, vals):
    """Синтетическая нога: vals = {side: {half: {ключ: значение}}}."""
    rec = {"symbol": sym, "mid": 0, "sides": {}}
    for side in ("buy", "sell"):
        rec["sides"][side] = {}
        for half in ("a", "b"):
            d = {k: None for k in KEYS}
            d["n"] = 10
            d.update(vals[side][half])
            rec["sides"][side][half] = d
    return rec


def self_test() -> int:
    bad = []

    def chk(cond, msg):
        if not cond:
            bad.append(msg)

    # 1. НАПРАВЛЕНИЕ ЯРЛЫКА. У денежных признаков больная сторона - БЕДНАЯ,
    #    у временных - ДОЛГАЯ. Перепутанный знак и есть самая дешёвая ошибка.
    leg = _leg("X", {"buy": {"a": {"cash": -100.0, "maxh": 10.0, "tox": 2.0},
                             "b": {"cash": -80.0, "maxh": 12.0, "tox": 2.0}},
                     "sell": {"a": {"cash": 500.0, "maxh": 900.0, "tox": 9.0},
                              "b": {"cash": 400.0, "maxh": 800.0, "tox": 9.0}}})
    chk(label(leg, "cash", "a") == "buy", "касса: больной названа богатая сторона")
    chk(label(leg, "maxh", "a") == "sell", "долгая корзина: ярлык перевёрнут")
    chk(label(leg, "tox", "a") == "sell", "признак: ярлык перевёрнут")

    # 2. НИЧЬЯ НЕ ЕСТЬ ОТВЕТ, и подсунутая поломка это ловит
    tieleg = _leg("T", {"buy": {"a": {"cash": 1.0}, "b": {"cash": 1.0}},
                        "sell": {"a": {"cash": 1.0}, "b": {"cash": 1.0}}})
    chk(label(tieleg, "cash", "a") is None, "ничья дала ярлык")
    BREAK["no_tie_guard"] = True
    caught = label(tieleg, "cash", "a") is not None
    BREAK["no_tie_guard"] = False
    chk(caught, "поломка сторожа ничьей осталась незамеченной")

    # 3. РАЗНЫЕ ПРИЗНАКИ ЧИТАЮТ РАЗНЫЕ КОЛОНКИ. Сцена, где касса и признак
    #    называют РАЗНЫЕ стороны: если судья склеен на одну колонку, ответы
    #    совпадут, и это надо поймать.
    split = _leg("S", {"buy": {"a": {"cash": 900.0, "tox": 40.0},
                               "b": {"cash": 900.0, "tox": 40.0}},
                       "sell": {"a": {"cash": 100.0, "tox": 2.0},
                                "b": {"cash": 100.0, "tox": 2.0}}})
    chk(label(split, "cash", "a") == "sell" and label(split, "tox", "a") == "buy",
        "признак и касса не разошлись на сцене, где обязаны разойтись")
    p = paired([split], "cash")
    chk(p["same_a"] == 0 and p["both"] == 1,
        "парный счёт не заметил, что соперник называет ДРУГУЮ сторону")

    # 4. ПАРНЫЙ СЧЁТ СЧИТАЕТ ИМЕННО ПАРУ: нога, где соперник удержал, а признак
    #    перевернулся, обязана дать 1:0, а не "оба хороши"
    flip = _leg("F", {"buy": {"a": {"cash": 100.0, "tox": 40.0},
                              "b": {"cash": 100.0, "tox": 2.0}},
                      "sell": {"a": {"cash": 900.0, "tox": 2.0},
                               "b": {"cash": 900.0, "tox": 40.0}}})
    p2 = paired([flip], "cash")
    chk(p2["win"] == 1 and p2["lose"] == 0,
        "парный счёт не отдал ногу сопернику: %d:%d" % (p2["win"], p2["lose"]))

    # 5. ДЫРА И ЕЁ ЗАКРЫТИЕ: там, где признак не определён, соперник обязан
    #    попасть в колонку "вернул", а не в основной счёт
    hole = _leg("H", {"buy": {"a": {"gap": 1.0}, "b": {"gap": 1.0}},
                      "sell": {"a": {"gap": -1.0}, "b": {"gap": -1.0}}})
    p3 = paired([hole], "gap")
    chk(p3["both"] == 0 and p3["extra_n"] == 1 and p3["extra_ok"] == 1,
        "нога без признака посчитана как общая: %r" % p3)

    # 6. ТОНКАЯ НОГА НЕ СУДИТСЯ НИ ОДНИМ ПРИЗНАКОМ
    thin = _leg("Z", {"buy": {"a": {"cash": 1.0}, "b": {"cash": 1.0}},
                      "sell": {"a": {"cash": 2.0}, "b": {"cash": 2.0}}})
    thin["sides"]["buy"]["a"]["n"] = 2
    chk(judge_key([thin], "cash")["n"] == 0, "нога с двумя корзинами попала в счёт")

    # 7. СЧЁТ ПРИЗНАКОВ ИЗ КОРЗИН. Ставки, разность, доля долгих часов и
    #    занятость считаются руками и сверяются.
    H = 3600
    rows = [(0, 10 * H, 10.0, 100.0, 1), (20 * H, 1020 * H, 1000.0, -100.0, 9)]
    f = feats(rows, [], span_h=2000.0, short_h=48.0, long_h=720.0)
    chk(abs(f["rate"] - 0.0) < 1e-12, "безусловная ставка: %r" % f["rate"])
    chk(abs(f["rate_s"] - 10.0) < 1e-12, "ставка коротких: %r" % f["rate_s"])
    chk(f["tox"] is None, "неположительная ставка дала отношение %r" % f["tox"])
    chk(abs(f["gap"] - 10.0) < 1e-12, "разность ставок: %r" % f["gap"])
    chk(abs(f["long_share"] - 1000.0 / 1010.0) < 1e-12,
        "доля долгих часов: %r" % f["long_share"])
    chk(f["n_long"] == 1.0 and abs(f["maxh"] - 1000.0) < 1e-9,
        "висяк не посчитан: %r / %r" % (f["n_long"], f["maxh"]))
    chk(abs(f["occ"] - 1010.0 / 2000.0) < 1e-12, "занятость: %r" % f["occ"])
    chk(abs(f["cash_all"] - 0.0) < 1e-12, "касса: %r" % f["cash_all"])
    f2 = feats(rows, [(0, None, 5.0, -500.0, 3)], span_h=2000.0)
    chk(abs(f2["cash_all"] + 500.0) < 1e-9 and abs(f2["cash"] - 0.0) < 1e-9,
        "незакрытая корзина не отделена от кассы: %r" % f2)

    # 8. ПОДСУНУТАЯ ПОЛОМКА В СЧЁТЕ ЗАНЯТОСТИ: без длины половины занятость
    #    перестаёт быть долей, и сравнение сторон в РАЗНЫХ половинах врёт
    BREAK["occ_no_span"] = True
    f3 = feats(rows, [], span_h=2000.0)
    BREAK["occ_no_span"] = False
    chk(f3["occ"] != f["occ"], "поломка счёта занятости не замечена")

    # 9. ПОДСУНУТАЯ ПОЛОМКА 'ВСЕ ПРИЗНАКИ ЧИТАЮТ ОДНУ КОЛОНКУ'
    BREAK["all_same_key"] = True
    f4 = feats(rows, [], span_h=2000.0)
    BREAK["all_same_key"] = False
    chk(f4["maxh"] == f4["cash"], "склейка колонок не сработала в сцене")
    chk(f["maxh"] != f["cash"], "колонки склеены и в исправном приборе")

    # 10. ВЕРОЯТНОСТЬ МОНЕТЫ сверена с числом, напечатанным T-365
    chk(abs(coin_tail(13, 14) - 0.0009) < 0.0001,
        "хвост монеты 13 из 14: %r" % coin_tail(13, 14))
    chk(abs(coin_tail(7, 14) - 0.6047) < 0.001, "хвост монеты 7 из 14 неверен")

    if bad:
        print("САМОПРОВЕРКА t373_proxy: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t373_proxy: OK (направление ярлыка, ничья не ответ, "
          "разные колонки, парный счёт, дыра, тонкая нога, счёт признаков, "
          "три подсунутые поломки пойманы, хвост монеты)")
    return 0


# ------------------------------------------------------------------- главное --

def whole_window(raw: list) -> list:
    """ЯРЛЫКИ ПО ВСЕМУ ОКНУ - ровно то, чем пользовались T-361 и T-365.

    Половины нужны, чтобы проверить переносимость; но решение про сторону
    кампания принимала по ВСЕМУ окну. Если и здесь бесплатная касса называет ту
    же сторону, то на самих решениях признак не дал ничего.
    """
    out = []
    for rec in raw:
        sym = rec.get("symbol")
        if rec.get("skip"):
            continue
        row = {"symbol": sym, "paid": PAID.get(sym, "-")}
        ff = {}
        for side in ("buy", "sell"):
            a, b, live = rec["rows"][side]
            f = feats(a + b, live, span_h=(rec["span_a"] + rec["span_b"]))
            ff[side] = f
            row["cash_" + side] = f["cash"] or 0.0
            row["tox_" + side] = f["tox"]
            row["rate_" + side] = f["rate"]
        # ЯРЛЫК КАЖДОГО ПРИЗНАКА ПО ВСЕМУ ОКНУ - чтобы спросить у ТРЁХ ног, где
        # рычаг заплатил, какие признаки вообще указали на ту сторону
        row["label"] = {}
        for key in KEYS:
            x, y = ff["buy"].get(key), ff["sell"].get(key)
            if x is None or y is None or x == y:
                row["label"][key] = None
            elif DIRECTION[key] == "max":
                row["label"][key] = "buy" if x > y else "sell"
            else:
                row["label"][key] = "buy" if x < y else "sell"
        tb, ts = row["tox_buy"], row["tox_sell"]
        row["sick"] = None if (tb is None or ts is None or tb == ts) else (
            "buy" if tb > ts else "sell")
        row["sick_cash"] = ("buy" if row["cash_buy"] < row["cash_sell"]
                            else "sell" if row["cash_buy"] > row["cash_sell"] else None)
        rb, rs = row["rate_buy"], row["rate_sell"]
        row["sick_rate"] = None if (rb is None or rs is None or rb == rs) else (
            "buy" if rb < rs else "sell")
        out.append(row)
    return out


def margin(leg: dict, key: str, half: str):
    """ЗАПАС ЯРЛЫКА: относительный разрыв между сторонами, 0 = ничья.

    Ярлык, поставленный при разрыве в один процент, есть бросок монеты, как бы
    надёжно ни выглядел признак в среднем. Мера одна на все признаки, чтобы
    их можно было класть рядом.
    """
    b = leg["sides"]["buy"][half].get(key)
    s = leg["sides"]["sell"][half].get(key)
    if b is None or s is None:
        return None
    top = max(abs(b), abs(s))
    return (abs(b - s) / top) if top > 0 else 0.0


def agree_matrix(legs: list, keys: tuple) -> dict:
    """Сколько ног два признака называют ОДНОЙ И ТОЙ ЖЕ больной стороной.

    Это прямая мера 'прокси': два признака с одинаковым ярлыком на всех ногах
    суть один признак, как бы по-разному они ни считались.
    """
    m = {}
    for i in keys:
        for j in keys:
            same = tot = 0
            for L in legs:
                if L.get("skip") or not thick(L):
                    continue
                li, lj = label(L, i, "a"), label(L, j, "a")
                if li is None or lj is None:
                    continue
                tot += 1
                same += 1 if li == lj else 0
            m["%s|%s" % (i, j)] = (same, tot)
    return m


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = legs_data(a.symbols)
    res = {k: judge_key(legs, k) for k in KEYS}
    res["pair"] = {k: paired(legs, k) for k in KEYS if k != "tox"}
    res["agree"] = agree_matrix(legs, ("tox", "cash", "rate", "rate_s", "medh",
                                       "long_share", "occ"))
    band = {}
    base_a = {}
    for L in legs:
        if not L.get("skip") and thick(L):
            base_a[L["symbol"]] = label(L, "tox", "a")
    for h in BAND:
        lg = legs if abs(h - SHORT_H) < 1e-9 else legs_data(a.symbols, short_h=h)
        r = judge_key(lg, "tox")
        same = tot = 0
        for L in lg:
            if L.get("skip") or not thick(L):
                continue
            la = label(L, "tox", "a")
            if la is None or base_a.get(L["symbol"]) is None:
                continue
            tot += 1
            same += 1 if la == base_a[L["symbol"]] else 0
        band[h] = {"tox": r, "same48": "%d из %d" % (same, tot)}
    whole = whole_window(raw_legs(a.symbols))
    txt = render(legs, res, band, whole) + chr(10).join(verdict_lines(res, band, whole)) + chr(10)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
        {"res": {k: {kk: vv for kk, vv in v.items()} for k, v in res.items()
                 if k != "pair"},
         "pair": res["pair"],
         "band": {str(k): {"n": v["tox"]["n"], "ok": v["tox"]["ok"],
                           "tail": v["tox"]["tail"], "same48": v["same48"]}
                  for k, v in band.items()},
         "whole": whole}, ensure_ascii=False, indent=1))
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
