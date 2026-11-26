"""T-595 stage 2: the CONTROL of 'ours' re-run on today's core (reader round 6, B2/B3, DEBT T-595).

Why. The champion cards of 'ours' (run_catalog/T514_POOL/<LEG>/champion.json) ran on core 37803b01 (01.10), the arm cards (tp70, st130) on f67f2dbb (13.10), with six commits between them. The arms were
judged against the champion cards; if the core changed the backtest path the comparison mixes the lever with the core. `t514_lever_tournament.py --farm <LEG> --arms noop` (marker T595_ctl7) re-runs the
champion's own config with one field set to its own value on the CURRENT core and saves it as noop.json. This script (1) compares noop with champion cycle for cycle and in income / floor / trades, and
(2) re-reads the arms against noop, the like-for-like control. It writes nothing but its report.

    python -X utf8 scripts/t595_ours_control.py                       # all 7 legs, prints the report
    python -X utf8 scripts/t595_ours_control.py --write docs/reports/T595_ours_control.txt
    python -X utf8 scripts/t595_ours_control.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD", "GBPCAD", "NZDCHF")
ARMS = ("tp70", "st130")
TOL = 1e-9


def same_cycles(da: dict, db: dict) -> tuple:
    """(identical, count a, count b, first difference or None): the same count and pairwise the same open time, close time and profit (to 1e-9)."""
    ca, cb = da["cycles_raw"], db["cycles_raw"]
    for i, (x, y) in enumerate(zip(ca, cb)):
        if x.get("open_time") != y.get("open_time") or x.get("close_time") != y.get("close_time") or abs((x.get("profit") or 0) - (y.get("profit") or 0)) >= TOL:
            return False, len(ca), len(cb), i
    return len(ca) == len(cb), len(ca), len(cb), (None if len(ca) == len(cb) else min(len(ca), len(cb)))


def diff_size(da: dict, db: dict) -> tuple:
    """(n differing, of n, sum of |profit change|): the cycles that differ pairwise in open time, close time or profit (to 1e-9), the larger count of cycles, the summed absolute profit change over them; cycles beyond
    the shorter list count as differing and add their whole profit."""
    ca, cb = da["cycles_raw"], db["cycles_raw"]
    n, tot = 0, 0.0
    for x, y in zip(ca, cb):
        dp = abs((x.get("profit") or 0) - (y.get("profit") or 0))
        if x.get("open_time") != y.get("open_time") or x.get("close_time") != y.get("close_time") or dp >= TOL:
            n += 1
            tot += dp
    for x in (ca[len(cb):] if len(ca) > len(cb) else cb[len(ca):]):
        n += 1
        tot += abs(x.get("profit") or 0)
    return n, max(len(ca), len(cb)), tot


def card_doc(leg: str, name: str):
    """The run document of a farm card of 'ours', or None when there is no such card."""
    import t508_floor_levers as T
    import t514_lever_tournament as K
    from python_bridge.catalog import cardfile
    for ext in (".json.gz", ".json"):
        q = os.path.join(K.FARM_CATALOG, leg, name + ext)
        if os.path.exists(q):
            return T._doc_of_card(cardfile.read_json(q), q)
    return None


def real_metric(doc: dict) -> dict:
    import t508_floor_levers as T
    import t514_lever_tournament as K
    return K.cell_metric(doc, T._ep(K.OURS[0]), T._ep(K.OURS[1]))


def control_rows(legs, load, metric) -> list:
    """One row per leg that has both cards: the champion's and the noop's metric, identity of the cycles, and the changes noop against champion."""
    rows = []
    for leg in legs:
        ch, nq = load(leg, "champion"), load(leg, "noop")
        if ch is None or nq is None:
            rows.append({"leg": leg, "missing": [n for n, d in (("champion", ch), ("noop", nq)) if d is None]})
            continue
        mc, mn = metric(ch), metric(nq)
        same, n_a, n_b, first = same_cycles(ch, nq)
        nd, nt, tot = diff_size(ch, nq)
        rows.append({"leg": leg, "missing": [], "champion": mc, "noop": mn, "same": same, "n_champion": n_a, "n_noop": n_b, "first_diff": first, "n_diff": nd, "abs_profit": tot,
                     "d_income": mn["income"] - mc["income"], "d_floor": mn["floor"] - mc["floor"], "d_trades": mn["trades"] - mc["trades"]})
    return rows


def tie_verdict(r0, r1, tie: float = 0.02):
    """win / loss / tie of a yearly ratio against the control's (band 2% of the larger ratio, at least 0.005); None when one is missing."""
    if r0 is None or r1 is None or r0 != r0 or r1 != r1:
        return None
    tol = max(tie * max(abs(r0), abs(r1)), 0.005)
    return "win" if r1 - r0 > tol else "loss" if r0 - r1 > tol else "tie"


