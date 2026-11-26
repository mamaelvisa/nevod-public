# -*- coding: utf-8 -*-
"""Чемпион против ансамбля - по ВСЕМ прогонам, а не по двум.

ЗАЧЕМ (Т28). Параллельный учёт ансамбля добавлен в walk_forward 07.08.2026,
поэтому его несут всего два прогона - и они спорят: у CADJPY ансамбль лучше
на 2745, у GBPJPY хуже на 10946. На двух наблюдениях это не ответ.

Но пересчитывать ничего не нужно: обе величины выводятся из уже
сохранённых oos_rows, которые есть у КАЖДОГО завершённого прогона. Ответ
лежал в картотеке всё это время.

ЧТО СЧИТАЕТСЯ по каждому фолду:
    ЧЕМПИОН   OOS-результат is_top[0] - то, что реально развернули бы;
    АНСАМБЛЬ  среднее OOS по всем top-N с валидным результатом - то, что
              дал бы разворот всех финалистов равными долями.
Суммы по фолдам сравниваются ВНУТРИ прогона (фолды общие), а между
прогонами сравниваются только знаки - складывать доллары разных символов
бессмысленно.

ПОЧЕМУ ЭТО ВАЖНО. Если ансамбль систематически не хуже, то отбор одного
чемпиона - лишняя степень свободы, на которой мы теряем: шум отбора в 16
прогонах из 19 оказался не меньше сигнала.

  python -X utf8 scripts/ensemble_vs_champion.py
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

MIN_FOLDS = 5           # прогон короче не несёт вывода


def analyse(run_dir: str) -> dict | None:
    p = os.path.join(run_dir, "wf_state.json")
    try:
        raw = open(p, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            return None
        st = json.loads(raw.decode("utf-8"))
    except Exception:                                        # noqa: BLE001
        return None
    champ, ens, n = [], [], 0
    for v in (st.get("folds") or {}).values():
        rows = {r["run_id"]: r for r in (v.get("oos_rows") or [])
                if r.get("error") is None and r.get("oos_net_liq") is not None}
        top = [t.get("run_id") for t in (v.get("is_top") or [])]
        if not rows or not top:
            continue
        c = rows.get(top[0])
        vals = [rows[t]["oos_net_liq"] for t in top if t in rows]
        if c is None or not vals:
            continue
        n += 1
        champ.append(float(c["oos_net_liq"]))
        ens.append(statistics.fmean(vals))
    if n < MIN_FOLDS:
        return None
    return {"folds": n,
            "champ_sum": sum(champ), "ens_sum": sum(ens),
            "champ_worst": min(champ), "ens_worst": min(ens)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-folds", type=int, default=MIN_FOLDS)
    a = ap.parse_args()
    globals()["MIN_FOLDS"] = a.min_folds

    rows = []
    for p in sorted(glob.glob(os.path.join(CATALOG, "*", "wf_state.json"))):
        name = os.path.basename(os.path.dirname(p))
        r = analyse(os.path.dirname(p))
        if r:
            rows.append((name, r))
    if not rows:
        raise SystemExit("нет прогонов с достаточным числом фолдов")

    print(f"{'прогон':<24}{'фолдов':>7}{'чемпион':>11}{'ансамбль':>11}"
          f"{'разница':>10}{'худший ч.':>11}{'худший а.':>11}")
    ens_better = worst_better = 0
    diffs = []
    for name, r in rows:
        d = r["ens_sum"] - r["champ_sum"]
        diffs.append(d)
        if d > 0:
            ens_better += 1
        if r["ens_worst"] > r["champ_worst"]:
            worst_better += 1
        print(f"{name:<24}{r['folds']:>7}{r['champ_sum']:>11.0f}"
              f"{r['ens_sum']:>11.0f}{d:>+10.0f}"
              f"{r['champ_worst']:>11.0f}{r['ens_worst']:>11.0f}")

    n = len(rows)
    print(f"\nпрогонов: {n}")
    print(f"ансамбль дал БОЛЬШЕ дохода: {ens_better} из {n}")
    print(f"у ансамбля МЯГЧЕ худший фолд: {worst_better} из {n}")

    # Знаковый тест: складывать доллары разных символов нельзя, а считать,
    # в скольких прогонах знак в одну сторону, - можно.
    import math

    def _sign_p(k: int) -> float:
        m = min(k, n - k)
        return min(1.0, sum(math.comb(n, i) for i in range(0, m + 1))
                   / 2 ** n * 2)

    p_two = _sign_p(ens_better)
    p_tail = _sign_p(worst_better)
    print(f"знаковый тест по ДОХОДУ (двусторонний): p = {p_two:.3f}")
    print(f"знаковый тест по ХВОСТУ  (двусторонний): p = {p_tail:.3f}")
    print()
    # Хвост - отдельный вопрос от дохода, и для этой стратегии он важнее:
    # доход решает, сколько заработаем, хвост - доживём ли до этого.
    if p_tail < 0.05 and worst_better > n / 2:
        print("ХВОСТ: у ансамбля худший фолд систематически МЯГЧЕ. Это довод")
        print("за ансамбль, даже если доход неразличим.")
    elif worst_better > n / 2:
        print(f"ХВОСТ: ансамбль мягче в {worst_better} из {n}, но p = "
              f"{p_tail:.3f} - направление есть, доказательства нет.")
    print()
    if p_two >= 0.05:
        print("ВЫВОД: разницы НЕТ. Ансамбль и чемпион неразличимы по знаку на")
        print("этих прогонах. Значит отбор ОДНОГО чемпиона ничего не")
        print("прибавляет - но и не отнимает, и менять правило не на чем.")
    elif k > n / 2:
        print("ВЫВОД: ансамбль систематически ЛУЧШЕ. Отбор одного чемпиона -")
        print("лишняя степень свободы, на которой мы теряем.")
    else:
        print("ВЫВОД: чемпион систематически лучше - ранг несёт информацию,")
        print("вопреки прежнему измерению (чемпион бил третье место в 54%).")
    print("\nОГОВОРКА: суммы сравниваются ВНУТРИ прогона; между прогонами")
    print("сравниваются только знаки - складывать доллары разных символов")
    print("бессмысленно.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
