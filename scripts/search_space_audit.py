# -*- coding: utf-8 -*-
"""Аудит: объявленный диапазон поля против ФАКТИЧЕСКИ достижимого.

Класс ошибок, ради которого написано: «диапазон на самом деле не диапазон».
Найден 07.08.2026 на mult_stop - объявлен (0, 37), а другое поле
(max_open_orders, которое НЕ сэмплируется и стоит на 15) делало всё выше 15
невалидным. 79.5% бюджета оптимизации уходило в отсев, и это не падало, не
логировалось и не мешало отчётам выглядеть здоровыми.

Последствия такого бага тянутся дальше любого краша: кампания продолжает
работать, числа продолжают печататься, а поиск идёт по пятой части
пространства, о котором отчёт говорит как о целом.

ЧТО МЕРЯЕТСЯ. Для каждого активного поля рисуется N конфигов, и сравнивается
три множества:
    ОБЪЯВЛЕНО   - границы из _bounds_for / field_bounds;
    ВЫПАЛО      - что реально нарисовал сэмплер;
    ВЫЖИЛО      - что осталось после validate() (и, при --with-margin, после
                  проверки маржи).
Сигналы тревоги:
    ПОКРЫТИЕ    - какая доля объявленного диапазона достижима в ВАЛИДНЫХ
                  конфигах. Меньше 60% - объявленный диапазон вводит в
                  заблуждение;
    СДВИГ       - медиана выживших далеко от медианы выпавших: отсев
                  систематически срезает край, то есть поиск смещён;
    ЗАМОРОЖЕНО  - поле объявлено настраиваемым, но принимает одно значение;
    ВЫРОЖДЕНО   - lo >= hi.

  python -X utf8 scripts/search_space_audit.py
  python -X utf8 scripts/search_space_audit.py --symbol XAUUSD -n 600
"""
from __future__ import annotations

import argparse
import collections
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import optuna                                            # noqa: E402

from python_bridge.config import SupervisorConfig        # noqa: E402
from python_bridge.search_space import (                 # noqa: E402
    DEFAULT_ACTIVE_FIELDS, _bounds_for, suggest_config)

optuna.logging.set_verbosity(optuna.logging.WARNING)

COVERAGE_ALARM = 0.60      # ниже этого объявленный диапазон вводит в заблуждение
SHIFT_ALARM = 0.25         # сдвиг медианы в долях объявленного диапазона

# ОСОЗНАННЫЕ сужения: поле физически ограничено ДРУГИМ полем, и статическая
# запись в AUTHOR_RANGES этого выразить не может. Держим списком с причиной,
# а не поднимаем порог - иначе рядом с обоснованным сужением спрячется
# случайное, и мы снова будем искать в пятой части пространства, не зная
# об этом.
EXPECTED_NARROWING = {
    "mult_stop_base_buy":
        "потолок = max_open_orders_base_buy этого конфига (EA: MultStop <= "
        "MaxOpenOrders). У базового конфига это 15, у сета GBPJPY было 38 - "
        "то есть верхняя граница УСЛОВНА и числом в AUTHOR_RANGES не "
        "выражается. Связано в suggest_config (коммит 1626018).",
    "mult_stop_base_sell":
        "то же для стороны sell",
    "mult_start_base_buy":
        "тот же потолок max_open_orders; в базовом диапазоне (2..8) он не "
        "задевается, связка стоит на случай меньшего max_open_orders",
    "mult_start_base_sell":
        "то же для стороны sell",
}


