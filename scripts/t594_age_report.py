"""T-594: THE AGE-CLOSE TOURNAMENT REPORT - the arms age365 / age730 (close the basket at market at that age, close_basket_at_age_hours, interleaved driver) against their control noopI (the same
no-op patch on the same driver) on the 2010-2022 history cells of the champions, judged PAIRED per cell.

The census (scripts/t594_hang_census.py) counts hangs in the champions' own histories; it cannot say what closing them would have cost, because a cut frees the side and rewrites the chain after it.
This report reads the engine runs of scripts/t514_lever_tournament.py (documents logs/t485_hist/t514/<LEG>_<arm>_<window>.json.gz) and gives, per arm:
  * how many cells have the run, in how many the arm FIRED (a cycle closed with close_reason 'basket_age') and that in the others it is the control cycle for cycle (the arm cannot act without a basket
    of that age: if it differs there, the arm or the driver is not what it claims);
  * per fired cell: income (closed cycles + the floating at the end) and floor (the piggy bank of T-411/T-508 on the hourly curves) of control and arm separately, the yearly ratio (income per year / floor),
    trades, the cuts (number and their profit) and the longest basket of the control;
  * the count of won / lost / tied cells by the yearly ratio (a tie band of 2% of the larger ratio, at least 0.005, as T-510/T-514), the income half and the floor half named separately, the median
    floor ratio and the median trades ratio; medians are reference only;
  * the payoff as insurance (T-366): the sum of the change of income over the fired cells, its largest single gain and loss.
Money is in the account units of the run documents (deposit 1e7, history recipe, no stop-out). A cut is a market close of the whole basket: the spread and slippage of closing 15 knees at once are NOT
modelled (ENGINE_PARITY), so every gain of an arm is an upper bound.

    python -X utf8 scripts/t594_age_report.py --self-test
    python -X utf8 scripts/t594_age_report.py --report [--write]                    # the age-close family (arms age365 / age730 against noopI)
    python -X utf8 scripts/t594_age_report.py --report --family dec [--write]       # the take-decay family (arms dec365 / dec730 against noop, per-side driver): the take of a basket older than that shrinks to
                                                                                    # breakeven (take_profit_decay_*, T-134): it books the swap accumulated and RAISES the bar on a side whose tier take is negative; 'fired' = the arm's cycles differ from the
                                                                                    # control's while the control had a basket of that age (a decayed take still closes as 'tp')
"""
# table:ok - the table below is PAIRED per cell, decomposed (income and floor named separately) and carries the trades; it is built from the hourly legs of the piggy machine through
# scripts/t514_lever_tournament.cell_metric, not from cards, so scripts/verdict_table.py does not apply (the same valve as t514_lever_tournament.py).
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
OUT = os.path.join(ROOT, "docs", "reports", "T594_age_tournament.txt")
CONTROL = "noopI"
ARMS = (("age365", 365), ("age730", 730))
REASON = "basket_age"
TIE = 0.02
GEOM_ARMS = {"tp70": "base take x0.7 on both sides", "st130": "base step x1.3 on both sides"}
FAMILIES = {"age1460": {"arms": (("age1460", 1460),), "control": CONTROL, "fire": "cuts", "out": os.path.join(ROOT, "docs", "reports", "T594_age1460.txt"), "title": "THE AGE-CLOSE TOURNAMENT AT FOUR YEARS", "verb": "close at", "kind": "age"},
            "age": {"arms": ARMS, "control": CONTROL, "fire": "cuts", "out": OUT, "title": "THE AGE-CLOSE TOURNAMENT", "verb": "close at", "kind": "age"},
            "dec": {"arms": (("dec365", 365), ("dec730", 730)), "control": "noop", "fire": "diff", "out": os.path.join(ROOT, "docs", "reports", "T594_decay_tournament.txt"),
                    "title": "THE TAKE-DECAY TOURNAMENT", "verb": "decay the take to breakeven after", "kind": "dec"},
            "geom": {"arms": (("tp70", 0), ("st130", 0)), "control": "noop", "fire": "diff", "out": os.path.join(ROOT, "docs", "reports", "T595_geometry_levers.txt"),
                     "title": "THE GEOMETRY LEVERS (T-595)", "verb": "scale the base take by 0.7 / the base step by 1.3, from", "kind": "geom"}}


def facts(doc_ctl: dict, doc_arm: dict, age_days: float) -> dict:
    """What the two documents say about the cut without any money model: the cuts of the arm (cycles closed by age) and their profit, the longest basket of each, whether the control had a basket at
    least as old as the age, and whether the two documents have the same cycles (count and profits)."""
    ca, cc = doc_arm["cycles_raw"], doc_ctl["cycles_raw"]
    cuts = [c for c in ca if c.get("close_reason") == REASON]
    n180 = lambda cy: sum(1 for c in cy if (c.get("lifetime_hours") or 0) / 24.0 >= 180)                                     # noqa: E731
    days = lambda cy: [(c.get("lifetime_hours") or 0) / 24.0 for c in cy]                                                    # noqa: E731
    stuck = lambda cy: sum(d - 180.0 for d in days(cy) if d >= 180.0)                                                        # noqa: E731
    n365 = lambda cy: sum(1 for d in days(cy) if d >= 365.0)                                                                 # noqa: E731
    return {"ctl_n180": n180(cc), "arm_n180": n180(ca), "ctl_stuck": stuck(cc), "arm_stuck": stuck(ca), "ctl_n365": n365(cc), "arm_n365": n365(ca), "cuts": len(cuts), "cut_profit": sum(c["profit"] for c in cuts), "ctl_max_days": max([(c.get("lifetime_hours") or 0) for c in cc] or [0]) / 24.0,
            "arm_max_days": max([(c.get("lifetime_hours") or 0) for c in ca] or [0]) / 24.0, "could_fire": any((c.get("lifetime_hours") or 0) / 24.0 >= age_days for c in cc),
            "same_cycles": len(ca) == len(cc) and all(abs((x.get("profit") or 0) - (y.get("profit") or 0)) < 1e-9 for x, y in zip(ca, cc))}


def changed_cycles(doc_ctl: dict, doc_arm: dict, ep=None) -> dict:
    """The cycles the arm changed against the control, matched by (direction, open_time): how many differ in profit or in close time, how many closed EARLIER with a LOWER profit, how many LATER with a
    HIGHER one, the medians of the shift of the close (hours) and of the change of profit. Reader round 5: 'income lower in 13 of 13' of the decay arm is built in when 16 of 18 changed cycles closed earlier
    at a lower bar, so the report prints this instead of the cut columns, which are zero for a family that never cuts."""
    byk = {(c.get("direction"), c.get("open_time")): c for c in doc_ctl["cycles_raw"]}
    shifts, dprofit, earlier_lower, later_higher, n = [], [], 0, 0, 0
    for c in doc_arm["cycles_raw"]:
        m = byk.get((c.get("direction"), c.get("open_time")))
        if m is None:
            continue
        dp = (c.get("profit") or 0) - (m.get("profit") or 0)
        sh = None
        if ep is not None and c.get("close_time") and m.get("close_time"):
            sh = (ep(c["close_time"]) - ep(m["close_time"])) / 3600.0                                  # `ep` turns a close time into an epoch (seconds)
        if abs(dp) < 1e-9 and (sh is None or abs(sh) < 1e-9):
            continue
        n += 1
        dprofit.append(dp)
        if sh is not None:
            shifts.append(sh)
            earlier_lower += 1 if sh < 0 and dp < 0 else 0
            later_higher += 1 if sh > 0 and dp > 0 else 0
    return {"n": n, "earlier_lower": earlier_lower, "later_higher": later_higher, "median_shift_h": (st.median(shifts) if shifts else None), "median_dprofit": (st.median(dprofit) if dprofit else None)}


def long_churn(doc_ctl: dict, doc_arm: dict, ep, tol_h: float = 24.0, days: float = 180.0) -> dict:
    """The long baskets (`days` days or more) that the two documents do not share, matched by side and open time within `tol_h` hours (reader round 6: the count of long baskets is blind to churn, 14 of the
    control's 42 left and 11 new ones came in at tp70): `out` = the control's long baskets with no long twin in the arm, `in` = the arm's long baskets with no long twin in the control."""
    def longs(doc):
        return [(c.get("direction"), ep(c["open_time"])) for c in doc["cycles_raw"] if c.get("open_time") and (c.get("lifetime_hours") or 0) / 24.0 >= days]

    def has_twin(x, pool):
        return any(d == x[0] and abs(t - x[1]) <= tol_h * 3600.0 for d, t in pool)
    a, b = longs(doc_ctl), longs(doc_arm)
    return {"out": sum(1 for x in a if not has_twin(x, b)), "in": sum(1 for x in b if not has_twin(x, a))}


def tie_verdict(r0, r1, tie: float = TIE):
    """win / loss / tie of a yearly ratio against the control's; None when one is missing. The band is relative to the larger of the two ratios, at least 0.005 (T-521)."""
    if r0 is None or r1 is None or r0 != r0 or r1 != r1:
        return None
    tol = max(tie * max(abs(r0), abs(r1)), 0.005)
    return "win" if r1 - r0 > tol else "loss" if r0 - r1 > tol else "tie"


def decompose(ctl: dict, arm: dict, b: float, marks: dict, delta: float, ep) -> dict:
    """The change of income of one cell split in two (reader round 4): the CUT ITSELF = for every cycle the arm closed by age, its profit minus what the control got from the SAME basket (matched by direction and open
    time): the control's profit when it closed before the window end `b`, else the floating mark of its side at the window end (`marks` {direction: mark}); and the REST = the change minus that = everything after
    the cut (the freed side re-earning, the later baskets, the end marks). `ep` turns a close time into an epoch. Cuts without a control counterpart, and cuts that close after `b` (no booked profit), are counted apart."""
    byk = {(c.get("direction"), c.get("open_time")): c for c in ctl["cycles_raw"]}
    cut_effect, matched, unmatched, late, open_end = 0.0, 0, 0, 0, 0
    for c in arm["cycles_raw"]:
        if c.get("close_reason") != REASON:
            continue
        if c.get("close_time") and ep(c["close_time"]) >= b:
            late += 1
            continue
        m = byk.get((c.get("direction"), c.get("open_time")))
        if m is None:
            unmatched += 1
            continue
        closed_in = bool(m.get("closed")) and bool(m.get("close_time")) and ep(m["close_time"]) < b
        outcome = (m.get("profit") or 0) if closed_in else marks[m.get("direction")]
        open_end += 0 if closed_in else 1
        cut_effect += (c.get("profit") or 0) - outcome
        matched += 1
    return {"cut_effect": cut_effect, "rest": delta - cut_effect, "matched": matched, "unmatched": unmatched, "late": late, "open_at_end": open_end}


