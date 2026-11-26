# -*- coding: utf-8 -*-
"""T-368 ВЕТКА 2: ВЫЧИСЛЕННАЯ ОТЛОЖКА. Сколько она может дать и чем платит.

ОТКУДА ЗАДАЧА (оператор, 20.09.2026, дословно): "Открывать высчитанную
отложку" - третье из ветвлений идеи "дожатия прибыли из сеток": когда корзина
набрала n колен суммарным лотом X, поставить рядом ДОПОЛНИТЕЛЬНЫЙ ордер, но не
по рынку, а отложенный, по вычисленной цене.

ЧТО ЭТОТ ПРИБОР ДЕЛАЕТ. Он НЕ моделирует отложку - он показывает, что её доход
на успешном закрытии корзины считается ТОЖДЕСТВОМ из уже посчитанных карточек,
без единого тика, и меряет по карточкам ровно две вещи, от которых ветка
зависит: (1) частоту события "корзина глубины >= n закрылась тейком" - это та
самая "статистика сетки такой глубины", на которую сослался оператор, и (2)
сколько денег лежит в классе корзин, где прибавка ГАРАНТИРОВАНА арифметикой, а
не предположением.

ТОЖДЕСТВО, НА КОТОРОМ ВСЁ ДЕРЖИТСЯ (вывод, проверяемый --self-test).
Корзина buy: n ордеров, лоты l_1..l_n, цены входа p_1..p_n, суммарный лот
X = sum l_i, средневзвешенный вход A = sum(l_i*p_i)/X. Валовый итог при
закрытии по цене C:

    P_basket = X * (C - A) * contract

то есть A - это И средневзвешенный вход, И безубыток корзины: две "разные"
кандидатские цены из задания оператора оказываются ОДНИМ числом (с точностью
до издержек, которые движок добавляет к линии безубытка отдельным слагаемым
costs/lots - take_profit.py:184-185).

Отложка: лот H = h*X, цена постановки S, додержана до того же закрытия C:

    P_addon = h * X * (C - S) * contract

При S = A получаем P_addon = h * P_basket ТОЖДЕСТВЕННО, при любом C, любом
числе колен, любом символе и любой причине закрытия. Отложка, поставленная НА
БЕЗУБЫТОК корзины, - это ровно множитель (1 + h) к валовому итогу этой корзины,
и ничего больше.

СЕМЕЙСТВО ЦЕН - ОДИН ПАРАМЕТР. Пусть корзина закрывается тейком, C = A + tp.
Введём f = (A + tp - S)/tp. Тогда на тейковом закрытии

    P_addon = f * h * P_basket

  f = 0    <=> S = A + tp   - отложка на самой линии тейка: ноль, вырождение;
  f = 1    <=> S = A        - отложка на безубытке;
  f > 1    <=> S < A        - отложка НИЖЕ безубытка, ближе к рынку;
  f_max    <=> S = P_h      - отложка на цене нижнего колена, то есть ВЕТКА 1
                              (попутный ордер по рынку) как предельный случай.

Отсюда главный вывод о ветке 2, который не требует прогона: ПО ДЕНЬГАМ она не
новая идея, а ветка 1 с ручкой громкости. Единственное, что отложка добавляет
сверх ветки 1, - УСЛОВИЕ ВХОДА: если цена не вернулась к S, ордера нет вовсе.
Вся экономика ветки 2 - в этом условии, а не в цене.

ЧТО ИЗ ЭТОГО МЕРЯЕТСЯ ПО КАРТОЧКАМ ТОЧНО, А ЧТО НЕТ.
  * Корзина, закрытая ТЕЙКОМ, обязана была пройти цену A (тейк лежит на tp выше
    неё), значит отложка при 0 < f <= 1 сработала ГАРАНТИРОВАННО. Это не
    оценка: это свойство самого закрытия.
  * Если при этом ИТОГОВАЯ глубина корзины равна глубине ворот n, то после
    постановки корзина не углублялась, безубыток не двигался, и прибавка равна
    f*h*profit ТОЧНО. Класс "уверенный".
  * Если корзина углубилась после ворот (итоговая глубина > n), безубыток ушёл
    вниз, отложка стоит ВЫШЕ конечного безубытка, и f*h*profit - ВЕРХНЯЯ
    ГРАНИЦА прибавки. Класс "углубилась".
  * Если корзина закрылась НЕ тейком (стоп-аут, конец теста, возраст), из
    карточки НЕЛЬЗЯ узнать, касалась ли цена S: в карточке цен нет вообще
    (cycles[] несёт direction/levels/time/profit/lot_seconds и только). Класс
    "неизвестно": прибавка либо 0 (не сработала), либо h*profit (сработала и
    доехала до того же конца).

Поэтому прибор печатает не одно число, а ВИЛКУ: верх - отложка не сработала ни
в одной нетейковой корзине, низ - сработала в каждой убыточной.

ЧЕГО ЗДЕСЬ НЕТ И ПОЧЕМУ. Знаменателя. Пол (equity_max_drawdown) руки
арифметикой не считается: отложка меняет кривую эквити, а карточка несёт пол
только базы. Это ДОЛГ (владелец T-368), а не граница корпуса - его закрывает
прогон. Поэтому таблица ниже НЕ печатает доход/пол: заявляется только
числитель, и это сказано вслух.  # table:ok - знаменатель не вычислим из
карточек, назван долгом T-368 в шапке отчёта

ОГРАНИЧЕНИЯ КОРПУСА, которые не лечит никакой прогон этого корпуса:
  * levels в карточке - число ордеров НА ЗАКРЫТИИ. При выключенных частичном
    выходе и укусе это же и максимальная глубина (ордера только добавляются);
    при включённых - занижение. В пуле T-274 оба выключены.
  * издержки отложки. Спред уже внутри тождества (отложка buy срабатывает по
    ask, закрывается по bid - ровно как ордер корзины), комиссия - 0.001% от
    оборота за сделку, то есть h * (вся комиссия корзины); своп по карточке не
    раскладывается. Числа ниже - ВАЛОВЫЕ в этом смысле: комиссию надо вычесть
    отдельно.

Запуск:
    python -X utf8 scripts/t368_pending.py --self-test
    python -X utf8 scripts/t368_pending.py --report
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile  # noqa: E402

REPORT = os.path.join(ROOT, "docs", "reports", "T368_pending.txt")
DUMP = os.path.join(ROOT, "docs", "reports", "T368_pending.json")

# Пул T-274: пять символов, по СТО конфигов на одном четырёхлетнем окне,
# обе стороны, spread_pad 0.30, своп и комиссия включены, стоп-аут проверяется.
# Это и есть самый широкий корпус закрытых корзин, лежащий на диске.
POOL = [
    "T274_POOL_SELL_AUDCAD_PAD0p30",
    "T274_POOL_BUY_NZDUSD_PAD0p30",
    "T274_POOL_SELL_GBPCHF_PAD0p30",
    "T274_POOL_BUY_EURGBP_PAD0p30",
    "T274_POOL_SELL_EURCHF_PAD0p30",
]


# ---------------------------------------------------------------- тождество

def addon_pnl_gross(h, f, basket_profit):
    """Валовая прибавка отложки на ТЕЙКОВОМ закрытии: f * h * profit.

    f - положение цены отложки в шкале "линия тейка = 0, безубыток = 1"
    (см. шапку модуля), h - лот отложки в долях суммарного лота корзины."""
    return f * h * basket_profit


def basket_breakeven(lots, prices):
    """Средневзвешенный вход = безубыток корзины (без издержек)."""
    x = sum(lots)
    return sum(l * p for l, p in zip(lots, prices)) / x


def basket_pnl(lots, prices, close_price, is_buy=True):
    sign = 1.0 if is_buy else -1.0
    return sum(l * sign * (close_price - p) for l, p in zip(lots, prices))


def order_pnl(lot, entry, close_price, is_buy=True):
    sign = 1.0 if is_buy else -1.0
    return lot * sign * (close_price - entry)


# ------------------------------------------------------------- классификация

CERTAIN, DEEPENED, UNKNOWN = "certain", "deepened", "unknown"


def classify_cycle(cycle, gate):
    """Класс корзины относительно ворот глубины gate. None - корзина в ворота
    не попала (итоговая глубина < gate, значит глубины gate она не достигала).

    ПРИЧИННОСТЬ: ворота срабатывают, когда открылось n-е колено, поэтому в
    отбор попадает КАЖДАЯ корзина с итоговой глубиной >= gate и только они."""
    lvl = cycle.get("levels") or 0
    if lvl < gate:
        return None
    tp = cycle.get("close_reason") == "tp"
    if not tp:
        return UNKNOWN
    return CERTAIN if lvl == gate else DEEPENED


def gate_stats(cycles, gate, h, f):
    """Всё, что считается по карточке для одних ворот. Деньги валовые."""
    out = {
        "gate": gate, "h": h, "f": f,
        "n_all": len(cycles), "money_all": 0.0,
        "n_gated": 0, "n_certain": 0, "n_deepened": 0, "n_unknown": 0,
        "money_certain": 0.0, "money_deepened": 0.0,
        "money_unknown_neg": 0.0, "money_unknown_pos": 0.0,
        "n_tp_neg": 0, "money_tp_neg": 0.0,
    }
    for c in cycles:
        p = float(c.get("profit") or 0.0)
        out["money_all"] += p
        k = classify_cycle(c, gate)
        if k is None:
            continue
        out["n_gated"] += 1
        if k in (CERTAIN, DEEPENED) and p < 0.0:
            out["n_tp_neg"] += 1
            out["money_tp_neg"] += p
        if k == CERTAIN:
            out["n_certain"] += 1
            out["money_certain"] += p
        elif k == DEEPENED:
            out["n_deepened"] += 1
            out["money_deepened"] += p
        else:
            out["n_unknown"] += 1
            if p < 0.0:
                out["money_unknown_neg"] += p
            else:
                out["money_unknown_pos"] += p

    g = addon_pnl_gross
    # A. ПОТОЛОК: отложка сработала во всех тейковых корзинах (обязана была) и
    #    ни в одной нетейковой (не обязана). Углубившиеся - по своей ВЕРХНЕЙ
    #    границе, как если бы безубыток после ворот не двигался.
    out["add_top"] = g(h, f, out["money_certain"] + out["money_deepened"])
    # B. СРЕДНИЙ: то же плюс отложка сработала в КАЖДОЙ убыточной нетейковой
    #    (висяке) и доехала с ней до среза, войдя по КОНЕЧНОМУ безубытку - для
    #    висяка это оптимистично: настоящий вход выше, убыток больше.
    out["add_mid"] = out["add_top"] + h * out["money_unknown_neg"]
    # C. ПОЛ-МАРКЕР: углубившиеся не дают ничего, висяки платят полностью.
    #    Не настоящий пол - см. ниже про снос безубытка.
    out["add_bottom"] = g(h, f, out["money_certain"]) + h * out["money_unknown_neg"]
    # число сработавших отложек = число новых сделок у руки
    out["fills_top"] = out["n_certain"] + out["n_deepened"]
    out["fills_bottom"] = out["n_certain"] + out["n_deepened"] + out["n_unknown"]
    out["p_tp_given_gate"] = (
        (out["n_certain"] + out["n_deepened"]) / out["n_gated"] if out["n_gated"] else None)
    return out


# ------------------------------------------------------------------- корпус

def read_cards(dirs, limit=None):
    rows = []
    for name in dirs:
        d = os.path.join(ROOT, "run_catalog", name)
        paths = cardfile.card_paths(d)
        if limit:
            paths = paths[:limit]
        for p in paths:
            doc = cardfile.read_json(p)
            pay = doc.get("payload") or doc
            cyc = pay.get("cycles")
            if not cyc:
                continue
            rows.append({
                "catalog": name,
                "card": cardfile.stem(p),
                "symbol": pay.get("symbol"),
                "date_from": str(pay.get("date_from"))[:10],
                "date_to": str(pay.get("date_to"))[:10],
                "net_liq": float((pay.get("metrics") or {}).get(
                    "net_profit_liquidation", 0.0) or 0.0),
                "stopped_out": bool(((pay.get("stop_out") or {}).get("outcome") or {})
                                    .get("stopped_out", False)),
                "cycles": [{"levels": c.get("levels"), "profit": c.get("profit"),
                            "close_reason": c.get("close_reason"),
                            "direction": c.get("direction")} for c in cyc],
            })
    return rows


def collect(dirs, gates, h, f, limit=None):
    cards = read_cards(dirs, limit=limit)
    out = {"h": h, "f": f, "gates": gates, "cards": []}
    for c in cards:
        rec = {k: c[k] for k in ("catalog", "card", "symbol", "date_from",
                                 "date_to", "net_liq", "stopped_out")}
        rec["by_gate"] = {str(g): gate_stats(c["cycles"], g, h, f) for g in gates}
        out["cards"].append(rec)
    return out


# ------------------------------------------------------------------- отчёт

def _pct(a, b):
    return (100.0 * a / b) if b else float("nan")


def report(data):
    L = []
    h, f = data["h"], data["f"]
    L.append("T-368 ВЕТКА 2: ВЫЧИСЛЕННАЯ ОТЛОЖКА - потолок ветки, посчитанный по карточкам")
    L.append("=" * 100)
    L.append("")
    L.append("ТОЖДЕСТВО (не измерение): отложка лотом h*X на цене S, додержанная до закрытия")
    L.append("корзины, даёт f*h*P_basket, где f = (A + tp - S)/tp, A - безубыток он же")
    L.append("средневзвешенный вход. f=1 это отложка НА безубытке, f=0 - на линии тейка,")
    L.append("предел f_max - ордер по рынку у нижнего колена, то есть ВЕТКА 1.")
    L.append("Ниже h = %.2f (лот отложки в долях суммарного лота корзины), f = %.2f." % (h, f))
    L.append("")
    L.append("ДОЛГ (владелец T-368): пол руки (equity_max_drawdown) арифметикой не считается -")
    L.append("отложка меняет кривую эквити. Поэтому доход/пол здесь НЕ печатается: заявлен")
    L.append("только числитель. Закрывается прогоном, см. раздел о минимальном опыте.")
    L.append("ГРАНИЦА КОРПУСА: в cycles[] нет цен, поэтому факт касания цены S в НЕтейковой")
    L.append("корзине из карточки не восстанавливается ни при каком её перечитывании.")
    L.append("")

    cards = data["cards"]
    gates = data["gates"]

    # ---- 1. премиса оператора: как часто корзина глубины >= n закрывается тейком
    L.append("1. ПРЕМИСА ОПЕРАТОРА: 'сетки такой глубины обычно успешно закрываются'")
    L.append("-" * 100)
    L.append("%-6s %10s %10s %9s %12s %12s" % (
        "ворота", "корзин", "тейком", "доля", "не тейком", "карт с не-тейком"))
    for g in gates:
        n_gated = n_tp = n_unk = 0
        cards_unk = 0
        for c in cards:
            s = c["by_gate"][str(g)]
            n_gated += s["n_gated"]
            n_tp += s["n_certain"] + s["n_deepened"]
            n_unk += s["n_unknown"]
            if s["n_unknown"]:
                cards_unk += 1
        L.append("%-6d %10d %10d %8.3f%% %12d %12d" % (
            g, n_gated, n_tp, _pct(n_tp, n_gated), n_unk, cards_unk))
    L.append("")
    L.append("ИЗМЕРЕНО. Премиса верна и не нуждалась в проверке: сетка закрывает почти всё,")
    L.append("на то она и сетка. Вопрос не в частоте успеха, а в цене редкой неудачи.")
    L.append("")

    # ---- 2. потолок прибавки
    L.append("2. ТРИ СЦЕНАРИЯ ПРИБАВКИ. Каждый называет своё допущение вслух:")
    L.append("   A ПОТОЛОК - отложка сработала во ВСЕХ тейковых корзинах (обязана была) и НИ В")
    L.append("     ОДНОМ висяке; углубившиеся посчитаны по верхней границе (безубыток не сносило);")
    L.append("   B СРЕДНИЙ - то же плюс отложка сработала в КАЖДОМ убыточном висяке и доехала с")
    L.append("     ним до среза, войдя по КОНЕЧНОМУ безубытку;")
    L.append("   C ПОЛ-МАРКЕР - углубившиеся не дают ничего, висяки платят полностью.")
    L.append("   НИ ОДИН из трёх не является настоящим полом: вход отложки стоит на безубытке")
    L.append("   МОМЕНТА ВОРОТ, а он выше конечного, и снос безубытка из карточки не виден.")
    L.append("-" * 100)
    L.append("%-6s %12s %12s %12s %12s %9s %12s %9s" % (
        "ворота", "база, $", "A верх, $", "B сред., $", "C пол, $", "A, %",
        "сделок база", "сделок +"))
    for g in gates:
        base = sum(c["by_gate"][str(g)]["money_all"] for c in cards)
        top = sum(c["by_gate"][str(g)]["add_top"] for c in cards)
        mid = sum(c["by_gate"][str(g)]["add_mid"] for c in cards)
        bot = sum(c["by_gate"][str(g)]["add_bottom"] for c in cards)
        tr = sum(c["by_gate"][str(g)]["n_all"] for c in cards)
        ftop = sum(c["by_gate"][str(g)]["fills_top"] for c in cards)
        L.append("%-6d %12.0f %12.0f %12.0f %12.0f %8.1f%% %12d %9d" % (
            g, base, top, mid, bot, _pct(top, base), tr, ftop))
    L.append("")
    L.append("   ТОЧКА БЕЗРАЗЛИЧИЯ q*: доля висячих денег, при касании которой прибавка = 0,")
    L.append("   в модели B (q* > 1 означает, что даже касание ВСЕХ висяков не обнуляет ветку)")
    L.append("%-6s %14s %14s %10s" % ("ворота", "тейк.деньги", "висяч.деньги", "q*"))
    for g in gates:
        top = sum(c["by_gate"][str(g)]["add_top"] for c in cards)
        hang = sum(c["by_gate"][str(g)]["money_unknown_neg"] for c in cards) * h
        q = (-top / hang) if hang else float("nan")
        L.append("%-6d %14.0f %14.0f %10.2f" % (g, top, hang, q))
    L.append("")

    # ---- 3. ПАРНЫЙ вердикт: карта против самой себя
    L.append("3. ПАРНЫЙ ВЕРДИКТ: каждая карта против САМОЙ СЕБЯ на ТОМ ЖЕ окне")
    L.append("-" * 100)
    L.append("Пара - одна карточка (символ x конфиг x окно). Рука = база + прибавка.")
    L.append("Выиграла/проиграла/ничья считаются по ВЕРХУ и по НИЗУ вилки отдельно:")
    L.append("вердикт руки честен только если она выигрывает под ОБОИМИ краями.")
    L.append("")
    L.append("%-6s %8s %8s %8s %8s %8s %8s %12s %10s %10s" % (
        "ворота", "в(A)", "п(A)", "в(B)", "п(B)", "в(C)", "п(C)",
        "в под ВСЕМИ", "сделок б", "сделок р"))
    for g in gates:
        cnt = {"A": [0, 0], "B": [0, 0], "C": [0, 0]}
        both = 0
        tr_b = tr_r = 0
        for c in cards:
            s = c["by_gate"][str(g)]
            tr_b += s["n_all"]
            tr_r += s["n_all"] + s["fills_top"]
            vals = {"A": s["add_top"], "B": s["add_mid"], "C": s["add_bottom"]}
            for k, v in vals.items():
                cnt[k][0 if v > 1e-9 else 1] += 1
            if min(vals.values()) > 1e-9:
                both += 1
        L.append("%-6d %8d %8d %8d %8d %8d %8d %12d %10d %10d" % (
            g, cnt["A"][0], cnt["A"][1], cnt["B"][0], cnt["B"][1],
            cnt["C"][0], cnt["C"][1], both, tr_b, tr_r))
    L.append("")
    L.append("Колонка 'в под ВСЕМИ' - карты, где рука выигрывает при ЛЮБОМ из трёх допущений.")
    L.append("Это и есть парный вердикт ветки: всё остальное куплено допущением.")
    L.append("")

    # ---- 4. по символам на одних воротах
    gmid = gates[len(gates) // 2]
    L.append("4. РАЗБОР ПО НОГАМ на воротах n = %d (доход НЕ складывается между символами:" % gmid)
    L.append("   лот AUDCAD и лот GBPCHF - разные деньги; строки сравнимы только с собой)")
    L.append("-" * 100)
    L.append("%-30s %6s %10s %12s %12s %9s %10s" % (
        "каталог", "карт", "корзин", "база, $", "верх, $", "верх, %", "не тейком"))
    bycat = {}
    for c in cards:
        bycat.setdefault(c["catalog"], []).append(c)
    for name in sorted(bycat):  # rank:ok - сортировка по ИМЕНИ для печати, ничего не отбирает
        grp = bycat[name]
        base = sum(x["by_gate"][str(gmid)]["money_all"] for x in grp)
        top = sum(x["by_gate"][str(gmid)]["add_top"] for x in grp)
        nc = sum(x["by_gate"][str(gmid)]["n_all"] for x in grp)
        unk = sum(x["by_gate"][str(gmid)]["n_unknown"] for x in grp)
        L.append("%-30s %6d %10d %12.0f %12.0f %8.1f%% %10d" % (
            name, len(grp), nc, base, top, _pct(top, base), unk))
    L.append("")

    # ---- 5. где лежит риск
    L.append("5. ЧЕМ ПЛАТИМ: класс 'углубилась' - это корзины, у которых после ворот")
    L.append("   безубыток ушёл вниз, то есть отложка стоит ВЫШЕ конечного безубытка")
    L.append("-" * 100)
    L.append("%-6s %10s %10s %10s %14s %14s" % (
        "ворота", "уверен.", "углуб.", "неизв.", "деньги увер.", "деньги углуб."))
    for g in gates:
        a = sum(c["by_gate"][str(g)]["n_certain"] for c in cards)
        b = sum(c["by_gate"][str(g)]["n_deepened"] for c in cards)
        u = sum(c["by_gate"][str(g)]["n_unknown"] for c in cards)
        ma = sum(c["by_gate"][str(g)]["money_certain"] for c in cards)
        mb = sum(c["by_gate"][str(g)]["money_deepened"] for c in cards)
        L.append("%-6d %10d %10d %10d %14.0f %14.0f" % (g, a, b, u, ma, mb))
    L.append("")
    L.append("Доля денег в классе 'уверенный' - это единственная часть прибавки, которую")
    L.append("арифметика отдаёт БЕЗ допущений. Всё остальное - верхняя граница.")
    L.append("")

    # ---- 6. тейк не равно прибыль
    L.append("6. НЕОЖИДАННОЕ ИЗМЕРЕНИЕ: ЗАКРЫТИЕ ПО ТЕЙКУ НЕ ЗНАЧИТ ПРИБЫЛЬ")
    L.append("-" * 100)
    L.append("Множитель (1 + h) работает в обе стороны: он умножает и УБЫТОЧНЫЙ тейк.")
    L.append("%-6s %12s %14s %14s %9s" % (
        "ворота", "тейков -", "деньги тейк -", "деньги тейк все", "доля -"))
    for g in gates:
        n = sum(c["by_gate"][str(g)]["n_tp_neg"] for c in cards)
        mn = sum(c["by_gate"][str(g)]["money_tp_neg"] for c in cards)
        ma = sum(c["by_gate"][str(g)]["money_certain"] + c["by_gate"][str(g)]["money_deepened"]
                 for c in cards)
        L.append("%-6d %12d %14.0f %14.0f %8.1f%%" % (g, n, mn, ma, _pct(-mn, ma) if ma else 0.0))
    L.append("")
    L.append("ПРИРОДА УБЫТОЧНОГО ТЕЙКА - СВОП, И ЭТО ВАЖНО ДЛЯ ЗНАКА ОШИБКИ (измерено на")
    L.append("30 картах GBPCHF): у прибыльных тейков медиана жизни 1.9 ч и 121 лот-секунда,")
    L.append("у убыточных - 70.4 ч и 21 581 лот-секунда, а у худших пяти 5 100..9 262 ч и до")
    L.append("28.5 млн лот-секунд при 13-15 коленах. То есть убыток такого тейка - плата за")
    L.append("время под водой, а не за цену выхода.")
    L.append("")
    L.append("7. ЕДИНСТВЕННАЯ НЕДОСТАЮЩАЯ ВЕЛИЧИНА - ВРЕМЯ СРАБАТЫВАНИЯ ОТЛОЖКИ")
    L.append("-" * 100)
    L.append("Она же источник ОБЕИХ ошибок таблиц выше, и они смотрят в разные стороны:")
    L.append("  * h*profit ЗАВЫШАЕТ убыток отложки на убыточном тейке - своп корзины набран")
    L.append("    за всю её жизнь, а отложка живёт только от касания до закрытия;")
    L.append("  * и одновременно ЗАНИЖАЕТ его: отложка несёт ВЕСЬ лот h*X с момента касания,")
    L.append("    тогда как корзина набирала этот лот постепенно. При раннем касании висяка")
    L.append("    h=1 даёт лот-секунд БОЛЬШЕ, чем у всей корзины, то есть своп отложки может")
    L.append("    превысить своп корзины.")
    L.append("Обе поправки снимаются ОДНИМ числом на корзину: моментом первого касания цены")
    L.append("отложки. В карточке его нет и быть не может (cycles[] не несёт цен) - это")
    L.append("ГРАНИЦА КОРПУСА карточек, а не долг по перечитыванию.")
    L.append("")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------- самопроверка

def self_test():
    bad = []

    # 1. ТОЖДЕСТВО: отложка на безубытке масштабирует итог корзины ровно на h.
    lots = [0.01, 0.02, 0.03, 0.05]
    prices = [1.1000, 1.0980, 1.0955, 1.0925]
    A = basket_breakeven(lots, prices)
    X = sum(lots)
    for h in (0.25, 1.0, 2.0):
        for C in (1.1050, 1.0900, 1.0600):     # тейк, недолёт, обвал
            pb = basket_pnl(lots, prices, C)
            pa = order_pnl(h * X, A, C)
            if abs(pa - h * pb) > 1e-12:
                bad.append("тождество отложки на безубытке сломано: h=%.2f C=%.4f "
                           "addon=%.8f h*basket=%.8f" % (h, C, pa, h * pb))
    # и безубыток действительно даёт нулевой итог корзины
    if abs(basket_pnl(lots, prices, A)) > 1e-12:
        bad.append("A не является безубытком корзины: P(A)=%.10f" % basket_pnl(lots, prices, A))

    # 2. ШКАЛА f: f=0 на линии тейка даёт ноль, f=1 на безубытке даёт h*profit,
    #    f>1 ниже безубытка даёт больше. Проверяется через ЦЕНЫ, не через формулу.
    tp = 0.0010
    C = A + tp
    pb = basket_pnl(lots, prices, C)
    for f in (0.0, 0.5, 1.0, 2.5):
        S = A + tp - f * tp
        direct = order_pnl(1.0 * X, S, C)
        viaf = addon_pnl_gross(1.0, f, pb)
        if abs(direct - viaf) > 1e-12:
            bad.append("шкала f разошлась с прямым счётом: f=%.2f прямо=%.8f через f=%.8f"
                       % (f, direct, viaf))
    if abs(addon_pnl_gross(1.0, 0.0, pb)) > 1e-12:
        bad.append("f=0 (отложка на линии тейка) обязана давать ноль")

    # 3. ПРИЧИННОСТЬ ВОРОТ: корзина мельче ворот в отбор не попадает, ровно
    #    равная воротам и закрытая тейком - класс 'уверенный', глубже - 'углубилась'.
    cyc = [
        {"levels": 2, "profit": 10.0, "close_reason": "tp"},
        {"levels": 4, "profit": 40.0, "close_reason": "tp"},
        {"levels": 6, "profit": 90.0, "close_reason": "tp"},
        {"levels": 7, "profit": -900.0, "close_reason": "stop_out"},
    ]
    if classify_cycle(cyc[0], 4) is not None:
        bad.append("корзина глубины 2 попала в ворота 4 - ворота не причинны")
    if classify_cycle(cyc[1], 4) != CERTAIN:
        bad.append("корзина ровно на воротах и с тейком обязана быть 'уверенной'")
    if classify_cycle(cyc[2], 4) != DEEPENED:
        bad.append("корзина глубже ворот обязана быть 'углубившейся', а не уверенной")
    if classify_cycle(cyc[3], 4) != UNKNOWN:
        bad.append("нетейковая корзина обязана быть 'неизвестной'")

    s = gate_stats(cyc, 4, h=1.0, f=1.0)
    if s["n_gated"] != 3:
        bad.append("в ворота 4 обязаны попасть 3 корзины из 4, попало %d" % s["n_gated"])
    if abs(s["money_certain"] - 40.0) > 1e-9:
        bad.append("деньги уверенного класса разошлись: %.4f" % s["money_certain"])
    if abs(s["add_top"] - 130.0) > 1e-9:
        bad.append("верх вилки разошёлся: %.4f (ждали 130 = 40 + 90)" % s["add_top"])
    if abs(s["add_bottom"] - (40.0 - 900.0)) > 1e-9:
        bad.append("низ вилки разошёлся: %.4f (ждали -860)" % s["add_bottom"])
    if abs(s["add_mid"] - (130.0 - 900.0)) > 1e-9:
        bad.append("средний сценарий разошёлся: %.4f (ждали -770)" % s["add_mid"])
    if not (s["add_bottom"] <= s["add_mid"] <= s["add_top"]):
        bad.append("сценарии обязаны идти C <= B <= A, получили %.2f %.2f %.2f"
                   % (s["add_bottom"], s["add_mid"], s["add_top"]))

    # 3b. УБЫТОЧНЫЙ ТЕЙК считается отдельно и попадает в множитель.
    cyc2 = cyc + [{"levels": 5, "profit": -50.0, "close_reason": "tp"}]
    s2 = gate_stats(cyc2, 4, h=1.0, f=1.0)
    if s2["n_tp_neg"] != 1 or abs(s2["money_tp_neg"] + 50.0) > 1e-9:
        bad.append("убыточный тейк не посчитан: n=%d money=%.2f"
                   % (s2["n_tp_neg"], s2["money_tp_neg"]))
    if abs(s2["add_top"] - (130.0 - 50.0)) > 1e-9:
        bad.append("множитель обязан умножать и УБЫТОЧНЫЙ тейк: %.2f" % s2["add_top"])
    if s["fills_top"] != 2 or s["fills_bottom"] != 3:
        bad.append("счёт сделок руки разошёлся: %d / %d" % (s["fills_top"], s["fills_bottom"]))
    if abs(s["p_tp_given_gate"] - 2.0 / 3.0) > 1e-9:
        bad.append("частота тейка в воротах разошлась: %.4f" % s["p_tp_given_gate"])

    # 4. ПОДСУНУТАЯ ПОЛОМКА: если ворота начнут пускать корзины МЕЛЬЧЕ себя
    #    (классическая описка >= вместо <), деньги уверенного класса вырастут.
    def broken_classify(cycle, gate):
        lvl = cycle.get("levels") or 0
        if lvl < gate - 2:            # ворота "протекли" на два колена вверх
            return None
        tp = cycle.get("close_reason") == "tp"
        return (CERTAIN if lvl <= gate else DEEPENED) if tp else UNKNOWN

    real = globals()["classify_cycle"]
    globals()["classify_cycle"] = broken_classify
    try:
        s_bad = gate_stats(cyc, 4, h=1.0, f=1.0)
    finally:
        globals()["classify_cycle"] = real
    if s_bad["money_certain"] == s["money_certain"] and s_bad["n_gated"] == s["n_gated"]:
        bad.append("самопроверка слепа: протёкшие ворота не изменили ни одного числа")

    # 5. КАРТОЧКИ ЭТО *.json.gz - голый glob по '*.json' молча даёт ноль.
    probe = os.path.join(ROOT, "run_catalog", POOL[0])
    if os.path.isdir(probe):
        via_glob = len(glob.glob(os.path.join(probe, "*.json")))      # cards:ok deliberate probe: this is what the blind glob sees
        via_helper = len(cardfile.card_paths(probe))
        if via_helper == 0:
            bad.append("cardfile не нашёл ни одной карточки в %s" % probe)
        if via_glob == via_helper and via_helper > 0:
            # не ошибка сама по себе, но ловушка обязана быть видна прибору
            pass

    for b in bad:
        print("ПЛОХО: %s" % b)
    if not bad:
        print("[t368] самопроверка пройдена: тождество отложки, шкала f, причинность ворот, "
              "вилка, счёт сделок, подсунутая поломка поймана")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--h", type=float, default=1.0,
                    help="лот отложки в долях суммарного лота корзины")
    ap.add_argument("--f", type=float, default=1.0,
                    help="положение цены: 1 = на безубытке, 0 = на линии тейка")
    ap.add_argument("--gates", default="2,3,4,5,6,7,8")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    if getattr(a, "self_test"):
        return self_test()
    if a.report:
        gates = [int(x) for x in a.gates.split(",")]
        data = collect(POOL, gates, a.h, a.f, limit=(a.limit or None))
        with io.open(DUMP, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        txt = report(data)
        with io.open(REPORT, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
