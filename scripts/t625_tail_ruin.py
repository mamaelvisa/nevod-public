"""T-625: TAIL COINCIDENCE OF THE LIVE LEGS AND RUIN OF THE PORTFOLIO BY BLOCK RESAMPLING - zero engine, existing documents only.

WHY (operator, 01.11.2026). The floor of the portfolio is held by ONE event for 6 legs of 21 (five CHF/JPY crosses on 2024-08-05) and the joint
floor sits x1.44-1.98 below the sum of the leg floors (T-508.2), yet the leg correlation in the TAIL and the ruin by resampling were never
measured (map row 10). A portfolio whose worst events do not coincide needs less deposit without touching any lever.

WHAT IT READS. The same three era views every pair comparison reads (scripts/t508_floor_levers._era_views over era_docs): 'ours' = the T215
robo champion CONTROL card (run_catalog/T215_ROBO_<SYM>__p<run>/control.json, 2022-06..2026-07, lab view), 'early' = the clean-started common
window 2010-05-20..2014-12-01 and 'mid' = 2015-01-20..2022-05-01 of logs/t485_hist (the pair's own run cut at the common dates when the clean
common run is not saved - t508 rule). The leg is F._leg(doc): hours = (epoch, floating, margin) with floating = the two sides' floating_close
carried over closed hours (T-522) and margin = the sum of the two sides' margin_close carried (T-525, lab view: no hedge rule); cycles =
(close epoch, profit). The CURVE FIELD of every number below is this hour-close floating; the within-hour minimum (floating_min) is NOT used.

WHAT IT COUNTS.
  (1) coincidence: per leg and era the 5 worst DAYS (the daily minimum of the hour-close floating, marks at least 7 days apart so that one
      hanging basket is one mark); a pair of legs COINCIDES when any mark of one lies within 3 days of any mark of the other; the share of the
      21 pairs that coincide is the pooled number (reference), the matrix of day gaps is the verdict.
  (2) ruin: the joint leg (hours summed over the legs on the intersection of their hour grids, cycles merged in one chronology) is cut into
      calendar days; a synthetic year is 365 days drawn in blocks of 20 / 60 / 120 consecutive days (fixed-length block bootstrap of the LEVEL
      curve: the floating jumps at a block seam, which is named as a limit); each synthetic year runs through the piggy-bank machine
      (scripts/t268_mutual_aid.withdrawal_machine, mode tp: every TP leaves at once, losses stay, stop-out at 50 percent of the margin) at
      deposits x1 / x2 / x3 of the our-tape joint floor (the piggy floor, t354_short_ladder.piggy_capital on the joint leg). Ruin per year is the
      share of synthetic years the machine does not survive. Both directions of the split of our tape (deposit from half A, paths from half B,
      and the reverse), and the two history eras at the our-tape deposits.
  (3) the 5-leg subset with the FEWEST coinciding pairs (a structural sign of the tape, lawful to rank; tie-break: the largest smallest gap)
      chosen on one half and judged on the other, against the 7-leg joint floor scaled 5/7 and against the distribution of ALL 21 subsets (the
      exact random-5 control); its ruin at its own floor with 5 random subsets as the control.

    python -X utf8 scripts/t625_tail_ruin.py --report --write docs/reports/T625_tail_ruin.txt [--n 200] [--seed 1]
    python -X utf8 scripts/t625_tail_ruin.py --report --n 20 --quick          # the judged mini-run: 2 legs, few paths
    python -X utf8 scripts/t625_tail_ruin.py --self-test
"""
import argparse
import datetime as dt
import io
import itertools
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("ours", "early", "mid")
DAY = 86400
WORST_K = 5                  # worst marks per leg
SEP_DAYS = 7                 # one hanging basket is one mark
NEAR_DAYS = 3                # the coincidence window of the task
BLOCKS = (20, 60, 120)
MULTS = (1.0, 2.0, 3.0)
MULTS_SCAN = (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0)   # block 60 only: the deposit at which ruin per year drops below 10 percent
OWN_MULTS = (1.0, 1.5, 2.0, 3.0)                          # block 60, a history era at multiples of ITS OWN joint floor
STOP_OUT = 50.0              # Robo's level (lab view runs at the same leverage 500)
YEAR_DAYS = 365
SHOCK = "2024-08-05"         # the yen carry unwind: the event of prediction (1)
RUIN_TARGET = 10.0           # percent per year, accept (6)
CACHE = os.path.join(ROOT, "logs", "t625", "cells.json")
# A DEBT of the method itself, owned by T-625 (printed in every report): the bootstrap resamples the LEVEL of the floating, so a synthetic year can
# never float deeper than the worst hour of its source window - only unpaid closed losses can add up across blocks. Ruin at x1 of the source's own
# floor is therefore close to 0 by construction, and the deposit "where ruin per year < 10 percent" is bounded by the observed floor.
METHOD_DEBTS = ["T-625 (method): level bootstrap cannot float deeper than the source's worst hour, so ruin at x1 of the own floor is ~0 by construction; "
                "cure = resample basket EVENTS (each cycle's open-to-close floating path as one unit, re-stacked on a synthetic clock) instead of hour levels, "
                "zero engine, about 1-2 hours of instrument work plus a judged mini-run; until then the own-tape ruin numbers are a lower bound"]


