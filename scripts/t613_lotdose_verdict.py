# -*- coding: utf-8 -*-
"""T-613 LOT-DOSE VERDICT: the deeper slopes and the cap lift, per the prediction
note_1128lotdose (Dose1/Dose2).

    python -X utf8 scripts/t613_lotdose_verdict.py --write docs/reports/T613_lotdose_verdict.txt
    python -X utf8 scripts/t613_lotdose_verdict.py --self-test
"""
# table:ok - a paired table per leg-era with the Dose1/Dose2 counts of the task's prediction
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

import t687_interim_table as IT            # noqa: E402
from capital_floor import floor_estimate   # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
ARMS = ("lotf04", "lotf06", "both04", "both06", "capl", "caplb")


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    if arm == "tier":
        p, _ = IT.doc_path(sym, d0, d1, "tier6_25")
        return p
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
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_lotdose_verdict.py; руки lotf04/lotf06/both04/both06/"
         "capl/caplb против tier6_25; пол = so50; Dose1/Dose2 по прогнозу note_1128lotdose."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                             "доход/год", "пол")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("tier",) + ARMS:
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"]))
    dose1, dose2 = [], []
    for sym in LEGS:
        ok1 = ok2 = True
        for era in ERAS:
            t = metrics(sym, era, "tier")
            b4 = metrics(sym, era, "both04")
            b6 = metrics(sym, era, "both06")
            clb = metrics(sym, era, "caplb")
            if not t or not b4 or not b6:
                continue
            ok1 = ok1 and b4["floor"] <= t["floor"] and b6["floor"] <= t["floor"]
            if clb is not None:
                ok2 = ok2 and clb["floor"] <= t["floor"]
        if ok1:
            dose1.append(sym)
        if ok2:
            dose2.append(sym)
    L.append("")
    L.append(f"Dose1 пол both04 И both06 не глубже яруса: {len(dose1)}/7 {dose1} "
             f"(прогноз >= 5, ставка 0.6)")
    L.append(f"Dose2 пол capliftboth не глубже яруса: {len(dose2)}/7 {dose2} "
             f"(прогноз: держится на кап-скрытых ногах, ставка 0.45)")
    L.append("РЕШЕНИЕ note_1128lotdose: доза входит в кадр, когда Dose1 И Dose2 держатся.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "tier")
    assert m is not None and m["cycles"] > 0, m
    print("самопроверка t613_lotdose_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 lot-dose verdict")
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
