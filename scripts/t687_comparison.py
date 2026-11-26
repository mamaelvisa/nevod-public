# -*- coding: utf-8 -*-
"""T-687 comparison table: the static twin (no falling tier) vs the best falling-tier arm per
leg-era, from the saved documents. The 'best' arm = max income/floor among the 6 (the production
criterion) - an IN-SAMPLE per-cell maximum, so the table is descriptive, not a selection; the
honest transfer of the axis is the stage-3 search under the T-678 null bar.

    python -X utf8 scripts/t687_comparison.py --write docs/reports/T687_comparison.txt
    python -X utf8 scripts/t687_comparison.py --self-test
"""
# table:ok - a descriptive comparison of saved documents (per-cell max is named in-sample, no
# selection is performed, no ranking is claimed)
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t687_interim_table as IT       # noqa: E402  (rerun-aware reader)
from capital_floor import floor_estimate   # noqa: E402

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
YEARS = {"early": 4.6, "mid": 7.3}
ARMS = ("tier4_25", "tier4_50", "tier6_25", "tier6_50", "tier8_25", "tier8_50")


def cell(sym: str, era: str, arm: str) -> dict:
    p, _ = IT.doc_path(sym, ERAS[era][0], ERAS[era][1], arm)
    d = json.load(gzip.open(p, "rt", encoding="utf-8"))
    r = IT.doc_row(p)
    hours = (d.get("leg") or {}).get("hours") or []
    fl = [x[1] for x in hours]
    mg = [x[2] if len(x) > 2 else 0.0 for x in hours]
    r["floor"] = floor_estimate(fl, mg, reserve_rule="so50", n_obs=1,
                                obs_kind="час").floor
    raw = [c for c in (d.get("cycles_raw") or []) if isinstance(c, dict)
           and c.get("closed") is not False]
    profits = [float(c["profit"]) for c in raw if c.get("profit") is not None]
    wins = sum(1 for v in profits if v > 0)
    r["win_rate"] = round(100.0 * wins / len(profits), 1) if profits else None
    if profits:
        m = sum(profits) / len(profits)
        sd = (sum((v - m) ** 2 for v in profits) / len(profits)) ** 0.5
        r["cycle_mean"] = round(m, 1)
        r["cycle_std"] = round(sd, 1)
        r["sharpe_like"] = round(m / sd, 3) if sd > 0 else None
    else:
        r["cycle_mean"] = r["cycle_std"] = r["sharpe_like"] = None
    return r


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t687_comparison.py; документы logs/t485_hist/arms (rerun "
         "побеждает отравленную первую копию); СТАТИЧЕСКИЙ ДВОЙНИК = без падающего яруса; "
         "ЛУЧШАЯ РУКА = максимум доход/пол среди 6 рук (названа в колонке arm) - это "
         "ВНУТРИОКОННЫЙ максимум (проклятие победителя в силе): таблица описательная, не отбор; "
         "доход/пол = доход / пол so50; sharpe_like = средняя прибыль цикла / стд закрытых "
         "циклов (настоящий Шарп требует кривой счёта, её в документах нет - названо, не скрыто); "
         "p95 дней - из cycles_raw.",
         "ГРАНИЦА КОРПУСА: на окно одна траектория цены, ноги делят валюты и даты."]
    HDR = ("%-8s %-6s %-10s %7s %9s %9s %9s %9s %9s %7s %8s %8s %8s" %
           ("нога", "эпоха", "рука", "циклов", "доход", "доход/пол", "пол", "p95 дн",
            "доход/год", "win%", "ср.цикл", "стд.цикл", "шарп-л"))
    L.append(HDR)
    for sym in LEGS:
        for era in ERAS:
            t = cell(sym, era, "static")
            best_arm, best_r = None, None
            for arm in ARMS:
                r = cell(sym, era, arm)
                v = r["income"] / r["floor"]
                if best_r is None or v > best_r["income"] / best_r["floor"]:
                    best_arm, best_r = arm, r
            def fmt(r, arm):
                return ("%-8s %-6s %-10s %7d %9.0f %9.3f %9.0f %9.1f %9.0f %7s %8s %8s %8s" % (
                    sym, era, arm, r["cycles"], r["income"], r["income"] / r["floor"],
                    r["floor"], r["p95"], r["income"] / YEARS[era],
                    ("%.1f" % r["win_rate"]) if r["win_rate"] is not None else "-",
                    ("%.1f" % r["cycle_mean"]) if r["cycle_mean"] is not None else "-",
                    ("%.1f" % r["cycle_std"]) if r["cycle_std"] is not None else "-",
                    ("%.3f" % r["sharpe_like"]) if r["sharpe_like"] is not None else "-"))
            L.append(fmt(t, "twin"))
            L.append(fmt(best_r, best_arm))
            L.append("")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="T-687 twin vs best falling-tier arm")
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
    c = cell("GBPCAD", "mid", "tier6_50")
    assert c["cycles"] == 11891, c
    assert 40000 < c["floor"] < 50000, c
    assert c["win_rate"] is not None and 0 <= c["win_rate"] <= 100
    print("самопроверка t687_comparison: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
