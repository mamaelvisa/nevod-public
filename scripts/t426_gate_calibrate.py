# -*- coding: utf-8 -*-
"""T-426, ШАГ 2: ВОРОТА ВОЛАТИЛЬНОСТИ В КВАНТИЛЯХ, А НЕ В ПИПСАХ.

ЧТО ИЗМЕРЕНО ШАГОМ 1. vol_candle_max_size = 15 пипсов стоит у ВСЕХ 22
чемпионов и ни разу не калибровался. Перепись минут показала, что этот
единственный порог означает у разных символов события РАЗНОЙ РЕДКОСТИ:
доля минут выше 15 пипсов идёт от 0.0193% у CADCHF до 0.8977% у EURNZD -
в 46 раз. То есть у одной ноги ворота срабатывают раз в неделю, у другой
раз в квартал, и это не решение, а случайность наследования.

ЧТО СЧИТАЕТСЯ ЗДЕСЬ. Порог, выраженный КВАНТИЛЬЮ собственного распределения
символа, и обратный перевод в пипсы. Ни одного прогона: только перепись.

КАКУЮ КВАНТИЛЬ БРАТЬ - ЭТО САМО ПО СЕБЕ РУЧКА, И ОНА ВЫБИРАЕТСЯ ЧЕСТНО.
Взять "ту, что лучше по деньгам" значило бы оптимизировать порог по окну и
попасть ровно под запрет конституции на отбор по шуму. Поэтому точек
отсчёта ДВЕ, и обе заданы свойством корпуса, а не результатом:

ОТКАТ - 60 СЕКУНД, А НЕ 60 МИНУТ (поправка 23.09, см. константу ниже).

  МЕДИАННАЯ     - квантиль, которой 15 пипсов приходятся медианному
                  символу. Выравнивает редкость, НО режет общий объём пауз
                  на 43%: распределение скошено, и две самые дёрганые ноги
                  (EURNZD, GBPAUD) дают 56% всех сработок портфеля.
  РАВНООБЪЁМНАЯ - квантиль, при которой СУММА сработок по портфелю
                  остаётся нынешней (-1%). Меняет ТОЛЬКО распределение
                  между ногами.

ПОЧЕМУ ОБЕ, А НЕ ОДНА. Первая версия этого прибора несла только медианную
точку и заявляла, что "общий объём пауз почти не меняется" - числами под
той же строкой это опровергалось (9135 против 5224). Одна рука меняла ДВА
условия разом, и разницу в прогоне нельзя было бы приписать ни одному.
Судить надо по равнообъёмной; медианная идёт второй рукой.

ЧТО ЭТО НЕ ДЕЛАЕТ. Не утверждает, что ворота полезны. Полезность ворот
(любых) не измерена вовсе - это отдельный прогон, и он записан задачей.
Здесь только ответ на вопрос "если ворота держать, то на каком уровне у
каждого символа они означают одно и то же".

ЗАПУСК:
    python -X utf8 scripts/t426_gate_calibrate.py --self-test
    python -X utf8 scripts/t426_gate_calibrate.py
"""
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись порогов по символам, не вердикт рук.
# netprofit:ok - о доходе не судит вовсе, прогонов нет.
# rank:ok - ранжирования нет: символы не отбираются, строки сортируются.
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

MIN_DIR = os.path.join(ROOT, "docs", "reports", "T426_minutes")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T426_gate_calibrate.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T426_gate_calibrate.json")
GATE_PIPS = 15.0
#: Откат ворот В СЕКУНДАХ - ровно то, что стоит в конфиге всех 21
#: чемпиона (vol_stop_trade_timing = 60). Вторая половина той же ручки,
#: тоже ни разу не калибровавшаяся.
#:
#: ПОПРАВКА 23.09, И ОНА ДОРОГАЯ. Первая редакция держала здесь 60 МИНУТ,
#: взятых из докстринга соседнего скрипта вместо словаря полей, где единица
#: названа прямо: "На сколько СЕКУНД взводится запрет". Ошибка завысила
#: долю запертого времени примерно в двадцать раз (GBPNZD 21.98% вместо
#: 1.11%) и успела уехать в опубликованный вывод. Класс известен и записан
#: в конституции: утверждать по ИСТОЧНИКУ, а не по памяти.
GATE_PAUSE_SEC = 60
GATE_PAUSE_MIN = GATE_PAUSE_SEC / 60.0


