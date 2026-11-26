# -*- coding: utf-8 -*-
"""T-318: предсказывает ли падение ноги её дальнейшее падение - или это шум.

ВОПРОС ОПЕРАТОРА 16.09: "видим, что доход на пол начал падать; руки тянутся
дооптимизировать под новую реальность - где грань, когда сказать, что настройки
выдохлись". Ответить нечем, пока не измерено ГЛАВНОЕ: несёт ли само падение хоть
какую-то весть о следующем периоде.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ И ПОЧЕМУ ИМЕННО ТАК.
  СОБЫТИЕ ПРИЧИННО. Деградация в окне i объявляется ТОЛЬКО по окнам ДО него:
  отдача окна ниже p10, посчитанного на предыдущих окнах той же ноги. Правило,
  заглядывающее вперёд, мерило бы ясновидение - этой ошибкой уже оплачен один прибор
  08.09.
  СЛЕДУЮЩЕЕ ОКНО БЕРЁТСЯ НЕПЕРЕКРЫВАЮЩИМСЯ, И ШАГ СТАРТОВ ИЗМЕРЯЕТСЯ, А НЕ
  ПРЕДПОЛАГАЕТСЯ. Окно двенадцатимесячное, соседние окна делят почти всю ленту;
  спрашивать "что было дальше" у соседа бессмысленно - это то же наблюдение. Поэтому
  исход берётся через 366 ДНЕЙ, а число шагов считается из измеренного шага. Первая
  редакция приняла шаг за 7 дней и взяла лаг 52 шага; корпус T-260 идёт ЕЖЕДНЕВНЫМИ
  стартами (1141 окно на ногу), то есть лаг вышел бы 52 дня - перекрытие 85%, и
  "исход" был бы тем же самым окном.
  НЕЗАВИСИМЫХ НАБЛЮДЕНИЙ СЧИТАЕТСЯ ОТДЕЛЬНО И ПЕЧАТАЕТСЯ РЯДОМ. Корпус охватывает
  около трёх лет, значит на ногу приходится примерно три независимых годовых окна,
  сколько бы пар ни насчиталось. Счёт пар убеждает в десятки раз сильнее, чем вправе,
  и без этой колонки любой вердикт здесь - самообман.

ЧЕГО ПРИБОР НЕ ГОВОРИТ И НЕ БУДЕТ: он считает по бэктесту, где решение ничего не
стоило. Переносимость правила остановки на живой счёт им не доказывается.

Доход везде ЛИКВИДАЦИОННЫЙ - его читает t260_daily_runner.rows (T-315).

table:ok - таблица поноговая и описательная: распределение исхода ПОСЛЕ события против
безусловного у той же ноги. Пары тут "окно против самого себя через год", а не две руки
одного прогона, и verdict_table.render устроен вокруг метрик карточки. Числитель и
знаменатель разложены, колонка сделок на месте.

    python -X utf8 scripts/t318_degrade_predicts.py --profile robo
    python -X utf8 scripts/t318_degrade_predicts.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
LAG_DAYS = 366      # исход берётся ЗА пределами окна: 366 дней, общей ленты нет
HIST_DAYS = 180     # минимум истории, прежде чем объявлять p10


def _day(s):
    """Старт карточки в дату. Формат в корпусе - YYYYMMDD, но встречается и с
    дефисами: угадывать нельзя, поймано 16.09 (лаг считался в неверных единицах)."""
    import datetime as dt
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return dt.datetime.strptime(s[:10] if "-" in s else s[:8], fmt)
        except ValueError:
            continue
    raise ValueError("не разобрать дату старта: %r" % s)


def step_days(rows: list) -> float:
    """Шаг между стартами В ДНЯХ, ИЗМЕРЕННЫЙ по данным, а не принятый на веру.

    Корпус T-260 идёт ЕЖЕДНЕВНЫМИ стартами (1141 окно на ногу), и заложенный в
    прибор шаг 7 дней дал бы лаг в 52 шага = 52 дня: окна с перекрытием 85%,
    то есть "исход" был бы тем же самым наблюдением.
    """
    ds = sorted(_day(r["start"]) for r in rows)
    if len(ds) < 2:
        return 1.0
    gaps = sorted((ds[i + 1] - ds[i]).days for i in range(len(ds) - 1))
    mid = gaps[len(gaps) // 2]
    return float(max(1, mid))


def ratio(r: dict):
    fl = abs(float(r.get("floor") or 0.0))
    if not fl:
        return None
    return float(r.get("income") or 0.0) / fl


def p10(vals: list):
    xs = sorted(v for v in vals if v is not None)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    pos = 0.10 * (len(xs) - 1)
    i = int(pos)
    j = min(i + 1, len(xs) - 1)
    return xs[i] + (xs[j] - xs[i]) * (pos - i)


def events(rows: list, min_hist: int = None, lag: int = None) -> dict:
    """События деградации и исход через lag шагов.

    Возвращает {пар, событий, после_события: [...], без_события: [...]} - отдачи
    окна i+lag, разложенные по тому, было ли событие в окне i.
    """
    rows = sorted(rows, key=lambda r: _day(r["start"]))
    st = step_days(rows)
    if lag is None:
        lag = max(1, int(round(LAG_DAYS / st)))
    if min_hist is None:
        min_hist = max(2, int(round(HIST_DAYS / st)))
    rs = [ratio(r) for r in rows]
    after_ev, after_no, ev_idx = [], [], []
    for i in range(min_hist, len(rows) - lag):
        hist = [v for v in rs[:i] if v is not None]
        cur, nxt = rs[i], rs[i + lag]
        if cur is None or nxt is None or len(hist) < min_hist:
            continue
        thr = p10(hist)
        if thr is None:
            continue
        if cur < thr:
            after_ev.append(nxt)
            ev_idx.append(i)
        else:
            after_no.append(nxt)
    return {"пар": len(after_ev) + len(after_no), "событий": len(after_ev),
            "после_события": after_ev, "без_события": after_no,
            "индексы": ev_idx}


def independent(rows: list, months: int = 12) -> float:
    """Сколько НЕЗАВИСИМЫХ окон длины months помещается в охват корпуса."""
    if len(rows) < 2:
        return float(len(rows))
    ds = sorted(_day(r["start"]) for r in rows)
    span_days = (ds[-1] - ds[0]).days + int(months * 30.44)
    return span_days / float(months * 30.44)


def median(xs: list):
    ys = sorted(v for v in xs if v is not None)
    if not ys:
        return None
    n = len(ys)
    return ys[n // 2] if n % 2 else 0.5 * (ys[n // 2 - 1] + ys[n // 2])


def measure(data: dict) -> dict:
    out = {}
    for sym, rows in data.items():
        e = events(rows)
        med_ev, med_no = median(e["после_события"]), median(e["без_события"])
        out[sym] = {
            "окон": len(rows), "пар": e["пар"], "событий": e["событий"],
            "медиана_после": med_ev, "медиана_без": med_no,
            "сдвиг": (None if med_ev is None or med_no is None else med_ev - med_no),
            "независимых": independent(rows),
            "сделок": median([r.get("trades") for r in rows]),
            "доход": median([r.get("income") for r in rows]),
            "пол": median([abs(r.get("floor") or 0.0) for r in rows]),
        }
    return out


def render(rows: dict, profile: str) -> str:
    L = []
    L.append("ПРЕДСКАЗЫВАЕТ ЛИ ПАДЕНИЕ ДАЛЬНЕЙШЕЕ ПАДЕНИЕ (T-318), профиль %s" % profile)
    L.append("Событие: отдача окна ниже p10, посчитанного ТОЛЬКО по предыдущим окнам")
    L.append("той же ноги. Исход: отдача окна через %d дней, у которого с событием" % LAG_DAYS)
    L.append("НЕТ ОБЩЕЙ ЛЕНТЫ - шаг стартов ИЗМЕРЕН по данным, а не принят на веру.")
    L.append("Доход ликвидационный.")
    L.append("")
    hdr = ("%-8s %6s %6s %8s %12s %12s %9s %10s %8s"
           % ("нога", "окон", "пар", "событий", "медиана после", "медиана без",
              "сдвиг", "независим.", "сделок"))
    L.append(hdr)
    L.append("-" * len(hdr))
    tot_ev = 0
    for s in sorted(rows):
        r = rows[s]
        tot_ev += r["событий"]
        f = lambda v: "-" if v is None else "%.3f" % v          # noqa: E731
        L.append("%-8s %6d %6d %8d %12s %12s %9s %10.1f %8s"
                 % (s, r["окон"], r["пар"], r["событий"], f(r["медиана_после"]),
                    f(r["медиана_без"]), f(r["сдвиг"]), r["независимых"],
                    "-" if r["сделок"] is None else "%.0f" % r["сделок"]))
    L.append("-" * len(hdr))
    L.append("")
    indep = sum(r["независимых"] for r in rows.values())
    L.append("СОБЫТИЙ ВСЕГО: %d на %d ног. НЕЗАВИСИМЫХ ГОДОВЫХ ОКОН ВО ВСЁМ КОРПУСЕ: "
             "%.0f, то есть примерно %.1f на ногу."
             % (tot_ev, len(rows), indep, indep / max(1, len(rows))))
    shifts = [r["сдвиг"] for r in rows.values() if r["сдвиг"] is not None]
    worse = sum(1 for v in shifts if v < 0)
    better = sum(1 for v in shifts if v > 0)
    L.append("СЧЁТ ПО НОГАМ: после события медиана ХУЖЕ у %d ног, ЛУЧШЕ у %d, "
             "нечем судить у %d." % (worse, better, len(rows) - len(shifts)))
    L.append("")
    if not shifts:
        L.append("ЧИТАТЬ ТАК: корпус НЕ ПОЗВОЛЯЕТ ответить - событий или исходов нет.")
    elif worse >= len(shifts) - 1 and len(shifts) >= 5:
        L.append("ЧИТАТЬ ТАК: падение ПРЕДСКАЗЫВАЕТ - после события почти у всех ног")
        L.append("следующий год хуже. Это самая ценная находка задачи: правило")
        L.append("остановки можно строить на доходе, а не только на состоянии.")
    else:
        L.append("ЧИТАТЬ ТАК: единого знака НЕТ - падение не предсказывает следующий")
        L.append("год. И даже единый знак тут доказывал бы мало: независимых годовых")
        L.append("окон на ногу около %.1f, значит различить эффект от нуля"
                 % (indep / max(1, len(rows))))
        L.append("можно только если он огромен. Правило остановки на ДОХОДЕ этим")
        L.append("корпусом не проверяется - его надо строить на СОСТОЯНИИ, которое")
        L.append("наблюдается еженедельно (возраст корзины, доля закрывшихся, разрыв).")
    L.append("")
    L.append("ЧЕГО ЗАМЕР НЕ ГОВОРИТ: он сделан на бэктесте, где решение ничего не")
    L.append("стоило. Переносимость правила остановки на живой счёт им не доказана.")
    return NL.join(L) + NL


def self_test() -> int:
    """Проверяется ПРИЧИННОСТЬ и отсутствие перекрытия, а не прогон по корпусу."""
    assert abs(p10([1.0, 2.0, 3.0]) - 1.2) < 1e-9
    assert p10([]) is None and p10([7.0]) == 7.0
    r = {"start": "2022-06-01", "income": 100.0, "floor": -50.0, "trades": 3}
    assert abs(ratio(r) - 2.0) < 1e-9
    assert ratio({"income": 1.0, "floor": 0.0}) is None
    # СОБЫТИЕ ОБЯЗАНО СЧИТАТЬСЯ ТОЛЬКО ПО ПРОШЛОМУ: ряд, где провал СТОИТ В КОНЦЕ
    # истории, событием быть не может, потому что исхода через год у него нет
    import datetime as dt
    base = dt.datetime(2022, 6, 1)
    rows = []
    for i in range(120):
        val = 100.0 if i != 30 else 1.0            # один провал на 30-м окне
        rows.append({"start": (base + dt.timedelta(days=7 * i)).strftime("%Y-%m-%d"),
                     "income": val, "floor": -50.0, "trades": 1})
    e = events(rows, min_hist=26, lag=52)
    assert e["событий"] == 1 and e["индексы"] == [30], e
    assert e["пар"] == 120 - 52 - 26, (e["пар"],)
    # ИСХОД БЕРЁТСЯ ЧЕРЕЗ 52 ШАГА, а не у соседа: 30 + 52 = 82, там отдача обычная
    assert abs(e["после_события"][0] - 2.0) < 1e-9, e["после_события"]
    # ПРОВАЛ В ПОСЛЕДНИХ 52 ОКНАХ СОБЫТИЕМ НЕ СТАНОВИТСЯ - исхода нет
    rows2 = [dict(r) for r in rows]
    rows2[30]["income"] = 100.0
    rows2[100]["income"] = 1.0
    e2 = events(rows2, min_hist=26, lag=52)
    assert e2["событий"] == 0, e2
    # ШАГ ИЗМЕРЯЕТСЯ, А НЕ ПРЕДПОЛАГАЕТСЯ, и формат даты бывает без дефисов.
    # Первая редакция приняла шаг за 7 дней на корпусе с ЕЖЕДНЕВНЫМИ стартами -
    # лаг вышел бы 52 дня вместо года, то есть "исход" был бы тем же окном.
    assert abs(step_days(rows) - 7.0) < 1e-9, step_days(rows)
    daily = [{"start": (base + dt.timedelta(days=i)).strftime("%Y%m%d"),
              "income": 100.0, "floor": -50.0, "trades": 1} for i in range(900)]
    assert abs(step_days(daily) - 1.0) < 1e-9, step_days(daily)
    assert _day("20220601") == _day("2022-06-01"), "оба формата обязаны читаться"
    e3 = events(daily)                       # лаг и история выводятся сами
    assert e3["пар"] == 900 - 366 - 180, (e3["пар"],)
    assert independent(rows, 12) > 1.0
    txt = render(measure({"AAA": rows}), "тест")
    assert "НЕЗАВИСИМЫХ ГОДОВЫХ ОКОН" in txt and "бэктесте" in txt, txt[-300:]
    print("самопроверка t318_degrade_predicts: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--symbols", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t260_daily_runner as dr
    dr.PROFILE, dr.MONTHS_USED = a.profile, a.months
    legs = [s.strip().upper() for s in a.symbols.split(",") if s.strip()] or \
        ["AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
         "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD"]
    data = {}
    for s in legs:
        rows = dr.rows(s, a.profile)
        if len(rows) >= 2 * int(round(LAG_DAYS / max(1.0, step_days(rows)))):
            data[s] = rows
    if len(data) < 2:
        raise SystemExit("[T-318] ног с достаточной историей %d - мерить нечего "
                         "(на ногу нужно больше двух годовых лагов)" % len(data))
    res = measure(data)
    txt = render(res, a.profile)
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T318_degrade_predicts_%s.txt" % a.profile)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline=NL) as f:
        f.write(txt)
    if a.json:
        with io.open(a.json, "w", encoding="utf-8", newline=NL) as f:
            json.dump(res, f, ensure_ascii=False, indent=1, default=str)
    print(txt)
    print("отчёт: %s" % out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
