# -*- coding: utf-8 -*-
"""T-531 PHASE 2: GLUE AND SIGN THE WINDOW 2011-01-01..2018-06-01 OF EVERY LEG, SO THAT THE ROLLING STARTS 2011-2014 AND THE SNB DAY OF 2015-01-15 EXIST FOR ALL NINE.

WHY. Phase 1 of T-531 (107 windows, docs/reports/T531_rolling_floor.txt) could only start where a SIGNED covering tick window already existed with 19 days of pre-roll: the signed windows are
2008-01..2015-03 and 2014-03..2022-06 (2010-05..2015-03 for the extra legs; USDJPY and GBPCHF have their own), so no start lies in 2011-01..2014-03 and the SNB day (2015-01-15) is inside a window
only for seven legs. One window per leg, 2011-01-01..2018-06-01 (7.4 years), covers every start from 2011-01-20 to 2014-03 with the full 1497 days and holds the SNB day for everybody.
HOW. The sequence of scripts/t485_anchor_pipeline.py, one leg after the other (the feed is asked by ONE stream - parallel signing slowed three-fold and got hours rejected): glue the monthly files
(scripts/duka_merge_window.py, whole months) and sign by the T-470 procedure (the feed is asked about the holes twice, t470_history.verify_window stamps it, never with allow_large). A refused window
blocks that leg only and is listed: which years to throw out is the operator's decision. Resumable: a window that exists and is signed is skipped. Disk: about 2 GB per window, checked against D:.

    python -X utf8 scripts/t531_phase2.py                # the plan
    python -X utf8 scripts/t531_phase2.py --run          # glue and sign what is not done, in order
    python -X utf8 scripts/t531_phase2.py --self-test
After it: python -X utf8 scripts/t531_rolling_floor.py --plan  (new cells appear), then --run --workers 2 and --report.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
WINDOW = ("2011-01-01", "2018-06-01")

def syms_needed(legs=LEGS9, conv=None) -> tuple:
    """The legs PLUS the pairs their profit is converted through.

    Paid for on 03.10.2026: USDCAD and NZDUSD are signed only because they
    happen to be legs themselves, while USDCHF is nobody's leg - so NZDCHF and
    GBPCHF asked the gate for an unsigned tape and SEVEN NZDCHF windows in a
    row died with code 1 while GBPCAD right after them returned 0. The list is
    DERIVED from the worker's own conv_pair, never typed out: a tenth leg
    brings its converter in with it.
    """
    if conv is None:
        import t470_history
        conv = t470_history.conv_pair
    out = list(legs)
    for s in legs:
        c = conv(s)
        if c and c not in out:
            out.append(c)
    return tuple(out)

DONE_LINE = "ВСЕ ОКНА ПОДПИСАНЫ"
SPARE_GB = 5.0


def months_of(window=WINDOW) -> list:
    """The calendar months [(y, m)] of a window glued from whole months: from the first month up to the one before the end month."""
    y, m = int(window[0][:4]), int(window[0][5:7])
    ye, me = int(window[1][:4]), int(window[1][5:7])
    out = []
    while (y, m) < (ye, me):
        out.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def steps(syms=LEGS9, window=WINDOW, path_of=None, signed=None, have=None) -> dict:
    """{'steps': [{'do': 'glue'|'sign', ...}], 'missing': {sym: [months]}, 'need_bytes': int}: what is left, leg by leg. A leg with a month missing gets NO step (and is named): a window glued over a hole
    in the monthly files would be signed as complete when it is not."""
    import t485_anchor_pipeline as P
    path_of, signed, have = path_of or P.window_path, signed or P.is_signed, have or P.months_present
    want = months_of(window)
    out, missing, need = [], {}, 0
    for s in syms:
        have_s = have(s)
        gone = [m for m in want if m not in have_s]
        if gone:
            missing[s] = ["%04d-%02d" % m for m in gone]
            continue
        p = path_of(s, window[0], window[1])
        if p is None:
            est = sum(have_s[m] for m in want)
            out.append({"do": "glue", "sym": s, "from": window[0], "to": window[1], "bytes": est})
            need += est
        if p is None or not signed(p):
            out.append({"do": "sign", "sym": s, "from": window[0], "to": window[1]})
    return {"steps": out, "missing": missing, "need_bytes": need}


def render(pl: dict, free_gb: float) -> str:
    L = ["T-531 ФАЗА 2: окно %s..%s у каждой из девяти ног" % WINDOW]
    for s, ms in sorted(pl["missing"].items()):
        L.append("  %s: не хватает месяцев %d (%s%s) - окно НЕ клеится" % (s, len(ms), ", ".join(ms[:4]), " ..." if len(ms) > 4 else ""))
    for st in pl["steps"]:
        L.append("  %s %s %s..%s%s" % ("склеить" if st["do"] == "glue" else "подписать", st["sym"], st["from"], st["to"], " (~%.1f ГБ)" % (st["bytes"] / 2 ** 30) if st["do"] == "glue" else ""))
    if not pl["steps"] and not pl["missing"]:
        L.append("  всё склеено и подписано")
    L.append("  диск: нужно около %.1f ГБ, свободно %.1f ГБ, запас %.0f ГБ -> %s" % (pl["need_bytes"] / 2 ** 30, free_gb, SPARE_GB, "хватает" if free_gb - pl["need_bytes"] / 2 ** 30 >= SPARE_GB else "НЕ ХВАТАЕТ"))
    return "\n".join(L)


def run(pl: dict, free_gb: float, execute=None, log=print) -> int:
    """0 when every leg's window is glued and signed (prints DONE_LINE), 2 when a leg is missing months or a step was refused, 3 when the disk does not have the room. A refused window blocks that leg only."""
    import t485_anchor_pipeline as P
    if free_gb - pl["need_bytes"] / 2 ** 30 < SPARE_GB:
        log("[фаза 2] диска не хватает: нужно %.1f ГБ, свободно %.1f ГБ, запас %.0f ГБ" % (pl["need_bytes"] / 2 ** 30, free_gb, SPARE_GB))
        return 3
    failed = (execute or P.execute)(pl["steps"], log=log)
    for st, why in failed:
        log("[фаза 2] ОТКАЗ %s %s %s..%s: %s" % (st["do"], st["sym"], st["from"], st["to"], why))
    if failed or pl["missing"]:
        log("[фаза 2] не всё: отказов %d, ног с дырами в месяцах %d" % (len(failed), len(pl["missing"])))
        return 2
    log("[фаза 2] " + DONE_LINE)
    return 0


