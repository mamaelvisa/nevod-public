# -*- coding: utf-8 -*-
"""T-670: PLACEBO SEEDS - the random-block distribution as the yardstick of every 'new baskets are blocked or changed' lever.

WHY (docs/tasks.yaml T-670, FINDINGS T-668.1). One placebo seed per threshold is too few (two placebos without GBPCAD mid differ by 41.5
thousand) and the GBPCAD 2016 basket vanishes under ANY perturbation of entry times, so T-660.1, T-667.1 and T-668.1 all read as wins on mid.

MEASURE. The T-668 random block (placebos P1 = run-length shuffle of arm A pair Z=1, P2 of Z=2: same blocked share per side, same stretches,
wrong places) for seeds 0 (T-668's own draw, cached) and 1..N (this task; scripts/t668_price_level.py --placebo-seeds N, legs cached in
logs/t670/pl_*.json.gz) on the early and mid cells. Per leg-era the distribution over seeds of the income delta and the floor delta against the
control; on the 7-leg ONE account (t508 _joint_leg, piggy rule) the same, WITH and WITHOUT GBPCAD (scripts/verdict_table.with_without: the
rule MID_EXCLUDE_RULE). Where the T-668 FILTER arm (A pair Z=1 against P1, A pair Z=2 against P2) falls in it: the share of placebo seeds
the filter beats on the income delta (higher) and on the floor delta (lower), ties counted half.

    python -X utf8 scripts/t670_placebo_seeds.py --report --write docs/reports/T670_placebo_seeds.txt
    python -X utf8 scripts/t670_placebo_seeds.py --self-test

leg:ok - the distributions are per leg-era first; the 7-leg account is reference. table:ok - a distribution table, not a run-result table: its
accounts print through verdict_table.with_without.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

C68 = os.path.join(ROOT, "logs", "t668")
C70 = os.path.join(ROOT, "logs", "t670")
LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid")
REL_FRAC, REL_MIN = 0.25, 3000.0        # a floor drop of more than a quarter of the leg-era control floor and 3000 = the hang is RELEASED
PAIRS = (("P1", "A_p1"), ("P2", "A_p2"))      # placebo, the filter arm it copies


def _legs(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    for leg in d.values():
        if isinstance(leg, dict) and "hours" in leg:
            leg["hours"] = [tuple(h) for h in leg["hours"]]
            leg["cycles"] = [tuple(c) for c in leg["cycles"]]
    return d


def load_cell(sym: str, era: str) -> dict | None:
    """{'years', 'control', 'filter': {P1: leg, P2: leg}, 'plac': {P1: {seed: leg}, P2: {...}}} or None when a cache is missing."""
    p68 = os.path.join(C68, "legs_%s_%s.json.gz" % (sym, era))
    c68 = os.path.join(C68, "cell_%s_%s.json" % (sym, era))
    p70 = os.path.join(C70, "pl_%s_%s.json.gz" % (sym, era))
    if not (os.path.exists(p68) and os.path.exists(c68) and os.path.exists(p70)):
        return None
    with io.open(c68, encoding="utf-8") as f:
        years = json.load(f)["years"]
    l68 = _legs(p68)
    l70 = _legs(p70)
    out = {"years": years, "control": l68["control"], "filter": {pl: l68[arm] for pl, arm in PAIRS},
           "plac": {pl: {0: l68[pl]} for pl, _ in PAIRS}}
    for k, v in l70.items():
        if k == "pin":
            continue
        for pl, _ in PAIRS:
            out["plac"][pl][int(k)] = v[pl]
    return out


def _money(leg_or_legs, years):
    import t640_replica as R
    import t508_floor_levers as F
    leg = F._joint_leg(leg_or_legs) if isinstance(leg_or_legs, list) else leg_or_legs
    return R.money_of(leg, years)


def delta(m: dict, c: dict) -> tuple:
    return m["income"] - c["income"], m["floor"] - c["floor"]


def percentile(val: float, dist: np.ndarray, higher_is_better: bool) -> float:
    """Share of the placebo draws the filter BEATS (ties half): higher income / lower floor is better."""
    d = np.asarray(dist, dtype=float)
    if d.size == 0:
        return float("nan")
    if higher_is_better:
        return float(((d < val).sum() + 0.5 * (d == val).sum()) / d.size)
    return float(((d > val).sum() + 0.5 * (d == val).sum()) / d.size)


def summarize(x: np.ndarray) -> dict:
    x = np.asarray(x, dtype=float)
    return {"n": int(x.size), "min": float(x.min()), "p10": float(np.quantile(x, 0.1)), "med": float(np.median(x)), "p90": float(np.quantile(x, 0.9)),
            "max": float(x.max()), "sd": float(x.std(ddof=1)) if x.size > 1 else float("nan")}


def analyse(syms=LIVE, eras=ERAS) -> dict:
    cells = {(s, e): load_cell(s, e) for e in eras for s in syms}
    out = {"cells": cells, "leg": {}, "acct": {}, "eras": tuple(eras)}
    for (s, e), c in cells.items():
        if c is None:
            continue
        mc = _money(c["control"], c["years"])
        for pl, _arm in PAIRS:
            seeds = sorted(c["plac"][pl])
            di, df = zip(*[delta(_money(c["plac"][pl][sd], c["years"]), mc) for sd in seeds])
            fi, ff = delta(_money(c["filter"][pl], c["years"]), mc)
            rel = lambda f: f < -REL_FRAC * mc["floor"] and f < -REL_MIN
            out["leg"][(s, e, pl)] = {"rel_n": int(sum(rel(x) for x in df)), "rel_filter": bool(rel(ff)), "ctl_flo": mc["floor"], "seeds": len(seeds), "inc": summarize(np.array(di)), "flo": summarize(np.array(df)), "f_inc": fi, "f_flo": ff,
                                      "pc_inc": percentile(fi, np.array(di), True), "pc_flo": percentile(ff, np.array(df), False)}
    import verdict_table as VT
    for e in eras:
        ok = [s for s in syms if cells.get((s, e))]
        if len(ok) < 2:
            continue
        years = cells[(ok[0], e)]["years"]
        for pl, _arm in PAIRS:
            seeds = sorted(set.intersection(*[set(cells[(s, e)]["plac"][pl]) for s in ok]))

            def account(subset, pl=pl, e=e, seeds=seeds, years=years):
                """subset = list of symbols; returns the control money, the filter delta and the per-seed placebo deltas of the joint account."""
                mc = _money([cells[(s, e)]["control"] for s in subset], years)
                fi, ff = delta(_money([cells[(s, e)]["filter"][pl] for s in subset], years), mc)
                pd = [delta(_money([cells[(s, e)]["plac"][pl][sd] for s in subset], years), mc) for sd in seeds]
                di, df = np.array([x[0] for x in pd]), np.array([x[1] for x in pd])
                return {"ctl_inc": mc["income"], "ctl_flo": mc["floor"], "f_inc": fi, "f_flo": ff, "inc": summarize(di), "flo": summarize(df),
                        "pc_inc": percentile(fi, di, True), "pc_flo": percentile(ff, df, False), "seeds": len(seeds)}
            legs = {s: s for s in ok}
            rows = VT.with_without(account, legs, e, always=True)
            # T-671 accept: the account also without EURCAD (the income leg of T-670.1) and without both
            for exc in (("EURCAD",), ("GBPCAD", "EURCAD")):
                rows += VT.with_without(account, legs, e, exclude=exc, always=True)[1:]
            out["acct"][(e, pl)] = rows
    return out


def score(eras=("early", "mid", "ours"), exclude=("GBPCAD",)) -> str:
    """T-671: per seed, how many legs of a leg-era set a random block RELEASES (the REL rule), against the filter's count, with the
    excluded legs left out; and the leg_or_law word of the filter's income effect against the placebo median (effect = filter
    income delta minus the placebo median income delta, per leg). Per leg only - no account money, so it runs in minutes."""
    import leg_or_law as LL
    L = []
    for e in eras:
        for pl, arm in PAIRS:
            per_seed, f_rel, eff = {}, 0, {}
            for s in LIVE:
                c = load_cell(s, e)
                if c is None:
                    continue
                mc = _money(c["control"], c["years"])
                rel = lambda f: f < -REL_FRAC * mc["floor"] and f < -REL_MIN
                fi, ff = delta(_money(c["filter"][pl], c["years"]), mc)
                di = []
                for sd, leg in c["plac"][pl].items():
                    pi, pf = delta(_money(leg, c["years"]), mc)
                    di.append(pi)
                    if s not in exclude:
                        per_seed[sd] = per_seed.get(sd, 0) + int(rel(pf))
                if s not in exclude:
                    f_rel += int(rel(ff))
                eff[s] = fi - float(np.median(di))
            counts = np.array(sorted(per_seed.values()))
            reach = int((counts >= f_rel).sum()) if counts.size else 0
            j = LL.judge(eff, material=3000.0, name="%s %s" % (e, pl))
            L.append("era %-5s %s vs %s | released hangs without %s: filter %d, seeds reaching it %d of %d (seed counts %s) | leg_or_law on income vs placebo median: %s (pos %d of %d, top %s %+.0f)" % (
                e, pl, arm, "+".join(exclude), f_rel, reach, counts.size, dict(zip(*np.unique(counts, return_counts=True))) if counts.size else {},
                j["verdict"], j["pos"], j["n_signed"], j["top_leg"], j["top_effect"]))
            L.append("      per leg effect: " + ", ".join("%s %+.0f" % (k, v) for k, v in eff.items()))
    return "\n".join(L)


def render(A: dict, stamp: str) -> str:
    import verdict_table as VT
    L = []
    P = L.append
    nseed = max((v["seeds"] for v in A["leg"].values()), default=0)
    P("ПРОИСХОЖДЕНИЕ: scripts/t670_placebo_seeds.py (T-670 builder), %s (by date); T-668 random-block placebos P1/P2 for %d seeds per cell (seed 0 = T-668's own draw from logs/t668, seeds 1.. from logs/t670, each cell PINNED: seed 0 P1 re-run equals the cached T-668 income and floor to the unit); filter arms A pair Z=1 / Z=2 from logs/t668; no engine file read." % (stamp, nseed))
    P("")
    P("T-670 PLACEBO SEEDS: the random-block distribution as the yardstick of the price-level filter (T-668.1) and of every lever that blocks or changes new baskets.")
    P("P1 copies arm A pair Z=1 (the same blocked share per side and the same stretches, wrong places), P2 copies Z=2. Deltas are against the control of the same cell (piggy rule, t640 money_of); income and floor are shown apart.")
    P("'filter beats' = the share of placebo seeds the filter beats: on income delta (higher is better) and on floor delta (lower is better), ties half. 50 percent = indistinguishable from a random block.")
    P("")
    P("A. PER LEG-ERA (leg first; the 7-leg account in B is reference). seeds, then income delta [min p10 med p90 max], floor delta [same], filter delta, filter beats.")
    for e in A["eras"]:
        for pl, arm in PAIRS:
            P("")
            P("era %s, %s vs filter %s" % (e, pl, arm))
            P("%-7s %5s | %-40s | %-40s | %9s %9s | %7s %7s" % ("leg", "seeds", "placebo d income  min   p10   med   p90   max", "placebo d floor   min   p10   med   p90   max",
                                                              "filt dInc", "filt dFlo", "beats I", "beats F"))
            for s in LIVE:
                r = A["leg"].get((s, e, pl))
                if not r:
                    continue
                a, b = r["inc"], r["flo"]
                P("%-7s %5d | %8.0f %8.0f %8.0f %8.0f %8.0f | %8.0f %8.0f %8.0f %8.0f %8.0f | %+9.0f %+9.0f | %6.0f%% %6.0f%%" % (
                    s, r["seeds"], a["min"], a["p10"], a["med"], a["p90"], a["max"], b["min"], b["p10"], b["med"], b["p90"], b["max"],
                    r["f_inc"], r["f_flo"], 100 * r["pc_inc"], 100 * r["pc_flo"]))
    P("")
    P("A2. HOW OFTEN A RANDOM BLOCK RELEASES THE LEG-ERA'S HANG (floor drops by more than %.0f percent of the control floor and by more than %.0f): placebo seeds that released it, and whether the filter did." % (100 * REL_FRAC, REL_MIN))
    P("%-7s %-5s %-4s | %8s | %-18s | %s" % ("leg", "era", "pair", "ctl floor", "placebo released", "filter released"))
    for e in A["eras"]:
        for s in LIVE:
            for pl, arm in PAIRS:
                r = A["leg"].get((s, e, pl))
                if r and (r["rel_n"] or r["rel_filter"]):
                    P("%-7s %-5s %-4s | %8.0f | %2d of %2d seeds      | %s" % (s, e, pl, r["ctl_flo"], r["rel_n"], r["seeds"], "yes" if r["rel_filter"] else "no"))
    P("")
    P("B. THE 7-LEG ONE ACCOUNT (t508 _joint_leg), WITH AND WITHOUT GBPCAD (scripts/verdict_table.with_without).")
    for e in A["eras"]:
        for pl, arm in PAIRS:
            rows = A["acct"].get((e, pl))
            if not rows:
                continue
            P("")
            P("era %s, %s vs filter %s" % (e, pl, arm))
            for label, r in rows:
                P("  %-24s control income %.0f floor %.0f | seeds %d" % (label, r["ctl_inc"], r["ctl_flo"], r["seeds"]))
                P("      placebo d income  min %8.0f p10 %8.0f med %8.0f p90 %8.0f max %8.0f (sd %.0f)" % (
                    r["inc"]["min"], r["inc"]["p10"], r["inc"]["med"], r["inc"]["p90"], r["inc"]["max"], r["inc"]["sd"]))
                P("      placebo d floor   min %8.0f p10 %8.0f med %8.0f p90 %8.0f max %8.0f (sd %.0f)" % (
                    r["flo"]["min"], r["flo"]["p10"], r["flo"]["med"], r["flo"]["p90"], r["flo"]["max"], r["flo"]["sd"]))
                P("      FILTER %s: d income %+.0f (beats %.0f%% of placebo seeds), d floor %+.0f (beats %.0f%%)" % (
                    arm, r["f_inc"], 100 * r["pc_inc"], r["f_flo"], 100 * r["pc_flo"]))
    P("")
    P(VT.MID_EXCLUDE_RULE)
    P("")
    P("CAVEATS")
    P("1. ГРАНИЦА КОРПУСА: %d seeds per cell is a distribution of the placebo's own draw, not of the corpus: one tape, one year-by-year history per leg-era; the percentile of the filter is read against it, and seeds are not independent of the shared control." % nseed)
    P("2. ГРАНИЦА КОРПУСА: the 7 legs share dates and currencies (three CAD legs, JPY), so the 7-leg account is fewer independent paths than seven.")
    P("3. DEBT T-653: the kernel is the T-653 replica carried by T-660/T-668 (pinned to the engine document within 0.1 percent per cell in T-668); any replica gap is owned by T-653.")
    if "ours" in A["eras"]:
        P("4. ГРАНИЦА КОРПУСА: 'ours' is the champions' own window (in-sample): the filter's place there is reported, never read as evidence for the lever.")
    else:
        P("4. 'ours' (the champions' window, in-sample) is not in this report (--eras).")
    return "\n".join(L)


def self_test() -> int:
    bad = []
    d = np.array([1.0, 2.0, 3.0, 4.0])
    if abs(percentile(2.5, d, True) - 0.5) > 1e-9 or abs(percentile(2.5, d, False) - 0.5) > 1e-9:
        bad.append("percentile at the median")
    if abs(percentile(10.0, d, True) - 1.0) > 1e-9 or abs(percentile(0.0, d, False) - 1.0) > 1e-9 or abs(percentile(3.0, d, True) - 0.625) > 1e-9:
        bad.append("percentile extremes or ties")
    s = summarize(np.arange(11.0))
    if s["min"] != 0 or s["max"] != 10 or s["med"] != 5 or abs(s["p10"] - 1.0) > 1e-9:
        bad.append("summarize")
    if delta({"income": 10.0, "floor": 4.0}, {"income": 3.0, "floor": 5.0}) != (7.0, -1.0):
        bad.append("delta")
    import verdict_table as VT
    if VT._self_test() != 0:
        bad.append("verdict_table.with_without")
    print("t670 self-test: %s" % ("FAILED: " + "; ".join(bad) if bad else "ok"))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--score", action="store_true", help="T-671: released-hang counts per seed and the leg_or_law word (per leg, fast)")
    ap.add_argument("--eras", default="early,mid", help="comma list of early, mid, ours (T-671 added ours)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.score:
        txt = score(eras=tuple(a.eras.split(",")))
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt + "\n")
        return 0
    if a.report:
        import t640_replica as R
        txt = render(analyse(eras=tuple(a.eras.split(","))), R._stamp())
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt + "\n")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
