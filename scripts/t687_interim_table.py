# -*- coding: utf-8 -*-
"""T-687 interim paired table: the COMPLETED pilot cells read from the saved history documents
while the full run continues. Descriptive (no lever verdict yet - the full frame judges); the
money rule and the paired rule live in the FINAL table.

    python -X utf8 scripts/t687_interim_table.py
    python -X utf8 scripts/t687_interim_table.py --self-test
"""
# table:ok - a raw paired report of saved documents (no lever verdict, no ranking)
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HIST = os.path.join(ROOT, "logs", "t485_hist", "arms")
LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def doc_path(sym: str, d0: str, d1: str, arm: str) -> tuple[str | None, bool]:
    """The saved document, or its RERUN when one exists. The rerun takes precedence: the first
    GBPCAD mid mini saved tier6 cells whose patch was dropped silently (the _base_ spelling) -
    a cell that copies the control is poisoned evidence, and its fixed rerun lies beside."""
    p = os.path.join(HIST, f"{sym}_{arm}_{d0}_{d1}.json.gz")
    if os.path.exists(p + ".rerun"):
        return p + ".rerun", True
    return (p if os.path.exists(p) else None), False


def doc_row(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        doc = json.load(fh)
    leg = doc.get("leg") or {}
    cycles = leg.get("cycles") or []
    hours = leg.get("hours") or []
    ages = [float(c["lifetime_hours"]) / 24.0 for c in (doc.get("cycles_raw") or [])
            if isinstance(c, dict) and c.get("lifetime_hours") is not None]
    ages.sort()
    p95 = ages[min(len(ages) - 1, int(0.95 * len(ages) + 0.5))] if ages else 0.0
    return {"cycles": len(cycles), "income": round(sum(v for _t, v in cycles), 1),
            "worst": round(min((r[1] for r in hours if r[1] is not None), default=0.0), 1),
            "p95": round(p95, 1)}


def main() -> int:
    print("ПРОМЕЖУТОЧНАЯ ТАБЛИЦА T-687: контроль против рук (циклы / доход / худший час / p95 дней); "
          "дельта руки против контроля на том же окне; читается из logs/t485_hist/arms по мере прогона")
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            ctrl_p, ctrl_rr = doc_path(sym, d0, d1, "static")
            if not ctrl_p:
                continue
            c = doc_row(ctrl_p)
            print(f"\n{sym} {era}: контроль cycles={c['cycles']} income={c['income']:.0f} "
                  f"worst={c['worst']:.0f} p95={c['p95']}{' (rerun)' if ctrl_rr else ''}")
            for n in (4, 6, 8):
                for slope in (-0.25, -0.5):
                    arm = f"tier{n}_{int(-slope * 100)}"
                    p, rr = doc_path(sym, d0, d1, arm)
                    if not p:
                        print(f"  {arm}: нет (ещё не посчитано)")
                        continue
                    r = doc_row(p)
                    d_inc = r["income"] - c["income"]
                    d_worst = r["worst"] - c["worst"]
                    print(f"  {arm}: cycles={r['cycles']} income={r['income']:.0f} "
                          f"(d={d_inc:+.0f}) worst={r['worst']:.0f} (d={d_worst:+.0f}) p95={r['p95']}"
                          f"{' (rerun)' if rr else ''}")
    return 0


def self_test() -> int:
    p, rr = doc_path("GBPCAD", "2015-01-20", "2022-05-01", "static")
    r = doc_row(p)
    assert r["cycles"] == 4343, r
    assert r["income"] == 23690.2, r
    # the poisoned first-mini cells: the rerun must win over the broken original
    p2, rr2 = doc_path("GBPCAD", "2015-01-20", "2022-05-01", "tier6_25")
    assert rr2, p2
    r2 = doc_row(p2)
    assert r2["cycles"] == 9142, r2          # the FIXED rerun (patch fired), not the control copy
    print("самопроверка t687_interim_table: OK")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    sys.exit(self_test() if args.self_test else main())