SWAP_FLOOR = 1500.0                                     # reader round 6, C2: where the swap inside a cut is below about 1.5k the hour's drift (1-3k) decides the sign of the rate: read as noise, counted as 0


def swap_bound(ctl: dict, arm: dict, b: float, ep, float_before, floor: float = 0.0) -> dict:
    """The swap bound of reader round 5 (DEBT T-594): the control's basket that is still open at the window end `b` is valued at its floating, which carries no swap, while the cut books the swap it earned in its
    profit. For every cut matched to such a basket: SWAP INSIDE THE CUT = the cut profit minus the floating of its side in the last hour before the cut (`float_before(direction, epoch)`; an error of the hour's drift,
    1-3k), its RATE = that per day of the cut's age, and the swap the control's basket accrues but the report never counts = the rate times its life to `b` (days). A linear rate read from one cut each: an order of
    magnitude, not a measurement. Cuts without a counterpart, cuts at or after `b` and counterparts that closed inside the window are skipped (their profit already carries its own swap). A cut whose
    swap is below `floor` in absolute value is read as NOISE (the hour's drift swamps it) and counts 0 in both sums; the number of such cuts is returned. The control's part is also split into the swap that
    GAINS (positive rates: carry) and the swap that COSTS (negative rates), because the sign differs by pair (reader round 6, C2) and a net sum mixes them."""
    byk = {(c.get("direction"), c.get("open_time")): c for c in ctl["cycles_raw"]}
    cut_swap, ctl_swap, pos, neg, noise = 0.0, 0.0, 0.0, 0.0, 0
    for c in arm["cycles_raw"]:
        if c.get("close_reason") != REASON or not c.get("close_time"):
            continue
        tc = ep(c["close_time"])
        m = byk.get((c.get("direction"), c.get("open_time")))
        if tc >= b or m is None or (bool(m.get("closed")) and bool(m.get("close_time")) and ep(m["close_time"]) < b):
            continue
        age_days = (c.get("lifetime_hours") or 0) / 24.0
        if age_days <= 0 or not c.get("open_time"):
            continue
        sw = (c.get("profit") or 0) - float_before(c.get("direction"), tc)
        if abs(sw) < floor:
            noise += 1
            continue
        cut_swap += sw
        part = sw / age_days * max(b - ep(c["open_time"]), 0.0) / 86400.0
        ctl_swap += part
        if part > 0:
            pos += part
        else:
            neg += part
    return {"cut_swap": cut_swap, "ctl_swap": ctl_swap, "ctl_swap_pos": pos, "ctl_swap_neg": neg, "swap_noise": noise}


def judge_cell(leg: str, era: str, arm: str, age_days: float, load, metric, control: str = CONTROL, fire: str = "cuts", marks=None, ep=None, float_before_of=None, swap_floor: float = SWAP_FLOOR) -> dict:
    """One paired row, or None when the control or the arm has no document. `load(leg, era, arm)` returns a document or None, `metric(doc, era)` the cell metric (income, floor, yearly, trades).
    `fire` says how an arm is known to have acted: 'cuts' = a cycle closed by age; 'diff' = the control had a basket of that age and the arm's cycles differ from the control's."""
    ctl, a = load(leg, era, control), load(leg, era, arm)
    if ctl is None or a is None:
        return None
    f = facts(ctl, a, age_days)
    mc, ma = metric(ctl, era), metric(a, era)
    fired = f["cuts"] > 0 if fire == "cuts" else (f["could_fire"] and not f["same_cycles"])
    dec = None
    if marks is not None and ep is not None and fired:
        b, mk = marks(ctl, era)
        dec = decompose(ctl, a, b, mk, ma["income"] - mc["income"], ep)
        if float_before_of is not None:
            dec.update(swap_bound(ctl, a, b, ep, float_before_of(a), swap_floor))
    return {"leg": leg, "era": era, "arm": arm, "ctl": mc, "arm_m": ma, **f, "fired": fired, "verdict": tie_verdict(mc["yearly"], ma["yearly"]), "decomp": dec, "changed": changed_cycles(ctl, a, ep), "churn": (long_churn(ctl, a, ep) if ep is not None else None)}


def decomp_summary(rows: list) -> dict:
    """The sums of the decomposition over the fired cells that have one: the cut itself, the rest, the cells where the rest is positive, the control baskets of the cuts open at the window end, the cuts
    without a counterpart or closing after the window end."""
    D = [r["decomp"] for r in rows if r.get("fired") and r.get("decomp")]
    return {"cells": len(D), "cut": sum(d["cut_effect"] for d in D), "rest": sum(d["rest"] for d in D), "rest_positive": sum(1 for d in D if d["rest"] > 0), "open_at_end": sum(d["open_at_end"] for d in D),
            "matched": sum(d["matched"] for d in D), "unmatched": sum(d["unmatched"] for d in D), "late": sum(d["late"] for d in D),
            "swap_cells": sum(1 for d in D if "ctl_swap" in d), "cut_swap": sum(d.get("cut_swap", 0.0) for d in D), "ctl_swap": sum(d.get("ctl_swap", 0.0) for d in D),
            "ctl_swap_pos": sum(d.get("ctl_swap_pos", 0.0) for d in D), "ctl_swap_neg": sum(d.get("ctl_swap_neg", 0.0) for d in D), "swap_noise": sum(d.get("swap_noise", 0) for d in D)}


def summary(rows: list) -> dict:
    """The counts of one arm over its rows: cells, fired, the fired cells' won / lost / tied by the yearly ratio, the income half (lower), the floor half (deeper), the medians of the floor ratio and of the
    trades ratio, the payoff (sum of the change of income, the largest gain and loss) and the cells where the arm differs from the control without having fired."""
    fired = [r for r in rows if r["fired"]]
    d_inc = [r["arm_m"]["income"] - r["ctl"]["income"] for r in fired]
    return {"cells": len(rows), "fired": len(fired), "won": sum(1 for r in fired if r["verdict"] == "win"), "lost": sum(1 for r in fired if r["verdict"] == "loss"),
            "tied": sum(1 for r in fired if r["verdict"] == "tie"),
            "income_lower": sum(1 for r in fired if r["arm_m"]["income"] < r["ctl"]["income"]), "floor_deeper": sum(1 for r in fired if r["arm_m"]["floor"] > r["ctl"]["floor"]),
            "floor_ratio_median": (st.median([r["arm_m"]["floor"] / r["ctl"]["floor"] for r in fired if r["ctl"]["floor"]]) if any(r["ctl"]["floor"] for r in fired) else None),
            "trades_ratio_median": (st.median([r["arm_m"]["trades"] / r["ctl"]["trades"] for r in fired if r["ctl"]["trades"]]) if any(r["ctl"]["trades"] for r in fired) else None),
            "d_income_sum": sum(d_inc), "d_income_max": (max(d_inc) if d_inc else None), "d_income_min": (min(d_inc) if d_inc else None),
            "unfired_but_different": [(r["leg"], r["era"]) for r in rows if not r["fired"] and not r["same_cycles"]],
            "could_not_fire_but_fired": [(r["leg"], r["era"]) for r in rows if r["fired"] and not r["could_fire"]]}


def fmt(v, spec="%.0f"):
    return "-" if v is None else spec % v


def tier_takes(legs, cfg_of=None) -> dict:
    """{leg: (buy, sell)}: the NOMINAL tier take in pips with 15 orders of the champion's card config (scripts/t594_tiers.py); a NEGATIVE one is RAISED to breakeven by the decay."""
    import t594_tiers as T
    if cfg_of is None:
        import t514_lever_tournament as K
        cfg_of = K.champion_card_config
    return {leg: tuple(T.effective_take_pips(cfg_of(leg), side, 15) for side in ("buy", "sell")) for leg in sorted(legs)}