def arm_rows(legs, load, metric, arms=ARMS) -> list:
    """The arms against BOTH controls: the old champion card and the noop card of today's core, per leg."""
    rows = []
    for leg in legs:
        ch, nq = load(leg, "champion"), load(leg, "noop")
        if ch is None or nq is None:
            continue
        mc, mn = metric(ch), metric(nq)
        for arm in arms:
            d = load(leg, arm)
            if d is None:
                continue
            ma = metric(d)
            rows.append({"leg": leg, "arm": arm, "arm_m": ma, "v_champion": tie_verdict(mc["yearly"], ma["yearly"]), "v_noop": tie_verdict(mn["yearly"], ma["yearly"]),
                         "d_income_noop": (ma["income"] / mn["income"] - 1.0) if mn["income"] else None, "d_floor_noop": (ma["floor"] / mn["floor"] - 1.0) if mn["floor"] else None})
    return rows


def render(crows: list, arows: list, now: str = None) -> str:
    import datetime as dt
    import provenance
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = ["T-595 stage 2: THE CONTROL OF 'OURS' ON TODAY'S CORE (scripts/t595_ours_control.py, %s)" % now,
         provenance.stamp(profile="ферма, окно ours 2022-06-01..2026-07-15, чемпионы по конфигу, ядро карточек champion 37803b01 (01.10) и noop, tp70, st130 на текущем (T595_ctl7, 14.10)",
                          units={"деньги": "единицы счёта карточек; пол копилкой по часовым кривым (T-411)"}, window="2022-06-01..2026-07-15", source="карточки run_catalog/T514_POOL/<ПАРА>/{champion,noop,tp70,st130}.json"),
         "A noop card is the champion's own config with one field set to its own value, run on the core of today; if it equals the champion card cycle for cycle, the core change did not touch these backtests.", "",
         "leg     | cycles champion / noop | identical | income champion  noop   change | floor champion  noop | trades champion  noop"]
    for r in crows:
        if r["missing"]:
            L.append("%-7s | missing card(s): %s" % (r["leg"], ", ".join(r["missing"])))
            continue
        L.append("%-7s | %6d / %-6d | %-9s | %15.0f %7.0f %7.0f | %13.0f %7.0f | %8d %7d" % (r["leg"], r["n_champion"], r["n_noop"], "yes" if r["same"] else "NO (%d of %d cycles, sum |d profit| %.2f, first at %s)" % (r["n_diff"], max(r["n_champion"], r["n_noop"]), r["abs_profit"], r["first_diff"]),
                                                                                         r["champion"]["income"], r["noop"]["income"], r["d_income"], r["champion"]["floor"], r["noop"]["floor"], r["champion"]["trades"], r["noop"]["trades"]))
    done = [r for r in crows if not r["missing"]]
    nsame = sum(1 for r in done if r["same"])
    L.append("IDENTITY: %d of %d legs identical cycle for cycle (%d legs without both cards)" % (nsame, len(done), len(crows) - len(done)))
    if done and nsame == len(done):
        L.append("  the core change did not touch the 'ours' backtests of these legs: the champion cards ARE the control on today's core, and the stage-2 reading of T-595.2 stands as written")
    elif done:
        worst = max(done, key=lambda r: r["n_diff"])
        L.append("  the controls differ (largest: %s, %d of %d cycles, sum |d profit| %.2f against an income of %.0f): read the arms against the noop cards (table below)" % (
            worst["leg"], worst["n_diff"], max(worst["n_champion"], worst["n_noop"]), worst["abs_profit"], worst["champion"]["income"]))
    if arows:
        L += ["", "arms against the old champion card and against the noop card (yearly ratio, band 2%)", "leg     arm   | verdict vs champion | verdict vs noop | d income vs noop | d floor vs noop"]
        for r in arows:
            L.append("%-7s %-5s | %-19s | %-15s | %16s | %15s" % (r["leg"], r["arm"], r["v_champion"], r["v_noop"], ("%+.0f%%" % (100 * r["d_income_noop"])) if r["d_income_noop"] is not None else "-",
                                                                   ("%+.0f%%" % (100 * r["d_floor_noop"])) if r["d_floor_noop"] is not None else "-"))
        L.append("VERDICTS: against the noop cards the same as against the champion cards in %d of %d rows" % (sum(1 for r in arows if r["v_champion"] == r["v_noop"]), len(arows)))
        for arm in sorted({r["arm"] for r in arows}):
            R = [r for r in arows if r["arm"] == arm]
            cnt = lambda key, v: sum(1 for r in R if r[key] == v)                                                        # noqa: E731
            L.append("%s: against the champion card won %d, lost %d, tied %d; against the noop card won %d, lost %d, tied %d (of %d legs)" % (
                arm, cnt("v_champion", "win"), cnt("v_champion", "loss"), cnt("v_champion", "tie"), cnt("v_noop", "win"), cnt("v_noop", "loss"), cnt("v_noop", "tie"), len(R)))
    return "\n".join(L).rstrip("\n") + "\n"


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    cyc = lambda o, c, p: {"open_time": o, "close_time": c, "profit": p}                                                   # noqa: E731
    a = {"cycles_raw": [cyc("1", "2", 1.0), cyc("3", "4", 2.0)]}
    check(same_cycles(a, {"cycles_raw": [cyc("1", "2", 1.0 + 1e-12), cyc("3", "4", 2.0)]}) == (True, 2, 2, None), "same")
    check(same_cycles(a, {"cycles_raw": [cyc("1", "2", 1.0), cyc("3", "4", 2.0 + 1e-9)]}) == (False, 2, 2, 1), "a profit differing by 1e-9 is a difference")
    check(not same_cycles({"cycles_raw": [cyc("1", "2", 0.0)]}, {"cycles_raw": [cyc("1", "2", 1e-9)]})[0] and same_cycles({"cycles_raw": [cyc("1", "2", 0.0)]}, {"cycles_raw": [cyc("1", "2", 0.5e-9)]})[0], "exactly 1e-9 is a difference")
    check(same_cycles(a, {"cycles_raw": [cyc("1", "2", 1.0), cyc("3", "5", 2.0)]}) == (False, 2, 2, 1) and same_cycles(a, {"cycles_raw": [cyc("1", "2", 1.0), cyc("9", "4", 2.0)]})[3] == 1, "close / open time")
    check(same_cycles(a, {"cycles_raw": [cyc("1", "2", 1.0)]}) == (False, 2, 1, 1) and same_cycles({"cycles_raw": []}, {"cycles_raw": []}) == (True, 0, 0, None), "counts")
    check(same_cycles({"cycles_raw": [cyc("1", None, None)]}, {"cycles_raw": [cyc("1", None, 0.0)]})[0], "a missing profit is 0")
    check(diff_size(a, a) == (0, 2, 0.0) and diff_size(a, {"cycles_raw": [cyc("1", "2", 1.0), cyc("3", "5", 2.5)]}) == (1, 2, 0.5) and diff_size(a, {"cycles_raw": [cyc("1", "2", 1.0)]}) == (1, 2, 2.0)
          and diff_size({"cycles_raw": [cyc("1", "2", 1.0)]}, a) == (1, 2, 2.0) and diff_size({"cycles_raw": []}, {"cycles_raw": []}) == (0, 0, 0.0) and diff_size(a, {"cycles_raw": [cyc("9", "2", 1.0), cyc("3", "4", 2.0 + 1e-12)]}) == (1, 2, 0.0)
          and diff_size({"cycles_raw": [cyc("1", "2", None)]}, {"cycles_raw": [cyc("1", "2", 1e-9)]}) == (1, 1, 1e-9), "diff_size")
    check(tie_verdict(0.5, 0.6) == "win" and tie_verdict(0.5, 0.4) == "loss" and tie_verdict(0.5, 0.505) == "tie" and tie_verdict(None, 1.0) is None and tie_verdict(1.0, float("nan")) is None
          and tie_verdict(0.0, 0.005) == "tie" and tie_verdict(0.0, 0.0051) == "win" and tie_verdict(1.0, 1.02) == "tie" and tie_verdict(1.0, 1.0205) == "win", "tie band")
    docs = {("X", "champion"): a, ("X", "noop"): {"cycles_raw": [cyc("1", "2", 1.0), cyc("3", "4", 2.0)]}, ("X", "tp70"): {"cycles_raw": [cyc("1", "2", 5.0)], "m": 3},
            ("Y", "champion"): a, ("Y", "noop"): {"cycles_raw": [cyc("1", "2", 1.0)]}, ("Y", "tp70"): {"cycles_raw": [], "m": 4}, ("Y", "st130"): {"cycles_raw": [], "m": 5}, ("Z", "champion"): a}
    mets = {id(docs[("X", "champion")]): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, id(docs[("X", "noop")]): {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10},
            id(docs[("X", "tp70")]): {"income": 80.0, "floor": 50.0, "yearly": 0.4, "trades": 15}, id(docs[("Y", "noop")]): {"income": 90.0, "floor": 60.0, "yearly": 0.3, "trades": 9},
            id(docs[("Y", "tp70")]): {"income": 95.0, "floor": 40.0, "yearly": 0.55, "trades": 12}, id(docs[("Y", "st130")]): {"income": 50.0, "floor": 60.0, "yearly": 0.3, "trades": 5}}
    load = lambda leg, name: docs.get((leg, name))                                                                         # noqa: E731
    metric = lambda d: mets[id(d)]                                                                                         # noqa: E731
    cr = control_rows(("X", "Y", "Z", "W"), load, metric)
    check(cr[0]["same"] and cr[0]["d_income"] == 0.0 and cr[0]["d_floor"] == 0.0 and cr[0]["d_trades"] == 0, cr[0])
    check(not cr[1]["same"] and cr[1]["n_champion"] == 2 and cr[1]["n_noop"] == 1 and cr[1]["first_diff"] == 1 and cr[1]["d_income"] == -10.0 and cr[1]["d_floor"] == 10.0 and cr[1]["d_trades"] == -1, cr[1])
    check(cr[2]["missing"] == ["noop"] and cr[3]["missing"] == ["champion", "noop"], (cr[2], cr[3]))
    ar = arm_rows(("X", "Y", "Z"), load, metric)
    check([(r["leg"], r["arm"]) for r in ar] == [("X", "tp70"), ("Y", "tp70"), ("Y", "st130")], ar)
    check(ar[0]["v_champion"] == "loss" and ar[0]["v_noop"] == "loss" and abs(ar[0]["d_income_noop"] + 0.2) < 1e-12 and ar[0]["d_floor_noop"] == 0.0, ar[0])
    check(ar[1]["v_champion"] == "win" and ar[1]["v_noop"] == "win" and abs(ar[1]["d_floor_noop"] + 1.0 / 3.0) < 1e-12 and ar[2]["v_noop"] == "tie" and ar[2]["v_champion"] == "loss", ar[1:])         # st130 of Y against the old champion (0.5) loses, against noop (0.3) ties
    txt = render(cr, ar, now="2026-10-14 00:00")
    check(txt.splitlines()[0] == "T-595 stage 2: THE CONTROL OF 'OURS' ON TODAY'S CORE (scripts/t595_ours_control.py, 2026-10-14 00:00)" and "ПРОИСХОЖДЕНИЕ:" in txt.splitlines()[1], txt.splitlines()[:2])
    check("IDENTITY: 1 of 2 legs identical cycle for cycle (2 legs without both cards)" in txt and "the controls differ (largest: Y, 1 of 2 cycles, sum |d profit| 2.00 against an income of 100): read the arms against the noop cards (table below)" in txt
          and "VERDICTS: against the noop cards the same as against the champion cards in 2 of 3 rows" in txt and "Z       | missing card(s): noop" in txt
          and "W       | missing card(s): champion, noop" in txt and "NO (1 of 2 cycles, sum |d profit| 2.00, first at 1)" in txt, txt)
    check("tp70: against the champion card won 1, lost 1, tied 0; against the noop card won 1, lost 1, tied 0 (of 2 legs)" in txt and "st130: against the champion card won 0, lost 1, tied 0; against the noop card won 0, lost 0, tied 1 (of 1 legs)" in txt, txt)
    check("X       tp70  | loss                | loss            |             -20% |             +0%" in txt and "Y       tp70  | win                 | win             |              +6% |            -33%" in txt, [x for x in txt.splitlines() if x.startswith("X ") or x.startswith("Y ")])
    allsame = render(control_rows(("X",), load, metric), [], now="x")
    check("IDENTITY: 1 of 1 legs identical" in allsame and "the stage-2 reading of T-595.2 stands as written" in allsame and "arms against" not in allsame, allsame)
    check(render([], [], now="x").count("IDENTITY: 0 of 0 legs") == 1 and "stands as written" not in render([], [], now="x"), "empty")
    check(build_parser().parse_args(["--write", "p"]).write == "p" and not build_parser().parse_args([]).self_test, "parser")
    print("t595_ours_control self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--self-test", action="store_true")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    legs = [x.upper() for x in a.legs.split(",") if x]
    cache = {}

    def load(leg, name):
        if (leg, name) not in cache:
            cache[(leg, name)] = card_doc(leg, name)
        return cache[(leg, name)]
    txt = render(control_rows(legs, load, lambda d: real_metric(d)), arm_rows(legs, load, lambda d: real_metric(d)))
    print(txt)
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="") as f:
            f.write(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
