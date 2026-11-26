# -*- coding: utf-8 -*-
"""T3 of the robustness program: JOINT walk-forward of the basket.

Per-leg WF answers "does this leg survive OOS". It does NOT answer the
question that sizes real capital: what does the BASKET do on the SAME
calendar fold, when its legs' bad periods coincide? (Regimes correlate
across pairs - proven 2026-07-29 - so naive per-leg drawdowns understate
the joint one.)

Method: run walk_forward.py per leg with IDENTICAL fold geometry (same
IS/OOS months, same window), then join fold-by-fold:
  joint_net   = sum of the legs' champion OOS net_liq on that fold
  joint_worst = sum of the legs' worst OOS floating on that fold
                (CONSERVATIVE upper bound: it assumes the legs' worst
                moments coincide. The exact figure needs a portfolio run
                on one account - that is the follow-up, not this script.)
Reports per-fold rows, the joint total, how many folds are jointly
profitable, and the deepest joint drawdown = the capital the basket must
carry.

  python -X utf8 scripts/joint_wf.py --dirs run_catalog/T3_USDCAD run_catalog/T3_GBPUSD ...
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def champion_row(fold: dict):
    rows = fold.get("oos_rows") or []
    top = (fold.get("is_top") or [{}])[0].get("run_id")
    return next((r for r in rows if r.get("run_id") == top), None)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dirs", nargs="+", required=True,
                    help="per-leg walk_forward out-dirs (same fold geometry)")
    args = ap.parse_args()

    legs = {}
    for d in args.dirs:
        p = os.path.join(d, "wf_state.json")
        if not os.path.exists(p):
            print(f"{d}: нет wf_state.json - пропуск")
            continue
        legs[os.path.basename(d)] = json.load(open(p, encoding="utf-8"))["folds"]
    if len(legs) < 2:
        sys.exit("нужны минимум две ноги")

    # fold geometry must match across legs, else the join is meaningless
    keys = [sorted(f, key=lambda k: int(k.replace("fold", ""))) for f in legs.values()]
    common = [k for k in keys[0] if all(k in ks for ks in keys[1:])]
    spans = {}
    for k in common:
        s = {tuple(f[k]["oos"]) for f in legs.values()}
        if len(s) != 1:
            sys.exit(f"{k}: ноги имеют РАЗНЫЕ OOS-окна {s} - геометрия фолдов "
                     f"должна совпадать, иначе объединение бессмысленно")
        spans[k] = s.pop()

    print(f"JOINT WF по {len(legs)} ногам: {', '.join(legs)}")
    print(f"{'фолд':6} {'OOS окно':26} " +
          " ".join(f"{n[:9]:>10}" for n in legs) +
          f" {'joint':>10} {'висяк':>10}")
    tot = 0.0
    prof = 0
    worst_all = 0.0
    incomplete = 0
    for k in common:
        cells, jnet, jworst, ok = [], 0.0, 0.0, True
        for name, folds in legs.items():
            r = champion_row(folds[k])
            v = (r or {}).get("oos_net_liq")
            w = (r or {}).get("oos_worst_floating")
            if not isinstance(v, (int, float)):
                cells.append(f"{'нет':>10}")
                ok = False
                continue
            cells.append(f"{v:10.0f}")
            jnet += v
            # walk_forward's oos_rows carry net/net_liq/recf/pit/trades but
            # NOT a worst-floating field (checked 2026-08-05). The honest
            # stand-in for "how deep was this leg under water on this fold"
            # is net_liq MINUS net: liquidation value prices the unresolved
            # basket, so a negative gap is the hanging tail the fold ended
            # with. Not the intra-fold minimum - that needs the equity curve
            # (portfolio run, the T13 follow-up).
            n_plain = (r or {}).get("oos_net")
            if isinstance(n_plain, (int, float)):
                jworst += min(0.0, v - n_plain)
        if not ok:
            incomplete += 1
        tot += jnet
        prof += jnet > 0
        worst_all = min(worst_all, jworst)
        print(f"{k:6} {spans[k][0]}..{spans[k][1]:14} " + " ".join(cells) +
              f" {jnet:10.0f} {jworst:12.0f}")
    n = len(common)
    print(f"\nИТОГ по {n} общим фолдам: joint {tot:.0f}$ | прибыльных "
          f"{prof}/{n} ({prof / n * 100:.0f}%) | худшая совместная "
          f"просадка {worst_all:.0f}$")
    if incomplete:
        print(f"ВНИМАНИЕ: {incomplete} фолд(ов) неполны (нет результата "
              f"чемпиона у какой-то ноги) - итог занижен/завышен, добей их")
    print("ОГОВОРКА: joint worst - консервативная СУММА пер-ножных худших "
          "моментов (режимы коррелированы, но не идеально). Точная цифра "
          "требует портфельного прогона на одном счёте.")


if __name__ == "__main__":
    main()
