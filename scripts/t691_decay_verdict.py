# -*- coding: utf-8 -*-
"""T-691 DECAY-vs-CONDITIONAL VERDICT: the flat fraction (d24/d120) against the per-knee
chain (g24/g120) and the tier, per the prediction note_1127decay (D1-D2).

    python -X utf8 scripts/t691_decay_verdict.py --write docs/reports/T691_decay_verdict.txt
    python -X utf8 scripts/t691_decay_verdict.py --self-test
"""
# table:ok - a paired table per leg-era with the D1/D2 counts of the task's own prediction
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

from capital_floor import floor_estimate   # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
T3_MISS = ("AUDCAD", "EURUSD", "NZDUSD", "USDJPY")
GAIN = ("EURCAD", "GBPCAD")


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    p = os.path.join(ROOT, "logs", "t485_hist", "arms", f"{sym}_{arm}_{d0}_{d1}.json.gz")
    return p if os.path.exists(p) else None


def metrics(sym: str, era: str, arm: str) -> dict | None:
    p = doc(sym, era, arm)
    if not p:
        return None
    d = json.load(gzip.open(p, "rt", encoding="utf-8"))
    leg = d.get("leg") or {}
    hours = leg.get("hours") or []
    fl = [x[1] for x in hours]
    mg = [x[2] if len(x) > 2 else 0.0 for x in hours]
    floor = floor_estimate(fl, mg, reserve_rule="so50", n_obs=1, obs_kind="час").floor
    cyc = leg.get("cycles") or []
    income = sum(v for _t, v in cyc)
    return {"cycles": len(cyc), "income": income, "floor": floor,
            "yearly": income / YEARS[era]}


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t691_decay_verdict.py; руки d24/d120 (адаптивный маршрут) "
         "против g24/g120 (этап A) и tier; пол = so50; D1/D2 по прогнозу note_1127decay."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                             "доход/год", "пол")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("tier", "g24", "g120", "d24", "d120"):
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"]))
    d1, d2 = [], []
    for sym in LEGS:
        ok1 = ok2 = True
        for era in ERAS:
            g = metrics(sym, era, "g24") or metrics(sym, era, "g120")
            d = metrics(sym, era, "d24") or metrics(sym, era, "d120")
            if not g or not d:
                continue
            if sym in T3_MISS:
                ok1 = ok1 and d["yearly"] >= g["yearly"]
            if sym in GAIN:
                ok2 = ok2 and d["floor"] > g["floor"]
        if sym in T3_MISS and ok1:
            d1.append(sym)
        if sym in GAIN and ok2:
            d2.append(sym)
    L.append("")
    L.append(f"D1 decay сохраняет доход больше условного на T3-промахных: {len(d1)}/4 {d1} "
             f"(прогноз: держится, ставка 0.55; поправка читателя 28.11: 2/4 - NZDUSD "
             f"проваливается в обеих эпохах)")
    L.append(f"D2 пол decay глубже пола условного на выигрышных: {len(d2)}/2 {d2} "
             f"(прогноз: держится, ставка 0.6)")
    L.append("РЕШЕНИЕ note_1127decay: если D1 И D2 - формы составляют пару-размен, обе входят "
             "в семейство с именами; если D2 падает (пол decay не глубже) - decay доминирует, "
             "цепочка избыточна на измеренных ногах.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "tier")
    assert m is not None and m["cycles"] > 0, m
    print("самопроверка t691_decay_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-691 decay verdict")
    ap.add_argument("--write", metavar="OUT")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    text = render()
    print(text)
    if args.write:
        with open(args.write, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
