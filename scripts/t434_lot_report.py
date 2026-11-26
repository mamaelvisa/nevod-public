"""T-434 (17.10): the REPORT of the paired lot-ladder shape comparison on UNSELECTED candidates - a layer over scripts/t594_lever_paired.py (its --family lot compare() and its lines) with the readings the
constitution asks of a verdict table and that module does not print: the twins that EARN apart, per-unit MEDIANS, the CLUSTER checks (leg x window cells, candidates over both windows), arm against arm on the same
candidate, the quantiles of the floor ratio. scripts/t594_lever_paired.py is FROZEN while the chain T603_lot runs (its children re-import it at every start): the extensions live here, in a file no child imports.

    python -X utf8 scripts/t434_lot_report.py --legs GBPCHF,GBPCAD,GBPNZD [--units] > TEMP_FILE      (then copy it: a short timeout truncates a tracked report)
    python -X utf8 scripts/t434_lot_report.py --self-test
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t594_lever_paired as L  # noqa: E402

GROUPS = (("earns", lambda u: u["m_par"]["income"] > 0), ("loses", lambda u: u["m_par"]["income"] <= 0))        # the twin's income over the window: a twin that earns is the world the champions live in
LEV_FIRE = 0.95                                                                                                 # predict_1017b (1): at least this share of the lever documents differs from its base
LEV_STUCK = {"tp70": 0.03, "st130": 0.06}                                                                       # (2): days beyond day 180 lower than the twin's by at least this share
LEV_KEEP = 0.60                                                                                                 # (3): an arm keeps at least this share of the twin's days beyond day 180 and of its year-long baskets
LEV_WIN_EARN = {"tp70": 0.40, "st130": 0.50}                                                                    # (4): on the units whose twin earns the arm wins FEWER than this share of the decided units ...
LEV_WIN_ALL = 0.55                                                                                              # ... and on all units no more than this share
LEV_TRADES = {"tp70": (1.3, None), "st130": (None, 1.1)}                                                        # (6): the median trades ratio at least / at most
LEV_FLOOR = {"tp70": (0.9, 1.1), "st130": (0.85, 1.05)}                                                         # (7): the median floor ratio between (inclusive)
LEV_HOURS = 12.0                                                                                                # (8): wall hours of the lever documents
EPISODE_YEARS = (2015, 2016)                                                                                    # the price episode in which the long baskets of seven pairs of ten open (T-594.10, reader round 16)
VERSUS = (("lc2", "lc4"), ("lc4", "lt7"), ("lc2", "ls2"))                                                       # (first, second): the dose of the cap, the shape at an equal cap, the cap against the later chain
STOP_LEGS = ("GBPCHF", "GBPCAD", "GBPNZD")                                                                      # the STOP RULE of predict_1017a is read on the first three legs of the lot chain ...
STOP_LOSS = 0.75                                                                                                # ... EVERY arm loses the yearly ratio in at least this share of its decided units ...
STOP_DAYS = 0.08                                                                                                # ... AND lowers the days beyond day 180 by LESS than this share: then the six remaining legs are replication only


def _q(values: list, p: float):
    """The p-quantile (0..1) of a list by linear interpolation between the order statistics; None when the list holds no number."""
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def _f0(x) -> str:
    """A number rounded to a whole unit; a value that rounds to zero prints 0 (never -0); None prints a dash."""
    return "-" if x is None else "%.0f" % (0.0 if abs(x) < 0.5 else x)


def sign_p(k: int, n: int) -> float:
    """The exact two-sided sign test: n trials that are not ties, k of them wins; p = min(1, 2 * P(X <= min(k, n - k))) for X ~ Binomial(n, 1/2); 1.0 when there is no trial."""
    if n <= 0:
        return 1.0
    m = min(k, n - k)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(m + 1)) / 2.0 ** n)


def _has_split(u: dict) -> bool:
    return u["m_low"].get("closed") is not None and u["m_par"].get("closed") is not None


def _wlt(U: list) -> tuple:
    return tuple(sum(1 for u in U if u["verdict"] == v) for v in ("win", "loss", "tie"))


def profit_lines(units: list) -> list:
    """The units whose twin EARNS apart from those whose twin loses (the money of a losing twin is mostly the end mark of its hanging baskets; a twin that earns is the world a champion lives in): the verdict count, the change of
    income with its closed part and end mark, the median floor ratio and the median change of income per unit."""
    out = ["TWINS THAT EARN APART (the twin's income over the window: earns > 0, loses <= 0; the arm minus the twin):",
           "  arm   | twin  | units | yearly ratio won / lost / tied | sum d income | sum d closed | sum d end mark | no split | median floor x | median d income"]
    for arm in L.ARMS:
        for name, pred in GROUPS:
            U = [u for u in units if u["arm"] == arm and pred(u)]
            if not U:
                continue
            S = [u for u in U if _has_split(u)]
            w, lo, ti = _wlt(U)
            fl = _q([u["floor_ratio"] for u in U], 0.5)
            out.append("  %-5s | %-5s | %5d | %3d / %3d / %3d | %12.0f | %12.0f | %14.0f | %8d | %14s | %15s" % (
                arm, name, len(U), w, lo, ti, sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U), sum(u["m_low"]["closed"] - u["m_par"]["closed"] for u in S),
                sum(u["m_low"]["terminal"] - u["m_par"]["terminal"] for u in S), len(U) - len(S), ("x%.2f" % fl) if fl is not None else "-",
                _f0(_q([u["m_low"]["income"] - u["m_par"]["income"] for u in U], 0.5))))
    return out


CLASSES = (("++", lambda t, a: t > 0 and a > 0), ("--", lambda t, a: t <= 0 and a <= 0), ("-+", lambda t, a: t <= 0 and a > 0), ("+-", lambda t, a: t > 0 and a <= 0))       # (twin's income, arm's income): + earns, - loses or zero


def sign_lines(units: list) -> list:
    """The units by the sign of the twin's and of the arm's income over the window (++ both earn, -- both lose, -+ the arm turns a profit, +- the arm turns a loss). A yearly ratio is income over floor: when both lose, a bigger
    floor brings the ratio closer to zero, so a ratio 'win' that comes with a LOWER income is lost money on more capital - the last column counts them."""
    out = ["RATIO BY THE SIGN OF THE INCOMES (twin | arm: ++ both earn, -- both lose or zero, -+ the arm turns a profit, +- the arm turns a loss; 'wins with a lower income' = the ratio improved while the income fell: in -- it is DILUTION by the floor, in ++ a gain in capital efficiency, the floor fell more than the income):",
           "  arm   | class | units | yearly ratio won / lost / tied | wins with a lower income | sum d income"]
    for arm in L.ARMS:
        for name, pred in CLASSES:
            U = [u for u in units if u["arm"] == arm and pred(u["m_par"]["income"], u["m_low"]["income"])]
            if not U:
                continue
            w, lo, ti = _wlt(U)
            dil = sum(1 for u in U if u["verdict"] == "win" and u["m_low"]["income"] < u["m_par"]["income"])
            out.append("  %-5s | %-5s | %5d | %3d / %3d / %3d | %24d | %12.0f" % (arm, name, len(U), w, lo, ti, dil, sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U)))
    return out


def median_lines(units: list) -> list:
    """Per-unit medians of the change (arm minus twin): income, its closed part and end mark, the yearly ratio, and how many units have the higher yearly ratio (a few big units move the sums, not the medians)."""
    out = ["PER-UNIT MEDIANS (the arm minus the twin):",
           "  arm   | units | d income | d closed | d end mark | d yearly ratio | units with a higher yearly ratio"]
    for arm in L.ARMS:
        U = [u for u in units if u["arm"] == arm]
        if not U:
            continue
        S = [u for u in U if _has_split(u)]
        dy = [u["m_low"]["yearly"] - u["m_par"]["yearly"] for u in U if u["m_low"].get("yearly") is not None and u["m_par"].get("yearly") is not None]
        my = _q(dy, 0.5)
        out.append("  %-5s | %5d | %8s | %8s | %10s | %14s | %d of %d" % (
            arm, len(U), _f0(_q([u["m_low"]["income"] - u["m_par"]["income"] for u in U], 0.5)), _f0(_q([u["m_low"]["closed"] - u["m_par"]["closed"] for u in S], 0.5)),
            _f0(_q([u["m_low"]["terminal"] - u["m_par"]["terminal"] for u in S], 0.5)), ("%+.3f" % my) if my is not None else "-", sum(1 for d in dy if d > 0), len(dy)))
    return out


def cell_lines(units: list) -> list:
    """The cluster check of the ratio verdict: the units of one leg and window share one price path, so they are one episode. A cell (leg x window) with at least LOT_CELL_MIN decided units is won or lost by the majority
    of its decided units (equal counts: tied); the exact sign test runs over the cells that are not tied."""
    out = ["CELL MAJORITIES (cells = leg x window with at least %d decided units of the arm; the exact sign test over the cells not tied):" % L.LOT_CELL_MIN,
           "  arm   | cells | won | lost | tied | sign test p"]
    for arm in L.ARMS:
        if not any(u["arm"] == arm for u in units):
            continue
        cells = {}
        for u in units:
            if u["arm"] == arm:
                c = cells.setdefault((u["sym"], u["era"]), [0, 0])
                c[0] += 1 if u["verdict"] == "win" else 0
                c[1] += 1 if u["verdict"] == "loss" else 0
        Q = [c for c in cells.values() if c[0] + c[1] >= L.LOT_CELL_MIN]
        won, lost = sum(1 for c in Q if c[0] > c[1]), sum(1 for c in Q if c[1] > c[0])
        out.append("  %-5s | %5d | %3d | %4d | %4d | %s" % (arm, len(Q), won, lost, len(Q) - won - lost, ("%.3f" % sign_p(won, won + lost)) if won + lost else "-"))
    return out


def candidate_lines(units: list) -> list:
    """A candidate (leg x parent) is run on two windows: the same geometry on two price paths. How often the arm wins on both, loses on both, or splits the windows."""
    out = ["CANDIDATES OVER BOTH WINDOWS (leg x candidate, early and mid decided apart):",
           "  arm   | candidates | won both | lost both | split | a tie in one | one window only"]
    for arm in L.ARMS:
        by = {}
        for u in units:
            if u["arm"] == arm:
                by.setdefault((u["sym"], u["parent"]), {})[u["era"]] = u["verdict"]
        if not by:
            continue
        wb = lb = sp = tie = one = 0
        for d in by.values():
            vs = list(d.values())
            if len(vs) < 2:
                one += 1
            elif "tie" in vs:
                tie += 1
            elif all(v == "win" for v in vs):
                wb += 1
            elif all(v == "loss" for v in vs):
                lb += 1
            else:
                sp += 1
        out.append("  %-5s | %10d | %8d | %9d | %5d | %12d | %d" % (arm, len(by), wb, lb, sp, tie, one))
    return out


def leg_money_lines(units: list) -> list:
    """Per leg and arm (both windows together): the change of the income - the arm minus the twin - with its closed part and its end mark beside it, the verdict count and the median floor ratio. The sums over legs add books
    of different size (the twin's floor of one leg is 10 times another's): the leg row is the verdict, a win that sits on the end mark of the twin's open baskets is seen here."""
    out = ["LEG MONEY (per leg and arm, both windows; the arm minus the twin; the income including the end mark beside its two parts):",
           "  leg     | arm   | units | sum d income | sum d closed | sum d end mark | yearly ratio won / lost / tied | median floor x"]
    for sym in sorted({u["sym"] for u in units}):
        for arm in L.ARMS:
            U = [u for u in units if u["sym"] == sym and u["arm"] == arm]
            if not U:
                continue
            S = [u for u in U if _has_split(u)]
            w, lo, ti = _wlt(U)
            fl = _q([u["floor_ratio"] for u in U], 0.5)
            out.append("  %-7s | %-5s | %5d | %12.0f | %12.0f | %14.0f | %3d / %3d / %3d | %s" % (
                sym, arm, len(U), sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U), sum(u["m_low"]["closed"] - u["m_par"]["closed"] for u in S),
                sum(u["m_low"]["terminal"] - u["m_par"]["terminal"] for u in S), w, lo, ti, ("x%.2f" % fl) if fl is not None else "-"))
    return out