def share_above(vals, thr):
    """Доля значений строго выше порога. Это и есть 'редкость события'."""
    import numpy as np
    a = np.asarray(vals, dtype=float)
    if not a.size:
        return None
    return float((a > thr).mean())


def pips_at_share(vals, share):
    """Порог в пипсах, дающий заданную долю минут выше него.

    Обратная к share_above. Квантиль берётся как (1 - доля): доля 0.001
    означает порог, выше которого лежит одна минута из тысячи.
    """
    import numpy as np
    a = np.asarray(vals, dtype=float)
    if not a.size or not (0.0 < share < 1.0):
        return None
    return float(np.quantile(a, 1.0 - share))


def locked_share(minutes_i64, ranges, thr, pause_min=None):
    """Доля минут ленты, в которые торговля ЗАПЕРТА воротами.

    ЗАЧЕМ ЭТО, А НЕ ЧИСЛО СРАБОТОК. Сработка взводит запрет на
    vol_stop_trade_timing секунд, и запреты НАЛЕЗАЮТ друг на друга: в шторм
    ворота перевзводятся каждую минуту. Сумма "сработки умножить на откат"
    поэтому завышает, иногда в разы, и ответить можно только объединением
    интервалов по реальной шкале минут ленты.

    Интервал берётся ПО ВРЕМЕНИ, а не по числу строк: в ленте есть дыры
    (выходные, праздники), и отсчёт шестидесяти СТРОК вместо шестидесяти
    МИНУТ протащил бы запрет через выходные.
    """
    import numpy as np
    pause = pause_min if pause_min is not None else GATE_PAUSE_MIN
    m = np.asarray(minutes_i64, dtype="int64")
    r = np.asarray(ranges, dtype=float)
    if not m.size:
        return None
    fire = m[r > thr]
    if not fire.size:
        return 0.0
    lo = np.searchsorted(m, fire, side="left")
    hi = np.searchsorted(m, fire + pause, side="left")
    locked = np.zeros(m.size, dtype=bool)
    for a_, b_ in zip(lo, hi):
        locked[a_:b_] = True
    return float(locked.mean())


def per_year(share, minutes, window_years):
    """Сколько раз в год минута пересекает порог. Доля сама по себе ничего
    не говорит оператору - сработки в год говорят."""
    if share is None or not window_years:
        return None
    return share * minutes / window_years


