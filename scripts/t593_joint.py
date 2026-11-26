"""T-593: the JOINT RANK TEST of the null worlds (scripts/t586_null_worlds.py records) as an instrument.

Until 12.10 this test lived in the independent reader's scratch scripts (T-586 reader rounds 5-6) and in hand-run snippets of the duty session. The question it answers: is the REAL order of the
weeks (or of the days inside a week) special among the orders the null worlds permute it into? Per leg the real world r0 is ranked among r0 + the paths of one family (wgNN = weeks with their
weekend gaps, dsNN = days inside a week) by a metric; the ranks are SUMMED over the legs (the orders are the same on every leg, which is checked by the order digest of the records, so the
sum is a statistic of one order) and the sum of r0 is compared with the sums of the paths:
    rank of a world on a leg = 1 + the number of worlds strictly better (a higher yearly ratio or income*, a lower floor*)
    p = (the number of worlds whose rank sum is AT MOST r0's, r0 itself and the ties included) / N
The ties go AGAINST the claim (p is the larger), and with N worlds the smallest p is 1/N: five paths cannot give less than 1/6, forty give 1/41.
It reads the sets too (set_<tag> record roots of the unselected sets freshK of T-593 (4)).

    python -X utf8 scripts/t593_joint.py --self-test
    python -X utf8 scripts/t593_joint.py --family wg --family ds --set champion --legs USDJPY,EURCAD,USDCAD,NZDUSD [--paths N] [--write]
    python -X utf8 scripts/t593_joint.py --all [--write]      # the readings of 12.10: champion wg and ds on four legs, fresh1-3 wg x5 on USDJPY and EURCAD
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
OUT = os.path.join(ROOT, "docs", "reports", "T593_joint.txt")

METRICS = (("yearly", "yearly ratio", 1), ("income_s", "income*", 1), ("floor_s", "floor*", -1))      # (record field, label, +1 = higher is better, -1 = lower is better)
FAMILY_RE = {"wg": re.compile(r"^wg(\d+)$"), "ds": re.compile(r"^ds(\d+)$")}
BASE = "r0"


def rank_of(values: dict, world: str, better: int) -> int:
    """1 + the number of worlds strictly better than `world` (better = +1: a higher value is better, -1: a lower one)."""
    v = values[world] * better
    return 1 + sum(1 for x in values.values() if x * better > v)


def joint_rank_test(table: dict, better: int, base: str = BASE) -> dict:
    """table = {leg: {world: value}} with the SAME worlds on every leg. Returns {n, sums {world: sum of ranks}, base_sum, strictly (worlds with a smaller sum than the base, sorted by name),
    n_le (worlds whose sum is at most the base's, the base and the ties included), p = n_le / n, ranks {leg: rank of the base}, beats {leg: number of other worlds the base beats strictly}}."""
    legs = list(table)
    if not legs:
        raise ValueError("no leg")
    worlds = set(table[legs[0]])
    for lg in legs:
        if set(table[lg]) != worlds:
            raise ValueError("leg %s has other worlds than %s: %s" % (lg, legs[0], sorted(set(table[lg]) ^ worlds)))
    if base not in worlds or len(worlds) < 2:
        raise ValueError("the base world %r is not among %d worlds" % (base, len(worlds)))
    sums = {w: sum(rank_of(table[lg], w, better) for lg in legs) for w in worlds}
    bs = sums[base]
    return {"n": len(worlds), "sums": sums, "base_sum": bs, "strictly": sorted(w for w in worlds if sums[w] < bs), "n_le": sum(1 for w in worlds if sums[w] <= bs),
            "p": sum(1 for w in worlds if sums[w] <= bs) / float(len(worlds)),
            "ranks": {lg: rank_of(table[lg], base, better) for lg in legs},
            "beats": {lg: sum(1 for w in worlds if w != base and table[lg][base] * better > table[lg][w] * better) for lg in legs}}


def leave_one_leg_out(table: dict, better: int, base: str = BASE) -> dict:
    """{leg: the joint p WITHOUT that leg}: how much one leg carries the answer (needs two legs or more)."""
    if len(table) < 2:
        raise ValueError("leave-one-leg-out needs at least two legs")
    return {lg: joint_rank_test({k: v for k, v in table.items() if k != lg}, better, base)["p"] for lg in table}


def kendall_w(table: dict, better: int) -> float:
    """Kendall's coefficient of concordance of the legs over the worlds: 1 = every leg ranks the worlds alike, 0 = no agreement (average ranks for ties). A DESCRIPTION only: its chi-square p is not valid
    when the legs depend on one another (they share the tape), so none is computed."""
    legs = list(table)
    worlds = sorted(table[legs[0]])
    m, n = len(legs), len(worlds)
    if m < 2 or n < 2:
        raise ValueError("concordance needs two legs and two worlds")
    totals = {w: 0.0 for w in worlds}
    for lg in legs:
        vals = {w: table[lg][w] * better for w in worlds}
        for w in worlds:
            lo = 1 + sum(1 for x in vals.values() if x > vals[w])
            tie = sum(1 for x in vals.values() if x == vals[w])
            totals[w] += lo + (tie - 1) / 2.0
    mean = sum(totals.values()) / n
    sq = sum((t - mean) ** 2 for t in totals.values())
    return 12.0 * sq / (m * m * (n ** 3 - n))


def world_table(recs: dict, family: str, legs, paths: int = 0) -> dict:
    """{metric: {leg: {world: value}}} for the worlds r0 + the paths of a family, out of load_records output {(leg, kind): record}. Refuses a leg without r0 or without the paths of the
    other legs, and orders that differ between legs (the order digest of the record)."""
    rx = FAMILY_RE[family]
    kinds = {}
    for lg in legs:
        ks = sorted(k for (l2, k) in recs if l2 == lg and rx.match(k))
        if paths:
            ks = [k for k in ks if int(rx.match(k).group(1)) <= paths]
        if (lg, BASE) not in recs:
            raise ValueError("leg %s has no %s record" % (lg, BASE))
        kinds[lg] = ks
    ref = kinds[legs[0]]
    if not ref:
        raise ValueError("leg %s has no %s paths" % (legs[0], family))
    for lg in legs:
        if kinds[lg] != ref:
            raise ValueError("leg %s has the paths %s, leg %s has %s" % (lg, kinds[lg], legs[0], ref))
    for k in ref:
        digs = {str(((recs[(lg, k)].get("inputs") or {}).get("order") or {}).get("digest")) for lg in legs}
        if len(digs) != 1 or "None" in digs:
            raise ValueError("the order of %s differs between the legs (or has no digest): %s" % (k, sorted(digs)))
    out = {}
    for field, _label, _b in METRICS:
        out[field] = {lg: {w: float(recs[(lg, w)]["numbers"][field]) for w in [BASE] + ref} for lg in legs}
    return out


def block(title: str, tabs: dict, legs) -> list:
    """The printed block of one (set, family): per leg rank and beaten count, then the joint line per metric."""
    n = len(tabs["yearly"][legs[0]])
    lines = ["%s: N = %d orders (r0 + %d paths), the same orders on every leg (order digests equal)" % (title, n, n - 1)]
    head = "  %-8s" % "leg"
    for _f, label, _b in METRICS:
        head += " | %12s %8s %5s %5s" % (label[:12], "r0", "rank", "beats")
    lines.append(head)
    res = {f: joint_rank_test(tabs[f], b) for f, _l, b in METRICS}
    for lg in legs:
        row = "  %-8s" % lg
        for f, label, b in METRICS:
            row += " | %12s %8.3f %5d %5d" % ("", tabs[f][lg][BASE], res[f]["ranks"][lg], res[f]["beats"][lg])
        lines.append(row)
    for f, label, b in METRICS:
        r = res[f]
        lines.append("  JOINT %-12s r0 rank sum %d (smallest possible %d), orders with a smaller sum: %d%s; p = %d/%d = %.3f" % (
            label, r["base_sum"], len(legs), len(r["strictly"]), (" " + ", ".join(r["strictly"])) if r["strictly"] else "", r["n_le"], r["n"], r["p"]))
    if len(legs) >= 2:
        lolo = leave_one_leg_out(tabs["yearly"], 1)
        lines.append("  LEAVE ONE LEG OUT (yearly ratio, the joint p without the leg): " + ", ".join("without %s %.3f" % (lg, lolo[lg]) for lg in legs))
        lines.append("  CONCORDANCE of the legs over the orders (Kendall W, a description only, no p because the legs share the tape): yearly ratio %.3f" % kendall_w(tabs["yearly"], 1))
    return lines


def load_set(set_tag: str, legs, window=None, loader=None):
    import t586_null_worlds as W
    window = window or W.WINDOW
    loader = loader or W.load_records
    root = W.RECORDS if set_tag in ("", "champion") else W.set_records(W.RECORDS, set_tag)
    return loader(root, window, tuple(legs)), window


def render(plan, loader=None, now=None) -> str:
    """plan = [(set_tag, family, legs, paths)]; the report with the provenance stamp in its head."""
    import provenance
    import t586_null_worlds as W
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    body = []
    for set_tag, family, legs, paths in plan:
        recs, window = load_set(set_tag, legs, loader=loader)
        tabs = world_table(recs, family, list(legs), paths)
        body.extend(block("SET %s, family %s, legs %s" % (set_tag or "champion", family, ",".join(legs)), tabs, list(legs)))
        body.append("")
    head = ["T-593: JOINT RANK TEST OF THE NULL WORLDS (scripts/t593_joint.py, %s)" % now,
            provenance.stamp(profile="статичный набор (чемпион или неотобранный набор freshK, use_adx_gate выключен), ленты Robo; настоящий движок на перестановках недель (wg) и дней внутри недели (ds)",
                             units={"деньги": "единицы счёта движка (100 единиц = 1 USD на центовых счетах); выводы по рангам и парным счётам"}, window="%s..%s" % W.WINDOW,
                             source="записи миров logs/t586_null (в gitignore) и logs/t586_null/set_freshK; числа по записям пересчитывает этот прибор, независимый читатель проверял его формулу на снимках (docs/reports/T586_reader_recount.txt, круг 6)"),
            "RULE: rank of a world on a leg = 1 + the number of worlds strictly better (higher yearly ratio / income*, lower floor*); the ranks are summed over the legs (the orders are shared by the legs: checked by the order digest);",
            "p = (the number of orders whose rank sum is at most r0's, r0 itself and the ties included) / N; the ties go against the claim; the smallest p is 1/N. The sets of one leg share the SAME orders, so a joint p of three sets is not three independent tests.",
            ""]
    return "\n".join(head + body).rstrip("\n") + "\n"


def default_plan():
    four = ("USDJPY", "EURCAD", "USDCAD", "NZDUSD")
    two = ("USDJPY", "EURCAD")
    return [("champion", "wg", four, 0), ("champion", "ds", four, 0), ("fresh1", "wg", two, 5), ("fresh2", "wg", two, 5), ("fresh3", "wg", two, 5), ("champion", "wg", two, 5)]


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    # ranks by hand: higher is better, ties do not count as better
    v = {"r0": 5.0, "a": 3.0, "b": 7.0, "c": 5.0}
    check(rank_of(v, "r0", 1) == 2 and rank_of(v, "b", 1) == 1 and rank_of(v, "a", 1) == 4 and rank_of(v, "c", 1) == 2, "ranks, a tie shares the rank")
    check(rank_of(v, "r0", -1) == 2 and rank_of(v, "a", -1) == 1 and rank_of(v, "b", -1) == 4, "lower is better flips the ranks")
    # two legs, four worlds, by hand: A r0 9 w1 3 w2 7 w3 1 -> ranks 1,3,2,4 ; B r0 8 w1 6 w2 2 w3 1 -> ranks 1,2,3,4 ; sums r0 2, w1 5, w2 5, w3 8
    tab = {"A": {"r0": 9.0, "w1": 3.0, "w2": 7.0, "w3": 1.0}, "B": {"r0": 8.0, "w1": 6.0, "w2": 2.0, "w3": 1.0}}
    r = joint_rank_test(tab, 1)
    check(r["sums"] == {"r0": 2, "w1": 5, "w2": 5, "w3": 8} and r["base_sum"] == 2 and r["strictly"] == [] and r["n_le"] == 1 and r["p"] == 0.25 and r["n"] == 4, r)
    check(r["ranks"] == {"A": 1, "B": 1} and r["beats"] == {"A": 3, "B": 3}, r)
    # the same table as a LOWER-is-better metric: r0 becomes the worst on both legs: ranks 4,4 -> sum 8, every other world has a smaller or equal sum
    r2 = joint_rank_test(tab, -1)
    check(r2["base_sum"] == 8 and r2["n_le"] == 4 and r2["p"] == 1.0 and r2["strictly"] == ["w1", "w2", "w3"] and r2["beats"] == {"A": 0, "B": 0}, r2)
    # ties in the sums count against the claim: A r0 5 w1 3 w2 7 w3 1 -> 2,3,1,4 ; B r0 4 w1 6 w2 2 w3 1 -> 2,1,3,4 ; sums r0 4, w1 4, w2 4, w3 8
    tie = {"A": {"r0": 5.0, "w1": 3.0, "w2": 7.0, "w3": 1.0}, "B": {"r0": 4.0, "w1": 6.0, "w2": 2.0, "w3": 1.0}}
    rt = joint_rank_test(tie, 1)
    check(rt["sums"] == {"r0": 4, "w1": 4, "w2": 4, "w3": 8} and rt["strictly"] == [] and rt["n_le"] == 3 and abs(rt["p"] - 0.75) < 1e-12, rt)
    # one leg, a base that wins everything: p = 1/N (five paths cannot give less than 1/6)
    one = {"A": {"r0": 10.0, "w1": 1.0, "w2": 2.0, "w3": 3.0, "w4": 4.0, "w5": 5.0}}
    ro = joint_rank_test(one, 1)
    check(ro["p"] == 1.0 / 6 and ro["base_sum"] == 1 and ro["n"] == 6, ro)
    # a tie with the base is not a world the base beats, and not one that beats it; two worlds are enough, one is not
    tt = {"A": {"r0": 5.0, "w1": 5.0, "w2": 3.0}}
    rtt = joint_rank_test(tt, 1)
    check(rtt["ranks"] == {"A": 1} and rtt["beats"] == {"A": 1} and rtt["sums"]["w1"] == 1, rtt)
    r2w = joint_rank_test({"A": {"r0": 2.0, "w1": 1.0}}, 1)
    check(r2w["p"] == 0.5 and r2w["n"] == 2 and r2w["base_sum"] == 1, r2w)
    # refusals: other worlds on a leg, no base, one world only, no leg
    for bad in ({"A": {"r0": 1.0, "w1": 2.0}, "B": {"r0": 1.0, "w2": 2.0}}, {"A": {"w1": 1.0, "w2": 2.0}}, {"A": {"r0": 1.0}}, {}):
        try:
            joint_rank_test(bad, 1)
        except ValueError:
            pass
        else:
            raise AssertionError("joint_rank_test accepted %r" % (bad,))

    try:
        joint_rank_test({"A": {"r0": 1.0, "w1": 2.0}, "B": {"r0": 1.0, "w2": 2.0}}, 1)
    except ValueError as e:
        check("leg B has other worlds than A: ['w1', 'w2']" in str(e), str(e))
    # leave one leg out and the concordance, by hand: A ranks r0 w1 w2 w3 as 1 3 2 4, B as 1 2 3 4 (the table `tab`)
    lo = leave_one_leg_out(tab, 1)
    check(lo == {"A": 0.25, "B": 0.25}, lo)                                                      # alone, each leg puts r0 first of four: p = 1/4
    lo2 = leave_one_leg_out({"A": {"r0": 9.0, "w1": 3.0, "w2": 7.0}, "B": {"r0": 1.0, "w1": 3.0, "w2": 2.0}, "C": {"r0": 5.0, "w1": 1.0, "w2": 2.0}}, 1)
    check(lo2["A"] == 1.0 and abs(lo2["B"] - 1.0 / 3.0) < 1e-12 and lo2["C"] == 1.0, lo2)                  # without A the sums are 4 4 4; without B 2 6 4; without C 4 4 4
    try:
        leave_one_leg_out({"A": {"r0": 1.0, "w1": 2.0}}, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("one leg cannot be left out")
    ident = {"A": {"r0": 3.0, "w1": 2.0, "w2": 1.0}, "B": {"r0": 30.0, "w1": 20.0, "w2": 10.0}}
    opp = {"A": {"r0": 3.0, "w1": 2.0, "w2": 1.0}, "B": {"r0": 10.0, "w1": 20.0, "w2": 30.0}}
    check(kendall_w(ident, 1) == 1.0 and kendall_w(opp, 1) == 0.0, (kendall_w(ident, 1), kendall_w(opp, 1)))
    check(abs(kendall_w(tab, 1) - 12.0 * 18.0 / (4 * (64 - 4))) < 1e-12, kendall_w(tab, 1))             # R = 2, 5, 5, 8 (sums of ranks): mean 5, S = 9 + 0 + 0 + 9 = 18, W = 12 x 18 / (m^2 (n^3 - n)) = 216 / 240 = 0.9
    check(abs(kendall_w({"A": {"r0": 1.0, "w1": 1.0, "w2": 1.0}, "B": {"r0": 1.0, "w1": 2.0, "w2": 3.0}}, 1) - 12.0 * 2.0 / (4 * 24)) < 1e-12, "a leg that ties everything adds the same average rank to every world")
    tw = {"A": {"r0": 1.0, "w1": 1.0, "w2": 2.0}, "B": {"r0": 3.0, "w1": 2.0, "w2": 1.0}}                  # A: ranks 2.5 2.5 1 (a tie shares the average rank), B: 1 2 3; totals 3.5 4.5 4, mean 4, S = 0.5
    check(abs(kendall_w(tw, 1) - 12.0 * 0.5 / (4 * 24)) < 1e-12 and abs(kendall_w(tw, -1) - kendall_w({k: {w: -v for w, v in d.items()} for k, d in tw.items()}, 1)) < 1e-12, kendall_w(tw, 1))
    try:
        kendall_w({"A": {"r0": 1.0, "w1": 2.0}}, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("concordance needs two legs")
    # world_table out of fake records: the digests of the orders must agree between the legs
    def rec(y, i, f, dg=None):
        return {"numbers": {"yearly": y, "income_s": i, "floor_s": f}, "inputs": {"order": ({"digest": dg} if dg else {})}}
    recs = {}
    for lg, off in (("L1", 0.0), ("L2", 1.0)):
        recs[(lg, "r0")] = rec(0.5 + off, 100.0 + off, 10.0 + off)
        recs[(lg, "wg01")] = rec(0.2 + off, 50.0 + off, 20.0 + off, "d1")
        recs[(lg, "wg02")] = rec(0.8 + off, 150.0 + off, 5.0 + off, "d2")
        recs[(lg, "wg03")] = rec(0.1 + off, 20.0 + off, 30.0 + off, "d3")
        recs[(lg, "ds01")] = rec(0.4 + off, 90.0 + off, 12.0 + off, "e1")
        recs[(lg, "c0")] = rec(0.0, 0.0, 0.0)
    tabs = world_table(recs, "wg", ["L1", "L2"])
    check(sorted(tabs["yearly"]["L1"]) == ["r0", "wg01", "wg02", "wg03"] and tabs["floor_s"]["L2"]["wg02"] == 6.0, tabs)
    check(sorted(world_table(recs, "wg", ["L1", "L2"], paths=2)["yearly"]["L1"]) == ["r0", "wg01", "wg02"], "--paths N keeps wg01..wgN")
    check(sorted(world_table(recs, "ds", ["L1", "L2"])["yearly"]["L2"]) == ["ds01", "r0"], "the family picks its own kinds")
    ry = joint_rank_test(tabs["yearly"], 1)
    check(ry["sums"] == {"r0": 4, "wg01": 6, "wg02": 2, "wg03": 8} and ry["strictly"] == ["wg02"] and ry["p"] == 0.5, ry)
    rf = joint_rank_test(tabs["floor_s"], -1)
    check(rf["sums"] == {"r0": 4, "wg01": 6, "wg02": 2, "wg03": 8} and rf["beats"] == {"L1": 2, "L2": 2}, rf)
    bad = copy.deepcopy(recs)
    bad[("L2", "wg02")]["inputs"]["order"]["digest"] = "other"
    for mutated, why in ((bad, "digest differs"), ({k: v for k, v in recs.items() if k != ("L2", "wg03")}, "paths differ"), ({k: v for k, v in recs.items() if k != ("L1", "r0")}, "no r0")):
        try:
            world_table(mutated, "wg", ["L1", "L2"])
        except ValueError:
            pass
        else:
            raise AssertionError("world_table accepted: " + why)
    for mutated, want in (({k: v for k, v in recs.items() if k != ("L2", "wg03")}, "leg L2 has the paths ['wg01', 'wg02'], leg L1 has ['wg01', 'wg02', 'wg03']"),
                          ({k: v for k, v in recs.items() if not (k[0] == "L1" and k[1].startswith("wg"))}, "leg L1 has no wg paths")):
        try:
            world_table(mutated, "wg", ["L1", "L2"])
        except ValueError as e:
            check(want in str(e), str(e))
    nod = copy.deepcopy(recs)
    nod[("L1", "wg01")]["inputs"]["order"] = {}
    try:
        world_table(nod, "wg", ["L1", "L2"])
    except ValueError:
        pass
    else:
        raise AssertionError("world_table accepted a path without a digest")
    # the printed block and the report head
    txt = "\n".join(block("SET x, family wg, legs L1,L2", tabs, ["L1", "L2"]))
    check("N = 4 orders (r0 + 3 paths)" in txt and "JOINT yearly ratio" in txt and "r0 rank sum 4 (smallest possible 2), orders with a smaller sum: 1 wg02; p = 2/4 = 0.50" in txt, txt)
    check("JOINT floor*" in txt and "JOINT income*" in txt, txt)
    check("p = 2/4 = 0.500" in txt and "LEAVE ONE LEG OUT (yearly ratio, the joint p without the leg): without L1 0.500, without L2 0.500" in txt and "CONCORDANCE of the legs over the orders (Kendall W" in txt, txt)
    rep = render([("champion", "wg", ("L1", "L2"), 0)], loader=lambda root, window, legs: recs, now="2026-10-12 00:00")
    lines = rep.splitlines()
    check(lines[0].startswith("T-593: JOINT RANK TEST") and lines[0].endswith("2026-10-12 00:00)") and "ПРОИСХОЖДЕНИЕ:" in lines[1] and "окно 2022-06-01..2026-07-15" in lines[1], lines[:2])
    check(any(x.startswith("SET champion, family wg, legs L1,L2: N = 4") for x in lines), "the report carries the block")
    import t586_null_worlds as W0
    wins = []
    rep2 = render([("fresh2", "wg", ("L1", "L2"), 0), ("", "ds", ("L1", "L2"), 0)], loader=lambda root, window, legs: wins.append(window) or recs, now="2026-10-12 00:00")
    check(wins == [W0.WINDOW, W0.WINDOW] and "SET fresh2, family wg, legs L1,L2: N = 4" in rep2 and "SET champion, family ds, legs L1,L2: N = 2" in rep2, "the window default and the set titles: %r" % (wins,))
    # the sets read the set_<tag> record root, the champion the plain one
    seen = []
    load_set("fresh2", ("L1",), loader=lambda root, window, legs: seen.append(os.path.basename(root)) or {})
    load_set("champion", ("L1",), loader=lambda root, window, legs: seen.append(os.path.basename(root)) or {})
    check(seen == ["set_fresh2", "t586_null"], seen)
    four, two = ("USDJPY", "EURCAD", "USDCAD", "NZDUSD"), ("USDJPY", "EURCAD")
    check(default_plan() == [("champion", "wg", four, 0), ("champion", "ds", four, 0), ("fresh1", "wg", two, 5), ("fresh2", "wg", two, 5), ("fresh3", "wg", two, 5), ("champion", "wg", two, 5)], "default plan")
    ap = build_parser()
    check(ap.parse_args([]).paths == 0 and ap.parse_args([]).set is None and ap.parse_args(["--paths", "5"]).paths == 5, "parser defaults")
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc_run = main(["--family", "wg", "--legs", "l1,l2"], loader=lambda root, window, legs: recs)
        rc_help = main([])
    check(rc_run == 0 and rc_help == 0 and "SET champion, family wg, legs L1,L2: N = 4" in buf.getvalue() and "usage:" in buf.getvalue(), buf.getvalue()[:300])
    check(ap.parse_args(["--all", "--write"]).all and ap.parse_args(["--family", "wg", "--family", "ds", "--set", "fresh1"]).family == ["wg", "ds"], "parser")
    print("t593_joint self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--all", action="store_true", help="the readings of 12.10: champion wg and ds on four legs, fresh1-3 wg x5 on two legs")
    ap.add_argument("--family", action="append", choices=sorted(FAMILY_RE), help="wg (weeks with their gaps) or ds (days inside a week); repeatable")
    ap.add_argument("--set", action="append", default=None, help="champion (default) or freshK; repeatable")
    ap.add_argument("--legs", default="USDJPY,EURCAD,USDCAD,NZDUSD")
    ap.add_argument("--paths", type=int, default=0, help="use only the first N paths of the family (0 = all there are)")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T593_joint.txt")
    return ap


def main(argv=None, loader=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.all:
        plan = default_plan()
    elif a.family:
        legs = tuple(x.strip().upper() for x in a.legs.split(",") if x.strip())
        plan = [(s, f, legs, a.paths) for s in (a.set or ["champion"]) for f in a.family]
    else:
        build_parser().print_help()
        return 0
    txt = render(plan, loader=loader)
    print(txt)
    if a.write:
        with io.open(OUT, "w", encoding="utf-8", newline="") as f:
            f.write(txt)
        print("written:", os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
