# -*- coding: utf-8 -*-
"""Gap inventory for the Denya-blocked symbols (2026-08-04): after three
daytime refetch rounds, what is STILL missing and is it the broker's or
ours? Prints, per symbol, the newest 2022-covering window, its cache edge
and every non-holiday hole over the 48h ceiling.

Decision rule this feeds (three-strikes): a hole surviving three daytime
refetches is a genuine broker gap -> either accept it consciously
(mark_verified allow_large) when it is small relative to the test window,
or SHORTEN/DROP the symbol when it eats a meaningful slice.

  python -X utf8 scripts/gap_inventory.py [SYM ...]
"""
from __future__ import annotations

import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tick_cache")
DEFAULT = ["USDJPY", "AUDJPY", "CADJPY", "CHFJPY", "NZDJPY", "AUDNZD",
           "EURGBP", "EURCHF", "GBPAUD", "NZDUSD", "EURAUD", "EURJPY"]


def main() -> None:
    syms = sys.argv[1:] or DEFAULT
    for s in syms:
        qs = sorted(glob.glob(os.path.join(CACHE, f"{s}_2022*.parquet.quality.json")),
                    key=os.path.getmtime)
        if not qs:
            print(f"{s:8} НЕТ окна с 2022 (брокер не отдаёт глубину)")
            continue
        q = json.load(open(qs[-1], encoding="utf-8"))
        name = os.path.basename(qs[-1])
        edge = name.split("_")[2]
        # field names are duration_hours/start/end (an earlier version of
        # this script guessed hours/from/to and reported "0 holes" for a
        # window the data gate was refusing over a 2184h hole - never
        # trust a summary field you have not read from the writer)
        gaps = q.get("gaps") or []
        NON_HOLIDAY_CEIL = 48.0
        HOLIDAY_CEIL = 120.0    # tick_cache._MAX_HOLIDAY_HOURS
        big = [g for g in gaps
               if (g.get("duration_hours") or 0) >
               (HOLIDAY_CEIL if g.get("holiday") else NON_HOLIDAY_CEIL)]
        verified = q.get("verified", False)
        accepted = q.get("accepted_incomplete", False)
        # accepted_incomplete = a human/agent looked at the surviving hole
        # and consciously accepted it; the gate then lets the window pass
        state = "ПРИНЯТО" if (big and accepted) else f"verified={str(verified)}"
        head = f"{s:8} край={edge} {state:14} блокирующих дыр={len(big)}"
        if not big:
            print(f"{head}  (всего дыр в файле: {len(gaps)})")
            continue
        worst = max(big, key=lambda g: g.get("duration_hours") or 0)
        tot = sum(g.get("duration_hours") or 0 for g in big)
        print(f"{head}  суммарно={tot:.0f}ч  худшая={worst.get('duration_hours'):.0f}ч")
        for g in sorted(big, key=lambda g: -(g.get("duration_hours") or 0))[:3]:
            print(f"           {g.get('duration_hours'):7.0f}ч  "
                  f"{str(g.get('start'))[:16]} .. {str(g.get('end'))[:16]}"
                  f"  {g.get('holiday') or 'НЕ праздник'}")


if __name__ == "__main__":
    main()
