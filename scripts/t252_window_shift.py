# -*- coding: utf-8 -*-
"""T-252: what the CHOICE OF WINDOW is worth, measured instead of assumed.

THE QUESTION (operator, 08.09.2026). A grid bot's cycles are long, so every test
window ends with baskets still open, and every verdict silently depends on where
the window was cut. His proposal: slide the START by a month and re-judge, taking
the unclosed grids out at their cost. The dangerous half is "take them out": if
they are DROPPED, that is survivorship - the grids that fail to close are exactly
the deep ones (one hang is worth the income of 26 good quarters). The safe half
is "at their cost": value them, do not discard them.

WHAT THIS TOOL DOES, WITH ZERO RUNS. It reads a finished card and treats the leg
as an ACCOUNT VALUE, not as a pile of closed trades:

    NAV(t) = closed profit up to t  +  floating value of everything still open

Income of any window is then NAV(end) - NAV(start): open baskets are valued at
BOTH ends, nothing is dropped and nothing is gifted. The floor of a window is the
deepest drop of NAV below the window's own start. Sliding the start costs no
machine time at all - the window simply moves along one curve.

WINDOW LENGTH IS FIXED, BOTH ENDS SLIDE (operator's second point, and he is
right): "January to December" against "November to December" compares durations,
not windows. Here every window is the same number of months.

WHAT IT CANNOT DO. It holds the parameters fixed, so it says nothing about
re-selection: shifting the start also shifts the fitting window and changes the
champion. That is selection noise, measured elsewhere (wf_compare prints it).
And it says nothing about the price of INHERITING baskets: for that a window has
to be run twice, warm (basket_state carried in, T-221) and cold - п.2 of T-252.

    python -X utf8 scripts/t252_window_shift.py --card run_catalog/T215_ROBO_AUDCAD__p90ca23f6/realmoney.json
    python -X utf8 scripts/t252_window_shift.py --all-robo --months 12
    python -X utf8 scripts/t252_window_shift.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _epoch_ts(stamp: str) -> int:
    """ISO-время цикла -> epoch. Секунды и миллисекунды не важны для часового шага,
    но округлять вниз обязательно, иначе цикл, закрытый в 23:59, уедет в следующий час."""
    t = stamp.strip().replace("T", " ")[:19]
    return int(dt.datetime.strptime(t, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())


def _epoch(day: str) -> int:
    return int(dt.datetime.strptime(day[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def load_card(path: str) -> dict:
    """{months: [{from,to,net,floating_end}], hours: [(epoch, floating)]} из карточки."""
    from python_bridge.catalog import cardfile
    doc = cardfile.read_json(path)
    p = doc.get("payload") or doc
    metrics = p.get("metrics") or {}
    months = []
    for sp in metrics.get("sub_periods") or []:
        per = sp.get("period") or []
        if not (isinstance(per, (list, tuple)) and len(per) == 2):
            continue
        months.append({"from": per[0], "to": per[1],
                       "net": float(sp.get("net_profit") or 0.0),
                       "floating_end": float(sp.get("open_cycle_floating") or 0.0)})
    # ЦИКЛЫ: закрытая прибыль с точностью до сделки, а не до месяца. Это и есть
    # то, что позволяет резать окно любой датой (08.09, вопрос оператора о сдвиге
    # старта на две недели).
    cycles = []
    for c in (p.get("cycles") or []):
        try:
            if not c.get("closed"):
                continue
            cycles.append((_epoch_ts(str(c.get("close_time") or "")), float(c.get("profit") or 0.0)))
        except (TypeError, ValueError):
            continue
    cycles.sort()
    hc = p.get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    ep = lo.get("hour_epoch") or sh.get("hour_epoch") or []
    # ДВА РЯДА, И ЭТО НЕ ПЕДАНТИЗМ (08.09): floating_min - худшее ВНУТРИ часа, им
    # меряется пол; floating_close - значение НА КОНЕЦ часа, им оцениваются
    # открытые корзины на границах окна. Сверка с движком поймала подмену: у
    # EURUSD, где на конце ленты висит корзина, доход по одному floating_min
    # разошёлся с net_liq на 5.8%.
    # T-525: a closed hour (None) carries the last live value (scripts/closed_hours.py) - the boundary of a shifted window often falls on a weekend, and reading it as 0.0
    # dropped the standing basket from the income of the window
    import closed_hours as CH
    mins = CH.sum_sides_min(lo.get("floating_min"), lo.get("floating_close"), sh.get("floating_min"), sh.get("floating_close"), len(ep))
    cls = CH.sum_sides(lo.get("floating_close"), sh.get("floating_close"), len(ep))
    hours = [(int(e), mins[i]) for i, e in enumerate(ep)]
    closes = [(int(e), cls[i]) for i, e in enumerate(ep)]
    return {"months": months, "hours": hours, "closes": closes, "cycles": cycles,
            "symbol": p.get("symbol") or "?",
            "date_from": p.get("date_from"), "date_to": p.get("date_to"),
            "net_liq": float((metrics.get("net_profit_liquidation") or 0.0)),
            "net": float((metrics.get("net_profit") or 0.0))}


def _hour_at(card: dict, epoch: int) -> int:
    """Конец последнего часа не позже границы; -1, если граница раньше ленты.
    Это ЕДИНАЯ точка отсчёта для обеих половин стоимости счёта."""
    closes = card.get("closes") or []
    if not closes or epoch < closes[0][0]:
        return -1
    lo, hi = 0, len(closes) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if closes[mid][0] <= epoch:
            lo = mid
        else:
            hi = mid - 1
    return closes[lo][0]


def _floating_at(card: dict, epoch: int) -> float:
    """Плавающая НА КОНЕЦ последнего часа не позже границы. Так открытая корзина
    входит в стоимость счёта на обоих концах окна - ради чего всё и затевалось."""
    closes = card.get("closes") or []
    if not closes:
        return 0.0
    lo, hi = 0, len(closes) - 1
    if epoch < closes[0][0]:
        return 0.0
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if closes[mid][0] <= epoch:
            lo = mid
        else:
            hi = mid - 1
    return closes[lo][1]


def calibrate(card: dict) -> dict:
    """Прибор против ДВИЖКА на полном окне: доход по стоимости счёта обязан
    сойтись с net_profit_liquidation карточки. Расхождение печатается, а не
    прячется - оно и есть цена помесячной гранулярности закрытой прибыли."""
    n = len(card.get("months") or [])
    w = window_stats(card, 0, n) if n else {}
    if not w or not card.get("net_liq"):
        return {}
    d = w["income"] - card["net_liq"]
    return {"income": w["income"], "net_liq": card["net_liq"], "delta": d,
            "delta_pct": 100.0 * d / abs(card["net_liq"])}


def window_span(card: dict, t0: int, t1: int) -> dict:
    """Окно по ПРОИЗВОЛЬНЫМ границам (epoch): доход = разность стоимости счёта,
    закрытая прибыль берётся по циклам, закрытым внутри окна.

    Три меры риска считаются так же, как в window_stats, но накопленная прибыль
    теперь ложится на СВОЙ час, а не на конец месяца."""
    cyc = card.get("cycles") or []
    if not cyc:
        return {}
    # ОДНА СЕТКА НА ОБЕ ПОЛОВИНЫ: плавающая известна только на конец часа, значит
    # и закрытая прибыль считается до конца того же часа. Иначе цикл, закрытый
    # внутри пограничного часа, войдёт в доход дважды или потеряется (08.09).
    h0, h1 = _hour_at(card, t0), _hour_at(card, t1)
    closed = sum(v for e, v in cyc if h0 < e <= h1)
    fl_start, fl_end = _floating_at(card, t0), _floating_at(card, t1)
    income = closed + fl_end - fl_start
    worst_start = worst_peak = worst_float = 0.0
    cum, peak, k = 0.0, 0.0, 0
    while k < len(cyc) and cyc[k][0] <= h0:
        k += 1
    for e, floating in card["hours"]:
        if e < h0:
            continue
        if e > h1:
            break
        while k < len(cyc) and cyc[k][0] <= e:
            cum += cyc[k][1]
            k += 1
        nav = cum + floating - fl_start
        peak = max(peak, nav)
        worst_start = min(worst_start, nav)
        worst_peak = min(worst_peak, nav - peak)
        worst_float = min(worst_float, floating - fl_start)
    out = {"start": dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
           "end": dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"),
           "income": income, "closed": closed,
           "floor_start": abs(worst_start), "floor_peak": abs(worst_peak),
           "floor_float": abs(worst_float)}
    out["floor"] = out["floor_start"]
    days = max(1.0, (t1 - t0) / 86400.0)
    out["months"] = days / 30.44
    out["income_per_month"] = income / out["months"]
    for name in ("start", "peak", "float"):
        f = out["floor_" + name]
        out["ratio_" + name] = (income / f) if f else None
    out["income_over_floor"] = out["ratio_start"]
    return out


def shift_table_days(card: dict, first_start: str, length_months: int = 12,
                     step_days: int = 30, shifts: int = 38, offset_days: int = 0) -> list:
    """Окна одинаковой длины со стартом, едущим на step_days и сдвинутым на
    offset_days от первой даты. Нужна для перекрёстной проверки: та же лента,
    та же длина, другая сетка стартов."""
    rows, t0 = [], _epoch(first_start) + offset_days * 86400
    hours = card.get("hours") or []
    if not hours:
        return rows
    last = hours[-1][0]
    for i in range(shifts):
        a = t0 + i * step_days * 86400
        b = a + int(round(length_months * 30.44)) * 86400
        if b > last:
            break
        w = window_span(card, a, b)
        if w:
            rows.append(w)
    return rows


def window_stats(card: dict, start: int, length: int) -> dict:
    """Окно [start, start+length) месяцев: доход как разность стоимости счёта,
    пол как самое глубокое падение стоимости ниже её значения на входе.

    ОГОВОРКА, названная честно: закрытая прибыль известна помесячно, поэтому
    ВНУТРИ месяца она в стоимость не зачисляется - пол получается не мельче
    настоящего, а чуть глубже. Для дохода это не имеет значения: концы окна
    лежат на границах месяцев, где число точное."""
    months = card["months"]
    if start < 0 or start + length > len(months):
        return {}
    win = months[start:start + length]
    t0, t1 = _epoch(win[0]["from"]), _epoch(win[-1]["to"])
    closed = sum(m["net"] for m in win)
    fl_start = _floating_at(card, t0)
    fl_end = _floating_at(card, t1)
    income = closed + fl_end - fl_start
    # ТРИ ЛИНЕЙКИ РИСКА НА ОДНИХ И ТЕХ ЖЕ ЧАСАХ - потому что «пол» у нас значит
    # разное в разных местах, и от выбора линейки зависит вывод (T-252, 08.09):
    #   floor_start   - провал стоимости ниже её значения НА ВХОДЕ в окно. Отвечает
    #                   на вопрос про стоп-аут («хватит ли депозита»), но НАГРАЖДАЕТ
    #                   окно за уже накопленную внутри него прибыль: тот же завал,
    #                   случившийся позже, прикрыт подушкой и выглядит мельче.
    #   floor_peak    - классическая просадка от бегущего максимума. Подушку не
    #                   засчитывает: одинаковый завал стоит одинаково, когда бы он
    #                   ни случился.
    #   floor_float   - худшая ПЛАВАЮЩАЯ окна, без закрытой прибыли вовсе. Это ровно
    #                   то, что меряет планка (floor_curve): «как глубоко уходят
    #                   открытые корзины», величина про конструкцию, а не про счёт.
    worst_start, worst_peak, worst_float = 0.0, 0.0, 0.0
    cum, peak = 0.0, 0.0
    edges = [(_epoch(m["to"]), m["net"]) for m in win]
    k = 0
    for e, floating in card["hours"]:
        if e < t0:
            continue
        if e >= t1:
            break
        while k < len(edges) and e >= edges[k][0]:
            cum += edges[k][1]
            k += 1
        nav = cum + floating - fl_start
        peak = max(peak, nav)
        worst_start = min(worst_start, nav)
        worst_peak = min(worst_peak, nav - peak)
        worst_float = min(worst_float, floating - fl_start)
    floors = {"floor_start": abs(worst_start), "floor_peak": abs(worst_peak),
              "floor_float": abs(worst_float)}
    out = {"start": win[0]["from"], "end": win[-1]["to"], "months": length,
           "income": income, "closed": closed, "floor": floors["floor_start"],
           "income_per_month": income / length}
    out.update(floors)
    for name in ("start", "peak", "float"):
        f = floors["floor_" + name]
        out["ratio_" + name] = (income / f) if f else None
    out["income_over_floor"] = out["ratio_start"]
    return out


def shift_table(card: dict, length: int = 12, shifts: int = 12) -> list:
    """Окна одинаковой длины со сдвигом старта на месяц - едут ОБА конца."""
    out = []
    for s in range(shifts):
        w = window_stats(card, s, length)
        if w:
            out.append(w)
    return out


def spread(rows: list, key: str) -> dict:
    vals = [r[key] for r in rows if r.get(key) is not None]
    if not vals:
        return {}
    lo, hi = min(vals), max(vals)
    return {"min": lo, "max": hi, "ratio": (hi / lo) if lo > 0 else None,
            "span": hi - lo, "median": sorted(vals)[len(vals) // 2]}


def render(card: dict, rows: list, length: int) -> str:
    L = ["СДВИГ ОКНА КАК ИЗМЕРЕНИЕ (T-252): %s, окна по %d мес, старт едет на месяц, оба конца двигаются"
         % (card["symbol"], length),
         "доход = разность СТОИМОСТИ СЧЁТА (закрытое + плавающая), незакрытые корзины оценены на обоих концах",
         "",
         "%-12s %-12s %10s %10s %10s %9s %10s" % ("старт", "конец", "доход", "закрытое", "пол", "дох/мес", "доход/пол")]
    for r in rows:
        L.append("%-12s %-12s %10.0f %10.0f %10.0f %9.1f %10s"
                 % (r["start"], r["end"], r["income"], r["closed"], r["floor"], r["income_per_month"],
                    ("%.3f" % r["income_over_floor"]) if r["income_over_floor"] else "-"))
    L.append("")
    for key, name in (("income", "доход за окно"), ("floor_start", "пол от входа"),
                      ("floor_peak", "просадка от пика"), ("floor_float", "худшая плавающая"),
                      ("ratio_start", "доход/пол от входа"), ("ratio_peak", "доход/просадка"),
                      ("ratio_float", "доход/плавающая")):
        sp = spread(rows, key)
        if sp:
            L.append("%-14s: худшее %.0f, лучшее %.0f, медиана %.0f, разброс %.0f, отношение %s"
                     % (name, sp["min"], sp["max"], sp["median"], sp["span"],
                        ("x%.2f" % sp["ratio"]) if sp["ratio"] else "-"))
    k = calibrate(card)
    if k:
        L.append("")
        L.append("СВЕРКА С ДВИЖКОМ на ПОЛНОМ окне: прибор %.2f, карточка net_liq %.2f, разница %+.2f (%+.3f%%)."
                 % (k["income"], k["net_liq"], k["delta"], k["delta_pct"]))
        L.append("Остаток - цена закрытия корзины, открытой на границе: ряд floating_close несёт её "
                 "стоимость без издержек выхода,")
        L.append("поэтому доход окна оптимистичен на эту величину. Смещение ОДНО для всех окон и "
                 "разброса между ними не создаёт.")
    L.append("")
    L.append("ЧИТАТЬ ТАК: отношение лучшего к худшему - это цена ВЫБОРА ГРАНИЦЫ при одних и тех же")
    L.append("параметрах и одинаковой длине окна. Если оно сопоставимо с дельтой рычага, вердикт по")
    L.append("одному окну ничего не значит. Переотбор здесь заморожен: он добавляет свой шум отдельно.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # синтетика: год ровного дохода 100/мес, во втором месяце провал плавающей -500
    months, hours, closes = [], [], []
    for i in range(24):
        y, m = 2023 + (i // 12), (i % 12) + 1
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        months.append({"from": "%04d-%02d-01" % (y, m), "to": "%04d-%02d-01" % (ny, nm),
                       "net": 100.0, "floating_end": 0.0})
    for i, mo in enumerate(months):
        e = _epoch(mo["from"])
        for h in range(3):
            hours.append((e + h * 3600, -500.0 if i == 1 else 0.0))
            closes.append((e + h * 3600, 0.0))
    card = {"months": months, "hours": hours, "closes": closes, "symbol": "TEST",
            "date_from": None, "date_to": None}
    w0 = window_stats(card, 0, 12)
    assert abs(w0["income"] - 1200.0) < 1e-9 and abs(w0["income_per_month"] - 100.0) < 1e-9
    assert abs(w0["floor"] - 400.0) < 1e-9, w0["floor"]      # -500 плавающей на 100 закрытых
    w2 = window_stats(card, 2, 12)
    assert abs(w2["income"] - 1200.0) < 1e-9 and w2["floor"] == 0.0   # провал остался за левым краем
    rows = shift_table(card, 12, 12)
    assert len(rows) == 12 and rows[0]["start"] == "2023-01-01" and rows[-1]["start"] == "2023-12-01"
    # три линейки на синтетике: провал -500 в месяце 1
    w1 = window_stats(card, 1, 12)
    assert abs(w1["floor_start"] - 500.0) < 1e-9 and abs(w1["floor_float"] - 500.0) < 1e-9
    assert abs(w0["floor_start"] - 400.0) < 1e-9 and abs(w0["floor_float"] - 500.0) < 1e-9, w0
    assert abs(w0["floor_peak"] - 400.0) < 1e-9, w0["floor_peak"]
    # РЕШАЮЩИЙ СЛУЧАЙ: тот же провал -500, но случившийся на пятом месяце, когда
    # окно уже накопило 500 закрытых. Линейка «от входа» его НЕ ВИДИТ ВООБЩЕ (0),
    # линейка «от пика» показывает те же 400, плавающая - честные 500. Отсюда и
    # берётся десятикратный разброс пола по окнам: он в линейке, а не в конфиге.
    late = {"months": [dict(m) for m in months], "hours": [], "closes": [], "symbol": "LATE"}
    for i, mo in enumerate(late["months"]):
        e = _epoch(mo["from"])
        for h in range(3):
            late["hours"].append((e + h * 3600, -500.0 if i == 5 else 0.0))
            late["closes"].append((e + h * 3600, 0.0))
    w5 = window_stats(late, 0, 12)
    assert w5["floor_start"] == 0.0 and abs(w5["floor_peak"] - 400.0) < 1e-9 and abs(w5["floor_float"] - 500.0) < 1e-9, w5
    sp = spread(rows, "floor")
    # окно со стартом в месяце провала видит его БЕЗ подушки закрытого дохода (пол 500),
    # окно, начатое месяцем раньше, уже несёт 100 закрытых (пол 400), поздние - ноль:
    # тот же конфиг, та же длина, разброс пола в 500 против 0 - это и есть цена границы
    assert sp["min"] == 0.0 and abs(sp["max"] - 500.0) < 1e-9, sp
    assert abs(rows[0]["floor"] - 400.0) < 1e-9 and abs(rows[1]["floor"] - 500.0) < 1e-9
    assert window_stats(card, 20, 12) == {}                  # окно за краем данных - отказ, не обрезка
    txt = render(card, rows, 12)
    assert "TEST" in txt and "доход/пол" in txt
    # доход считается по СТОИМОСТИ СЧЁТА: незакрытая корзина на конце окна входит в доход.
    # Берётся она из ряда floating_close на границе, а не из помесячного поля.
    edge = _epoch(months[11]["to"])
    card["closes"] = [(e, (-300.0 if e >= edge - 3600 else 0.0)) for e, _ in card["closes"]]
    card["closes"].append((edge, -300.0))
    w = window_stats(card, 0, 12)
    assert abs(w["income"] - 900.0) < 1e-9, w["income"]
    print("самопроверка t252_window_shift: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--card", default="")
    ap.add_argument("--all-robo", action="store_true", help="все ноги профиля BrokerRа")
    ap.add_argument("--months", type=int, default=12, help="длина окна в месяцах")
    ap.add_argument("--shifts", type=int, default=12, help="сколько сдвигов старта")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T252_window_shift.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    cards = []
    if a.all_robo:
        cards = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_*__p*", "realmoney.json")))
    if a.card:
        cards.insert(0, a.card)
    if not cards:
        ap.error("нужен --card или --all-robo")
    chunks = []
    for c in cards:
        card = load_card(c)
        rows = shift_table(card, a.months, a.shifts)
        if not rows:
            chunks.append("%s: окон нет (месяцев %d, нужно %d)\n"
                          % (card["symbol"], len(card["months"]), a.months))
            continue
        chunks.append(render(card, rows, a.months))
        print(chunks[-1], end="")
    import provenance                    # T-524: a report names its origin (a reprint under another reading must not pass for the original)
    head = provenance.stamp(profile="карточки T215 realmoney, корзины на границах окна оценены по floating_close (закрытый час несёт последнее живое значение, T-525)",
                            units={"карточек": len(cards), "окно мес": a.months, "сдвигов": a.shifts}, window="окно карточки", source="run_catalog/T215_ROBO_*__p*/realmoney.json")
    txt = head + "\n\n" + "\n".join(chunks)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
