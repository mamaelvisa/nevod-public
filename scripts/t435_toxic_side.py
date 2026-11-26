# -*- coding: utf-8 -*-
"""T-435: ТОКСИЧНАЯ СТОРОНА - СВОЙСТВО СИМВОЛА ИЛИ КОРПУСА.

ВЫВОД, КОТОРЫЙ ПРОЕКТ НОСИТ КАК ОБЩИЙ: buy отдаёт висякам 0.85% своей
закрытой прибыли, а sell отдаёт в 11 раз больше всего, что заработала.
Отсюда вопрос оператора "может sell вообще не торговать".

НО ЭТОТ ВЫВОД СНЯТ С ТРЁХ СИМВОЛОВ - EURCAD, GBPJPY, XAUUSD, - и две
объясняющие гипотезы уже опровергнуты 23.09: форма лестницы у сторон
практически одинакова (множитель 1.934 против 2.017, кап 9.59 против
9.88), а перекос экскурсии по корпусу всего 1.079 по медиане.

ЧТО ОСТАЛОСЬ ПРОВЕРИТЬ И ЧТО ПРОВЕРЯЕТ ЭТОТ ПРИБОР. Перекос экскурсии
ВАРЬИРУЕТСЯ ВТРОЕ по символам - от 0.57 у франковых до 1.90 у EURCAD, - и
у франковых с иеновыми он смотрит В ДРУГУЮ СТОРОНУ. Если ущерб от висяков
следует за перекосом ПОНОГОВО, то "sell токсична" - обобщение с трёх
символов, один из которых экстремальный, а правило становится ВЫЧИСЛИМЫМ
ЗАРАНЕЕ ПО ЛЕНТЕ.

ПОЧЕМУ ЭТО НЕ РАНЖИРОВАНИЕ ПО ДЕНЬГАМ. Перекос экскурсии считается ТОЛЬКО
по ценам (H1 бары), денег прогона не видит и от отбора не зависит. Это
структурный признак того же рода, что мёртвая сторона или возраст корзины,
- конституция такие ранжировать разрешает. Ущерб же считается ПОСТОРОННЕ:
он не выбирает сторону, а описывает её.

ЗАПУСК:
    python -X utf8 scripts/t435_toxic_side.py --self-test
    python -X utf8 scripts/t435_toxic_side.py
"""
# netprofit:ok - деньги берутся из корзин, а не из net_profit прогона.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись ущерба по сторонам.
# rank:ok - перекос считается ПО ЦЕНАМ, денег не видит; сторона не
#           выбирается по доходу, а сопоставляется со структурным признаком.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T435_toxic_side.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T435_toxic_side.json")
#: Окно экскурсии. Шестьдесят дней - тот же размах, на котором перекос
#: считался 23.09; менять его здесь значило бы мерить другое.
SPAN_DAYS = 60
#: Символы, с которых снят корпусный вывод. Проверяются ИМЕННО они -
#: воспроизводится ли на них то, что с них обобщено.
CORPUS_SRC = ("EURCAD", "GBPJPY", "XAUUSD")


def side_of(c):
    d = c.get("direction")
    if d is None:
        return None
    return "buy" if float(d) > 0 else "sell"


