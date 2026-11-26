# -*- coding: utf-8 -*-
"""T-689 VERDICT: the V-arms vs the twins and the falling-only reference, per the prediction
predict_1125 (V1-V4), the T-687 pattern (rerun-aware, floors = so50, yearly income).

    python -X utf8 scripts/t689_verdict.py --write docs/reports/T689_verdict.txt
    python -X utf8 scripts/t689_verdict.py --self-test
"""
# table:ok - a paired table per leg-era with the V1-V4 counts of the task's own prediction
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

import t687_interim_table as IT       # noqa: E402
from capital_floor import floor_estimate   # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
ARMS = ("v1", "v2", "lv1", "lv2", "mup1", "mup2")


def doc(sym: str, era: str, arm: str) -> str | None:
    d0, d1 = ERAS[era]
    if arm == "twin":
        p, _ = IT.doc_path(sym, d0, d1, "static")
        return p
    if arm in ("tier625", "tier650"):
        a = "tier6_25" if arm == "tier625" else "tier6_50"
        p, _ = IT.doc_path(sym, d0, d1, a)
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
    ages = [float(c["lifetime_hours"]) / 24.0 for c in (d.get("cycles_raw") or [])
            if isinstance(c, dict) and c.get("lifetime_hours") is not None]
    ages.sort()
    p95 = ages[min(len(ages) - 1, int(0.95 * len(ages) + 0.5))] if ages else 0.0
    return {"cycles": len(leg.get("cycles") or []), "income": income, "floor": floor,
            "p95": p95, "yearly": income / YEARS[era]}


def med(xs):
    s = sorted(xs)
    return s[len(s) // 2]


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t689_verdict.py; двойники T-687 (rerun-правило) и руки v1/v2/"
         "lv1/lv2/mup1/mup2 (logs/t485_hist/arms); пол = so50; доход/год = доход / лет эпохи; "
         "эталон «падающий ярус» = tier6_25/-50 (rerun-правило)."]
    HDR = "%-8s %-6s %-12s %8s %10s %10s %8s" % ("нога", "эпоха", "рука", "циклов",
                                                 "доход/год", "пол", "p95")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("twin", "tier625", "tier650") + ARMS:
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-12s %8d %10.0f %10.0f %8.1f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"], m["p95"]))
    # V1-V4 per the prediction
    v1, v2, v3, v4 = [], [], [], []
    for sym in LEGS:
        both = {"v1": True, "v2": True, "v3": True, "v4": True}
        for era in ERAS:
            t = metrics(sym, era, "twin")
            ref = metrics(sym, era, "tier625")
            if not t or not ref:
                continue
            vf = med([metrics(sym, era, a)["floor"] for a in ("v1", "v2")
                      if metrics(sym, era, a)])
            lf = med([metrics(sym, era, a)["floor"] for a in ("lv1", "lv2")
                      if metrics(sym, era, a)])
            mf = med([metrics(sym, era, a)["floor"] for a in ("mup1", "mup2")
                      if metrics(sym, era, a)])
            vy = med([metrics(sym, era, a)["yearly"] for a in ("v1", "v2")
                      if metrics(sym, era, a)])
            ry = ref["yearly"]
            both["v1"] = both["v1"] and vf <= t["floor"]
            both["v2"] = both["v2"] and vy >= ry     # NOT worse = not LOWER than the reference
            both["v3"] = both["v3"] and lf > vf
            both["v4"] = both["v4"] and mf > t["floor"]
        if both["v1"]:
            v1.append(sym)
        if both["v2"]:
            v2.append(sym)
        if both["v3"]:
            v3.append(sym)
        if both["v4"]:
            v4.append(sym)
    L.append("")
    L.append(f"V1 пол тейк-V не глубже двойника: {len(v1)}/7 {v1} (прогноз >= 5, ставка 0.7)")
    L.append(f"V2 доход/год тейк-V не хуже падающего яруса: {len(v2)}/7 {v2} (прогноз >= 5, ставка 0.45)")
    L.append(f"V3 пол лот-V глубже пола тейк-V: {len(v3)}/7 {v3} (прогноз >= 3, ставка 0.55)")
    L.append(f"V4 пол MUP глубже пола двойника: {len(v4)}/7 {v4} (прогноз >= 6, ставка 0.8)")
    L.append("РЕШЕНИЕ predict_1125: V-форма входит в поверхность, когда V1 И V2 держатся; "
             "число MUP печатается как названная цена наивного подъёма.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "twin")
    assert m and m["cycles"] == 4343, m
    assert doc("NOPE", "mid", "v1") is None
    print("самопроверка t689_verdict: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-689 verdict")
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
