# -*- coding: utf-8 -*-
"""T-613 STEP x TAKE - the judged MINI from the frame's first blocks: the s/ts arms must DIFFER
from the control (the number that only appears when the patch fired). Runs zero engine - reads
the stored documents.

    python -X utf8 scripts/t613_stepx_mini.py
    python -X utf8 scripts/t613_stepx_mini.py --self-test
"""
# table:ok - the mini judge (the fired-path numbers), not a lever verdict table
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ARMS = ("ctrl", "tier", "s2", "s4", "ts2", "ts4")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


import t687_interim_table as IT     # noqa: E402


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    if arm == "ctrl":
        p, _ = IT.doc_path(sym, d0, d1, "static")     # the T-687 twin, rerun-aware
        return p
    if arm == "tier":
        p, _ = IT.doc_path(sym, d0, d1, "tier6_25")
        return p
    base = os.path.join(ROOT, "logs", "t485_hist", "arms")
    p = os.path.join(base, f"{sym}_{arm}_{d0}_{d1}.json.gz")
    return p if os.path.exists(p) else None


def summ(sym: str, era: str, arm: str) -> dict | None:
    p = doc(sym, era, arm)
    if not p:
        return None
    d = json.load(gzip.open(p, "rt", encoding="utf-8"))
    leg = d.get("leg") or {}
    cyc = leg.get("cycles") or []
    return {"cycles": len(cyc), "income": sum(v for _t, v in cyc)}


def judge() -> int:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_stepx_mini.py; судейный мини по ячейкам кадра "
         "(AUDCAD, GBPCAD, обе эпохи - контроль против рук). Вопрос суда: выстрелил ли "
         "изменённый путь? Число, которое появляется ТОЛЬКО если патч сработал."]
    ok = 0
    total = 0
    for sym in ("AUDCAD", "GBPCAD"):
        for era in ERAS:
            c = summ(sym, era, "ctrl")
            if not c:
                continue
            row = [f"{sym} {era}: ctrl {c['cycles']}/{c['income']:.0f}"]
            for arm in ARMS[1:]:
                m = summ(sym, era, arm)
                if not m:
                    continue
                total += 1
                fired = (m["cycles"], m["income"]) != (c["cycles"], c["income"])
                ok += int(fired)
                row.append(f"{arm} {m['cycles']}/{m['income']:.0f}{'' if fired else ' НЕ ВЫСТРЕЛИЛ'}")
            L.append("  ".join(row))
    L.append(f"ВЫСТРЕЛИЛО: {ok}/{total} (суд требует: каждая рука отличается от контроля)")
    print("\n".join(L))
    return 0 if ok == total else 1


def self_test() -> int:
    m = summ("GBPCAD", "mid", "tier")
    assert m is not None, "нет ячейки GBPCAD mid tier - кадр ещё не дошёл"
    print("самопроверка t613_stepx_mini: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 step x take mini judge")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    return judge()


if __name__ == "__main__":
    sys.exit(main())