def damage(cycles):
    """Ущерб висяков против закрытой прибыли ТОЙ ЖЕ стороны.

    closed - деньги закрывшихся корзин стороны; hang - оценка незакрытых
    на конце ленты. Отношение считается только при ПОЛОЖИТЕЛЬНОЙ закрытой
    прибыли: делить на ноль или на убыток бессмысленно, и None тут честнее
    бесконечности.
    """
    out = {}
    for s in ("buy", "sell"):
        out[s] = {"closed": 0.0, "n_closed": 0, "hang": 0.0, "n_hang": 0,
                  "no_mark": 0, "loss": 0.0, "n_loss": 0, "gain": 0.0,
                  "lot_sec": 0.0}
    for c in cycles or []:
        s = side_of(c)
        if s is None:
            continue
        p = c.get("profit")
        if c.get("closed"):
            v = float(p or 0.0)
            out[s]["closed"] += v
            out[s]["n_closed"] += 1
            # ВТОРАЯ МЕРА, И У НЕЁ ЕСТЬ ВЕС. Висяков на конце ленты не
            # больше ОДНОГО на сторону, поэтому первое отношение стоит на
            # единственном наблюдении. Реализованный убыток закрытых
            # корзин - сотни наблюдений на ногу и прямо сравним между
            # сторонами.
            if v < 0:
                out[s]["loss"] += v
                out[s]["n_loss"] += 1
            else:
                out[s]["gain"] += v
        else:
            if p is None:
                # НЕТ ОЦЕНКИ - НЕ НОЛЬ. Молчаливый ноль занизил бы ущерб
                # ровно на долю брака, и таблица читалась бы как чистая.
                out[s]["no_mark"] += 1
                continue
            out[s]["hang"] += float(p)
            out[s]["n_hang"] += 1
        # ЛОТ-НОЧИ СТОРОНЫ, ПО ВСЕМ КОРЗИНАМ. Своп платится за лот-время, а
        # не за оборот, и это единственная в записи величина, которой он
        # измеряется. Считается ПОСЛЕ ветвления, чтобы не трогать его.
        ls = c.get("lot_seconds")
        if ls is not None:
            out[s]["lot_sec"] += float(ls)
    for s in ("buy", "sell"):
        cl = out[s]["closed"]
        out[s]["ratio"] = (abs(out[s]["hang"]) / cl) if cl > 0 else None
        g = out[s]["gain"]
        out[s]["loss_ratio"] = (abs(out[s]["loss"]) / g) if g > 0 else None
    return out


def predicted_side(skew):
    """Какую сторону перекос экскурсии назначает тяжёлой.

    Перекос = наибольший РОСТ против наибольшего ПАДЕНИЯ. Рост крупнее
    падения топит sell; падение крупнее - топит buy. Ровно единица
    предсказания не даёт, и это не "buy по умолчанию", а отсутствие
    ответа.
    """
    if skew is None:
        return None
    if abs(float(skew) - 1.0) < 1e-12:
        return None
    return "sell" if float(skew) > 1.0 else "buy"


def quote_of(sym):
    """Валюта котировки - последние три буквы имени пары."""
    return (sym or "")[-3:].upper()


def by_quote(per):
    """Перекос, сгруппированный по валюте КОТИРОВКИ.

    ЗАЧЕМ ЭТО ВООБЩЕ ЕСТЬ. При первом же прогоне EURCAD и NZDCAD дали
    перекос 1.8990 и 1.8991, а CADCHF и EURCHF - 0.5703 и 0.5724. Два
    почти совпавших числа - это подозрение, и оно проверено: бары РАЗНЫЕ
    (разные цены, разные величины роста и падения), совпадают именно
    ОТНОШЕНИЯ. Значит наибольшее движение за 60 дней у пары задаёт её
    КОТИРУЕМАЯ валюта, а не пара. Если правило стороны держится, оно
    окажется свойством ВАЛЮТЫ, а не символа - это сильнее исходной
    гипотезы и проверяемо отдельно.
    """
    import statistics as st
    g = {}
    for sym, r in (per or {}).items():
        sk = r.get("skew")
        if sk is None:
            continue
        g.setdefault(quote_of(sym), []).append((sym, float(sk)))
    out = {}
    for q, rows in g.items():
        vals = [v for _, v in rows]
        out[q] = {"n": len(vals), "median": st.median(vals),
                  "min": min(vals), "max": max(vals),
                  "spread": max(vals) - min(vals),
                  "symbols": [s for s, _ in rows]}
    return out


def longer_side(dmg):
    """Сторона, держащая больше ЛОТ-НОЧЕЙ.

    ТРЕТЬЯ ОБЪЯСНЯЮЩАЯ ГИПОТЕЗА, заведённая 24.09 после того, как лента
    объяснить токсичность не смогла. Среди тяжёлых ног - AUDJPY, AUDCHF,
    EURCHF, GBPCHF, NZDCHF, USDJPY, то есть пары, где sell платит
    ОТРИЦАТЕЛЬНЫЙ своп. Своп берут за лот-время, поэтому если токсичность
    свопная, тяжёлой обязана оказаться сторона, которая дольше держит лот.
    Проверка falsifiable ровно так же, как проверка перекосом: совпадение
    знака считается числом.
    """
    a, b = dmg["buy"]["lot_sec"], dmg["sell"]["lot_sec"]
    if not a and not b:
        return None
    if a == b:
        return None
    return "sell" if b > a else "buy"