def _selftest() -> int:
    import numpy as np

    # 1. ДОЛЯ И ПОРОГ - ОБРАТНЫЕ ДРУГ ДРУГУ. Если прибор не умеет вернуться
    #    в ту же точку, вся калибровка бессмысленна.
    a = np.arange(1.0, 1001.0)          # 1..1000 равномерно
    sh = share_above(a, 900.0)
    assert abs(sh - 0.1) < 1e-9, sh
    back = pips_at_share(a, 0.1)
    assert abs(back - 900.0) < 1.5, back

    # 2. ОДИН ПОРОГ НА ДВУХ РАЗНЫХ РАСПРЕДЕЛЕНИЯХ ДАЁТ РАЗНУЮ РЕДКОСТЬ -
    #    это ровно измеряемый дефект, и прибор обязан его показывать.
    tight = np.arange(1.0, 101.0)       # узкий символ
    wide = np.arange(1.0, 1001.0)       # широкий
    assert share_above(tight, 90.0) < share_above(wide, 90.0)

    # 3. РАВНАЯ КВАНТИЛЬ ДАЁТ РАВНУЮ РЕДКОСТЬ НА ОБОИХ - это и есть цель.
    t_thr = pips_at_share(tight, 0.05)
    w_thr = pips_at_share(wide, 0.05)
    assert abs(share_above(tight, t_thr) - share_above(wide, w_thr)) < 0.01
    assert t_thr < w_thr                # и пороги при этом РАЗНЫЕ

    # 4. СРАБОТКИ В ГОД СЧИТАЮТСЯ ОТ ЧИСЛА МИНУТ, а не от доли: доля 0.1%
    #    на миллионе минут и на тысяче - разные события.
    assert abs(per_year(0.001, 1_000_000, 4.0) - 250.0) < 1e-9
    assert per_year(None, 10, 4.0) is None
    assert per_year(0.1, 10, 0) is None

    # 5. РАВНООБЪЁМНАЯ ДОЛЯ ОБЯЗАНА ВОСПРОИЗВОДИТЬ НЫНЕШНЮЮ СУММУ СРАБОТОК.
    #    Иначе "объём пауз сохранён" - слова, а не свойство прибора.
    two = [{"minutes": 1000, "share_now": 0.01},
           {"minutes": 3000, "share_now": 0.05}]
    v = volume_neutral_share(two)
    now = sum(r["share_now"] * r["minutes"] for r in two)
    after = v * sum(r["minutes"] for r in two)
    assert abs(now - after) < 1e-9, (now, after)
    assert volume_neutral_share([]) is None

    # 5b. ЕДИНИЦА ОТКАТА - СЕКУНДЫ, И ЭТО НЕ ПРИДИРКА. Перепутанные минуты
    #     завысили долю запертого времени в двадцать раз и уехали в
    #     опубликованный вывод (23.09). Константа обязана совпадать с тем,
    #     что стоит у чемпионов в конфиге.
    assert GATE_PAUSE_SEC == 60
    assert abs(GATE_PAUSE_MIN - 1.0) < 1e-12

    # 6. НАЛЕЗАЮЩИЕ ЗАПРЕТЫ СЧИТАЮТСЯ ОДИН РАЗ. Две сработки подряд при
    #    откате 60 минут запирают 61 минуту, а не 120: умножение сработок
    #    на откат завышает, и в шторм - в разы.
    mm = np.arange(0, 200, dtype="int64")          # 200 минут подряд
    rr = np.zeros(200)
    rr[10] = 99.0
    rr[11] = 99.0
    got = locked_share(mm, rr, 15.0, pause_min=60)
    assert abs(got - 61.0 / 200.0) < 1e-9, got

    # 7. ЗАПРЕТ МЕРИТСЯ ВРЕМЕНЕМ, А НЕ СТРОКАМИ: дыра в ленте (выходные) не
    #    должна протаскивать запрет сквозь неё.
    mm2 = np.array([0, 1, 2, 10000, 10001], dtype="int64")
    rr2 = np.array([99.0, 0.0, 0.0, 0.0, 0.0])
    g2 = locked_share(mm2, rr2, 15.0, pause_min=60)
    assert abs(g2 - 3.0 / 5.0) < 1e-9, g2

    # 8. НИ ОДНОЙ СРАБОТКИ - РОВНО НОЛЬ, а не None: это измеренный факт.
    assert locked_share(mm, np.zeros(200), 15.0, pause_min=60) == 0.0
    assert locked_share([], [], 15.0) is None

    # 9. ПУСТОЕ И БЕССМЫСЛЕННОЕ НЕ РОНЯЕТ И НЕ ВЫДУМЫВАЕТ ЧИСЛО.
    assert share_above([], 1.0) is None
    assert pips_at_share([], 0.1) is None
    assert pips_at_share([1.0, 2.0], 0.0) is None
    assert pips_at_share([1.0, 2.0], 1.0) is None

    print("t426_gate_calibrate: 10 самопроверок пройдено")
    return 0


def rows(min_dir=MIN_DIR):
    import glob
    import pandas as pd
    out = []
    for p in sorted(glob.glob(os.path.join(min_dir, "*.parquet"))):
        sym = os.path.basename(p)[:-8]
        fr = pd.read_parquet(p, columns=["minute", "range"])
        r = fr["range"].values
        mm = fr["minute"].values.astype("datetime64[m]").astype("int64")
        out.append({"symbol": sym, "minutes": int(len(r)), "vals": r,
                    "mins": mm})
    return out


