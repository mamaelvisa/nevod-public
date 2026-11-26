# -*- coding: utf-8 -*-
"""Сводка Т26: развести ДВЕ переменные, которые перегон смешал в одну.

Фикс пространства поиска (mult_stop <= max_open_orders, коммит 1626018)
изменил сразу две вещи: допустимость жребиев И эффективное число проб
(28 -> 122 при тех же 150 заявленных). Пока они слиты, «фикс вреден»
неотличимо от «интенсивный поиск вреден» и от «не повезло с траекторией».

Квадрат 2x2 разводит их:

                 35 проб            150 проб
    зерно 42     C                  T26R
    зерно 43     D                  B

Пары читаются так:
  C vs T26R  - ТОЧНОЕ сравнение: то же зерно, набор C - строгое подмножество
               T26R (проверено по param_hash), шума траектории между ними НЕТ.
               Разница = ровно пробы 36-150.
  D vs B     - то же самое на втором зерне. Повторяется ли эффект.
  B vs T26R  - чистый разброс между зёрнами при одном бюджете.
  T3         - опора: старое (сломанное) пространство, ~28 посчитанных проб.

  python -X utf8 scripts/t26_summary.py
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog")

CELLS = [
    ("T3_USDCAD",         "старое пространство", 42, 150),
    ("T26R_USDCAD",       "исправленное",        42, 150),
    ("T26_C35_USDCAD",    "исправленное",        42, 35),
    ("T26_S43_USDCAD",    "исправленное",        43, 150),
    ("T26_D35s43_USDCAD", "исправленное",        43, 35),
]


def champion_by_fold(run: str) -> dict[str, float] | None:
    """{фолд: net_liq чемпиона}. Пофолдово, а не суммой - иначе неполный
    прогон сравнивается с полным, и разница оказывается просто разницей в
    числе фолдов. Первая версия этой сводки именно так и ошиблась: D на пяти
    фолдах давал «+6649» против десятифолдового B, хотя у него ещё не
    накопились убыточные фолды."""
    p = os.path.join(CATALOG, run, "wf_state.json")
    for cand in (p, p + ".bak"):
        if not os.path.exists(cand):
            continue
        try:
            raw = open(cand, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue
            st = json.loads(raw.decode("utf-8"))
        except Exception:                       # noqa: BLE001
            continue
        out = {}
        for k, v in (st.get("folds") or {}).items():
            pairs = {r["run_id"]: r for r in (v.get("oos_rows") or [])
                     if r.get("error") is None and r.get("oos_net_liq") is not None}
            champ = (v.get("is_top") or [{}])[0].get("run_id")
            r = pairs.get(champ)
            if r is not None:
                out[k] = float(r["oos_net_liq"])
        if out:
            return out
    return None


def champion_sum(run: str) -> tuple[float, float, int] | None:
    p = os.path.join(CATALOG, run, "wf_state.json")
    for cand in (p, p + ".bak"):
        if not os.path.exists(cand):
            continue
        try:
            raw = open(cand, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue
            st = json.loads(raw.decode("utf-8"))
        except Exception:                       # noqa: BLE001
            continue
        tot, worst, n = 0.0, None, 0
        for _k, v in (st.get("folds") or {}).items():
            pairs = {r["run_id"]: r for r in (v.get("oos_rows") or [])
                     if r.get("error") is None and r.get("oos_net_liq") is not None}
            champ = (v.get("is_top") or [{}])[0].get("run_id")
            r = pairs.get(champ)
            if r is None:
                continue
            val = r["oos_net_liq"]
            tot += val
            worst = val if worst is None else min(worst, val)
            n += 1
        if n:
            return tot, (worst if worst is not None else 0.0), n
    return None


def main() -> int:
    print("Т26: пространство поиска или интенсивность?\n")
    print(f"{'прогон':<22} {'пространство':<16} {'зерно':>5} {'проб':>5} "
          f"{'фолд':>5} {'сумма':>10} {'худший':>10}")
    got: dict[str, tuple] = {}
    for run, space, seed, trials in CELLS:
        r = champion_sum(run)
        if r is None:
            print(f"{run:<22} {space:<16} {seed:>5} {trials:>5} {'—':>5} "
                  f"{'ещё нет':>10}")
            continue
        got[run] = r
        tot, worst, n = r
        mark = "  <- НЕПОЛНЫЙ" if n < 10 else ""
        print(f"{run:<22} {space:<16} {seed:>5} {trials:>5} {n:>5} "
              f"{tot:>10.0f} {worst:>10.0f}{mark}")

    per_fold = {run: champion_by_fold(run) for run, *_ in CELLS}

    def delta(a: str, b: str, label: str) -> float | None:
        """Разность ТОЛЬКО по общим фолдам - неполный прогон иначе выглядит
        лучше просто потому, что убыточные фолды до него ещё не дошли."""
        fa, fb = per_fold.get(a), per_fold.get(b)
        if not fa or not fb:
            print(f"   {label:<46} {'ждём данных':>9}")
            return None
        common = sorted(set(fa) & set(fb), key=lambda x: int(x.replace("fold", "")))
        if len(common) < 3:
            print(f"   {label:<46} {'мало общих фолдов':>9}")
            return None
        d = sum(fb[k] - fa[k] for k in common)
        wa = min(fa[k] for k in common)
        wb = min(fb[k] for k in common)
        part = "" if len(common) == 10 else f"  [по {len(common)} общим фолдам]"
        print(f"   {label:<46} {d:+9.0f}   (худший {wb - wa:+.0f}){part}")
        return d

    print("\nразности:")
    d42 = delta("T26R_USDCAD", "T26_C35_USDCAD",
                "зерно 42: меньше проб минус больше (ТОЧНО)")
    d43 = delta("T26_S43_USDCAD", "T26_D35s43_USDCAD",
                "зерно 43: то же самое (повтор)")
    delta("T26R_USDCAD", "T26_S43_USDCAD",
          "150 проб: зерно 43 минус зерно 42 (шум зерна)")
    delta("T3_USDCAD", "T26_C35_USDCAD",
          "равный бюджет: новое пространство минус старое")

    if d42 is not None and d43 is not None:
        full = (per_fold.get("T26_D35s43_USDCAD") or {})
        partial = len(full) < 10
        print("\nВЫВОД:")
        if d42 > 0 and d43 > 0:
            print("  эффект интенсивности ПОВТОРИЛСЯ на обоих зёрнах - меньше проб")
            print("  лучше вне выборки; тормоз на число проб оправдан.")
        elif (d42 > 0) != (d43 > 0):
            print("  эффект НЕ повторился: знак разошёлся между зёрнами. Значит")
            print("  результат одного зерна был везением, и твёрдо установлено")
            print("  лишь то, что исправленное пространство не хуже старого при")
            print("  равном бюджете. Тормоз на пробы НЕ обоснован этими данными.")
        else:
            print("  на обоих зёрнах больше проб оказалось не хуже - гипотеза о")
            print("  вреде интенсивности не подтверждается.")
        if partial:
            print(f"\n  ПРЕДВАРИТЕЛЬНО: второе зерно посчитано на {len(full)} фолдах из 10.")
            print("  Знак может смениться - у первого зерна весь эффект держался на")
            print("  одном фолде (fold3, +2679 из +4280), а он ещё может не наступить.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