def audit(symbol: str, n: int, fields: tuple, with_margin: bool) -> dict:
    study = optuna.create_study(directions=["maximize", "maximize"])
    base = SupervisorConfig(symbol, "M1")
    drawn: dict[str, list] = collections.defaultdict(list)
    survived: dict[str, list] = collections.defaultdict(list)
    reasons: collections.Counter = collections.Counter()
    n_ok = 0

    for _ in range(n):
        t = study.ask()
        cfg = suggest_config(t, symbol, "M1", False,
                             active_fields=fields, baseline=base)
        vals = {f: getattr(cfg, f, None) for f in fields}
        for f, v in vals.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                drawn[f].append(float(v))
        problems = cfg.validate()
        if not problems and with_margin:
            try:
                from python_bridge.margin_check import check_both_sides
                from python_bridge import symbol_spec
                spec = symbol_spec.get(symbol)
                res = check_both_sides(
                    cfg, deposit=10000.0, leverage=500, price=1.0,
                    pip_size=spec.pip_size,
                    contract_size=spec.usd_per_unit_per_lot,
                    safety_fraction=0.5)
                if any(not r.safe for r in res.values()):
                    problems = ["margin"]
            except Exception:                            # noqa: BLE001
                pass
        if problems:
            for p in problems:
                key = ("маржа" if "margin" in p or "floating" in p
                       else p.split("(")[0].strip()[:46])
                reasons[key] += 1
        else:
            n_ok += 1
            for f, v in vals.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    survived[f].append(float(v))
        study.tell(t, [1.0, 1.0])

    return {"drawn": drawn, "survived": survived, "reasons": reasons,
            "n": n, "ok": n_ok}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("-n", type=int, default=400)
    ap.add_argument("--with-margin", action="store_true",
                    help="учитывать и проверку маржи (она зависит от депозита)")
    a = ap.parse_args()

    r = audit(a.symbol, a.n, DEFAULT_ACTIVE_FIELDS, a.with_margin)
    print(f"символ {a.symbol}, жребиев {r['n']}, валидных {r['ok']} "
          f"({100 * r['ok'] / r['n']:.0f}%)")
    if r["reasons"]:
        print("причины отсева:")
        for k, c in r["reasons"].most_common(6):
            print(f"   {c:5d}  {k}")

    print(f"\n{'поле':<34} {'объявлено':>15} {'выжило':>15} {'покрытие':>9} {'сдвиг':>7}")
    alarms = []
    expected = []
    for f in sorted(DEFAULT_ACTIVE_FIELDS):
        d, s = r["drawn"].get(f), r["survived"].get(f)
        if not d:
            continue
        try:
            lo, hi = _bounds_for(f, a.symbol)
        except Exception:                                # noqa: BLE001
            continue
        width = float(hi) - float(lo)
        if width <= 0:
            alarms.append((f, "ВЫРОЖДЕНО", f"границы {lo}..{hi}"))
            continue
        if not s:
            alarms.append((f, "НЕТ ВЫЖИВШИХ", "ни один валидный конфиг не содержит поля"))
            continue
        s_lo, s_hi = min(s), max(s)
        cov = (s_hi - s_lo) / width
        d_med = sorted(d)[len(d) // 2]
        s_med = sorted(s)[len(s) // 2]
        shift = abs(s_med - d_med) / width
        mark = ""
        if len(set(s)) == 1:
            mark = " ЗАМОРОЖЕНО"
            alarms.append((f, "ЗАМОРОЖЕНО", f"единственное значение {s[0]:g}"))
        elif cov < COVERAGE_ALARM:
            if f in EXPECTED_NARROWING:
                mark = " (сужение осознанное)"
                expected.append((f, cov, EXPECTED_NARROWING[f]))
            else:
                mark = " <-- УЗКО"
                alarms.append((f, "ПОКРЫТИЕ", f"{cov:.0%} объявленного "
                                              f"({lo:g}..{hi:g} -> {s_lo:g}..{s_hi:g})"))
        if shift > SHIFT_ALARM:
            mark += " <-- СДВИГ"
            alarms.append((f, "СДВИГ", f"медиана {d_med:g} -> {s_med:g} "
                                       f"({shift:.0%} ширины)"))
        print(f"{f:<34} {f'{lo:g}..{hi:g}':>15} {f'{s_lo:g}..{s_hi:g}':>15} "
              f"{cov:>8.0%} {shift:>6.0%}{mark}")

    print()
    if expected:
        print("ОСОЗНАННЫЕ сужения (не ошибки, но объявленный диапазон шире реального):")
        for f, cov, why in expected:
            print(f"   {f}: достижимо {cov:.0%} - {why}")
        print()
    if alarms:
        print(f"НАЙДЕНО ПРОБЛЕМ: {len(alarms)}")
        for f, kind, det in alarms:
            print(f"   [{kind}] {f}: {det}")
        print("\nПОКРЫТИЕ ниже 60% означает, что объявленный диапазон ВРЁТ: часть")
        print("его недостижима, и отчёт о «поиске в диапазоне X» описывает не то,")
        print("что происходило. СДВИГ означает, что отсев срезает край -")
        print("систематически, а не случайно.")
    else:
        print("ЧИСТО: каждое активное поле достижимо в валидных конфигах на")
        print("большей части объявленного диапазона, систематического среза нет.")
    return 1 if alarms else 0


if __name__ == "__main__":
    raise SystemExit(main())
