# -*- coding: utf-8 -*-
"""T-693 S3 WHOLE-PATH VERDICT: the skill (20 percent) vs the fixed champion and the RANDOM
twin (37 percent), the combined both-era path, per note_1129s3design (S3a/S3b).

    python -X utf8 scripts/t693_s3_verdict.py --write docs/reports/T693_s3_verdict.txt
    python -X utf8 scripts/t693_s3_verdict.py --self-test
"""
# table:ok - a paired table per era with the S3a/S3b counts of the task's own prediction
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
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
ARMS = {"icw": "icw", "s3w": "s3w2", "s3r": "s3r2"}    # the rescaled convention (FINDINGS T-693.1)


def doc(era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    p = os.path.join(ROOT, "logs", "t485_hist", "arms",
                     f"{LEG}_{ARMS[arm]}_{d0}_{d1}.json.gz")
    return p if os.path.exists(p) else None


def metrics(era: str, arm: str) -> dict | None:
    p = doc(era, arm)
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
    return {"cycles": len(cyc), "income": income, "floor": floor}


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t693_s3_verdict.py; руки icw (контроль), s3w (навык 20%), "
         "s3r (случайный двойник 37%) на GBPCAD обеих эпох, interleaved; пол = so50; "
         "S3a/S3b по прогнозу note_1129s3design."]
    HDR = "%-6s %-8s %8s %10s %10s" % ("эпоха", "рука", "циклов", "доход", "пол")
    L.append(HDR)
    tot = {}
    for era in ERAS:
        for arm in ("icw", "s3w", "s3r"):
            m = metrics(era, arm)
            if m:
                L.append("%-6s %-8s %8d %10.0f %10.0f" %
                         (era, arm, m["cycles"], m["income"], m["floor"]))
                tot[arm] = {"income": tot.get(arm, {}).get("income", 0.0) + m["income"],
                            "floor": max(tot.get(arm, {}).get("floor", 0.0), m["floor"])}
    L.append("")
    if all(k in tot for k in ("icw", "s3w", "s3r")):
        c, s, r = tot["icw"], tot["s3w"], tot["s3r"]
        s3a = s["floor"] <= c["floor"] and s["income"] >= 0.9 * c["income"]
        s3b = s["floor"] < r["floor"] or s["income"] > r["income"]
        L.append(f"СОВМЕСТНЫЙ ПУТЬ: контроль {c}, навык {s}, двойник {r}")
        L.append(f"S3a навык режет пол и держит доход в 10%: {'ДА' if s3a else 'НЕТ'} "
                 f"(прогноз: да, ставка 0.5)")
        L.append(f"S3b навык бьёт случайного двойника: {'ДА' if s3b else 'НЕТ'} "
                 f"(прогноз: да, ставка 0.6)")
        L.append("РЕШЕНИЕ note_1129s3design: навык входит в семейство, когда S3a И S3b ДА.")
    else:
        L.append("(ячейки ещё считаются - суд после завершения кадра)")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("early", "icw")
    assert m is not None and m["cycles"] > 0, m
    print("самопроверка t693_s3_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-693 S3 verdict")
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
