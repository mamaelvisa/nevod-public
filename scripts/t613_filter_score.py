# -*- coding: utf-8 -*-
"""T-613 FILTER SCORE: the pause hypothesis (F1/F3) and the wrong-rule twin, per
note_1127filter. Run when the frame and the fv replay land.

    python -X utf8 scripts/t613_filter_score.py --write docs/reports/T613_filter_score.txt
    python -X utf8 scripts/t613_filter_score.py --self-test
"""
# table:ok - a paired table per leg-era with the F1/F3 counts of the task's own prediction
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

LEGS = ("GBPCAD", "EURUSD")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
ARMS = ("f", "fw", "v15", "fv")


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    if arm == "ctrl":
        p, _ = IT.doc_path(sym, d0, d1, "static")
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
    n = len(cyc)
    return {"cycles": n, "income": income, "floor": floor,
            "income_trade": income / n if n else 0.0, "yearly": income / YEARS[era]}


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_filter_score.py; двойники (rerun-правило) и руки f/fw/"
         "v15/fv; пол = so50; доход/сделку = доход / циклы; F1/F3 по прогнозу note_1127filter."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                                  "доход/год", "пол", "доход/сделку")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("ctrl",) + ARMS:
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f %10.2f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"],
                              m["income_trade"]))
    f1, f3, guard = [], [], []
    for sym in LEGS:
        ok1 = ok3 = beat = True
        for era in ERAS:
            c = metrics(sym, era, "ctrl")
            f = metrics(sym, era, "f")
            fw = metrics(sym, era, "fw")
            if not c or not f or not fw:
                continue
            ok1 = ok1 and abs(f["income_trade"] - c["income_trade"]) <= 0.05 * c["income_trade"]
            ok3 = ok3 and abs(f["floor"] - c["floor"]) <= 0.10 * c["floor"]
            # the luck guard: the f must NOT beat the wrong-rule twin by a wide margin on the
            # income (a big edge over the twin = the rule, not the pause - the F1-fail shape)
            beat = beat and abs(f["income"] - fw["income"]) <= 0.15 * max(abs(fw["income"]), 1.0)
        if ok1:
            f1.append(sym)
        if ok3:
            f3.append(sym)
        if beat:
            guard.append(sym)
    L.append("")
    L.append(f"F1 доход/сделку фильтра в 5% от контроля: {len(f1)}/2 {f1} (прогноз: обе, ставка 0.7)")
    L.append(f"F3 пол фильтра в +-10% от контроля: {len(f3)}/2 {f3} (прогноз: обе, ставка 0.5)")
    L.append(f"ГАРД УДАЧИ (f не бьёт fw-перевёртыш шире 15%): {len(guard)}/2 {guard} "
             f"(пауза, а не правило, если обе)")
    L.append("РЕШЕНИЕ: если F1 И F3 И гард держатся - фильтр = названный масштабатор-пауза, "
             "семья закрывается; если гард падает - правило есть, семья копается дальше.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "ctrl")
    assert m and m["cycles"] == 4343, m
    print("самопроверка t613_filter_score: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 filter score")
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
