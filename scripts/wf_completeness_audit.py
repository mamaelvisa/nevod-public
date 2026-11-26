# -*- coding: utf-8 -*-
"""Какие прогоны отчитались суммой, не доделав фолды.

ПОВОД (08.08.2026). Нога GBPJPY отчиталась суммой +3958 «успешно», имея 8
фолдов из 10: две кампании упали, когда ферма ушла в своп, и сводка это
молча пропустила. Сумма по неполному набору сравнима ТОЛЬКО с такой же
неполной суммой - на этой самой ошибке (5 фолдов против 10) в проекте уже
однажды был объявлен несуществующий выигрыш «+6649».

Раз такое возможно, надо знать, на скольких прогонах это уже случилось - и
не стоит ли какой-нибудь принятый вывод на неполных данных.

ЧТО СЧИТАЕТСЯ НЕДОДЕЛАННЫМ. Фолд, у которого фаза не 'done' ИЛИ нет строк
OOS. Второе условие не лишнее: фаза может дойти до 'done' при пустом OOS,
и тогда фолд выглядит завершённым, ничего не давая.

  python -X utf8 scripts/wf_completeness_audit.py
  python -X utf8 scripts/wf_completeness_audit.py --only-bad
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

# Отличать НАСТОЯЩИЙ прогон от брошенной заготовки по РАЗМЕРУ, а не по
# имени. Список префиксов казался проще, но он хрупок ровно там, где важен:
# «T26C_VOID_same_seed42» - шесть фолдов, то есть полноценный прогон, - под
# префикс «T26_» не попадал и молча уходил из поля зрения. Имя придумывает
# человек в спешке, число фолдов - нет.
SUBSTANTIAL_FOLDS = 5


def audit() -> list[dict]:
    out = []
    for p in sorted(glob.glob(os.path.join(CATALOG, "*", "wf_state.json"))):
        name = os.path.basename(os.path.dirname(p))
        try:
            raw = open(p, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                out.append({"name": name, "total": 0, "bad": 0,
                            "phases": "ПУСТОЕ СОСТОЯНИЕ"})
                continue
            d = json.loads(raw.decode("utf-8"))
        except Exception as e:                               # noqa: BLE001
            out.append({"name": name, "total": 0, "bad": 0,
                        "phases": f"НЕЧИТАЕМО: {str(e)[:40]}"})
            continue
        folds = d.get("folds") or {}
        if not folds:
            continue
        un = [(k, v.get("phase")) for k, v in folds.items()
              if v.get("phase") != "done" or not v.get("oos_rows")]
        out.append({"name": name, "total": len(folds), "bad": len(un),
                    "phases": ", ".join(sorted({p2 or "нет фазы"
                                                for _, p2 in un}))})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-bad", action="store_true")
    a = ap.parse_args()

    rows = audit()
    print(f"{'прогон':<26}{'фолдов':>8}{'готово':>8}{'НЕ готово':>11}  фазы")
    for r in rows:
        if a.only_bad and not r["bad"]:
            continue
        print(f"{r['name']:<26}{r['total']:>8}{r['total'] - r['bad']:>8}"
              f"{r['bad']:>11}  {r['phases']}")

    bad = [r for r in rows if r["bad"]]
    carrying = [r for r in bad if r["total"] >= SUBSTANTIAL_FOLDS]
    stubs = [r for r in bad if r["total"] < SUBSTANTIAL_FOLDS]
    print()
    if not bad:
        print("ЧИСТО: все прогоны доведены до конца.")
        return 0
    print(f"НЕПОЛНЫХ ПРОГОНОВ: {len(bad)}")
    if carrying:
        print(f"\nНАСТОЯЩИЕ ПРОГОНЫ (от {SUBSTANTIAL_FOLDS} фолдов), доведённые")
        print("НЕ до конца - их суммы посчитаны по части, вывод перечитать:")
        for r in carrying:
            print(f"   {r['name']:<26} не доведено {r['bad']} из {r['total']}"
                  f"   ({r['phases']})")
        print("\nПовторный запуск с тем же --out-dir переподнимает упавшие")
        print("кампании (MAX_FOLD_RETRIES в walk_forward).")
    if stubs:
        print(f"\nЗАГОТОВКИ (меньше {SUBSTANTIAL_FOLDS} фолдов) - брошены на "
              f"старте, результатов не несут: {len(stubs)}")
        print("   " + ", ".join(r["name"] for r in stubs))
    return 1 if carrying else 0


if __name__ == "__main__":
    raise SystemExit(main())
