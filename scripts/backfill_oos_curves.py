# -*- coding: utf-8 -*-
"""Добрать почасовые кривые OOS для УЖЕ отобранных чемпионов.

ЗАЧЕМ (Т33). Кривые OOS начали сохраняться только 08.08.2026, а все ноги
корзины посчитаны раньше - у них есть скаляры и нет пути. Пересчитывать
кампании незачем: чемпионы уже отобраны и движок детерминирован, поэтому
достаточно повторить одно OOS-плечо на конфиг. Это секунды против часов.

ЧЕСТНАЯ ОГОВОРКА. Пересчёт даёт ТУ ЖЕ цифру, что лежит в wf_state, только
если данные и ядро не менялись. Скрипт это ПРОВЕРЯЕТ: пересчитанный net_liq
сверяется с записанным, и расхождение печатается как расхождение, а не
подгоняется. Совпадение - заодно проверка детерминизма ядра на реальных
конфигах; несовпадение - находка, которую нельзя пропустить.

  python -X utf8 scripts/backfill_oos_curves.py --runs T3_USDCAD T3_GBPUSD
  python -X utf8 scripts/backfill_oos_curves.py --runs T3_USDCAD --champions-only
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

_spec = importlib.util.spec_from_file_location(
    "wf", os.path.join(ROOT, "scripts", "walk_forward.py"))
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)

TOL = 0.01          # доллары: ниже этого расхождение - округление


def backfill(run: str, champions_only: bool, symbol: str) -> dict:
    run_dir = os.path.join(CATALOG, run)
    st = json.load(open(os.path.join(run_dir, "wf_state.json"), encoding="utf-8"))
    made = skipped = mismatch = failed = 0
    for key in sorted((st.get("folds") or {}),
                      key=lambda x: int(x.replace("fold", ""))):
        v = st["folds"][key]
        rows = {r["run_id"]: r for r in (v.get("oos_rows") or [])
                if r.get("error") is None}
        if not rows or len(v.get("oos") or []) != 2:
            continue
        champ = (v.get("is_top") or [{}])[0].get("run_id")
        wanted = [champ] if champions_only and champ else list(rows)
        for rid in wanted:
            if rid not in rows:
                continue
            out = os.path.join(run_dir, f"{key}_OOS_curves", f"{rid}.json")
            if os.path.exists(out):
                skipped += 1
                continue
            card = next(iter(glob.glob(os.path.join(v["catalog"], f"*_{rid}.json"))), None)
            if not card:
                failed += 1
                continue
            doc = json.load(open(card, encoding="utf-8"))
            # 8-е поле кортежа - депозит (09.08.2026, проводка --deposit).
            # Бэкфилл исторических прогонов идёт на их родном $10k.
            # 9-е поле кортежа - НАПРАВЛЕНИЕ (11.08.2026, задача #36).
            # Берём его из состояния прогона, а не из умолчания: пересчитать
            # односторонний фолд двусторонним плечом - значит получить чужие
            # числа и не заметить этого.
            r = wf._oos_leg((rid, doc["config"], symbol, v["oos"][0], v["oos"][1],
                             True, out, 10000.0,
                             st.get("direction", "both")))
            if r.get("error"):
                print(f"   {key}/{rid}: ОШИБКА {r['error'][:70]}")
                failed += 1
                continue
            was, now = rows[rid].get("oos_net_liq"), r.get("oos_net_liq")
            if was is not None and now is not None and abs(was - now) > TOL:
                print(f"   {key}/{rid}: РАСХОЖДЕНИЕ записано {was:.2f} -> "
                      f"пересчитано {now:.2f} (разница {now - was:+.2f})")
                mismatch += 1
            made += 1
    return {"made": made, "skipped": skipped, "mismatch": mismatch,
            "failed": failed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--champions-only", action="store_true",
                    help="только чемпион фолда (втрое дешевле)")
    a = ap.parse_args()

    import re
    total = {"made": 0, "skipped": 0, "mismatch": 0, "failed": 0}
    t0 = time.time()
    for run in a.runs:
        m = re.search(r"_([A-Z]{6})$", run)
        if not m:
            print(f"{run}: не понять символ из имени - пропускаю")
            continue
        print(f"\n=== {run} ({m.group(1)}) ===")
        r = backfill(run, a.champions_only, m.group(1))
        for k in total:
            total[k] += r[k]
        print(f"   сделано {r['made']}, уже было {r['skipped']}, "
              f"расхождений {r['mismatch']}, ошибок {r['failed']}")

    print(f"\nИТОГО за {time.time() - t0:.0f} с: сделано {total['made']}, "
          f"уже было {total['skipped']}, ошибок {total['failed']}")
    if total["mismatch"]:
        print(f"\nРАСХОЖДЕНИЙ С ЗАПИСАННЫМ: {total['mismatch']} - это НЕ шум.")
        print("Либо изменились данные под фолдом, либо ядро. Разбирать до")
        print("того, как пользоваться кривыми: они посчитаны НОВЫМ прогоном,")
        print("а метрики в wf_state - старым.")
        return 1
    if total["made"]:
        print("\nвсе пересчитанные плечи сошлись с записанными числами -")
        print("заодно проверка детерминизма ядра на реальных конфигах.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
