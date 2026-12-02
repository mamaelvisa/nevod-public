# -*- coding: utf-8 -*-
"""T-613 DOSE x DECAY VERDICT: the combination vs the components, per note_1129dosedecay
(X1-X2).

    python -X utf8 scripts/t613_dosedecay_verdict.py --write docs/reports/T613_dosedecay_verdict.txt
    python -X utf8 scripts/t613_dosedecay_verdict.py --self-test
"""
# table:ok - a paired table per leg-era with the X1/X2 counts of the task's own prediction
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
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_dosedecay_verdict.py; руки lotd/lotdt против "
         "компонентов both04 и d24; пол = so50; X1/X2 по прогнозу note_1129dosedecay."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                             "доход/год", "пол")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("both04", "d24", "lotd", "lotdt"):
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"]))
    x1, x2 = [], []
    for sym in LEGS:
        ok1 = ok2 = True
        for era in ERAS:
            d = metrics(sym, era, "d24")
            b = metrics(sym, era, "both04")
            ld = metrics(sym, era, "lotd")
            if not d or not b or not ld:
                continue
            shallow = min(d["floor"], b["floor"])
            ok1 = ok1 and ld["floor"] <= shallow
            ok2 = ok2 and ld["yearly"] >= d["yearly"]
        if ok1:
            x1.append(sym)
        if ok2:
            x2.append(sym)
    L.append("")
    L.append(f"X1 пол комбинации не глубже МЕЛЬЧАЙШЕГО компонента: {len(x1)}/7 {x1} "
             f"(прогноз >= 5, ставка 0.55)")
    L.append(f"X2 доход/год комбинации не хуже decay: {len(x2)}/7 {x2} "
             f"(прогноз >= 4, ставка 0.45)")
    L.append("РЕШЕНИЕ note_1129dosedecay: комбинация входит в кадр, когда X1 И X2 держатся.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "d24")
    assert m is not None and m["cycles"] > 0, m
    print("самопроверка t613_dosedecay_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 dose x decay verdict")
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
