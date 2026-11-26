# -*- coding: utf-8 -*-
"""Просмотреть и подписать ПРАЗДНИЧНЫЕ дыры в окнах прогона - остальное нет.

ЗАЧЕМ. Гейт данных требует, чтобы каждую дыру кто-то посмотрел. Дыры бывают
двух совершенно разных родов, и разница принципиальна:

    ЗАКРЫТИЕ РЫНКА - данных нет, потому что торгов не было. Ни брокер, ни
        кто-либо ещё их не восполнит: восполнять нечего. Подписывать можно;
    ПРОПУСК ИСТОРИИ - торги шли, а данных у нас нет. Вот на таком считать
        нельзя, и подпись здесь была бы обманом себя.

Разбирать это вручную по одному окну - путь в цикл «упало, сбросил, упало»:
у каждого фолда своё окно, продлённое грацией, и каждое спотыкается по разу.
Здесь один упреждающий проход по всем окнам прогона ДО его запуска.

ЗОЛОТО И ВАЛЮТЫ ЗАКРЫВАЮТСЯ РАЗНЫМИ ПРАЗДНИКАМИ. У металлов идёт
американская сессия, поэтому у XAUUSD закрыты День Мартина Лютера Кинга и
День президентов - у валютных пар этих дыр нет вовсе. Список праздников
считается, а не вбивается: третий понедельник января, третий февраля,
последний май, 4 июля, первый сентябрьский, четвёртый четверг ноября.

ЧТО НЕ ПОДПИСЫВАЕТСЯ НИКОГДА: дыра, не попавшая ни в один праздник. Такие
перечисляются, и прогон на них не пойдёт, пока человек не решит отдельно.

КОГДА ЭТОТ ИНСТРУМЕНТ НУЖЕН, а когда нет (важно, 08.08.2026 вечер).
Авто-разбор в tick_cache сам штампует окно, если КАЖДАЯ дыра либо помечена
праздником самим детектором, либо является коротким ролловером. Пока это так,
подписывать руками НЕ НАДО - и не поможет: воркер скачивает нужное ему точное
окно заново, свежий отчёт приходит без подписи, а ручная подпись остаётся на
другом файле. Подписал - скачал - отказ, по кругу; я прошёл его трижды.

Инструмент остаётся для случая, когда авто-разбор ОТКАЗАЛ: он показывает, за
что именно, и позволяет принять решение по непраздничной дыре осознанно.

И ЕЩЁ: СПИСОК ПРАЗДНИКОВ ЗДЕСЬ СЛАБЕЕ ДЕТЕКТОРНОГО. Детектор разметил
Juneteenth, которого в этом файле нет. Там, где у дыры есть метка детектора,
верить надо ей, а не перечню ниже - он писался под конкретный разбор золота и
полным не является.

  python -X utf8 scripts/review_fold_windows.py --run T13R_XAUUSD
  python -X utf8 scripts/review_fold_windows.py --run T13R_XAUUSD --apply
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

from python_bridge import tick_cache as tc                   # noqa: E402

# Рождество и Новый год закрывают ВСЁ, включая FX.
_YEAR_END = {(12, 22), (12, 23), (12, 24), (12, 25), (12, 26),
             (12, 29), (12, 30), (12, 31), (1, 1), (1, 2)}


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    """n-й weekday месяца (n=-1 - последний)."""
    days = [d for d in range(1, calendar.monthrange(year, month)[1] + 1)
            if dt.date(year, month, d).weekday() == weekday]
    return dt.date(year, month, days[n if n < 0 else n - 1])


def easter(year: int) -> dt.date:
    """Пасха по григорианскому календарю (анонимный алгоритм).

    ПАСХА ПОДВИЖНА, и её отсутствие в списке стоило мне ложного вывода:
    дыра 69.8 ч от 29.03.2024 была объявлена «НЕ ПРАЗДНИК», хотя это
    Страстная пятница и пасхальный уик-энд - крупнейшее закрытие рынка
    после Рождества. Вбить его датами нельзя, только вычислить.
    """
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


# Окно суточного ролловера: короткий технический перерыв брокера на
# границе суток. Класс УЗКИЙ по построению - иначе он стал бы лазейкой, в
# которую пролезет любой пропуск истории. Граница по длине жёсткая: реальный
# ролловер это десятки минут, не часы.
_ROLLOVER_HOURS = {21, 22, 23, 0, 1}
_ROLLOVER_MAX_H = 2.5


def market_holidays(year: int, us_session: bool) -> dict[dt.date, str]:
    """Праздники, закрывающие рынок. Пасхальные - для всех, американские -
    только там, где идёт американская сессия (металлы)."""
    e = easter(year)
    out = {e - dt.timedelta(days=2): "Страстная пятница",
           e + dt.timedelta(days=1): "Пасхальный понедельник"}
    if us_session:
        out.update({
            _nth_weekday(year, 1, 0, 3): "День Мартина Лютера Кинга",
            _nth_weekday(year, 2, 0, 3): "День президентов",
            _nth_weekday(year, 5, 0, -1): "День памяти",
            dt.date(year, 7, 4): "День независимости",
            _nth_weekday(year, 9, 0, 1): "День труда",
            _nth_weekday(year, 11, 3, 4): "День благодарения",
        })
    return out


def classify(gap: dict, us_session: bool) -> str | None:
    """Название причины, или None если дыра ничем не объясняется."""
    try:
        d = dt.datetime.fromisoformat(str(gap.get("start"))[:19])
    except Exception:                                        # noqa: BLE001
        return None
    hours = float(gap.get("duration_hours") or 0)
    if (d.month, d.day) in _YEAR_END:
        return "Рождество/Новый год"
    hol = market_holidays(d.year, us_session)
    # дыра могла начаться в канун праздника (ранний закрытый рынок)
    for delta in (0, 1):
        why = hol.get(d.date() + dt.timedelta(days=delta))
        if why:
            return why if delta == 0 else f"канун: {why}"
    if d.hour in _ROLLOVER_HOURS and hours <= _ROLLOVER_MAX_H:
        return f"окно суточного ролловера ({hours:.1f} ч)"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--grace-days", type=int, default=21,
                    help="грация, на которую воркер продлевает окно OOS")
    ap.add_argument("--date-from", default=None,
                    help="считать окна из параметров прогона, а не из состояния")
    ap.add_argument("--date-to", default=None)
    ap.add_argument("--is-months", type=int, default=18)
    ap.add_argument("--oos-months", type=int, default=3)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    st = json.load(open(os.path.join(CATALOG, a.run, "wf_state.json"),
                        encoding="utf-8"))
    # ОКНА СЧИТАЕМ САМИ, а не берём из состояния. В состоянии есть только те
    # фолды, до которых прогон уже дошёл: на момент первой проверки золота
    # там было 4 из 10, и «упреждающий» проход остался бы реактивным -
    # остальные шесть споткнулись бы каждый по разу.
    import importlib.util
    import re
    if a.date_from and a.date_to:
        _spec = importlib.util.spec_from_file_location(
            "wf_folds", os.path.join(ROOT, "scripts", "walk_forward.py"))
        _wf = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_wf)
        folds = _wf._folds(dt.datetime.fromisoformat(a.date_from),
                           dt.datetime.fromisoformat(a.date_to),
                           a.is_months, a.oos_months)
        # ПРОВЕРЯТЬ НАДО И IS, И OOS. Кампания считается на окне IS
        # (18 месяцев), а плечи чемпионов - на OOS (3 месяца), и гейт стоит
        # на обоих путях. Первая версия смотрела только OOS, и прогон золота
        # исправно падал на предполётной проверке КАМПАНИИ с exit 2, пока я
        # думал, что данные уже разобраны.
        st = {"folds": {}}
        for i, (is_s, is_e, oos_e) in enumerate(folds):
            st["folds"][f"fold{i}.IS"] = {"oos": [is_s.strftime("%Y-%m-%d"),
                                                  is_e.strftime("%Y-%m-%d")]}
            st["folds"][f"fold{i}.OOS"] = {"oos": [is_e.strftime("%Y-%m-%d"),
                                                   oos_e.strftime("%Y-%m-%d")]}
        print(f"окна посчитаны из параметров: {len(folds)} фолдов "
              f"({len(st['folds'])} окон - IS и OOS каждого)")
    m = re.search(r"_([A-Z]{6})$", a.run)
    if not m:
        raise SystemExit(f"не понять символ из имени {a.run}")
    sym = m.group(1)
    # Металлы и индексы живут в американской сессии; валютные пары - нет.
    us = not re.fullmatch(r"[A-Z]{3}[A-Z]{3}", sym) or sym.startswith(("XAU", "XAG"))
    print(f"символ {sym}, американские праздники учитываются: {'да' if us else 'нет'}")

    signed = clean = blocked = 0
    def _order(k):
        # ключи бывают "fold3" и "fold3.IS" - сортируем числом фолда,
        # затем IS перед OOS, как их и считает прогон
        base = k.split(".")[0].replace("fold", "")
        return (int(base) if base.isdigit() else 0, 0 if k.endswith(".IS") else 1)

    for key in sorted((st.get("folds") or {}), key=_order):
        v = st["folds"][key]
        oos = v.get("oos") or []
        if len(oos) != 2:
            continue
        d_from = dt.datetime.fromisoformat(oos[0][:10])
        d_to = (dt.datetime.fromisoformat(oos[1][:10])
                + dt.timedelta(days=a.grace_days))
        try:
            tc.assert_data_verified(sym, d_from, d_to)
            clean += 1
            print(f"  {key} {d_from:%Y-%m-%d}..{d_to:%Y-%m-%d}: проходит")
            continue
        except tc.UnverifiedDataError:
            pass
        q = tc.load_quality(sym, d_from, d_to) or \
            tc._covering_quality(sym, d_from, d_to, tc._DEFAULT_CACHE_DIR) or {}
        gaps = q.get("gaps") or []
        bad = []
        print(f"  {key} {d_from:%Y-%m-%d}..{d_to:%Y-%m-%d}: дыр {len(gaps)}")
        for g in gaps:
            why = classify(g, us)
            h = g.get("duration_hours") or 0
            s = str(g.get("start"))[:16]
            print(f"      {s} {h:>6.1f} ч  - {why or 'НЕ ПРАЗДНИК'}")
            if not why:
                bad.append((s, h))
        if bad:
            blocked += 1
            print(f"      => НЕ ПОДПИСЫВАЮ: {len(bad)} непраздничных дыр")
            continue
        if not a.apply:
            signed += 1
            print("      => подписал бы (все дыры праздничные)")
            continue
        tc.mark_verified(sym, d_from, d_to,
                         verified_by=f"праздничные закрытия, просмотрено "
                                     f"{dt.date.today():%d.%m.%Y}")
        signed += 1
        print("      => ПОДПИСАНО")

    print(f"\nпроходили сразу: {clean} | подписано: {signed} | "
          f"заблокировано непраздничными дырами: {blocked}")
    if blocked:
        print("\nЗаблокированные окна прогон НЕ пройдёт, и это правильно: там")
        print("торги шли, а данных нет. Чинить перекачкой (tick_doctor --repair)")
        print("или решать отдельно, а не подписывать заодно с праздниками.")
    if not a.apply and signed:
        print("\nЭто был ПОКАЗ. Повторить с --apply.")
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