# ----------------------------------------------------------------------------- loading (t508 views, no engine)
def _ep(s) -> int:
    return int(dt.datetime.strptime(str(s)[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def _date(epoch) -> str:
    return dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc).strftime("%Y-%m-%d")


def load_eras(symbols=LIVE, log=print) -> dict:
    """{sym: {era: leg}} with leg = {hours, cycles, window}; an era the pair has no document for is absent (a DEBT, never fabricated)."""
    import t508_floor_levers as F
    out = {}
    for sym in symbols:
        out[sym] = {}
        try:
            views = F._era_views(F.era_docs(sym, with_cards=True))
        except F.NoCommonRun as exc:
            log("[t625] %s: %s" % (sym, exc))
            views = {}
        for era, doc in views.items():
            a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
            leg = F._cut(F._leg(doc), a, b)
            leg["window"] = [doc["window"][0], doc["window"][1]]
            leg["source"] = os.path.relpath(doc.get("_path") or "", ROOT) if doc.get("_path") else "card"
            out[sym][era] = leg
        log("[t625] %s: eras %s" % (sym, ",".join(sorted(out[sym]))))
    return out


# ----------------------------------------------------------------------------- (1) worst marks and coincidence
def day_of(epoch) -> int:
    return int(epoch) // DAY


def daily_min(leg: dict) -> list:
    """[(day, floating)] - the lowest hour-close floating of every calendar day, days in order."""
    acc = {}
    for e, fl, _mg in leg["hours"]:
        d = day_of(e)
        if d not in acc or fl < acc[d]:
            acc[d] = fl
    return sorted(acc.items())


def worst_marks(leg: dict, k: int = WORST_K, sep: int = SEP_DAYS) -> list:
    """The k worst days, each at least `sep` days from every mark already taken (one hanging basket = one mark); [(day, floating)]."""
    out = []
    for d, fl in sorted(daily_min(leg), key=lambda x: (x[1], x[0])):
        if all(abs(d - m) >= sep for m, _f in out):
            out.append((d, fl))
        if len(out) >= k:
            break
    return out


def gap_days(marks_a: list, marks_b: list) -> int:
    """The smallest day distance between a mark of one leg and a mark of the other."""
    return min(abs(a - b) for a, _x in marks_a for b, _y in marks_b) if marks_a and marks_b else 10 ** 6


def coincidence(marks: dict, within: int = NEAR_DAYS) -> dict:
    """marks = {sym: [(day, fl)]}; {'gaps': {(a, b): gap}, 'coinc': n pairs within, 'pairs': n, 'share': percent}."""
    syms = sorted(marks)
    gaps = {(a, b): gap_days(marks[a], marks[b]) for a, b in itertools.combinations(syms, 2)}
    n = sum(1 for g in gaps.values() if g <= within)
    return {"gaps": gaps, "coinc": n, "pairs": len(gaps), "share": (100.0 * n / len(gaps)) if gaps else 0.0}


def coinc_of(syms, gaps: dict, within: int = NEAR_DAYS) -> int:
    """Coinciding pairs inside a subset, from the full gap matrix."""
    return sum(1 for a, b in itertools.combinations(sorted(syms), 2) if gaps[(a, b)] <= within)


def min_gap_of(syms, gaps: dict) -> int:
    return min(gaps[(a, b)] for a, b in itertools.combinations(sorted(syms), 2))


# ----------------------------------------------------------------------------- joint leg, floor, halves
def joint_leg(legs: dict) -> dict:
    """The portfolio as ONE leg: hours on the intersection of the legs' hour grids (floating and margin summed), cycles merged in time."""
    if not legs:
        return {"hours": [], "cycles": []}
    grids = [set(h[0] for h in lg["hours"]) for lg in legs.values()]
    common = set.intersection(*grids)
    fl, mg = {}, {}
    for lg in legs.values():
        for e, f, m in lg["hours"]:
            if e in common:
                fl[e] = fl.get(e, 0.0) + f
                mg[e] = mg.get(e, 0.0) + m
    hours = [(e, fl[e], mg[e]) for e in sorted(common)]
    lo, hi = (hours[0][0], hours[-1][0]) if hours else (0, 0)
    cycles = sorted((c for lg in legs.values() for c in lg["cycles"] if lo <= c[0] <= hi), key=lambda c: c[0])
    return {"hours": hours, "cycles": cycles}


def machine(leg: dict, capital: float, track: list = None) -> dict:
    import t268_mutual_aid as M
    return M.withdrawal_machine({"J": leg}, capital=capital, mode="tp", stop_out_pct=STOP_OUT, track=track)


def deficit_at_worst(leg: dict, capital: float) -> float:
    """Unpaid losses sitting on the account (capital - balance) at the hour of the worst floating, on the REAL path at this deposit: the part of
    the floor that a fresh synthetic year does not carry (the piggy bank keeps a loss until later TPs cover it)."""
    if not leg["hours"]:
        return 0.0
    tr = []
    machine(leg, capital, track=tr)
    e_w = min(leg["hours"], key=lambda h: h[1])[0]
    bal = next((b for e, _eq, b, _c in tr if e == e_w), capital)
    return capital - bal


def floor_of(leg: dict) -> float:
    """The piggy floor of a leg: the least deposit the machine survives with (bisection, t354_short_ladder.piggy_capital)."""
    import t354_short_ladder as S
    return S.piggy_capital(leg, machine=lambda _legs, c: machine(leg, c))


def cut(leg: dict, a: int, b: int) -> dict:
    return {"hours": [h for h in leg["hours"] if a <= h[0] < b], "cycles": [c for c in leg["cycles"] if a <= c[0] < b]}


def halves(leg: dict) -> tuple:
    """(A, B) by the midpoint of the hour grid; B starts mid-basket (the same for every arm it is compared with)."""
    if not leg["hours"]:
        return cut(leg, 0, 0), cut(leg, 0, 0)
    lo, hi = leg["hours"][0][0], leg["hours"][-1][0] + 1
    mid = (lo + hi) // 2
    return cut(leg, lo, mid), cut(leg, mid, hi)


def income_of(leg: dict) -> float:
    """Liquidation-style income: closed cycles plus the terminal floating (t508.measure)."""
    return sum(p for _t, p in leg["cycles"]) + (leg["hours"][-1][1] if leg["hours"] else 0.0)


# ----------------------------------------------------------------------------- (2) block bootstrap
def by_day(leg: dict) -> list:
    """[{day, hours: [(offset, fl, mg)], cycles: [(offset, profit)]}] - the calendar days of the leg in order (hours of the grid only)."""
    days = {}
    for e, fl, mg in leg["hours"]:
        d = day_of(e)
        days.setdefault(d, {"day": d, "hours": [], "cycles": []})["hours"].append((e - d * DAY, fl, mg))
    for t, p in leg["cycles"]:
        d = day_of(t)
        if d in days:
            days[d]["cycles"].append((t - d * DAY, p))
    return [days[d] for d in sorted(days)]


def resample(days: list, block: int, rng: random.Random, n_days: int = YEAR_DAYS) -> dict:
    """One synthetic year: blocks of `block` consecutive source days, starts drawn uniformly, concatenated and re-dated from day 0."""
    if not days:
        return {"hours": [], "cycles": []}
    block = max(1, min(block, len(days)))
    hours, cycles, pos = [], [], 0
    while pos < n_days:
        start = rng.randrange(0, len(days) - block + 1)
        for d in days[start:start + block]:
            if pos >= n_days:
                break
            base = pos * DAY
            hours.extend((base + off, fl, mg) for off, fl, mg in d["hours"])
            cycles.extend((base + off, p) for off, p in d["cycles"])
            pos += 1
    return {"hours": hours, "cycles": cycles}


def ruin(days: list, capitals: list, block: int, n: int, seed: int, year_days: int = YEAR_DAYS) -> dict:
    """{capital: percent of synthetic years the piggy machine dies in}; the same n paths judge every deposit (common random numbers)."""
    rng = random.Random(seed * 1000003 + block)
    died = {c: 0 for c in capitals}
    for _i in range(n):
        path = resample(days, block, rng, n_days=year_days)
        for c in capitals:
            if machine(path, c)["dead_at"] is not None:
                died[c] += 1
    return {c: (100.0 * died[c] / n if n else 0.0) for c in capitals}


# ----------------------------------------------------------------------------- (3) subsets
def subsets(syms, k: int = 5) -> list:
    return [tuple(s) for s in itertools.combinations(sorted(syms), k)]


def choose_subset(syms, gaps: dict, k: int = 5, within: int = NEAR_DAYS) -> tuple:
    """The k-subset with the fewest coinciding pairs; ties go to the largest smallest gap, then the name. A STRUCTURAL sign of the tape, not a
    searched metric (CLAUDE.md ranking rule: a structural sign may be ranked); the rank transfer is still measured (spearman) in the report."""
    # rank:ok - structural sign (coinciding pairs of worst days), not an income/floor metric; transfer measured by rank_signal.spearman in the report
    return min(subsets(syms, k), key=lambda s: (coinc_of(s, gaps, within), -min_gap_of(s, gaps), s))


# ----------------------------------------------------------------------------- facts
def leg_facts(leg: dict) -> dict:
    marks = worst_marks(leg)
    w = min(leg["hours"], key=lambda h: h[1]) if leg["hours"] else (0, 0.0, 0.0)
    return {"floor": floor_of(leg), "income": income_of(leg), "trades": len(leg["cycles"]), "hours": len(leg["hours"]),
            "worst": w[1], "worst_at": _date(w[0]), "marks": [(_date(d * DAY), fl) for d, fl in marks], "mark_days": marks,
            "window": leg.get("window"), "source": leg.get("source", "")}


def build(eras: dict, n: int = 200, seed: int = 1, log=print, blocks=BLOCKS, controls: int = 5, year_days: int = YEAR_DAYS) -> dict:
    """Every number of the report (slow part: the floors and the bootstrap); pure data, rendered by render()."""
    syms = sorted(eras)
    out = {"n": n, "seed": seed, "blocks": list(blocks), "syms": syms, "legs": {}, "coinc": {}, "joint": {}, "ruin": {}, "subset": {}}
    # per leg, per era
    for sym in syms:
        out["legs"][sym] = {}
        for era in ERAS:
            if era in eras[sym]:
                out["legs"][sym][era] = leg_facts(eras[sym][era])
        log("[t625] facts %s" % sym)
    # coincidence per era
    for era in ERAS:
        marks = {s: out["legs"][s][era]["mark_days"] for s in syms if era in out["legs"][s]}
        if len(marks) >= 2:
            c = coincidence(marks)
            c1 = coincidence({s: m[:1] for s, m in marks.items()})
            out["coinc"][era] = {"gaps": {"%s-%s" % k: v for k, v in c["gaps"].items()}, "coinc": c["coinc"], "pairs": c["pairs"],
                                 "share": c["share"], "share_rank1": c1["share"], "legs": sorted(marks)}
    # joint legs per era (full), halves of ours
    jl = {era: joint_leg({s: eras[s][era] for s in syms if era in eras[s]}) for era in ERAS}
    jl = {e: l for e, l in jl.items() if l["hours"]}
    ja, jb = halves(jl["ours"]) if "ours" in jl else (None, None)
    for era, leg in jl.items():
        fl0 = floor_of(leg)
        out["joint"][era] = {"floor": fl0, "income": income_of(leg), "trades": len(leg["cycles"]), "hours": len(leg["hours"]),
                            "deficit_at_worst": deficit_at_worst(leg, fl0),
                            "worst": min(h[1] for h in leg["hours"]), "worst_at": _date(min(leg["hours"], key=lambda h: h[1])[0]),
                            "window": [_date(leg["hours"][0][0]), _date(leg["hours"][-1][0])],
                            "sum_leg_floors": sum(out["legs"][s][era]["floor"] for s in syms if era in out["legs"][s])}
        log("[t625] joint %s floor %.0f" % (era, out["joint"][era]["floor"]))
    if ja is not None:
        out["joint"]["A"] = {"floor": floor_of(ja), "window": [_date(ja["hours"][0][0]), _date(ja["hours"][-1][0])], "trades": len(ja["cycles"])}
        out["joint"]["B"] = {"floor": floor_of(jb), "window": [_date(jb["hours"][0][0]), _date(jb["hours"][-1][0])], "trades": len(jb["cycles"])}
    # (3) subset by non-coincidence: chosen on one half of ours, judged on the other; all 21 subsets as the exact random control
    if ja is not None and len(syms) >= 6:
        import rank_signal as RS
        half_legs = {}
        for s in syms:
            if "ours" in eras[s]:
                half_legs[s] = halves(eras[s]["ours"])
        gaps_half, floors_half = {}, {}
        for i, name in enumerate("AB"):
            marks = {s: worst_marks(half_legs[s][i]) for s in half_legs}
            gaps_half[name] = coincidence(marks)["gaps"]
            floors_half[name] = {sub: floor_of(joint_leg({s: half_legs[s][i] for s in sub})) for sub in subsets(half_legs)}
            log("[t625] subset floors on half %s done" % name)
        full_gaps = {tuple(k.split("-")): v for k, v in out["coinc"]["ours"]["gaps"].items()}
        chosen_full = choose_subset(syms, full_gaps)
        res = {"chosen_full": list(chosen_full), "coinc_full": coinc_of(chosen_full, full_gaps), "dirs": {}}
        for sel, jud in (("A", "B"), ("B", "A")):
            chosen = choose_subset(syms, gaps_half[sel])
            fj = floors_half[jud]
            allf = sorted(fj.values())
            seven = out["joint"][jud]["floor"] * 5.0 / 7.0
            # the pre-check of the ranking actually performed: the structural sign on the selection half against the judged floor
            cands = subsets(syms)
            a = [float(coinc_of(s, gaps_half[sel])) for s in cands]
            b = [fj[s] for s in cands]
            rho = RS.spearman(a, b)
            res["dirs"]["%s->%s" % (sel, jud)] = {
                "chosen": list(chosen), "coinc_sel": coinc_of(chosen, gaps_half[sel]), "coinc_jud": coinc_of(chosen, gaps_half[jud]),
                "floor_jud": fj[chosen], "floor_sel": floors_half[sel][chosen], "seven_scaled": seven,
                "below_seven_pct": (100.0 * (1.0 - fj[chosen] / seven)) if seven else 0.0,
                "control_median": allf[len(allf) // 2], "control_min": allf[0], "control_max": allf[-1],
                "rank_of_chosen": 1 + sum(1 for v in allf if v < fj[chosen]), "n_subsets": len(allf),
                "beats_control": fj[chosen] < allf[len(allf) // 2], "rho_coinc_vs_floor": rho,
                "trades_jud": len(joint_leg({s: half_legs[s]["AB".index(jud)] for s in chosen})["cycles"])}
        # the chosen-on-full subset on the two history eras (true out-of-sample): its floor against the 7-leg floor scaled and the 21 subsets
        for era in ("early", "mid"):
            if era not in jl:
                continue
            fl_era = {sub: floor_of(joint_leg({s: eras[s][era] for s in sub})) for sub in subsets(syms) if all(era in eras[s] for s in sub)}
            if chosen_full in fl_era:
                allf = sorted(fl_era.values())
                res["dirs"]["ours->%s" % era] = {
                    "chosen": list(chosen_full), "coinc_sel": res["coinc_full"],
                    "coinc_jud": coinc_of(chosen_full, {tuple(k.split("-")): v for k, v in out["coinc"][era]["gaps"].items()}) if era in out["coinc"] else None,
                    "floor_jud": fl_era[chosen_full], "seven_scaled": out["joint"][era]["floor"] * 5.0 / 7.0,
                    "below_seven_pct": 100.0 * (1.0 - fl_era[chosen_full] / (out["joint"][era]["floor"] * 5.0 / 7.0)),
                    "control_median": allf[len(allf) // 2], "control_min": allf[0], "control_max": allf[-1],
                    "rank_of_chosen": 1 + sum(1 for v in allf if v < fl_era[chosen_full]), "n_subsets": len(allf),
                    "beats_control": fl_era[chosen_full] < allf[len(allf) // 2],
                    "trades_jud": len(joint_leg({s: eras[s][era] for s in chosen_full})["cycles"])}
            log("[t625] subset floors on %s done" % era)
        out["subset"] = res
    # (2) ruin by block bootstrap: 7 legs, the chosen 5 (at its own floor), random-5 controls
    ports = {"live7": tuple(syms)}
    if out["subset"]:
        ports["best5"] = tuple(out["subset"]["chosen_full"])
        rng = random.Random(seed)
        pool = [s for s in subsets(syms) if s != ports["best5"]]
        for i, s in enumerate(rng.sample(pool, min(controls, len(pool)))):
            ports["rand5_%d" % (i + 1)] = s
    for pname, members in ports.items():
        pj = {era: joint_leg({s: eras[s][era] for s in members if era in eras[s]}) for era in ERAS}
        pj = {e: l for e, l in pj.items() if l["hours"] and all(era_has(eras, s, e) for s in members)}
        base = floor_of(pj["ours"]) if "ours" in pj else None
        cells = {"members": list(members), "base_floor": base, "cells": {}}
        if base is None:
            out["ruin"][pname] = cells
            continue
        full_grid = pname in ("live7", "best5")
        for era, leg in pj.items():
            days = by_day(leg)
            for block in (blocks if full_grid else (60,)):
                mults = MULTS_SCAN if (block == 60 and full_grid) else MULTS
                r = ruin(days, [base * m for m in mults], block, n, seed, year_days=year_days)
                for m in mults:
                    cells["cells"]["%s|%d|%g" % (era, block, m)] = r[base * m]
                log("[t625] ruin %s %s block %d: %s" % (pname, era, block, " ".join("x%g=%.1f" % (m, r[base * m]) for m in mults)))
        if full_grid:
            # the history eras at multiples of their OWN joint floor (block 60): the our-tape deposit is 6-10 times below them, so the
            # question "at which deposit is ruin per year below 10 percent on that era" needs the era's own scale
            cells["own_floor"] = {}
            for era, leg in pj.items():
                if era == "ours":
                    continue
                own = floor_of(leg)
                cells["own_floor"][era] = own
                r = ruin(by_day(leg), [own * m for m in OWN_MULTS], 60, n, seed, year_days=year_days)
                for m in OWN_MULTS:
                    cells["cells"]["%s@own|60|%g" % (era, m)] = r[own * m]
                log("[t625] ruin %s %s at its own floor %.0f: %s" % (pname, era, own, " ".join("x%g=%.1f" % (m, r[own * m]) for m in OWN_MULTS)))
        if "ours" in pj and full_grid:
            pa, pb = halves(pj["ours"])
            for sel, jud, src in (("A", "B", pb), ("B", "A", pa)):
                fsel = floor_of(pa if sel == "A" else pb)
                days = by_day(src)
                for block in blocks:
                    r = ruin(days, [fsel * m for m in MULTS], block, n, seed, year_days=year_days)
                    for m in MULTS:
                        cells["cells"]["%s->%s|%d|%g" % (sel, jud, block, m)] = r[fsel * m]
                cells["floor_%s" % sel] = fsel
                log("[t625] ruin %s %s->%s done" % (pname, sel, jud))
        cells["trades"] = {era: len(l["cycles"]) for era, l in pj.items()}
        out["ruin"][pname] = cells
    return out


def load_cache(path: str) -> tuple:
    """(facts, debts) from the JSON written by --write: the mark days come back as lists, which every consumer indexes the same way."""
    with io.open(path, encoding="utf-8") as fh:
        f = json.load(fh)
    return f, [d for d in f.get("debts") or [] if d not in METHOD_DEBTS]


def era_has(eras: dict, sym: str, era: str) -> bool:
    return era in eras.get(sym, {})


def below_target(cells: dict, era: str, block: int = 60, target: float = RUIN_TARGET, mults=MULTS_SCAN):
    """The smallest deposit multiplier of the scan at which ruin per year is below the target; None when none of the scan reaches it."""
    for m in mults:
        v = cells.get("%s|%d|%g" % (era, block, m))
        if v is not None and v < target:
            return m
    return None


# ----------------------------------------------------------------------------- predictions
def score(f: dict) -> list:
    """(id, p, verdict, evidence) for predict_1101 (1)-(6) - the text of the registry, never changed here."""
    rows = []
    shock = day_of(_ep(SHOCK))
    legs = f["legs"]
    near = [s for s in f["syms"] if "ours" in legs[s] and abs(legs[s]["ours"]["mark_days"][0][0] - shock) <= NEAR_DAYS]
    rows.append((1, 0.70, "HIT" if len(near) >= 4 else "MISS", "%d of %d legs have their worst our-tape day within 3 days of %s: %s" % (len(near), len(f["syms"]), SHOCK, ",".join(near) or "-")))
    d = f.get("subset", {}).get("dirs", {})
    oos = [d[k] for k in ("A->B", "B->A") if k in d]
    if oos:
        ok = all(x["below_seven_pct"] >= 25.0 for x in oos)
        rows.append((2, 0.60, "HIT" if ok else "MISS", "chosen-5 floor below the 7-leg floor x5/7 by " + ", ".join("%s %.0f%%" % (k, d[k]["below_seven_pct"]) for k in ("A->B", "B->A") if k in d) + " (scored on the judged halves; the full-tape in-sample number is in the table)"))
        ok3 = all(x["beats_control"] for x in oos)
        rows.append((3, 0.55, "HIT" if ok3 else "MISS", "chosen-5 against the median of all 21 subsets: " + ", ".join("%s %s (rank %d of %d)" % (k, "wins" if d[k]["beats_control"] else "loses", d[k]["rank_of_chosen"], d[k]["n_subsets"]) for k in ("A->B", "B->A") if k in d)))
    else:
        rows.append((2, 0.60, "NOT SCORED", "no split result"))
        rows.append((3, 0.55, "NOT SCORED", "no split result"))
    c = f.get("ruin", {}).get("live7", {}).get("cells", {})
    v1 = c.get("ours|60|1")
    rows.append((4, 0.65, ("HIT" if v1 > 30.0 else "MISS") if v1 is not None else "NOT SCORED", "ruin per year at x1 on our tape, block 60: %s" % ("%.1f%%" % v1 if v1 is not None else "-")))
    v3o, v3m = c.get("ours|60|3"), c.get("mid|60|3")
    if v3o is not None and v3m is not None:
        rows.append((5, 0.60, "HIT" if (v3o < 10.0 and v3m > 25.0) else "MISS", "ruin at x3, block 60: ours %.1f%% (needs < 10), mid %.1f%% (needs > 25)" % (v3o, v3m)))
    else:
        rows.append((5, 0.60, "NOT SCORED", "a cell is missing"))
    co = f.get("coinc", {})
    if "ours" in co and ("early" in co or "mid" in co):
        hist = [co[e]["share"] for e in ("early", "mid") if e in co]
        ok6 = all(h < co["ours"]["share"] for h in hist)
        rows.append((6, 0.50, "HIT" if ok6 else "MISS", "coincidence share (5 marks, 3 days): ours %.0f%%, " % co["ours"]["share"] + ", ".join("%s %.0f%%" % (e, co[e]["share"]) for e in ("early", "mid") if e in co)))
    else:
        rows.append((6, 0.50, "NOT SCORED", "an era is missing"))
    return rows


# ----------------------------------------------------------------------------- report
def _m(v) -> str:
    return "-" if v is None else ("%.0f" % v)


def render(f: dict, stamp: str, debts: list = None) -> str:
    L = ["T-625: TAIL COINCIDENCE OF THE LIVE LEGS AND RUIN BY BLOCK RESAMPLING (zero engine)",
         "ПРОИСХОЖДЕНИЕ: scripts/t625_tail_ruin.py --report, %s; curve field = hour-close floating of the T215 robo champion CONTROL cards (ours, run_catalog/T215_ROBO_<SYM>__p<run>/control.json) and of logs/t485_hist common-window documents (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01), read through t508_floor_levers._era_views / _leg; money rule = piggy bank (t268_mutual_aid.withdrawal_machine mode tp, stop-out %.0f%%); paths per cell n=%d, seed %d." % (stamp, STOP_OUT, f["n"], f["seed"]),
         ""]
    syms = f["syms"]
    L.append("1. PER LEG FIRST: floor (piggy), income (liquidation), trades, the worst hour and the 5 worst days (daily min of the floating, marks >= %d days apart)" % SEP_DAYS)
    for sym in syms:
        for era in ERAS:
            x = f["legs"][sym].get(era)
            if not x:
                L.append("  %-7s %-5s  NO DOCUMENT" % (sym, era))
                continue
            L.append("  %-7s %-5s %s..%s floor %7s income %7s trades %5d worst %8.0f at %s | marks: %s" % (
                sym, era, x["window"][0], x["window"][1], _m(x["floor"]), _m(x["income"]), x["trades"], x["worst"], x["worst_at"],
                "  ".join("%s(%.0f)" % (d, v) for d, v in x["marks"])))
    L.append("")
    L.append("2. COINCIDENCE MATRIX per era: the smallest day gap between the worst marks of two legs; * = within %d days" % NEAR_DAYS)
    for era in ERAS:
        c = f["coinc"].get(era)
        if not c:
            L.append("  %s: NO MATRIX" % era)
            continue
        legs = c["legs"]
        L.append("  era %s (%d legs): coinciding pairs %d of %d = %.0f%% (rank-1 marks only: %.0f%%)" % (era, len(legs), c["coinc"], c["pairs"], c["share"], c["share_rank1"]))
        L.append("    %-7s" % "" + "".join("%8s" % s[:7] for s in legs))
        for a in legs:
            row = []
            for b in legs:
                if a == b:
                    row.append("%8s" % ".")
                else:
                    g = c["gaps"].get("%s-%s" % tuple(sorted((a, b))))
                    row.append("%7d%s" % (g, "*" if g <= NEAR_DAYS else " "))
            L.append("    %-7s" % a + "".join(row))
    L.append("  pooled shares are REFERENCE; the per-pair gaps are the verdict.")
    L.append("")
    L.append("3. JOINT LEG per era (7 legs on one account, hours on the common grid): floor against the sum of leg floors")
    for era in ERAS:
        j = f["joint"].get(era)
        if j:
            L.append("  %-5s %s..%s joint floor %7s  sum of leg floors %7s  ratio %.2f  income %7s trades %5d worst %8.0f at %s  unpaid losses on the account at that hour (real path at the floor) %s" % (
                era, j["window"][0], j["window"][1], _m(j["floor"]), _m(j["sum_leg_floors"]), (j["sum_leg_floors"] / j["floor"]) if j["floor"] else 0.0, _m(j["income"]), j["trades"], j["worst"], j["worst_at"], _m(j.get("deficit_at_worst"))))
    for h in ("A", "B"):
        j = f["joint"].get(h)
        if j:
            L.append("  half %s %s..%s joint floor %7s trades %5d" % (h, j["window"][0], j["window"][1], _m(j["floor"]), j["trades"]))
    L.append("")
    L.append("4. RUIN PER YEAR (percent of synthetic years the piggy machine dies in) by block bootstrap; deposit = multiple of the OUR-TAPE joint floor of the portfolio")
    for pname, r in f["ruin"].items():
        if r.get("base_floor") is None:
            L.append("  %s: no our-tape joint leg" % pname)
            continue
        L.append("  portfolio %s = %s; base floor (ours) %s; trades %s" % (pname, ",".join(r["members"]), _m(r["base_floor"]), " ".join("%s %d" % kv for kv in sorted(r.get("trades", {}).items()))))
        keys = sorted(r["cells"], key=lambda k: (k.split("|")[0], int(k.split("|")[1]), float(k.split("|")[2])))
        groups = {}
        for k in keys:
            src, blk, m = k.split("|")
            if src.endswith("@own"):
                continue                            # rendered below with the era's own floor
            groups.setdefault((src, int(blk)), []).append((float(m), r["cells"][k]))
        for (src, blk), vals in sorted(groups.items(), key=lambda kv: (ERAS.index(kv[0][0]) if kv[0][0] in ERAS else 9, kv[0][0], kv[0][1])):
            tag = src if src in ERAS else "split %s (deposit from the floor of half %s = %s, paths from half %s)" % (src, src[0], _m(r.get("floor_%s" % src[0])), src[-1])
            L.append("    %-6s block %3d: %s" % (tag if src in ERAS else src, blk, "  ".join("x%g=%5.1f%%" % (m, v) for m, v in vals)) + ("" if src in ERAS else "   [%s]" % tag))
        if pname in ("live7", "best5"):
            for era in ERAS:
                m = below_target(r["cells"], era)
                L.append("    deposit at which ruin per year < %.0f%% on %s (block 60 scan): %s" % (RUIN_TARGET, era, ("x%g = %s" % (m, _m(r["base_floor"] * m))) if m else "NOT REACHED within x%g" % MULTS_SCAN[-1]))
            for era, own in sorted((r.get("own_floor") or {}).items(), key=lambda kv: ERAS.index(kv[0]) if kv[0] in ERAS else 9):
                vals = [(m, r["cells"].get("%s@own|60|%g" % (era, m))) for m in OWN_MULTS]
                L.append("    %-6s at its OWN joint floor %s, block 60: %s" % (era, _m(own), "  ".join("x%g=%5.1f%%" % (m, v) for m, v in vals if v is not None)))
                m = below_target(r["cells"], era + "@own", mults=OWN_MULTS)
                L.append("    deposit at which ruin per year < %.0f%% on %s (own-floor scan): %s" % (RUIN_TARGET, era, ("x%g of its own floor = %s" % (m, _m(own * m))) if m else "NOT REACHED within x%g of its own floor" % OWN_MULTS[-1]))
    L.append("  limits: the bootstrap resamples the LEVEL curve, so the floating jumps at every block seam (a longer block = fewer seams, a shorter block = more independent draws); a synthetic year has no basket older than one block; the deposit is calibrated on our tape, the history eras are judged at that same deposit.")
    L.append("  a synthetic year starts with a FRESH account: the real-path floor x1 also covers the unpaid losses the piggy bank carried into the worst hour (section 3, last column), which a one-year path accumulates only in part - so ruin at exactly x1 on the own tape is a floor of the ruin, not the full-run deficit.")
    L.append("")
    s = f.get("subset", {})
    L.append("5. THE 5-LEG SUBSET BY NON-COINCIDENCE (structural sign): chosen on one half, judged on the other; the 21 subsets are the exact random-5 control")
    if s:
        L.append("  chosen on the full our tape: %s (coinciding pairs %d of 10)" % (",".join(s["chosen_full"]), s["coinc_full"]))
        for k, d in s["dirs"].items():
            L.append("  %-10s chosen %s: coinciding pairs sel %s / jud %s; floor on the judged half %s vs 7-leg x5/7 %s (%.0f%% %s); control (all %d subsets) median %s min %s max %s -> rank %d, %s; trades %d%s" % (
                k, ",".join(d["chosen"]), d["coinc_sel"], d["coinc_jud"], _m(d["floor_jud"]), _m(d["seven_scaled"]), abs(d["below_seven_pct"]), "below" if d["below_seven_pct"] >= 0 else "ABOVE",
                d["n_subsets"], _m(d["control_median"]), _m(d["control_min"]), _m(d["control_max"]),
                d["rank_of_chosen"], "BEATS the median" if d["beats_control"] else ("TIES the median" if d["floor_jud"] == d["control_median"] else "LOSES to the median"), d["trades_jud"],
                ("; rank_signal.spearman(coincidence on the selection half, floor on the judged half) = %+.2f" % d["rho_coinc_vs_floor"]) if "rho_coinc_vs_floor" in d else ""))
    else:
        L.append("  not computed")
    L.append("")
    L.append("6. PREDICTIONS predict_1101 (registry text unchanged; scored at block 60)")
    hits = 0
    for pid, p, verdict, ev in score(f):
        hits += verdict == "HIT"
        L.append("  (%d) p=%.2f %-10s %s" % (pid, p, verdict, ev))
    L.append("  hits %d of 6" % hits)
    L.append("")
    debts = list(debts or []) + METHOD_DEBTS
    if debts:
        L.append("7. DEBTS (owner T-625)")
        for d in debts:
            L.append("  - " + d)
        L.append("")
    L.extend(plain_words(f))
    return "\n".join(L) + "\n"


def plain_words(f: dict) -> list:
    """IN PLAIN WORDS - Russian, ASCII math."""
    L = ["IN PLAIN WORDS (простыми словами)"]
    co, j, r = f.get("coinc", {}), f.get("joint", {}), f.get("ruin", {}).get("live7", {})
    if "ours" in co:
        L.append("  На нашей ленте худшие дни семи живых ног совпадают у %d пар из %d (в пределах 3 дней); на старой истории: %s." % (
            co["ours"]["coinc"], co["ours"]["pairs"], ", ".join("%s %d из %d" % (e, co[e]["coinc"], co[e]["pairs"]) for e in ("early", "mid") if e in co) or "нет документов"))
    if "ours" in j:
        L.append("  Семь ног на одном счёте: пол %s, сумма полов ног %s - совместный пол в %.2f раза меньше суммы." % (_m(j["ours"]["floor"]), _m(j["ours"]["sum_leg_floors"]), (j["ours"]["sum_leg_floors"] / j["ours"]["floor"]) if j["ours"]["floor"] else 0.0))
    c = r.get("cells", {})
    if c:
        L.append("  Если набирать год случайными кусками нашей же ленты (блок 60 дней), счёт с депозитом x1 пола гибнет в %.0f%% лет, x2 - в %.0f%%, x3 - в %.0f%%; на истории 2015-2022 при тех же депозитах: x1 %s%%, x3 %s%%." % (
            c.get("ours|60|1", 0.0), c.get("ours|60|2", 0.0), c.get("ours|60|3", 0.0), _m(c.get("mid|60|1")), _m(c.get("mid|60|3"))))
        for era in ERAS:
            m = below_target(c, era)
            L.append("  Депозит, при котором разорение реже 10%% в год на %s: %s." % (era, ("x%g пола = %s" % (m, _m(r["base_floor"] * m))) if m else "не достигнут до x%g" % MULTS_SCAN[-1]))
        for era, own in sorted((r.get("own_floor") or {}).items()):
            m = below_target(c, era + "@own", mults=OWN_MULTS)
            L.append("  На %s, если мерить депозит в единицах ЕГО собственного совместного пола (%s, это в %.1f раза больше нашего): разорение реже 10%% в год %s." % (
                era, _m(own), own / r["base_floor"] if r.get("base_floor") else 0.0, ("уже при x%g" % m) if m else "не достигнуто до x%g" % OWN_MULTS[-1]))
        L.append("  Оговорка-долг T-625: такая перекройка ленты не может уйти глубже худшего часа своего окна, поэтому x1 собственного пола почти всегда выживает; честный ответ даст перекройка по корзинам (раздел 7).")
    s = f.get("subset", {})
    if s:
        L.append("  Пятёрка ног с наименьшим совпадением худших дней: %s; на чужой половине она %s медиану случайных пятёрок (A->B: %s, B->A: %s)." % (
            ",".join(s["chosen_full"]), "бьёт" if all(d["beats_control"] for k, d in s["dirs"].items() if k in ("A->B", "B->A")) else "НЕ бьёт",
            "да" if s["dirs"].get("A->B", {}).get("beats_control") else "нет", "да" if s["dirs"].get("B->A", {}).get("beats_control") else "нет"))
    L.append("  Это не совет менять набор: пересборка набора - только по слову оператора; здесь измерено, сколько капитала покупает несовпадение хвостов.")
    return L


# ----------------------------------------------------------------------------- self-test
def _leg_days(fl_by_day: list, mg: float = 100.0, cycles: list = None, start_day: int = 0) -> dict:
    hours = [((start_day + i) * DAY + h * 3600, fl, mg) for i, fl in enumerate(fl_by_day) for h in range(24)]
    return {"hours": hours, "cycles": sorted((((start_day + d) * DAY + 3600 * 12, p) for d, p in (cycles or [])))}


def self_test() -> int:
    import re
    checks = 0

    def ok(cond, msg):
        nonlocal checks
        checks += 1
        if not cond:
            print("[t625 self-test] FAIL: " + msg)
            raise SystemExit(1)

    # daily_min and worst marks with the separation rule
    fl = [0.0] * 30
    for d, v in ((3, -100.0), (4, -90.0), (15, -80.0), (20, -70.0), (25, -60.0), (27, -50.0)):
        fl[d] = v
    leg = _leg_days(fl)
    leg["hours"][3 * 24 + 5] = (leg["hours"][3 * 24 + 5][0], -120.0, 100.0)      # the day's minimum is one hour, not the close of the day
    dm = dict(daily_min(leg))
    ok(dm[3] == -120.0 and dm[4] == -90.0 and dm[0] == 0.0 and len(dm) == 30, "daily_min")
    marks = worst_marks(leg)
    ok([d for d, _v in marks] == [3, 15, 25], "worst marks with 7-day separation: %r" % marks)
    ok(worst_marks(leg, k=2) == [(3, -120.0), (15, -80.0)], "k limits the marks")
    ok([d for d, _v in worst_marks(leg, sep=1)] == [3, 4, 15, 20, 25], "sep=1 keeps the neighbours")
    # gaps and coincidence
    ok(gap_days([(3, 0), (15, 0)], [(6, 0), (40, 0)]) == 3, "gap_days")
    ok(gap_days([], [(1, 0)]) == 10 ** 6, "no marks = no coincidence")
    c = coincidence({"A": [(3, 0)], "B": [(6, 0)], "C": [(20, 0)]})
    ok(c["coinc"] == 1 and c["pairs"] == 3 and abs(c["share"] - 100.0 / 3) < 1e-9 and c["gaps"][("A", "B")] == 3, "coincidence share")
    ok(coincidence({"A": [(3, 0)], "B": [(7, 0)]})["coinc"] == 0, "4 days is not within 3")
    gaps = {("A", "B"): 1, ("A", "C"): 9, ("B", "C"): 2}
    ok(coinc_of(("A", "B", "C"), gaps) == 2 and min_gap_of(("A", "C"), gaps) == 9, "coinc_of / min_gap_of")
    # joint leg: intersection of grids, sums, merged cycles
    a = _leg_days([-10.0, -20.0, -30.0], mg=10.0, cycles=[(1, 5.0)])
    b = _leg_days([-1.0, -2.0], mg=1.0, cycles=[(0, 7.0), (1, 9.0)], start_day=1)
    jl = joint_leg({"a": a, "b": b})
    ok(len(jl["hours"]) == 48 and jl["hours"][0] == (DAY, -21.0, 11.0) and jl["hours"][-1][1] == -32.0, "joint hours on the common grid")
    ok([p for _t, p in jl["cycles"]] == [5.0, 7.0, 9.0], "joint cycles merged in time inside the common window: %r" % jl["cycles"])
    ok(joint_leg({}) == {"hours": [], "cycles": []}, "empty joint")
    # floor: floating -500 at margin 100, no losses -> the machine lives from 550 (equity must stay at or above 50 percent of the margin)
    leg = _leg_days([0.0, -500.0, 0.0], mg=100.0)
    f0 = floor_of(leg)
    ok(549.0 < f0 < 552.0, "piggy floor %.1f" % f0)
    ok(machine(leg, 540.0)["dead_at"] is not None and machine(leg, 560.0)["dead_at"] is None, "machine death at the stop-out")
    ok(abs(income_of(_leg_days([0.0, -5.0], cycles=[(0, 3.0)])) - (-2.0)) < 1e-9, "income = closed + terminal")
    leg = _leg_days([0.0, 0.0, -300.0, 0.0], mg=100.0, cycles=[(0, -100.0), (1, 40.0), (3, 500.0)])     # a loss of 100 partly covered by a TP of 40 before the worst hour
    ok(abs(deficit_at_worst(leg, 1000.0) - 60.0) < 1e-9 and deficit_at_worst({"hours": [], "cycles": []}, 5.0) == 0.0, "unpaid losses at the worst hour: %.1f" % deficit_at_worst(leg, 1000.0))
    # halves and cut
    leg = _leg_days([0.0] * 10)
    ha, hb = halves(leg)
    ok(len(ha["hours"]) == 120 and len(hb["hours"]) == 120 and hb["hours"][0][0] == 5 * DAY, "halves by the midpoint")
    ok(len(cut(leg, 2 * DAY, 4 * DAY)["hours"]) == 48, "cut")
    # by_day and resample: blocks are consecutive source days, the year is 365 days, epochs rise
    src = _leg_days([float(-i) for i in range(50)], cycles=[(7, 1.0)])
    days = by_day(src)
    ok(len(days) == 50 and days[7]["cycles"] == [(12 * 3600, 1.0)] and days[0]["hours"][0] == (0, 0.0, 100.0), "by_day")
    rng = random.Random(3)
    path = resample(days, 20, rng)
    ok(len(path["hours"]) == 365 * 24, "a synthetic year has 365 days of hours: %d" % len(path["hours"]))
    ep = [h[0] for h in path["hours"]]
    ok(all(ep[i] < ep[i + 1] for i in range(len(ep) - 1)) and ep[0] == 0, "epochs re-dated from day 0 and rising")
    vals = [h[1] for h in path["hours"][::24]]
    seams = sum(1 for i in range(1, 365) if vals[i] != vals[i - 1] - 1.0)
    ok(seams <= 365 // 20 + 1 and seams >= 1, "block seams: %d" % seams)
    for i in range(0, 365, 20):                   # inside a block the days are consecutive source days
        blk = vals[i:i + 20]
        ok(all(blk[k] == blk[0] - k for k in range(len(blk))), "block %d consecutive" % i)
    ok(resample([], 20, rng) == {"hours": [], "cycles": []}, "empty source")
    one = resample(days, 500, random.Random(1), n_days=10)
    ok([h[1] for h in one["hours"][::24]] == [float(-i) for i in range(10)], "a block longer than the source is the source itself")
    # ruin: with the whole source as one block the synthetic year IS the source -> ruin 100 below the floor, 0 above
    src = _leg_days([-100.0] * 364 + [-1000.0], mg=100.0)
    days = by_day(src)
    r = ruin(days, [600.0, 2000.0], 365, 4, seed=1)
    ok(r[600.0] == 100.0 and r[2000.0] == 0.0, "ruin at the whole-source block: %r" % r)
    r = ruin(days, [600.0], 20, 40, seed=2)
    ok(0.0 < r[600.0] < 100.0, "ruin with short blocks is a share: %r" % r)
    ok(ruin(days, [600.0], 20, 0, seed=1)[600.0] == 0.0, "n=0 is 0")
    # subsets and the structural choice
    syms = ("A", "B", "C", "D", "E", "F", "G")
    ok(len(subsets(syms)) == 21 and subsets(syms)[0] == ("A", "B", "C", "D", "E"), "21 subsets")
    gaps = {(x, y): 30 for x, y in itertools.combinations(syms, 2)}
    gaps[("A", "B")] = 1
    ch = choose_subset(syms, gaps)
    ok(coinc_of(ch, gaps) == 0 and not ("A" in ch and "B" in ch), "the chosen subset avoids the coinciding pair: %r" % (ch,))
    gaps2 = dict(gaps)
    gaps2[("C", "G")] = 5           # beyond 3 days: not a coincidence, but the tie-break prefers the larger smallest gap
    ch2 = choose_subset(syms, gaps2)
    ok(coinc_of(ch2, gaps2) == 0 and min_gap_of(ch2, gaps2) == 30 and not ("C" in ch2 and "G" in ch2), "tie-break by the largest smallest gap: %r" % (ch2,))
    gaps[("C", "D")] = 2
    gaps[("E", "F")] = 2            # three pairs cannot all be avoided by a 5-subset of 7: the best has one, and the tie-break takes the wider one
    ch = choose_subset(syms, gaps)
    ok(len(ch) == 5 and ch == tuple(sorted(ch)) and coinc_of(ch, gaps) == 1 and not ("A" in ch and "B" in ch) and min_gap_of(ch, gaps) == 2,
       "one unavoidable coinciding pair, the wider one: %r" % (ch,))
    # below_target scan
    cells = {"ours|60|1": 40.0, "ours|60|1.5": 20.0, "ours|60|2": 9.9, "ours|60|3": 1.0}
    ok(below_target(cells, "ours") == 2.0 and below_target(cells, "mid") is None, "below_target")
    ok(below_target({"ours|60|6": 10.0}, "ours") is None, "10.0 is not below 10")
    # predictions on a synthetic fact set
    shock = day_of(_ep(SHOCK))
    legs = {s: {"ours": {"mark_days": [(shock + (0 if i < 4 else 50), -1.0)]}} for i, s in enumerate(syms)}
    f = {"syms": list(syms), "legs": legs,
         "subset": {"dirs": {"A->B": {"below_seven_pct": 30.0, "beats_control": True, "rank_of_chosen": 1, "n_subsets": 21},
                             "B->A": {"below_seven_pct": 26.0, "beats_control": True, "rank_of_chosen": 2, "n_subsets": 21}}},
         "ruin": {"live7": {"cells": {"ours|60|1": 31.0, "ours|60|3": 9.0, "mid|60|3": 26.0}}},
         "coinc": {"ours": {"share": 50.0}, "early": {"share": 10.0}, "mid": {"share": 20.0}}}
    rows = score(f)
    ok([r[2] for r in rows] == ["HIT"] * 6, "all six hit on the synthetic facts: %r" % [r[2] for r in rows])
    ok([r[0] for r in rows] == [1, 2, 3, 4, 5, 6] and [r[1] for r in rows] == [0.70, 0.60, 0.55, 0.65, 0.60, 0.50], "ids and p from the registry")
    legs["D"]["ours"]["mark_days"] = [(shock + 4, -1.0)]
    f["subset"]["dirs"]["B->A"]["below_seven_pct"] = 24.9
    f["subset"]["dirs"]["A->B"]["beats_control"] = False
    f["ruin"]["live7"]["cells"]["ours|60|1"] = 30.0
    f["ruin"]["live7"]["cells"]["mid|60|3"] = 25.0
    f["coinc"]["mid"]["share"] = 50.0
    rows = score(f)
    ok([r[2] for r in rows] == ["MISS"] * 6, "all six miss at the bars: %r" % [r[2] for r in rows])
    rows = score({"syms": [], "legs": {}, "subset": {}, "ruin": {}, "coinc": {}})
    ok([r[2] for r in rows] == ["MISS", "NOT SCORED", "NOT SCORED", "NOT SCORED", "NOT SCORED", "NOT SCORED"], "unscored without numbers")
    ok([r[0] for r in rows] == [1, 2, 3, 4, 5, 6] and [r[1] for r in rows] == [0.70, 0.60, 0.55, 0.65, 0.60, 0.50], "ids and p kept when unscored")
    # bars exactly: 25.0 percent below is a hit (>=), ruin exactly 10 at x3 is a miss (<), one era suffices for (6), a missing cell is unscored
    f = {"syms": [], "legs": {}, "subset": {"dirs": {"A->B": {"below_seven_pct": 25.0, "beats_control": True, "rank_of_chosen": 1, "n_subsets": 21}}},
         "ruin": {"live7": {"cells": {"ours|60|1": 50.0, "ours|60|3": 10.0, "mid|60|3": 60.0}}}, "coinc": {"ours": {"share": 50.0}, "early": {"share": 10.0}}}
    rows = {r[0]: r[2] for r in score(f)}
    ok(rows[2] == "HIT" and rows[5] == "MISS" and rows[6] == "HIT" and rows[4] == "HIT", "bars: %r" % rows)
    f["ruin"]["live7"]["cells"].pop("mid|60|3")
    ok({r[0]: r[2] for r in score(f)}[5] == "NOT SCORED", "(5) needs both cells")
    # small edges: tie order of marks, a gap of exactly 3 counts, empty coincidence, cycles on the window edges, empty halves, epoch of a datetime string
    leg = _leg_days([0.0] * 12)
    leg["hours"][9 * 24 + 1] = (leg["hours"][9 * 24 + 1][0], -50.0, 100.0)
    leg["hours"][2 * 24 + 1] = (leg["hours"][2 * 24 + 1][0], -50.0, 100.0)
    ok(worst_marks(leg, k=2)[0][0] == 2, "equal marks: the earlier day first")
    ok(coinc_of(("A", "B"), {("A", "B"): 3}) == 1 and coincidence({})["share"] == 0.0 and coincidence({})["pairs"] == 0, "gap 3 counts; empty share 0")
    a = _leg_days([-1.0, -1.0, -1.0], cycles=[(0, 1.0), (2, 2.0)])
    b = _leg_days([-1.0, -1.0], cycles=[(0, 4.0)], start_day=1)
    b["cycles"].append((2 * DAY + 23 * 3600, 8.0))             # the last common hour: kept
    jl = joint_leg({"a": a, "b": b})
    ok([p for _t, p in jl["cycles"]] == [4.0, 2.0, 8.0], "cycles before the common window dropped, the edge hour kept: %r" % jl["cycles"])
    b["cycles"].append((DAY, 16.0))                            # the FIRST common hour: kept too
    ok(sorted(p for _t, p in joint_leg({"a": a, "b": b})["cycles"]) == [2.0, 4.0, 8.0, 16.0], "a cycle at the first common hour is kept")
    ha, hb = halves({"hours": [], "cycles": []})
    ok(ha == {"hours": [], "cycles": []} and hb == ha, "empty halves")
    ok(len(cut(a, DAY, 2 * DAY)["cycles"]) == 0 and len(cut(a, 2 * DAY, 3 * DAY)["cycles"]) == 1, "cut keeps the cycles of [a, b) only")
    edge = {"hours": [], "cycles": [(100, 1.0), (200, 2.0)]}
    ok([p for _t, p in cut(edge, 100, 200)["cycles"]] == [1.0], "cut: the start is inside, the end is outside")
    ok(income_of({"hours": [], "cycles": [(1, 2.5)]}) == 2.5, "income without hours is the closed sum")
    ok(_ep("2024-08-05T12:00:00") == _ep("2024-08-05") and _date(_ep("2024-08-05")) == "2024-08-05", "_ep reads the date part")
    lg = _leg_days([0.0, -5.0], cycles=[(0, 3.0)])
    lg["hours"][-1] = (lg["hours"][-1][0], -7.0, 100.0)
    ok(abs(income_of(lg) - (-4.0)) < 1e-9, "income uses the LAST hour")
    # resample with block 1: every day a fresh draw, the draws follow the generator exactly
    src = _leg_days([float(-i) for i in range(50)])
    days = by_day(src)
    rng = random.Random(7)
    r7 = random.Random(7)
    exp = [r7.randrange(0, 50) for _ in range(5)]
    path = resample(days, 1, rng, n_days=5)
    ok([h[1] for h in path["hours"][::24]] == [float(-s) for s in exp], "block 1 draws single days: %r" % exp)
    src = _leg_days([float(-i) for i in range(50)], cycles=[(i, 1.0) for i in range(50)])
    path = resample(by_day(src), 7, random.Random(2), n_days=21)
    ok(len(path["cycles"]) == 21 and all(t % DAY == 12 * 3600 for t, _p in path["cycles"]) and all(path["cycles"][i][0] < path["cycles"][i + 1][0] for i in range(20)), "cycles keep their hour inside the re-dated day")
    ok(ruin(days, [1.0], 1, 1, seed=1, year_days=3) in ({1.0: 0.0}, {1.0: 100.0}), "ruin with a short synthetic year")
    # leg_facts on a synthetic leg
    lf = leg_facts(_leg_days([0.0, -300.0, -20.0], mg=100.0, cycles=[(0, -10.0), (2, 25.0)]))
    ok(lf["worst"] == -300.0 and lf["worst_at"] == "1970-01-02" and lf["marks"][0] == ("1970-01-02", -300.0) and lf["trades"] == 2 and abs(lf["income"] - (-5.0)) < 1e-9
       and abs(lf["floor"] - floor_of(_leg_days([0.0, -300.0, -20.0], mg=100.0, cycles=[(0, -10.0), (2, 25.0)]))) < 1e-9 and lf["mark_days"][0][0] == 1, "leg_facts: %r" % lf)
    # build on seven synthetic legs over three eras (no document, no engine): every section of the report from the same functions
    syms7 = ["P%d" % i for i in range(1, 8)]
    crash = {"ours": {"P1": 5, "P2": 5, "P3": 5, "P4": 5, "P5": 1, "P6": 9, "P7": 11}, "early": {s: 3 for s in syms7}, "mid": {"P1": 8, "P2": 8, "P3": 2, "P4": 2, "P5": 11, "P6": 5, "P7": 0}}
    eras = {}
    for i, s in enumerate(syms7):
        eras[s] = {}
        for era in ERAS:
            noise = random.Random(i * 7 + ERAS.index(era))
            fl = [-10.0 - noise.random() * 5.0 for _d in range(12)]
            fl[crash[era][s]] = -400.0 - 10.0 * i
            eras[s][era] = _leg_days(fl, mg=50.0 + i, cycles=[(1, -30.0), (10, 45.0)])
            eras[s][era]["window"] = ["1970-01-01", "1970-01-13"]
    f = build(eras, n=2, seed=1, log=lambda *a: None, blocks=(3,), controls=1, year_days=6)
    ok(sorted(f["legs"]) == syms7 and all(sorted(f["legs"][s]) == sorted(ERAS) for s in syms7), "legs x eras")
    ok(f["legs"]["P1"]["ours"]["worst_at"] == "1970-01-06" and f["legs"]["P1"]["ours"]["marks"][0] == ("1970-01-06", -400.0) and f["legs"]["P1"]["ours"]["trades"] == 2
       and abs(f["legs"]["P1"]["ours"]["income"] - (15.0 + eras["P1"]["ours"]["hours"][-1][1])) < 1e-9, "P1 facts: %r" % f["legs"]["P1"]["ours"])
    marks = {s: worst_marks(eras[s]["ours"]) for s in syms7}
    c = coincidence(marks)
    ok(f["coinc"]["ours"]["coinc"] == c["coinc"] and f["coinc"]["ours"]["pairs"] == 21 and f["coinc"]["ours"]["gaps"]["P1-P2"] == 0 and f["coinc"]["ours"]["legs"] == syms7
       and f["coinc"]["early"]["share_rank1"] == 100.0 and abs(f["coinc"]["ours"]["share_rank1"] - 100.0 * 7 / 21) < 1e-9, "coincidence per era: %r" % {e: (f["coinc"][e]["coinc"], f["coinc"][e]["share_rank1"]) for e in ERAS})     # rank-1 days 5,5,5,5,1,9,11: the 6 pairs of P1..P4 and P6-P7 (gap 2)
    jo = joint_leg({s: eras[s]["ours"] for s in syms7})
    ok(abs(f["joint"]["ours"]["floor"] - floor_of(jo)) < 1e-9 and f["joint"]["ours"]["window"] == ["1970-01-01", "1970-01-12"] and f["joint"]["ours"]["trades"] == 14
       and abs(f["joint"]["ours"]["sum_leg_floors"] - sum(f["legs"][s]["ours"]["floor"] for s in syms7)) < 1e-9 and f["joint"]["ours"]["worst_at"] == "1970-01-06"
       and abs(f["joint"]["ours"]["worst"] - min(h[1] for h in jo["hours"])) < 1e-9 and abs(f["joint"]["ours"]["deficit_at_worst"] - deficit_at_worst(jo, f["joint"]["ours"]["floor"])) < 1e-9
       and abs(f["joint"]["ours"]["income"] - income_of(jo)) < 1e-9, "joint ours: %r" % f["joint"]["ours"])
    ok(f["joint"]["A"]["window"] == ["1970-01-01", "1970-01-06"] and f["joint"]["B"]["window"] == ["1970-01-07", "1970-01-12"] and f["joint"]["B"]["trades"] == 7, "halves of the joint leg: %r %r" % (f["joint"]["A"], f["joint"]["B"]))
    gaps = {tuple(k.split("-")): v for k, v in f["coinc"]["ours"]["gaps"].items()}
    ok(f["subset"]["chosen_full"] == list(choose_subset(syms7, gaps)) and f["subset"]["coinc_full"] == coinc_of(f["subset"]["chosen_full"], gaps), "chosen on the full tape")
    ok(sorted(f["subset"]["dirs"]) == ["A->B", "B->A", "ours->early", "ours->mid"], "directions: %r" % sorted(f["subset"]["dirs"]))
    hl = {s: halves(eras[s]["ours"]) for s in syms7}
    gA = coincidence({s: worst_marks(hl[s][0]) for s in syms7})["gaps"]
    d = f["subset"]["dirs"]["A->B"]
    chA = choose_subset(syms7, gA)
    fB = floor_of(joint_leg({s: hl[s][1] for s in chA}))
    allB = sorted(floor_of(joint_leg({s: hl[s][1] for s in sub})) for sub in subsets(syms7))
    ok(tuple(d["chosen"]) == chA and abs(d["floor_jud"] - fB) < 1e-9 and d["coinc_sel"] == coinc_of(chA, gA) and abs(d["seven_scaled"] - f["joint"]["B"]["floor"] * 5.0 / 7.0) < 1e-9
       and abs(d["below_seven_pct"] - 100.0 * (1.0 - fB / d["seven_scaled"])) < 1e-9 and d["n_subsets"] == 21 and abs(d["control_median"] - allB[10]) < 1e-9
       and abs(d["control_min"] - allB[0]) < 1e-9 and abs(d["control_max"] - allB[-1]) < 1e-9 and d["rank_of_chosen"] == 1 + sum(1 for v in allB if v < fB)
       and d["beats_control"] == (fB < allB[10]) and -1.0 <= d["rho_coinc_vs_floor"] <= 1.0 and d["trades_jud"] == len(joint_leg({s: hl[s][1] for s in chA})["cycles"])
       and abs(d["floor_sel"] - floor_of(joint_leg({s: hl[s][0] for s in chA}))) < 1e-9, "A->B judged against the 21 subsets: %r" % d)
    d2 = f["subset"]["dirs"]["ours->mid"]
    chF = tuple(f["subset"]["chosen_full"])
    fM = floor_of(joint_leg({s: eras[s]["mid"] for s in chF}))
    allM = sorted(floor_of(joint_leg({s: eras[s]["mid"] for s in sub})) for sub in subsets(syms7))
    ok(abs(d2["floor_jud"] - fM) < 1e-9 and abs(d2["seven_scaled"] - f["joint"]["mid"]["floor"] * 5.0 / 7.0) < 1e-9
       and d2["coinc_jud"] == coinc_of(chF, {tuple(k.split("-")): v for k, v in f["coinc"]["mid"]["gaps"].items()}) and d2["n_subsets"] == 21
       and abs(d2["below_seven_pct"] - 100.0 * (1.0 - fM / d2["seven_scaled"])) < 1e-9 and abs(d2["control_median"] - allM[10]) < 1e-9 and abs(d2["control_min"] - allM[0]) < 1e-9
       and abs(d2["control_max"] - allM[-1]) < 1e-9 and d2["rank_of_chosen"] == 1 + sum(1 for v in allM if v < fM) and d2["beats_control"] == (fM < allM[10])
       and d2["trades_jud"] == 10 and d2["chosen"] == list(chF) and d2["coinc_sel"] == f["subset"]["coinc_full"], "ours->mid: %r" % d2)
    rk = {k: (v["rank_of_chosen"], v["beats_control"], v["control_median"]) for k, v in f["subset"]["dirs"].items()}
    ok(all(1 <= r[0] <= 21 for r in rk.values()) and all(r[1] == (f["subset"]["dirs"][k]["floor_jud"] < r[2]) for k, r in rk.items()), "ranks and verdicts consistent: %r" % rk)
    # a build with two legs and block 60: the matrix exists for two legs and the block-60 deposit scan runs
    f2l = build({s: {"ours": eras[s]["ours"]} for s in syms7[:2]}, n=2, seed=1, log=lambda *a: None, blocks=(60,), controls=1, year_days=6)
    ok("ours" in f2l["coinc"] and f2l["coinc"]["ours"]["pairs"] == 1 and "ours|60|1.5" in f2l["ruin"]["live7"]["cells"] and "ours|60|6" in f2l["ruin"]["live7"]["cells"]
       and "A->B|60|1" in f2l["ruin"]["live7"]["cells"] and "A->B|60|1.5" not in f2l["ruin"]["live7"]["cells"] and f2l["subset"] == {}, "two legs, block 60: %r" % sorted(f2l["ruin"]["live7"]["cells"]))
    ok(below_target(f2l["ruin"]["live7"]["cells"], "ours") in (None,) + MULTS_SCAN and "deposit at which ruin per year < 10% on ours (block 60 scan): x" in render(f2l, "x"), "the scan line is rendered")
    # six legs: the subset step runs (6 subsets of 5)
    f6 = build({s: {"ours": eras[s]["ours"]} for s in syms7[:6]}, n=1, seed=1, log=lambda *a: None, blocks=(3,), controls=1, year_days=6)
    ok(f6["subset"] and f6["subset"]["dirs"]["A->B"]["n_subsets"] == 6 and sorted(f6["subset"]["dirs"]) == ["A->B", "B->A"] and len(f6["subset"]["chosen_full"]) == 5, "six legs: %r" % sorted(f6["subset"]["dirs"]))
    ok(sorted(f["ruin"]) == ["best5", "live7", "rand5_1"] and f["ruin"]["live7"]["members"] == syms7 and f["ruin"]["best5"]["members"] == f["subset"]["chosen_full"]
       and f["ruin"]["rand5_1"]["members"] != f["subset"]["chosen_full"] and len(f["ruin"]["rand5_1"]["members"]) == 5, "portfolios: %r" % {k: v["members"] for k, v in f["ruin"].items()})
    r7 = f["ruin"]["live7"]
    ok(abs(r7["base_floor"] - f["joint"]["ours"]["floor"]) < 1e-9 and abs(r7["floor_A"] - f["joint"]["A"]["floor"]) < 1e-9 and abs(r7["floor_B"] - f["joint"]["B"]["floor"]) < 1e-9
       and r7["trades"] == {"ours": 14, "early": 14, "mid": 14}, "live7 floors and trades: %r" % {k: r7[k] for k in ("base_floor", "floor_A", "floor_B", "trades")})
    keys = set(r7["cells"])
    ok(keys == {"%s|3|%g" % (e, m) for e in ERAS for m in MULTS} | {"%s|3|%g" % (sp, m) for sp in ("A->B", "B->A") for m in MULTS}
       | {"%s@own|60|%g" % (e, m) for e in ("early", "mid") for m in OWN_MULTS}, "live7 cells: %r" % sorted(keys))
    ok(sorted(r7["own_floor"]) == ["early", "mid"] and abs(r7["own_floor"]["mid"] - f["joint"]["mid"]["floor"]) < 1e-9
       and abs(r7["own_floor"]["early"] - f["joint"]["early"]["floor"]) < 1e-9, "own floors of the history eras: %r" % r7["own_floor"])
    ok(r7["cells"]["mid@own|60|1"] >= r7["cells"]["mid@own|60|3"] and "own_floor" not in f["ruin"]["rand5_1"], "own-floor ruin falls with the deposit; controls have none")
    ok(all(0.0 <= v <= 100.0 for v in r7["cells"].values()) and r7["cells"]["ours|3|1"] >= r7["cells"]["ours|3|2"] >= r7["cells"]["ours|3|3"], "ruin falls with the deposit: %r" % r7["cells"])
    ok(set(f["ruin"]["rand5_1"]["cells"]) == {"%s|60|%g" % (e, m) for e in ERAS for m in MULTS} and "floor_A" not in f["ruin"]["rand5_1"], "a control runs block 60 only, no split")
    txt = render(f, "synthetic")
    ok("mid    at its OWN joint floor" in txt and "(own-floor scan): " in txt and "split mid@own" not in txt and "mid@own block" not in txt, "own-floor lines rendered once, not as splits")
    ok("в единицах ЕГО собственного совместного пола" in txt and "Оговорка-долг T-625" in txt, "plain words name the own floor and the method debt")
    ok("T-625 (method): level bootstrap" in txt and "7. DEBTS (owner T-625)" in txt, "the method debt is printed")
    import tempfile
    tmp = os.path.join(tempfile.mkdtemp(), "cells.json")
    f["stamp"], f["debts"] = "synthetic", ["x: no document"]
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(f, fh, ensure_ascii=False, default=str)
    fc, dc = load_cache(tmp)
    ok(dc == ["x: no document"] and render(fc, "synthetic", debts=dc) == render(f, "synthetic", debts=["x: no document"]), "the cache re-renders the same report")
    ok("  P7      mid " in txt and "ours->early" in txt and "portfolio rand5_1" in txt and "portfolio best5" in txt and "half A 1970-01-01..1970-01-06" in txt and "hits " in txt
       and not re.search("[−×≈≤≥±]", txt), "render of the synthetic build")
    f2 = build({s: {"ours": eras[s]["ours"]} for s in syms7[:3]}, n=1, seed=1, log=lambda *a: None, blocks=(3,), controls=1, year_days=6)
    ok(f2["subset"] == {} and sorted(f2["ruin"]) == ["live7"] and sorted(f2["coinc"]) == ["ours"] and render(f2, "x").count("NO DOCUMENT") == 6, "three legs, one era: no subset, missing eras named")
    # main: no mode = help and 2
    argv = sys.argv
    try:
        sys.argv = ["t625_tail_ruin.py"]
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            rc = main()
        ok(rc == 2, "main without --report returns 2")
    finally:
        sys.argv = argv
    # render: origin line, ASCII math, sections, debts
    f = {"n": 3, "seed": 1, "blocks": [20], "syms": ["A", "B"],
         "legs": {"A": {"ours": {"window": ["2022-06-01", "2026-07-15"], "floor": 100.0, "income": 10.0, "trades": 3, "hours": 24, "worst": -50.0, "worst_at": "2024-08-05",
                                 "marks": [("2024-08-05", -50.0)], "mark_days": [(shock, -50.0)], "source": ""}}, "B": {}},
         "coinc": {"ours": {"gaps": {"A-B": 2}, "coinc": 1, "pairs": 1, "share": 100.0, "share_rank1": 100.0, "legs": ["A", "B"]}},
         "joint": {"ours": {"floor": 150.0, "sum_leg_floors": 200.0, "income": 1.0, "trades": 4, "hours": 24, "worst": -60.0, "worst_at": "2024-08-05", "window": ["2022-06-01", "2026-07-15"]}},
         "ruin": {"live7": {"members": ["A", "B"], "base_floor": 150.0, "trades": {"ours": 4}, "floor_A": 70.0,
                            "cells": {"ours|20|1": 50.0, "ours|20|2": 0.0, "ours|60|1": 40.0, "ours|60|2": 5.0, "A->B|20|1": 100.0}}},
         "subset": {}}
    txt = render(f, "stamp-x", debts=["early era of A: no document; cure = one farm run, cost 3 minutes"])
    ok(txt.startswith("T-625") and "ПРОИСХОЖДЕНИЕ: scripts/t625_tail_ruin.py --report, stamp-x" in txt, "origin line")
    ok("x1= 50.0%" in txt and "A->B" in txt and "deposit at which ruin per year < 10% on ours (block 60 scan): x2 = 300" in txt, "ruin lines")
    ok("7. DEBTS (owner T-625)" in txt and "cure = one farm run" in txt and "IN PLAIN WORDS" in txt and "NO DOCUMENT" in txt, "debts, plain words, missing era")
    ok(not re.search("[−×≈≤≥±]", txt), "ASCII math only")
    ok("(1) p=0.70" in txt and "hits %d of 6" % sum(1 for r in score(f) if r[2] == "HIT") in txt, "predictions section with the hit count")
    ok("  A       ours  2022-06-01..2026-07-15 floor     100" in txt and "ours  2022-06-01..2026-07-15 joint floor     150  sum of leg floors     200  ratio 1.33" in txt, "windows and floors printed")
    ok(txt.index("ours   block  20") < txt.index("ours   block  60") < txt.index("A->B   block  20") and "x1=100.0%" in txt, "cells ordered by era, block, deposit")
    ok("[split A->B (deposit from the floor of half A = 70, paths from half B)]" in txt, "the split tag names the halves")
    ok("совпадают у 1 пар из 1" in txt and "пол 150, сумма полов ног 200 - совместный пол в 1.33 раза" in txt and "x1 пола гибнет в 40% лет, x2 - в 5%, x3 - в 0%" in txt
       and "реже 10% в год на ours: x2 пола = 300." in txt and "реже 10% в год на early: не достигнут до x6." in txt, "plain words carry the numbers")
    sub = {"chosen": ["A"], "coinc_sel": 0, "coinc_jud": 1, "floor_jud": 120.0, "seven_scaled": 100.0, "below_seven_pct": -20.0, "n_subsets": 21,
           "control_median": 120.0, "control_min": 90.0, "control_max": 130.0, "rank_of_chosen": 11, "beats_control": False, "trades_jud": 5}
    f["subset"] = {"chosen_full": ["A"], "coinc_full": 0, "dirs": {"A->B": sub, "B->A": dict(sub, floor_jud=80.0, below_seven_pct=20.0, beats_control=True)}}
    tx = render(f, "s")
    ok("(20% ABOVE)" in tx and "TIES the median" in tx and "(20% below)" in tx and "BEATS the median" in tx, "subset wording: above / below, tie / beat")
    f["subset"] = {}
    f["coinc"]["ours"]["gaps"]["A-B"] = 3
    ok("      3*" in render(f, "s"), "a gap of exactly 3 days is starred")
    print("[t625 self-test] ok (%d checks)" % checks)
    return 0


# ----------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", help="write the report here (and the cells to logs/t625/cells.json)")
    ap.add_argument("--n", type=int, default=200, help="synthetic years per cell")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--legs", help="comma list (default: the 7 live legs)")
    ap.add_argument("--quick", action="store_true", help="mini-run: 2 legs, block 20 only, no subset")
    ap.add_argument("--stamp", help="the date line (by `date`); default: now UTC")
    ap.add_argument("--from-cache", action="store_true", help="re-render the report from logs/t625/cells.json (no recomputation)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.report:
        ap.print_help()
        return 2
    if a.from_cache:
        f, debts = load_cache(CACHE)
        txt = render(f, a.stamp or f.get("stamp", "?"), debts=debts)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline=chr(10)) as fh:
                fh.write(txt)
        print(txt)
        return 0
    syms = tuple(a.legs.split(",")) if a.legs else (("AUDCAD", "USDJPY") if a.quick else LIVE)
    eras = load_eras(syms)
    debts = ["%s: no document for era %s; cure = one clean-started farm run of the champion on the common window (t508 common_runs), about 3-5 minutes of farm time" % (s, e)
             for s in syms for e in ERAS if e not in eras[s]]
    f = build(eras, n=a.n, seed=a.seed, blocks=((20,) if a.quick else BLOCKS))
    stamp = a.stamp or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    f["stamp"], f["debts"] = stamp, debts
    txt = render(f, stamp, debts=debts)
    if a.write:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with io.open(CACHE, "w", encoding="utf-8") as fh:
            json.dump(f, fh, ensure_ascii=False, indent=1, default=str)
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        print("[t625] written %s and %s" % (a.write, os.path.relpath(CACHE, ROOT)))
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
