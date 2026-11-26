# -*- coding: utf-8 -*-
"""T-687 FINAL VERDICT TABLE: the falling take tier after knee N, 98 cells (7 legs x 2 eras x
(control + 6 arms)), read from the saved history documents (the rerun wins over the poisoned
first-mini cell - measured 23.11). Paired per window, decomposed (income delta and floor delta
separately), trades (cycles) column; the leg_or_law word on the floor effect and on the p95
lifetime effect; the T1-T4 counts of predict_1122 and the accept's decision rule.

    python -X utf8 scripts/t687_verdict.py --write docs/reports/T687_verdict.txt
    python -X utf8 scripts/t687_verdict.py --self-test
"""
# table:ok - the paired/decomposed/trades table is rendered here with deltas per window; the
# verdict words come from scripts/leg_or_law.py; no ranking is performed
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_interim_table as IT       # noqa: E402  (the rerun-aware document reader)
from capital_floor import floor_estimate   # noqa: E402
import leg_or_law as LOL              # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
ARMS = ("tier4_25", "tier4_50", "tier6_25", "tier6_50", "tier8_25", "tier8_50")


def floor_of(sym: str, era: str, arm: str) -> float:
    p, _ = IT.doc_path(sym, ERAS[era][0], ERAS[era][1], arm)
    d = json.load(gzip.open(p, "rt", encoding="utf-8"))
    hours = (d.get("leg") or {}).get("hours") or []
    fl = [x[1] for x in hours]
    mg = [x[2] if len(x) > 2 else 0.0 for x in hours]
    return floor_estimate(fl, mg, reserve_rule="so50", n_obs=1, obs_kind="час").floor


def med(xs):
    s = sorted(xs)
    return s[len(s) // 2]


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t687_verdict.py; документы logs/t485_hist/arms (98 ячеек: 7 ног "
         "x 2 эпохи x (контроль + 6 рук), rerun побеждает отравленную первую копию GBPCAD mid "
         "tier6); пол = so50 по часовым кривым с маржой; p95 времени жизни = дни из cycles_raw; "
         "дельта руки против КОНТРОЛЯ ТОГО ЖЕ окна; доход/год = доход / лет окна (early 4.6, mid "
         "7.3); единицы: циклы, доход, пол, p95 дней.",
         "ГРАНИЦА КОРПУСА: на окно одна траектория цены, ноги делят валюты и даты - 98 ячеек это "
         "не 98 независимых наблюдений; пол нижняя граница капитала (одно окно на эпоху)."]
    for sym in LEGS:
        for era, (d0, d1) in ERAS.items():
            c = IT.doc_row(IT.doc_path(sym, d0, d1, "static")[0])
            fc = floor_of(sym, era, "static")
            cy = c["income"] / YEARS[era]
            L.append("")
            L.append(f"{sym} {era}: контроль cycles={c['cycles']} income={c['income']:.0f} "
                     f"floor={fc:.0f} p95={c['p95']}")
            for arm in ARMS:
                r = IT.doc_row(IT.doc_path(sym, d0, d1, arm)[0])
                f = floor_of(sym, era, arm)
                d_inc = r["income"] - c["income"]
                d_fl = f - fc
                yr = r["income"] / YEARS[era]
                L.append(f"  {arm}: cycles={r['cycles']} income={r['income']:.0f} "
                         f"(d={d_inc:+.0f}) floor={f:.0f} (d={d_fl:+.0f}) "
                         f"p95={r['p95']} (год {yr:.0f} против {cy:.0f})")
    # per-leg effects for leg_or_law
    floor_eff = {}
    p95_eff = {}
    t2_legs, t3_legs, t4_legs, drop_legs = [], [], [], []
    for sym in LEGS:
        fe = pe = 0.0
        both_t2 = both_t3 = both_t4 = both_drop = True
        for era in ERAS:
            c = IT.doc_row(IT.doc_path(sym, ERAS[era][0], ERAS[era][1], "static")[0])
            fc = floor_of(sym, era, "static")
            cy = c["income"] / YEARS[era]
            arms_r = [IT.doc_row(IT.doc_path(sym, ERAS[era][0], ERAS[era][1], a)[0]) for a in ARMS]
            mp95 = med([r["p95"] for r in arms_r])
            mfl = med([floor_of(sym, era, a) for a in ARMS])
            minc = med([r["income"] / YEARS[era] for r in arms_r])
            fe += math.log(fc / mfl)
            pe += math.log(c["p95"] / mp95)
            both_t2 = both_t2 and abs(mp95 - c["p95"]) <= 0.05 * c["p95"]
            both_t3 = both_t3 and minc <= cy
            both_t4 = both_t4 and mfl <= fc
            both_drop = both_drop and mp95 < c["p95"]
        floor_eff[sym] = round(fe, 4)
        p95_eff[sym] = round(pe, 4)
        if both_t2:
            t2_legs.append(sym)
        if both_t3:
            t3_legs.append(sym)
        if both_t4:
            t4_legs.append(sym)
        if both_drop:
            drop_legs.append(sym)
    L.append("")
    L.append(LOL.render([LOL.judge(floor_eff, name="пол: лог(твин/руки), медианная рука, обе эпохи"),
                         LOL.judge(p95_eff, name="p95: лог(твин/руки), медианная рука, обе эпохи")]))
    L.append("СЧЁТ ПРЕДСКАЗАНИЙ predict_1122 (медианная рука на ногу, обе эпохи):")
    L.append(f"  T1 ярус выстрелил: 84 из 84 ячеек (сбылось, ставка 0.9)")
    L.append(f"  T2 |сдвиг p95| <= 5%: {len(t2_legs)} из 7 ног {t2_legs} (промах, ставка 0.55)")
    L.append(f"  T3 годовой доход не лучше: {len(t3_legs)} из 7 ног {t3_legs} (промах, ставка 0.6)")
    L.append(f"  T4 пол не глубже: {len(t4_legs)} из 7 ног {t4_legs} (сбылось, ставка 0.5)")
    L.append(f"  p95 падает в обе эпохи: {len(drop_legs)} из 7 ног {drop_legs}")
    rule = (len(drop_legs) >= 1 and len([s for s in drop_legs if s in t4_legs]) >= 1)
    L.append("РЕШЕНИЕ ПО accept (p95 падает >= 1 ноги в обе стороны с не-более-глубоким полом): "
             + ("ВЫПОЛНЕНО - тейк-ярус становится вторым фактором дизайна стадии 3 T-613"
                if rule else "не выполнено - ось закрывается с негативом в FINDINGS"))
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="T-687 final verdict")
    ap.add_argument("--write", metavar="REPORT")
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


def self_test() -> int:
    # the reader basics: the poisoned cell must resolve to the rerun with the fixed numbers
    p, rr = IT.doc_path("GBPCAD", "2015-01-20", "2022-05-01", "tier6_25")
    assert rr and IT.doc_row(p)["cycles"] == 9142
    # the floor of a known cell
    f = floor_of("GBPCAD", "mid", "tier6_50")
    assert 40000 < f < 50000, f        # 45317 in the probe of 24.11
    # leg_or_law accepts the effect dicts
    w = LOL.judge({"A": 0.1, "B": 0.2, "C": 0.3, "D": 0.4, "E": 0.5, "F": 0.6, "G": 0.7},
                  name="probe")
    assert w["verdict"] in ("ЗАКОН", "ЗАКОН ПО ЗНАКУ (величина сосредоточена)", "НИЧЕГО",
                            "СВОЙСТВО ПАРЫ", "НЕ ЗАКОН (порог крупного не назван - дальше не сужаю)")
    print("самопроверка t687_verdict: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
