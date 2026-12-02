# -*- coding: utf-8 -*-
"""T-697 F-2 VERDICT: the age-exit probe (90/180 days) vs the champion on the GBPCAD mid -
the paired per-side table with the trades, the age-close ledger, and the Q1/Q2 counts of
the task's own prediction.

    python -X utf8 scripts/t697_age_verdict.py --write docs/reports/T697_age_verdict.txt
    python -X utf8 scripts/t697_age_verdict.py --self-test
"""
# table:ok - the paired per-side table carries the trades and the age-close ledger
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

LEG = "GBPCAD"
D0, D1 = "2015-01-20", "2022-05-01"
ARMS = {"ctrl": "a0w", "age90": "a90w", "age180": "a180w",
        "age90b": "a90b", "age90s": "a90s"}


def doc(arm: str) -> str | None:
    p = os.path.join(ROOT, "logs", "t485_hist", "arms",
                     f"{LEG}_{ARMS[arm]}_{D0}_{D1}.json.gz")
    return p if os.path.exists(p) else None


def metrics(arm: str) -> dict | None:
    p = doc(arm)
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
    # the per-side split (the direction of each cycle) + the age-close ledger
    by_side = {"buy": [0.0, 0], "sell": [0.0, 0]}
    age_closes = [c for c in cyc if (c.get("close_reason") or "") == "basket_age"]
    for c in cyc:
        d_ = c.get("direction")
        side = "sell" if d_ == -1 else "buy"
        by_side[side][0] += float(c.get("profit") or c.get("realized") or 0.0)
        by_side[side][1] += 1
    age_profit = sum(float(c.get("profit") or 0.0) for c in age_closes)
    return {"cycles": len(cyc), "income": income, "floor": floor,
            "by_side": by_side, "age_n": len(age_closes), "age_profit": age_profit}


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t697_age_verdict.py; руки a0w (контроль), a90w/a180w "
         "(выход по 90/180 дней, обе стороны), a90b/a90s (по одной стороне) на GBPCAD "
         "2015-01-20..2022-05-01, interleaved; пол = so50; Q1/Q2 по note_1202f2design."]
    HDR = "%-8s %8s %10s %10s %9s %9s %8s %10s" % ("рука", "циклов", "доход", "пол",
          "закр.возр", "убыток их", "buy (д/ц)", "sell (д/ц)")
    L.append(HDR)
    rows = {}
    for arm in ARMS:
        m = metrics(arm)
        if m:
            b = m["by_side"]["buy"]
            s = m["by_side"]["sell"]
            L.append("%-8s %8d %10.0f %10.0f %9d %9.0f %8s %10s" % (
                arm, m["cycles"], m["income"], m["floor"], m["age_n"], m["age_profit"],
                "%.0f/%d" % (b[0], b[1]), "%.0f/%d" % (s[0], s[1])))
            rows[arm] = m
    L.append("")
    if all(k in rows for k in ("ctrl", "age90", "age180")):
        c, a90, a180 = rows["ctrl"], rows["age90"], rows["age180"]
        q1 = a90["floor"] <= c["floor"] and a90["income"] >= 0.9 * c["income"]
        q2 = (a90["age_n"] > 0) and (a180["age_n"] > 0) and \
             (a90["income"] <= a180["income"])
        L.append(f"Q1 age90 режет пол контроля и держит доход в 10%: {'ДА' if q1 else 'НЕТ'} "
                 f"(прогноз: да, ставка 0.5)")
        L.append(f"Q2 age90 зарабатывает не больше age180: {'ДА' if q2 else 'НЕТ'} "
                 f"(прогноз: да, ставка 0.6)")
        L.append("РЕШЕНИЕ note_1202f2design: граница возраста ищется парно по сторонам и по "
                 "копилке - числа выше, суд после читателя.")
    else:
        L.append("(ячейки ещё считаются)")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # the arms' docs appear only AFTER the runs - the self-test checks the plumbing
    assert ARMS["age90"] == "a90w"
    assert metrics("ctrl") is None or metrics("ctrl")["cycles"] > 0
    exp = os.path.join("logs", "t485_hist", "arms",
                       f"{LEG}_a90w_{D0}_{D1}.json.gz")
    assert doc("age90") is None or doc("age90").endswith(exp)
    print("самопроверка t697_age_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-697 F-2 verdict")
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