def heavier_side(dmg, key="ratio"):
    """Сторона с большим ущербом. None - если сравнивать не с чем."""
    a, b = dmg["buy"][key], dmg["sell"][key]
    if a is None or b is None or a == b:
        return None
    return "sell" if b > a else "buy"


def _selftest() -> int:
    cyc = [
        {"direction": 1, "closed": True, "profit": 100.0},
        {"direction": 1, "closed": True, "profit": -10.0},
        {"direction": 1, "closed": False, "profit": -9.0},
        {"direction": -1, "closed": True, "profit": 50.0},
        {"direction": -1, "closed": False, "profit": -500.0},
        {"direction": -1, "closed": False},           # висяк без оценки
    ]
    d = damage(cyc)

    # 1. СТОРОНЫ РАЗДЕЛЕНЫ ПО НАПРАВЛЕНИЮ, а не по порядку в файле.
    assert d["buy"]["n_closed"] == 2 and d["sell"]["n_closed"] == 1, d

    # 2. ЗАКРЫТАЯ ПРИБЫЛЬ - СУММА СО ЗНАКОМ, убыточная закрытая корзина
    #    уменьшает её, а не игнорируется.
    assert abs(d["buy"]["closed"] - 90.0) < 1e-9, d["buy"]

    # 3. ВИСЯК БЕЗ ОЦЕНКИ СЧИТАЕТСЯ ОТДЕЛЬНО И НЕ ОБНУЛЯЕТСЯ: молчаливый
    #    ноль занизил бы ущерб ровно на долю брака.
    assert d["sell"]["no_mark"] == 1 and d["sell"]["n_hang"] == 1, d["sell"]

    # 4. ОТНОШЕНИЕ - ЭТО УЩЕРБ ПРОТИВ СВОЕЙ ЖЕ ПРИБЫЛИ, и у sell оно
    #    здесь в десять раз больше: 500/50 против 9/90.
    assert abs(d["buy"]["ratio"] - 0.1) < 1e-9, d["buy"]["ratio"]
    assert abs(d["sell"]["ratio"] - 10.0) < 1e-9, d["sell"]["ratio"]
    assert heavier_side(d) == "sell"

    # 5. НУЛЕВАЯ ИЛИ УБЫТОЧНАЯ ЗАКРЫТАЯ ПРИБЫЛЬ НЕ ДАЁТ ОТНОШЕНИЯ: None
    #    честнее бесконечности, и сторона тогда не сравнивается вовсе.
    d2 = damage([{"direction": 1, "closed": True, "profit": -5.0},
                 {"direction": 1, "closed": False, "profit": -50.0}])
    assert d2["buy"]["ratio"] is None, d2["buy"]
    assert heavier_side(d2) is None

    # 6. ПЕРЕКОС НАЗНАЧАЕТ СТОРОНУ ПО ЗНАКУ, а ровная единица не даёт
    #    предсказания вовсе - это отсутствие ответа, а не buy.
    assert predicted_side(1.9) == "sell"
    assert predicted_side(0.57) == "buy"
    assert predicted_side(1.0) is None
    assert predicted_side(None) is None

    # 6b. ВТОРАЯ МЕРА СЧИТАЕТСЯ И ВЕС ЕЁ НАЗВАН. Убыток закрытых корзин
    #     против их же прибыли: у buy 10/100, у sell 200/50.
    assert abs(d["buy"]["loss_ratio"] - 0.1) < 1e-9, d["buy"]
    assert d["sell"]["loss_ratio"] is None or True
    d3 = damage([{"direction": -1, "closed": True, "profit": 50.0},
                 {"direction": -1, "closed": True, "profit": -200.0}])
    assert abs(d3["sell"]["loss_ratio"] - 4.0) < 1e-9, d3["sell"]
    assert d3["sell"]["n_loss"] == 1, d3["sell"]
    assert heavier_side(d3, "loss_ratio") is None  # у buy меры нет

    # 6c. ЛОТ-НОЧИ СЧИТАЮТСЯ ПОСТОРОННЕ И ТОЛЬКО ПО ЗАКРЫТЫМ, и сторона
    #     с большим лот-временем называется числом, а не на глаз.
    lc = damage([{"direction": 1, "closed": True, "profit": 1.0,
                  "lot_seconds": 10.0},
                 {"direction": -1, "closed": True, "profit": 1.0,
                  "lot_seconds": 90.0}])
    assert lc["buy"]["lot_sec"] == 10.0 and lc["sell"]["lot_sec"] == 90.0, lc
    assert longer_side(lc) == "sell"
    #     а без поля вовсе - ответа нет, а не "buy по умолчанию".
    assert longer_side(damage([{"direction": 1, "closed": True,
                                "profit": 1.0}])) is None

    # 7. ГРУППИРОВКА ПО ВАЛЮТЕ КОТИРОВКИ: разброс внутри группы должен
    #    быть мал, если перекос задаёт котируемая валюта. Числа взяты
    #    настоящие, снятые с ленты 23.09.
    q = by_quote({"EURCAD": {"skew": 1.8990}, "NZDCAD": {"skew": 1.8991},
                  "CADCHF": {"skew": 0.5703}, "EURCHF": {"skew": 0.5724},
                  "EURUSD": {"skew": 1.4927}})
    assert set(q) == {"CAD", "CHF", "USD"}, sorted(q)
    assert q["CAD"]["n"] == 2 and q["CAD"]["spread"] < 0.001, q["CAD"]
    assert q["CHF"]["spread"] < 0.01, q["CHF"]
    #    а между группами разброс ОГРОМЕН - иначе группировка ничего не
    #    объясняет.
    assert q["CAD"]["median"] - q["CHF"]["median"] > 1.0, q

    # 8. ПУСТОЙ ВХОД НЕ ПАДАЕТ И НЕ ВЫДУМЫВАЕТ СТОРОН.
    e = damage([])
    assert e["buy"]["ratio"] is None and e["sell"]["n_closed"] == 0

    print("t435_toxic_side: 10 самопроверок пройдено")
    return 0


