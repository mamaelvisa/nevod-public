# -*- coding: utf-8 -*-
"""T-398: ОБОРОТ - неоплаченный счёт в каждой нашей таблице.

В каждой вердиктной таблице стоит колонка ордеров и приписка
"проскальзывание в карточках НЕ оплачено". Это не вежливая оговорка: рычаг,
выигравший ОБОРОТОМ, выигран в долг. Размер долга виден прямо: у T-379
рука step_d2 на AUDCAD дала 13894 ордера против 7883 у контроля (x1.76) при
доходе +149.0%; у T-388 рука c025 на EURCAD дала 43532 против 9438 (x4.61).

ЦЕНА КРУГА БЕРЁТСЯ ИЗ ЖИВЫХ ИСПОЛНЕНИЙ, А НЕ ИЗ УЧЕБНИКА. В
data/live_fills/*/fills.jsonl каждая запись несёт intent_price (цену, по
которой бот хотел) и fill_price (по которой исполнилось). Разность,
подписанная направлением, И ЕСТЬ проскальзывание - измеренное на РЕАЛЬНЫХ
счетах, а не смоделированное.

ЗНАК СЧИТАЕТСЯ ТАК, и это не формальность: покупке дорого, когда исполнили
ВЫШЕ намерения, продаже - когда НИЖЕ. Поэтому стоимость в пипсах равна
(fill - intent) * (+1 для buy, -1 для sell) / пипс. Положительное число -
заплатили, отрицательное - получили подарок.

ЧТО СЧИТАЕТСЯ ДАЛЬШЕ. Каждой руке каждой вердиктной таблицы приписывается
счёт за оборот: ордеров x цена круга x лот x стоимость пипса. И считается
ТОЧКА БЕЗРАЗЛИЧИЯ - при какой цене круга рука перестаёт выигрывать. Одно
число на руку, а не одно на корпус: у руки с оборотом x1.0 счёт нулевой, у
руки с x4.61 он решает всё.

ЧЕСТНАЯ ГРАНИЦА, названная заранее: у нас 2138 исполнений на двух счетах и
по восьми символам, из них 1331 по золоту, которое ретировано. По FX
исполнений сотни, и цена круга будет названа ИНТЕРВАЛОМ, а не числом.
Бэктест к тому же не знает проскальзывания перезапуска.

    python -X utf8 scripts/t398_turnover_bill.py --self-test
    python -X utf8 scripts/t398_turnover_bill.py
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: цены круга, на которых считается чувствительность (пипсов сверх спреда)
LADDER = (0.1, 0.25, 0.5, 1.0, 2.0)
#: золото ретировано оператором - в цену круга FX не идёт
SKIP_SYMBOLS = ("XAUUSD", "XAGUSD")


def pip_of(symbol: str) -> float:
    """Пипс символа из спецификации; суффикс брокера отрезается."""
    base = re.sub(r"(rfd|\.m|b|_i)$", "", symbol).upper()
    p = os.path.join(ROOT, "tick_cache", base, "spec.json")
    try:
        sp = json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return 0.0001
    pt = float(sp.get("point") or 0.0001)
    dg = int(sp.get("digits") or 5)
    return pt * 10.0 if dg in (3, 5) else pt


def slips() -> list:
    """[(брокер, символ, операция, лот, проскальзывание в пипсах)]."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "live_fills", "*",
                                           "fills.jsonl"))):
        br = os.path.basename(os.path.dirname(f))
        for line in io.open(f, encoding="utf-8"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            ip, fp = d.get("intent_price"), d.get("fill_price")
            if ip is None or fp is None:
                continue
            sym = str(d.get("symbol") or "")
            pip = pip_of(sym)
            if pip <= 0:
                continue
            # ЗНАК: покупке дорого ВЫШЕ намерения, продаже НИЖЕ
            sign = 1.0 if d.get("is_buy") else -1.0
            out.append((br, sym, str(d.get("op") or ""),
                        float(d.get("lot") or 0.0),
                        sign * (float(fp) - float(ip)) / pip))
    return out


def q(v, p):
    if not v:
        return float("nan")
    s = sorted(v)
    i = min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))
    return s[i]


