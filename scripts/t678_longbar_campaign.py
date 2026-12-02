# -*- coding: utf-8 -*-
"""T-678 LONG-BAR CAMPAIGN: the first-rung null campaign on the 2-year early world - the
t678_null_campaign's run_campaign with the first-rung window constants patched (the module
reads its globals - named), the catalog T678_LONGBAR, the production entry byte-for-byte.

    python -X utf8 scripts/t678_longbar_campaign.py --mini     # 25 trials, local 2 workers
    python -X utf8 scripts/t678_longbar_campaign.py --full     # 300 trials, the farm
    python -X utf8 scripts/t678_longbar_campaign.py --self-test
"""
# table:ok - the null campaign runner, not a verdict table
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import datetime as dt                    # noqa: E402
import t678_null_campaign as NC          # noqa: E402
import t678_longbar_world as LW          # noqa: E402

CATALOG = os.path.join(ROOT, "run_catalog", "T678_LONGBAR2")
# the SECOND rung's catalog is FRESH: the shared T678_LONGBAR's dedup reuses the first
# rung's 300 cards, so the so50-ledger re-run never reaches _record_result (the mini's seam)
MINI_TRIALS = 25
FULL_TRIALS = 300


def patch_constants() -> None:
    """Point the t678 module's window globals at the first-rung window (named, not hidden)."""
    NC.ANCHOR = LW.ANCHOR
    NC.WINDOW_FROM = LW.WINDOW_FROM
    NC.WINDOW_TO = LW.WINDOW_TO
    NC.FETCH_TO = LW.FETCH_TO


def mini() -> int:
    patch_constants()
    print(f"T-678 LONGBAR МИНИ: {MINI_TRIALS} испытаний, локально 2 воркера, "
          f"окно {LW.WINDOW_FROM.date()}..{LW.WINDOW_TO.date()}")
    res = NC.run_campaign(NC.BASE_SYMBOL, CATALOG, MINI_TRIALS, workers=2, remote=False)
    print("rc:", res["rc"])
    for ln in res["best"]:
        print(" ", ln)
    return res["rc"]


def full() -> int:
    patch_constants()
    print(f"T-678 LONGBAR ПОЛНЫЙ: {FULL_TRIALS} испытаний, ферма, "
          f"окно {LW.WINDOW_FROM.date()}..{LW.WINDOW_TO.date()}")
    res = NC.run_campaign(NC.BASE_SYMBOL, CATALOG, FULL_TRIALS, workers=2, remote=True)
    print("rc:", res["rc"])
    for ln in res["best"]:
        print(" ", ln)
    return res["rc"]


def self_test() -> int:
    assert LW.WINDOW_FROM == dt.datetime(2010, 5, 20, 0, 0)
    patch_constants()
    assert NC.WINDOW_FROM == LW.WINDOW_FROM
    print("самопроверка t678_longbar_campaign: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-678 long-bar campaign")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.mini:
        return mini()
    if args.full:
        return full()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