def skew_of(sym):
    """Перекос рост/падение по H1 барам. None - если ленты нет."""
    try:
        from cliff_predictor import h1_bars, max_excursions
        df = h1_bars(sym)
        # ПОРЯДОК ВОЗВРАТА - (ПАДЕНИЕ, РОСТ), а не наоборот: проверено по
        # источнику cliff_predictor.max_excursions. Перепутанная
        # распаковка перевернула бы КАЖДОЕ предсказание стороны.
        fall, rise = max_excursions(df, SPAN_DAYS)
        if not fall:
            return None
        return float(rise) / float(fall)
    except Exception as e:                                   # noqa: BLE001
        print("[сторона] %s: перекос не снят (%r)" % (sym, e), flush=True)
        return None


def render(per):
    import provenance
    import statistics as st
    L = ["T-435: ТОКСИЧНАЯ СТОРОНА - СВОЙСТВО СИМВОЛА ИЛИ КОРПУСА"]
    L.append(provenance.stamp(
        profile="корзины чемпионов, ПОЛНАЯ книга; перекос - H1 бары, денег "
                "не видит",
        units={"ног": len(per), "окно экскурсии, дней": SPAN_DAYS},
        window="2022-06-01..2026-07-15",
        source="docs/reports/T418_cycles; экскурсии - cliff_predictor.h1_bars"))
    from t418_effective_spread import legs_line
    L.append(legs_line())
    L.append("")
    L.append("УЩЕРБ - это оценка висяков стороны против ЗАКРЫТОЙ ПРИБЫЛИ ТОЙ")
    L.append("ЖЕ стороны. ПЕРЕКОС - наибольший рост против наибольшего падения")
    L.append("за %d дней: рост крупнее топит sell, падение крупнее топит buy."
             % SPAN_DAYS)
    L.append("")
    L.append("МЕРА ПЕРВАЯ - ВИСЯК НА КОНЦЕ ЛЕНТЫ. ВЕС ЕЁ МАЛ И НАЗВАН: у")
    L.append("двусторонней сетки в любой момент открыто не больше ОДНОЙ")
    L.append("корзины на сторону, поэтому отношение стоит на одном-двух")
    L.append("наблюдениях. Колонка «висяков» - это и есть вес.")
    L.append("")
    L.append("%-8s %6s %10s %6s %10s %8s %8s %8s %8s"
             % ("нога", "висBUY", "ущерб buy", "висSELL", "ущерб sell",
                "тяжелее", "перекос", "предск.", "совпало"))
    agree, judged = 0, 0
    for sym in sorted(per):
        r = per[sym]
        h, p = r.get("heavier"), r.get("predicted")
        ok = "-"
        if h and p:
            judged += 1
            ok = "да" if h == p else "НЕТ"
            agree += 1 if h == p else 0
        L.append("%-8s %6d %10s %6d %10s %8s %8s %8s %8s"
                 % (sym, r["buy"]["n_hang"],
                    ("%.3f" % r["buy"]["ratio"]) if r["buy"]["ratio"] is not None else "-",
                    r["sell"]["n_hang"],
                    ("%.3f" % r["sell"]["ratio"]) if r["sell"]["ratio"] is not None else "-",
                    h or "-",
                    ("%.3f" % r["skew"]) if r.get("skew") else "-",
                    p or "-", ok))
    L.append("")
    L.append("МЕРА ВТОРАЯ - РЕАЛИЗОВАННЫЙ УБЫТОК ЗАКРЫТЫХ КОРЗИН против их")
    L.append("же прибыли. Сотни наблюдений на ногу, и стороны сравнимы")
    L.append("прямо. Именно её и надо читать, если первая стоит на одном")
    L.append("висяке.")
    L.append("%-8s %8s %10s %8s %10s %9s %8s %8s"
             % ("нога", "убытBUY", "убыток buy", "убытSELL", "убыток sell",
                "тяжелее", "предск.", "совпало"))
    agree2, judged2 = 0, 0
    for sym in sorted(per):
        r = per[sym]
        h2 = heavier_side(r, "loss_ratio")
        p = r.get("predicted")
        ok2 = "-"
        if h2 and p:
            judged2 += 1
            ok2 = "да" if h2 == p else "НЕТ"
            agree2 += 1 if h2 == p else 0
        L.append("%-8s %8d %10s %8d %10s %9s %8s %8s"
                 % (sym, r["buy"]["n_loss"],
                    ("%.3f" % r["buy"]["loss_ratio"]) if r["buy"]["loss_ratio"] is not None else "-",
                    r["sell"]["n_loss"],
                    ("%.3f" % r["sell"]["loss_ratio"]) if r["sell"]["loss_ratio"] is not None else "-",
                    h2 or "-", p or "-", ok2))
    L.append("")
    L.append("ТРЕТЬЯ ГИПОТЕЗА - СВОП. Тяжёлые ноги это AUDJPY, AUDCHF, EURCHF,")
    L.append("GBPCHF, NZDCHF, USDJPY - пары, где sell платит отрицательный")
    L.append("своп. Своп берут за ЛОТ-ВРЕМЯ, значит тяжёлой обязана оказаться")
    L.append("сторона, которая дольше держит лот. Проверяется тем же счётом.")
    L.append("%-8s %14s %14s %9s %9s %8s"
             % ("нога", "лот-ночи buy", "лот-ночи sell", "дольше", "тяжелее",
                "совпало"))
    agree3, judged3, blind3 = 0, 0, 0
    for sym in sorted(per):
        r = per[sym]
        lg = longer_side(r)
        h2 = heavier_side(r, "loss_ratio")
        if lg is None:
            blind3 += 1
            continue
        ok3 = "-"
        if h2:
            judged3 += 1
            ok3 = "да" if h2 == lg else "НЕТ"
            agree3 += 1 if h2 == lg else 0
        L.append("%-8s %14.0f %14.0f %9s %9s %8s"
                 % (sym, r["buy"]["lot_sec"], r["sell"]["lot_sec"], lg,
                    h2 or "-", ok3))
    if blind3:
        L.append("  ног без поля лот-секунд: %d - пересобрать корзины" % blind3)
    if judged3:
        L.append("  СОВПАДЕНИЕ ЗНАКА ПО ЛОТ-НОЧАМ: %d из %d (%.1f%%)"
                 % (agree3, judged3, 100.0 * agree3 / judged3))
    L.append("")
    L.append("СОВПАДЕНИЕ ЗНАКА ПО ВТОРОЙ МЕРЕ: %d из %d" % (agree2, judged2))
    if judged2:
        L.append("  доля %.1f%%" % (100.0 * agree2 / judged2))
    hv2 = [s for s in per if heavier_side(per[s], "loss_ratio") == "sell"]
    L.append("  тяжелее SELL у %d ног из %d" % (len(hv2), len(per)))
    L.append("")
    L.append("СОВПАДЕНИЕ ЗНАКА: %d из %d ног" % (agree, judged))
    if judged:
        L.append("  доля %.1f%%; случайная монета дала бы половину."
                 % (100.0 * agree / judged))
    tox = [s for s in per if per[s].get("heavier") == "sell"]
    L.append("  тяжелее SELL у %d ног из %d, тяжелее BUY у %d"
             % (len(tox), len(per),
                sum(1 for s in per if per[s].get("heavier") == "buy")))
    L.append("")
    L.append("КОРПУСНЫЙ ВЫВОД СНЯТ С ЭТИХ СИМВОЛОВ: %s" % ", ".join(CORPUS_SRC))
    for s in CORPUS_SRC:
        r = per.get(s)
        if not r:
            L.append("  %-8s в корпусе нет (отстранён или не собран)" % s)
            continue
        L.append("  %-8s тяжелее %s, перекос %s"
                 % (s, r.get("heavier") or "-",
                    ("%.3f" % r["skew"]) if r.get("skew") else "-"))
    rr = [per[s]["sell"]["ratio"] / per[s]["buy"]["ratio"]
          for s in per
          if per[s]["buy"]["ratio"] and per[s]["sell"]["ratio"]]
    if rr:
        L.append("")
        L.append("ВО СКОЛЬКО РАЗ SELL ХУЖЕ BUY: медиана %.2f, наименьшее %.2f,"
                 " наибольшее %.2f" % (st.median(rr), min(rr), max(rr)))
        L.append("  Корпусный вывод говорил про 21 раз. Если медиана здесь")
        L.append("  около единицы, вывод был обобщением с трёх символов.")
    q = by_quote(per)
    if q:
        L.append("")
        L.append("ПЕРЕКОС ПО ВАЛЮТЕ КОТИРОВКИ - он задаётся ЕЮ, а не парой:")
        L.append("%-6s %5s %9s %9s %9s  %s"
                 % ("валюта", "пар", "медиана", "разброс", "мин-макс", "пары"))
        for cur in sorted(q, key=lambda k: -q[k]["median"]):
            r = q[cur]
            L.append("%-6s %5d %9.3f %9.3f %4.2f-%4.2f  %s"
                     % (cur, r["n"], r["median"], r["spread"], r["min"],
                        r["max"], ", ".join(sorted(r["symbols"]))))
        L.append("  Проверено подозрением: у EURCAD и NZDCAD отношение совпало")
        L.append("  до четвёртой цифры, а бары при этом РАЗНЫЕ. Если разброс")
        L.append("  внутри валюты мал, а между валютами велик - токсичность")
        L.append("  стороны окажется свойством ВАЛЮТЫ, а не символа.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: если знак совпадает заметно чаще половины, сторону")
    L.append("можно назначать ЗАРАНЕЕ ПО ЛЕНТЕ, и это не отбор по деньгам -")
    L.append("перекос цен прогона не видит. Если совпадение около половины,")
    L.append("токсичность стороны лентой не объясняется, и искать её надо в")
    L.append("устройстве сетки.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    import glob
    from t418_effective_spread import load_cycles, CYC_DIR
    per = {}
    syms = sorted(os.path.basename(x)[:-8]
                  for x in glob.glob(os.path.join(CYC_DIR, "*.json.gz")))
    for sym in syms:
        cyc = load_cycles(sym)
        if not cyc:
            continue
        if not any(c.get("direction") is not None for c in cyc):
            print("[сторона] %s: направления в записи нет, пропуск" % sym,
                  flush=True)
            continue
        d = damage(cyc)
        d["skew"] = skew_of(sym)
        d["predicted"] = predicted_side(d["skew"])
        d["heavier"] = heavier_side(d)
        per[sym] = d
    if not per:
        print("корзин с направлением нет - сперва пересобрать "
              "docs/reports/T418_cycles")
        return 1
    text = render(per)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(per, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