def price_of_round(rows) -> dict:
    """Цена КРУГА = проскальзывание на открытии плюс на закрытии, в пипсах."""
    fx = [r for r in rows if not any(r[1].upper().startswith(s)
                                     for s in SKIP_SYMBOLS)]
    op = [r[4] for r in fx if r[2] == "market_open"]
    cl = [r[4] for r in fx if r[2] == "close_position"]
    return {"n_fx": len(fx), "n_open": len(op), "n_close": len(cl),
            "open_med": q(op, 0.5), "close_med": q(cl, 0.5),
            "open_p75": q(op, 0.75), "close_p75": q(cl, 0.75),
            "round_med": q(op, 0.5) + q(cl, 0.5),
            "round_p75": q(op, 0.75) + q(cl, 0.75)}


# ------------------------------------------------- пересуд корпуса --
ROW = re.compile(
    r'^(\S+)\s+(-?\d+)\s+(-?\d+)\s+(-?[\d.]+)\s+(\d+)\s+(\d+)\s+(-?\d+)\s+'
    r'(-?\d+)\s+(\S+)\s+([+-]\d+) \([+-][\d.]+%\)\s+([+-]\d+) \([+-][\d.]+%\)\s+(\S.*)$')
#: ОРДЕРА ЧИТАЮТСЯ ПО ПАРЕ (ЦЕЛОЕ, МНОЖИТЕЛЬ), И МНОЖИТЕЛЬ СЕБЯ ПРОВЕРЯЕТ.
#: Две попытки до этого были неверны, и обе показательны. ПЕРВАЯ брала
#: шестую числовую группу и у T-388 поймала число ВИСЯКОВ вместо ордеров:
#: у T-379 колонки кап/макс/глубже/ордеров/x контр/висяков, а у T-388 и
#: T-390 - кап/макс/ордеров/x контр/висяков. ВТОРАЯ выравнивала по индексу
#: слова в заголовке и тоже промахнулась: в ячейке "( 0.00%)" есть пробел,
#: и столбцы данных разъезжаются относительно столбцов заголовка.
#: Устойчив ЛОКАЛЬНЫЙ признак: число ордеров стоит прямо перед множителем
#: "x контр", а сам множитель равен отношению к контролю - то есть разбор
#: ПРОВЕРЯЕТ СЕБЯ, и строка, где сверка не сошлась, в счёт не идёт.
ORD_PAIR = re.compile(r'\b(\d{2,})\s+(\d{1,2}\.\d{2})\b')
#: допуск сверки множителя: он печатается с двумя знаками
MULT_TOL = 0.02


def corpus_rows(paths):
    """[(отчёт, нога, рука, доход, пол, ордеров, ордеров контроля, вердикт)]."""
    out = []
    for path in paths:
        try:
            txt = io.open(path, encoding="utf-8").read()
        except Exception:
            continue
        rep = os.path.basename(path)
        leg = ""
        money, orders = {}, {}
        for ln in txt.split("\n"):
            h = re.match(r'^#{2,}\s+([A-Z]{6})\s*$', ln.strip())
            if h:
                if money and orders:
                    out += _merge(rep, leg, money, orders)
                leg, money, orders = h.group(1), {}, {}
                continue
            t = re.search(r':\s*([A-Z]{6}),', ln)
            if t and ln.strip().startswith(("T-", "T3")):
                leg = t.group(1)
            m = ROW.match(ln.strip())
            if m and m.group(1) not in ("рука", "контроль"):
                money[m.group(1)] = (float(m.group(2)), float(m.group(3)),
                                     m.group(12).strip())
            f = ln.split()
            if f and re.match(r'^[a-zA-Z]', f[0]) and f[0] not in ("рука",):
                pair = ORD_PAIR.search(ln)
                if pair:
                    orders[f[0]] = (int(pair.group(1)), float(pair.group(2)))
            c = re.search(r'контроль: ликвидация (-?\d+).*?пол (\d+)', ln)
            if c:
                money["control"] = (float(c.group(1)), float(c.group(2)), "-")
        if money and orders:
            out += _merge(rep, leg, money, orders)
    return out