def _without_years(units: list, years: tuple) -> list:
    """Copies of the units whose year-long and two-year block counts omit the half-years of `years` (a block is keyed by the half-year (year, half) of the open date)."""
    out = []
    for u in units:
        v = dict(u)
        for key in ("blk365", "blk730"):
            v[key] = tuple({hy: n for hy, n in d.items() if hy[0] not in years} for d in u[key])
        out.append(v)
    return out


def episode_lines(units: list, years: tuple = EPISODE_YEARS) -> list:
    """The long baskets of the twins cluster in one episode (2015-2016 holds the baskets of seven pairs of ten): the ratio of the arm's long baskets to the twin's over the blocks pair x window x half-year of the open date, with
    the 95% block interval, over all blocks and WITHOUT the blocks of the episode, and the share of the twin's long baskets that open in the episode."""
    import t594_ceiling_paired as P
    out = ["THE EPISODE OF %d-%d (arm's long baskets over the twin's, blocks = pair x window x half-year of the open date, 95%% block interval; all blocks | without the episode | share of the twin's baskets opened in it):" % (years[0], years[-1]),
           "  arm   | baskets   | all blocks                           | without the episode                  | share"]
    for arm in L.ARMS:
        U = [u for u in units if u["arm"] == arm]
        if not U:
            continue
        U2 = _without_years(U, years)
        for what, key in (("year-long", "blk365"), ("two-year", "blk730")):
            r, lo, hi, nb = P.block_ratio(U, (arm,), key)
            r2, lo2, hi2, nb2 = P.block_ratio(U2, (arm,), key)
            tot = sum(n for u in U for n in u[key][1].values())
            inn = sum(n for u in U for hy, n in u[key][1].items() if hy[0] in years)
            out.append("  %-5s | %-9s | %5.2f [%5.2f, %5.2f] over %3d blocks | %5.2f [%5.2f, %5.2f] over %3d blocks | %s" % (arm, what, r, lo, hi, nb, r2, lo2, hi2, nb2, ("%.0f%%" % (100.0 * inn / tot)) if tot else "-"))
    return out


TABLE_NOTE = ("NOTE (the table above, columns of the instrument): 'long baskets out / in' counts baskets of 180 days or more - the twin's baskets the arm does not have / the arm's baskets the twin does not have - and not 365 days like the column before it; "
              "the totals of the table put arms that ran on different candidates side by side (see COMMON CANDIDATES below).")


def dup_keys(units: list, first: str = "lt7", second: str = "lc4") -> set:
    """(leg, parent) of the candidates on which two arms ran IDENTICAL documents (the same income, floor, trades, closed part, end mark and days beyond day 180 in every window both have): their patches differ only in dead fields
    (a flat side), so the lot ladders are the same and the second arm adds nothing (audit of 17.10, defect 1)."""
    by = {}
    for u in units:
        if u["arm"] in (first, second):
            by.setdefault((u["sym"], u["parent"]), {}).setdefault(u["arm"], {})[u["era"]] = u
    out = set()
    for k, d in by.items():
        if first in d and second in d:
            eras = set(d[first]) & set(d[second])
            if eras and all(d[first][e]["m_low"] == d[second][e]["m_low"] and d[first][e]["stuck"] == d[second][e]["stuck"] for e in eras):
                out.add(k)
    return out


def common_lines(units: list) -> list:
    """The arms side by side on the SAME candidates: the candidates that every arm ran and on which lt7 ran a document different from lc4's. The skipped pairs make the arms' populations differ (lc4 is the full set, lt7 and
    lc2 are subsets), so a total over all units compares different candidates; here every row is the same set."""
    dups = dup_keys(units)
    arms = [a for a in L.ARMS if any(u["arm"] == a for u in units)]
    sets = []
    for a in arms:
        ks = {(u["sym"], u["parent"]) for u in units if u["arm"] == a}
        sets.append(ks - dups if a == "lt7" else ks)
    common = set.intersection(*sets) if sets else set()
    out = ["COMMON CANDIDATES (the arms on the same %d candidates: every arm ran them and lt7 differs from lc4 there; %d candidates where lt7 ran a document identical to lc4's are left out):" % (len(common), len(dups)),
           "  arm   | units | days beyond day 180: twin -> arm | baskets >= 365 d: twin -> arm | sum d income | sum d closed | sum d end mark | yearly ratio won / lost / tied | median floor x"]
    for a in arms:
        U = [u for u in units if u["arm"] == a and (u["sym"], u["parent"]) in common]
        if not U:
            continue
        S = [u for u in U if _has_split(u)]
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        yb, ya = sum(u["par"]["n365"] for u in U), sum(u["low"]["n365"] for u in U)
        w, lo, ti = _wlt(U)
        fl = _q([u["floor_ratio"] for u in U], 0.5)
        out.append("  %-5s | %5d | %9.0f -> %-9.0f %5s | %6d -> %-6d | %12.0f | %12.0f | %14.0f | %3d / %3d / %3d | %s" % (
            a, len(U), sb, sa, ("%+.0f%%" % (100.0 * (sa - sb) / sb)) if sb else "-", yb, ya, sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U),
            sum(u["m_low"]["closed"] - u["m_par"]["closed"] for u in S), sum(u["m_low"]["terminal"] - u["m_par"]["terminal"] for u in S), w, lo, ti, ("x%.2f" % fl) if fl is not None else "-"))
    return out


def concentration_lines(units: list) -> list:
    """The hang yardstick by CANDIDATE: days beyond day 180 (twin -> arm) summed per candidate over both windows; the reduction of the arm, the reduction with each candidate left out in turn (the range) and the share of the
    total reduction that comes from the single largest contributor. Eight candidates of one leg share a few price episodes: a total that one candidate carries is one observation (audit of 17.10: on GBPCHF 3595 of the 5118 days
    of the lc4 reduction came from one candidate)."""
    out = ["HANG DAYS BY CANDIDATE (days beyond day 180, twin -> arm, per candidate over both windows: the reduction, the reduction with each candidate left out in turn, the share of the total reduction that the largest contributor carries):",
           "  arm   | candidates | reduction | leave one candidate out | largest contributor's share"]
    for a in L.ARMS:
        by = {}
        for u in units:
            if u["arm"] == a:
                c = by.setdefault((u["sym"], u["parent"]), [0.0, 0.0])
                c[0] += u["stuck"][1]
                c[1] += u["stuck"][0]
        if not by:
            continue
        tb, ta = sum(c[0] for c in by.values()), sum(c[1] for c in by.values())
        red = tb - ta
        loo = [100.0 * (red - (c[0] - c[1])) / (tb - c[0]) for c in by.values() if tb - c[0] > 0]
        top = max(c[0] - c[1] for c in by.values())                    # rank:ok - the largest contribution is printed for the reader, nothing is selected by it
        out.append("  %-5s | %10d | %9s | %17s | %s" % (a, len(by), ("%.1f%%" % (100.0 * red / tb)) if tb else "-", ("%.1f%% .. %.1f%%" % (min(loo), max(loo))) if loo else "-", ("%.1f%%" % (100.0 * top / red)) if red > 0 else "-"))
    return out


def _tie_verdict(r0, r1, rel: float, floor: float):
    """win / loss / tie of the arm's yearly ratio r1 against the twin's r0 by the band max(rel x the larger |ratio|, floor); None when a ratio is missing."""
    if r0 is None or r1 is None or r0 != r0 or r1 != r1:
        return None
    tol = max(rel * max(abs(r0), abs(r1)), floor)
    return "win" if r1 - r0 > tol else "loss" if r0 - r1 > tol else "tie"


