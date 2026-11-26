# -*- coding: utf-8 -*-
"""Что дало бы ДРУГОЕ правило ранжирования на уже посчитанных прогонах.

Ключ к дешевизне: правило ранжирования читает только IS-результаты, которые
в каталоге фолда уже лежат. Значит вопрос «а если бы отбирали иначе» не
требует ни одной новой пробы - нужно лишь переранжировать кандидатов и взять
их OOS, который тоже уже посчитан (top-K фолда прогонялись на OOS все).

Ограничение честное: сравнивать можно только те фолды, где НОВЫЙ чемпион
попал в старый top-K - иначе его OOS никто не считал. Такие фолды
помечаются как пропущенные, а не подменяются ближайшим.

Никакого подглядывания в будущее: risk-оценка (profit минус собственная
худшая просадка) берётся из IS-прогона, ровно как её взял бы отбор в момент
принятия решения.

  python -X utf8 scripts/rerank_probe.py --rank-by risk
  python -X utf8 scripts/rerank_probe.py --rank-by risk --dirs T3_USDCAD T3_EURCAD
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

_spec = importlib.util.spec_from_file_location(
    "wf_mod", os.path.join(ROOT, "scripts", "walk_forward.py"))
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)


def probe(run_dir: str, rank_by: str, base: str = "recf") -> dict | None:
    state = os.path.join(run_dir, "wf_state.json")
    if not os.path.exists(state):
        return None
    try:
        raw = open(state, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            return None
        stt = json.loads(raw.decode("utf-8"))
    except Exception:                       # noqa: BLE001
        return None

    # досчитанные ноги альтернативного правила, если они есть
    filled = {}
    fp = os.path.join(run_dir, f"rerank_{rank_by}.json")
    if os.path.exists(fp):
        try:
            filled = json.load(open(fp, encoding="utf-8"))
        except Exception:                   # noqa: BLE001
            filled = {}

    a_sum = b_sum = 0.0
    a_worst = b_worst = None
    changed = skipped = folds = 0
    for k in sorted((stt.get("folds") or {}), key=lambda x: int(x.replace("fold", ""))):
        v = stt["folds"][k]
        cat = os.path.join(run_dir, k + "_IS")
        if not os.path.isdir(cat):
            continue
        oos = {r["run_id"]: r for r in (v.get("oos_rows") or [])
               if r.get("error") is None and r.get("oos_net_liq") is not None}
        # ДОСЧИТАННЫЕ ноги (scripts/rerank_fill.py) лежат ОТДЕЛЬНО, чтобы не
        # трогать исторический wf_state. Без них проба смещена: пропускались
        # ровно те фолды, где правила расходятся сильнее всего.
        extra = filled.get(k)
        if extra and extra.get("error") is None and extra.get("oos_net_liq") is not None:
            oos[extra["run_id"]] = extra
        try:
            top_a = [r for r, _ in wf._top_runs(cat, 3, base)]
            top_b = [r for r, _ in wf._top_runs(cat, 3, rank_by)]
        except Exception:                   # noqa: BLE001
            continue
        if not top_a or not top_b:
            continue
        if top_a[0] not in oos or top_b[0] not in oos:
            skipped += 1                    # новый чемпион вне старого top-K
            continue
        folds += 1
        va, vb = oos[top_a[0]]["oos_net_liq"], oos[top_b[0]]["oos_net_liq"]
        a_sum += va
        b_sum += vb
        a_worst = va if a_worst is None else min(a_worst, va)
        b_worst = vb if b_worst is None else min(b_worst, vb)
        if top_a[0] != top_b[0]:
            changed += 1
    if folds < 3:
        return None
    return {"folds": folds, "changed": changed, "skipped": skipped,
            "a_sum": a_sum, "b_sum": b_sum, "a_worst": a_worst, "b_worst": b_worst}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank-by", default="risk", choices=("recf", "net_liq", "risk"))
    ap.add_argument("--base", default="recf", choices=("recf", "net_liq", "risk"))
    ap.add_argument("--dirs", nargs="*", default=None)
    a = ap.parse_args()

    names = a.dirs or sorted(
        os.path.basename(os.path.dirname(p))
        for p in glob.glob(os.path.join(CATALOG, "*", "wf_state.json")))

    print(f"правило: {a.base} -> {a.rank_by}   (OOS уже посчитан, новых проб НЕ нужно)")
    print(f"{'прогон':<24} {'фолд':>4} {'смен':>5} {'проп':>5} "
          f"{'сумма ' + a.base:>12} {'сумма ' + a.rank_by:>12} {'разница':>10} {'хуже фолд':>10}")
    deltas, tails, wins, losses = [], [], 0, 0
    for n in names:
        r = probe(os.path.join(CATALOG, n), a.rank_by, a.base)
        if not r:
            continue
        d = r["b_sum"] - r["a_sum"]
        dt = r["b_worst"] - r["a_worst"]
        if r["changed"]:
            deltas.append(d)
            tails.append(dt)
            wins += d > 0
            losses += d < 0
        print(f"{n:<24} {r['folds']:>4} {r['changed']:>5} {r['skipped']:>5} "
              f"{r['a_sum']:>12.0f} {r['b_sum']:>12.0f} {d:>+10.0f} {dt:>+10.0f}")

    if deltas:
        print(f"\nпо {len(deltas)} прогонам, где правила РАЗОШЛИСЬ:")
        print(f"   сумма лучше в {wins}, хуже в {losses}")
        print(f"   медианная разница {st.median(deltas):+.0f}, "
              f"суммарная {sum(deltas):+.0f}")
        print(f"   худший фолд: медианно {st.median(tails):+.0f}, "
              f"улучшился в {sum(1 for x in tails if x > 0)} прогонах")
        print("\nчитать осторожно: правила совпадают в большинстве фолдов, поэтому")
        print("разницу делают единицы решений - смотреть, не держится ли весь")
        print("эффект на одном фолде (у Т12 из +5044 весь эффект в fold3).")
    else:
        print("\nправила нигде не разошлись - переранжирование ничего не меняет")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