def _merge(rep, leg, money, orders):
    if "control" not in money or "control" not in orders:
        return []
    c_inc, c_fl, _w = money["control"]
    c_ord, c_mult = orders["control"]
    # СВЕРКА РАЗБОРА: у контроля множитель обязан быть единицей. Не единица -
    # значит поймана не та пара чисел, и вся таблица в счёт не идёт.
    if c_ord <= 0 or abs(c_mult - 1.0) > MULT_TOL:
        return []
    res = []
    for name, (inc, fl, verd) in money.items():
        if name == "control" or name not in orders:
            continue
        o, mult = orders[name]
        # ВТОРАЯ СВЕРКА: отношение ордеров обязано совпасть с НАПЕЧАТАННЫМ
        # множителем. Расходится - разбор промахнулся именно на этой строке.
        if abs(o / c_ord - mult) > max(MULT_TOL, 0.01 * mult):
            continue
        res.append({"report": rep, "leg": leg, "arm": name, "inc": inc,
                    "floor": fl, "orders": o, "c_orders": c_ord,
                    "c_inc": c_inc, "c_floor": c_fl, "verdict": verd})
    return res


def indifference(r, pip_value: float) -> float:
    """Цена круга (пипсов), при которой рука перестаёт бить контроль.

    Судим по доход/пол при равном капитале: рука бьёт контроль, пока
    (доход - счёт) / пол > (доход_к - счёт_к) / пол_к. Счёт линеен по цене
    круга, поэтому точка находится решением линейного уравнения.
    """
    a_o = r["orders"] / 2.0          # ордера - это половинки кругов
    c_o = r["c_orders"] / 2.0
    fl, cfl = r["floor"] or 1.0, r["c_floor"] or 1.0
    # (inc - x*a_o*pv)/fl = (c_inc - x*c_o*pv)/cfl
    lhs = r["inc"] / fl - r["c_inc"] / cfl
    slope = (a_o / fl - c_o / cfl) * pip_value
    if abs(slope) < 1e-12:
        return float("inf") if lhs > 0 else float("-inf")
    return lhs / slope