def render(by_arm: dict, now: str = None, family: str = "age", takes: dict = None) -> str:
    import provenance
    fam = FAMILIES[family]
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = ["%s: %s (scripts/t594_age_report.py%s, %s)" % ("T-595" if family == "geom" else "T-594", fam["title"], "" if family == "age" else " --family " + family, now),
         provenance.stamp(profile=("чемпионы на историях 2010-2022 (интерливный драйвер, история без стоп-аута, депозит 1e7 единиц), рука закрытия корзины по возрасту против руки noopI на том же драйвере" if fam["kind"] == "age" else "чемпионы на историях 2010-2022 (драйвер по сторонам, история без стоп-аута, депозит 1e7 единиц), рука сжатия тейка до безубытка по возрасту корзины против руки noop на том же драйвере" if fam["kind"] == "dec" else "чемпионы на историях 2010-2022 (драйвер по сторонам, история без стоп-аута, депозит 1e7 единиц), руки базового тейка x0.7 и базового шага x1.3 против руки noop на том же драйвере"),
                          units={"деньги": "единицы счёта документов прогонов; пол копилкой (T-411/T-508) по часовым кривым; выводы по парным счётам, суммы только как размер эффекта"}, window="2010-05-20..2022-05-01",
                          source="документы logs/t485_hist/t514 (в gitignore): числа выписаны сюда"),
         ("READ WITH CARE: the cut is a market close of the whole basket; the spread and the slippage of closing up to 15 knees at once are NOT modelled, so every gain of an arm is an upper bound." if fam["kind"] == "age" else
          "READ WITH CARE: a decayed take still closes the basket through the take (close_reason 'tp') at breakeven plus the commission; the swap of the longer wait and the income of the freed side are in the engine run, the spread of the close is not modelled." if fam["kind"] == "dec" else
          "READ WITH CARE: the arm changes the BASE take (x0.7) or the BASE step (x1.3) of both sides of the champion; the engine still scales them every hour by the volatility ratio and the tier add-ons are untouched; the money is the whole run (income per year over the piggy floor), the hang is read in the column of baskets of 180 days or more."),
         "A paired verdict is by the yearly ratio (income per year / floor) with a tie band of 2% of the larger ratio (at least 0.005); the income half and the floor half are named separately.", ""]
    for arm, age in fam["arms"]:
        rows = by_arm.get(arm, [])
        s = summary(rows)
        what = GEOM_ARMS.get(arm, "%s %d days" % (fam["verb"], age)) if fam["kind"] == "geom" else "%s %d days" % (fam["verb"], age)
        L.append("ARM %s (%s) against %s: %d cells with both runs, the arm fired in %d" % (arm, what, fam["control"], s["cells"], s["fired"]))
        L.append("  not fired and still different from the control (must be none): %s; fired with no basket of that age in the control (must be none): %s" % (s["unfired_but_different"] or "none", s["could_not_fire_but_fired"] or "none"))
        dec_fam = fam["kind"] == "dec"
        nocut = fam["kind"] in ("dec", "geom")                                                                        # these families never cut: no cut columns, no payoff, no decomposition, no swap bound
        if dec_fam:
            L.append("  leg     era   | control: income  floor yearly trades | arm: income  floor yearly trades | longest basket of the control (days) | baskets >= 180 d: control / arm | changed cycles: n, earlier and lower, later and higher, median shift of the close (h), median change of profit | verdict")
        elif nocut:
            L.append("  leg     era   | control: income  floor yearly trades | arm: income  floor yearly trades | longest basket of the control (days) | baskets >= 180 d: control / arm | days beyond day 180: control / arm | baskets >= 365 d: control / arm | verdict")
        else:
            L.append("  leg     era   | control: income  floor yearly trades | arm: income  floor yearly trades | cuts cut-profit | longest basket of the control (days) | baskets >= 180 d: control / arm | change of income: the cut itself, the rest | cut baskets open at window end | verdict")
        for r in rows:
            if not r["fired"]:
                continue
            dc = r.get("decomp")
            if dec_fam:
                ch = r.get("changed") or {"n": 0, "earlier_lower": 0, "later_higher": 0, "median_shift_h": None, "median_dprofit": None}
                L.append("  %-7s %-5s | %14.0f %6.0f %6.3f %6d | %12.0f %6.0f %6.3f %6d | %22.0f | %-9s | %3d %3d %3d %8s %9s | %s" % (
                    r["leg"], r["era"], r["ctl"]["income"], r["ctl"]["floor"], r["ctl"]["yearly"] if r["ctl"]["yearly"] is not None else float("nan"), r["ctl"]["trades"], r["arm_m"]["income"], r["arm_m"]["floor"],
                    r["arm_m"]["yearly"] if r["arm_m"]["yearly"] is not None else float("nan"), r["arm_m"]["trades"], r["ctl_max_days"], "%d / %d" % (r["ctl_n180"], r["arm_n180"]),
                    ch["n"], ch["earlier_lower"], ch["later_higher"], fmt(ch["median_shift_h"], "%.1f"), fmt(ch["median_dprofit"], "%.1f"), r["verdict"]))
                continue
            if nocut:
                L.append("  %-7s %-5s | %14.0f %6.0f %6.3f %6d | %12.0f %6.0f %6.3f %6d | %22.0f | %-9s | %7.0f / %-7.0f | %3d / %-3d | %s" % (
                    r["leg"], r["era"], r["ctl"]["income"], r["ctl"]["floor"], r["ctl"]["yearly"] if r["ctl"]["yearly"] is not None else float("nan"), r["ctl"]["trades"], r["arm_m"]["income"], r["arm_m"]["floor"],
                    r["arm_m"]["yearly"] if r["arm_m"]["yearly"] is not None else float("nan"), r["arm_m"]["trades"], r["ctl_max_days"], "%d / %d" % (r["ctl_n180"], r["arm_n180"]),
                    r.get("ctl_stuck", 0.0), r.get("arm_stuck", 0.0), r.get("ctl_n365", 0), r.get("arm_n365", 0), r["verdict"]))
                continue
            L.append("  %-7s %-5s | %14.0f %6.0f %6.3f %6d | %12.0f %6.0f %6.3f %6d | %4d %10.0f | %22.0f | %-9s | %s | %-8s | %s" % (
                r["leg"], r["era"], r["ctl"]["income"], r["ctl"]["floor"], r["ctl"]["yearly"] if r["ctl"]["yearly"] is not None else float("nan"), r["ctl"]["trades"], r["arm_m"]["income"], r["arm_m"]["floor"],
                r["arm_m"]["yearly"] if r["arm_m"]["yearly"] is not None else float("nan"), r["arm_m"]["trades"], r["cuts"], r["cut_profit"], r["ctl_max_days"],
                "%d / %d" % (r["ctl_n180"], r["arm_n180"]),
                ("%+10.0f %+10.0f" % (dc["cut_effect"], dc["rest"])) if dc else "%21s" % "-", ("%d of %d" % (dc["open_at_end"], dc["matched"])) if dc else "-", r["verdict"]))
        L.append("  PAIRED: won %d, lost %d, tied %d of %d fired cells by the yearly ratio; income lower in %d, floor deeper in %d; median floor ratio %s, median trades ratio %s" % (
            s["won"], s["lost"], s["tied"], s["fired"], s["income_lower"], s["floor_deeper"], fmt(s["floor_ratio_median"], "x%.2f"), fmt(s["trades_ratio_median"], "x%.2f")))
        if nocut:
            L.append("  SUM of the change of income over the fired cells %s (best cell %s, worst cell %s); this family never cuts, so there is no cut, payoff, decomposition or swap-bound line" % (fmt(s["d_income_sum"]), fmt(s["d_income_max"]), fmt(s["d_income_min"])))
            if fam["kind"] == "geom":
                fr = [r for r in rows if r["fired"]]
                sc_, sa_ = sum(r.get("ctl_stuck", 0.0) for r in fr), sum(r.get("arm_stuck", 0.0) for r in fr)
                ch_ = [r["churn"] for r in fr if r.get("churn")]
                new_ = ["%s %s" % (r["leg"], r["era"]) for r in fr if r.get("ctl_n180", 0) == 0 and r.get("arm_n180", 0) > 0]
                L.append("  HANG YARDSTICKS (additive over the stream, so churn nets out; reader round 6): days beyond day 180 %s -> %s (%s), baskets of a year or more %d -> %d; of the baskets of 180 days or more %d of the control's have no twin in the arm and %d new ones appear (twin = same side, open time within 24 h); cells with none in the control and one in the arm: %s" % (
                    fmt(sc_), fmt(sa_), ("%+.0f%%" % (100.0 * (sa_ - sc_) / sc_)) if sc_ else "-", sum(r.get("ctl_n365", 0) for r in fr), sum(r.get("arm_n365", 0) for r in fr),
                    sum(c["out"] for c in ch_), sum(c["in"] for c in ch_), ", ".join(new_) or "none"))
            if dec_fam:
                chs = [r["changed"] for r in rows if r["fired"] and r.get("changed")]
                L.append("  CHANGED CYCLES over the fired cells: %d, closed earlier with a lower profit %d, later with a higher profit %d (a lowered exit bar can only shorten and cheapen a basket that was reached anyway; the raised bar of a negative tier take goes the other way)" % (
                    sum(c["n"] for c in chs), sum(c["earlier_lower"] for c in chs), sum(c["later_higher"] for c in chs)))
        else:
            L.append("  PAYOFF as insurance: sum of the change of income over the fired cells %s (best cell %s, worst cell %s: a worst cell above zero is still a gain)" % (fmt(s["d_income_sum"]), fmt(s["d_income_max"]), fmt(s["d_income_min"])))
        ds = decomp_summary(rows)
        if ds["cells"] and not nocut:
            L.append("  DECOMPOSITION of the change of income over %d fired cells: the cut itself %s, the rest (the freed side and everything after the cut) %s, the rest positive in %d cells; the control's cut baskets open at the window end: %d of %d matched; cuts without a control counterpart %d, closing after the window end %d" % (
                ds["cells"], fmt(ds["cut"]), fmt(ds["rest"]), ds["rest_positive"], ds["open_at_end"], ds["matched"], ds["unmatched"], ds["late"]))
            if ds["swap_cells"]:
                L.append("  SWAP BOUND (reader round 5; a linear rate read from each cut, an order of magnitude; the sign differs by pair): swap inside the cut profits %s, swap the control's open baskets accrue and nobody counts %s (%s gaining, %s costing; %d cuts with a swap below the noise floor read as 0); swap-consistent: the cut itself about %s (of %s), the whole change about %s (of %s)" % (
                    fmt(ds["cut_swap"]), fmt(ds["ctl_swap"]), fmt(ds["ctl_swap_pos"]), fmt(abs(ds["ctl_swap_neg"])), ds["swap_noise"], fmt(ds["cut"] - ds["ctl_swap"]), fmt(ds["cut"]), fmt(s["d_income_sum"] - ds["ctl_swap"]), fmt(s["d_income_sum"])))
            L.append("  CAVEAT (swap, DEBT T-594): a control basket open at the window end is valued at its floating WITHOUT the swap it accrues, the cut books its swap in the cut profit%s" % (
                "; the bound is the SWAP BOUND line above" if ds["swap_cells"] else "; the size per pair is not computed here"))
        if takes and family == "dec" and rows:
            fl = sorted({r["leg"] for r in rows if r["fired"]})
            if fl:
                L.append("  NOMINAL tier take at 15 orders (buy / sell, pips) of the fired legs, a NEGATIVE one is RAISED to breakeven by the decay: " + "; ".join("%s %d / %d" % (g, takes[g][0], takes[g][1]) for g in fl if g in takes))
        L.append("")
    return "\n".join(L).rstrip("\n") + "\n"


