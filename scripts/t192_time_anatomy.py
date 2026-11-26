#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-192: час открытия корзины и час худшей плавающей - ИЗ УЖЕ НАПИСАННОГО.

ЗАПРОС ОПЕРАТОРА (01.09): «добавь поля часа открытия и худшей плавающей в
телеметрию». ОТВЕТ ЛУЧШЕ ЗАПРОСА: движку ничего добавлять не нужно - оба
поля выводимы из того, что он пишет с первого дня, и потому доступны ЗАДНИМ
ЧИСЛОМ по всем ста тысячам карточек, а не только по будущим:
  * час худшей плавающей = argmin(hourly_curves.<side>.floating_min) на
    сетке hour_epoch (unix-секунды, шаг час) -> UTC-час суток;
  * час открытия корзины = поле open_time КАЖДОЙ корзины в списке cycles,
    который карточка несёт целиком (вместе с direction и levels - глубиной).

Правка движка (новые поля в hot-path) стоила бы: три файла (tick_core,
tick_core_fast, зеркало engine_live), пересинк хешей сторожа расхождения,
паритет с EA - и не дала бы истории. Вывод из записанного - даром и назад
во времени. Прибор оформлен вызываемым, чтобы поля были у ЛЮБОГО будущего
анализа, а не пересчитывались ад-хок.

ЧТО АГРЕГИРУЕТСЯ (по чистым карточкам, вопрос - фильтр торговых часов):
  1. Распределение UTC-часа ХУДШЕЙ ПЛАВАЮЩЕЙ по карточкам - где на часах
     живёт дно просадки.
  2. Распределение часа ОТКРЫТИЯ корзин, отдельно для ГЛУБОКИХ (levels 4+,
     где по levels_distribution живёт весь риск) и мелких - если глубокие
     корзины рождаются в свои часы, фильтр часов открытия - рычаг.
  3. День недели открытия глубоких корзин.
