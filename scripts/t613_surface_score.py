# -*- coding: utf-8 -*-
"""T-613 SURFACE SCORE: the gated arms on the s3 candidates (EURCAD, NZDCHF), per the
prediction note_1127surfacerun (S1/S2).

    python -X utf8 scripts/t613_surface_score.py --write docs/reports/T613_surface_score.txt
    python -X utf8 scripts/t613_surface_score.py --self-test
"""
# table:ok - a paired table per leg-era with the S1/S2 counts of the task's own prediction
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

TARGETS = ("EURCAD", "NZDCHF")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
NAMES = {"ctrl": "sctrl", "tier": "stier", "g24": "sg24", "g120": "sg120"}


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    base = os.path.join(ROOT, "logs", "t485_hist", "arms")
    p = os.path.join(base, f"{sym}_{NAMES[arm]}_{d0}_{d1}.json.gz")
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


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_surface_score.py; кандидаты s3 (первый фермовый "
         "config_patch по нога-эпохе) и их gated-руки; пол = so50; S1/S2 по прогнозу "
         "note_1127surfacerun."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                             "доход/год", "пол")
    L.append(HDR)
    for sym in TARGETS:
        for era in ERAS:
            for arm in ("ctrl", "tier", "g24", "g120"):
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"]))
    s1, s2 = [], []
    for sym in TARGETS:
        ok1 = ok2 = True
        for era in ERAS:
            t = metrics(sym, era, "tier")
            c = metrics(sym, era, "ctrl")
            g = metrics(sym, era, "g24") or metrics(sym, era, "g120")
            if not t or not c or not g:
                continue
            ok1 = ok1 and g["yearly"] >= 0.85 * t["yearly"]
            ok2 = ok2 and g["floor"] <= c["floor"]
        if ok1:
            s1.append(sym)
        if ok2:
            s2.append(sym)
    L.append("")
    L.append(f"S1 ворота сохраняют доход яруса кандидата в 15%: {len(s1)}/2 {s1} "
             f"(прогноз >= 3 из 4 нога-эпох, ставка 0.55 - здесь счёт по ногам)")
    L.append(f"S2 пол gated-руки не глубже пола кандидата: {len(s2)}/2 {s2} "
             f"(прогноз >= 3 из 4 нога-эпох, ставка 0.6 - здесь счёт по ногам)")
    L.append("РЕШЕНИЕ note_1127surfacerun: gated-рука входит в семейство поверхности, "
             "когда S1 И S2 держатся.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("EURCAD", "mid", "ctrl")
    assert m is not None and m["cycles"] > 0, m
    print("самопроверка t613_surface_score: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 surface score")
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
