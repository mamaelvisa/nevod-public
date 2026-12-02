# -*- coding: utf-8 -*-
"""T-613 STAGE A SCORE: the conditional tier (g24/g120) vs the unconditional tier (tier) and
the control, per the prediction note_1125stageA (A1/A2). The T-687-verdict pattern.

    python -X utf8 scripts/t613_stageA_score.py --write docs/reports/T613_stageA_score.txt
    python -X utf8 scripts/t613_stageA_score.py --self-test
"""
# table:ok - a paired table per leg-era with the A1/A2 counts of the task's own prediction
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
# the T3-miss legs (T-687: the unconditional tier cut the yearly income) and the gain legs
T3_MISS = ("AUDCAD", "EURUSD", "NZDUSD", "USDJPY")
GAIN = ("EURCAD", "GBPCAD")


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    base = os.path.join(ROOT, "logs", "t485_hist", "arms")
    p = os.path.join(base, f"{sym}_{arm}_{d0}_{d1}.json.gz")
    if os.path.exists(p):
        return p
    if arm == "ctrl":
        p = os.path.join(base, f"{sym}_{d0}_{d1}.json.gz")
        return p if os.path.exists(p) else None
    return None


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
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_stageA_score.py; документы logs/t485_hist/arms (ctrl/tier/"
         "g24/g120, адаптивный маршрут); пол = so50; A1/A2 по прогнозу note_1125stageA: A1 - на "
         "T3-промахных ногах (AUDCAD, EURUSD, NZDUSD, USDJPY) ворота сохраняют доход яруса в "
         "пределах 15%; A2 - на выигрышных ногах (EURCAD, GBPCAD) ворота теряют часть выигрыша "
         "пола (пол глубже)."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                            "доход/год", "пол")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("ctrl", "tier", "g24", "g120"):
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"]))
    a1, a2 = [], []
    for sym in LEGS:
        both1 = both2 = True
        for era in ERAS:
            t = metrics(sym, era, "tier")
            g = metrics(sym, era, "g24") or metrics(sym, era, "g120")
            if not t or not g:
                continue
            if sym in T3_MISS:
                both1 = both1 and g["yearly"] >= 0.85 * t["yearly"]
            if sym in GAIN:
                both2 = both2 and g["floor"] > t["floor"]
        if sym in T3_MISS and both1:
            a1.append(sym)
        if sym in GAIN and both2:
            a2.append(sym)
    L.append("")
    L.append(f"A1 (ворота сохраняют доход яруса в 15% на T3-промахных): {len(a1)}/4 {a1} "
             f"(прогноз: сработает, ставка 0.45)")
    L.append(f"A2 (ворота теряют часть выигрыша пола на выигрышных): {len(a2)}/2 {a2} "
             f"(прогноз: сработает, ставка 0.6)")
    L.append("РЕШЕНИЕ: условный ярус входит третьей рукой в T-689, если A1 держится И A2 не "
             "держатся; иначе остаётся безусловный ярус.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "tier")
    assert m and m["cycles"] > 0, m
    print("самопроверка t613_stageA_score: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 stage A score")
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