def collect(cells: list, load, metric, family: str = "age", marks=None, ep=None, float_before_of=None) -> dict:
    fam = FAMILIES[family]
    return {arm: [r for r in (judge_cell(leg, era, arm, age, load, metric, fam["control"], fam["fire"], marks, ep, float_before_of) for leg, era in cells) if r is not None] for arm, age in fam["arms"]}


def real_load(leg: str, era: str, arm: str):
    import t514_lever_tournament as K
    p = K.run_path(leg, era, arm)
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def real_marks(doc: dict, era: str) -> tuple:
    """(window end epoch, {direction: floating of that side at the last hour before the window end}) of a run document: the mark an open basket carries in the income of the cell (closed hours carry the last live value)."""
    import t508_floor_levers as T
    import closed_hours as CH
    b = T._ep(T.COMMON_ERA[era][1])
    sd = doc["sides"]
    out = {}
    for d, k in ((1, "long"), (-1, "short")):
        ep = sd[k]["hour_epoch"]
        cf = CH.carried(sd[k]["floating_close"])
        idx = [i for i, e in enumerate(ep) if e < b]
        out[d] = cf[idx[-1]] if idx and idx[-1] < len(cf) else 0.0
    return b, out


def real_float_before_of(doc: dict):
    """`float_before(direction, epoch)` of a run document: the floating of that side at the close of the last hour that ENDS at or before `epoch` (the hour that contains the cut already shows the side after
    the cut; closed hours carry the last live value), 0.0 before the first hour and past the end of the floating column."""
    import bisect
    import closed_hours as CH
    cols = {}
    for d, k in ((1, "long"), (-1, "short")):
        sd = doc["sides"][k]
        cols[d] = (list(sd["hour_epoch"]), CH.carried(sd["floating_close"]))

    def float_before(direction, t):
        ep_, cf = cols[direction]
        i = bisect.bisect_right(ep_, t - 3600.0) - 1
        return cf[i] if 0 <= i < len(cf) else 0.0
    return float_before


def real_ep(x: str) -> float:
    import t594_hang_census as C
    return C._ep(x)


