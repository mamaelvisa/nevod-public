# -*- coding: utf-8 -*-
"""T-429: ОТКРЫТИЕ НЕДЕЛИ - ТАМ ЛИ НАБИРАЕТСЯ ПРОСАДКА.

ОТКУДА ВОПРОС. Оба худших эпизода корпуса - понедельники, и оба следуют за
выходными, в которые рынок переваривал УЖЕ ИЗВЕСТНОЕ событие: мини-бюджет
Квартенга объявлен в пятницу 23.09.2022, обвал фунта в понедельник 26-го;
Банк Японии поднял ставку 31.07.2024, слабая занятость США вышла 02.08,
обвал 05.08 - снова понедельник. Проект ловил это и сбоку: при сдвиге на
календарный день выпадали все понедельники (390 из 487 на лаге 1).

ПОЧЕМУ ЭТО МОЖЕТ БЫТЬ РЫЧАГОМ. Открытие недели - единственный момент, когда
цена приходит РАЗРЫВОМ, а не ходом: сетка не успевает добрать колена по
дороге и получает готовую глубину. Если так, то триггер по минутной
динамике (T-426) опаздывает ПО ПОСТРОЕНИЮ - разрыва в минутах нет.

ЧТО СЧИТАЕТСЯ ЗДЕСЬ, И БЕЗ ЕДИНОГО ПРОГОНА. Из почасовых кривых карточек:
куда по часам НЕДЕЛИ садится прирост просадки. Час недели считается от
открытия: понедельник 00:00 серверного времени - час 0.

ЧЕСТНОЕ СРАВНЕНИЕ ТРЕБУЕТ ЗНАМЕНАТЕЛЯ. Доля просадки в часе сравнивается не
с нулём, а с долей ЧАСОВ этого сорта: если рынок стоит в выходные, то у
понедельника просто больше живых часов, и без поправки он "выиграет" даром.

ЗАПУСК:
    python -X utf8 scripts/t429_week_open.py --self-test
    python -X utf8 scripts/t429_week_open.py
"""
# table:ok - таблица ОПИСАТЕЛЬНАЯ: где садится просадка по часам недели.
# netprofit:ok - о доходе не судит вовсе.
import argparse
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CHAMPS = os.path.join(ROOT, "docs", "reports", "T215_passport_champions.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T429_week_open.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T429_week_open.json")
BANNED = ("CADJPY",)
#: Сколько первых часов недели считать "открытием". Три - потому что
#: сдвиг серверного времени к UTC равен двум-трём часам, и первый живой час
#: понедельника у разных сезонов разный; брать один час значило бы мерить
#: летнее время зимней меркой.
OPEN_HOURS = 3


def hour_of_week(ts):
    """Час от открытия недели: понедельник 00:00 - ноль, воскресенье 23:00 -
    167. Считается от НАИВНОЙ метки серверного времени, как и всё остальное
    в этом проекте."""
    import datetime as dt
    d = dt.datetime.utcfromtimestamp(int(ts))
    return d.weekday() * 24 + d.hour


def attribute(h, dd, live=None):
    """{час недели: сумма ПРИРОСТА просадки}, и сколько часов в каждом.

    Считается именно ПРИРОСТ, а не уровень: просадка держится часами после
    события, и суммирование уровня приписало бы вину тому часу, когда всё
    уже случилось.

    live - булев массив "в этот час были тики": тогда в счёт часов идут ТОЛЬКО живые
    (закрытые часы - выходные и праздники, 30% - разбавляют знаменатель, и
    "понедельник 1.43" значит всего лишь "понедельник живой на все 24 часа").
    """
    import numpy as np
    inc = np.diff(dd, prepend=dd[0])
    inc[inc < 0] = 0.0
    gain = {}
    cnt = {}
    for i, (t, g) in enumerate(zip(h, inc)):
        k = hour_of_week(t)
        gain[k] = gain.get(k, 0.0) + float(g)
        if live is None or live[i]:
            cnt[k] = cnt.get(k, 0) + 1
    return gain, cnt


def lift(gain, cnt, hours):
    """Во сколько раз доля просадки в названных часах больше доли самих
    часов. Единица - ровно столько, сколько положено по времени."""
    tot_g = sum(gain.values())
    tot_c = sum(cnt.values())
    if not tot_g or not tot_c:
        return None
    g = sum(gain.get(k, 0.0) for k in hours)
    c = sum(cnt.get(k, 0) for k in hours)
    if not c:
        return None
    return (g / tot_g) / (c / tot_c)