def report(pip_value: float = 1.0) -> int:
    rows = slips()
    pr = price_of_round(rows)
    L = []
    A = L.append
    A("T-398 ОБОРОТ: неоплаченный счёт, посчитанный по ЖИВЫМ исполнениям")
    A("")
    A("ЦЕНА КРУГА ИЗ РЕАЛЬНЫХ СЧЕТОВ (intent_price против fill_price).")
    A("Знак: покупке дорого ВЫШЕ намерения, продаже НИЖЕ. Золото исключено -")
    A("оно ретировано оператором.")
    A("   исполнений FX %d (открытий %d, закрытий %d)"
      % (pr["n_fx"], pr["n_open"], pr["n_close"]))
    A("   %-22s %10s %10s" % ("", "медиана", "75-й проц"))
    A("   %-22s %10.3f %10.3f" % ("открытие, пипсов", pr["open_med"], pr["open_p75"]))
    A("   %-22s %10.3f %10.3f" % ("закрытие, пипсов", pr["close_med"], pr["close_p75"]))
    A("   %-22s %10.3f %10.3f" % ("КРУГ, пипсов", pr["round_med"], pr["round_p75"]))
    A("")
    by = {}
    for br, sym, op, lot, s in rows:
        if any(sym.upper().startswith(x) for x in SKIP_SYMBOLS):
            continue
        by.setdefault((br, sym), []).append(s)
    A("   %-8s %-12s %7s %10s %10s" % ("брокер", "символ", "шт", "медиана", "75-й"))
    for (br, sym), v in sorted(by.items()):
        A("   %-8s %-12s %7d %10.3f %10.3f" % (br, sym, len(v), q(v, 0.5), q(v, 0.75)))
    A("")

    paths = sorted(glob.glob(os.path.join(ROOT, "docs", "reports", "T3*.txt")))
    corp = corpus_rows(paths)
    A("ПЕРЕСУД КОРПУСА: сколько вердиктов ПЕРЕВОРАЧИВАЕТСЯ при цене круга.")
    A("Стоимость пипса принята %.2f единицы счёта на 0.01 лота - это ГРУБО и"
      % pip_value)
    A("названо: точная зависит от символа и валюты счёта. Здесь важна не")
    A("абсолютная величина, а ТОЧКА, где вердикт меняет знак.")
    A("   рук в корпусе с известным оборотом: %d" % len(corp))
    A("   %-10s %10s %10s %10s" % ("цена круга", "было побед", "стало", "перевернулось"))
    for x in LADDER:
        won_before = won_after = flip = 0
        for r in corp:
            b = (r["inc"] / (r["floor"] or 1)) > (r["c_inc"] / (r["c_floor"] or 1))
            a_cost = x * (r["orders"] / 2.0) * pip_value
            c_cost = x * (r["c_orders"] / 2.0) * pip_value
            a = ((r["inc"] - a_cost) / (r["floor"] or 1)) > \
                ((r["c_inc"] - c_cost) / (r["c_floor"] or 1))
            won_before += 1 if b else 0
            won_after += 1 if a else 0
            flip += 1 if a != b else 0
        A("   %10.2f %10d %10d %10d" % (x, won_before, won_after, flip))
    A("")
    A("ТОЧКА БЕЗРАЗЛИЧИЯ У РУК С БОЛЬШИМ ОБОРОТОМ (те, чей вердикт хрупок):")
    A("   %-26s %-9s %7s %9s %12s %s"
      % ("отчёт", "рука", "x контр", "ордеров", "точка, пип", "сейчас"))
    cand = [r for r in corp if r["c_orders"] and r["orders"] / r["c_orders"] >= 1.5]
    cand.sort(key=lambda r: -(r["orders"] / max(r["c_orders"], 1)))
    shown = 0
    for r in cand:
        pt = indifference(r, pip_value)
        if pt != pt or pt <= 0:
            continue
        A("   %-26s %-9s %7.2f %9d %12.3f %s"
          % (r["report"][:26], r["arm"], r["orders"] / r["c_orders"],
             r["orders"], pt, r["verdict"][:22]))
        shown += 1
        if shown >= 14:
            break
    if not shown:
        A("   (ни одной руки с оборотом выше x1.5 и положительной точкой)")
    A("")
    A("ЧИТАТЬ ТАК: ТОЧКА БЕЗРАЗЛИЧИЯ - цена круга в пипсах, при которой рука")
    A("перестаёт бить контроль. Сравнивать её надо с измеренной ценой круга")
    A("ВЫШЕ. Точка ниже измеренной означает, что вердикт руки уже оплачен в")
    A("долг, и его надо читать как несостоявшийся.")
    A("ГРАНИЦА КОРПУСА: исполнений по FX сотни, по одному-двум ботам на")
    A("символ, и бэктест не знает проскальзывания перезапуска. Цена круга тут")
    A("есть ОЦЕНКА СНИЗУ - реальная выше, значит долг больше, а не меньше.")

    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T398_turnover_bill.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t398] ->", out)
    return 0


