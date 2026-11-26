# -*- coding: utf-8 -*-
"""Совместная ПЛАВАЮЩАЯ просадка корзины - то, чего у нас не было (Т33).

ЗАЧЕМ. Все выводы по корзине стояли на РЕАЛИЗОВАННЫХ квартальных итогах.
Насколько это не то же самое, показал первый же пересчёт: у USDCAD fold9
итог квартала -99.54, а худший плавающий ВНУТРИ квартала -666. В 6.7 раза
глубже. Для сеточно-мартингейльного счёта путь и задаёт требуемый капитал.

ЧТО СЧИТАЕТСЯ. По каждому OOS-окну берутся почасовые кривые чемпионов всех
ног, складываются по часам и ищется минимум суммы: насколько глубоко
корзина уходила под воду ОДНОВРЕМЕННО. Рядом - пиковая суммарная маржа:
без неё нельзя судить о близости к стоп-ауту.

ЧЕГО ЭТО НЕ ДАЁТ, и это надо держать в голове:
  * ноги считались КАЖДАЯ НА СВОЁМ счёте, а сумма их кривых - лишь
    приближение одного общего счёта. В настоящем совместном прогоне маржа
    общая, и стоп-аут одной ноги задевает остальные - то есть реальность
    в стрессе ХУЖЕ этой оценки, а не лучше;
  * это плавающий результат, а не полная кривая эквити: реализованная
    часть накапливается отдельно;
  * ретроспектива на одной истории.

Поэтому число отсюда - нижняя граница требуемого капитала, а не ответ.
Настоящий ответ даёт прогон корзины одним счётом через interleaved-раннер.

  python -X utf8 scripts/joint_drawdown.py --legs T3_USDCAD T3_GBPUSD T3_EURCAD
  python -X utf8 scripts/joint_drawdown.py --legs T3_USDCAD T3_GBPUSD T3_EURCAD T13R_GBPJPY
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")


def leg_curves(run: str) -> dict[str, dict]:
    """окно -> кривая чемпиона этой ноги."""
    run_dir = os.path.join(CATALOG, run)
    p = os.path.join(run_dir, "wf_state.json")
    try:
        st = json.load(open(p, encoding="utf-8"))
    except Exception:                                        # noqa: BLE001
        return {}
    out = {}
    for key, v in (st.get("folds") or {}).items():
        oos = v.get("oos") or []
        champ = (v.get("is_top") or [{}])[0].get("run_id")
        if len(oos) != 2 or not champ:
            continue
        f = os.path.join(run_dir, f"{key}_OOS_curves", f"{champ}.json")
        if not os.path.exists(f):
            continue
        try:
            out[f"{oos[0][:10]}..{oos[1][:10]}"] = json.load(open(f, encoding="utf-8"))
        except Exception:                                    # noqa: BLE001
            continue
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--legs", nargs="+", required=True)
    a = ap.parse_args()

    per_leg = {r: leg_curves(r) for r in a.legs}
    missing = [r for r, c in per_leg.items() if not c]
    if missing:
        print("НЕТ КРИВЫХ у ног: " + ", ".join(missing))
        print("Добрать: python -X utf8 scripts/backfill_oos_curves.py "
              "--runs " + " ".join(missing) + " --champions-only")
        if len(missing) == len(a.legs):
            return 1

    windows = set.intersection(*(set(c) for c in per_leg.values() if c))
    if not windows:
        print("нет ни одного окна, покрытого ВСЕМИ ногами")
        return 1

    print(f"ноги: {', '.join(a.legs)}")
    print(f"\n{'OOS-окно':<26}{'худший СОВМЕСТНЫЙ':>19}{'сумма худших':>14}"
          f"{'маржа пик':>11}{'часов':>7}")
    worst_all, worst_win = 0.0, None
    rows = []
    for w in sorted(windows):
        # выравнивание по ЧАСУ: у ног разные тики, но час общий
        by_hour: dict[int, float] = {}
        marg: dict[int, float] = {}
        indep = 0.0
        for r in a.legs:
            c = per_leg[r].get(w)
            if not c:
                continue
            he, fm = c["hour_epoch"], c["floating_min"]
            mc = c.get("margin_close") or []
            lo = 0.0
            for i, h in enumerate(he):
                v = fm[i] if i < len(fm) else None
                if v is None:
                    continue
                by_hour[h] = by_hour.get(h, 0.0) + float(v)
                lo = min(lo, float(v))
                if i < len(mc) and mc[i] is not None:
                    marg[h] = marg.get(h, 0.0) + float(mc[i])
            indep += lo
        if not by_hour:
            continue
        joint = min(by_hour.values())
        peak_m = max(marg.values()) if marg else 0.0
        rows.append((w, joint, indep, peak_m, len(by_hour)))
        if joint < worst_all:
            worst_all, worst_win = joint, w
        print(f"{w:<26}{joint:>19.0f}{indep:>14.0f}{peak_m:>11.0f}{len(by_hour):>7}")

    print()
    if worst_win:
        print(f"ХУДШАЯ СОВМЕСТНАЯ ПЛАВАЮЩАЯ ПРОСАДКА: {worst_all:.0f} "
              f"в окне {worst_win}")
    print("\n«худший СОВМЕСТНЫЙ» - минимум СУММЫ по часам: насколько глубоко")
    print("корзина уходила под воду ОДНОВРЕМЕННО. «сумма худших» складывает")
    print("минимумы ног по отдельности - он всегда не мельче, и разница между")
    print("столбцами и есть та выгода, ради которой корзину собирают.")
    print("\nОГОВОРКА: ноги считались КАЖДАЯ НА СВОЁМ счёте. В настоящем")
    print("совместном прогоне маржа общая и стоп-аут одной ноги задевает")
    print("остальные - реальность в стрессе ХУЖЕ этой оценки, а не лучше.")
    print("Это нижняя граница требуемого капитала, а не ответ.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
