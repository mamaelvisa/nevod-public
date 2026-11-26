#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-145 (half 1): the reach gate - worst-fold P(ceiling) before a leg ships.

WHY. The 24.08 anatomy of 17 WF campaigns (FINDINGS): every transferable
campaign keeps its worst-fold P(basket reaches max_open_orders) at or below
0.0054, five of nine non-transferable ones sit at 0.0080..0.0312, and the
threshold 0.006 cuts those five with ZERO false positives on the
transferable eight. The whole catastrophic tail of this strategy lives on
the ladder stop - a champion that leans on the ceiling in ANY fold has
already shown the behaviour that does not survive out-of-sample.

WHAT THIS GATE IS NOT. Hitting the ceiling is a NECESSARY condition of
non-transfer, not the only one: T12_RISK_EURUSD fails without ever touching
15 knees. A PASS here is not a promise of transfer - it only removes the
"leans on the stop" class. The gate says so in its own verdict.

    python -X utf8 scripts/reach_gate.py run_catalog/T40B_EURCAD
    python -X utf8 scripts/reach_gate.py run_catalog/<WF> --threshold 0.006
    python -X utf8 scripts/reach_gate.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: worst-fold P(ceiling) above this refuses the leg. Grounded 24.08: the
#: transferable eight max out at 0.0054, the "leaning" five start at 0.0080 -
#: 0.006 sits in the gap with margin on both sides.
THRESHOLD = 0.006


def fold_champion_cards(wf_dir: str):
    """[(fold, run_id, card_path)] for done folds of a WF campaign."""
    sp = os.path.join(wf_dir, "wf_state.json")
    st = json.load(open(sp, encoding="utf-8"))
    out = []
    for fk in sorted(st["folds"], key=lambda x: int(x[4:])):
        f = st["folds"][fk]
        top = f.get("is_top") or []
        if not top:
            continue
        champ = top[0]["run_id"]
        cat = (f.get("catalog") or "").replace("\\", os.sep)
        if not os.path.isabs(cat):
            cat = os.path.join(ROOT, cat)
        hits = glob.glob(os.path.join(cat, f"*{champ}*.json"))
        if hits:
            out.append((fk, champ, hits[0]))
    return out


def p_ceiling(card: dict) -> tuple:
    """(P(ceiling), n_cycles, cap) for one card - cycles[].levels vs cap."""
    tr = (card.get("test_runs") or [{}])[0]
    cyc = tr.get("cycles")
    if not isinstance(cyc, list) or not cyc:
        return None, 0, None
    cfg = card.get("config") or {}
    cap = cfg.get("max_open_orders_base_buy") or cfg.get("max_open_orders") or 15
    n = sum(1 for c in cyc if (c.get("levels") or 0) >= cap)
    return n / len(cyc), len(cyc), cap


def gate(wf_dir: str, threshold: float) -> int:
    cards = fold_champion_cards(wf_dir)
    if not cards:
        print(f"ОТКАЗ СУДИТЬ: в {wf_dir} нет фолдовых чемпионов с карточками")
        return 2
    worst = (0.0, None)
    n_judged = 0
    print(f"{wf_dir}: чемпионы {len(cards)} фолдов, порог {threshold}")
    for fk, champ, path in cards:
        p, n, cap = p_ceiling(json.load(open(path, encoding="utf-8")))
        if p is None:
            print(f"  {fk} {champ}: карточка без cycles - фолд ВНЕ суда")
            continue
        n_judged += 1
        mark = "  <- ХУДШИЙ" if p > worst[0] else ""
        if p > worst[0]:
            worst = (p, fk)
        print(f"  {fk} {champ}: P(упор) {p:.4f} ({n} корзин, кап {cap}){mark}")
    if not n_judged:
        print("ОТКАЗ СУДИТЬ: ни одной карточки с корзинами")
        return 2
    if worst[0] > threshold:
        print(f"ОТКАЗ: worst-fold P(упор) = {worst[0]:.4f} ({worst[1]}) > "
              f"{threshold} - чемпион опирается на упор лестницы, класс "
              f"измеренно не переносится (FINDINGS 24.08)")
        return 1
    print(f"ПРОШЁЛ: worst-fold P(упор) = {worst[0]:.4f} <= {threshold}. "
          f"Это НЕ обещание переноса - гейт снимает только класс "
          f"«опирается на упор» (контрпример T12 в FINDINGS)")
    return 0


def self_test() -> int:
    card_ok = {"config": {"max_open_orders_base_buy": 10},
               "test_runs": [{"cycles": [{"levels": 3}] * 999 + [{"levels": 10}]}]}
    card_bad = {"config": {"max_open_orders_base_buy": 10},
                "test_runs": [{"cycles": [{"levels": 3}] * 90 + [{"levels": 10}] * 10}]}
    card_none = {"config": {}, "test_runs": [{"cycles": []}]}
    p, n, cap = p_ceiling(card_ok)
    assert abs(p - 0.001) < 1e-9 and n == 1000 and cap == 10, (p, n, cap)
    assert p <= THRESHOLD
    p, n, cap = p_ceiling(card_bad)
    assert abs(p - 0.1) < 1e-9 and p > THRESHOLD
    p, n, cap = p_ceiling(card_none)
    assert p is None and n == 0
    print("самопроверка reach_gate: OK (0.001 проходит, 0.1 отказ, "
          "пустые cycles - вне суда)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("wf_dir", nargs="?")
    ap.add_argument("--threshold", type=float, default=THRESHOLD)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.wf_dir:
        ap.error("нужен каталог walk-forward или --self-test")
    return gate(a.wf_dir, a.threshold)


if __name__ == "__main__":
    sys.exit(main())
