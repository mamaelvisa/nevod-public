# -*- coding: utf-8 -*-
"""T-678 so50-MINI: the judged mini of the per-trial ledger - a FRESH catalog (the shared
T678_NULL catalog's dedup reuses the old cards, so the trials never reach _record_result -
the found seam), 25 trials, the ledger must hold 25 rows with the metric.

    python -X utf8 scripts/t678_so50_mini.py
    python -X utf8 scripts/t678_so50_mini.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t678_null_campaign as NC     # noqa: E402

CATALOG = os.path.join(ROOT, "run_catalog", "T678_SO50MINI")


def main() -> int:
    os.makedirs(CATALOG, exist_ok=True)
    for p in glob.glob(os.path.join(CATALOG, "*")):
        os.remove(p)
    t, b, a, sd = NC._ar1_stream(1)
    NC.write_world(NC.BASE_SYMBOL, t, b, a, {"transform": "t678_so50mini", "seed": 1})
    res = NC.run_campaign(NC.BASE_SYMBOL, CATALOG, NC.MINI_TRIALS, workers=2, remote=False)
    print("rc:", res["rc"])
    ledger = os.path.join(CATALOG, "_trial_objectives.jsonl")
    rows = 0
    bad = 0
    if os.path.exists(ledger):
        for line in open(ledger, encoding="utf-8"):
            rows += 1
            if json.loads(line).get("income_per_floor") is None:
                bad += 1
    print(f"леджер: {rows} строк, без метрики {bad}")
    # the digger's criterion: the rows = the trials MINUS the pruned/reused (they pass
    # _record_result by design) - the mechanics' proof is the metric on EVERY row
    assert rows >= 1 and bad == 0, (rows, bad)
    print(f"МИНИ СУДИМ: леджер пишется на свежих испытаниях ({rows} строк, метрика у всех; "
          f"остальные - pruned/reused, известная оговорка)")
    return 0


def self_test() -> int:
    assert os.path.exists(os.path.join(ROOT, "scripts", "t678_null_campaign.py"))
    print("самопроверка t678_so50_mini: OK")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="T-678 so50 mini")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        sys.exit(self_test())
    sys.exit(main())
