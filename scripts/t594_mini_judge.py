"""T-594: JUDGE THE TWO MINI-RUNS BY THEIR WRITTEN PREDICTIONS (docs/tasks.yaml T-594: predict_1013c A1-A4 and B1-B4 with the checks of amend_1013c).

A mini-run that merely finishes proves nothing (CLAUDE.md, 'after ANY code edit, a mini-run BEFORE the long one'): it must be JUDGED - did the changed path fire, and is there a number that could only look like
this if it did? This module reads the two documents and prints each item as HIT or MISS WITH THE NUMBER, so that the verdict is a table, not a memory.

  MINI A  (--dec): the take-decay arm dec365 (take_profit_decay_after_hours_base_* = 8760 h, take_profit_decay_frac_base_* = 1.0) on EURCAD early against the per-side noop control of the same cell:
    A1 the arm FIRES: its cycles differ from the control's;  A2 the control's long basket closes earlier: the arm's longest cycle is at most 787 days (the control's was 788) - or the arm has no cycle of 365
    days or more;  A3 both halves no worse: income above the control's and floor not above it;  A4 wall time at most 40 minutes;  and (amend_1013c) the config_patch holds 8760.0 and 1.0 while the control's does not,
    and the first cycle (by open time) whose close differs from the control's lived 365 days or more in the arm - the decay cannot act on a younger basket.
  MINI B  (--ceil): the ceiling-corpus candidate k06_* (both ceilings 6) on EURCAD early:
    B1 the document's config_patch holds max_open_orders_base_buy == max_open_orders_base_sell == 6;  B2 the largest 'levels' of any cycle is at most 7;  B3 at least 2000 cycles (fewer than 500: the geometry is
    almost idle);  B4 wall time at most 15 minutes;  and (amend_1013c) the largest 'levels' is at least 5 (the ceiling binds) with the share of cycles that reach 6 knees printed.

    python -X utf8 scripts/t594_mini_judge.py --self-test
    python -X utf8 scripts/t594_mini_judge.py --dec [--leg EURCAD --era early]
    python -X utf8 scripts/t594_mini_judge.py --ceil NAME [--leg EURCAD --era early]
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
A2_MAX_DAYS = 787.0                          # predict_1013c A2 as written: the arm's longest cycle at most 787 days (the control's longest basket of EURCAD early lived 788); the letter, not the rounding (round 4: 787.80 is a MISS)
DEC_HOURS = 8760.0
A_WALL_S = 2400.0
B_WALL_S = 900.0
B_MIN_CYCLES = 2000
B_IDLE_CYCLES = 500
B_MAX_LEVELS = 7
B_MIN_LEVELS = 5


def lifetime_days(c: dict) -> float:
    return (c.get("lifetime_hours") or 0) / 24.0


def cycle_key(c: dict) -> tuple:
    return (c.get("direction"), c.get("open_time"))


def line(tag: str, ok, text: str) -> str:
    return "%-4s %s: %s" % (tag, "HIT " if ok else "MISS", text)


def judge_dec(ctl: dict, arm: dict, m_ctl: dict, m_arm: dict) -> list:
    """The MINI A table: the lines A1-A4 and the amend_1013c checks. `m_*` are the cell metrics (income, floor, ...)."""
    cc, ca = ctl["cycles_raw"], arm["cycles_raw"]
    same = len(cc) == len(ca) and all(abs((x.get("profit") or 0) - (y.get("profit") or 0)) < 1e-9 for x, y in zip(cc, ca))
    arm_max = max([lifetime_days(c) for c in ca] or [0.0])
    ctl_max = max([lifetime_days(c) for c in cc] or [0.0])
    out = [line("A1", not same, "the arm fires: cycles %d against %d in the control%s" % (len(ca), len(cc), " (IDENTICAL profits: the arm did nothing)" if same else ""))]
    out.append(line("A2", arm_max <= A2_MAX_DAYS, "the arm's longest cycle %.2f days against the control's %.2f (hit: at most %d, or none of 365+)" % (arm_max, ctl_max, A2_MAX_DAYS)))
    out.append(line("A3", m_arm["income"] > m_ctl["income"] and m_arm["floor"] <= m_ctl["floor"], "income %.0f against %.0f, floor %.0f against %.0f (hit: income above and floor not above)" % (m_arm["income"], m_ctl["income"], m_arm["floor"], m_ctl["floor"])))
    secs = arm.get("seconds")
    out.append(line("A4", secs is not None and secs <= A_WALL_S, "wall time %s s (hit: at most %d)" % ("%.0f" % secs if secs is not None else "?", A_WALL_S)))
    pa, pc = arm.get("config_patch") or {}, ctl.get("config_patch") or {}
    keys = ("take_profit_decay_after_hours_base_buy", "take_profit_decay_after_hours_base_sell")
    fk = ("take_profit_decay_frac_base_buy", "take_profit_decay_frac_base_sell")
    ok = all(pa.get(k) == DEC_HOURS for k in keys) and all(pa.get(k) == 1.0 for k in fk) and not any(k in pc for k in keys + fk)
    out.append(line("amend", ok, "the arm's config_patch holds %s=%s and %s=%s, the control's holds none of them: %s" % (keys[0], pa.get(keys[0]), fk[0], pa.get(fk[0]), not any(k in pc for k in keys + fk))))
    byk = {cycle_key(c): c for c in cc}
    diff = [c for c in ca if cycle_key(c) in byk and (abs((c.get("profit") or 0) - (byk[cycle_key(c)].get("profit") or 0)) > 1e-9 or c.get("close_time") != byk[cycle_key(c)].get("close_time"))]
    if diff:
        first = min(diff, key=lambda c: c.get("open_time") or "")
        out.append(line("amend", lifetime_days(first) >= 365, "the first differing cycle (by open time %s) lived %.0f days in the arm (hit: 365 or more), closed as %s at %s with profit %.1f; the control's closed at %s with profit %.1f" % (
            first.get("open_time"), lifetime_days(first), first.get("close_reason"), first.get("close_time"), first.get("profit") or 0, byk[cycle_key(first)].get("close_time"), byk[cycle_key(first)].get("profit") or 0)))
    else:
        out.append(line("amend", False, "no cycle of the arm differs from its twin in the control (by direction and open time)"))
    return out


def judge_ceil(doc: dict, ceiling: int = 6) -> list:
    """The MINI B table: B1-B4 and the amend_1013c checks."""
    cyc = doc["cycles_raw"]
    p = doc.get("config_patch") or {}
    lv = [int(c.get("levels") or 0) for c in cyc]
    mx = max(lv or [0])
    reach = sum(1 for v in lv if v >= ceiling)
    out = [line("B1", p.get("max_open_orders_base_buy") == ceiling and p.get("max_open_orders_base_sell") == ceiling, "config_patch ceilings buy %s sell %s (hit: both %d)" % (p.get("max_open_orders_base_buy"), p.get("max_open_orders_base_sell"), ceiling))]
    out.append(line("B2", mx <= B_MAX_LEVELS, "the largest 'levels' is %d (hit: at most %d)" % (mx, B_MAX_LEVELS)))
    out.append(line("B3", len(cyc) >= B_MIN_CYCLES, "%d cycles (hit: at least %d%s)" % (len(cyc), B_MIN_CYCLES, "; BELOW %d: the geometry is almost idle" % B_IDLE_CYCLES if len(cyc) < B_IDLE_CYCLES else "")))
    secs = doc.get("seconds")
    out.append(line("B4", secs is not None and secs <= B_WALL_S, "wall time %s s (hit: at most %d)" % ("%.0f" % secs if secs is not None else "?", B_WALL_S)))
    out.append(line("amend", mx >= B_MIN_LEVELS, "the ceiling binds: largest 'levels' %d (hit: at least %d); cycles that reach %d knees: %d of %d (%.1f%%)" % (mx, B_MIN_LEVELS, ceiling, reach, len(cyc), (100.0 * reach / len(cyc)) if cyc else 0.0)))
    return out


def load(path: str):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    def cyc(d, o, life_d, profit, reason="tp", levels=3, close="2012-01-01T00:00:00"):
        return {"direction": d, "open_time": o, "lifetime_hours": life_d * 24.0, "profit": profit, "close_reason": reason, "levels": levels, "close_time": close}
    ctl = {"cycles_raw": [cyc(1, "2010-06-01", 10, 1.0), cyc(1, "2010-07-01", 788, -4.6, close="2012-09-07"), cyc(-1, "2010-08-01", 5, 2.0)], "config_patch": {}, "seconds": 100.0}
    arm = {"cycles_raw": [cyc(1, "2010-06-01", 10, 1.0), cyc(1, "2010-07-01", 500, -2.0, close="2011-11-14"), cyc(-1, "2010-08-01", 5, 2.0), cyc(1, "2011-11-15", 7, 0.5)],
           "config_patch": {"take_profit_decay_after_hours_base_buy": 8760.0, "take_profit_decay_after_hours_base_sell": 8760.0, "take_profit_decay_frac_base_buy": 1.0, "take_profit_decay_frac_base_sell": 1.0}, "seconds": 2400.0}
    mc, ma = {"income": -2553.0, "floor": 19543.0}, {"income": -2000.0, "floor": 19543.0}
    L = judge_dec(ctl, arm, mc, ma)
    check(len(L) == 6 and all(x.split()[1] == "HIT" for x in L), L)                                                        # everything hits
    check(L[0].startswith("A1   HIT : the arm fires: cycles 4 against 3") and "500.00 days against the control's 788.00 (hit: at most 787" in L[1] and "income -2000 against -2553, floor 19543 against 19543" in L[2] and "wall time 2400 s" in L[3], L)
    check("lived 500 days in the arm (hit: 365 or more), closed as tp at 2011-11-14 with profit -2.0; the control's closed at 2012-09-07 with profit -4.6" in L[5] and "2010-07-01" in L[5], L[5])
    # misses, one by one
    same = {"cycles_raw": list(ctl["cycles_raw"]), "config_patch": {}, "seconds": 100.0}
    Ls = judge_dec(ctl, same, mc, mc)
    check(Ls[0].startswith("A1   MISS") and "IDENTICAL profits" in Ls[0] and Ls[2].startswith("A3   MISS") and Ls[4].startswith("amend MISS") and Ls[5].startswith("amend MISS") and "no cycle of the arm differs" in Ls[5], Ls)
    long_arm = dict(arm, cycles_raw=[cyc(1, "2010-07-01", 788, -9.0), cyc(1, "2010-06-01", 10, 1.0)])
    check(judge_dec(ctl, long_arm, mc, ma)[1].startswith("A2   MISS"), "788 days is not at most 787")
    for days, hit in ((787.0, True), (787.001, False), (787.8, False), (364.0, True)):
        check(judge_dec(ctl, dict(arm, cycles_raw=[cyc(1, "2010-07-01", days, -9.0)]), mc, ma)[1].startswith("A2   HIT" if hit else "A2   MISS"), (days, "the letter of the prediction: at most 787 days"))
    short_arm = dict(arm, cycles_raw=[cyc(1, "2010-07-01", 364, -9.0)])
    check(judge_dec(ctl, short_arm, mc, ma)[1].startswith("A2   HIT") and "none of 365+" in judge_dec(ctl, short_arm, mc, ma)[1], "no cycle of 365 days or more is a hit")
    check(judge_dec(ctl, arm, mc, {"income": -2553.0, "floor": 19543.0})[2].startswith("A3   MISS") and judge_dec(ctl, arm, mc, {"income": -2000.0, "floor": 19544.0})[2].startswith("A3   MISS")
          and judge_dec(ctl, arm, mc, {"income": -2000.0, "floor": 19543.0})[2].startswith("A3   HIT"), "income strictly above, floor not above")
    check(judge_dec(ctl, dict(arm, seconds=2401.0), mc, ma)[3].startswith("A4   MISS") and judge_dec(ctl, dict(arm, seconds=None), mc, ma)[3].startswith("A4   MISS") and "wall time ? s" in judge_dec(ctl, dict(arm, seconds=None), mc, ma)[3], "wall time")
    bad_patch = dict(arm, config_patch={"take_profit_decay_after_hours_base_buy": 8760.0})
    check(judge_dec(ctl, bad_patch, mc, ma)[4].startswith("amend MISS") and judge_dec(dict(ctl, config_patch=dict(arm["config_patch"])), arm, mc, ma)[4].startswith("amend MISS"), "the patch is the arm's alone")
    young = dict(arm, cycles_raw=[cyc(1, "2010-06-01", 10, 1.0, close="2011-01-01T00:00:00"), cyc(1, "2010-07-01", 788, -4.6, close="2012-09-07"), cyc(-1, "2010-08-01", 5, 2.0)])
    check(judge_dec(ctl, young, mc, ma)[5].startswith("amend MISS") and "lived 10 days" in judge_dec(ctl, young, mc, ma)[5], "the decay cannot act on a basket younger than a year")
    check(L[4] == "amend HIT : the arm's config_patch holds take_profit_decay_after_hours_base_buy=8760.0 and take_profit_decay_frac_base_buy=1.0, the control's holds none of them: True", L[4])
    # different lengths with the same prefix are different cycles; None is 0 for a profit, a lifetime and a level; a profit differing by exactly 1e-9 is a difference
    extra = dict(ctl, cycles_raw=list(ctl["cycles_raw"]) + [cyc(1, "2011-01-01", 3, 0.0)])
    check(judge_dec(ctl, extra, mc, ma)[0].startswith("A1   HIT") and judge_dec(extra, ctl, mc, ma)[0].startswith("A1   HIT"), "an extra cycle at the end fires")
    nl_ctl = {"cycles_raw": [{"direction": 1, "open_time": "2010-01-01", "lifetime_hours": None, "profit": None, "levels": None}], "config_patch": {}, "seconds": 1.0}
    nl_arm = {"cycles_raw": [{"direction": 1, "open_time": "2010-01-01", "lifetime_hours": None, "profit": 0.0, "levels": None}], "config_patch": {}, "seconds": 1.0}
    Ln = judge_dec(nl_ctl, nl_arm, mc, ma)
    check(Ln[0].startswith("A1   MISS") and "the arm's longest cycle 0.00 days against the control's 0.00" in Ln[1] and Ln[5].startswith("amend MISS"), Ln)
    check(judge_dec(nl_ctl, {"cycles_raw": [], "config_patch": {}}, mc, ma)[1].find("the arm's longest cycle 0.00 days against the control's 0.00") >= 0 and judge_dec({"cycles_raw": [], "config_patch": {}}, nl_arm, mc, ma)[1].find("the control's 0.00 (") >= 0, "empty documents")
    for dp, hit in ((1e-9, True), (1.5e-9, True), (0.9e-9, False)):
        c1 = {"cycles_raw": [{"direction": 1, "open_time": "2010-01-01", "lifetime_hours": 24.0, "profit": 0.0}], "config_patch": {}}
        c2 = {"cycles_raw": [{"direction": 1, "open_time": "2010-01-01", "lifetime_hours": 24.0, "profit": dp}], "config_patch": {}}
        check(judge_dec(c1, c2, mc, ma)[0].startswith("A1   HIT" if hit else "A1   MISS"), (dp, judge_dec(c1, c2, mc, ma)[0]))
    # the first differing cycle is the earliest by open time, whatever the order of the list; 365 days exactly is enough
    two = dict(arm, cycles_raw=[cyc(1, "2011-05-01", 10, 9.0, close="2011-05-11"), cyc(1, "2010-07-01", 365, -2.0, close="2011-07-01"), cyc(1, "2010-06-01", 10, 1.0), cyc(-1, "2010-08-01", 5, 2.0)])
    two_ctl = dict(ctl, cycles_raw=[cyc(1, "2011-05-01", 10, 1.0, close="2011-05-12"), cyc(1, "2010-07-01", 788, -4.6, close="2012-09-07"), cyc(1, "2010-06-01", 10, 1.0), cyc(-1, "2010-08-01", 5, 2.0)])
    Lt = judge_dec(two_ctl, two, mc, ma)
    check(Lt[5].startswith("amend HIT") and "(by open time 2010-07-01) lived 365 days" in Lt[5], Lt[5])
    lt364 = dict(two, cycles_raw=[cyc(1, "2010-07-01", 364.9, -2.0, close="2011-07-01")] + two["cycles_raw"][2:])
    check(judge_dec(two_ctl, lt364, mc, ma)[5].startswith("amend MISS"), "364.9 days is not a year")
    # the ceiling mini
    d = {"cycles_raw": [{"levels": lv} for lv in [1] * 1990 + [6] * 8 + [7] * 2], "config_patch": {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6}, "seconds": 900.0}
    B = judge_ceil(d)
    check(len(B) == 5 and all(x.split()[1] == "HIT" for x in B) and "2000 cycles (hit: at least 2000)" in B[2] and "cycles that reach 6 knees: 10 of 2000 (0.5%)" in B[4], B)
    check(judge_ceil(dict(d, config_patch={"max_open_orders_base_buy": 6}))[0].startswith("B1   MISS") and judge_ceil(dict(d, config_patch={}))[0].startswith("B1   MISS"), "both ceilings")
    check(judge_ceil(dict(d, cycles_raw=[{"levels": 8}] * 2000))[1].startswith("B2   MISS") and judge_ceil(dict(d, cycles_raw=[{"levels": 7}] * 2000))[1].startswith("B2   HIT"), "levels bound")
    few = judge_ceil(dict(d, cycles_raw=[{"levels": 6}] * 499))
    check(few[2].startswith("B3   MISS") and "BELOW 500: the geometry is almost idle" in few[2] and judge_ceil(dict(d, cycles_raw=[{"levels": 6}] * 500))[2].startswith("B3   MISS") and "BELOW" not in judge_ceil(dict(d, cycles_raw=[{"levels": 6}] * 500))[2], few[2])
    check(judge_ceil(dict(d, seconds=901.0))[3].startswith("B4   MISS") and judge_ceil(dict(d, seconds=None))[3].startswith("B4   MISS"), "wall time")
    check(judge_ceil(dict(d, cycles_raw=[{"levels": 4}] * 2000))[4].startswith("amend MISS") and judge_ceil(dict(d, cycles_raw=[{"levels": 5}] * 2000))[4].startswith("amend HIT") and judge_ceil(dict(d, cycles_raw=[]))[4].startswith("amend MISS"), "the ceiling binds")
    check("(0.0%)" in judge_ceil(dict(d, cycles_raw=[]))[4], "no division by zero")
    check("the largest 'levels' is 0 (" in judge_ceil(dict(d, cycles_raw=[{"levels": None}] * 2000))[1] and "largest 'levels' 0 (hit" in judge_ceil(dict(d, cycles_raw=[{"levels": None}] * 2000))[4], "None levels")
    check("the largest 'levels' is 0 (" in judge_ceil(dict(d, cycles_raw=[]))[1], "no cycles")
    a = build_parser().parse_args(["--dec"])
    check(a.dec and a.leg == "EURCAD" and a.era == "early" and build_parser().parse_args(["--ceil", "k06_x"]).ceil == "k06_x", "parser")
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "help")
    check("usage:" in buf.getvalue(), "help text")
    print("t594_mini_judge self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dec", action="store_true", help="MINI A: dec365 against noop")
    ap.add_argument("--ceil", metavar="NAME", help="MINI B: the ceiling-corpus candidate document")
    ap.add_argument("--leg", default="EURCAD")
    ap.add_argument("--era", default="early")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.dec:
        import t514_lever_tournament as K
        import t594_age_report as AR
        ctl, arm = load(K.run_path(a.leg, a.era, "noop")), load(K.run_path(a.leg, a.era, "dec365"))
        print("\n".join(judge_dec(ctl, arm, AR.real_metric(ctl, a.era), AR.real_metric(arm, a.era))))
        return 0
    if a.ceil:
        import t509_rank_transfer as T
        print("\n".join(judge_ceil(load(T.run_path(a.leg, a.era, a.ceil)))))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
