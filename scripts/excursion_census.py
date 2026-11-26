# -*- coding: utf-8 -*-
"""Excursion census: after a floating-drawdown trigger, does the move
CONTINUE (a rescue/dodge would have helped) or V-REVERSE (any dodge sells
the bottom and fights the grid's own edge)?

Born 2026-08-09 from the user's rescue-guard question ("гард-спасатель:
при загуле сетки - крупная ставка по тренду с прижатым TP") and the
drone-manoeuvrability metaphor. Runs on SAVED hourly floating curves -
zero engine time.

WHAT IT FOUND (2026-08-10, with CADJPY's catastrophe backfilled):

  trigger -15% of deposit, save at 2x depth, heal at -5%:
    8 accepted-class FX legs (T3 + T36 + GBPJPY):  0 continuations of 34+
    trend-prone rejected leg (CADJPY):             9 continuations
    gold BELOW its capital floor ($10k vs $312k):  59% continuations

  Every continuation in the FX group belongs to a leg the trendiness
  screen (T41) already flags or the acceptance gate (T43) already
  rejects. Above the floor, on route-approved instruments, excursions
  V-reverse essentially ALWAYS - that reversal statistic IS the edge the
  grid sells, so any depth-triggered bet/close/reversal shorts the
  strategy's own edge at its most concentrated point. Below the floor or
  on trend-prone instruments the statistic flips - but those are exactly
  the deployments route planning and the floor rule exclude.

  MANOEUVRABILITY, therefore, is not a reflex: it is altitude (deposit
  >= floor, Т38), constitution (geometry scaled to the grove, Т40/Т44's
  asymmetric tiers) and route choice (Т41). The only reflexes that cannot
  double-lose are the ones that FORGO rather than BET: freeze-ladder /
  per-side derisk at depth (the direction that already beat the account
  guard in task #14) - a designed A/B if ever needed, not a default.

    python -X utf8 scripts/excursion_census.py
    python -X utf8 scripts/excursion_census.py --runs T42_XAUUSD_1M --triggers 0.05 0.10
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_GROUPS = {
    "FX (принятый класс)": ["T3_EURCAD", "T3_USDCAD", "T3_GBPUSD", "T13R_GBPJPY",
                            "T36_AUDCAD", "T36_GBPCHF", "T36_CADCHF", "T36_AUDNZD"],
    "трендовая (отвергнута воротами)": ["T13R_CADJPY"],
    "ниже капитального пола": ["T13R_XAUUSD"],
}


def census(runs: list[str], trig: float, save_mult: float = 2.0,
           heal: float = 0.05) -> dict:
    """One pass: episodes begin at floating <= -trig of the deposit and end
    at the FIRST of: depth save_mult*trig (continuation - a dodge would
    have saved capital) or recovery to -heal (V-reversal - sitting healed
    the grid, a dodge would have sold the bottom)."""
    save = trig * save_mult
    cont = rev = uns = 0
    by_run = collections.Counter()
    for run in runs:
        for f in glob.glob(os.path.join(ROOT, "run_catalog", run,
                                        "fold*_OOS_curves", "*.json")):
            try:
                d = json.load(open(f, encoding="utf-8"))
            except Exception:                                # noqa: BLE001
                continue
            dep = float(d.get("deposit") or 10000.0)
            fm = np.array(d["floating_min"], dtype=float) / dep
            i = 0
            while i < len(fm):
                if fm[i] <= -trig:
                    j, out = i, None
                    while j < len(fm):
                        if fm[j] <= -save:
                            out = "cont"; break
                        if fm[j] >= -heal:
                            out = "rev"; break
                        j += 1
                    if out == "cont":
                        cont += 1
                        by_run[run] += 1
                    elif out == "rev":
                        rev += 1
                    else:
                        uns += 1
                    i = j + 1 if j > i else i + 1
                    while i < len(fm) and fm[i] <= -trig:
                        i += 1
                else:
                    i += 1
    return {"episodes": cont + rev + uns, "cont": cont, "rev": rev,
            "unresolved": uns, "cont_by_run": dict(by_run)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=None,
                    help="прогоны одной группой; по умолчанию - три группы")
    ap.add_argument("--triggers", nargs="*", type=float,
                    default=[0.10, 0.15, 0.20, 0.30])
    a = ap.parse_args()
    groups = ({"выбранные": a.runs} if a.runs else DEFAULT_GROUPS)
    for name, runs in groups.items():
        print(f"\n=== {name} ===")
        for t in a.triggers:
            r = census(runs, t)
            tot = r["cont"] + r["rev"]
            share = f"{r['cont']/tot:.0%}" if tot else "-"
            extra = f"  прод. по прогонам: {r['cont_by_run']}" if r["cont_by_run"] else ""
            print(f"  триггер -{t:.0%}: эпизодов {r['episodes']}, "
                  f"продолжений {r['cont']}, V {r['rev']}, доля {share}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
