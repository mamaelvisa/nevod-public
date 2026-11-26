# -*- coding: utf-8 -*-
"""T-416: ПРОСКАЛЬЗЫВАНИЕ ИЗ ЖИВЫХ ИСПОЛНЕНИЙ - ДАННЫЕ ЛЕЖАЛИ И НЕ СЧИТАЛИСЬ.

ЗАЧЕМ. Весь корпус посчитан при задержке 0/0 и исполнении по цене
пересёкшего тика. Но сетка ДОБИРАЕТ КОЛЕНА, КОГДА ЦЕНА БЕЖИТ, а закрывается
по тейку в спокойном рынке - значит проскальзывание у неё асимметрично и
бьёт по входам сильнее, чем по выходам. Это прямой вычет из той же выручки,
ровно как спред, только невидимый в отчётах.

КЛАСС УЖЕ ОПЛАЧЕН ОДИН РАЗ: "бары врут про исполнение" - эдж +304 доллара
на лот, посчитанный по барам, стал -54 на тиках. Здесь тот же класс на
уровень ниже.

ЧТО ЕСТЬ. data/live_fills/<брокер>/fills.jsonl - по записи на сделку, и в
каждой есть intent_price (цена, по которой бот хотел) и fill_price (по
которой получилось), плюс intent_ts и result_ts. 2227 записей на двух
брокерах, и ни одна ни разу не превращалась в число.

ЗНАК СЧИТАЕТСЯ ПО НАПРАВЛЕНИЮ СДЕЛКИ, А НЕ ПОЗИЦИИ. Положительное
проскальзывание здесь - ВСЕГДА против нас: покупка дороже намерения,
продажа дешевле. Для закрытия направление сделки противоположно позиции, и
та же формула остаётся верной - поэтому она и написана через is_buy самой
сделки, а не через сторону корзины.

ЗАПУСК:
    python -X utf8 scripts/t416_slippage.py --self-test
    python -X utf8 scripts/t416_slippage.py
"""
# netprofit:ok - о доходе прогона не судит, считает издержку исполнения.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись живых исполнений, не вердикт рук.
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FILLS = os.path.join(ROOT, "data", "live_fills")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T416_slippage.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T416_slippage.json")


def pip_size(symbol):
    """Пипс символа. У золота два знака и пипс равен пункту - это записано
    в SEARCH_BANDS как причина, по которой у XAUUSD своя полоса поиска."""
    s = (symbol or "").upper()
    if s.startswith("XAU") or s.startswith("XAG"):
        return 0.01
    if s.endswith("JPY"):
        return 0.01
    return 0.0001


def adverse_pips(row):
    """Проскальзывание ПРОТИВ НАС в пипсах, или None если запись негодна.

    Плюс - всегда хуже для счёта: покупка дороже намерения, продажа дешевле.
    """
    ip, fp = row.get("intent_price"), row.get("fill_price")
    if not ip or not fp:
        return None
    try:
        ip, fp = float(ip), float(fp)
    except (TypeError, ValueError):
        return None
    if ip <= 0 or fp <= 0:
        return None
    d = (fp - ip) if row.get("is_buy") else (ip - fp)
    return d / pip_size(row.get("symbol"))


def latency_s(row):
    a, b = row.get("intent_ts"), row.get("result_ts")
    if a is None or b is None:
        return None
    try:
        v = float(b) - float(a)
    except (TypeError, ValueError):
        return None
    return v if v >= 0 else None


def load():
    """[(брокер, запись)] по всем лентам живых исполнений."""
    out = []
    for p in sorted(glob.glob(os.path.join(FILLS, "*", "fills.jsonl"))):
        broker = os.path.basename(os.path.dirname(p))
        for ln in io.open(p, encoding="utf-8"):
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append((broker, json.loads(ln)))
            except ValueError:
                continue
    return out


def _stats(vals):
    import numpy as np
    if not vals:
        return None
    a = np.asarray(vals, dtype=float)
    return {"n": int(a.size), "median": float(np.median(a)),
            "mean": float(a.mean()),
            "p95": float(np.percentile(a, 95)),
            "p99": float(np.percentile(a, 99)),
            "max": float(a.max()), "min": float(a.min()),
            "share_adverse": float((a > 0).mean()),
            "share_zero": float((a == 0).mean())}


