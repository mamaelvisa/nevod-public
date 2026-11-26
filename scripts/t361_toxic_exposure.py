# -*- coding: utf-8 -*-
"""T-361: КАКАЯ ЭКСПОЗИЦИЯ ТОКСИЧНА - решение о закрытии со ЗАЧЁТОМ освобождённой стороны.

ЗАКАЗ ОПЕРАТОРА 20.09 дословно: "экспозиция - это признак висяка (с какого-то
момента), это взятая в заложники неторгующая сторона, это зависшие деньги и
упущенная прибыль. Нам надо разобраться, цифрами, какая экспозиция может
считаться токсичной и что с ней мы можем сделать - например... выяснить, что нам
выгоднее закрыть недельную корзину и освободить для торгов сторону, чем ждать
пока закроется."

ЧТО ЗДЕСЬ НОВОГО ПРОТИВ T-343. Катапульта по порогу (T-343, девять правил, пять
ног, 459 608 корзин) сравнивала ТОЛЬКО деньги самой корзины и проиграла на 4-5
ногах из 5 даже при нулевой цене исполнения. Но в том счёте отсутствовало
слагаемое: пока корзина висит, СТОРОНА НЕ ТОРГУЕТ. У стороны жива не больше
одной корзины (измерено на 366 901 корзине, пересечений ноль), значит висяк
блокирует сторону на всю свою жизнь. Здесь это слагаемое есть.

РЕШЕНИЕ, КОТОРОЕ СЧИТАЕТСЯ. В возрасте T корзину можно держать или закрыть:
    ДЕРЖАТЬ  -> получим её итог profit через (жизнь - T) часов;
    ЗАКРЫТЬ  -> получим её стоимость в момент T, и сторона свободна на
                (жизнь - T) часов, где заработает по своей обычной ставке.
Закрытие выгодно, когда
    стоимость(T) + ставка x (жизнь - T) x занятость  >  profit.

ТРИ РЕШЕНИЯ, КОТОРЫЕ ДЕЛАЮТ СЧЁТ ЧЕСТНЫМ, И КАЖДОЕ ОПЛАЧЕНО ОШИБКОЙ.

1. СТАВКА БЕЗУСЛОВНАЯ, А НЕ ПО КОРОТКИМ КОРЗИНАМ. Первая редакция этого прибора
   брала ставку по корзинам короче 48 часов - и завышала её ровно вдвое
   (AUDCAD buy: 0.3515 против безусловных 0.176). Замещающая корзина есть
   СЛУЧАЙНАЯ корзина из той же популяции, а не гарантированно быстрая: среди
   них будут и новые висяки. Ставка = весь доход стороны, делённый на все её
   занятые часы.
2. СТОИМОСТЬ В МОМЕНТ T БЕРЁТСЯ ИЗ ПОЧАСОВОЙ КРИВОЙ СТОРОНЫ, а не угадывается.
   Это законно ровно потому, что у стороны одна живая корзина: кривая стороны в
   эти часы И ЕСТЬ кривая этой корзины. Кривая несёт ЦЕНОВУЮ часть, поэтому к
   ней добавляется доля накопленного переноса.
3. ПЕРЕНОС ПРОРАСТАЕТ ПО ВРЕМЕНИ, и это НАМЕРЕННО КОНСЕРВАТИВНО. Весь перенос
   корзины восстанавливается вычитанием (profit минус ценовая часть на закрытии
   - способ T-353, сверенный с проводкой движка: на корзинах от трёх колен
   промах 0.005 на 37 корзин). Доля, начисленная к моменту T, берётся как T
   делить на жизнь. На самом деле лот растёт с глубиной, поэтому к раннему
   моменту начислено МЕНЬШЕ этой доли - то есть прибор ЗАВЫШАЕТ уже уплаченное
   и делает раннее закрытие ХУЖЕ, чем оно есть. Смещение против проверяемой
   гипотезы, а не в её пользу.

ГРАНИЦА, КОТОРУЮ НЕ СНЯТЬ НИЧЕМ, КРОМЕ ПРОГОНА: закрыв корзину раньше, мы меняем
траекторию. 20.09 измерено, что даже включение комиссии расходит след со второй
корзины окна. Освобождённая сторона НЕ повторит те же сделки. Прибор отвечает на
вопрос "стоит ли ставить прогон и с каким порогом", а не "сколько мы заработаем".

    python -X utf8 scripts/t361_toxic_exposure.py
    python -X utf8 scripts/t361_toxic_exposure.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
THRESHOLDS = (24.0, 48.0, 72.0, 168.0, 336.0, 720.0)


def cycles_of(card: dict) -> list:
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    return (tr.get("cycles") or (card.get("payload") or {}).get("cycles")
            or card.get("cycles") or [])


def curves_of(card: dict, side_key: str) -> tuple:
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    hc = (tr.get("hourly_curves") or (card.get("payload") or {}).get("hourly_curves") or {})
    cur = hc.get(side_key) or {}
    # THE SIDE'S VALUE IS floating_close, NOT floating_max (rv-shared-2 F05, dw-05).
    # floating_max is the BEST tick of the hour: reading it as "the value at T" and
    # as "the price part at close" made every hour its most optimistic tick and
    # biased the count TOWARDS closing (flat basket: -228 against -456 on close),
    # while the docstring promises the only bias runs against the hypothesis.
    # floating_close is the value at the END of the hour and hour_epoch labels the
    # hour's START (supervisor_worker hour_edges[:-1]), so each value is stamped at
    # hour_epoch + 3600: curve_at(t) then reads the last end-of-hour mark at or
    # before t - no look-ahead into the rest of the hour, and the reading just
    # before a close is not the post-close value of the close hour. No close series
    # means no curve (the judge defers), never a silent fallback to the best tick.
    ep = cur.get("hour_epoch") or []
    val = cur.get("floating_close") or []
    if not val:
        return [], []
    return [int(e) + 3600 for e in ep], val


def side_rows(cycles: list, want: int) -> list:
    import numpy as np
    out = []
    for c in cycles:
        if int(c.get("direction") or 0) != want:
            continue
        if not c.get("closed") or not c.get("close_time"):
            continue
        try:
            t0 = int(np.datetime64(str(c["open_time"])).astype("datetime64[s]").astype("int64"))
            t1 = int(np.datetime64(str(c["close_time"])).astype("datetime64[s]").astype("int64"))
        except Exception:
            continue
        h = float(c.get("lifetime_hours") or 0.0) or max(0.0, (t1 - t0) / 3600.0)
        out.append((t0, t1, h, float(c.get("profit") or 0.0), int(c.get("levels") or 0)))
    out.sort()
    return out


def overlap_hours(rows: list) -> float:
    """Часы, когда у стороны жили ДВЕ корзины разом. Инвариант не принимается на
    веру: если он ложен, вся постройка про захваченную сторону рушится."""
    ov = 0.0
    for i in range(1, len(rows)):
        if rows[i][0] < rows[i - 1][1]:
            ov += (rows[i - 1][1] - rows[i][0]) / 3600.0
    return ov


def curve_at(ep, val, t: int, back_hours: int = 72) -> float:
    """Стоимость стороны в момент t по почасовой кривой, С ОТКАТОМ НАЗАД.

    ОТКАТ НУЖЕН, И ВОТ ПОЧЕМУ. В час, когда рынок закрыт, у кривой значения нет
    (None): тиков не было, отмечать нечего. Но позиция в это время существует и
    стоит ровно столько, сколько на последней отметке. Первая редакция читала
    РОВНО тот час и отказывалась при None - и выбрасывала из счёта от 36 до 73
    процентов корзин, причём немонотонно по порогу: 113 отказов при пороге сутки
    и 136 при пороге двое, хотя корзин во втором случае меньше. Немонотонность и
    выдала дефект: отказы зависели не от корзины, а от того, в какой час попал
    зонд - то есть от выходных.

    Откат ограничен back_hours: если последняя отметка старше, это уже не
    "рынок закрыт на выходные", а дыра в данных, и отказ честнее догадки.
    """
    import numpy as np
    if not ep or not val:
        return float("nan")
    i = int(np.searchsorted(np.asarray(ep, dtype="int64"), t, side="right")) - 1
    if i < 0:
        return float("nan")
    lim = max(0, i - back_hours)
    while i >= lim:
        if i < len(val) and val[i] is not None:
            return float(val[i])
        i -= 1
    return float("nan")


def judge_side(rows: list, ep, val, thresholds=THRESHOLDS) -> dict:
    """По каждому порогу: что дало бы правило 'закрыть всё, что дожило до T'."""
    if not rows:
        return {}
    busy = sum(r[2] for r in rows)
    span = (max(r[1] for r in rows) - min(r[0] for r in rows)) / 3600.0
    total_p = sum(r[3] for r in rows)
    occ = (busy / span) if span > 0 else 1.0
    # ВИЛКА ДВУХ СТАВОК, И БЕЗ НЕЁ ЗНАК НЕ ПРОВЕРЕН.
    #   КОНСЕРВАТИВНАЯ - безусловная: весь доход стороны на все занятые часы.
    #     Замещающая корзина есть случайная корзина популяции. Но в этой ставке
    #     сидят и сами висяки, то есть она занижена ровно на то, что правило и
    #     чинит - счёт замкнут сам на себя и потому осторожен.
    #   ОПТИМИСТИЧНАЯ - по корзинам короче 48 часов: замещение считается
    #     нормально работающей корзиной. Это верхняя граница выгоды правила.
    # Истина между ними. Вывод годен, только если ЗНАК у обеих один.
    rate_lo = total_p / busy if busy > 0 else 0.0
    short = [r for r in rows if r[2] <= 48.0]
    sh_h = sum(r[2] for r in short)
    rate_hi = (sum(r[3] for r in short) / sh_h) if sh_h > 0 else rate_lo
    out = []
    for T in thresholds:
        hit = [r for r in rows if r[2] > T]
        n = kept = 0
        d_lo = d_hi = 0.0
        freed = 0.0
        for (t0, t1, h, p, lv) in hit:
            price_close = curve_at(ep, val, t1 - 1)
            price_T = curve_at(ep, val, t0 + int(T * 3600))
            if price_close != price_close or price_T != price_T:
                kept += 1
                continue
            carry_all = p - price_close           # способ T-353
            value_T = price_T + carry_all * (T / h if h > 0 else 0.0)
            base = value_T - p
            d_lo += base + rate_lo * (h - T) * occ
            d_hi += base + rate_hi * (h - T) * occ
            freed += (h - T)
            n += 1
        out.append((T, len(hit), n, kept, freed, d_lo, d_hi))
    return {"n": len(rows), "busy": busy, "span": span, "occ": occ,
            "rate": rate_lo, "rate_hi": rate_hi,
            "total_p": total_p, "overlap": overlap_hours(rows), "bands": out}


def render(rows: list) -> str:
    L = ["ТОКСИЧНАЯ ЭКСПОЗИЦИЯ: ЗАКРЫТЬ ВИСЯК И ОСВОБОДИТЬ СТОРОНУ - СЧЁТ", "",
         "Правило: закрыть корзину, дожившую до возраста T, и отдать сторону под",
         "новые сделки. Зачтено то, чего в T-343 не было: доход, который сторона",
         "принесёт за освободившиеся часы по своей БЕЗУСЛОВНОЙ ставке (весь доход",
         "стороны на все её занятые часы), помноженной на долю занятости.",
         ""]
    for sym, side, a in rows:
        if not a:
            continue
        L += ["=" * 76,
              "%s %s: корзин %d, окно %.0f ч, занято %.0f ч (%.0f%%), наложений %.1f ч"
              % (sym, side, a["n"], a["span"], a["busy"], 100.0 * a["occ"], a["overlap"]),
              "   ставка стороны: безусловная %+.4f, по коротким %+.4f на занятый час; "
              "итог за окно %+.0f" % (a["rate"], a["rate_hi"], a["total_p"]),
              "",
              "   порог   корзин  в счёте  без кривой  освобожд.ч   ВЫИГРЫШ осторожно   ВЫИГРЫШ оптимист.",
              "   ------------------------------------------------------------------------------------"]
        for T, hit, n, kept, freed, d_lo, d_hi in a["bands"]:
            if hit == 0:
                continue
            mark = "  ОБА ПЛЮС" if (d_lo > 0 and d_hi > 0) else ("  знак спорен" if d_hi > 0 else "")
            L.append("   %5.0f ч %7d %8d %11d %12.0f %19.0f %19.0f%s"
                     % (T, hit, n, kept, freed, d_lo, d_hi, mark))
        L.append("")
    # СВОДКА, РАДИ КОТОРОЙ ВСЁ И СЧИТАЛОСЬ: чем сильнее сторону съедают её же
    # висяки, тем выгоднее их закрывать. Признак - отношение ставки по коротким
    # корзинам к безусловной: он и ЕСТЬ мера того, какую долю заработка стороны
    # съедает пересиживание.
    sm = []
    for sym, side, a in rows:
        if not a or not a.get("bands"):
            continue
        ratio = (a["rate_hi"] / a["rate"]) if a["rate"] > 0 else float("inf")
        b24 = [b for b in a["bands"] if abs(b[0] - 24.0) < 1e-9]
        sm.append((ratio, b24[0][5] if b24 else 0.0, sym, side, a["total_p"]))
    sm.sort()
    if len(sm) >= 3:
        # AVERAGE ranks (rank_signal.spearman), never positional ones: the rows are pre-sorted by the ratio,
        # so ordinal ranks broke every tie in the gain column by the ratio's own order and a constant gain
        # column read rho +1.000 (rv-shared-2 F06, 30.09.2026). A constant column has no rank correlation.
        import rank_signal
        n = len(sm)
        xs, ys = [x[0] for x in sm], [x[1] for x in sm]
        rho = None if (len(set(xs)) < 2 or len(set(ys)) < 2) else rank_signal.spearman(xs, ys)
        L += ["=" * 76,
              "ГЛАВНОЕ: ЧЕМ СИЛЬНЕЕ СТОРОНУ СЪЕДАЮТ ЕЁ ЖЕ ВИСЯКИ, ТЕМ ВЫГОДНЕЕ ИХ ЗАКРЫВАТЬ",
              "",
              "Признак - отношение ставки по КОРОТКИМ корзинам к БЕЗУСЛОВНОЙ ставке стороны.",
              "Он и есть мера того, какую долю заработка стороны съедает пересиживание:",
              "отношение 1 значит, что висяков нет вовсе, отношение 40 - что сторона почти",
              "целиком занята ими.", "",
              "   символ  стор   во сколько съедают   выигрыш правила (сутки, осторожно)   итог стороны",
              "   ---------------------------------------------------------------------------------"]
        for ratio, d, sym, side, tot in sm:
            L.append("   %-7s %-5s %18.1f %36.0f %14.0f" % (sym, side, ratio, d, tot))
        L += ["",
              "   РАНГОВАЯ КОРРЕЛЯЦИЯ Спирмена между признаком и выигрышем: rho = %s"
              % (("%+.3f" % rho) if rho is not None
                 else "не определена (один из столбцов постоянен)"),
              "   на %d сторонах. Это МЕХАНИЗМ, а не совпадение: признак прямо измеряет ту" % n,
              "   часть заработка стороны, которую правило и возвращает.", "",
              "   ВНИМАНИЕ НА ПРИРОДУ ПРИЗНАКА: он посчитан по ДЕНЬГАМ окна, то есть",
              "   отбирать по нему сторону нельзя без предварительной проверки переносимости.",
              "   Но САМО ПРАВИЛО (закрыть в возрасте T) есть управление, а не отбор, и под",
              "   этот запрет не подпадает."]
    L += ["-" * 76,
          "ЧИТАТЬ ТАК. ВЫИГРЫШ ПРАВИЛА положителен - закрывать по этому возрасту",
          "выгоднее, чем ждать, ДАЖЕ с учётом того, что закрытие фиксирует убыток.",
          "Отрицателен - ждать выгоднее, и порог токсичности выше этой отметки или",
          "не существует вовсе.",
          "",
          "ГРАНИЦА КОРПУСА: это НЕ контрфакт, а его оценка. Закрыв корзину раньше, мы",
          "меняем траекторию - измерено 20.09, что даже включение комиссии расходит",
          "след со второй корзины окна. Освобождённая сторона не повторит те же",
          "сделки, и точную цифру даст только прогон. Прибор отвечает, стоит ли его",
          "ставить и с каким порогом.",
          "",
          "СМЕЩЕНИЕ НАЗВАНО И ОНО ПРОТИВ ГИПОТЕЗЫ: перенос к моменту T прорастает по",
          "времени, а на деле лот растёт с глубиной, значит к раннему моменту",
          "начислено меньше - прибор завышает уже уплаченное и делает раннее закрытие",
          "хуже, чем оно есть.",
          "",
          "ГРАНИЦА: карточка ОДНОГО чемпиона на одном окне по каждой ноге."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    bad = []
    H = 3600
    # 1. наложение видно, стык встык - нет
    if abs(overlap_hours([(0, 10 * H, 10.0, 1.0, 1), (5 * H, 20 * H, 15.0, 1.0, 1)]) - 5.0) > 1e-9:
        bad.append("наложение посчитано неверно")
    if overlap_hours([(0, 10 * H, 10.0, 1.0, 1), (10 * H, 20 * H, 10.0, 1.0, 1)]) != 0.0:
        bad.append("стык встык засчитан наложением")
    # 2. СТАВКА БЕЗУСЛОВНАЯ - та самая ошибка первой редакции. Длинная убыточная
    #    корзина ОБЯЗАНА входить в ставку, иначе замещение считается по одним
    #    победителям и правило выглядит выгодным на пустом месте.
    rows = [(0, 10 * H, 10.0, 100.0, 1), (10 * H, 1010 * H, 1000.0, -100.0, 9)]
    ep = [i * H for i in range(1100)]
    val = [0.0] * 1100
    a = judge_side(rows, ep, val, thresholds=(24.0,))
    want_rate = (100.0 - 100.0) / 1010.0
    if abs(a["rate"] - want_rate) > 1e-12:
        bad.append("ставка %s вместо безусловной %s - длинная корзина не учтена"
                   % (a["rate"], want_rate))
    # 3. дыра в кривой НЕ засчитывается как нулевая стоимость, а откладывается
    a2 = judge_side(rows, [0], [None], thresholds=(24.0,))
    T, hit, n, kept, freed, delta, _hi = a2["bands"][0]
    if not (hit == 1 and n == 0 and kept == 1 and delta == 0.0):
        bad.append("дыра в кривой не отложена: hit=%s n=%s kept=%s delta=%s"
                   % (hit, n, kept, delta))
    # 4. ЗНАК: корзина, которая кончает НУЛЁМ, а в момент T стоила БОЛЬШЕ нуля,
    #    обязана дать положительный выигрыш правила
    rows3 = [(0, 100 * H, 100.0, 0.0, 5)]
    ep3 = [i * H for i in range(200)]
    val3 = [50.0] * 200                    # ценовая часть всегда +50
    a3 = judge_side(rows3, ep3, val3, thresholds=(10.0,))
    if a3["bands"][0][5] <= 0:
        bad.append("корзина, стоившая в T больше своего итога, дала невыигрыш: %s"
                   % a3["bands"][0][5])
    # 4b. ОТКАТ ЧЕРЕЗ ЗАКРЫТЫЙ РЫНОК: дыра в один час не обязана рушить счёт,
    #     но дыра длиннее предела - обязана
    ep4 = [0, H, 2 * H, 3 * H]
    val4 = [7.0, None, None, 9.0]
    if curve_at(ep4, val4, 2 * H + 10) != 7.0:
        bad.append("откат через закрытый час не нашёл последнюю отметку")
    if curve_at(ep4, val4, 2 * H + 10, back_hours=1) == curve_at(ep4, val4, 2 * H + 10):
        bad.append("предел отката не действует - дыра любой длины заполняется")
    # 5. пустой вход не роняет ни счёт, ни печать
    if judge_side([], [], []) != {}:
        bad.append("пустая сторона не отдала пустоту")
    try:
        txt = render([("X", "buy", {})])
    except Exception as e:
        txt = ""
        bad.append("печать упала на пустой стороне: %s" % e)
    if txt and "ТОКСИЧНАЯ ЭКСПОЗИЦИЯ" not in txt:
        bad.append("печать вернула не отчёт")
    if bad:
        print("САМОПРОВЕРКА t361_toxic_exposure: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t361_toxic_exposure: OK (наложение, стык встык, ставка "
          "БЕЗУСЛОВНАЯ, дыра в кривой отложена, знак выигрыша, пустой вход)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", action="append")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T361_toxic_exposure.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    from champions import champion_card
    from python_bridge.catalog import cardfile
    out = []
    for sym in (a.symbol or list(LEGS)):
        card = cardfile.read_json(champion_card(sym))
        cyc = cycles_of(card)
        for side, want, key in (("buy", 1, "long"), ("sell", -1, "short")):
            ep, val = curves_of(card, key)
            out.append((sym, side, judge_side(side_rows(cyc, want), ep, val)))
    txt = render(out)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