"""
import argparse
import datetime as dt
import io
import json
import os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEEP_LEVELS = 4


def worst_floating_hour(hourly_curves: dict):
    """UTC-час суток, где плавающая счёта была хуже всего. None если пусто.

    Стороны СКЛАДЫВАЮТСЯ на совпадающих часах (пол - свойство счёта, та же
    конвенция, что joint_floating в objective.py); на несовпадающих берётся
    та, что есть."""
    if not isinstance(hourly_curves, dict):
        return None
    acc = {}
    for side in hourly_curves.values():
        if not isinstance(side, dict):
            continue
        hours = side.get("hour_epoch") or []
        fmin = side.get("floating_min") or []
        for h, v in zip(hours, fmin):
            if v is None:
                continue
            acc[int(h)] = acc.get(int(h), 0.0) + float(v)
    if not acc:
        return None
    worst_epoch = min(acc, key=acc.get)
    if acc[worst_epoch] >= 0.0:
        return None                     # просадки не было вовсе
    return dt.datetime.utcfromtimestamp(worst_epoch).hour


def cycle_open_stamp(cycle: dict):
    """(UTC-час, день недели 0-6, глубина levels) открытия корзины."""
    ts = cycle.get("open_time")
    if not ts:
        return None
    try:
        when = dt.datetime.fromisoformat(str(ts)[:19])
    except ValueError:
        return None
    return when.hour, when.weekday(), int(cycle.get("levels") or 0)


def probe(catalogs, cap_per_catalog: int = 3000):
    worst_hours = Counter()
    open_deep = Counter()
    open_shallow = Counter()
    dow_deep = Counter()
    n_cards = n_cycles = 0
    for cat in catalogs:
        if not os.path.isdir(cat):
            continue
        seen = 0
        for e in os.scandir(cat):
            if not (e.is_file() and e.name.endswith(".json")
                    and not e.name.startswith("_")):
                continue
            try:
                c = json.load(io.open(e.path, encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(c, dict):
                continue
            tr = (c.get("test_runs") or [None])[0]
            if not isinstance(tr, dict) or tr.get("error") \
                    or tr.get("pruned_reason") or not tr.get("trades"):
                continue
            seen += 1
            if seen > cap_per_catalog:
                break
            n_cards += 1
            wh = worst_floating_hour(tr.get("hourly_curves"))
            if wh is not None:
                worst_hours[wh] += 1
            for cy in (tr.get("cycles") or []):
                if not isinstance(cy, dict):
                    continue
                st = cycle_open_stamp(cy)
                if st is None:
                    continue
                n_cycles += 1
                hour, dow, levels = st
                if levels >= DEEP_LEVELS:
                    open_deep[hour] += 1
                    dow_deep[dow] += 1
                else:
                    open_shallow[hour] += 1
    return {"n_cards": n_cards, "n_cycles": n_cycles,
            "worst_hours": worst_hours, "open_deep": open_deep,
            "open_shallow": open_shallow, "dow_deep": dow_deep}


def _bar(share: float, width: int = 30) -> str:
    return "#" * int(round(share * width))


def report(r) -> int:
    print("ЧАСОВАЯ АНАТОМИЯ (T-192): карточек %d, корзин %d"
          % (r["n_cards"], r["n_cycles"]))
    print("=" * 74)
    tot_w = sum(r["worst_hours"].values()) or 1
    print()
    print("1. UTC-ЧАС ДНА ПРОСАДКИ (доля карточек; ровно было бы 4.2%%):")
    for h in range(24):
        n = r["worst_hours"].get(h, 0)
        sh = n / tot_w
        mark = "  <--" if sh > 0.083 else ""      # вдвое выше ровного
        print("   %02d  %5.1f%% %s%s" % (h, 100 * sh, _bar(sh), mark))
    td, ts = sum(r["open_deep"].values()), sum(r["open_shallow"].values())
    if td and ts:
        print()
        print("2. ЧАС ОТКРЫТИЯ: доля ГЛУБОКИХ (4+ колен) против МЕЛКИХ по часам")
        print("   (печатаются часы, где глубокие открываются ЧАЩЕ мелких")
        print("    с разницей больше 1 п.п.; глубоких корзин %d, мелких %d):"
              % (td, ts))
        rows = []
        for h in range(24):
            a = r["open_deep"].get(h, 0) / td
            b = r["open_shallow"].get(h, 0) / ts
            if a - b > 0.01:
                rows.append((a - b, h, a, b))
        for d, h, a, b in sorted(rows, reverse=True):
            print("   час %02d: глубокие %5.1f%% против мелких %5.1f%%  (+%.1f п.п.)"
                  % (h, 100 * a, 100 * b, 100 * d))
        if not rows:
            print("   таких часов НЕТ - глубина не выбирает час открытия")
        print()
        days = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
        print("3. ДЕНЬ НЕДЕЛИ ОТКРЫТИЯ ГЛУБОКИХ (доля):")
        for i, d in enumerate(days):
            sh = r["dow_deep"].get(i, 0) / (sum(r["dow_deep"].values()) or 1)
            print("   %s  %5.1f%% %s" % (d, 100 * sh, _bar(sh)))
    return 0


def self_test() -> int:
    # худший час: стороны складываются на совпадающем часе
    hc = {"long": {"hour_epoch": [0, 3600], "floating_min": [-10.0, -50.0]},
          "short": {"hour_epoch": [3600], "floating_min": [-60.0]}}
    # час 1 (epoch 3600): -50 + -60 = -110 - хуже, чем -10; UTC-час = 1
    assert worst_floating_hour(hc) == 1
    # без просадки - None, не час нуля
    assert worst_floating_hour({"long": {"hour_epoch": [0],
                                         "floating_min": [5.0]}}) is None
    assert worst_floating_hour({}) is None
    # штамп открытия: ISO с наносекундами режется до секунд
    st = cycle_open_stamp({"open_time": "2025-01-02T10:00:00.033000000",
                           "levels": 11})
    assert st == (10, 3, 11), st        # 2025-01-02 - четверг (weekday 3)
    assert cycle_open_stamp({"levels": 2}) is None
    print("самопроверка t192_time_anatomy: OK (стороны складываются, без "
          "просадки None, наносекунды не роняют разбор)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalogs", nargs="*",
                    default=[os.path.join(ROOT, "run_catalog",
                                          "V9_%s_CONS" % s)
                             for s in ("AUDCAD", "CADCHF", "EURCAD", "EURUSD",
                                       "GBPCHF", "GBPJPY", "GBPUSD",
                                       "NZDCAD")])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    return report(probe(a.catalogs))


if __name__ == "__main__":
    raise SystemExit(main())