def self_test() -> int:
    # months of the window: whole calendar months up to the one before the end month
    ms = months_of(("2011-01-01", "2011-04-01"))
    assert ms == [(2011, 1), (2011, 2), (2011, 3)] and months_of(WINDOW)[0] == (2011, 1) and months_of(WINDOW)[-1] == (2018, 5) and len(months_of(WINDOW)) == 89
    assert months_of(("2011-11-01", "2012-02-01")) == [(2011, 11), (2011, 12), (2012, 1)]
    win = ("2011-01-01", "2011-04-01")
    full = {m: 100 for m in months_of(win)}
    # nothing exists: glue then sign per leg, in leg order, with the bytes of the months; an existing unsigned window gets only the signature; a signed one nothing; a hole in the months blocks the leg
    exists = {"A": "pA", "B": "pB"}
    sg = {"pA": True, "pB": False}
    pl = steps(("A", "B", "C", "D"), win, path_of=lambda s, a, b: exists.get(s), signed=lambda p: sg.get(p, False),
               have=lambda s: {k: v for k, v in full.items() if k != (2011, 2)} if s == "D" else full)
    got = [(st["do"], st["sym"]) for st in pl["steps"]]
    assert got == [("sign", "B"), ("glue", "C"), ("sign", "C")], got
    assert pl["missing"] == {"D": ["2011-02"]} and pl["need_bytes"] == 300 and [st for st in pl["steps"] if st["do"] == "glue"][0]["bytes"] == 300
    # the render names holes, steps and the disk verdict
    txt = render(pl, 50.0)
    assert "D: не хватает месяцев 1" in txt and "склеить C" in txt and "подписать B" in txt and "хватает" in txt and "НЕ ХВАТАЕТ" not in txt
    assert "НЕ ХВАТАЕТ" in render(pl, 1.0)
    holes_only = {"steps": [], "missing": {"D": ["2011-02"]}, "need_bytes": 0}              # a hole and nothing to do must never read as 'all done'
    assert "всё склеено и подписано" not in render(holes_only, 50.0) and "D: не хватает месяцев 1" in render(holes_only, 50.0)
    assert "всё склеено и подписано" in render({"steps": [], "missing": {}, "need_bytes": 0}, 50.0)
    # run: no room -> 3 and nothing executed; a refusal -> 2 and it is logged; a hole -> 2 even when every step passed; all done -> 0 with the line
    logs, calls = [], []

    def ok(steps_, log=print):
        calls.append(list(steps_))
        return []
    big = dict(pl, need_bytes=10 * 2 ** 30)
    assert run(big, 12.0, execute=ok, log=logs.append) == 3 and calls == []
    bad = lambda steps_, log=print: [(steps_[0], "feed refused 3 hours")]                                       # noqa: E731
    assert run(pl, 100.0, execute=bad, log=logs.append) == 2 and any("ОТКАЗ sign B" in x and "feed refused" in x for x in logs)
    assert run(pl, 100.0, execute=ok, log=logs.append) == 2 and calls and DONE_LINE not in " ".join(logs[-2:])      # the hole of D keeps it red
    clean = {"steps": [], "missing": {}, "need_bytes": 0}
    logs.clear()
    assert run(clean, 100.0, execute=ok, log=logs.append) == 0 and DONE_LINE in logs[-1]
    # the converters are DERIVED from the worker, not typed: a leg whose
    # profit converts through a non-leg pair brings that pair into the plan
    assert syms_needed(("GBPCHF", "NZDCHF"), conv=lambda s: "USDCHF") == ("GBPCHF", "NZDCHF", "USDCHF")
    assert syms_needed(("USDJPY",), conv=lambda s: None) == ("USDJPY",)
    assert syms_needed() == LEGS9 + ("USDCHF",), syms_needed()
    print("t531_phase2 self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t485_anchor_pipeline as P
    pl = steps(syms_needed())
    free = shutil.disk_usage(os.path.splitdrive(P.CACHE)[0] + os.sep).free / 2 ** 30
    print(render(pl, free))
    return run(pl, free) if a.run else 0


if __name__ == "__main__":
    sys.exit(main())
