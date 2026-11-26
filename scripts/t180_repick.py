#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-180: перевыбор чемпиона БЕЗ вырожденных конфигов, без единого прогона.

ЗАЧЕМ. max_lot * lots_base округляется на сетку объёма 0.01, и ниже половины
шага даёт 0.00: каждое добавление колена на этой стороне книжится нулевым
объёмом, сторона не торгует, просадки не даёт, пол выходит маленьким - а
целевая функция делит на пол. Поэтому отбор не встретил такие конфиги
случайно, он их ИСКАЛ: среди верхушки 100 по доход/пол в V6_EURCAD_V2 их
было 100 из 100 при 43 процентах по каталогу.

ЧТО СЧИТАЕТ ЭТОТ ПРИБОР. Для каждого каталога: кто был чемпионом по
действующему критерию, кто им станет среди ЧИСТЫХ карточек, и сколько чистых
вообще осталось. Последнее печатается не для красоты: чемпион, выбранный из
десятка уцелевших, - это не тот же выбор, что из двух тысяч, и такой
приговор обязан читаться как слабый.

Прогонов НОЛЬ: всё берётся из уже оплаченных карточек. Ноги новым чемпионам
считает отдельный шаг - и только тем символам, у кого чемпион сменился.
"""
import argparse
import json
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOLUME_STEP = 0.01


def normalized(coef, lots) -> float:
    return round(float(coef) * float(lots) + 1e-12, 2)


def degenerate_sides(cfg: dict) -> list:
    """Стороны, у которых потолок лестницы нормируется в НОЛЬ."""
    bad = []
    for s in ("buy", "sell"):
        ml = cfg.get("max_lot_base_%s" % s)
        lo = cfg.get("lots_base_%s" % s)
        if ml is None or lo is None:
            continue
        if normalized(ml, lo) == 0.0:
            bad.append(s)
    return bad


def floor_of(tr: dict):
    hc = tr.get("hourly_curves") or {}
    worst = None
    for key in ("long", "short"):
        fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
              if x is not None]
        if fm:
            worst = (worst or 0.0) + min(fm)
    return abs(worst) if worst is not None else None


def scan(catalog: str) -> dict:
    old = clean = None
    n = n_clean = 0
    for e in os.scandir(catalog):
        if not (e.is_file() and e.name.endswith(".json")
                and not e.name.startswith("_")):
            continue
        try:
            d = json.load(io.open(e.path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tr = (d.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        cfg = d.get("config") or {}
        liq = m.get("net_profit_liquidation")
        fl = floor_of(tr)
        if liq is None or not fl or not cfg:
            continue
        n += 1
        ipf = float(liq) / fl
        rid = d.get("run_id") or e.name
        if old is None or ipf > old[1]:
            old = (rid, ipf, float(liq), fl)
        if not degenerate_sides(cfg):
            n_clean += 1
            if clean is None or ipf > clean[1]:
                clean = (rid, ipf, float(liq), fl)
    return {"catalog": os.path.basename(catalog), "n": n, "n_clean": n_clean,
            "old": old, "clean": clean}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--glob", nargs="*",
                    default=["run_catalog/V6_*_V2", "run_catalog/V7_*_V3"])
    ap.add_argument("--out", default="run_catalog/T180_REPICK/repick.json")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        assert normalized(0.28, 0.01) == 0.0, "кап 0.28 на лоте 0.01 = ноль"
        assert normalized(0.28, 0.02) == 0.01, "на лоте 0.02 уже торгует"
        assert degenerate_sides(
            {"max_lot_base_buy": 0.28, "lots_base_buy": 0.01}) == ["buy"]
        assert degenerate_sides(
            {"max_lot_base_buy": 5.7, "lots_base_buy": 0.02}) == []
        # отсутствие поля - НЕ вырожденность: молчание не улика
        assert degenerate_sides({"lots_base_buy": 0.01}) == []
        assert floor_of({"hourly_curves": {
            "long": {"floating_min": [0.0, -100.0]},
            "short": {"floating_min": [0.0, -20.0]}}}) == 120.0
        assert floor_of({}) is None
        print("самопроверка t180_repick: OK (арифметика вырождения, "
              "отсутствие поля не улика, пол суммой сторон)")
        return 0

    import glob as _g
    cats = []
    for pat in a.glob:
        cats.extend(sorted(_g.glob(os.path.join(ROOT, pat))))
    if not cats:
        print("ОТКАЗ: каталогов не найдено")
        return 1
    rows = []
    print("каталог                 старый чемпион  новый (чистый)  "
          "доход/пол стар -> нов   чистых из всех")
    for c in cats:
        r = scan(c)
        if not r["old"]:
            print("%-22s пропущен: нет карточек с полом и деньгами"
                  % r["catalog"])
            continue
        rows.append(r)
        cl = r["clean"]
        changed = (not cl) or cl[0] != r["old"][0]
        mark = "  <-- СМЕНА" if changed else ""
        if not cl:
            print("%-22s %-15s %-15s %8.3f ->      -    %5d из %5d  "
                  "<-- ЧИСТЫХ НЕТ ВООБЩЕ"
                  % (r["catalog"], r["old"][0][:8], "-", r["old"][1],
                     r["n_clean"], r["n"]))
            continue
        weak = "  (СЛАБЫЙ ВЫБОР: чистых < 50)" if r["n_clean"] < 50 else ""
        print("%-22s %-15s %-15s %8.3f -> %7.3f  %5d из %5d%s%s"
              % (r["catalog"], r["old"][0][:8], cl[0][:8], r["old"][1],
                 cl[1], r["n_clean"], r["n"], mark, weak))
    os.makedirs(os.path.join(ROOT, os.path.dirname(a.out)), exist_ok=True)
    json.dump(rows, io.open(os.path.join(ROOT, a.out), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    ch = sum(1 for r in rows
             if (not r["clean"]) or r["clean"][0] != r["old"][0])
    print()
    print("ИТОГ: каталогов %d, чемпион сменился у %d" % (len(rows), ch))
    print("Ноги считать ТОЛЬКО сменившимся - у остальных приговор в силе.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