def _selftest() -> int:
    import numpy as np

    # 1. ЧАС НЕДЕЛИ: понедельник 00:00 UTC это ноль. 2022-09-26 - понедельник.
    import calendar
    import datetime as dt
    mon = calendar.timegm(dt.datetime(2022, 9, 26, 0, 0).utctimetuple())
    assert hour_of_week(mon) == 0, hour_of_week(mon)
    assert hour_of_week(mon + 3600) == 1
    assert hour_of_week(mon + 24 * 3600) == 24          # вторник 00:00
    fri = calendar.timegm(dt.datetime(2022, 9, 30, 21, 0).utctimetuple())
    assert hour_of_week(fri) == 4 * 24 + 21, hour_of_week(fri)

    # 2. СЧИТАЕТСЯ ПРИРОСТ, А НЕ УРОВЕНЬ. Просадка, выросшая на первом часе
    #    и просто ДЕРЖАВШАЯСЯ три часа, обязана целиком достаться первому.
    h = np.array([mon, mon + 3600, mon + 7200, mon + 10800], dtype="int64")
    dd = np.array([0.0, 10.0, 10.0, 10.0])
    g, c = attribute(h, dd)
    assert abs(g[1] - 10.0) < 1e-9, g
    assert all(abs(g.get(k, 0.0)) < 1e-9 for k in (2, 3)), g

    # 3. ВОССТАНОВЛЕНИЕ НЕ СЧИТАЕТСЯ ОТРИЦАТЕЛЬНЫМ ПРИРОСТОМ: иначе час, в
    #    который просадка рассосалась, "заработал" бы вину со знаком минус.
    dd2 = np.array([0.0, 10.0, 2.0, 6.0])
    g2, _ = attribute(h, dd2)
    assert abs(g2[1] - 10.0) < 1e-9 and abs(g2[3] - 4.0) < 1e-9, g2
    assert abs(g2.get(2, 0.0)) < 1e-9, g2

    # 4. ПОДЪЁМ СРАВНИВАЕТ ДОЛЮ ПРОСАДКИ С ДОЛЕЙ ЧАСОВ. Равномерная просадка
    #    обязана дать ровно единицу, иначе мера врёт в свою пользу.
    g3 = {k: 1.0 for k in range(168)}
    c3 = {k: 10 for k in range(168)}
    assert abs(lift(g3, c3, range(3)) - 1.0) < 1e-9
    g4 = dict(g3); g4[0] = 100.0
    assert lift(g4, c3, [0]) > 1.0

    # 5a. ПРОПУСК ПОПАДАЕТ В ОТЧЁТ, А НЕ В ТИШИНУ (T-430). AUDNZD выпал
    #     молча, и таблица читалась как "20 ног из 20".
    txt = render([], [("AUDNZD", "лента кончается раньше окна")])
    assert "ПРОПУЩЕНО НОГ: 1" in txt, txt
    assert "AUDNZD" in txt
    assert "ПРОПУЩЕНО" not in render([], [])

    # 5. ПУСТОЕ НЕ РОНЯЕТ.
    assert lift({}, {}, [0]) is None
    assert lift({0: 1.0}, {0: 1}, [5]) is None

    # 7. ЗАКРЫТЫЙ ЧАС НЕ ПЕРЕСЧИТЫВАЕТ СТОЯЩУЮ ПРОСАДКУ (T-513). Корзина стоит
    #    через выходные: пятница -6, закрытые часы (None), понедельник -9. При чтении
    #    None как нуля понедельник получал прирост 9 (весь уровень), при переносе - 3.
    from t417_floor_lottery import curves, drawdown
    sat0 = int(mon) - 2 * 24 * 3600                                         # суббота 00:00
    hrs = [sat0 - 3600, sat0, int(mon) - 3600, int(mon), int(mon) + 3600]   # пт 23:00, сб 00:00, вс 23:00, пн 00:00, пн 01:00
    run = {"hourly_curves": {
        "long": {"hour_epoch": hrs, "floating_min": [-6.0, None, None, -9.0, -9.0],
                 "floating_close": [-6.0, None, None, -9.0, -9.0]},
        "short": {"hour_epoch": hrs, "floating_min": [0.0, None, None, 0.0, 0.0],
                  "floating_close": [0.0, None, None, 0.0, 0.0]}}}
    h7, f7, live7 = curves(run, with_live=True)
    g_new, _c = attribute(h7, drawdown(f7))
    h7z, f7z = curves(run, closed="zero")
    g_old, _c0 = attribute(h7z, drawdown(f7z))
    assert abs(g_new.get(0, 0.0) - 3.0) < 1e-9, g_new                      # час 0 недели: 9 - 6 = 3
    assert abs(g_old.get(0, 0.0) - 9.0) < 1e-9, g_old                      # прежнее чтение: весь уровень
    assert live7.tolist() == [True, False, False, True, True], live7
    _g, c_live = attribute(h7, drawdown(f7), live=live7)
    assert c_live.get(hour_of_week(sat0), 0) == 0 and c_live.get(0, 0) == 1, c_live   # закрытый час не в знаменателе

    print("t429_week_open: 7 самопроверок пройдено")
    return 0