def volume_neutral_share(rs):
    """Доля, при которой СУММА сработок по портфелю равна нынешней.

    ЗАЧЕМ ОТДЕЛЬНО ОТ МЕДИАНЫ. Медианная точка выравнивает редкость, но
    суммарный объём пауз при этом падает: распределение долей скошено, и
    две ноги дают львиную долю всех сработок. Без этой второй точки
    "выровняли редкость" нельзя отличить от "стали тормозить реже", а это
    два разных изменения с двумя разными последствиями.
    """
    tot = 0.0
    mins = 0
    for r in rs:
        if r.get("share_now") is None:
            continue
        tot += r["share_now"] * r["minutes"]
        mins += r["minutes"]
    if not mins:
        return None
    return tot / mins


def calibrate(rs):
    """Две точки отсчёта и пороги каждого символа под каждую."""
    import statistics as st
    shares = []
    for r in rs:
        r["share_now"] = share_above(r["vals"], GATE_PIPS)
        if r["share_now"] is not None:
            shares.append(r["share_now"])
    if not shares:
        return None, None
    target = st.median(shares)
    vol = volume_neutral_share(rs)
    for r in rs:
        r["pips_eq"] = pips_at_share(r["vals"], target)
        r["share_eq"] = (share_above(r["vals"], r["pips_eq"])
                         if r["pips_eq"] else None)
        r["pips_vol"] = pips_at_share(r["vals"], vol) if vol else None
        r["share_vol"] = (share_above(r["vals"], r["pips_vol"])
                          if r["pips_vol"] else None)
        if r.get("mins") is not None:
            r["locked_now"] = locked_share(r["mins"], r["vals"], GATE_PIPS)
            if r.get("pips_vol"):
                r["locked_vol"] = locked_share(r["mins"], r["vals"],
                                               r["pips_vol"])
    return target, vol