def _selftest() -> int:
    # 1. ЗНАК: плюс это всегда ХУЖЕ для нас, на обеих сторонах.
    buy = {"is_buy": True, "intent_price": 1.1000, "fill_price": 1.1002,
           "symbol": "EURUSD"}
    sell = {"is_buy": False, "intent_price": 1.1000, "fill_price": 1.0998,
            "symbol": "EURUSD"}
    assert abs(adverse_pips(buy) - 2.0) < 1e-9, adverse_pips(buy)
    assert abs(adverse_pips(sell) - 2.0) < 1e-9, adverse_pips(sell)

    # 2. ИСПОЛНЕНИЕ ЛУЧШЕ НАМЕРЕНИЯ ДАЁТ МИНУС, и это не ошибка: брокер
    #    иногда отдаёт лучше, и прятать такие записи значило бы завысить
    #    издержку.
    good = {"is_buy": True, "intent_price": 1.1002, "fill_price": 1.1000,
            "symbol": "EURUSD"}
    assert abs(adverse_pips(good) + 2.0) < 1e-9, adverse_pips(good)

    # 3. ПИПС ЗОЛОТА И ИЕНЫ ДРУГОЙ. Перепутать значит ошибиться в сто раз.
    g = {"is_buy": True, "intent_price": 2000.00, "fill_price": 2000.50,
         "symbol": "XAUUSD"}
    assert abs(adverse_pips(g) - 50.0) < 1e-9, adverse_pips(g)
    j = {"is_buy": True, "intent_price": 150.00, "fill_price": 150.02,
         "symbol": "USDJPY"}
    assert abs(adverse_pips(j) - 2.0) < 1e-9, adverse_pips(j)

    # 4. НЕГОДНАЯ ЗАПИСЬ - None, А НЕ НОЛЬ. Ноль означал бы идеальное
    #    исполнение и занизил бы издержку ровно на долю брака.
    assert adverse_pips({"is_buy": True, "intent_price": None,
                         "fill_price": 1.1, "symbol": "EURUSD"}) is None
    assert adverse_pips({"is_buy": True, "intent_price": 0.0,
                         "fill_price": 1.1, "symbol": "EURUSD"}) is None

    # 5. ЛАТЕНТНОСТЬ ОТРИЦАТЕЛЬНОЙ НЕ БЫВАЕТ - такую запись не считаем.
    assert latency_s({"intent_ts": 10.0, "result_ts": 10.5}) == 0.5
    assert latency_s({"intent_ts": 10.0, "result_ts": 9.0}) is None
    assert latency_s({"intent_ts": None, "result_ts": 9.0}) is None

    print("t416_slippage: 5 самопроверок пройдено")
    return 0


def render(rows):
    import collections
    import provenance
    good, bad = [], 0
    for broker, r in rows:
        v = adverse_pips(r)
        if v is None:
            bad += 1
            continue
        good.append({"broker": broker, "symbol": r.get("symbol"),
                     "op": r.get("op"), "pips": v, "lot": r.get("lot") or 0.0,
                     "lat": latency_s(r)})
    L = ["T-416: ПРОСКАЛЬЗЫВАНИЕ ПО ЖИВЫМ ИСПОЛНЕНИЯМ"]
    L.append(provenance.stamp(
        profile="живые сделки, intent_price против fill_price",
        units={"записей": len(rows), "годных": len(good), "негодных": bad},
        window="весь накопленный журнал",
        source="data/live_fills/*/fills.jsonl"))
    L.append("")
    L.append("ЗНАК: плюс - ВСЕГДА против нас (покупка дороже намерения,")
    L.append("продажа дешевле). Минус значит, что брокер отдал лучше.")
    L.append("")

    def block(title, sel):
        vals = [g["pips"] for g in good if sel(g)]
        st = _stats(vals)
        if not st:
            return
        L.append("%-26s n %5d  медиана %6.2f  средн %6.2f  95-я %6.2f  "
                 "99-я %7.2f  макс %8.2f  против нас %4.0f%%  ровно %4.0f%%"
                 % (title, st["n"], st["median"], st["mean"], st["p95"],
                    st["p99"], st["max"], 100 * st["share_adverse"],
                    100 * st["share_zero"]))

    L.append("ПО ТИПУ ОПЕРАЦИИ (пипсы)")
    for op in sorted({g["op"] for g in good}):
        block("  %s" % op, lambda g, o=op: g["op"] == o)
    L.append("")
    L.append("ПО СИМВОЛУ (пипсы)")
    cnt = collections.Counter(g["symbol"] for g in good)
    for sym, _ in cnt.most_common():
        block("  %s" % sym, lambda g, s=sym: g["symbol"] == s)
    L.append("")
    L.append("ПО БРОКЕРУ (пипсы)")
    for br in sorted({g["broker"] for g in good}):
        block("  %s" % br, lambda g, b=br: g["broker"] == b)
    L.append("")
    L.append("ОТДЕЛЬНО FX БЕЗ ЗОЛОТА (пипсы)")
    fx = lambda g: not str(g["symbol"] or "").upper().startswith(("XAU", "XAG"))
    block("  всё FX", fx)
    for op in sorted({g["op"] for g in good}):
        block("    %s" % op, lambda g, o=op: fx(g) and g["op"] == o)
    L.append("")

    lat = [g["lat"] for g in good if g["lat"] is not None]
    st = _stats(lat)
    if st:
        L.append("ЛАТЕНТНОСТЬ, секунды: n %d, медиана %.3f, 95-я %.3f, макс %.3f"
                 % (st["n"], st["median"], st["p95"], st["max"]))
    L.append("")
    fxg = [g for g in good if fx(g)]
    if fxg:
        import numpy as np
        med = float(np.median([g["pips"] for g in fxg]))
        L.append("ЦЕНА В МАСШТАБЕ КОРПУСА. Вчера измерено: один пипс спреда")
        L.append("стоит от 218 до 239 долларов четырёхлетнего дохода чемпиона")
        L.append("EURUSD, то есть около 4.7%. Медиана проскальзывания FX тут")
        L.append("%.2f пипса; если она полная и односторонняя, это %.1f%% дохода."
                 % (med, abs(med) * 4.7))
        L.append("ЧИТАТЬ ОСТОРОЖНО: сравнение пипса с пипсом законно только")
        L.append("если проскальзывание платится на КАЖДОМ ордере, как спред.")
        L.append("Доля записей ровно в ноль показана выше и это поправка.")
    return "\n".join(L) + "\n", good


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    rows = load()
    text, good = render(rows)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"n_rows": len(rows), "n_good": len(good)}, f,
                  ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