def tie_lines(units: list) -> list:
    """The tie band of the project is max(2% of the larger ratio, 0.005): at yearly ratios near 0.05 the absolute floor is a band of 10% and decides most units (audit of 17.10: 48 of 54 GBPCHF units). The verdict count with the
    project band and with the 2% term alone, and how many stored verdicts differ from the project band recomputed here."""
    out = ["TIE BAND SENSITIVITY (yearly ratio, arm against twin; project band = max(2% of the larger ratio, 0.005), which is a band of 10% at ratios near 0.05; the second count has the 2% term alone):",
           "  arm   | units | project band won / lost / tied | 2% alone won / lost / tied | verdicts that change | stored verdicts that differ from the project band"]
    for a in L.ARMS:
        U = [u for u in units if u["arm"] == a]
        if not U:
            continue
        pv = [_tie_verdict(u["m_par"]["yearly"], u["m_low"]["yearly"], 0.02, 0.005) for u in U]
        qv = [_tie_verdict(u["m_par"]["yearly"], u["m_low"]["yearly"], 0.02, 0.0) for u in U]
        out.append("  %-5s | %5d | %3d / %3d / %3d | %3d / %3d / %3d | %20d | %d" % (a, len(U), pv.count("win"), pv.count("loss"), pv.count("tie"), qv.count("win"), qv.count("loss"), qv.count("tie"),
                                                                                    sum(1 for p, q in zip(pv, qv) if p != q), sum(1 for p, u in zip(pv, U) if p != u["verdict"])))
    return out


def versus_lines(units: list, pairs: tuple = VERSUS) -> list:
    """Arm against arm on the SAME candidate and window: the second arm over the first by the yearly ratio (the project tie band), the change of income and the floor ratio between them."""
    import t594_age_report as AR
    out = ["ARM AGAINST ARM on the same candidate and window (the second over the first, yearly ratio by the project tie band):",
           "  first -> second | pairs | yearly ratio won / lost / tied | sum d income (second minus first) | median floor x (second over first)"]
    idx = {}
    for u in units:
        idx.setdefault((u["sym"], u["era"], u["parent"]), {})[u["arm"]] = u
    for a, b in pairs:
        K = [(d[a], d[b]) for d in idx.values() if a in d and b in d]
        if not K:
            continue
        vs = [AR.tie_verdict(ua["m_low"]["yearly"], ub["m_low"]["yearly"]) for ua, ub in K]
        fl = _q([ub["m_low"]["floor"] / float(ua["m_low"]["floor"]) for ua, ub in K if ua["m_low"].get("floor")], 0.5)
        out.append("  %-5s -> %-5s | %5d | %3d / %3d / %3d | %33.0f | %s" % (a, b, len(K), vs.count("win"), vs.count("loss"), vs.count("tie"), sum(ub["m_low"]["income"] - ua["m_low"]["income"] for ua, ub in K),
                                                                              ("x%.2f" % fl) if fl is not None else "-"))
    return out


def floor_lines(units: list) -> list:
    """The spread of the floor ratio (arm over twin), not only its median: the quantiles and the share of units whose arm needs more than twice the twin's capital."""
    out = ["FLOOR RATIO (arm over twin) QUANTILES:", "  arm   | units | p10 | p25 | p50 | p75 | p90 | share above 2"]
    for arm in L.ARMS:
        v = [u["floor_ratio"] for u in units if u["arm"] == arm and u["floor_ratio"] is not None]
        if not v:
            continue
        out.append("  %-5s | %5d | %s | %s | %s | %s | %s | %.1f%%" % ((arm, len(v)) + tuple("x%.2f" % _q(v, p) for p in (0.10, 0.25, 0.50, 0.75, 0.90)) + (100.0 * sum(1 for x in v if x > 2.0) / len(v),)))
    return out


def stop_rule_lines(units: list, missing: list = None, legs: tuple = STOP_LEGS) -> list:
    """The STOP RULE of predict_1017a as a predicate (the audit of 17.10: the text had none, so the three-leg read would have applied it by hand). On the first three legs, if EVERY arm loses the yearly ratio in at least STOP_LOSS of its
    decided units (a decided unit is a win or a loss, a tie is not) AND lowers the days beyond day 180 by less than STOP_DAYS (a rise counts as less), the six remaining legs are replication only and may be cut. One row per arm, then FIRES /
    DOES NOT FIRE (the arms that keep the legs alive, and why) / NOT EVALUABLE (a leg of the three has no unit yet, or documents of those legs are still missing). Cutting is the side that cannot be undone, so a doubt reads as not firing."""
    out = ["STOP RULE of predict_1017a (a decision, not a prediction; on %s: EVERY arm loses the yearly ratio in at least %.0f%% of its decided units AND lowers days beyond day 180 by less than %.0f%%):" % (", ".join(legs), 100 * STOP_LOSS, 100 * STOP_DAYS),
           "  arm   | units | decided | lost | loss share | days beyond 180 twin -> arm | lowered by | both conditions"]
    S = [u for u in units if u["sym"] in legs]
    absent = [s for s in legs if not any(u["sym"] == s for u in S)]
    pending = [m for m in (missing or []) if isinstance(m, tuple) and m and m[0] in legs]
    why = []
    for a in L.ARMS:
        U = [u for u in S if u["arm"] == a]
        w, lo, _ti = _wlt(U)
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        share = lo / float(w + lo) if w + lo else None
        red = (sb - sa) / sb if sb else 0.0
        loses, small = share is not None and share >= STOP_LOSS, red < STOP_DAYS
        if share is None:
            why.append("%s has no decided unit" % a)
        elif not loses:
            why.append("%s loses only %.1f%% of its decided units" % (a, 100 * share))
        if not small:
            why.append("%s lowers the days by %.1f%%" % (a, 100 * red))
        out.append("  %-5s | %5d | %7d | %4d | %10s | %12.0f -> %-9.0f | %9.1f%% | %s" % (a, len(U), w + lo, lo, ("%.1f%%" % (100 * share)) if share is not None else "-", sb, sa, 100 * red, "yes" if loses and small else "no"))
    if absent or pending:
        out.append("  NOT EVALUABLE: %s" % "; ".join(([("no unit yet on %s" % ", ".join(absent))] if absent else []) + ([("%d documents of %s are still missing" % (len(pending), ", ".join(legs)))] if pending else [])))
    elif why:
        out.append("  DOES NOT FIRE: %s" % "; ".join(why))
    else:
        out.append("  FIRES: every arm loses at least %.0f%% of its decided units and lowers the days by less than %.0f%% on %s; the six remaining legs are replication only and may be cut" % (100 * STOP_LOSS, 100 * STOP_DAYS, ", ".join(legs)))
    return out


def score_lever(units: list, missing: list) -> list:
    """predict_1017b as lines, HIT or MISS with the number, one claim at a time (the lever family: tp70 and st130)."""
    L_ = []
    by = {a: [u for u in units if u["arm"] == a] for a in L.ARMS}
    nan = float("nan")

    def line(ok, item, arm, text):
        L_.append("%s %s %-5s %s" % ("HIT " if ok else "MISS", item, arm, text))
    ch = sum(1 for u in units if u["changed"])
    sh = ch / float(len(units)) if units else nan
    line(sh == sh and sh >= LEV_FIRE, "(1)", "all", "the path fires: %d of %d lever documents differ from their base (%s; hit: at least %.0f%%); %d documents missing" % (ch, len(units), ("%.1f%%" % (100 * sh)) if sh == sh else "-", 100 * LEV_FIRE, len(missing)))
    for a in L.ARMS:
        U = by[a]
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        red = (sb - sa) / sb if sb else nan
        line(red == red and red >= LEV_STUCK[a], "(2)", a, "days beyond day 180, twin -> arm: %.0f -> %.0f, %s lower (hit: at least %.0f%% lower)" % (sb, sa, ("%.1f%%" % (100 * red)) if red == red else "nan", 100 * LEV_STUCK[a]))
    for a in L.ARMS:
        U = by[a]
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        yb, ya = sum(u["par"]["n365"] for u in U), sum(u["low"]["n365"] for u in U)
        k1, k2 = (sa / sb) if sb else nan, (ya / yb) if yb else nan
        line(k1 == k1 and k2 == k2 and k1 >= LEV_KEEP and k2 >= LEV_KEEP, "(3)", a, "not a cure: keeps %s of the twin's days beyond day 180 and %s of its year-long baskets (%d -> %d) (hit: at least %.0f%% of both)" % (
            ("%.1f%%" % (100 * k1)) if k1 == k1 else "-", ("%.1f%%" % (100 * k2)) if k2 == k2 else "-", yb, ya, 100 * LEV_KEEP))
    for a in L.ARMS:
        E = [u for u in by[a] if u["m_par"]["income"] > 0]
        w, lo, _ti = _wlt(E)
        se = L._share(w, lo)
        line(se == se and se < LEV_WIN_EARN[a], "(4)", a, "where the twin earns: wins %d, loses %d of %d units, %s of the decided (hit: fewer than %.0f%%)" % (w, lo, len(E), ("%.1f%%" % (100 * se)) if se == se else "-", 100 * LEV_WIN_EARN[a]))
        w2, lo2, _t2 = _wlt(by[a])
        sa_ = L._share(w2, lo2)
        line(sa_ == sa_ and sa_ <= LEV_WIN_ALL, "(4)", a, "all units: wins %d, loses %d of %d, %s of the decided (hit: at most %.0f%%)" % (w2, lo2, len(by[a]), ("%.1f%%" % (100 * sa_)) if sa_ == sa_ else "-", 100 * LEV_WIN_ALL))
    for a in L.ARMS:
        S = [u for u in by[a] if _has_split(u)]
        dc = sum(u["m_low"]["closed"] - u["m_par"]["closed"] for u in S)
        line(bool(S) and dc < 0, "(5)", a, "the change of the closed part summed over %d units: %+.0f (hit: negative)" % (len(S), dc))
    for a in L.ARMS:
        tr = _q([u["trades_ratio"] for u in by[a]], 0.5)
        lo_b, hi_b = LEV_TRADES[a]
        good = tr is not None and (lo_b is None or tr >= lo_b) and (hi_b is None or tr <= hi_b)
        line(good, "(6)", a, "median trades ratio %s (hit: %s)" % (("%.3f" % tr) if tr is not None else "-", ("at least %.2f" % lo_b) if lo_b is not None else ("at most %.2f" % hi_b)))
    for a in L.ARMS:
        fl = _q([u["floor_ratio"] for u in by[a]], 0.5)
        lo_b, hi_b = LEV_FLOOR[a]
        line(fl is not None and lo_b <= fl <= hi_b, "(7)", a, "median floor ratio %s (hit: between %.2f and %.2f)" % (("x%.3f" % fl) if fl is not None else "-", lo_b, hi_b))
    wall = ((max(u["mtime"] for u in units) - min(u["mtime"] for u in units) + min(u["seconds"] for u in units)) / 3600.0) if units else 0.0
    work = sum(u["seconds"] for u in units) / 3600.0
    line(wall <= LEV_HOURS, "(8)", "all", "cost: %d documents, %.2f worker-hours, wall time about %.2f h (first to last file plus the shortest run; hit: at most %.0f h)" % (len(units), work, wall, LEV_HOURS))
    so = {a: sum(1 for u in by[a] if u["stop_low"] and not u["stop_par"]) for a in L.ARMS}
    L_.append("INFO  new stop-outs (the arm stopped out, the twin did not; the clause is empty: the history driver has no stop-out): %s" % ", ".join("%s %d" % (a, so[a]) for a in L.ARMS))
    return L_