def rows(skipped=None):
    """Ноги с кривыми. ПРОПУСКИ СОБИРАЮТСЯ, А НЕ ГЛОТАЮТСЯ (T-430).

    Нога, выпавшая из измерения молча, - это не меньшая выборка, а ДРУГОЙ
    опыт, о котором читатель не знает. 23.09 так выпал AUDNZD: его лента
    кончается 2026-07-13, окно корпуса - 07-15, и прибор просто не нашёл
    подходящего прогона. В таблице это выглядело как "20 ног из 20".
    """
    from t417_floor_lottery import curves, drawdown, pick_run
    with open(CHAMPS, encoding="utf-8") as f:
        reg = json.load(f)
    skip = skipped if skipped is not None else []
    out = []
    for c in reg:
        if c["symbol"] in BANNED:
            skip.append((c["symbol"], "символ запрещён в кампаниях"))
            continue
        hit = None
        for p in glob.glob(os.path.join(ROOT, "run_catalog", c["catalog"],
                                        "*%s*" % c["run_id"][:8])):
            try:
                op = (gzip.open(p, "rt", encoding="utf-8") if p.endswith(".gz")
                      else open(p, encoding="utf-8"))
                with op as fh:
                    hit = json.load(fh)
                break
            except Exception:                                # noqa: BLE001
                continue
        if not hit:
            skip.append((c["symbol"], "карточки прогона не нашлось"))
            continue
        # T-430: НЕ "последний с кривой". В карточке лежат руки с разным
        # режимом леджера, и у руки withdraw просадка вдвое больше и свой
        # стоп-аут; выбор обязан быть явным.
        best = pick_run(hit)
        if best is None:
            skip.append((c["symbol"], "нет прогона на окно корпуса с базовым "
                                      "леджером и без стоп-аута"))
            continue
        h, flo, live = curves(best, with_live=True)
        if h is None:
            skip.append((c["symbol"], "кривые сторон не сходятся по часам"))
            continue
        dd = drawdown(flo)
        gain, cnt = attribute(h, dd)
        gain_l, cnt_l = attribute(h, dd, live=live)
        # КОНТРОЛЬ T-513: прежнее чтение закрытого часа как нуля (так считали до 01.10.2026)
        _h0, flo0 = curves(best, closed="zero")
        gain0, cnt0 = attribute(h, drawdown(flo0))
        out.append({"symbol": c["symbol"], "gain": gain, "cnt": cnt, "gain_l": gain_l,
                    "cnt_l": cnt_l, "gain0": gain0, "cnt0": cnt0,
                    "floor": float(dd.max())})
    return out