def render(rs, target, vol, years=4.12):
    import provenance
    L = ["T-426: ВОРОТА ВОЛАТИЛЬНОСТИ - ОДИН ПОРОГ ОЗНАЧАЕТ РАЗНОЕ У РАЗНЫХ НОГ"]
    L.append(provenance.stamp(
        profile="перепись минут T-426, прогонов нет",
        units={"ног": len(rs), "порог сейчас, пипсов": GATE_PIPS,
               "откат, секунд": GATE_PAUSE_SEC},
        window="2022-06-01..2026-07-15",
        source="docs/reports/T426_minutes/*.parquet"))
    L.append("")
    L.append("ДВЕ ТОЧКИ ОТСЧЁТА, И НИ ОДНА НЕ ПОДОБРАНА ПО ДЕНЬГАМ:")
    L.append("  МЕДИАННАЯ     доля %.5f%% - то, чем 15 пипсов приходятся"
             % (100.0 * target))
    L.append("                МЕДИАННОМУ символу корпуса;")
    L.append("  РАВНООБЪЁМНАЯ доля %.5f%% - та, при которой СУММА сработок"
             % (100.0 * vol))
    L.append("                по портфелю остаётся нынешней.")
    L.append("Подбор порога по окну был бы отбором по шуму и запрещён.")
    L.append("")
    L.append("%-8s %9s %10s %9s %9s %10s %10s"
             % ("символ", "сейчас,%", "сработ/г", "ЗАПЕРТО%", "мед.пипс",
                "равн.пипс", "заперто%"))
    for r in sorted(rs, key=lambda z: -(z.get("share_now") or 0)):
        if r.get("share_now") is None or r.get("pips_eq") is None:
            continue
        L.append("%-8s %9.4f %10.0f %9.2f %9.2f %10.2f %10.2f"
                 % (r["symbol"], 100.0 * r["share_now"],
                    per_year(r["share_now"], r["minutes"], years),
                    100.0 * (r.get("locked_now") or 0.0),
                    r["pips_eq"],
                    r["pips_vol"] or float("nan"),
                    100.0 * (r.get("locked_vol") or 0.0)))
    ok = [r for r in rs if r.get("share_now")]
    if ok:
        lo = min(r["share_now"] for r in ok)
        hi = max(r["share_now"] for r in ok)
        L.append("")
        L.append("РАЗБРОС РЕДКОСТИ ПРИ НЫНЕШНИХ ВОРОТАХ: в %.0f раз "
                 "(%.4f%% .. %.4f%%)" % (hi / lo if lo else float("nan"),
                                         100 * lo, 100 * hi))
        tot_now = sum(per_year(r["share_now"], r["minutes"], years) for r in ok)
        tot_eq = sum(per_year(r["share_eq"], r["minutes"], years)
                     for r in ok if r.get("share_eq"))
        tot_vol = sum(per_year(r["share_vol"], r["minutes"], years)
                      for r in ok if r.get("share_vol"))
        L.append("СРАБОТОК В ГОД ПО ПОРТФЕЛЮ: сейчас %.0f, по медианной точке "
                 "%.0f (%+.0f%%)," % (tot_now, tot_eq,
                                      100.0 * (tot_eq / tot_now - 1.0)
                                      if tot_now else float("nan")))
        L.append("по равнообъёмной %.0f (%+.0f%%)."
                 % (tot_vol, 100.0 * (tot_vol / tot_now - 1.0)
                    if tot_now else float("nan")))
        L.append("ЧИТАТЬ ЭТУ ПАРУ ТАК: медианная точка выравнивает редкость И")
        L.append("режет общий объём пауз - два изменения разом, и если прогон")
        L.append("покажет разницу, будет непонятно, какое из них сработало.")
        L.append("Равнообъёмная меняет ТОЛЬКО распределение, и судить надо по")
        L.append("ней; медианная идёт второй рукой, чтобы отделить одно от")
        L.append("другого.")
        top = sorted(ok, key=lambda z: -z["share_now"])[:2]
        part = sum(per_year(r["share_now"], r["minutes"], years) for r in top)
        L.append("ПОЧЕМУ СУММА ВООБЩЕ ПАДАЕТ: две самые дёрганые ноги (%s) дают"
                 % ", ".join(r["symbol"] for r in top))
        L.append("%.0f%% всех нынешних сработок портфеля."
                 % (100.0 * part / tot_now if tot_now else float("nan")))
    lk = [r for r in rs if r.get("locked_now") is not None]
    if lk:
        worst = sorted(lk, key=lambda z: -z["locked_now"])[:2]
        L.append("")
        L.append("ГЛАВНОЕ ЧИСЛО ЭТОЙ ТАБЛИЦЫ - НЕ ПОРОГ, А ДОЛЯ ЗАПЕРТОГО")
        L.append("ВРЕМЕНИ. Откат %d секунд, запреты НАЛЕЗАЮТ друг на друга,"
                 % GATE_PAUSE_SEC)
        L.append("и посчитано объединением интервалов, а не умножением.")
        L.append("Хуже всех: %s."
                 % ", ".join("%s %.1f%%" % (r["symbol"], 100 * r["locked_now"])
                             for r in worst))
        L.append("Средняя нога заперта %.2f%% времени, тишайшая %.2f%%."
                 % (100 * sum(r["locked_now"] for r in lk) / len(lk),
                    100 * min(r["locked_now"] for r in lk)))
    L.append("")
    L.append("ЧТО ЗДЕСЬ НЕ СКАЗАНО: полезны ли ворота ВООБЩЕ. Это не измерено")
    L.append("ни разу, ни на одном пороге, и требует парного прогона.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    rs = rows()
    if not rs:
        print("переписи минут нет - сперва t426_minute_census.py --build")
        return 1
    target, vol = calibrate(rs)
    text = render(rs, target, vol)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"target_share": target, "volume_neutral_share": vol,
                   "rows": [{k: v for k, v in r.items()
                             if k not in ("vals", "mins")}
                            for r in rs]}, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