def build_report(units: list, missing: list, skipped: list, legs: list, with_units: bool = False) -> list:
    """The whole report of the lot or the lever family: the instrument's own lines (head, tables, windows, legs, the split, for the lot family the skipped pairs) with the readings of this module between them and the
    scorecard of the prediction of the family (predict_1017a for the lot arms, predict_1017b for the levers)."""
    if L.FAMILY not in ("lot", "lever"):
        raise ValueError("a family of arms is not switched on (t594_lever_paired.use_family('lot') or ('lever'))")
    out = list(L.header(legs=", ".join(legs)))
    out.append("BASIS: %d units against ceiling-15 twins (today's core), %d against the f_ parents of the pool" % (sum(1 for u in units if u["basis"] == "twin"), sum(1 for u in units if u["basis"] == "parent")))
    for part in (L.table(units), [TABLE_NOTE], L.episode_lines(units), L.window_lines(units), L.leg_lines(units), L.split_lines(units), leg_money_lines(units), profit_lines(units), sign_lines(units), median_lines(units), cell_lines(units), candidate_lines(units), episode_lines(units), concentration_lines(units), common_lines(units), tie_lines(units),
                 versus_lines(units), floor_lines(units)) + ((L.skip_lines(skipped), L.score_lot(units, missing, skipped), stop_rule_lines(units, missing)) if L.FAMILY == "lot" else (score_lever(units, missing),)):
        out.extend(part)
    if with_units:
        out.extend(L.unit_lines(units))
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--family", choices=("lot", "lever"), default="lot", help="lot = T-434 (lc4 lt7 ls2 lc2, predict_1017a); lever = T-595 (tp70 st130, predict_1017b)")
    ap.add_argument("--legs", default="GBPCHF,GBPCAD,GBPNZD")
    ap.add_argument("--units", action="store_true", help="append one line per unit")
    ap.add_argument("--self-test", action="store_true")
    return ap


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    check(_q([], 0.5) is None and _q([None], 0.5) is None and _q([3.0, 1.0, 2.0], 0.5) == 2.0 and _q([4.0, 1.0, 3.0, 2.0], 0.5) == 2.5 and _q([5.0], 0.9) == 5.0, "median")
    fl = [0.5, 1.0, 1.0, 2.0, 3.0]
    check(abs(_q(fl, 0.10) - 0.7) < 1e-12 and _q(fl, 0.25) == 1.0 and _q(fl, 0.50) == 1.0 and _q(fl, 0.75) == 2.0 and abs(_q(fl, 0.90) - 2.6) < 1e-12 and _q(fl, 0.0) == 0.5 and _q(fl, 1.0) == 3.0, "quantiles")
    check(_f0(None) == "-" and _f0(0.4) == "0" and _f0(-0.4) == "0" and _f0(-0.6) == "-1" and _f0(12.4) == "12" and _f0(-12.6) == "-13" and _f0(0.0) == "0", "rounding")
    check(sign_p(0, 0) == 1.0 and sign_p(1, 2) == 1.0 and abs(sign_p(0, 5) - 0.0625) < 1e-12 and abs(sign_p(5, 5) - 0.0625) < 1e-12 and abs(sign_p(1, 6) - 0.21875) < 1e-12 and sign_p(3, 6) == 1.0 and abs(sign_p(2, 10) - 0.109375) < 1e-12, "sign test")
    fam0 = L.FAMILY
    try:
        L.use_family("lot")

        def sp(closed, terminal):
            return {"income": closed + terminal, "floor": 50.0, "yearly": 0.5, "trades": 10, "closed": closed, "terminal": terminal}

        def mk(arm, sym, era, parent, verdict, ip, il, yp=0.5, yl=0.5, closed=None, floor=1.0, mfl=50.0, mfp=50.0, split=True):
            """closed = ((par closed, par terminal), (low closed, low terminal)) or None: then the documents carry income only."""
            if closed is not None:
                m_par, m_low = sp(*closed[0]), sp(*closed[1])
            else:
                m_par, m_low = {"income": ip, "floor": mfp, "yearly": yp, "trades": 10}, {"income": il, "floor": mfl, "yearly": yl, "trades": 10}
            m_par.update(yearly=yp, floor=mfp)
            m_low.update(yearly=yl, floor=mfl)
            return {"sym": sym, "era": era, "name": "%s_%s" % (arm, parent[2:]), "parent": parent, "ceiling": arm, "arm": arm, "basis": "twin", "side_years": 14.0, "path": "x", "low": {"n365": 1, "n730": 0}, "par": {"n365": 1, "n730": 0},
                    "stuck": (100.0, 100.0), "churn": {"out": 0, "in": 0}, "blk365": ({}, {}), "blk730": ({}, {}), "m_low": m_low, "m_par": m_par, "verdict": verdict, "trades_ratio": 1.0, "floor_ratio": floor,
                    "seconds": 3600.0, "mtime": 1000.0, "changed": True, "stop_low": False, "stop_par": False}
        # five lc4 units: two whose twin earns, three whose twin loses (the twin with income 0 loses); incomes = closed + end mark
        u1 = mk("lc4", "S1", "early", "f_a", "win", 100.0, 130.0, 0.5, 0.7, closed=((80.0, 20.0), (95.0, 35.0)), floor=1.2)         # d income +30 = closed +15, end mark +15; d yearly +0.2
        u2 = mk("lc4", "S1", "mid", "f_a", "loss", 50.0, 10.0, 0.4, 0.1, closed=((40.0, 10.0), (20.0, -10.0)), floor=1.8)           # -40 = -20, -20; -0.3
        u3 = mk("lc4", "S2", "early", "f_b", "win", -200.0, -150.0, -0.2, -0.1, closed=((-50.0, -150.0), (-45.0, -105.0)), floor=0.9)  # +50 = +5, +45; +0.1
        u4 = mk("lc4", "S2", "mid", "f_b", "tie", -10.0, -14.0, -0.05, -0.06, closed=((-10.0, 0.0), (-11.0, -3.0)), floor=1.0)        # -4 = -1, -3; -0.01
        u5 = mk("lc4", "S2", "mid", "f_c", "loss", 0.0, -20.0, 0.0, -0.1, closed=((0.0, 0.0), (-8.0, -12.0)), floor=2.0)              # -20 = -8, -12; -0.1
        LCU = [u1, u2, u3, u4, u5]
        pl = profit_lines(LCU)
        check(pl[0].startswith("TWINS THAT EARN APART (") and len(pl) == 4, pl)
        check(pl[2].split() == ["lc4", "|", "earns", "|", "2", "|", "1", "/", "1", "/", "0", "|", "-10", "|", "-5", "|", "-5", "|", "0", "|", "x1.50", "|", "-5"], pl[2])       # sums -10 = 30 - 40; closed -5; end mark -5; median floor (1.2 + 1.8) / 2; median d income (30 - 40) / 2
        check(pl[3].split() == ["lc4", "|", "loses", "|", "3", "|", "1", "/", "1", "/", "1", "|", "26", "|", "-4", "|", "30", "|", "0", "|", "x1.00", "|", "-4"], pl[3])        # 50 - 4 - 20; 5 - 1 - 8; 45 - 3 - 12; floors 0.9 1.0 2.0; incomes 50 -4 -20
        # a unit without the split: counted apart, its income still in the sum
        nos = mk("lt7", "S1", "early", "f_a", "win", -50.0, -40.0, floor=0.8)
        pn = profit_lines([nos])
        check(pn[2].split() == ["lt7", "|", "loses", "|", "1", "|", "1", "/", "0", "/", "0", "|", "10", "|", "0", "|", "0", "|", "1", "|", "x0.80", "|", "10"] and len(pn) == 3, pn)
        part = mk("lt7", "S1", "mid", "f_b", "loss", -30.0, -34.0, floor=1.1)
        part["m_low"].update(closed=-30.0, terminal=-4.0)                                                 # the arm's document carries the split, its twin's does not: left out of the split sums and counted
        pq = profit_lines([nos, part])
        check(pq[2].split() == ["lt7", "|", "loses", "|", "2", "|", "1", "/", "1", "/", "0", "|", "6", "|", "0", "|", "0", "|", "2", "|", "x0.95", "|", "3"], pq)
        # the sign classes: seven lc4 units (twin income -> arm income, verdict)
        def sg(ip, il, v):
            return mk("lc4", "S1", "early", "f_s", v, ip, il)
        SU = [sg(100.0, 130.0, "win"), sg(50.0, 40.0, "win"), sg(-100.0, -150.0, "win"), sg(-100.0, -50.0, "win"), sg(-10.0, 20.0, "win"), sg(30.0, -5.0, "loss"), sg(0.0, 0.0, "tie")]
        sl = sign_lines(SU)
        check(sl[0].startswith("RATIO BY THE SIGN OF THE INCOMES (twin | arm:") and len(sl) == 6, sl)
        check(sl[2].split() == ["lc4", "|", "++", "|", "2", "|", "2", "/", "0", "/", "0", "|", "1", "|", "20"], sl[2])                      # a1 +30 and a2 -10: the win of a2 comes with a lower income
        check(sl[3].split() == ["lc4", "|", "--", "|", "3", "|", "2", "/", "0", "/", "1", "|", "1", "|", "0"], sl[3])                       # a3 -50 (dilution), a4 +50, a7 0 (a twin at zero loses)
        check(sl[4].split() == ["lc4", "|", "-+", "|", "1", "|", "1", "/", "0", "/", "0", "|", "0", "|", "30"], sl[4])
        check(sl[5].split() == ["lc4", "|", "+-", "|", "1", "|", "0", "/", "1", "/", "0", "|", "0", "|", "-35"], sl[5])
        check(sign_lines([])[2:] == [] and sum(int(x.split("|")[2]) for x in sl[2:]) == len(SU), "the four classes partition the units")
        z = [sg(0.0, 5.0, "win"), sg(5.0, 0.0, "loss"), sg(0.0, 0.0, "tie"), sg(5.0, 5.0, "tie")]                                          # zero is not an income: a twin at zero loses, an arm at zero loses
        cz = {x.split()[2]: int(x.split("|")[2]) for x in sign_lines(z)[2:]}
        check(cz == {"-+": 1, "+-": 1, "--": 1, "++": 1}, cz)
        lm = leg_money_lines(LCU + [nos])
        check(lm[0].startswith("LEG MONEY (per leg and arm, both windows;") and len(lm) == 5, lm)
        # S1: u1 (+30 = +15 + 15, win, x1.2) and u2 (-40 = -20 - 20, loss, x1.8) and the unit without a split (lt7); S2: u3 (+50 = +5 + 45, win, x0.9), u4 (-4 = -1 - 3, tie, x1.0), u5 (-20 = -8 - 12, loss, x2.0)
        check(lm[2].split() == ["S1", "|", "lc4", "|", "2", "|", "-10", "|", "-5", "|", "-5", "|", "1", "/", "1", "/", "0", "|", "x1.50"], lm[2])
        check(lm[3].split() == ["S1", "|", "lt7", "|", "1", "|", "10", "|", "0", "|", "0", "|", "1", "/", "0", "/", "0", "|", "x0.80"], lm[3])
        check(lm[4].split() == ["S2", "|", "lc4", "|", "3", "|", "26", "|", "-4", "|", "30", "|", "1", "/", "1", "/", "1", "|", "x1.00"], lm[4])
        check(leg_money_lines([])[2:] == [], "no units")
        ml = median_lines(LCU)
        check(ml[0] == "PER-UNIT MEDIANS (the arm minus the twin):" and ml[2].split() == ["lc4", "|", "5", "|", "-4", "|", "-1", "|", "-3", "|", "-0.010", "|", "2", "of", "5"] and len(ml) == 3, ml)
        # d income 30 -40 50 -4 -20 -> -4; closed 15 -20 5 -1 -8 -> -1; end mark 15 -20 45 -3 -12 -> -3; d yearly 0.2 -0.3 0.1 -0.01 -0.1 -> -0.01; higher in 2 (u1, u3)
        check(median_lines([nos])[2].split() == ["lt7", "|", "1", "|", "10", "|", "-", "|", "-", "|", "+0.000", "|", "0", "of", "1"], median_lines([nos]))
        # the cells: (S1 early) w3 l1 t1 -> won; (S1 mid) w1 l3 -> lost; (S2 early) w2 l2 -> tied; (S2 mid) w3 l0 -> three decided, not counted
        cells = ([mk("lc4", "S1", "early", "f_%d" % i, v, 0, 0) for i, v in enumerate(("win", "win", "win", "loss", "tie"))] + [mk("lc4", "S1", "mid", "f_%d" % i, v, 0, 0) for i, v in enumerate(("loss", "loss", "loss", "win"))]
                 + [mk("lc4", "S2", "early", "f_%d" % i, v, 0, 0) for i, v in enumerate(("win", "win", "loss", "loss"))] + [mk("lc4", "S2", "mid", "f_%d" % i, v, 0, 0) for i, v in enumerate(("win", "win", "win"))])
        cl = cell_lines(cells)
        check(cl[0].startswith("CELL MAJORITIES (cells = leg x window with at least 4 decided units") and cl[2].split() == ["lc4", "|", "3", "|", "1", "|", "1", "|", "1", "|", "1.000"] and len(cl) == 3, cl)
        ct = [mk("lc4", "S%d" % k, "early", "f_%d" % i, "win", 0, 0) for k in (1, 2, 3) for i in range(4)] + [mk("lc4", "S4", "early", "f_%d" % i, v, 0, 0) for i, v in enumerate(("win", "win", "loss", "loss"))]
        check(cell_lines(ct)[2].split() == ["lc4", "|", "4", "|", "3", "|", "0", "|", "1", "|", "0.250"], cell_lines(ct))                      # three won cells and a tied one: the test runs over the three, p = 2 / 8
        cw = [mk("lc4", "S1", "early", "f_%d" % i, "win", 0, 0) for i in range(5)] + [mk("lc4", "S1", "mid", "f_%d" % i, "win", 0, 0) for i in range(5)]
        check(cell_lines(cw)[2].split() == ["lc4", "|", "2", "|", "2", "|", "0", "|", "0", "|", "0.500"], cell_lines(cw))                      # 2 cells won, none lost: p = 2 * 0.25
        check(cell_lines([mk("lc4", "S1", "early", "f_%d" % i, "tie", 0, 0) for i in range(5)])[2].split() == ["lc4", "|", "0", "|", "0", "|", "0", "|", "0", "|", "-"], "no decided units, no cell")
        # the candidates: both windows of f_a won, f_b lost both, f_c split, f_d a tie in one, f_e one window only
        cd = ([mk("lc4", "S1", e, "f_a", "win", 0, 0) for e in ("early", "mid")] + [mk("lc4", "S1", e, "f_b", "loss", 0, 0) for e in ("early", "mid")] + [mk("lc4", "S1", "early", "f_c", "win", 0, 0), mk("lc4", "S1", "mid", "f_c", "loss", 0, 0)]
              + [mk("lc4", "S1", "early", "f_d", "tie", 0, 0), mk("lc4", "S1", "mid", "f_d", "win", 0, 0)] + [mk("lc4", "S1", "early", "f_e", "win", 0, 0)] + [mk("lc4", "S2", e, "f_a", "win", 0, 0) for e in ("early", "mid")]
              + [mk("lc4", "S1", "early", "f_g", "tie", 0, 0), mk("lc4", "S1", "mid", "f_g", "loss", 0, 0)])
        cdl = candidate_lines(cd)
        check(cdl[2].split() == ["lc4", "|", "7", "|", "2", "|", "1", "|", "1", "|", "2", "|", "1"] and len(cdl) == 3, cdl)                       # seven candidates (f_a on S1 and on S2 are different ones); a tie in one window counts as a tie whatever the other is
        # the episode: one lc4 unit with blocks X = (2012, 1) [arm 2, twin 1] and Y = (2015, 1) [arm 6, twin 2]; every resample of the two blocks is XX 2.0, XY or YX 8/3, YY 3.0, so the interval is [2.00, 3.00]
        eu = mk("lc4", "S1", "early", "f_e", "win", 0, 0)
        eu["blk365"] = ({(2012, 1): 2, (2015, 1): 6}, {(2012, 1): 1, (2015, 1): 2})
        eu["blk730"] = ({(2012, 1): 1, (2015, 1): 4}, {(2012, 1): 1, (2015, 1): 1})                 # two-year: X [1, 1], Y [4, 1]: all 5/2 = 2.50 [1.00, 4.00], without the episode 1.00
        wo = _without_years([eu], EPISODE_YEARS)[0]
        check(wo["blk365"] == ({(2012, 1): 2}, {(2012, 1): 1}) and wo["blk730"] == ({(2012, 1): 1}, {(2012, 1): 1}) and eu["blk365"][0] == {(2012, 1): 2, (2015, 1): 6} and _without_years([eu], (2012,))[0]["blk365"] == ({(2015, 1): 6}, {(2015, 1): 2}), "the episode is cut out of the copies only")
        el2 = episode_lines([eu])
        check(el2[0].startswith("THE EPISODE OF 2015-2016 (arm's long baskets over the twin's") and len(el2) == 4, el2)
        yl, tl = el2[2].split("|"), el2[3].split("|")
        check(yl[0].split() == ["lc4"] and yl[1].split() == ["year-long"] and yl[2].split() == ["2.67", "[", "2.00,", "3.00]", "over", "2", "blocks"] and yl[3].split() == ["2.00", "[", "2.00,", "2.00]", "over", "1", "blocks"] and yl[4].strip() == "67%", yl)
        check(tl[1].split() == ["two-year"] and tl[2].split() == ["2.50", "[", "1.00,", "4.00]", "over", "2", "blocks"] and tl[3].split() == ["1.00", "[", "1.00,", "1.00]", "over", "1", "blocks"] and tl[4].strip() == "50%", tl)
        check(episode_lines([])[2:] == [] and len(episode_lines([mk("lc4", "S1", "early", "f_z", "win", 0, 0)])) == 4 and episode_lines([mk("lc4", "S1", "early", "f_z", "win", 0, 0)])[2].split("|")[4].strip() == "-", "no units, no baskets")
        check(episode_lines([eu], (2012,))[2].split("|")[3].split() == ["3.00", "[", "3.00,", "3.00]", "over", "1", "blocks"] and episode_lines([eu], (2012,))[0].startswith("THE EPISODE OF 2012-2012"), "another episode")
        # arm against arm: K1 lc2 .30 lc4 .50 lt7 .70, K2 lc2 .40 lc4 .60 lt7 .30, K3 lc2 .30 lc4 .30 lt7 .301 ; floors K1 40 80 60, K2 50 100 25, K3 40 40 40 ; incomes K1 10 20 40, K2 5 15 -5, K3 0 0 0
        def va(arm, parent, y, floor, inc):
            return mk(arm, "S1", "early", parent, "tie", 0, inc, 0.5, y, mfl=floor)
        vu = [va("lc2", "f_1", 0.30, 40.0, 10.0), va("lc4", "f_1", 0.50, 80.0, 20.0), va("lt7", "f_1", 0.70, 60.0, 40.0), va("lc2", "f_2", 0.40, 50.0, 5.0), va("lc4", "f_2", 0.60, 100.0, 15.0), va("lt7", "f_2", 0.30, 25.0, -5.0),
              va("lc2", "f_3", 0.30, 40.0, 0.0), va("lc4", "f_3", 0.30, 40.0, 0.0), va("lt7", "f_3", 0.301, 40.0, 0.0)]
        vl = versus_lines(vu)
        check(vl[0].startswith("ARM AGAINST ARM on the same candidate and window") and len(vl) == 4, vl)
        check(vl[2].split() == ["lc2", "->", "lc4", "|", "3", "|", "2", "/", "0", "/", "1", "|", "20", "|", "x2.00"], vl[2])                          # lc2 -> lc4: .30 -> .50 win, .40 -> .60 win, .30 -> .30 tie; d income (20 - 10) + (15 - 5) + 0; floors 80/40, 100/50, 40/40 -> median 2.0
        check(vl[3].split() == ["lc4", "->", "lt7", "|", "3", "|", "1", "/", "1", "/", "1", "|", "0", "|", "x0.75"], vl[3])                          # .50 -> .70 win, .60 -> .30 loss, .30 -> .301 tie; d income (40 - 20) + (-5 - 15) + 0; floors 60/80, 25/100, 40/40 -> median 0.75
        vu2 = vu + [mk("lc4", "S1", "mid", "f_1", "tie", 0, 99.0, 0.5, 0.9, mfl=10.0), mk("lc2", "S2", "early", "f_2", "tie", 0, 77.0, 0.5, 0.1, mfl=10.0)]
        check(versus_lines(vu2)[2:] == vl[2:], "units of another window or another leg are not paired")
        check(versus_lines(vu, (("lc2", "ls2"),))[2:] == [] and versus_lines([], VERSUS)[2:] == [], "a pair without common candidates prints nothing")
        # the floor quantiles
        fu = [mk("lc4", "S1", "early", "f_%d" % i, "win", 0, 0, floor=f) for i, f in enumerate(fl)] + [mk("lc4", "S1", "mid", "f_n", "win", 0, 0, floor=None)]                  # a unit without a floor ratio is left out
        fq = floor_lines(fu)
        check(fq[2].split() == ["lc4", "|", "5", "|", "x0.70", "|", "x1.00", "|", "x1.00", "|", "x2.00", "|", "x2.60", "|", "20.0%"] and len(fq) == 3, fq)
        # the whole report in the order of its sections (the instrument's own lines tested in t594_lever_paired)
        full = build_report(LCU + [nos], [], [{"name": "lc4_x", "arm": "lc4", "parent": "f_x", "why": "the lot ladder stays as the candidate's own", "sym": "S1"}], ["S1", "S2"], with_units=True)
        heads = ["T-434: THE PAIRED LOT-SHAPE COMPARISON", "ПРОИСХОЖДЕНИЕ:", "BASIS: 6 units against ceiling-15 twins", "arm   | units |", "NOTE (the table above, columns of the instrument)", "EPISODE BLOCKS", "BY WINDOW", "BY LEG", "CLOSED PART AND END MARK", "LEG MONEY", "TWINS THAT EARN APART", "RATIO BY THE SIGN OF THE INCOMES",
                 "PER-UNIT MEDIANS", "CELL MAJORITIES", "CANDIDATES OVER BOTH WINDOWS", "THE EPISODE OF 2015-2016", "HANG DAYS BY CANDIDATE", "COMMON CANDIDATES", "TIE BAND SENSITIVITY", "ARM AGAINST ARM", "FLOOR RATIO", "SKIPPED BEFORE THE RUN", "HIT  (1) lc4", "INFO", "STOP RULE of predict_1017a", "UNITS ("]
        pos = []
        for h in heads:
            at = [i for i, x in enumerate(full) if x.startswith(h)]
            check(len(at) >= 1, ("section missing", h))
            pos.append(at[0])
        check(pos == sorted(pos) and len(set(pos)) == len(pos), ("sections out of order", pos))
        check(full[-1].startswith("  S1") or full[-1].startswith("  S2"), full[-1])
        # the sections of the audit of 17.10
        check("in -- it is DILUTION by the floor, in ++ a gain in capital efficiency" in sign_lines([])[0] and TABLE_NOTE.startswith("NOTE (the table above, columns of the instrument): 'long baskets out / in' counts baskets of 180 days or more"), "the headers say what the columns mean")

        def cu(arm, parent, tw, ar, n365=(2, 1), il=0.0, v="win", era="early", closed=None):
            u = mk(arm, "S1", era, parent, v, 0.0, il, closed=closed)
            u["stuck"], u["par"], u["low"] = (float(ar), float(tw)), {"n365": n365[0], "n730": 0}, {"n365": n365[1], "n730": 0}
            return u
        # c1: all four arms; c2: lt7 skipped; c3: lt7 ran a document identical to lc4's (a dead-field difference); c4: all four distinct
        CU = ([cu("lc4", "f_c1", 100, 80, il=10.0, v="win"), cu("lt7", "f_c1", 100, 70, il=20.0), cu("ls2", "f_c1", 100, 104, il=-5.0, v="loss"), cu("lc2", "f_c1", 100, 90, il=5.0)]
              + [cu("lc4", "f_c2", 100, 10, il=500.0), cu("ls2", "f_c2", 100, 100), cu("lc2", "f_c2", 100, 100)]
              + [cu("lc4", "f_c3", 100, 60, il=7.0), cu("lt7", "f_c3", 100, 60, il=7.0), cu("ls2", "f_c3", 100, 100), cu("lc2", "f_c3", 100, 100)]
              + [cu("lc4", "f_c4", 100, 90, il=30.0, v="loss"), cu("lt7", "f_c4", 100, 80, il=40.0), cu("ls2", "f_c4", 100, 100, il=0.0, v="tie"), cu("lc2", "f_c4", 100, 94, il=15.0)])
        check(dup_keys(CU) == {("S1", "f_c3")} and dup_keys(CU[:3]) == set() and dup_keys([]) == set(), dup_keys(CU))
        check(dup_keys([cu("lc4", "f_p", 100, 60, il=7.0), cu("lt7", "f_p", 100, 50, il=7.0)]) == set() and dup_keys([cu("lc4", "f_p", 100, 60, il=7.0), cu("lt7", "f_p", 100, 60, il=8.0)]) == set()
              and dup_keys([cu("lc4", "f_p", 100, 60, il=7.0, era="early"), cu("lt7", "f_p", 100, 60, il=7.0, era="mid")]) == set(), "equal income but another hang, equal hang but another income, another window: no duplicate")
        cl2 = common_lines(CU)
        check(cl2[0].startswith("COMMON CANDIDATES (the arms on the same 2 candidates: every arm ran them and lt7 differs from lc4 there; 1 candidates where lt7 ran a document identical to lc4's are left out)") and len(cl2) == 6, cl2[0])
        check(cl2[2].split() == ["lc4", "|", "2", "|", "200", "->", "170", "-15%", "|", "4", "->", "2", "|", "40", "|", "0", "|", "0", "|", "1", "/", "1", "/", "0", "|", "x1.00"], cl2[2])
        check(cl2[3].split() == ["lt7", "|", "2", "|", "200", "->", "150", "-25%", "|", "4", "->", "2", "|", "60", "|", "0", "|", "0", "|", "2", "/", "0", "/", "0", "|", "x1.00"], cl2[3])
        check(cl2[4].split() == ["ls2", "|", "2", "|", "200", "->", "204", "+2%", "|", "4", "->", "2", "|", "-5", "|", "0", "|", "0", "|", "0", "/", "1", "/", "1", "|", "x1.00"], cl2[4])
        check(cl2[5].split() == ["lc2", "|", "2", "|", "200", "->", "184", "-8%", "|", "4", "->", "2", "|", "20", "|", "0", "|", "0", "|", "2", "/", "0", "/", "0", "|", "x1.00"], cl2[5])
        # the split columns of the common view come from the units that carry one
        cs = [dict(cu("lc4", "f_c1", 100, 80, closed=((50.0, 5.0), (60.0, 0.0)))), cu("lt7", "f_c1", 100, 70), cu("ls2", "f_c1", 100, 90), cu("lc2", "f_c1", 100, 90)]
        check(common_lines(cs)[2].split() == ["lc4", "|", "1", "|", "100", "->", "80", "-20%", "|", "2", "->", "1", "|", "5", "|", "10", "|", "-5", "|", "1", "/", "0", "/", "0", "|", "x1.00"], common_lines(cs)[2])
        # the hang days by candidate: c1 100 -> 40, c2 100 -> 90, c3 100 -> 100 (two windows each summed)
        HC = [cu("lc4", "f_h1", 100, 40, era="early"), cu("lc4", "f_h1", 0, 0, era="mid"), cu("lc4", "f_h2", 100, 90), cu("lc4", "f_h3", 100, 100)]
        hl = concentration_lines(HC)
        check(hl[0].startswith("HANG DAYS BY CANDIDATE (days beyond day 180, twin -> arm, per candidate") and len(hl) == 3, hl)
        check(hl[2].split("|")[0].split() == ["lc4"] and hl[2].split("|")[1].split() == ["3"] and hl[2].split("|")[2].split() == ["23.3%"] and hl[2].split("|")[3].split() == ["5.0%", "..", "35.0%"] and hl[2].split("|")[4].split() == ["85.7%"], hl[2])
        check(concentration_lines([cu("lc4", "f_h1", 100, 120)])[2].split("|")[4].strip() == "-" and concentration_lines([])[2:] == [], "no reduction, no share; no units, no rows")
        check(concentration_lines([cu("lc4", "f_h1", 100, 100), cu("lc4", "f_h2", 100, 100)])[2].split("|")[2].split() == ["0.0%"] and concentration_lines([cu("lc4", "f_h1", 100, 100), cu("lc4", "f_h2", 100, 100)])[2].split("|")[4].strip() == "-", "a zero reduction has no share")
        # the tie band: the project band against the 2% term alone, and the stored verdict check
        def tv(arm, yp, yl, v):
            return mk(arm, "S1", "early", "f_t", v, 0.0, 0.0, yp, yl)
        TV = [tv("lc4", 0.050, 0.054, "tie"), tv("lc4", 0.5, 0.55, "win"), tv("lc4", -0.05, -0.03, "win"), tv("lc4", 0.100, 0.096, "tie")]
        tl = tie_lines(TV)
        check(tl[0].startswith("TIE BAND SENSITIVITY (yearly ratio, arm against twin;") and len(tl) == 3 and tl[2].split() == ["lc4", "|", "4", "|", "2", "/", "0", "/", "2", "|", "3", "/", "1", "/", "0", "|", "2", "|", "0"], tl[2:])
        check(tie_lines([tv("lt7", 0.3, 0.3, "win")])[2].split() == ["lt7", "|", "1", "|", "0", "/", "0", "/", "1", "|", "0", "/", "0", "/", "1", "|", "0", "|", "1"], "a stored verdict that the project band does not give is counted")
        check(tie_lines([tv("lc4", -0.100, -0.099, "tie")])[2].split() == ["lc4", "|", "1", "|", "0", "/", "0", "/", "1", "|", "0", "/", "0", "/", "1", "|", "0", "|", "0"], "the 2% term uses the absolute ratio")
        nn = mk("lc4", "S1", "early", "f_n", "win", 0.0, 0.0, None, 0.2)
        check(tie_lines([nn])[2].split() == ["lc4", "|", "1", "|", "0", "/", "0", "/", "0", "|", "0", "/", "0", "/", "0", "|", "0", "|", "1"] and tie_lines([])[2:] == [], "a missing ratio has no verdict")
        nan = float("nan")
        check(_tie_verdict(nan, 0.2, 0.02, 0.005) is None and _tie_verdict(0.2, nan, 0.02, 0.005) is None and _tie_verdict(None, 0.2, 0.02, 0.005) is None and _tie_verdict(0.2, None, 0.02, 0.005) is None
              and _tie_verdict(0.2, 0.3, 0.02, 0.005) == "win" and _tie_verdict(0.3, 0.2, 0.02, 0.005) == "loss" and _tie_verdict(0.2, 0.2, 0.02, 0.005) == "tie", "a NaN or missing ratio has no verdict, a number has one")
        # the STOP RULE of predict_1017a: on GBPCHF, GBPCAD, GBPNZD every arm loses the ratio in at least 75% of its decided units AND lowers the days beyond day 180 by less than 8%
        def su(arm, sym, parent, v, tw=100, ar=95):
            u = mk(arm, sym, "early", parent, v, 0.0, 0.0)
            u["stuck"] = (float(ar), float(tw))
            return u

        def stop_units(verdicts=("loss", "loss", "loss", "win"), tw=100, ar=95, arms=L.LOT_ARMS, legs=STOP_LEGS):
            return [su(a, s, "f_%s%d" % (s, i), v, tw, ar) for a in arms for s in legs for i, v in enumerate(verdicts)]
        SR = stop_rule_lines(stop_units())
        check(SR[0].startswith("STOP RULE of predict_1017a (a decision, not a prediction; on GBPCHF, GBPCAD, GBPNZD: EVERY arm loses the yearly ratio in at least 75% of its decided units AND lowers days beyond day 180 by less than 8%)") and len(SR) == 7, SR)
        check(SR[2].split() == ["lc4", "|", "12", "|", "12", "|", "9", "|", "75.0%", "|", "1200", "->", "1140", "|", "5.0%", "|", "yes"] and all(x.split()[-1] == "yes" for x in SR[2:6]), SR[2:6])
        check(SR[6].startswith("  FIRES: every arm loses at least 75% of its decided units and lowers the days by less than 8% on GBPCHF, GBPCAD, GBPNZD;"), SR[6])
        # 75% passes (at least), a tie is not a decided unit, 8% itself does not pass (less than), a rise is less, a twin without days has nothing to lower
        check(stop_rule_lines(stop_units(("loss", "loss", "loss", "win", "tie", "tie", "tie", "tie")))[-1].startswith("  FIRES"), "ties are not decided units")
        sr_half = stop_rule_lines(stop_units(("loss", "loss", "win", "win"), arms=("lc4",)) + stop_units(arms=("lt7", "ls2", "lc2")))
        check(sr_half[-1] == "  DOES NOT FIRE: lc4 loses only 50.0% of its decided units" and sr_half[2].split()[-1] == "no" and sr_half[3].split()[-1] == "yes", sr_half)
        check(stop_rule_lines(stop_units(ar=92))[-1] == "  DOES NOT FIRE: lc4 lowers the days by 8.0%; lt7 lowers the days by 8.0%; ls2 lowers the days by 8.0%; lc2 lowers the days by 8.0%", "the boundary of 8% does not pass")
        check(stop_rule_lines(stop_units(ar=93))[-1].startswith("  FIRES") and stop_rule_lines(stop_units(ar=108))[-1].startswith("  FIRES") and stop_rule_lines(stop_units(tw=0, ar=0))[-1].startswith("  FIRES"), "a smaller drop, a rise and a twin without days pass")
        # only the three legs count; a leg of the three without units, documents still missing on them, an arm without a decided unit
        sr_far = [su("lc4", "EURCAD", "f_x%d" % i, "win", 100, 10) for i in range(20)]
        check(stop_rule_lines(stop_units() + sr_far)[2:] == SR[2:], "units of another leg are not read")
        sr_two = stop_rule_lines([u for u in stop_units() if u["sym"] != "GBPNZD"])
        check(sr_two[-1] == "  NOT EVALUABLE: no unit yet on GBPNZD" and not any(x.startswith("  FIRES") or x.startswith("  DOES NOT FIRE") for x in sr_two), sr_two)
        sr_pend = stop_rule_lines(stop_units(), [("GBPNZD", "early", "lc4_x", "f_x"), ("EURCAD", "mid", "lc4_y", "f_y"), 7])
        check(sr_pend[-1] == "  NOT EVALUABLE: 1 documents of GBPCHF, GBPCAD, GBPNZD are still missing", sr_pend[-1])
        check(stop_rule_lines(stop_units(), [("EURCAD", "mid", "lc4_y", "f_y")])[-1].startswith("  FIRES"), "a missing document of another leg does not matter")
        check(stop_rule_lines([u for u in stop_units() if u["sym"] != "GBPNZD"], [("GBPCAD", "mid", "lc4_z", "f_z")])[-1] == "  NOT EVALUABLE: no unit yet on GBPNZD; 1 documents of GBPCHF, GBPCAD, GBPNZD are still missing", "both reasons are named")
        sr_nols2 = stop_rule_lines(stop_units(arms=("lc4", "lt7", "lc2")))
        check(sr_nols2[-1] == "  DOES NOT FIRE: ls2 has no decided unit" and sr_nols2[4].split() == ["ls2", "|", "0", "|", "0", "|", "0", "|", "-", "|", "0", "->", "0", "|", "0.0%", "|", "no"], sr_nols2)
        sr_empty = stop_rule_lines([])
        check(sr_empty[-1] == "  NOT EVALUABLE: no unit yet on GBPCHF, GBPCAD, GBPNZD" and len(sr_empty) == 7, sr_empty)
        check(stop_rule_lines(stop_units(("win",), arms=("lc4",), legs=("GBPCHF",)))[2].split()[:9] == ["lc4", "|", "1", "|", "1", "|", "0", "|", "0.0%"] and stop_rule_lines(stop_units(("loss",), arms=("lc4",), legs=("GBPCHF",)))[2].split()[:9] == ["lc4", "|", "1", "|", "1", "|", "1", "|", "100.0%"], "one decided unit is a decided unit")
        rep_stop = build_report(stop_units(), [("GBPNZD", "early", "lc4_x", "f_x")], [], list(STOP_LEGS))
        check("  NOT EVALUABLE: 1 documents of GBPCHF, GBPCAD, GBPNZD are still missing" in rep_stop and sum(1 for x in rep_stop if x.startswith("STOP RULE of predict_1017a")) == 1, "the report passes the missing documents to the stop rule")
        # the LEVER family (predict_1017b): tp70 and st130
        L.use_family("lever")

        def lv(arm, ip, il, v, closed=None, stuck=(100.0, 100.0), n365=(1, 1), trades=1.0, floor=1.0, changed=True, sec=3600.0, stop=False, mtime=1000.0):
            u = mk(arm, "S1", "early", "f_l", v, ip, il, closed=closed, floor=floor)
            u["stuck"], u["low"], u["par"] = stuck, {"n365": n365[0], "n730": 0}, {"n365": n365[1], "n730": 0}
            u["trades_ratio"], u["changed"], u["seconds"], u["stop_low"], u["mtime"] = trades, changed, sec, stop, mtime
            return u
        TP = [lv("tp70", 100.0, 120.0, "win", closed=((80.0, 20.0), (95.0, 25.0)), stuck=(97.0, 100.0), trades=1.3),
              lv("tp70", 50.0, 40.0, "loss", closed=((40.0, 10.0), (30.0, 10.0)), stuck=(97.0, 100.0), trades=1.3),
              lv("tp70", 70.0, 60.0, "loss", closed=((50.0, 20.0), (40.0, 20.0)), stuck=(97.0, 100.0), trades=1.3),
              lv("tp70", -100.0, -80.0, "win", closed=((-60.0, -40.0), (-70.0, -10.0)), stuck=(97.0, 100.0), trades=1.3),
              lv("tp70", -10.0, -10.0, "tie", closed=((-5.0, -5.0), (-5.0, -5.0)), stuck=(97.0, 100.0), trades=1.3, changed=False)]
        ST = [lv("st130", 100.0, 110.0, "win", closed=((80.0, 20.0), (90.0, 20.0)), stuck=(95.0, 100.0), trades=1.1, floor=0.85),
              lv("st130", 60.0, 70.0, "win", closed=((50.0, 10.0), (60.0, 10.0)), stuck=(95.0, 100.0), trades=1.1, floor=0.85),
              lv("st130", -50.0, -60.0, "loss", closed=((-30.0, -20.0), (-40.0, -20.0)), stuck=(95.0, 100.0), trades=1.1, floor=0.85),
              lv("st130", -20.0, -30.0, "loss", closed=((-10.0, -10.0), (-20.0, -10.0)), stuck=(95.0, 100.0), trades=1.1, floor=0.85)]
        sv = score_lever(TP + ST, [])
        check(len(sv) == 17 and sv[-1].startswith("INFO  new stop-outs (the arm stopped out, the twin did not; the clause is empty:") and sv[-1].endswith("tp70 0, st130 0"), sv[-1])
        want = [False,                                   # (1) 8 of 9 differ = 88.9%
                True, False,                             # (2) tp70 exactly 3% lower, st130 5%
                True, True,                              # (3) keeps 97% and 95%
                True, True, False, True,                 # (4) tp70 earns 1 of 3 = 33.3% (< 40%), all 2 of 4 = 50% (<= 55%); st130 earns 2 of 2 = 100%, all 2 of 4 = 50%
                True, False,                             # (5) closed change tp70 -15; st130 +10 + 10 - 10 - 10 = 0 (zero is not negative)
                True, True,                              # (6) trades tp70 1.3 exactly, st130 1.1 exactly
                True, True,                              # (7) floors 1.0 and x0.85 (inclusive)
                True]                                    # (8) 1 h
        check(len(want) == 16 and [x.startswith("HIT ") for x in sv[:16]] == want, [x[:48] for x in sv[:16]])
        check(sv[0] == "MISS (1) all   the path fires: 8 of 9 lever documents differ from their base (88.9%; hit: at least 95%); 0 documents missing", sv[0])
        check(sv[1] == "HIT  (2) tp70  days beyond day 180, twin -> arm: 500 -> 485, 3.0% lower (hit: at least 3% lower)" and sv[2] == "MISS (2) st130 days beyond day 180, twin -> arm: 400 -> 380, 5.0% lower (hit: at least 6% lower)", (sv[1], sv[2]))
        check(sv[5] == "HIT  (4) tp70  where the twin earns: wins 1, loses 2 of 3 units, 33.3% of the decided (hit: fewer than 40%)" and sv[7] == "MISS (4) st130 where the twin earns: wins 2, loses 0 of 2 units, 100.0% of the decided (hit: fewer than 50%)", (sv[5], sv[7]))
        check(sv[9] == "HIT  (5) tp70  the change of the closed part summed over 5 units: -15 (hit: negative)", sv[9])
        check(sv[14] == "HIT  (7) st130 median floor ratio x0.850 (hit: between 0.85 and 1.05)" and sv[15] == "HIT  (8) all   cost: 9 documents, 9.00 worker-hours, wall time about 1.00 h (first to last file plus the shortest run; hit: at most 12 h)", (sv[14], sv[15]))
        # the limits of every threshold of predict_1017b from both sides
        def hv(us, idx):
            return score_lever(us, [])[idx].startswith("HIT ")
        check(hv([lv("tp70", 0.0, 0.0, "tie", stuck=(96.9, 100.0))] , 1) and not hv([lv("tp70", 0.0, 0.0, "tie", stuck=(97.5, 100.0))], 1) and hv([lv("st130", 0.0, 0.0, "tie", stuck=(94.0, 100.0))], 2) and not hv([lv("st130", 0.0, 0.0, "tie", stuck=(94.5, 100.0))], 2), "(2) limits")
        check(hv([lv("tp70", 0.0, 0.0, "tie", stuck=(60.0, 100.0), n365=(3, 5))], 3) and not hv([lv("tp70", 0.0, 0.0, "tie", stuck=(59.0, 100.0), n365=(3, 5))], 3) and not hv([lv("tp70", 0.0, 0.0, "tie", stuck=(60.0, 100.0), n365=(2, 5))], 3), "(3) keeps at least 60% of both")
        e = lambda w, l: [lv("tp70", 10.0, 10.0, "win") for _ in range(w)] + [lv("tp70", 10.0, 10.0, "loss") for _ in range(l)]                              # noqa: E731
        check(hv(e(39, 61), 5) and not hv(e(40, 60), 5) and hv(e(11, 9), 6) and not hv(e(12, 8), 6), "(4) tp70: fewer than 40% where the twin earns, at most 55% on all")
        e2 = lambda w, l: [lv("st130", 10.0, 10.0, "win") for _ in range(w)] + [lv("st130", 10.0, 10.0, "loss") for _ in range(l)]                              # noqa: E731
        check(hv(e2(49, 51), 7) and not hv(e2(50, 50), 7) and hv(e2(11, 9), 8) and not hv(e2(12, 8), 8), "(4) st130: fewer than 50% where the twin earns, at most 55% on all")
        check(hv([lv("tp70", 0.0, 0.0, "tie", closed=((0.0, 0.0), (-1.0, 1.0)))], 9) and not hv([lv("tp70", 0.0, 0.0, "tie", closed=((0.0, 0.0), (0.0, 0.0)))], 9) and not hv([lv("tp70", 0.0, 0.0, "tie")], 9), "(5) negative: zero is not, no split is not")
        check(hv([lv("tp70", 0.0, 0.0, "tie", trades=1.3)], 11) and not hv([lv("tp70", 0.0, 0.0, "tie", trades=1.29)], 11) and hv([lv("st130", 0.0, 0.0, "tie", trades=1.1)], 12) and not hv([lv("st130", 0.0, 0.0, "tie", trades=1.11)], 12), "(6) limits")
        check(hv([lv("tp70", 0.0, 0.0, "tie", floor=0.9)], 13) and hv([lv("tp70", 0.0, 0.0, "tie", floor=1.1)], 13) and not hv([lv("tp70", 0.0, 0.0, "tie", floor=0.89)], 13) and not hv([lv("tp70", 0.0, 0.0, "tie", floor=1.11)], 13)
              and hv([lv("st130", 0.0, 0.0, "tie", floor=0.85)], 14) and hv([lv("st130", 0.0, 0.0, "tie", floor=1.05)], 14) and not hv([lv("st130", 0.0, 0.0, "tie", floor=0.84)], 14) and not hv([lv("st130", 0.0, 0.0, "tie", floor=1.06)], 14), "(7) inclusive limits")
        check(hv([lv("tp70", 0.0, 0.0, "tie", sec=12 * 3600.0)], 15) and not hv([lv("tp70", 0.0, 0.0, "tie", sec=12.1 * 3600.0)], 15), "(8) 12 hours")
        check(hv([lv("tp70", 0.0, 0.0, "tie", changed=True)] * 19 + [lv("tp70", 0.0, 0.0, "tie", changed=False)], 0) and not hv([lv("tp70", 0.0, 0.0, "tie", changed=True)] * 18 + [lv("tp70", 0.0, 0.0, "tie", changed=False)] * 2, 0), "(1) 95% of 20")
        check(score_lever([], [])[0].startswith("MISS (1) all") and len(score_lever([], [])) == 17 and sum(1 for x in score_lever([], [])[:16] if x.startswith("MISS")) == 15 and score_lever([], [])[15].startswith("HIT "), "empty input: 15 misses, the cost clause hits")
        so = score_lever([lv("tp70", 0.0, 0.0, "tie", stop=True), lv("st130", 0.0, 0.0, "tie", stop=True)], [])[-1]
        check(so.endswith("tp70 1, st130 1"), so)
        both = dict(lv("tp70", 0.0, 0.0, "tie", stop=True), stop_par=True)
        check(score_lever([both], [])[-1].endswith("tp70 0, st130 0"), "a twin that stopped out too is no NEW stop-out")
        zero_twin = [lv("tp70", 10.0, 10.0, "win"), lv("tp70", 10.0, 10.0, "loss"), lv("tp70", 0.0, 0.0, "loss"), lv("tp70", 0.0, 0.0, "loss")]
        check(not hv(zero_twin, 5), "a twin at zero income does not earn: 1 of 2 decided where it earns, not 1 of 4")
        lrep = build_report(TP + ST, [], [], ["S1"], with_units=False)
        check(lrep[0].startswith("T-595: THE PAIRED LEVER COMPARISON (scripts/t594_lever_paired.py --score,") and lrep[1].startswith("ПРОИСХОЖДЕНИЕ:") and not any(x.startswith("SKIPPED BEFORE THE RUN") for x in lrep)
              and any(x.startswith("MISS (1) all   the path fires") for x in lrep) and any(x.startswith("RATIO BY THE SIGN OF THE INCOMES") for x in lrep) and any(x.startswith("THE EPISODE OF 2015-2016") for x in lrep), lrep[:2])
        check(build_parser().parse_args(["--family", "lever"]).family == "lever" and build_parser().parse_args([]).family == "lot", "parser --family")
        L.FAMILY = "unknown"                                                                                          # a family the module does not know is refused (use_family would not let it be set)
        try:
            build_report([], [], [], [])
            check(False, "an unknown family is refused")
        except ValueError:
            pass
        L.use_family("lever")
        check(build_parser().parse_args(["--units"]).units and build_parser().parse_args([]).legs == "GBPCHF,GBPCAD,GBPNZD", "parser")
    finally:
        L.use_family(fam0)
    print("t434_lot_report self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    try:
        import psutil
        psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)
    except Exception:
        pass
    L.use_family(a.family)
    legs = [x.upper() for x in a.legs.split(",") if x]
    units, missing = L.compare(legs)
    print("\n".join(build_report(units, missing, L.skipped_of(legs) if a.family == "lot" else [], legs, a.units)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