def self_test() -> int:
    ok = True
    # 1. ЗНАК: покупке дорого выше намерения, продаже - ниже
    pip = 0.0001
    buy_bad = (1.10010 - 1.10000) / pip          # +1.0 пипса заплатили
    sell_bad = -1.0 * ((1.09990) - 1.10000) / pip
    if abs(buy_bad - 1.0) > 1e-9 or abs(sell_bad - 1.0) > 1e-9:
        print("САМОТЕСТ 1 ПРОВАЛ: знак", buy_bad, sell_bad)
        ok = False
    # и подарок обязан быть ОТРИЦАТЕЛЬНЫМ, а не нулём
    if -1.0 * ((1.10010) - 1.10000) / pip >= 0:
        print("САМОТЕСТ 1b ПРОВАЛ: подарок продавцу не отрицателен")
        ok = False
    # 2. пипс: пятизнак и трёхзнак
    if abs(pip_of("EURUSD") - 0.0001) > 1e-12:
        print("САМОТЕСТ 2 ПРОВАЛ: пипс EURUSD", pip_of("EURUSD"))
        ok = False
    # суффикс брокера не должен ломать поиск спецификации
    if abs(pip_of("EURUSDrfd") - pip_of("EURUSD")) > 1e-12:
        print("САМОТЕСТ 2b ПРОВАЛ: суффикс брокера сломал пипс")
        ok = False
    # 3. ТОЧКА БЕЗРАЗЛИЧИЯ: рука с ТЕМ ЖЕ оборотом и тем же полом не может
    #    перевернуться от цены круга - счёт у обеих одинаков
    same = {"inc": 200.0, "floor": 100.0, "orders": 1000,
            "c_inc": 100.0, "c_floor": 100.0, "c_orders": 1000}
    if indifference(same, 1.0) != float("inf"):
        print("САМОТЕСТ 3 ПРОВАЛ: равный оборот дал конечную точку",
              indifference(same, 1.0))
        ok = False
    # 4. а рука с ВДВОЕ большим оборотом обязана иметь конечную точку, и она
    #    должна быть тем НИЖЕ, чем меньше её перевес по доходу
    r1 = dict(same, orders=2000, inc=200.0)
    r2 = dict(same, orders=2000, inc=110.0)
    p1, p2 = indifference(r1, 1.0), indifference(r2, 1.0)
    if not (0 < p2 < p1 < float("inf")):
        print("САМОТЕСТ 4 ПРОВАЛ: точки", p1, p2)
        ok = False
    # 4b. ТО, ЧТО ЛОМАЛОСЬ ДВАЖДЫ: чтение числа ордеров из строки таблицы.
    #     Первая редакция брала шестую числовую группу и у T-388 поймала
    #     число ВИСЯКОВ; вторая выравнивала по индексу слова в заголовке и
    #     разъехалась на ячейке "( 0.00%)", где есть пробел. Здесь проверяются
    #     ОБЕ реальные формы таблицы разом.
    t379 = "   step_d2       15    15       0 ( 0.00%)      13894   1.76       5 ( 0.06%)  -"
    t388 = "   c025         15    15      43532     4.61       10 ( 0.05%)"
    for line, want_o, want_m, lab in ((t379, 13894, 1.76, "T-379"),
                                      (t388, 43532, 4.61, "T-388")):
        m = ORD_PAIR.search(line)
        if not m or int(m.group(1)) != want_o or abs(float(m.group(2)) - want_m) > 1e-9:
            print("САМОТЕСТ 4b ПРОВАЛ (%s): вышло %s, ждали %d и %.2f"
                  % (lab, m.groups() if m else None, want_o, want_m))
            ok = False

    # 4c. СВЕРКА СЕБЯ: отношение ордеров обязано совпасть с НАПЕЧАТАННЫМ
    #     множителем, иначе строка выпадает. Это и есть защита от третьего
    #     промаха того же рода - разбор проверяет сам себя данными.
    money = {"control": (100.0, 10.0, "-"), "good": (200.0, 10.0, "ВЫИГРАЛА"),
             "bad": (200.0, 10.0, "ВЫИГРАЛА")}
    orders = {"control": (1000, 1.00), "good": (2000, 2.00), "bad": (2000, 9.99)}
    names = {r["arm"] for r in _merge("rep", "LEG", money, orders)}
    if "good" not in names:
        print("САМОТЕСТ 4c ПРОВАЛ: сошедшаяся строка выброшена")
        ok = False
    if "bad" in names:
        print("САМОТЕСТ 4c ПРОВАЛ: несошедшийся множитель пропущен в счёт")
        ok = False
    #     и таблица, где у КОНТРОЛЯ множитель не единица, не годится целиком
    if _merge("rep", "LEG", money, {"control": (1000, 3.00), "good": (2000, 2.00)}):
        print("САМОТЕСТ 4d ПРОВАЛ: контроль с множителем 3.00 принят")
        ok = False

    # 5. ПОДСАЖЕННАЯ ПОЛОМКА: ордера - это ПОЛОВИНКИ кругов. Если бы счёт
    #    считался по ордерам как по кругам, точка была бы вдвое ниже.
    naive = (r1["inc"] / r1["floor"] - r1["c_inc"] / r1["c_floor"]) / \
            ((r1["orders"] - r1["c_orders"]) / r1["floor"])
    if abs(p1 - 2 * naive) > 1e-9:
        print("САМОТЕСТ 5 ПРОВАЛ: круги не вдвое дороже ордеров", p1, naive)
        ok = False
    print("САМОТЕСТ T-398:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pip-value", type=float, default=1.0,
                    help="единиц счёта за пипс на 0.01 лота (грубо)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    return self_test() if a.self_test else report(a.pip_value)


if __name__ == "__main__":
    raise SystemExit(main())