def render(rs, skipped=None):
    import provenance
    import statistics as st
    L = ["T-429: ГДЕ ПО ЧАСАМ НЕДЕЛИ САДИТСЯ ПРИРОСТ ПРОСАДКИ"]
    L.append(provenance.stamp(
        profile="без прогонов: почасовые кривые карточек, прирост просадки",
        units={"ног": len(rs), "часов открытия": OPEN_HOURS},
        window="окно карточки",
        source="чемпионы T215; час недели от понедельника 00:00 серверного"))
    L.append("")
    L.append("ПОДЪЁМ = доля просадки в этих часах, делённая на долю самих часов.")
    L.append("Единица значит 'ровно столько, сколько положено по времени'.")
    L.append("")
    L.append("ПОПРАВКА 02.10.2026 (T-513): закрытый час кривой (None - рынок закрыт, 30% часов)")
    L.append("раньше читался как ноль, и каждое открытие недели заново записывало всю стоящую")
    L.append("просадку как ущерб: прежнее чтение дало подъём первых часов около 15 и вывод")
    L.append("'37% пола в один час'. Теперь закрытый час несёт плавающий последнего живого часа.")
    L.append("Столбец 'прежнее чт.' - контроль на тех же кривых; 'на живой час' - знаменатель")
    L.append("только часы с тиками (иначе понедельник 'выигрывает' лишь тем, что живой целиком).")
    L.append("")
    L.append("%-8s %12s %12s %12s %12s %12s %12s"
             % ("символ", "первые %d ч" % OPEN_HOURS, "на живой час",
                "прежнее чт.", "понедельник", "пятница", "остальное"))
    mon = range(0, 24)
    fri = range(4 * 24, 5 * 24)
    rest = [k for k in range(168) if k not in set(mon) | set(fri)]
    opens = range(0, OPEN_HOURS)
    a_o, a_m, a_f, a_l, a_0 = [], [], [], [], []
    for r in sorted(rs, key=lambda z: z["symbol"]):
        lo = lift(r["gain"], r["cnt"], opens)
        lm = lift(r["gain"], r["cnt"], mon)
        lf = lift(r["gain"], r["cnt"], fri)
        lr = lift(r["gain"], r["cnt"], rest)
        ll = lift(r["gain_l"], r["cnt_l"], opens) if "gain_l" in r else None
        l0 = lift(r["gain0"], r["cnt0"], opens) if "gain0" in r else None
        if lo is None:
            continue
        a_o.append(lo); a_m.append(lm); a_f.append(lf)
        if ll is not None:
            a_l.append(ll)
        if l0 is not None:
            a_0.append(l0)
        L.append("%-8s %12.2f %12s %12s %12.2f %12.2f %12.2f"
                 % (r["symbol"], lo, "-" if ll is None else "%.2f" % ll,
                    "-" if l0 is None else "%.2f" % l0, lm, lf, lr))
    if a_o:
        L.append("")
        L.append("МЕДИАНА ПО НОГАМ: первые %d ч %.2f, на живой час %s, прежнее чтение %s, "
                 "понедельник %.2f, пятница %.2f"
                 % (OPEN_HOURS, st.median(a_o),
                    "-" if not a_l else "%.2f" % st.median(a_l),
                    "-" if not a_0 else "%.2f" % st.median(a_0),
                    st.median(a_m), st.median(a_f)))
        hi = sum(1 for x in a_o if x > 1.0)
        L.append("ПЕРВЫЕ ЧАСЫ ХУЖЕ РАВНОМЕРНОГО у %d ног из %d" % (hi, len(a_o)))
        ratio = [sum(r["gain"].values()) / sum(r["gain0"].values()) for r in rs
                 if "gain0" in r and sum(r["gain0"].values()) > 0]
        share0 = [r["gain"].get(0, 0.0) / sum(r["gain"].values()) for r in rs
                  if sum(r["gain"].values()) > 0]
        share00 = [r["gain0"].get(0, 0.0) / sum(r["gain0"].values()) for r in rs
                   if "gain0" in r and sum(r["gain0"].values()) > 0]
        if ratio and share0 and share00:
            L.append("СУММА ПРИРОСТОВ ЗА ВСЕ ЧАСЫ при новом чтении - %.0f%% от прежней "
                     "(медиана по ногам, от %.0f%% до %.0f%%); доля часа 0 недели в сумме: "
                     "прежнее чтение %.1f%%, новое %.1f%%"
                     % (100 * st.median(ratio), 100 * min(ratio), 100 * max(ratio),
                        100 * st.median(share00), 100 * st.median(share0)))
    if skipped:
        L.append("")
        L.append("ПРОПУЩЕНО НОГ: %d, и каждая названа - молчаливый пропуск это"
                 % len(skipped))
        L.append("не меньшая выборка, а другой опыт (T-430):")
        for sym, why in sorted(skipped):
            L.append("  %-8s %s" % (sym, why))
    L.append("")
    L.append("ЧИТАТЬ ТАК: подъём заметно выше единицы у большинства ног значит,")
    L.append("что открытие недели - особое место, и правило по календарю имеет")
    L.append("смысл проверять прогоном. Подъём около единицы значит, что")
    L.append("понедельник опасен ровно настолько, насколько он длинный, и")
    L.append("никакого правила из этого не следует.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    skipped = []
    rs = rows(skipped)
    text = render(rs, skipped)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump([{"symbol": r["symbol"], "floor": r["floor"],
                    "gain": {str(k): v for k, v in r["gain"].items()},
                    "cnt": {str(k): v for k, v in r["cnt"].items()},
                    "gain_live": {str(k): v for k, v in r["gain_l"].items()},
                    "cnt_live": {str(k): v for k, v in r["cnt_l"].items()},
                    "gain_old_reading": {str(k): v for k, v in r["gain0"].items()},
                    "cnt_old_reading": {str(k): v for k, v in r["cnt0"].items()}}
                   for r in rs], f, ensure_ascii=False)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
