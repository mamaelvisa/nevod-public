# -*- coding: utf-8 -*-
"""T-613 BITE SCORE: the account-drawdown buy-in vs the interleaved control, per note_1127bite
(B1-B2, the within-route form - the cross-route tier comparison is a named gap).

    python -X utf8 scripts/t613_bite_score.py --write docs/reports/T613_bite_score.txt
    python -X utf8 scripts/t613_bite_score.py --self-test
"""
# table:ok - a paired table per leg-era with the B1/B2 counts of the task's own prediction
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
    n = len(cyc)
    return {"cycles": n, "income": income, "floor": floor,
            "income_trade": income / n if n else 0.0, "yearly": income / YEARS[era]}


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_bite_score.py; руки ic/ibt/ibtt (interleaved, "
         "раздельные имена); пол = so50; B1/B2 по прогнозу note_1127bite (внутримаршрутная "
         "форма: B2 = ibtt против ibt; сравнение с per-side ярусом - названный пробел)."]
    HDR = "%-8s %-6s %-8s %8s %10s %10s %10s" % ("нога", "эпоха", "рука", "циклов",
                                                  "доход/год", "пол", "доход/сделку")
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            for arm in ("ic", "ibt", "ibtt"):
                m = metrics(sym, era, arm)
                if m:
                    L.append("%-8s %-6s %-8s %8d %10.0f %10.0f %10.2f" %
                             (sym, era, arm, m["cycles"], m["yearly"], m["floor"],
                              m["income_trade"]))
    b1, b2 = [], []
    for sym in LEGS:
        ok1 = ok2 = True
        for era in ERAS:
            c = metrics(sym, era, "ic")
            b = metrics(sym, era, "ibt")
            bt = metrics(sym, era, "ibtt")
            if not c or not b or not bt:
                continue
            ok1 = ok1 and abs(b["income_trade"] - c["income_trade"]) <= 0.10 * max(
                abs(c["income_trade"]), 0.01)
            ok2 = ok2 and bt["floor"] <= b["floor"]
        if ok1:
            b1.append(sym)
        if ok2:
            b2.append(sym)
    L.append("")
    L.append(f"B1 подкуп - шифтер (доход/сделку в 10% от контроля): {len(b1)}/7 {b1} "
             f"(прогноз 5/7, ставка 0.5 - НО решение: если B1 провален, подкуп = рычаг)")
    L.append(f"B2 ярус на подкупе не углубляет пол подкупа: {len(b2)}/7 {b2} "
             f"(прогноз 5/7, ставка 0.55)")
    L.append("РЕШЕНИЕ note_1127bite: подкуп входит в семейство навыков, только если B1 "
             "ПРОВАЛЕН (он рычаг, а не шифтер) И B2 держится.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    m = metrics("GBPCAD", "mid", "ic")
    assert m is not None and m["cycles"] > 0, m
    print("самопроверка t613_bite_score: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 bite score")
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
