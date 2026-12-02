# -*- coding: utf-8 -*-
"""T-613 STEP x TAKE VERDICT: the agreed profile vs the controls and the take-only arm, per
the prediction note_1126steptier (P1-P3). Run when the frame finishes.

    python -X utf8 scripts/t613_stepx_verdict.py --write docs/reports/T613_stepx_verdict.txt
    python -X utf8 scripts/t613_stepx_verdict.py --self-test
"""
# table:ok - a paired table per leg-era with the P1-P3 counts of the task's own prediction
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
ARMS = ("s2", "s4", "ts2", "ts4")


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    if arm in ("ctrl", "tier"):
        key = "static" if arm == "ctrl" else "tier6_25"
        p, _ = IT.doc_path(sym, d0, d1, key)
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
    income = sum(v for _t, v in (leg.get("cycles") or []))
    return {"cycles": len(leg.get("cycles") or []), "income": income,
            "floor": floor, "yearly": income / YEARS[era]}


def med(xs):
    s = sorted(xs)
    return s[len(s) // 2]


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_stepx_verdict.py; двойники T-687 (rerun-правило) и руки "
         "s2/s4/ts2/ts4 (logs/t485_hist/arms); пол = so50; P1-P3 по прогнозу note_1126steptier."]
    HDR = "%-8s %-6s %-10s %8s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                             "доход/год", "пол")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("ctrl", "tier") + ARMS:
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-10s %8d %10.0f %10.0f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"]))
    p1, p2, p3 = [], [], []
    for sym in LEGS:
        cut = held = ok3 = True
        for era in ERAS:
            t = metrics(sym, era, "tier")
            c = metrics(sym, era, "ctrl")
            if not t or not c:
                continue
            sy = med([metrics(sym, era, a)["yearly"] for a in ("s2", "s4")
                      if metrics(sym, era, a)])
            tsy = med([metrics(sym, era, a)["yearly"] for a in ("ts2", "ts4")
                       if metrics(sym, era, a)])
            tsf = med([metrics(sym, era, a)["floor"] for a in ("ts2", "ts4")
                       if metrics(sym, era, a)])
            cut = cut and sy < c["yearly"]                    # P1: the step-up cuts the income
            held = held and tsf <= t["floor"]                 # P2: the combined floor not deeper
            ok3 = ok3 and tsy >= t["yearly"]                  # P3: the combined income not worse
        if cut:
            p1.append(sym)
        if held:
            p2.append(sym)
        if ok3:
            p3.append(sym)
    L.append("")
    L.append(f"P1 шаг-ярус режет доход/год против двойника: {len(p1)}/7 {p1} "
             f"(прогноз >= 4, ставка 0.55)")
    L.append(f"P2 пол согласованного профиля не глубже яруса: {len(p2)}/7 {p2} "
             f"(прогноз >= 5, ставка 0.6)")
    L.append(f"P3 доход/год согласованного не хуже яруса: {len(p3)}/7 {p3} "
             f"(прогноз >= 4, ставка 0.45)")
    L.append("РЕШЕНИЕ note_1126steptier: согласованный профиль входит в кадр, когда P2 И P3 "
             "держатся.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "ctrl")
    assert m and m["cycles"] == 4343, m
    print("самопроверка t613_stepx_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 step x take verdict")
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