def real_metric(doc: dict, era: str) -> dict:
    import t508_floor_levers as T
    import t514_lever_tournament as K
    d0, d1 = T.COMMON_ERA[era]
    return K.cell_metric(doc, T._ep(d0), T._ep(d1))


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    def doc(cycles):
        return {"cycles_raw": cycles}
    cyc = lambda life_h, profit, reason="tp": {"lifetime_hours": life_h, "profit": profit, "close_reason": reason}    # noqa: E731
    ctl = doc([cyc(10, 1.0), cyc(24 * 800, -5.0)])
    arm = doc([cyc(10, 1.0), cyc(24 * 366, -15.0, REASON), cyc(24 * 5, 2.0)])
    f = facts(ctl, arm, 365)
    check(f["cuts"] == 1 and f["cut_profit"] == -15.0 and f["ctl_max_days"] == 800.0 and abs(f["arm_max_days"] - 366.0) < 1e-9 and f["could_fire"] and not f["same_cycles"], f)
    f2 = facts(ctl, doc([cyc(10, 1.0), cyc(24 * 800, -5.0)]), 365)
    check(f2["cuts"] == 0 and f2["same_cycles"] and f2["could_fire"], f2)
    f3 = facts(ctl, doc([cyc(10, 1.0), cyc(24 * 800, -5.0)]), 801)
    check(not f3["could_fire"], "the control has no basket of 801 days")
    check(facts(ctl, doc([cyc(10, 1.0), cyc(24 * 800, -5.0 + 1e-12)]), 365)["same_cycles"], "profits inside 1e-9 are the same")
    nl = {"lifetime_hours": None, "profit": None}
    fn = facts(doc([nl]), doc([nl]), 0.01)
    check(fn["ctl_max_days"] == 0.0 and fn["arm_max_days"] == 0.0 and not fn["could_fire"] and fn["same_cycles"] and fn["cuts"] == 0, fn)                       # a missing lifetime is 0 hours, a missing profit is 0
    fy = facts(doc([{"lifetime_hours": 24 * 179.9, "profit": 0.0}, {"lifetime_hours": 24 * 180.0, "profit": 0.0}, {"lifetime_hours": 24 * 365.0, "profit": 0.0}, {"lifetime_hours": 24 * 400.0, "profit": 0.0}, {"lifetime_hours": 24 * 200.0, "profit": 0.0}]),
               doc([{"lifetime_hours": 24 * 364.9, "profit": 0.0}, {"lifetime_hours": 24 * 730.0, "profit": 0.0}]), 365)
    check((fy["ctl_stuck"], fy["ctl_n365"], fy["ctl_n180"]) == (0 + 185.0 + 220.0 + 20.0, 2, 4) and abs(fy["arm_stuck"] - (184.9 + 550.0)) < 1e-9 and (fy["arm_n365"], fy["arm_n180"]) == (1, 2), fy)         # days beyond day 180 of the baskets of 180 days or more; baskets of a year or more (365 counts)
    fe = facts(doc([]), doc([]), 1)
    check(fe["ctl_max_days"] == 0.0 and fe["arm_max_days"] == 0.0 and not fe["could_fire"] and fe["same_cycles"], fe)                                 # no cycles: the longest basket is 0 days, not a stray 1 hour
    check(facts(doc([{"lifetime_hours": 24 * 365.0, "profit": 0.0}]), doc([{"lifetime_hours": 5.0, "profit": 1e-9}]), 365)["could_fire"], "a control basket of exactly the age could fire")
    check(not facts(doc([{"lifetime_hours": 24 * 364.9, "profit": 0.0}]), doc([{"lifetime_hours": 5.0, "profit": 0.0}]), 365)["could_fire"], "a control basket younger than the age could not")
    check(not facts(doc([{"lifetime_hours": 5.0, "profit": 0.0}]), doc([{"lifetime_hours": 5.0, "profit": 1e-9}]), 365)["same_cycles"], "a profit differing by exactly 1e-9 is a different cycle")
    check(not facts(doc([{"lifetime_hours": 5.0, "profit": 0.0}]), doc([{"lifetime_hours": 5.0, "profit": 1.5e-9}]), 365)["same_cycles"] and facts(doc([{"lifetime_hours": 5.0, "profit": 0.0}]), doc([{"lifetime_hours": 5.0, "profit": 0.9e-9}]), 365)["same_cycles"], "the band is 1e-9")
    check(facts(doc([{"lifetime_hours": 5.0, "profit": None}]), doc([{"lifetime_hours": 5.0, "profit": 0.0}]), 365)["same_cycles"] and facts(doc([{"lifetime_hours": 5.0, "profit": 0.0}]), doc([{"lifetime_hours": 5.0, "profit": None}]), 365)["same_cycles"], "None is 0 on both sides")
    check(not facts(ctl, doc([cyc(10, 1.0), cyc(24 * 800, -5.1)]), 365)["same_cycles"], "a different profit is a different cycle")
    check(tie_verdict(0.5, 0.6) == "win" and tie_verdict(0.5, 0.4) == "loss" and tie_verdict(0.5, 0.505) == "tie" and tie_verdict(0.0, 0.004) == "tie" and tie_verdict(0.0, 0.006) == "win"
          and tie_verdict(None, 0.5) is None and tie_verdict(0.5, float("nan")) is None, "tie band")
    check(tie_verdict(0.5, None) is None and tie_verdict(float("nan"), 0.5) is None and tie_verdict(0.0, 0.005) == "tie" and tie_verdict(0.005, 0.0) == "tie" and tie_verdict(0.0, 0.0051) == "win" and tie_verdict(0.0051, 0.0) == "loss",
          "missing values and the band edges (0.005 is the floor of the band)")
    check(tie_verdict(1.0, 1.02) == "tie" and tie_verdict(1.0, 1.0205) == "win" and tie_verdict(1.02, 1.0) == "tie", "the band is 2% of the larger ratio")
    docs = {("A", "mid", CONTROL): ctl, ("A", "mid", "age365"): arm, ("B", "early", CONTROL): doc([cyc(10, 1.0)]), ("B", "early", "age365"): doc([cyc(10, 1.0)]),
            ("C", "mid", CONTROL): ctl, ("C", "mid", "age365"): doc([cyc(10, 9.0), cyc(24 * 800, -5.0)])}
    mets = {("A", "mid", CONTROL): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, ("A", "mid", "age365"): {"income": 80.0, "floor": 40.0, "yearly": 0.6, "trades": 14},
            ("B", "early", CONTROL): {"income": 10.0, "floor": 5.0, "yearly": 0.4, "trades": 2}, ("B", "early", "age365"): {"income": 10.0, "floor": 5.0, "yearly": 0.4, "trades": 2},
            ("C", "mid", CONTROL): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, ("C", "mid", "age365"): {"income": 90.0, "floor": 60.0, "yearly": 0.3, "trades": 10}}
    load = lambda leg, era, a: docs.get((leg, era, a))                                                          # noqa: E731
    metric = lambda d, era: next(v for k, v in mets.items() if docs[k] is d)                                    # noqa: E731
    r = judge_cell("A", "mid", "age365", 365, load, metric)
    check(r["fired"] and r["verdict"] == "win" and r["cuts"] == 1 and r["ctl"]["income"] == 100.0 and r["arm_m"]["trades"] == 14, r)
    check(judge_cell("A", "mid", "age730", 730, load, metric) is None and judge_cell("Z", "mid", "age365", 365, load, metric) is None, "a missing document is no row")
    by = collect([("A", "mid"), ("B", "early"), ("C", "mid"), ("Z", "mid")], load, metric)
    check([x["leg"] for x in by["age365"]] == ["A", "B", "C"] and by["age730"] == [], by)
    s = summary(by["age365"])
    check(s["cells"] == 3 and s["fired"] == 1 and (s["won"], s["lost"], s["tied"]) == (1, 0, 0) and s["income_lower"] == 1 and s["floor_deeper"] == 0 and abs(s["floor_ratio_median"] - 0.8) < 1e-12
          and abs(s["trades_ratio_median"] - 1.4) < 1e-12 and s["d_income_sum"] == -20.0 and s["d_income_max"] == -20.0 and s["d_income_min"] == -20.0, s)
    check(s["unfired_but_different"] == [("C", "mid")] and s["could_not_fire_but_fired"] == [], s)                  # C: not fired, but its cycles differ from the control's: flagged
    txt = render(by, now="2026-10-13 00:00")
    lines = txt.splitlines()
    check(lines[0].endswith("2026-10-13 00:00)") and "ПРОИСХОЖДЕНИЕ:" in lines[1], lines[:2])
    check(any(x.startswith("ARM age365 (close at 365 days) against noopI: 3 cells with both runs, the arm fired in 1") for x in lines) and any(x.startswith("ARM age730 (close at 730 days)") for x in lines), "headers")
    check(any(x.startswith("  A       mid") and x.rstrip().endswith("win") for x in lines) and not any(x.startswith("  B       early") for x in lines), "only fired cells get a row")
    check(any(x.startswith("READ WITH CARE: the cut is a market close") for x in lines) and not any("decayed take" in x for x in lines), "the age caution")
    check(any(x.startswith("READ WITH CARE: a decayed take") for x in render(by, now="x", family="dec").splitlines()), "the decay caution")
    check(any("PAIRED: won 1, lost 0, tied 0 of 1 fired cells" in x and "median floor ratio x0.80, median trades ratio x1.40" in x for x in lines), "paired line")
    check(any("not fired and still different from the control (must be none): [('C', 'mid')]" in x for x in lines), "the flag line")
    check(any("PAYOFF as insurance: sum of the change of income over the fired cells -20 (best cell -20, worst cell -20: a worst cell above zero is still a gain)" in x for x in lines), "payoff line")
    def srow(verdict, ci, ai, cf, af, leg="X"):
        return {"fired": True, "verdict": verdict, "ctl": {"income": ci, "floor": cf, "yearly": 0.4, "trades": 2}, "arm_m": {"income": ai, "floor": af, "yearly": 0.4, "trades": 2}, "leg": leg, "era": "mid", "same_cycles": False, "could_fire": True}
    s4 = summary([srow("win", 10.0, 8.0, 5.0, 6.0), srow("tie", 10.0, 10.0, 5.0, 5.0), srow("loss", 10.0, 12.0, 5.0, 4.0), srow("win", 10.0, 11.0, 5.0, 5.0)])
    check((s4["won"], s4["lost"], s4["tied"], s4["income_lower"], s4["floor_deeper"], s4["fired"]) == (2, 1, 1, 1, 1, 4), s4)                                    # equal income is not lower, equal floor is not deeper
    empty = summary([])
    check(empty["cells"] == 0 and empty["fired"] == 0 and empty["floor_ratio_median"] is None and empty["d_income_sum"] == 0 and empty["d_income_max"] is None, empty)
    # a fired cell with no basket of that age in the control is flagged as impossible
    docs[("D", "mid", CONTROL)] = doc([cyc(10, 1.0)])
    docs[("D", "mid", "age365")] = doc([cyc(24 * 366, -1.0, REASON)])
    mets[("D", "mid", CONTROL)] = {"income": 1.0, "floor": 1.0, "yearly": 1.0, "trades": 1}
    mets[("D", "mid", "age365")] = {"income": 1.0, "floor": 1.0, "yearly": 1.0, "trades": 1}
    check(summary(collect([("D", "mid")], load, metric)["age365"])["could_not_fire_but_fired"] == [("D", "mid")], "impossible cut flagged")
    # the take-decay family: control noop, 'fired' = the cycles differ while the control had a basket of that age
    ddocs = {("A", "mid", "noop"): ctl, ("A", "mid", "dec365"): doc([cyc(10, 1.0), cyc(24 * 800, -1.0)]), ("B", "early", "noop"): ctl, ("B", "early", "dec365"): doc([cyc(10, 1.0), cyc(24 * 800, -5.0)]),
             ("D", "mid", "noop"): doc([cyc(10, 1.0)]), ("D", "mid", "dec365"): doc([cyc(10, 2.0)])}
    dmets = {("A", "mid", "noop"): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, ("A", "mid", "dec365"): {"income": 110.0, "floor": 45.0, "yearly": 0.7, "trades": 12},
             ("B", "early", "noop"): {"income": 7.0, "floor": 5.0, "yearly": 0.4, "trades": 2}, ("B", "early", "dec365"): {"income": 7.0, "floor": 5.0, "yearly": 0.4, "trades": 2},
             ("D", "mid", "noop"): {"income": 1.0, "floor": 1.0, "yearly": 1.0, "trades": 1}, ("D", "mid", "dec365"): {"income": 2.0, "floor": 1.0, "yearly": 2.0, "trades": 1}}
    dload = lambda leg, era, a: ddocs.get((leg, era, a))                                                         # noqa: E731
    dmetric = lambda d, era: next(v for k, v in dmets.items() if ddocs[k] is d)                                 # noqa: E731
    rd = judge_cell("A", "mid", "dec365", 365, dload, dmetric, "noop", "diff")
    check(rd["fired"] and rd["verdict"] == "win" and rd["cuts"] == 0, rd)                                         # no cycle is closed by age in this family; the arm fired by difference
    check(judge_cell("B", "early", "dec365", 365, dload, dmetric, "noop", "diff")["fired"] is False, "an arm with the control's own cycles did not fire")
    check(judge_cell("D", "mid", "dec365", 365, dload, dmetric, "noop", "diff")["fired"] is False, "the control had no basket of that age: not fired though different")
    check(judge_cell("A", "mid", "dec365", 365, dload, dmetric, "noop")["fired"] is False, "fire defaults to cuts: a difference alone is not a cut")
    byd = collect([("A", "mid"), ("B", "early"), ("D", "mid")], dload, dmetric, "dec")
    check(list(byd) == ["dec365", "dec730"] and [x["leg"] for x in byd["dec365"]] == ["A", "B", "D"] and byd["dec730"] == [], byd)
    check(summary(byd["dec365"])["fired"] == 1 and summary(byd["dec365"])["unfired_but_different"] == [("D", "mid")], summary(byd["dec365"]))
    dl = render(byd, now="2026-10-13 00:00", family="dec").splitlines()
    check(dl[0] == "T-594: THE TAKE-DECAY TOURNAMENT (scripts/t594_age_report.py --family dec, 2026-10-13 00:00)" and "ARM dec365 (decay the take to breakeven after 365 days) against noop: 3 cells with both runs, the arm fired in 1" in dl
          and any(x.startswith("ARM dec730 (decay the take") for x in dl) and not any("age365" in x or "noopI" in x for x in dl), dl[:8])
    dl2 = render(byd, now="2026-10-13 00:00", family="dec", takes={"A": (20, -5), "B": (1, 2)}).splitlines()
    check("  NOMINAL tier take at 15 orders (buy / sell, pips) of the fired legs, a NEGATIVE one is RAISED to breakeven by the decay: A 20 / -5" in dl2 and not any("B 1 / 2" in x for x in dl2), [x for x in dl2 if "NOMINAL" in x])
    check(not any("NOMINAL tier take" in x for x in dl) and not any("NOMINAL tier take" in x for x in render(byd, now="x", family="age", takes={"A": (1, 1)}).splitlines()), "the line belongs to the decay family with takes")
    # the decay family prints no cut / payoff / decomposition lines (zero by construction) but its own changed-cycles columns and sums (reader round 5)
    check(not any("cut-profit" in x or "PAYOFF" in x or "DECOMPOSITION" in x or "CAVEAT (swap" in x for x in dl) and any("changed cycles: n, earlier and lower, later and higher" in x for x in dl), [x[:60] for x in dl])
    check(any(x.startswith("  SUM of the change of income over the fired cells 10 (best cell 10, worst cell 10)") for x in dl)
          and any(x.startswith("  CHANGED CYCLES over the fired cells: 2, closed earlier with a lower profit 0, later with a higher profit 0") for x in dl), [x[:90] for x in dl if "SUM" in x or "CHANGED" in x])
    check(any(x.startswith("  A       mid") and "|   2   0   0        -       5.0 |" in x for x in dl), [x for x in dl if x.startswith("  A")])
    check(any("PAYOFF as insurance" in x for x in render(by, now="x").splitlines()) and not any("changed cycles: n," in x for x in render(by, now="x").splitlines()), "the age family keeps its lines")
    ccy = lambda d, o, ct, p: {"direction": d, "open_time": o, "close_time": ct, "profit": p}                              # noqa: E731
    cdoc_ctl = doc([ccy(1, "a", 36000.0, 10.0), ccy(1, "b", 72000.0, 5.0), ccy(-1, "c", 3600.0, 1.0), ccy(1, "f", 7200.0, 4.0), ccy(1, "g", 9000.0, 3.0), ccy(1, "h", None, 2.0)])
    cdoc_arm = doc([ccy(1, "a", 18000.0, 8.0), ccy(1, "b", 100800.0, 7.0), ccy(-1, "c", 3600.0, 1.0), ccy(1, "e", 5.0, 9.0), ccy(1, "f", 3600.0, 5.0), ccy(1, "g", 9000.0, 2.5), ccy(1, "h", 5.0, 3.0)])
    cc = changed_cycles(cdoc_ctl, cdoc_arm, lambda x: float(x))
    check(cc == {"n": 5, "earlier_lower": 1, "later_higher": 1, "median_shift_h": -0.5, "median_dprofit": 1.0}, cc)         # a: -5 h / -2; b: +8 h / +2; f: -1 h / +1; g: 0 h / -0.5; h: no control close; c same; e unmatched
    ccn = changed_cycles(cdoc_ctl, cdoc_arm)
    check(ccn["n"] == 5 and ccn["earlier_lower"] == 0 and ccn["later_higher"] == 0 and ccn["median_shift_h"] is None and ccn["median_dprofit"] == 1.0, ccn)    # without an epoch parser no shift is known
    check(changed_cycles(cdoc_ctl, cdoc_ctl, lambda x: float(x)) == {"n": 0, "earlier_lower": 0, "later_higher": 0, "median_shift_h": None, "median_dprofit": None}, "identical documents change nothing")
    # the edges of the changed-cycles buckets: every cycle below is changed (except i) and exactly one condition decides its bucket
    e_ctl = doc([ccy(1, "i", 500.0, None), ccy(1, "j", None, 0.0), ccy(1, "k", None, 0.0), ccy(1, "l", 100.0, 2.0), ccy(1, "m", 7200.0, 3.0), ccy(1, "o", 7200.0, 3.0), ccy(1, "p", 7200.0, 3.0),
                 ccy(1, "q", 7200.0, 3.0), ccy(1, "r", 7200.0, 3.0), ccy(1, "s", 7200.0, 3.0)])
    e_arm = doc([ccy(1, "i", 500.0, None), ccy(1, "j", None, 1e-9), ccy(1, "k", None, 1.5e-9), ccy(1, "l", 100.0000054, 2.0), ccy(1, "m", 3600.0, 3.0), ccy(1, "o", 3600.0, 3.5), ccy(1, "p", 9000.0, 4.0),
                 ccy(1, "q", 7200.0, 3.5), ccy(1, "r", 14400.0, 3.0), ccy(1, "s", 14400.0, 3.5)])
    ce = changed_cycles(e_ctl, e_arm, lambda x: float(x))
    check(ce["n"] == 9 and ce["earlier_lower"] == 0 and ce["later_higher"] == 2 and abs(ce["median_shift_h"] - 1.5e-9) < 1e-12 and abs(ce["median_dprofit"] - 1.5e-9) < 1e-12, ce)   # i: two missing profits, same time = unchanged;
    # j, k: a profit change of exactly 1e-9 and of 1.5e-9 counts; l: a shift of 1.5e-9 h counts; m: earlier, same profit; o: earlier, +0.5; p: +0.5 h and +1; q: no shift, +0.5; r: +2 h, same profit; s: +2 h, +0.5
    check(decompose({"cycles_raw": [{"direction": 1, "open_time": "t", "closed": True, "close_time": 5.0, "profit": None}]}, {"cycles_raw": [{"direction": 1, "open_time": "t", "close_reason": REASON, "close_time": 6.0, "profit": 5.0}]},
                    100.0, {1: -9.0}, 5.0, float)["cut_effect"] == 5.0, "a closed control basket with no profit is worth 0")
    ds2 = decomp_summary([{"fired": True, "decomp": {"cut_effect": 1.0, "rest": r, "matched": 1, "unmatched": 0, "late": 0, "open_at_end": 0}} for r in (0.5, 0.0, 1.0)])
    check(ds2["rest_positive"] == 2 and ds2["cells"] == 3, ds2)                                                                 # 0.5 and 1.0 are positive, 0.0 is not
    check(judge_cell("A", "mid", "age365", 365, load, metric, CONTROL, "cuts", None, float)["decomp"] is None, "no marks callable: no decomposition even when an epoch parser is given")
    rows_nc = [{k: v for k, v in r.items() if k != "changed"} for r in byd["dec365"]]
    check(any(x.startswith("  A       mid") and "|   0   0   0        -         - |" in x for x in render({"dec365": rows_nc, "dec730": []}, now="x", family="dec").splitlines()), "a row without the changed-cycles facts prints zeros")
    tk = tier_takes({"X", "Y"}, cfg_of=lambda leg: {"take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 12, "take_proffit_level1_base_buy": 5, "take_proffit_level1_corr_base_buy": -2, "take_proffit_level1_base_sell": 0})
    check(tk == {"X": (-12, 12), "Y": (-12, 12)}, tk)                                                                      # buy: 10 - 2 * (15 + 1 - 5) = -12; sell: the tier is off, the base
    check("  not fired and still different from the control (must be none): none; fired with no basket of that age in the control (must be none): none" in dl, [x for x in dl if "must be none" in x])
    import tempfile
    import t514_lever_tournament as K
    saved_rp = K.run_path
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "doc.json.gz")
        with gzip.open(pth, "wt", encoding="utf-8") as f:
            json.dump({"cycles_raw": [1, 2]}, f)
        try:
            K.run_path = lambda leg, era, arm: pth if arm == "have" else os.path.join(td, "missing.json.gz")
            check(real_load("A", "mid", "have") == {"cycles_raw": [1, 2]} and real_load("A", "mid", "none") is None, "real_load reads a document and answers None for a missing one")
        finally:
            K.run_path = saved_rp
    n180 = facts(doc([cyc(24 * 179.9, 1.0), cyc(24 * 180, 1.0), cyc(24 * 400, 1.0)]), doc([cyc(24 * 180, 1.0)]), 365)
    check((n180["ctl_n180"], n180["arm_n180"]) == (2, 1), n180)                                                           # 180 days exactly counts, 179.9 does not
    check(facts(doc([]), doc([cyc(24 * 181, 1.0)]), 365)["ctl_n180"] == 0, "empty control")
    gk = {"leg": "G", "era": "mid", "arm": "tp70", "ctl": {"income": 10.0, "floor": 5.0, "yearly": 0.5, "trades": 2}, "arm_m": {"income": 12.0, "floor": 5.0, "yearly": 0.6, "trades": 3}, "cuts": 0, "cut_profit": 0, "ctl_max_days": 400.0,
          "arm_max_days": 300.0, "could_fire": True, "same_cycles": False, "ctl_n180": 3, "arm_n180": 1, "fired": True, "verdict": "win", "decomp": None}
    gl = render({"tp70": [gk], "st130": []}, now="2026-10-13 00:00", family="geom").splitlines()
    check(gl[0] == "T-595: THE GEOMETRY LEVERS (T-595) (scripts/t594_age_report.py --family geom, 2026-10-13 00:00)" and any(x.startswith("ARM tp70 (base take x0.7 on both sides) against noop: 1 cells") for x in gl)
          and any(x.startswith("READ WITH CARE: the arm changes the BASE take") for x in gl) and any("руки базового тейка x0.7" in x for x in gl), gl[:6])
    check(any(x.startswith("  G       mid") and " 3 / 1 " in x and x.rstrip().endswith("win") for x in gl) and any("baskets >= 180 d: control / arm" in x for x in gl), [x for x in gl if x.startswith("  G")])
    check(not any("cut-profit" in x or "PAYOFF" in x or "DECOMPOSITION" in x or "SWAP BOUND" in x or "CAVEAT (swap" in x or "CHANGED CYCLES" in x or "changed cycles" in x for x in gl), [x[:50] for x in gl])
    check(any(x.startswith("  leg     era   | control: income  floor yearly trades | arm: income  floor yearly trades | longest basket of the control (days) | baskets >= 180 d: control / arm | days beyond day 180: control / arm | baskets >= 365 d: control / arm | verdict") for x in gl)
          and any(x.startswith("  SUM of the change of income over the fired cells 2 (best cell 2, worst cell 2); this family never cuts") for x in gl) and any(x.startswith("ARM st130 (base step x1.3 on both sides) against noop") for x in gl), [x[:70] for x in gl])
    gk2 = dict(gk, ctl_stuck=1000.0, arm_stuck=250.0, ctl_n365=4, arm_n365=1, churn={"out": 3, "in": 1}, leg="H", ctl_n180=0, arm_n180=2)
    gk4, gk5 = dict(gk, leg="J", ctl_n180=0, arm_n180=0), dict(gk, leg="K", ctl_n180=0, arm_n180=1)
    gl2 = render({"tp70": [gk, gk2, gk4, gk5], "st130": []}, now="x", family="geom").splitlines()
    check(any(x.startswith("  H       mid") and "|    1000 / 250     |   4 / 1   | win" in x for x in gl2) and any(x.startswith("  G       mid") and "|       0 / 0       |   0 / 0   | win" in x for x in gl2), [x for x in gl2 if x.startswith("  H") or x.startswith("  G")])
    check("  HANG YARDSTICKS (additive over the stream, so churn nets out; reader round 6): days beyond day 180 1000 -> 250 (-75%), baskets of a year or more 4 -> 1; of the baskets of 180 days or more 3 of the control's have no twin in the arm and 1 new ones appear (twin = same side, open time within 24 h); cells with none in the control and one in the arm: H mid, K mid" in gl2, [x[:80] for x in gl2 if "HANG" in x])
    check(not any("HANG YARDSTICKS" in x for x in render({"dec365": [gk], "dec730": []}, now="x", family="dec").splitlines()) and not any("HANG YARDSTICKS" in x for x in render({"age365": [gk], "age730": []}, now="x").splitlines()), "only the geometry family has the yardstick line")
    # long_churn: twins by side and open time within 24 h; only baskets of 180 days or more count
    lc = lambda d, day, life: {"direction": d, "open_time": str(day * 86400.0), "lifetime_hours": life * 24.0}              # noqa: E731
    lc_c = {"cycles_raw": [lc(1, 10, 200), lc(1, 50, 300), lc(-1, 90, 400), lc(1, 200, 100), lc(1, 300, 500)]}
    lc_a = {"cycles_raw": [lc(1, 10, 180), lc(-1, 50, 300), lc(-1, 90.5, 181), lc(1, 400, 700), lc(1, 300, 179.9)]}
    chn = long_churn(lc_c, lc_a, float)
    check(chn == {"out": 2, "in": 2}, chn)                                      # control longs A(1,d10) B(1,d50) C(-1,d90) E(1,d300); arm longs a(1,d10 at exactly 180 d) b(-1,d50) c(-1,d90.5) d(1,d400): A-a and C-c are twins (12 h apart); B, E left; b, d new; the 100-day cycle and the 179.9-day one are not long
    check(long_churn({"cycles_raw": []}, {"cycles_raw": []}, float) == {"out": 0, "in": 0} and long_churn(lc_c, lc_c, float) == {"out": 0, "in": 0}, "identical documents share every long basket")
    lcs = lambda d, sec, life: {"direction": d, "open_time": str(sec), "lifetime_hours": life * 24.0}                         # noqa: E731
    edge = long_churn({"cycles_raw": [lcs(1, 0, 200)]}, {"cycles_raw": [lcs(1, 86400, 200)]}, float)
    edge2 = long_churn({"cycles_raw": [lcs(1, 0, 200)]}, {"cycles_raw": [lcs(1, 86401, 200)]}, float)
    check(edge == {"out": 0, "in": 0} and edge2 == {"out": 1, "in": 1}, (edge, edge2))                                       # exactly 24 h apart is a twin, a second more is not
    check(long_churn({"cycles_raw": [lcs(1, "", 300), {"direction": 1, "lifetime_hours": 9999}]}, {"cycles_raw": []}, float) == {"out": 0, "in": 0}, "a basket with no open time is left out")
    check(FAMILIES["geom"]["out"].endswith("T595_geometry_levers.txt") and build_parser().parse_args(["--report", "--family", "geom"]).family == "geom", "geom family")
    a4 = render({"age1460": [gk]}, now="2026-10-13 00:00", family="age1460").splitlines()
    check(a4[0] == "T-594: THE AGE-CLOSE TOURNAMENT AT FOUR YEARS (scripts/t594_age_report.py --family age1460, 2026-10-13 00:00)" and any(x.startswith("READ WITH CARE: the cut is a market close") for x in a4) and "по возрасту против руки noopI" in a4[1]
          and any(x.startswith("ARM age1460 (close at 1460 days) against noopI: 1 cells") for x in a4) and FAMILIES["age1460"]["out"].endswith("T594_age1460.txt") and build_parser().parse_args(["--report", "--family", "age1460"]).family == "age1460", a4[:4])
    check(FAMILIES["age"]["out"] == OUT and FAMILIES["dec"]["out"].endswith("T594_decay_tournament.txt") and build_parser().parse_args(["--report", "--family", "dec"]).family == "dec" and build_parser().parse_args(["--report"]).family == "age", "families")
    # the decomposition: three cuts matched to control baskets (one closed in the window, two open at its end), one without a counterpart, one closing after the window end
    def dcy(d, o, closed, close, profit, reason=None):
        return {"direction": d, "open_time": o, "closed": closed, "close_time": close, "profit": profit, "close_reason": reason}
    dctl = {"cycles_raw": [dcy(1, "o1", True, "500", -100.0), dcy(1, "o2", False, None, None), dcy(-1, "o3", True, "1500", -9.0), dcy(1, "o5", False, None, None)]}
    darm = {"cycles_raw": [dcy(1, "o1", True, "400", -150.0, REASON), dcy(1, "o2", True, "600", -300.0, REASON), dcy(-1, "o3", True, "700", -20.0, REASON), dcy(-1, "o9", True, "800", -5.0, REASON), dcy(1, "o5", True, "2000", -7.0, REASON), dcy(1, "o7", True, "300", 4.0, "tp")]}
    dd = decompose(dctl, darm, 1000.0, {1: -250.0, -1: -60.0}, 25.0, float)
    check(dd == {"cut_effect": -60.0, "rest": 85.0, "matched": 3, "unmatched": 1, "late": 1, "open_at_end": 2}, dd)         # -150 -(-100) = -50; -300 -(-250) = -50; -20 -(-60) = +40 (o3 closed in the tape tail: its mark); o9 has no twin; o5 closes at 2000 >= 1000
    check(decompose(dctl, {"cycles_raw": [dcy(1, "o1", True, "400", -150.0, "tp")]}, 1000.0, {1: 0.0, -1: 0.0}, 3.0, float) == {"cut_effect": 0.0, "rest": 3.0, "matched": 0, "unmatched": 0, "late": 0, "open_at_end": 0}, "no cut, no effect")
    check(decompose(dctl, {"cycles_raw": [dcy(1, "o1", True, "999", None, REASON)]}, 1000.0, {1: 0.0, -1: 0.0}, 0.0, float)["cut_effect"] == 100.0 and decompose(dctl, {"cycles_raw": [dcy(1, "o1", True, "1000", -1.0, REASON)]}, 1000.0, {1: 0.0, -1: 0.0}, 0.0, float)["late"] == 1,
          "a missing cut profit is 0; a cut closing exactly at the window end is late")
    check(decompose({"cycles_raw": [dcy(1, "o1", True, "1000", -100.0)]}, {"cycles_raw": [dcy(1, "o1", True, "400", -150.0, REASON)]}, 1000.0, {1: -30.0, -1: 0.0}, 0.0, float)["cut_effect"] == -120.0, "a control close at the window end counts as open: the mark")
    check(decompose({"cycles_raw": [dcy(1, "o1", True, None, -100.0)]}, {"cycles_raw": [dcy(1, "o1", True, "400", -150.0, REASON)]}, 1000.0, {1: -30.0, -1: 0.0}, 0.0, float)["open_at_end"] == 1, "a closed control cycle with no close time is not closed in the window")
    # a row with the decomposition: judge_cell fills it for fired cells only, collect passes the callables on
    dm = lambda d, era: (1000.0, {1: -250.0, -1: -60.0})                                                                        # noqa: E731
    dl2 = {("Z", "mid", CONTROL): dctl, ("Z", "mid", "age365"): darm}
    dmt = {("Z", "mid", CONTROL): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, ("Z", "mid", "age365"): {"income": 125.0, "floor": 40.0, "yearly": 0.6, "trades": 12}}
    rz = judge_cell("Z", "mid", "age365", 365, lambda leg, era, a: dl2.get((leg, era, a)), lambda d, era: next(v for k, v in dmt.items() if dl2[k] is d), CONTROL, "cuts", dm, float)
    check(rz["decomp"]["cut_effect"] == -60.0 and rz["decomp"]["rest"] == 85.0, rz["decomp"])
    check(judge_cell("Z", "mid", "age365", 365, lambda leg, era, a: dl2.get((leg, era, a)), lambda d, era: next(v for k, v in dmt.items() if dl2[k] is d))["decomp"] is None, "no callables, no decomposition")
    dsm = decomp_summary([rz, dict(rz, decomp={"cut_effect": 10.0, "rest": -4.0, "matched": 2, "unmatched": 0, "late": 1, "open_at_end": 1}), dict(rz, fired=False), {"fired": True, "decomp": None}])
    check(dsm == {"cells": 2, "cut": -50.0, "rest": 81.0, "rest_positive": 1, "open_at_end": 3, "matched": 5, "unmatched": 1, "late": 2, "swap_cells": 0, "cut_swap": 0.0, "ctl_swap": 0.0, "ctl_swap_pos": 0.0, "ctl_swap_neg": 0.0, "swap_noise": 0}, dsm)
    rtxt = render({"age365": [rz], "age730": []}, now="x").splitlines()
    check(any(x.startswith("  Z       mid") and "|        -60        +85 | 2 of 3   | " in x and x.rstrip().endswith("win") for x in rtxt), [x for x in rtxt if x.startswith("  Z")])
    check("  DECOMPOSITION of the change of income over 1 fired cells: the cut itself -60, the rest (the freed side and everything after the cut) 85, the rest positive in 1 cells; the control's cut baskets open at the window end: 2 of 3 matched; cuts without a control counterpart 1, closing after the window end 1" in rtxt
          and any(x.startswith("  CAVEAT (swap, DEBT T-594)") for x in rtxt), [x for x in rtxt if "DECOMP" in x])
    check(not any("DECOMPOSITION" in x for x in render(by, now="x").splitlines()), "no decomposition without the callables")
    check("; the size per pair is not computed here" in [x for x in rtxt if x.startswith("  CAVEAT (swap")][0] and not any("SWAP BOUND" in x for x in rtxt), "no swap bound without the floating callable")
    # the swap bound (reader round 5): the swap inside a cut and the swap the control's open basket accrues unseen; times in days since 0, epoch = seconds, window end b = day 1000
    DAY = 86400.0
    sc = lambda d, o, closed, close, profit: {"direction": d, "open_time": str(o * DAY), "closed": closed, "close_time": (None if close is None else str(close * DAY)), "profit": profit}      # noqa: E731
    sct = lambda d, o, close, age, profit: {"direction": d, "open_time": str(o * DAY), "closed": True, "close_time": str(close * DAY), "lifetime_hours": age * 24.0, "profit": profit, "close_reason": REASON}   # noqa: E731
    sctl = {"cycles_raw": [sc(1, 0, False, None, None), sc(-1, 0, True, 500, -5.0), sc(1, 7, False, None, None), sc(1, 5, False, None, None), sc(1, 20, False, None, None), sc(1, 30, True, 1000, -9.0), sc(-1, 40, False, None, None)]}
    sarm = {"cycles_raw": [sct(1, 0, 400, 400, -100.0), sct(-1, 0, 300, 300, -50.0), sct(1, 7, 1000, 200, -1.0), sct(1, 9, 200, 200, -1.0), sct(1, 5, 10, 0, -1.0), dict(sct(1, 0, 100, 100, 3.0), close_reason="tp"),
                           sct(1, 20, 220, 200, -100.0), sct(1, 30, 230, 100, -100.0), sct(-1, 40, 240, 200, -200.0)]}
    sfb = lambda d, t: -130.0 if d == 1 else -250.0                                                                              # noqa: E731
    sbd = swap_bound(sctl, sarm, 1000 * DAY, float, sfb)
    check(abs(sbd["cut_swap"] - 140.0) < 1e-6 and abs(sbd["ctl_swap"] - 753.0) < 1e-6 and abs(sbd["ctl_swap_pos"] - 753.0) < 1e-6 and sbd["ctl_swap_neg"] == 0.0 and sbd["swap_noise"] == 0, sbd)
    sbf = swap_bound(sctl, sarm, 1000 * DAY, float, sfb, floor=40.0)                                                            # swaps 30, 30, 30 and 50: only the 50 clears a floor of 40; the other three are noise
    check(abs(sbf["cut_swap"] - 50.0) < 1e-6 and abs(sbf["ctl_swap"] - 240.0) < 1e-6 and sbf["swap_noise"] == 3, sbf)
    sbe = swap_bound(sctl, sarm, 1000 * DAY, float, sfb, floor=30.0)
    check(abs(sbe["cut_swap"] - 140.0) < 1e-6 and sbe["swap_noise"] == 0, sbe)                                                    # a swap exactly at the floor is not noise
    sbn = swap_bound({"cycles_raw": [sc(1, 60, False, None, None)]}, {"cycles_raw": [sct(1, 60, 100, 100, -200.0)]}, 1000 * DAY, float, sfb)
    check(abs(sbn["cut_swap"] + 70.0) < 1e-6 and abs(sbn["ctl_swap"] + 658.0) < 1e-6 and sbn["ctl_swap_pos"] == 0.0 and abs(sbn["ctl_swap_neg"] + 658.0) < 1e-6 and sbn["swap_noise"] == 0, sbn)   # -70 over 100 d = -0.7 per day, 940 days to the window end
    # X: 30 swap over 400 d, the control basket lives 1000 d: 75; Y: its control closed in the window; day-7 cut closes at b; day-9 cut has no twin; the zero-age cut has no rate; the tp cycle is no cut;
    # X2: 30 over 200 d, 980 d: 147; W: the twin closed exactly at b counts as open, 30 over 100 d, 970 d: 291; S: the short side, -200 - (-250) = 50 over 200 d, 960 d: 240
    z0 = {"cut_swap": 0.0, "ctl_swap": 0.0, "ctl_swap_pos": 0.0, "ctl_swap_neg": 0.0, "swap_noise": 0}
    check(swap_bound({"cycles_raw": []}, {"cycles_raw": []}, 1000 * DAY, float, sfb) == z0, "nothing to bound")
    sb1 = swap_bound({"cycles_raw": [sc(1, 0, False, None, None)]}, {"cycles_raw": [sct(1, 0, 1, 1, -100.0)]}, 11 * DAY, float, sfb)
    check(abs(sb1["cut_swap"] - 30.0) < 1e-6 and abs(sb1["ctl_swap"] - 330.0) < 1e-6, sb1)                                      # a cut aged exactly one day has a rate: 30 per day, 11 days to the window end
    dsw = decomp_summary([{"fired": True, "decomp": {"cut_effect": 1.0, "rest": 1.0, "matched": 1, "unmatched": 0, "late": 0, "open_at_end": 1, "cut_swap": 5.0, "ctl_swap": 7.0}} for _ in range(2)]
                         + [{"fired": True, "decomp": {"cut_effect": 1.0, "rest": 1.0, "matched": 1, "unmatched": 0, "late": 0, "open_at_end": 1}}])
    check(dsw["swap_cells"] == 2 and dsw["cut_swap"] == 10.0 and dsw["ctl_swap"] == 14.0 and dsw["cells"] == 3 and dsw["ctl_swap_pos"] == 0.0 and dsw["swap_noise"] == 0, dsw)
    dsw2 = decomp_summary([{"fired": True, "decomp": {"cut_effect": 1.0, "rest": 1.0, "matched": 1, "unmatched": 0, "late": 0, "open_at_end": 1, "cut_swap": 5.0, "ctl_swap": 7.0, "ctl_swap_pos": 9.0, "ctl_swap_neg": -2.0, "swap_noise": 3}} for _ in range(2)])
    check(dsw2["ctl_swap_pos"] == 18.0 and dsw2["ctl_swap_neg"] == -4.0 and dsw2["swap_noise"] == 6, dsw2)
    fbf2 = real_float_before_of({"sides": {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [-1.0, -2.0]}, "short": {"hour_epoch": [0], "floating_close": [5.0]}}})
    check(fbf2(1, 99999) == 0.0 and fbf2(1, 7200) == -2.0 and fbf2(-1, 3600) == 5.0, [fbf2(1, 99999), fbf2(1, 7200), fbf2(-1, 3600)])  # a floating column shorter than the hour column: past its end the value is 0.0
    check(swap_bound(sctl, {"cycles_raw": [dict(sct(1, 0, 400, 400, None))]}, 1000 * DAY, float, lambda d, t: 0.0) == z0, "a missing cut profit is 0 and the floating 0: no swap")
    nofar = {"cycles_raw": [{"direction": 1, "open_time": None, "closed": True, "close_time": str(400 * DAY), "lifetime_hours": 9600.0, "profit": -100.0, "close_reason": REASON}]}
    check(swap_bound({"cycles_raw": [{"direction": 1, "open_time": None, "closed": False, "close_time": None, "profit": None}]}, nofar, 1000 * DAY, float, sfb) == z0, "a cut with no open time is skipped")
    fbd = {"sides": {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [-1.0, None, -3.0]}, "short": {"hour_epoch": [0, 3600], "floating_close": [2.0, 4.0]}}}
    fbf = real_float_before_of(fbd)
    check(fbf(1, 7201) == -1.0 and fbf(1, 7200) == -1.0 and fbf(1, 3600) == -1.0 and fbf(1, 3599) == 0.0 and fbf(1, 10800) == -3.0 and fbf(1, 10799) == -1.0 and fbf(-1, 3601) == 2.0 and fbf(-1, 7200) == 4.0 and fbf(1, 99999) == -3.0,
          [fbf(1, 7201), fbf(1, 7200), fbf(1, 3600), fbf(1, 3599), fbf(1, 10800), fbf(1, 10799), fbf(-1, 3601), fbf(-1, 7200), fbf(1, 99999)])                         # the hour starting at 3600 ends at 7200: its close is the floating at 7200
    # (hour_epoch [0, 3600, 7200], floating [-1, None -> carried -1, -3]: the hour starting at 7200 ends at 10800)
    dl3 = {("S", "mid", CONTROL): sctl, ("S", "mid", "age365"): sarm}
    dmt3 = {("S", "mid", CONTROL): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, ("S", "mid", "age365"): {"income": 1000.0, "floor": 40.0, "yearly": 0.6, "trades": 12}}
    rs3 = judge_cell("S", "mid", "age365", 365, lambda leg, era, a: dl3.get((leg, era, a)), lambda d, era: next(v for k, v in dmt3.items() if dl3[k] is d), CONTROL, "cuts",
                     lambda d, era: (1000 * DAY, {1: -250.0, -1: -60.0}), float, lambda arm_doc: sfb, 0.0)
    check(rs3["decomp"]["cut_effect"] == 514.0 and abs(rs3["decomp"]["cut_swap"] - 140.0) < 1e-6 and abs(rs3["decomp"]["ctl_swap"] - 753.0) < 1e-6, rs3["decomp"])                  # 150 - 45 + 249 + 150 + 150 - 140 = 514
    rt3 = render({"age365": [rs3], "age730": []}, now="x").splitlines()
    check("  SWAP BOUND (reader round 5; a linear rate read from each cut, an order of magnitude; the sign differs by pair): swap inside the cut profits 140, swap the control's open baskets accrue and nobody counts 753 (753 gaining, 0 costing; 0 cuts with a swap below the noise floor read as 0); swap-consistent: the cut itself about -239 (of 514), the whole change about 147 (of 900)" in rt3
          and "  CAVEAT (swap, DEBT T-594): a control basket open at the window end is valued at its floating WITHOUT the swap it accrues, the cut books its swap in the cut profit; the bound is the SWAP BOUND line above" in rt3, [x[:90] for x in rt3 if "SWAP" in x])
    import t508_floor_levers as T8
    b8 = T8._ep(T8.COMMON_ERA["early"][1])
    sdoc = {"sides": {"long": {"hour_epoch": [b8 - 7200, b8 - 3600, b8, b8 + 3600], "floating_close": [-5.0, None, -9.0, -11.0]}, "short": {"hour_epoch": [b8 - 3600], "floating_close": [4.0]}}}
    check(real_marks(sdoc, "early") == (b8, {1: -5.0, -1: 4.0}), real_marks(sdoc, "early"))                                  # the last hour BEFORE the window end; a closed hour carries the last live value
    check(real_marks({"sides": {"long": {"hour_epoch": [b8, b8 + 3600], "floating_close": [1.0, 2.0]}, "short": {"hour_epoch": [b8 - 3600, b8 - 1800], "floating_close": [7.0]}}}, "early")[1] == {1: 0.0, -1: 0.0},
          "no hour before the end, or a floating column shorter than the hours, is a zero mark")
    check(real_ep("1970-01-02T00:00:00") == 86400.0 and real_ep("1970-01-01T00:00:01.500000000") == 1.5, "close times are UTC epochs")
    check(build_parser().parse_args(["--report", "--write"]).write and not build_parser().parse_args(["--report"]).write, "parser")
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "help")
    check("usage:" in buf.getvalue(), "help text")
    print("t594_age_report self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T594_age_tournament.txt (T594_decay_tournament.txt for --family dec)")
    ap.add_argument("--family", choices=sorted(FAMILIES), default="age", help="age: arms age365 / age730 against noopI (default); dec: arms dec365 / dec730 against noop")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        import t594_hang_census as C
        cells = sorted(C.discover_cells())
        by = collect(cells, real_load, real_metric, a.family, real_marks, real_ep, real_float_before_of if a.family != "dec" else None)
        takes = tier_takes({r["leg"] for rs in by.values() for r in rs if r["fired"]}) if a.family == "dec" else None
        txt = render(by, family=a.family, takes=takes)
        print(txt)
        if a.write:
            with io.open(FAMILIES[a.family]["out"], "w", encoding="utf-8", newline="") as f:
                f.write(txt)
            print("written:", os.path.relpath(FAMILIES[a.family]["out"], ROOT))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
