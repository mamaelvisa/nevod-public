"""T-594 (reader round 5, 'what I would run next' 4): the PAIRED ceiling comparison - the SAME random geometry run at ceiling 15 (the pool's f_ document) and at 6/8/10/12 knees, only the ceilings (and what they force) changed.

Why. The random corpus of scripts/t594_ceiling_corpus.py (FINDINGS T-594.5) draws NEW candidates for every ceiling (seed + ceiling), so its comparison with the pool is 'same pairs and tape, different random
geometry set' and the draw support differs (reader round 5, A3 iii). The question 'does lowering the ceiling lengthen hangs' is answered cleanly only by the same candidate at two ceilings.

What. For a pair, the first N candidates of the pool's fresh set (logs/t509/fresh_<SYM>.json, saved order, the champion and the noop left out; the same first N as the static twin T-596) are laid over the
champion's baseline, both ceilings are lowered to C and the coupled fields are repaired the least way (t594_ceiling_corpus.repair_changes: a lot-multiplier stop above C cut to C, a second-tier start above
it switched off, a lot-multiplier start above it cut to C); the patch carries the repair and the ceilings, so it is self-describing, and is validated over the config the RUN builds. The name is
p<CC>_<hex of the parent>, e.g. p06_13b857df for f_13b857df. The runs are the rank-transfer tournament's (t509.run_pair / run_one, local, from a clean account, the two history windows) with the candidate source
'ceilp' routed to logs/t509/ceilp_<SYM>.json; the documents land beside the pool's in logs/t485_hist/pool, but the file names do not match scripts/t594_geometry_hangs.py's pattern (p, not f/c/k), so
no table of the pool or of the random corpus reads them. The comparison reads each p document next to its parent f document.

    python -X utf8 scripts/t594_ceiling_paired.py --candidates EURCAD --ceilings 6,8,10,12 --n 8
    python -X utf8 scripts/gated.py T594_paired -- python -u -X utf8 scripts/t594_ceiling_paired.py --run EURCAD --eras early,mid --workers 2
    python -X utf8 scripts/t594_ceiling_paired.py --one EURCAD early p06_13b857df              # what the runner starts (one run)
    python -X utf8 scripts/t594_ceiling_paired.py --status EURCAD
    python -X utf8 scripts/t594_ceiling_paired.py --score --legs EURCAD,USDJPY                # the paired table and predict_1013j
    python -X utf8 scripts/t594_ceiling_paired.py --self-test

Reader round 6 (docs/reports/T594_reader_recount.txt, D1-D8) changed the design before any paired run: (1) a CEILING-15 TWIN p15_<hex> of every candidate is run on the current core, so the base of each
comparison is a run of the same day and core, and the f_ parent (05-06.10, another core) is only checked against its twin; (2) the ceiling-6 units whose repair moves mult_start (it changes the lot of the last
knee) are printed apart; (3) the smoke checks that the p document agrees with the parent until the first parent basket that reaches the ceiling; (4) the blocks' direction (low above / equal / below the
base) is printed beside the block interval, because the sign test over units is anti-conservative (units share episodes).
"""
from __future__ import annotations

import argparse
import dataclasses
import io
import json
import bisect
import math
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SOURCE = "ceilp"
CEILINGS = (6, 8, 10, 12)
TWIN = 15                                           # the ceiling of the pool's parents: p15_<hex> is the same candidate run again on today's core
N = 8
LOW = (6, 8)
HIGH = (10, 12)
ERA_WINDOW = {"early": "2010-05-20_2014-12-01", "mid": "2015-01-20_2022-05-01"}
SKIP = ("champion", "noop")
LEVELS_SLACK = 1
SHARE_PATH = 0.99
RATIO_730 = 1.5                                     # predict_1013j (2): the two-year baskets at ceilings 6 and 8 together, paired sum over the parents' sum, at least
RATIO_365 = 1.0                                     # predict_1013j (3): the year-long ones
SHARE_UP = 0.60                                     # predict_1013j (4): the units where the low ceiling holds at least as many year-long baskets as the parent
SHARE_AT_CEILING = 0.90
MAX_WALL_H = 9.0                                    # predict_1013j (6) as amended (amend_1014b): at most 9 hours for the 160 documents (the 7 h of 128 documents scaled)
TIE = 0.02                                          # the project's tie band of a paired ratio (scripts/t514_lever_tournament.py verdict, T-521): 2% of the LARGER of the two ratios
TIE_MIN = 0.005                                     # ... and at least this much
MAX_FLOOR_RATIO = 1.0                               # predict_1015a (7): the median piggy floor of the lowered documents over their twins' is UNDER this
BOOT_N = 6000
BOOT_SEED = 5942                                    # T-594, the paired design of 13.10.2026


def ceilp_file(sym: str, store: str = None) -> str:
    import t509_rank_transfer as T
    return os.path.join(store or T.STORE, "ceilp_%s.json" % sym)


def pname(ceiling: int, parent: str) -> str:
    """p<CC>_<hex of the parent>: the f_ name of the pool's fresh candidate under the ceiling it is run at."""
    if not parent.startswith("f_"):
        raise ValueError("the parent must be an f_ candidate of the fresh set: %r" % parent)
    return "p%02d_%s" % (ceiling, parent[2:])


def parent_name(name: str) -> str:
    return "f_" + name.split("_", 1)[1]


def paired_patch(base, parent_patch: dict, ceiling: int) -> dict:
    """The parent's patch plus everything the ceiling forces (repair_changes of the parent's own config, which includes both ceilings), validated over the config the run builds (base + patch).
    Raises ValueError with validate()'s messages when the lowered candidate is still invalid."""
    import t594_ceiling_corpus as CC
    cfg = dataclasses.replace(base, **parent_patch)
    p = dict(parent_patch)
    p.update(CC.repair_changes(cfg, ceiling))
    bad = dataclasses.replace(base, **p).validate()
    if bad:
        raise ValueError("ceiling %d: the lowered candidate is invalid: %s" % (ceiling, "; ".join(bad)[:600]))
    return p


def paired_doc(sym: str, base, parents: list, ceilings: tuple, ref: tuple) -> dict:
    """The candidates document in the shape t509.run_pair / run_one read (chosen, patch) plus parent_of: `parents` = [(f_ name, its patch)] in the fresh set's order."""
    import t594_ceiling_corpus as CC
    names, patch, ceil_of, parent_of, ms_of = [], {}, {}, {}, {}
    for c in ceilings:
        for pn, pp in parents:
            nm = pname(c, pn)
            names.append(nm)
            patch[nm] = paired_patch(base, pp, c)
            ceil_of[nm] = c
            parent_of[nm] = pn
            ms_of[nm] = any(k.startswith("mult_start_base_") for k in CC.repair_changes(dataclasses.replace(base, **pp), c))      # the repair moved a lot-multiplier start: the last knee's lot changes (reader D1)
    return {"symbol": sym, "source": SOURCE, "seed": None, "n": len(parents), "tp_floor": None, "ceilings": list(ceilings), "champion_ref": {"catalog": ref[0], "run_id": ref[1]},
            "note": "T-594 paired ceilings: the first %d candidates of the fresh set at ceilings %s, only the ceilings and what they force changed" % (len(parents), list(ceilings)),
            "champion": "champion", "chosen": ["champion"] + names, "patch": patch, "ceiling_of": ceil_of, "parent_of": parent_of, "ms_repaired_of": ms_of}


def parents_of(sym: str, n: int, loader=None) -> list:
    """[(name, patch)]: the first `n` candidates of the pair's fresh set in the saved order, the champion and the noop left out."""
    if loader is None:
        import t509_rank_transfer as T
        loader = lambda s: T.load_cands(s, "fresh")                                  # noqa: E731
    c = loader(sym)
    names = [x for x in c["chosen"] if x not in SKIP][:n]
    return [(nm, c["patch"][nm]) for nm in names]


def real_base(sym: str):
    """(the config the tournament's runs lay a candidate's patch over, the champion's reference) of a pair."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    import t485_reserve as R
    import t509_rank_transfer as T
    rm.set_profile("robo")
    champ = dict(cardfile.read_json(str(cardfile.resolve(rm.champion_of(sym)["source"])))["config"])
    return T._baseline_config(sym, champ), R.champion_ref(sym)


def with_twin(ceilings: tuple) -> tuple:
    """The ceilings of a candidates document: the twin's 15 FIRST (the twins run first: an early identity check of the design), the others in their order, no ceiling twice."""
    return (TWIN,) + tuple(c for c in ceilings if c != TWIN)


def candidates(sym: str, ceilings: tuple, n: int, log=print) -> dict:
    import t594_ceiling_corpus as CC
    base, ref = real_base(sym)
    ceilings = with_twin(ceilings)
    doc = paired_doc(sym, base, parents_of(sym, n), ceilings, ref)
    CC.save_doc(doc, ceilp_file(sym))
    log("[T-594] %s: %s; %d candidates saved to %s" % (sym, doc["note"], len(doc["chosen"]) - 1, os.path.basename(ceilp_file(sym))))
    return doc


def install() -> None:
    """Routes the rank-transfer tournament's candidate source 'ceilp' to this module's file and its one-run worker to this script (in this process and, through child_argv, in every child)."""
    import t509_rank_transfer as T
    if SOURCE not in T.SOURCES:
        T.SOURCES = tuple(T.SOURCES) + (SOURCE,)
    orig = T.cand_path
    if not getattr(orig, "_ceilp_patched", False):
        def cand_path(sym, source="pool"):
            return ceilp_file(sym) if source == SOURCE else orig(sym, source)
        cand_path._ceilp_patched = True
        T.cand_path = cand_path
    orig_child = T.child_argv
    if not getattr(orig_child, "_ceilp_patched", False):
        def child_argv(sym, era, name, source="pool"):
            if source != SOURCE:
                return orig_child(sym, era, name, source)
            return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, era, name]
        child_argv._ceilp_patched = True
        T.child_argv = child_argv


def status(sym: str, log=print, store: str = None, run_path=None) -> dict:
    """The candidates of the pair and how many of their two run documents exist."""
    import t509_rank_transfer as T
    run_path = run_path or T.run_path
    with io.open(ceilp_file(sym, store), encoding="utf-8") as f:
        c = json.load(f)
    done = {e: sum(1 for nm in c["chosen"] if nm != "champion" and os.path.exists(run_path(sym, e, nm))) for e in ("early", "mid")}
    log("[T-594] %s: %d paired candidates (ceilings %s), documents done: early %d, mid %d" % (sym, len(c["chosen"]) - 1, c["ceilings"], done["early"], done["mid"]))
    return done


def sign_p(up: int, down: int) -> float:
    """Exact two-sided sign test on the units that moved (ties dropped): twice the tail of Binomial(n, 1/2), at most 1; 1.0 with no moved unit."""
    n = up + down
    if n == 0:
        return 1.0
    k = min(up, down)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / float(2 ** n)
    return min(1.0, 2.0 * tail)


def unit_counts(rows: list, G) -> dict:
    """The counts of one document's baskets that the comparison needs: lifetimes of 90, 365 and 730 days or more, the year-long ones that end at or above the document's ceiling, the largest final knees."""
    ceil = max([r[G.CEIL] for r in rows if r[G.CEIL] is not None] or [0])
    yr = [r for r in rows if r[G.LIFE] >= G.YEAR]
    return {"n90": sum(1 for r in rows if r[G.LIFE] >= G.LONG), "n365": len(yr), "n730": sum(1 for r in rows if r[G.LIFE] >= G.TWO_YEARS), "at_ceiling": sum(1 for r in yr if r[G.KNEES] >= ceil),
            "max_knees": max([r[G.KNEES] for r in rows] or [0])}


def halfyear(open_time) -> tuple:
    """(year, 1 or 2): the half-year of an ISO open time; the unit of an 'episode' in the block bootstrap (reader round 5: the year-long baskets of a pair come from a few price episodes, not from independent draws)."""
    s = str(open_time)
    return (int(s[:4]), 1 if int(s[5:7]) <= 6 else 2)


def long_blocks(doc: dict, days: float) -> dict:
    """{half-year of the open date: number of baskets of `days` days or more} of a run document; baskets with no open time are left out."""
    out = {}
    for c in doc["cycles_raw"]:
        if (c.get("lifetime_hours") or 0) / 24.0 >= days and c.get("open_time"):
            k = halfyear(c["open_time"])
            out[k] = out.get(k, 0) + 1
    return out


def interval95(ratios: list) -> tuple:
    """(low, high): the 2.5% and 97.5% points of a NON-EMPTY sorted list of bootstrap ratios."""
    return ratios[int(0.025 * len(ratios))], ratios[max(int(0.975 * len(ratios)) - 1, 0)]


def _blocks(units: list, group: tuple, key: str) -> list:
    """[[low count, base count]] per block = pair x window x half-year of the open date, over the units at the ceilings of `group` (blocks that hold at least one such basket in either document)."""
    blocks = {}
    for u in units:
        if u["ceiling"] not in group:
            continue
        for idx in (0, 1):
            for hy, n in u[key][idx].items():
                blocks.setdefault((u["sym"], u["era"], hy), [0, 0])[idx] += n
    return list(blocks.values())


def block_signs(units: list, group: tuple, key: str) -> tuple:
    """(up, same, down): the blocks where the low-ceiling document holds more / the same / fewer such baskets than the base document."""
    B = _blocks(units, group, key)
    return sum(1 for b in B if b[0] > b[1]), sum(1 for b in B if b[0] == b[1]), sum(1 for b in B if b[0] < b[1])


def block_ratio(units: list, group: tuple, key: str, n_boot: int = BOOT_N, seed: int = BOOT_SEED) -> tuple:
    """(point ratio, low, high, blocks): the paired ratio of the baskets at the ceilings of `group` to the parents', with a 95% interval from a bootstrap whose unit is the BLOCK = pair x window x half-year of
    the open date (blocks that hold at least one such basket in either document); `key` is 'blk365' or 'blk730' (a unit's pair of {half-year: count} for the low document and for the parent). The interval is
    (nan, nan) when no resample has a parent basket."""
    B = _blocks(units, group, key)
    lo_s, par_s = sum(b[0] for b in B), sum(b[1] for b in B)
    point = lo_s / float(par_s) if par_s else float("inf") if lo_s else float("nan")
    rng = random.Random(seed)
    ratios = []
    for _ in range(n_boot if B else 0):
        pick = [B[rng.randrange(len(B))] for _ in B]
        p = sum(b[1] for b in pick)
        if p:
            ratios.append(sum(b[0] for b in pick) / float(p))
    ratios.sort()
    if not ratios:
        return point, float("nan"), float("nan"), len(B)
    return (point,) + interval95(ratios) + (len(B),)


def episode_lines(units: list) -> list:
    """The block-bootstrap reading of the paired ratios at ceilings 6+8 and 10+12 (year-long and two-year), one line each."""
    L = ["EPISODE BLOCKS (blocks = pair x window x half-year of the open date, %d resamples, seed %d; the point ratio is the sum over the low documents against the sum over their parents):" % (BOOT_N, BOOT_SEED)]
    for tag, g in (("6+8", LOW), ("10+12", HIGH), ("6", (6,)), ("8", (8,)), ("10", (10,)), ("12", (12,)), ("all four", LOW + HIGH)):
        for what, key in (("year-long", "blk365"), ("two-year", "blk730")):
            r, lo, hi, nb = block_ratio(units, g, key)
            up, same, down = block_signs(units, g, key)
            L.append("  ceilings %-8s %-9s ratio %.2f [%.2f, %.2f] over %d blocks; low above / equal / below the base in %d / %d / %d blocks" % (tag, what, r, lo, hi, nb, up, same, down))
    return L


def match_longs(dl: dict, db: dict, ep, days: float = 365.0, tol_h: float = 24.0) -> dict:
    """The MECHANISM table of reader round 9 (R9-6). Every basket of `days` days or more of the lowered document `dl` is matched to the BASE document's basket of the same side opening within `tol_h` hours:
    `same` = the base basket is long too (the same hang; its life in the lowered document is longer / equal within a day / shorter), `new_short` = the base closed that entry in less than `days` (a NEW hang;
    the base lives and the lowered lives are kept for the medians), `new_none` = no base basket that day; `lost` = the base's long baskets with no long counterpart in the lowered document (part of that is path
    divergence, which cannot be separated)."""
    def cycles(doc):
        return [(c.get("direction"), ep(c["open_time"]), (c.get("lifetime_hours") or 0) / 24.0) for c in doc["cycles_raw"] if c.get("open_time")]

    def index(rows):
        out = {}
        for d, t, life in sorted(rows, key=lambda r: (str(r[0]), r[1])):
            out.setdefault(d, ([], []))
            out[d][0].append(t)
            out[d][1].append(life)
        return out
    tol = tol_h * 3600.0
    low, base = cycles(dl), cycles(db)
    ib = index(base)

    def nearest(idx, d, t):
        if d not in idx:
            return None
        ts, lives = idx[d]
        i = bisect.bisect_left(ts, t)
        best = None
        for j in (i - 1, i):
            if 0 <= j < len(ts) and abs(ts[j] - t) <= tol and (best is None or abs(ts[j] - t) < abs(ts[best] - t)):
                best = j
        return None if best is None else lives[best]
    out = {"same": 0, "same_longer": 0, "same_equal": 0, "same_shorter": 0, "new_short": 0, "new_none": 0, "lost": 0, "new_short_base_lives": [], "new_short_low_lives": []}
    long_low = [r for r in low if r[2] >= days]
    for d, t, life in long_low:
        b = nearest(ib, d, t)
        if b is None:
            out["new_none"] += 1
        elif b >= days:
            out["same"] += 1
            out["same_longer" if life > b + 1.0 else "same_shorter" if life < b - 1.0 else "same_equal"] += 1
        else:
            out["new_short"] += 1
            out["new_short_base_lives"].append(b)
            out["new_short_low_lives"].append(life)
    il = index(long_low)
    for d, t, life in base:
        if life >= days and nearest(il, d, t) is None:
            out["lost"] += 1
    return out


def mechanism_lines(units: list, groups=(("6+8", LOW), ("10+12", HIGH))) -> list:
    """The matched-basket table per group of ceilings: how many of the lowered documents' year-long baskets are the same hangs, new hangs or without a base basket, and how many of the base's are lost."""
    L = ["MECHANISM (every year-long basket of a lowered document matched to the base document's basket of the same side opening within a day):"]
    for tag, g in groups:
        U = [u for u in units if u["ceiling"] in g and u.get("match")]
        if not U:
            continue
        tot = {k: sum(u["match"][k] for u in U) for k in ("same", "same_longer", "same_equal", "same_shorter", "new_short", "new_none", "lost")}
        bl = [x for u in U for x in u["match"]["new_short_base_lives"]]
        ll = [x for u in U for x in u["match"]["new_short_low_lives"]]
        n = tot["same"] + tot["new_short"] + tot["new_none"]
        L.append("  ceilings %-5s %d year-long baskets: %d the same hang as the base (%d longer / %d equal / %d shorter), %d NEW hangs (entries the base closed in under a year; base life median %s d, lowered life median %s d), %d without a base basket; %d of the base's year-long baskets have no year-long counterpart" % (
            tag, n, tot["same"], tot["same_longer"], tot["same_equal"], tot["same_shorter"], tot["new_short"], ("%.0f" % statistics.median(bl)) if bl else "-", ("%.0f" % statistics.median(ll)) if ll else "-", tot["new_none"], tot["lost"]))
    return L


def window_lines(units: list, group: tuple = LOW) -> list:
    """Year-long and two-year baskets (lowered / base) at the ceilings of `group` per pair and window: where the excess sits."""
    L = ["BY PAIR AND WINDOW (ceilings %s; lowered / base): year-long | two-year" % "+".join(str(c) for c in group)]
    for sym, era in sorted({(u["sym"], u["era"]) for u in units if u["ceiling"] in group}):
        U = [u for u in units if u["ceiling"] in group and u["sym"] == sym and u["era"] == era]
        L.append("  %-7s %-5s | %4d / %-4d | %4d / %-4d" % (sym, era, sum(u["low"]["n365"] for u in U), sum(u["par"]["n365"] for u in U), sum(u["low"]["n730"] for u in U), sum(u["par"]["n730"] for u in U)))
    return L


def same_cycles(da: dict, db: dict) -> bool:
    """Two run documents with the same cycles: the same count and, pairwise in order, the same open time, close time and profit (to 1e-9)."""
    ca, cb = da["cycles_raw"], db["cycles_raw"]
    return len(ca) == len(cb) and all(x.get("open_time") == y.get("open_time") and x.get("close_time") == y.get("close_time") and abs((x.get("profit") or 0) - (y.get("profit") or 0)) < 1e-9 for x, y in zip(ca, cb))


def twin_lines(twins: list) -> list:
    """The identity of the ceiling-15 twins with their f_ parents (core and date drift of the pool): how many agree cycle for cycle, and the first few that do not."""
    if not twins:
        return ["CEILING-15 TWINS: none run yet"]
    same = [t for t in twins if t["same"]]
    L = ["CEILING-15 TWINS: %d of %d identical to their f_ parents cycle for cycle (open time, close time, profit)" % (len(same), len(twins))]
    for t in [t for t in twins if not t["same"]][:5]:
        L.append("  differs: %s %s %s (%d cycles against the parent's %d)" % (t["sym"], t["era"], t["name"], t["n"], t["n_parent"]))
    return L


def real_metric(doc: dict, era: str) -> dict:
    """{income, floor, yearly, trades} of a run document over its history window (t514 cell_metric: the piggy floor on the hourly curves; the same call as scripts/t594_lever_paired.py)."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    d0, d1 = T8.COMMON_ERA[era]
    return K.cell_metric(doc, T8._ep(d0), T8._ep(d1))


def stopped_out(doc: dict) -> bool:
    """Did the run end in a stop-out (the document's stop_out outcome)? A missing field is no stop-out."""
    return bool(((doc.get("stop_out") or {}).get("outcome") or {}).get("stopped_out"))


def floor_ratio(u: dict):
    """The piggy floor of the lowered document over the floor of its base; None when a metric is missing or the base floor is not positive."""
    ml, mb = u.get("m_low"), u.get("m_par")
    if not ml or not mb or not mb.get("floor") or mb["floor"] <= 0:
        return None
    return ml["floor"] / float(mb["floor"])


def yearly_cmp(u: dict):
    """+1 when the lowered document's yearly ratio (income over floor per year) beats its base's, -1 when it loses, 0 when they are tied (the project's band: TIE of the larger ratio, at least TIE_MIN); None when a ratio is missing."""
    ml, mb = u.get("m_low"), u.get("m_par")
    if not ml or not mb or ml.get("yearly") is None or mb.get("yearly") is None:
        return None
    a, b = ml["yearly"], mb["yearly"]
    tol = max(TIE * max(abs(a), abs(b)), TIE_MIN)
    d = a - b
    return 0 if abs(d) <= tol else (1 if d > 0 else -1)


def compare(syms, ceilings: tuple, eras=("early", "mid"), pool: str = None, reader=None, base_of=None, store: str = None, log=print, metric=None) -> tuple:
    """(units, missing, twins): one unit per (pair, window, candidate, ceiling below the twin's) with the counts of the low-ceiling document and of its BASE document: the ceiling-15 twin p15_<hex> when it
    exists (same core and day), else the f_ parent of the pool; `missing` lists the documents not found; `twins` lists every twin next to its f_ parent (identical cycle for cycle or not). Each unit also
    carries the money of both documents (`metric(doc, era)`, default real_metric) and their stop-out flags (predict_1015a items (7) and (8))."""
    import gzip
    import t594_age_report as AR
    import t594_geometry_hangs as G
    pool = pool or G.POOL
    base_of = base_of or G.real_base_of()
    reader = reader or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
    metric = metric or real_metric
    units, missing, twins = [], [], []
    for sym in syms:
        with io.open(ceilp_file(sym, store), encoding="utf-8") as f:
            c = json.load(f)
        for e in eras:
            win = ERA_WINDOW[e]
            for nm in c["chosen"]:
                if nm == "champion":
                    continue
                par = c["parent_of"][nm]
                p_path, f_path = os.path.join(pool, "%s_%s_%s.json.gz" % (sym, nm, win)), os.path.join(pool, "%s_%s_%s.json.gz" % (sym, par, win))
                t_path = os.path.join(pool, "%s_%s_%s.json.gz" % (sym, pname(TWIN, par), win))
                if c["ceiling_of"][nm] == TWIN:                                    # a twin is no unit: it is the base of the others and is checked against its parent
                    if os.path.exists(p_path) and os.path.exists(f_path):
                        dt_, df_ = reader(p_path), reader(f_path)
                        twins.append({"sym": sym, "era": e, "name": nm, "parent": par, "same": same_cycles(dt_, df_), "n": len(dt_["cycles_raw"]), "n_parent": len(df_["cycles_raw"])})
                    continue
                basis = "twin" if os.path.exists(t_path) else "parent"
                b_path = t_path if basis == "twin" else f_path
                if not (os.path.exists(p_path) and os.path.exists(b_path)):
                    missing.append((sym, e, nm, par))
                    continue
                dp, df = reader(p_path), reader(b_path)
                rp, _ep = G.rows_of_doc(dp, dict(base_of(sym), **(dp.get("config_patch") or {})), sym, "p", win[:4])
                rf, _ef = G.rows_of_doc(df, dict(base_of(sym), **(df.get("config_patch") or {})), sym, "f", win[:4])
                u = {"sym": sym, "era": e, "name": nm, "parent": par, "ceiling": c["ceiling_of"][nm], "side_years": sum(x[G.LIFE] for x in _ep), "path": p_path}
                u["low"], u["par"] = unit_counts(rp, G), unit_counts(rf, G)
                u["basis"], u["ms_repaired"] = basis, bool((c.get("ms_repaired_of") or {}).get(nm, False))
                u["match"] = match_longs(dp, df, AR.real_ep)
                u["blk365"], u["blk730"] = (long_blocks(dp, 365), long_blocks(df, 365)), (long_blocks(dp, 730), long_blocks(df, 730))
                u["levels"] = max([int(x.get("levels") or 0) for x in dp["cycles_raw"]] or [0])
                u["seconds"] = dp.get("seconds") or 0.0
                u["mtime"] = os.path.getmtime(p_path)
                u["m_low"], u["m_par"] = metric(dp, e), metric(df, e)
                u["stop_low"], u["stop_par"] = stopped_out(dp), stopped_out(df)
                units.append(u)
    return units, missing, twins


def table(units: list, ceilings: tuple) -> list:
    """Per ceiling and for the groups 6+8 and 10+12: units, sums of the year-long and two-year counts (low, parent, ratio), units where the low document holds more / the same / fewer year-long baskets, the sign p."""
    L = ["ceiling | units | year-long: low / parent  ratio | two-year: low / parent  ratio | units with year-long up / same / down  sign p"]
    groups = [(str(c), (lambda u, c=c: u["ceiling"] == c)) for c in ceilings if c != TWIN] + [("6+8", lambda u: u["ceiling"] in LOW), ("10+12", lambda u: u["ceiling"] in HIGH)]
    for c in sorted({u["ceiling"] for u in units if u.get("ms_repaired")}):                # the units whose repair moved mult_start act on the last knee's lot: printed apart (reader D1)
        groups.append(("%d rep" % c, lambda u, c=c: u["ceiling"] == c and u.get("ms_repaired")))
        groups.append(("%d neu" % c, lambda u, c=c: u["ceiling"] == c and not u.get("ms_repaired")))
    for tag, pred in groups:
        U = [u for u in units if pred(u)]
        if not U:
            continue
        s365, p365 = sum(u["low"]["n365"] for u in U), sum(u["par"]["n365"] for u in U)
        s730, p730 = sum(u["low"]["n730"] for u in U), sum(u["par"]["n730"] for u in U)
        up = sum(1 for u in U if u["low"]["n365"] > u["par"]["n365"])
        dn = sum(1 for u in U if u["low"]["n365"] < u["par"]["n365"])
        L.append("%7s | %5d | %5d / %5d  %s | %5d / %5d  %s | %3d / %3d / %3d  p = %.3f" % (tag, len(U), s365, p365, ("%.2f" % (s365 / float(p365))) if p365 else "inf" if s365 else "-",
                                                                                      s730, p730, ("%.2f" % (s730 / float(p730))) if p730 else "inf" if s730 else "-", up, len(U) - up - dn, dn, sign_p(up, dn)))
    return L


def floor_lines(units: list) -> list:
    """Per ceiling, for 6+8, 10+12 and all units: the median floor ratio of the lowered document to its base, the units with a lower / equal / higher floor, the sum of the change of liquidation income and
    the stop-outs (lowered / base)."""
    L = ["FLOOR AND MONEY (lowered document over its base, piggy floor and liquidation income on the hourly curves): group | units | median floor x | floor lower / same / higher | sum of income change | stop-outs lowered / base | yearly ratio won / lost / tied | median trades x"]
    groups = [(str(c), (lambda u, c=c: u["ceiling"] == c)) for c in sorted({u["ceiling"] for u in units})] + [("6+8", lambda u: u["ceiling"] in LOW), ("10+12", lambda u: u["ceiling"] in HIGH), ("all", lambda u: True)]
    for tag, pred in groups:
        U = [u for u in units if pred(u)]
        if not U:
            continue
        fr = [r for r in (floor_ratio(u) for u in U) if r is not None]
        lower, higher = sum(1 for r in fr if r < 1.0 - 1e-9), sum(1 for r in fr if r > 1.0 + 1e-9)
        dinc = sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U if u.get("m_low") and u.get("m_par"))
        yc = [c for c in (yearly_cmp(u) for u in U) if c is not None]
        tr = [u["m_low"]["trades"] / float(u["m_par"]["trades"]) for u in U if u.get("m_low") and u.get("m_par") and u["m_par"].get("trades")]
        L.append("%7s | %5d | %6s | %3d / %3d / %3d | %12.0f | %2d / %2d | %3d / %3d / %3d | %s" % (
            tag, len(U), ("x%.2f" % statistics.median(fr)) if fr else "-", lower, len(fr) - lower - higher, higher, dinc, sum(1 for u in U if u.get("stop_low")), sum(1 for u in U if u.get("stop_par")),
            sum(1 for c in yc if c > 0), sum(1 for c in yc if c < 0), sum(1 for c in yc if c == 0), ("x%.2f" % statistics.median(tr)) if tr else "-"))
    return L


def score(units: list, missing: list, ceilings: tuple) -> list:
    """predict_1013j as lines (items 1-6) and the floor and stop-out lines of predict_1015a (items 7-8), HIT or MISS with the number."""
    L = []
    ok = [u for u in units if u["levels"] <= u["ceiling"] + LEVELS_SLACK]
    a = len(ok) / float(len(units)) if units else 0.0
    L.append("%s (1) the changed path: %d of %d paired documents have the largest levels at most ceiling + %d (%.1f%%; hit at least %.0f%%); %d documents missing" % (
        "HIT " if a >= SHARE_PATH else "MISS", len(ok), len(units), LEVELS_SLACK, 100 * a, 100 * SHARE_PATH, len(missing)))
    U = [u for u in units if u["ceiling"] in LOW]
    s730, p730 = sum(u["low"]["n730"] for u in U), sum(u["par"]["n730"] for u in U)
    r730 = s730 / float(p730) if p730 else float("inf") if s730 else float("nan")
    L.append("%s (2) two-year baskets at ceilings 6 and 8 together: %d against %d of the same candidates at ceiling 15: ratio %.2f (hit: at least %.2f)" % ("HIT " if (r730 == r730 and r730 >= RATIO_730) else "MISS", s730, p730, r730, RATIO_730))
    s365, p365 = sum(u["low"]["n365"] for u in U), sum(u["par"]["n365"] for u in U)
    r365 = s365 / float(p365) if p365 else float("inf") if s365 else float("nan")
    L.append("%s (3) year-long baskets at ceilings 6 and 8 together: %d against %d: ratio %.2f (hit: at least %.2f)" % ("HIT " if (r365 == r365 and r365 >= RATIO_365) else "MISS", s365, p365, r365, RATIO_365))
    act = [u for u in U if u["low"]["n365"] or u["par"]["n365"]]
    held = [u for u in act if u["low"]["n365"] >= u["par"]["n365"]]
    sh = len(held) / float(len(act)) if act else float("nan")
    L.append("%s (4) units at ceilings 6 and 8 with a year-long basket in either document: %d; the low ceiling holds at least as many in %d (%.1f%%; hit at least %.0f%%)" % (
        "HIT " if (sh == sh and sh >= SHARE_UP) else "MISS", len(act), len(held), 100 * sh if sh == sh else float("nan"), 100 * SHARE_UP))
    parts, allok = [], True
    for c in sorted({u["ceiling"] for u in units}):
        at = sum(u["low"]["at_ceiling"] for u in units if u["ceiling"] == c)
        yr = sum(u["low"]["n365"] for u in units if u["ceiling"] == c)
        share = at / float(yr) if yr else 1.0
        allok = allok and share >= SHARE_AT_CEILING
        parts.append("ceiling %d: %d of %d (%.1f%%)" % (c, at, yr, 100 * share))
    L.append("%s (5) year-long baskets with final knees at or above the ceiling: %s (hit: at least %.0f%% at every ceiling)" % ("HIT " if allok else "MISS", "; ".join(parts), 100 * SHARE_AT_CEILING))
    wall = ((max(u["mtime"] for u in units) - min(u["mtime"] for u in units) + min(u["seconds"] for u in units)) / 3600.0) if units else 0.0
    work = sum(u["seconds"] for u in units) / 3600.0
    L.append("%s (6) cost: %d documents, %.2f worker-hours, wall time about %.2f h (first to last file plus the shortest run; hit: at most %.0f h)" % ("HIT " if wall <= MAX_WALL_H else "MISS", len(units), work, wall, MAX_WALL_H))
    fr = [r for r in (floor_ratio(u) for u in units) if r is not None]
    fl = [r for r in (floor_ratio(u) for u in units if u["ceiling"] in LOW) if r is not None]
    med = statistics.median(fr) if fr else float("nan")
    L.append("%s (7) floor: median ratio of the lowered documents' piggy floor to their bases' over %d of %d units: x%.2f (hit: under x%.2f); ceilings 6 and 8 alone x%.2f over %d units" % (
        "HIT " if (med == med and med < MAX_FLOOR_RATIO) else "MISS", len(fr), len(units), med, MAX_FLOOR_RATIO, statistics.median(fl) if fl else float("nan"), len(fl)))
    n_low, n_par = sum(1 for u in units if u.get("stop_low")), sum(1 for u in units if u.get("stop_par"))
    L.append("%s (8) stop-outs: %d of %d lowered documents and %d of the bases stopped out (hit: none)" % ("HIT " if n_low + n_par == 0 else "MISS", n_low, len(units), n_par))
    return L


def divergence_check(dp: dict, df: dict, ceiling: int) -> tuple:
    """(n before, n identical, first divergence): the parent's cycles that opened before its first basket with final knees at or above the ceiling (the earliest the capped run can differ) must reappear in
    the low-ceiling document with the same open time, close time and profit (reader D4). `first` is that basket's open time, or None when the parent never reaches the ceiling."""
    reach = [x["open_time"] for x in df["cycles_raw"] if x.get("open_time") and int(x.get("levels") or 0) >= ceiling]
    first = min(reach) if reach else None
    byk = {(x.get("direction"), x.get("open_time")): x for x in dp["cycles_raw"]}
    before = [x for x in df["cycles_raw"] if x.get("open_time") and (first is None or x["open_time"] < first)]
    ok = 0
    for x in before:
        m = byk.get((x.get("direction"), x.get("open_time")))
        if m is not None and m.get("close_time") == x.get("close_time") and abs((m.get("profit") or 0) - (x.get("profit") or 0)) < 1e-9:
            ok += 1
    return len(before), ok, first


def smoke(sym: str, era: str, name: str, base, c: dict, dp: dict, df: dict) -> list:
    """The mini-run of the paired design JUDGED BY NUMBER (CLAUDE.md: a mini-run that returns a copy of the baseline is the failure to catch). `c` = the pair's ceilp document, `dp` / `df` = the low-ceiling run
    document and its parent's. Each line is HIT or MISS: the patch of the run is the one this module drew (its ceilings and every field of it), the config it builds validates, no basket climbed past the
    ceiling + 1, and the cycles differ from the parent's (a document equal to its parent means the lowered ceiling did nothing)."""
    ceiling = c["ceiling_of"][name]
    cp = dp.get("config_patch") or {}
    want = c["patch"][name]
    miss = {k: (cp.get(k), v) for k, v in want.items() if cp.get(k) != v}
    ca, cf = dp["cycles_raw"], df["cycles_raw"]
    levels = max([int(x.get("levels") or 0) for x in ca] or [0])
    same = len(ca) == len(cf) and all(abs((x.get("profit") or 0) - (y.get("profit") or 0)) < 1e-9 for x, y in zip(ca, cf))
    bad = dataclasses.replace(base, **cp).validate()
    n365 = lambda cy: sum(1 for x in cy if (x.get("lifetime_hours") or 0) / 24.0 >= 365)                                                  # noqa: E731
    nb, nok, first = divergence_check(dp, df, ceiling)
    return ["%s: the document's config_patch carries the drawn patch (%d fields; differing: %s)" % ("HIT " if not miss else "MISS", len(want), miss or "none"),
            "%s: both ceilings are %s/%s (drawn %d)" % ("HIT " if (cp.get("max_open_orders_base_buy") == ceiling and cp.get("max_open_orders_base_sell") == ceiling) else "MISS", cp.get("max_open_orders_base_buy"), cp.get("max_open_orders_base_sell"), ceiling),
            "%s: the config the run builds validates (%s)" % ("HIT " if not bad else "MISS", "; ".join(bad)[:200] or "no problems"),
            "%s: the largest levels is %d, at most ceiling + %d = %d" % ("HIT " if levels <= ceiling + LEVELS_SLACK else "MISS", levels, LEVELS_SLACK, ceiling + LEVELS_SLACK),
            "%s: %d cycles against the parent's %d (year-long %d against %d)%s" % ("HIT " if not same else "MISS", len(ca), len(cf), n365(ca), n365(cf), " (IDENTICAL profits: the lowered ceiling did nothing)" if same else ""),
            "%s: %d of %d parent cycles that opened before the first parent basket reaching %d knees (%s) reappear with the same open time, close time and profit%s" % (
                "HIT " if nok == nb else "MISS", nok, nb, ceiling, first or "never", " (nothing to compare: the first basket already reaches the ceiling)" if nb == 0 else "")]


def header(now: str = None, legs: str = None) -> list:
    """The two head lines of a --score report: the title and the provenance stamp (a report cited by a finding must carry one)."""
    import datetime as dt
    import provenance
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return ["T-594: THE PAIRED CEILING COMPARISON (scripts/t594_ceiling_paired.py --score, %s)" % now,
            provenance.stamp(profile="те же первые 8 неотобранных кандидатов пула на пару (" + (legs or "EURCAD, USDJPY") + ") при потолках 6/8/10/12 против их близнецов при потолке 15 на нынешнем ядре; драйвер по сторонам, история без стоп-аута",
                             units={"деньги": "не используются, считаются циклы"}, window="2010-05-20..2022-05-01",
                             source="документы logs/t485_hist/pool (имена p06_ ... p12_ и близнецы p15_, родители f_; в gitignore): числа выписаны сюда")]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--candidates", metavar="SYM")
    ap.add_argument("--ceilings", default=",".join(str(c) for c in CEILINGS))
    ap.add_argument("--n", type=int, default=N)
    ap.add_argument("--run", metavar="SYM")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--status", metavar="SYM")
    ap.add_argument("--smoke", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--legs", default=",".join(("EURCAD", "USDJPY")))
    ap.add_argument("--pool", default=None, help="the directory of the documents for --score (default the adaptive pool; logs/t485_hist/static for the static twins of T-598)")
    ap.add_argument("--self-test", action="store_true")
    return ap


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    from python_bridge.config import SupervisorConfig
    import t594_geometry_hangs as G
    base = SupervisorConfig(symbol="EURCAD", max_open_orders_base_buy=15, max_open_orders_base_sell=15, mult_stop_base_buy=10, mult_stop_base_sell=7, mult_start_base_buy=4, mult_start_base_sell=2,
                            grid_level2_start_base_buy=0, grid_level2_start_base_sell=0, multi_lots_level2_start_base_buy=0, multi_lots_level2_start_base_sell=0)
    check(base.validate() == [], base.validate())
    import t509_rank_transfer as T509
    check(ceilp_file("S", "X").endswith(os.path.join("X", "ceilp_S.json")) and ceilp_file("S").startswith(T509.STORE) and ceilp_file("S").endswith("ceilp_S.json"), "ceilp_file: the store argument, else the tournament's own")
    # names: the parent's hex under the ceiling; a non-f_ parent is refused
    check(pname(6, "f_13b857df") == "p06_13b857df" and pname(12, "f_00000001") == "p12_00000001" and parent_name("p06_13b857df") == "f_13b857df", "names")
    try:
        pname(6, "c_13b857df")
        check(False, "a c_ parent must be refused")
    except ValueError:
        pass
    # the patch: the parent's own fields stay, the ceilings and what they force are added, the result validates; the parent's patch is not changed
    parent = {"grid_step_base_pips_buy": 23, "mult_stop_base_buy": 7, "mult_stop_base_sell": 4, "mult_start_base_sell": 2}
    saved = dict(parent)
    p6 = paired_patch(base, parent, 6)
    check(parent == saved, "the parent's patch is untouched")
    check(p6["grid_step_base_pips_buy"] == 23 and p6["max_open_orders_base_buy"] == 6 and p6["max_open_orders_base_sell"] == 6 and p6["mult_stop_base_buy"] == 6 and p6["mult_stop_base_sell"] == 4, p6)          # 7 > 6 is cut to 6; 4 stays
    check(dataclasses.replace(base, **p6).validate() == [], "the lowered candidate validates")
    p10 = paired_patch(base, {"mult_stop_base_buy": 7}, 10)
    check(p10["max_open_orders_base_buy"] == 10 and p10["mult_stop_base_buy"] == 7 and "mult_stop_base_sell" not in p10, p10)    # the baseline's own mult_stop 7 is not above 10: repair_changes lists a field only when it is
    try:
        paired_patch(base, {"mult_start_base_buy": 12, "mult_stop_base_buy": 12}, 6)
    except ValueError:
        check(False, "the repair cuts mult_start to the ceiling, so this candidate is valid")
    check(True, "ok")
    # the document
    d = paired_doc("EURCAD", base, [("f_00000001", parent), ("f_00000002", {"grid_step_base_pips_buy": 9})], (6, 8), ("cat", "run"))
    check(d["chosen"] == ["champion", "p06_00000001", "p06_00000002", "p08_00000001", "p08_00000002"] and d["ceiling_of"]["p08_00000002"] == 8 and d["parent_of"]["p06_00000002"] == "f_00000002"
          and d["source"] == SOURCE and d["n"] == 2 and d["ceilings"] == [6, 8] and d["champion_ref"] == {"catalog": "cat", "run_id": "run"} and set(d["patch"]) == set(d["chosen"][1:]), d["chosen"])
    check(d["patch"]["p08_00000002"]["grid_step_base_pips_buy"] == 9 and d["patch"]["p08_00000002"]["max_open_orders_base_sell"] == 8, d["patch"]["p08_00000002"])
    check(set(d["ms_repaired_of"]) == set(d["chosen"][1:]) and not any(d["ms_repaired_of"].values()), d["ms_repaired_of"])
    d3 = paired_doc("EURCAD", base, [("f_00000003", {"mult_start_base_buy": 12, "mult_stop_base_buy": 12})], (TWIN, 6), ("cat", "run"))
    check(d3["chosen"] == ["champion", "p15_00000003", "p06_00000003"] and d3["ms_repaired_of"] == {"p15_00000003": False, "p06_00000003": True} and d3["patch"]["p06_00000003"]["mult_start_base_buy"] == 6
          and d3["patch"]["p06_00000003"]["mult_stop_base_buy"] == 6 and d3["patch"]["p15_00000003"]["mult_start_base_buy"] == 12 and d3["patch"]["p15_00000003"]["max_open_orders_base_buy"] == 15, d3["patch"])   # the repaired value is asserted: 12 -> 6 at ceiling 6, untouched at 15
    # the first n parents of a fresh set, the champion and the noop left out
    fake = {"chosen": ["champion", "noop", "f_a", "f_b", "f_c"], "patch": {"f_a": {"x": 1}, "f_b": {"x": 2}, "f_c": {"x": 3}}}
    check(parents_of("S", 2, lambda s: fake) == [("f_a", {"x": 1}), ("f_b", {"x": 2})] and parents_of("S", 10, lambda s: fake)[-1][0] == "f_c", "first n parents")
    # the sign test: exact two-sided
    check(sign_p(0, 0) == 1.0 and abs(sign_p(5, 0) - 2.0 / 32.0) < 1e-12 and abs(sign_p(0, 5) - 2.0 / 32.0) < 1e-12 and sign_p(3, 3) == 1.0 and abs(sign_p(8, 2) - 2.0 * 56.0 / 1024.0) < 1e-12, [sign_p(5, 0), sign_p(8, 2)])
    # unit counts from rows of the pool's own layout
    def row(ceil, knees, life):
        return ("S", "p", "2010", "buy", knees, float(life), True, 10, 20, ceil, 1.5, 2000.0, None, None)
    uc = unit_counts([row(6, 6, 400), row(6, 3, 800), row(6, 6, 100), row(6, 6, 90), row(6, 6, 365), row(6, 6, 89.9)], G)
    check(uc == {"n90": 5, "n365": 3, "n730": 1, "at_ceiling": 2, "max_knees": 6}, uc)                                  # lives 400, 800, 100, 90, 365, 89.9: 90+ is 5 (90 counts), 365+ is 3 (365 counts), 730+ is 1; at the ceiling: 400 and 365 (the 800 ends at 3)
    check(unit_counts([], G) == {"n90": 0, "n365": 0, "n730": 0, "at_ceiling": 0, "max_knees": 0}, "empty")
    check(unit_counts([row(6, 6, 730), row(6, 6, 729.9)], G)["n730"] == 1, "exactly 730 days is two years")
    # the table and the score on units built by hand
    def unit(ceil, low365, par365, low730, par730, at=None, levels=None, sec=3600.0, mt=1000.0):
        return {"sym": "S", "era": "mid", "name": "p%02d_x" % ceil, "parent": "f_x", "ceiling": ceil, "side_years": 14.0, "path": "x", "low": {"n90": 0, "n365": low365, "n730": low730, "at_ceiling": low365 if at is None else at, "max_knees": ceil},
                "par": {"n90": 0, "n365": par365, "n730": par730, "at_ceiling": par365, "max_knees": 15}, "levels": ceil if levels is None else levels, "seconds": sec, "mtime": mt}
    U = [unit(6, 4, 2, 2, 1), unit(6, 3, 3, 1, 0), unit(8, 5, 1, 3, 1), unit(8, 0, 0, 0, 0), unit(10, 2, 2, 1, 1, at=1), unit(12, 1, 2, 0, 0)]
    tb = table(U, (6, 8, 10, 12))
    check(tb[0].startswith("ceiling | units |") and tb[1].startswith("      6 |     2 |     7 /     5  1.40 |     3 /     1  3.00 |   1 /   1 /   0  p = 1.000"), tb[:3])
    check(any(x.startswith("    6+8 |     4 |    12 /     6  2.00 |     6 /     2  3.00 |   2 /   2 /   0  p = 0.500") for x in tb) and any(x.startswith("  10+12 |     2 |     3 /     4  0.75 |     1 /     1  1.00 |   0 /   1 /   1  p = 1.000") for x in tb), tb)
    sc = score(U, [("S", "mid", "p06_y", "f_y")], (6, 8, 10, 12))
    check(len(sc) == 8 and sc[0].startswith("HIT  (1)") and "6 of 6" in sc[0] and "1 documents missing" in sc[0], sc[0])
    check(sc[1].startswith("HIT  (2)") and "6 against 2" in sc[1] and "ratio 3.00" in sc[1], sc[1])
    check(sc[2].startswith("HIT  (3)") and "12 against 6" in sc[2] and "ratio 2.00" in sc[2], sc[2])
    check(sc[3].startswith("HIT  (4)") and ": 3; the low ceiling holds at least as many in 3 (100.0%" in sc[3], sc[3])        # units 6/6 (4>=2), 6/6 (3>=3), 8/8 (5>=1): 3 active, all held; the 0/0 unit is not active
    check(sc[4].startswith("MISS (5)") and "ceiling 10: 1 of 2 (50.0%)" in sc[4] and "ceiling 6: 7 of 7 (100.0%)" in sc[4], sc[4])
    check(sc[5].startswith("HIT  (6)") and "6 documents, 6.00 worker-hours" in sc[5], sc[5])
    # the edges: a ratio exactly at its threshold is a hit; a path above ceiling + 1 and a long wall are misses; no paired parent sum is 'inf' or nan, never a hit by accident
    e730 = score([unit(6, 1, 1, 3, 2), unit(8, 1, 1, 0, 0)], [], (6, 8))
    check(e730[1].startswith("HIT  (2)") and "ratio 1.50" in e730[1] and e730[2].startswith("HIT  (3)") and "ratio 1.00" in e730[2], (e730[1], e730[2]))
    check(score([unit(6, 1, 1, 2, 2), unit(8, 1, 1, 0, 0)], [], (6, 8))[1].startswith("MISS (2)"), "ratio 1.0 < 1.5")
    check(score([unit(6, 0, 1, 0, 0)], [], (6,))[2].startswith("MISS (3)"), "year-long 0 against 1")
    check(score([unit(6, 1, 0, 1, 0)], [], (6,))[1].startswith("HIT  (2)") and "ratio inf" in score([unit(6, 1, 0, 1, 0)], [], (6,))[1], "parent 0, low >0: inf")
    check(score([unit(6, 0, 0, 0, 0)], [], (6,))[1].startswith("MISS (2)") and "ratio nan" in score([unit(6, 0, 0, 0, 0)], [], (6,))[1], "0 / 0 is nan, a miss")
    check(score([unit(6, 1, 1, 1, 1, levels=8)], [], (6,))[0].startswith("MISS (1)") and score([unit(6, 1, 1, 1, 1, levels=7)], [], (6,))[0].startswith("HIT  (1)"), "levels: ceiling + 1 is allowed, + 2 is not")
    check(score([unit(6, 1, 1, 1, 1, mt=1000.0), unit(8, 1, 1, 1, 1, mt=1000.0 + 9 * 3600.0)], [], (6, 8))[5].startswith("MISS (6)") and score([unit(6, 1, 1, 1, 1, mt=1000.0), unit(8, 1, 1, 1, 1, mt=1000.0 + 8 * 3600.0)], [], (6, 8))[5].startswith("HIT  (6)"),
          "wall: 9 h of span plus the shortest run (1 h) is 10 h; 8 h plus 1 h is exactly 9 h")
    check(score([], [], ())[0].startswith("MISS (1)") and score([], [], ())[5].startswith("HIT  (6)") and "0 documents" in score([], [], ())[5], "nothing paired")
    # (1): a share of the documents, and exactly 99% is a hit with its percentages printed
    half = score([unit(6, 1, 1, 1, 1), unit(6, 1, 1, 1, 1, levels=9)], [], (6,))[0]
    check(half.startswith("MISS (1)") and "1 of 2 paired documents" in half and "(50.0%; hit at least 99%)" in half, half)
    p99 = score([unit(6, 1, 1, 1, 1, levels=(6 if i < 99 else 9)) for i in range(100)], [], (6,))[0]
    check(p99.startswith("HIT  (1)") and "99 of 100 paired documents" in p99 and "(99.0%; hit at least 99%)" in p99, p99)
    # (4): a unit with a year-long basket in only one document is active (low 2, parent 0), and exactly 60% held is a hit
    act = score([unit(6, 2, 0, 0, 0), unit(6, 0, 3, 0, 0), unit(6, 1, 1, 0, 0), unit(6, 1, 2, 0, 0), unit(6, 4, 4, 0, 0)], [], (6,))[3]
    check(act.startswith("HIT  (4)") and ": 5; the low ceiling holds at least as many in 3 (60.0%; hit at least 60%)" in act, act)
    check(score([unit(6, 2, 0, 0, 0), unit(6, 0, 3, 0, 0), unit(6, 0, 2, 0, 0), unit(6, 1, 2, 0, 0), unit(6, 4, 4, 0, 0)], [], (6,))[3].startswith("MISS (4)"), "2 of 5 held is below 60%")
    # (5): exactly 90% is a hit, a ceiling with no year-long basket prints 0 of 0 (100.0%), nothing at all is a hit with no parts; the hit threshold is printed
    nine = score([unit(6, 10, 0, 0, 0, at=9), unit(8, 0, 0, 0, 0)], [], (6, 8))[4]
    check(nine.startswith("HIT  (5)") and "ceiling 6: 9 of 10 (90.0%)" in nine and "ceiling 8: 0 of 0 (100.0%)" in nine and "(hit: at least 90% at every ceiling)" in nine, nine)
    check(score([unit(6, 10, 0, 0, 0, at=8)], [], (6,))[4].startswith("MISS (5)"), "80% at the ceiling")
    nothing = score([], [], ())
    check(nothing[4].startswith("HIT  (5)") and "wall time about 0.00 h" in nothing[5], nothing)
    # the episode blocks: the half-year of an open date, the counts per half-year, the block bootstrap
    check(halfyear("2015-06-30T23:59:59") == (2015, 1) and halfyear("2015-07-01T00:00:00") == (2015, 2) and halfyear("2010-01-01T00:00:00.123") == (2010, 1) and halfyear("2022-12-31T00:00:00") == (2022, 2), "half-years")
    cyc_ = lambda days, o: {"lifetime_hours": days * 24.0, "open_time": o}                                                      # noqa: E731
    lb_doc = {"cycles_raw": [cyc_(400, "2015-02-01T00:00:00"), cyc_(800, "2015-03-01T00:00:00"), cyc_(364.9, "2015-08-01T00:00:00"), cyc_(365, "2016-08-01T00:00:00"), cyc_(900, None), cyc_(900, "")]}
    check(long_blocks(lb_doc, 365) == {(2015, 1): 2, (2016, 2): 1} and long_blocks(lb_doc, 730) == {(2015, 1): 1} and long_blocks({"cycles_raw": []}, 365) == {}, "long_blocks")
    bu = lambda ceil, lo, par, sym="S", era="mid": {"sym": sym, "era": era, "ceiling": ceil, "blk365": (lo, par), "blk730": (lo, par)}                  # noqa: E731
    same = [bu(6, {(2015, 1): 2}, {(2015, 1): 1}), bu(8, {(2016, 1): 4}, {(2016, 1): 2})]
    r1 = block_ratio(same, LOW, "blk365")
    check(r1 == (2.0, 2.0, 2.0, 2) and block_ratio(same, HIGH, "blk365")[3] == 0, r1)                                          # two blocks, both 2:1 -> every resample is 2; no block at 10 and 12
    two = [bu(6, {(2015, 1): 3}, {(2015, 1): 1}), bu(8, {(2016, 2): 1}, {(2016, 2): 3})]
    r2 = block_ratio(two, LOW, "blk365")
    check(r2[0] == 1.0 and abs(r2[1] - 1.0 / 3.0) < 1e-12 and r2[2] == 3.0 and r2[3] == 2, r2)                                  # blocks [3,1] and [1,3]: a resample is 3, 1 or 1/3 with probability 1/4, 1/2, 1/4
    r3 = block_ratio([bu(6, {(2015, 1): 2}, {})], LOW, "blk365")
    check(r3[0] == float("inf") and r3[1] != r3[1] and r3[2] != r3[2] and r3[3] == 1, r3)                                     # a low basket and no parent basket: inf, no interval
    r4 = block_ratio([], LOW, "blk365")
    check(r4[0] != r4[0] and r4[1] != r4[1] and r4[3] == 0, r4)
    check(block_ratio(two, LOW, "blk365") == r2 and block_ratio(two, LOW, "blk365", seed=1)[1:3] == (r2[1], r2[2]), "the seed is fixed: the same call gives the same interval")
    check(interval95([float(i) for i in range(1, 1001)]) == (26.0, 975.0) and interval95([5.0]) == (5.0, 5.0) and interval95([1.0, 2.0]) == (1.0, 1.0) and interval95([float(i) for i in range(1, 41)]) == (2.0, 39.0), "the 2.5% and 97.5% points")
    sep = block_ratio([bu(6, {(2015, 1): 3}, {(2015, 1): 1}), bu(6, {(2015, 1): 1}, {(2015, 1): 3}, era="early"), bu(6, {(2015, 1): 1}, {(2015, 1): 1}, sym="T")], LOW, "blk365")
    check(sep[3] == 3 and abs(sep[0] - 5.0 / 5.0) < 1e-12, sep)                                                                # the same half-year of another window or another pair is another block
    two_y = [dict(bu(6, {}, {}), blk365=({(2015, 1): 3}, {(2015, 1): 1}), blk730=({(2015, 1): 2}, {(2015, 1): 2}))]
    check(block_ratio(two_y, LOW, "blk365")[0] == 3.0 and block_ratio(two_y, LOW, "blk730")[0] == 1.0, "the two keys are read separately")
    el = episode_lines(two + [bu(10, {(2017, 1): 1}, {(2017, 1): 2})])
    check(el[0].startswith("EPISODE BLOCKS (blocks = pair x window x half-year of the open date, 6000 resamples, seed 5942;") and len(el) == 15
          and el[1] == "  ceilings 6+8      year-long ratio 1.00 [0.33, 3.00] over 2 blocks; low above / equal / below the base in 1 / 0 / 1 blocks" and el[2].startswith("  ceilings 6+8      two-year  ratio 1.00 [0.33, 3.00] over 2 blocks; low above")
          and el[3] == "  ceilings 10+12    year-long ratio 0.50 [0.50, 0.50] over 1 blocks; low above / equal / below the base in 0 / 0 / 1 blocks", el)
    check(el[5] == "  ceilings 6        year-long ratio 3.00 [3.00, 3.00] over 1 blocks; low above / equal / below the base in 1 / 0 / 0 blocks" and el[7].startswith("  ceilings 8        year-long ratio 0.33 [0.33, 0.33] over 1 blocks")
          and el[9].startswith("  ceilings 10       year-long ratio 0.50") and el[11] == "  ceilings 12       year-long ratio nan [nan, nan] over 0 blocks; low above / equal / below the base in 0 / 0 / 0 blocks"
          and el[13].startswith("  ceilings all four year-long ratio 0.83 [") and "over 3 blocks" in el[13], el[5:14])                                      # the single ceilings and the four together
    check(block_signs(same, LOW, "blk365") == (2, 0, 0) and block_signs(two, LOW, "blk365") == (1, 0, 1) and block_signs([bu(6, {(2015, 1): 2}, {(2015, 1): 2})], LOW, "blk365") == (0, 1, 0) and block_signs([], LOW, "blk365") == (0, 0, 0)
          and block_signs(two, HIGH, "blk365") == (0, 0, 0), "block signs")
    # same cycles and the twin lines
    cc_ = lambda o, c, p: {"open_time": o, "close_time": c, "profit": p}                                                          # noqa: E731
    d1 = {"cycles_raw": [cc_("a", "b", 1.0), cc_("c", None, None)]}
    check(same_cycles(d1, {"cycles_raw": [cc_("a", "b", 1.0 + 1e-12), cc_("c", None, 0.0)]}) and not same_cycles(d1, {"cycles_raw": [cc_("a", "b", 1.0)]}) and not same_cycles(d1, {"cycles_raw": [cc_("a", "b", 1.0), cc_("c", "d", None)]})
          and not same_cycles(d1, {"cycles_raw": [cc_("a", "b", 1.0), cc_("x", None, None)]}) and not same_cycles(d1, {"cycles_raw": [cc_("a", "b", 1.0 + 2e-9), cc_("c", None, None)]}) and same_cycles({"cycles_raw": []}, {"cycles_raw": []}), "same_cycles")
    check(with_twin((6, 8, 15, 10)) == (15, 6, 8, 10) and with_twin(()) == (15,) and with_twin((15,)) == (15,) and with_twin((12, 6)) == (15, 12, 6), "the twin's ceiling first, once")
    check(not same_cycles({"cycles_raw": [cc_("a", "b", 0.0)]}, {"cycles_raw": [cc_("a", "b", 1e-9)]}) and same_cycles({"cycles_raw": [cc_("a", "b", 0.0)]}, {"cycles_raw": [cc_("a", "b", 0.5e-9)]}), "a profit differing by exactly 1e-9 is a different cycle")
    check(twin_lines([]) == ["CEILING-15 TWINS: none run yet"], twin_lines([]))
    tl = twin_lines([{"sym": "S", "era": "early", "name": "p15_a", "parent": "f_a", "same": True, "n": 5, "n_parent": 5}, {"sym": "S", "era": "mid", "name": "p15_b", "parent": "f_b", "same": False, "n": 7, "n_parent": 6}])
    check(tl == ["CEILING-15 TWINS: 1 of 2 identical to their f_ parents cycle for cycle (open time, close time, profit)", "  differs: S mid p15_b (7 cycles against the parent's 6)"], tl)
    check(len(twin_lines([{"sym": "S", "era": "e", "name": "p15_%d" % i, "parent": "f", "same": False, "n": 1, "n_parent": 2} for i in range(9)])) == 6, "at most five differing twins are listed")
    # the table: ceiling 6 split by the mult_start repair
    UM = [dict(unit(6, 4, 2, 2, 1), ms_repaired=True), dict(unit(6, 3, 3, 1, 0), ms_repaired=False), unit(8, 1, 1, 0, 0)]
    tm = table(UM, (6, 8, TWIN))
    check(any(x.startswith("  6 rep |     1 |     4 /     2  2.00 |     2 /     1  2.00 |") for x in tm) and any(x.startswith("  6 neu |     1 |     3 /     3  1.00 |     1 /     0  inf |") for x in tm)
          and any(x.startswith("      6 |     2 |") for x in tm) and not any(x.startswith("     15 |") for x in tm) and not any(" 8 rep" in x or " 8 neu" in x for x in tm), tm)
    check(not any(" rep |" in x or " neu |" in x for x in table(U, (6, 8, 10, 12))), "no split without a repaired unit")
    # divergence_check: the parent's cycles that opened before its first basket reaching the ceiling must reappear identically
    dv = lambda o, c, p, lv, d=1: {"direction": d, "open_time": o, "close_time": c, "profit": p, "levels": lv}                    # noqa: E731
    dparent = {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 2), dv("2010-01-05", "2010-01-06", 2.0, 3, -1), dv("2010-02-01", "2010-02-09", 3.0, 6), dv("2010-03-01", "2010-03-02", 4.0, 2), dv("", "x", 1.0, 9)]}
    dlow_ok = {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 2), dv("2010-01-05", "2010-01-06", 2.0, 3, -1), dv("2010-02-01", "2010-02-03", 9.0, 6)]}
    check(divergence_check(dlow_ok, dparent, 6) == (2, 2, "2010-02-01") and divergence_check(dlow_ok, dparent, 7) == (4, 2, None), (divergence_check(dlow_ok, dparent, 6), divergence_check(dlow_ok, dparent, 7)))    # at 7 nothing reaches: all 4 dated cycles count, 2 reappear
    dlow_bad = {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.5, 2), dv("2010-01-05", "2010-01-07", 2.0, 3, -1)]}
    check(divergence_check(dlow_bad, dparent, 6) == (2, 0, "2010-02-01"), divergence_check(dlow_bad, dparent, 6))                  # a different profit, a different close time, a missing twin: none identical
    check(divergence_check({"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0 + 1e-8, 2)]}, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 2)]}, 6)[1] == 0
          and divergence_check({"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0 + 1e-12, 2)]}, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 2)]}, 6)[1] == 1, "profits within 1e-9 are the same")
    dnone = {"cycles_raw": [dict(dv("2010-01-01", "2010-01-02", 0.0, 2), profit=None)]}
    check(divergence_check(dnone, dnone, 6) == (1, 1, None) and divergence_check({"cycles_raw": [dv("2010-01-01", "2010-01-02", 1e-9, 2)]}, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 0.0, 2)]}, 6)[1] == 0
          and divergence_check({"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.5e-9, 2)]}, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 0.0, 2)]}, 6)[1] == 0, "missing profits are 0; a profit differing by 1e-9 or more is a different cycle")
    check(divergence_check({"cycles_raw": []}, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 6)]}, 6) == (0, 0, "2010-01-01") and divergence_check({"cycles_raw": []}, {"cycles_raw": []}, 6) == (0, 0, None), "the first basket already reaches the ceiling")
    cdoc2, good2 = {"ceiling_of": {"p06_x": 6}, "patch": {"p06_x": p6}}, {"config_patch": dict(p6), "cycles_raw": []}
    sdv = smoke("EURCAD", "early", "p06_x", base, cdoc2, dict(good2, cycles_raw=dlow_ok["cycles_raw"]), dparent)
    check(len(sdv) == 6 and sdv[5].startswith("HIT ") and "2 of 2 parent cycles that opened before the first parent basket reaching 6 knees (2010-02-01) reappear" in sdv[5], sdv[5])
    sdb = smoke("EURCAD", "early", "p06_x", base, cdoc2, dict(good2, cycles_raw=dlow_bad["cycles_raw"]), dparent)
    check(sdb[5].startswith("MISS") and "0 of 2 parent cycles" in sdb[5], sdb[5])
    sd0 = smoke("EURCAD", "early", "p06_x", base, cdoc2, good2, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 6)]})
    check(sd0[5].startswith("HIT ") and "0 of 0 parent cycles" in sd0[5] and "(nothing to compare: the first basket already reaches the ceiling)" in sd0[5], sd0[5])
    check("(never)" in smoke("EURCAD", "early", "p06_x", base, cdoc2, good2, {"cycles_raw": [dv("2010-01-01", "2010-01-02", 1.0, 2)]})[5] and "(never)" not in sdv[5], "a parent that never reaches the ceiling says so")
    # the mechanism table: matched baskets (times in days since 0, epoch = seconds)
    mcy = lambda d, day, life: {"direction": d, "open_time": str(day * 86400.0), "lifetime_hours": life * 24.0}                      # noqa: E731
    mdb = {"cycles_raw": [mcy(1, 10, 400), mcy(1, 50, 20), mcy(-1, 90, 500), mcy(1, 200, 365), mcy(1, 300, 10), mcy(1, 600, 800)]}
    mdl = {"cycles_raw": [mcy(1, 10.5, 500), mcy(1, 50, 900), mcy(-1, 90, 500), mcy(1, 400, 365), mcy(1, 200, 300), mcy(1, 300, 400), mcy(1, 600, 600)]}
    mm = match_longs(mdl, mdb, float)
    check(mm == {"same": 3, "same_longer": 1, "same_equal": 1, "same_shorter": 1, "new_short": 2, "new_none": 1, "lost": 1, "new_short_base_lives": [20.0, 10.0], "new_short_low_lives": [900.0, 400.0]}, mm)
    e1 = match_longs({"cycles_raw": [mcy(1, 1, 400)]}, {"cycles_raw": [mcy(1, 0, 400)]}, float)
    e2 = match_longs({"cycles_raw": [{"direction": 1, "open_time": "86401", "lifetime_hours": 400 * 24.0}]}, {"cycles_raw": [mcy(1, 0, 400)]}, float)
    check(e1["same"] == 1 and e1["lost"] == 0 and e2["same"] == 0 and e2["new_none"] == 1 and e2["lost"] == 1, (e1, e2))                    # exactly 24 h apart is the same entry, a second more is not
    nr = match_longs({"cycles_raw": [mcy(1, 100.15, 500)]}, {"cycles_raw": [mcy(1, 100.0, 400), mcy(1, 100.2, 10)]}, float)
    check(nr["new_short"] == 1 and nr["same"] == 0 and nr["lost"] == 0 and nr["new_short_base_lives"] == [10.0], nr)                      # the nearest base basket (0.05 d away) decides, not the first in the window; the long base basket 0.15 d away still has a long counterpart, so it is not lost
    eq = match_longs({"cycles_raw": [mcy(1, 100.0, 500)]}, {"cycles_raw": [mcy(1, 99.5, 400), mcy(1, 100.5, 10)]}, float)
    check(eq["same"] == 1 and eq["new_short"] == 0, eq)                                                                                       # two base baskets at the same distance: the earlier one is taken
    b365 = match_longs({"cycles_raw": [mcy(1, 0, 400)]}, {"cycles_raw": [mcy(1, 0, 365)]}, float)
    check(b365["same"] == 1 and b365["same_longer"] == 1 and b365["new_short"] == 0, b365)                                                   # a base basket of exactly the age is long
    el12 = episode_lines([bu(12, {(2018, 1): 4}, {(2018, 1): 2})])
    check(el12[11] == "  ceilings 12       year-long ratio 2.00 [2.00, 2.00] over 1 blocks; low above / equal / below the base in 1 / 0 / 0 blocks" and el12[9].startswith("  ceilings 10       year-long ratio nan"), el12[9:12])
    dm = match_longs({"cycles_raw": [mcy(-1, 0, 500)]}, {"cycles_raw": [mcy(1, 0, 500)]}, float)
    check(dm["new_none"] == 1 and dm["lost"] == 1 and dm["same"] == 0, dm)                                                                  # the other side is no twin
    lv = [match_longs({"cycles_raw": [mcy(1, 0, lo)]}, {"cycles_raw": [mcy(1, 0, 400)]}, float) for lo in (401.0, 401.5, 398.5, 399.0)]
    check([(m["same_equal"], m["same_longer"], m["same_shorter"]) for m in lv] == [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0)], lv)       # within a day of the base's life is equal
    check(match_longs({"cycles_raw": [mcy(1, 0, 364.9), {"direction": 1, "lifetime_hours": 99999.0}]}, {"cycles_raw": []}, float) == {"same": 0, "same_longer": 0, "same_equal": 0, "same_shorter": 0, "new_short": 0, "new_none": 0, "lost": 0,
          "new_short_base_lives": [], "new_short_low_lives": []}, "short and undated baskets are left out")
    mu = [dict(bu(6, {}, {}), match={"same": 2, "same_longer": 1, "same_equal": 1, "same_shorter": 0, "new_short": 2, "new_none": 1, "lost": 3, "new_short_base_lives": [10.0, 30.0], "new_short_low_lives": [900.0, 1000.0]}),
          dict(bu(8, {}, {}), match={"same": 1, "same_longer": 0, "same_equal": 0, "same_shorter": 1, "new_short": 1, "new_none": 0, "lost": 0, "new_short_base_lives": [20.0], "new_short_low_lives": [800.0]}), bu(6, {}, {})]
    ml = mechanism_lines(mu)
    check(len(ml) == 2 and ml[1] == "  ceilings 6+8   7 year-long baskets: 3 the same hang as the base (1 longer / 1 equal / 1 shorter), 3 NEW hangs (entries the base closed in under a year; base life median 20 d, lowered life median 900 d), 1 without a base basket; 3 of the base's year-long baskets have no year-long counterpart"
          and ml[0].startswith("MECHANISM (every year-long basket"), ml)                                                                         # the unit without a match is skipped; no line for ceilings 10+12
    check(len(mechanism_lines([])) == 1 and len(mechanism_lines([bu(10, {}, {})])) == 1, "no matched units, no group line")
    wu = [dict(unit(6, 4, 2, 2, 1), sym="A", era="mid"), dict(unit(8, 3, 3, 1, 0), sym="A", era="mid"), dict(unit(6, 1, 1, 0, 0), sym="B", era="early"), dict(unit(10, 9, 9, 9, 9), sym="B", era="early")]
    wl = window_lines(wu)
    check(wl[0] == "BY PAIR AND WINDOW (ceilings 6+8; lowered / base): year-long | two-year" and len(wl) == 3 and wl[1].startswith("  A       mid   |    7 / 5") and wl[2].startswith("  B       early |    1 / 1"), wl)
    # compare() on a temporary pool: a p document and its f_ parent
    import gzip
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cd = {"chosen": ["champion", "p15_aaaaaaaa", "p06_aaaaaaaa", "p06_bbbbbbbb", "p15_cccccccc", "p06_cccccccc", "p15_eeeeeeee", "p06_dddddddd"],
              "ceiling_of": {"p15_aaaaaaaa": 15, "p06_aaaaaaaa": 6, "p06_bbbbbbbb": 6, "p15_cccccccc": 15, "p06_cccccccc": 6, "p15_eeeeeeee": 15, "p06_dddddddd": 6},
              "parent_of": {"p15_aaaaaaaa": "f_aaaaaaaa", "p06_aaaaaaaa": "f_aaaaaaaa", "p06_bbbbbbbb": "f_bbbbbbbb", "p15_cccccccc": "f_cccccccc", "p06_cccccccc": "f_cccccccc", "p15_eeeeeeee": "f_eeeeeeee", "p06_dddddddd": "f_dddddddd"},
              "ms_repaired_of": {"p06_aaaaaaaa": True}}
        os.makedirs(os.path.join(td, "store"))
        with io.open(ceilp_file("SYM", os.path.join(td, "store")), "w", encoding="utf-8") as f:
            json.dump(cd, f)

        def cyc(life_days, levels, o="2010-06-01T00:00:00"):
            return {"direction": 1, "open_time": o, "lifetime_hours": life_days * 24.0, "closed": True, "levels": levels, "profit": 1.0}

        def put(name, cycles, patch, secs=10.0, stop=False):
            with gzip.open(os.path.join(td, "SYM_%s_2010-05-20_2014-12-01.json.gz" % name), "wt", encoding="utf-8") as f:
                json.dump({"cycles_raw": cycles, "config_patch": patch, "seconds": secs, "stop_out": {"outcome": {"stopped_out": stop}}}, f)
        put("p06_aaaaaaaa", [cyc(400, 6), cyc(800, 6), cyc(10, 2)], {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6})
        put("f_aaaaaaaa", [cyc(400, 12), cyc(10, 2)], {"max_open_orders_base_buy": 12, "max_open_orders_base_sell": 12})
        put("p15_aaaaaaaa", [cyc(400, 12), cyc(10, 2)], {"max_open_orders_base_buy": 12, "max_open_orders_base_sell": 12})                 # the twin of aaaaaaaa: identical to its parent                  # the parent's own ceiling is 12, not the baseline's 15
        put("p06_bbbbbbbb", [cyc(5, 3)], {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6})            # the parent f_bbbbbbbb is missing
        put("p06_cccccccc", [cyc(5, None), cyc(365, None), cyc(730, None)], {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6}, secs=None)   # a basket with no levels, a run with no seconds
        put("f_cccccccc", [cyc(5, 2), cyc(365, 2), cyc(730, 2)], {})
        put("p15_cccccccc", [cyc(5, 2), cyc(5, 2), cyc(365, 2), cyc(730, 2)], {})                                          # the twin of cccccccc has one more cycle: NOT identical to its parent
        put("p15_eeeeeeee", [cyc(5, 2)], {})                                                                            # a twin whose f_ parent is missing: no record, no crash
        put("p06_dddddddd", [], {"max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6}, stop=True)                        # no baskets at all
        put("f_dddddddd", [], {})
        base_of = lambda sym: {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 10, "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 20,        # noqa: E731
                               "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.5}
        stub = lambda d, e: {"income": float(len(d["cycles_raw"])), "floor": 100.0 + len(d["cycles_raw"]), "yearly": 0.0, "trades": len(d["cycles_raw"])}            # noqa: E731
        un, ms, tw = compare(["SYM"], (6,), eras=("early",), pool=td, base_of=base_of, store=os.path.join(td, "store"), log=None, metric=stub)
        check(len(un) == 3 and ms == [("SYM", "early", "p06_bbbbbbbb", "f_bbbbbbbb")], (len(un), ms))
        check([(t["name"], t["parent"], t["same"], t["n"], t["n_parent"]) for t in tw] == [("p15_aaaaaaaa", "f_aaaaaaaa", True, 2, 2), ("p15_cccccccc", "f_cccccccc", False, 4, 3)], tw)      # twins are listed, not units
        check([u["basis"] for u in un] == ["twin", "twin", "parent"] and [u["ms_repaired"] for u in un] == [True, False, False], [(u["basis"], u["ms_repaired"]) for u in un])           # aaaa and cccc have a twin, dddd falls back to its parent
        u0 = un[0]
        check(u0["name"] == "p06_aaaaaaaa" and u0["parent"] == "f_aaaaaaaa" and u0["ceiling"] == 6 and u0["levels"] == 6 and u0["low"]["n365"] == 2 and u0["low"]["n730"] == 1 and u0["par"]["n365"] == 1 and u0["par"]["n730"] == 0
              and u0["low"]["at_ceiling"] == 2 and u0["par"]["at_ceiling"] == 1 and u0["seconds"] == 10.0, u0)                                                          # the parent's ceiling is read from its own config_patch: 12 knees, the 400-day basket ends at 12
        check(9.0 < u0["side_years"] <= 2 * 1656 / 365.0 + 1e-9 and u0["mtime"] > 0, u0["side_years"])                                                                       # two sides of the 1656-day window in side-years (the tape of this toy document ends a day or two early)
        check(u0["blk365"] == ({(2010, 1): 2}, {(2010, 1): 1}) and u0["blk730"] == ({(2010, 1): 1}, {}), (u0["blk365"], u0["blk730"]))                         # the open half-year of the long baskets, low document first
        u2, u3 = un[1], un[2]
        check(u2["low"]["n365"] == 2 and u2["low"]["n730"] == 1 and u2["blk365"] == ({(2010, 1): 2}, {(2010, 1): 2}) and u2["blk730"] == ({(2010, 1): 1}, {(2010, 1): 1}), (u2["low"], u2["blk365"], u2["blk730"]))     # lives of exactly 365 and 730 days count
        check(u0["m_low"] == {"income": 3.0, "floor": 103.0, "yearly": 0.0, "trades": 3} and u0["m_par"]["floor"] == 102.0 and abs(floor_ratio(u0) - 103.0 / 102.0) < 1e-12, (u0["m_low"], u0["m_par"]))      # the lowered document over its TWIN (2 cycles), not over the f_ parent
        check([u["stop_low"] for u in un] == [False, False, True] and [u["stop_par"] for u in un] == [False, False, False] and u3["m_par"]["floor"] == 100.0, [(u["stop_low"], u["stop_par"]) for u in un])           # the stop-out flag of each document
        check(u2["name"] == "p06_cccccccc" and u2["levels"] == 0 and u2["seconds"] == 0.0 and u3["name"] == "p06_dddddddd" and u3["levels"] == 0 and u3["low"]["n365"] == 0 and u3["par"]["max_knees"] == 0, (u2, u3))
    # the floor ratio, its table and items (7) and (8) of predict_1015a
    def fu(ceil, lf, bf, li=10.0, bi=5.0, sl=False, sb=False, ly=0.5, by=0.5, lt=10, bt=10):
        u = unit(ceil, 1, 1, 0, 0)
        u["m_low"], u["m_par"], u["stop_low"], u["stop_par"] = {"income": li, "floor": lf, "yearly": ly, "trades": lt}, {"income": bi, "floor": bf, "yearly": by, "trades": bt}, sl, sb
        return u
    check(floor_ratio({}) is None and floor_ratio({"m_low": {"floor": 5.0}, "m_par": {"floor": 0.0}}) is None and floor_ratio({"m_low": {"floor": 5.0}, "m_par": {"floor": -3.0}}) is None
          and floor_ratio({"m_low": None, "m_par": {"floor": 4.0}}) is None and floor_ratio({"m_low": {"floor": 2.0}, "m_par": {"floor": 4.0}}) == 0.5, "floor ratio: missing, zero and negative bases are None")
    fx = [fu(6, 20.0, 40.0), fu(6, 80.0, 40.0), fu(8, 40.0, 40.0), fu(10, 10.0, 40.0, li=1.0, bi=11.0), fu(12, 30.0, 40.0), fu(12, 5.0, 0.0)]
    fl = floor_lines(fx)
    check(fl[0].startswith("FLOOR AND MONEY") and len(fl) == 8 and fl[1].startswith("      6 |     2 |  x1.25 |   1 /   0 /   1 |           10 |  0 /  0") and fl[2].startswith("      8 |     1 |  x1.00 |   0 /   1 /   0 |            5 |  0 /  0"), fl)     # ceiling 6: ratios 0.5 and 2.0, median 1.25, income change 5 + 5
    check(fl[3].startswith("     10 |     1 |  x0.25 |   1 /   0 /   0 |          -10 |") and fl[4].startswith("     12 |     2 |  x0.75 |   1 /   0 /   0 |           10 |") and fl[5].startswith("    6+8 |     3 |  x1.00 |   1 /   1 /   1 |           15 |")
          and fl[6].startswith("  10+12 |     3 |  x0.50 |   2 /   0 /   0 |            0 |") and fl[7].startswith("    all |     6 |  x0.75 |   3 /   1 /   1 |           15 |"), fl[3:])             # the ceiling-12 unit with a zero base floor counts in the units and the income, not in the ratio
    check(fl[0].endswith("| stop-outs lowered / base | yearly ratio won / lost / tied | median trades x") and fl[1].endswith("|  0 /  0 |   0 /   0 /   2 | x1.00"), (fl[0][-120:], fl[1]))              # default yearly 0.5 against 0.5: tied; trades 10 against 10
    gy = floor_lines([fu(6, 20.0, 40.0, ly=0.9, by=0.5, lt=30, bt=10), fu(6, 20.0, 40.0, ly=0.2, by=0.5, lt=20, bt=10), fu(6, 20.0, 40.0, ly=0.5, by=0.5, lt=20, bt=10), fu(6, 20.0, 40.0, ly=0.5 + 1e-10, by=0.5, lt=5, bt=0)])
    check(gy[1].endswith("|   1 /   1 /   2 | x2.00"), gy[1])                                       # won 0.9 > 0.5, lost 0.2 < 0.5, tied exactly and by 1e-10; trades 3.0 / 2.0 / 2.0, the base with 0 trades is left out: median 2.0 (the mean would be 2.33, the inverse ratios' median 0.5)
    nm = floor_lines([unit(6, 1, 1, 0, 0)])
    check(nm[1].endswith("|   0 /   0 /   0 | -") and yearly_cmp({}) is None and yearly_cmp({"m_low": {"yearly": None}, "m_par": {"yearly": 0.1}}) is None and yearly_cmp({"m_low": {"yearly": 0.3}, "m_par": {"yearly": 0.1}}) == 1
          and yearly_cmp({"m_low": {"yearly": 0.1}, "m_par": {"yearly": 0.3}}) == -1 and yearly_cmp({"m_low": {"yearly": 0.0}, "m_par": {"yearly": 0.0}}) == 0, nm[1])                        # a unit without money counts nowhere
    yb = [(0.51, 0.5), (0.52, 0.5), (0.48, 0.5), (0.4, 0.5), (0.004, 0.0), (0.006, 0.0), (-0.006, 0.0), (0.0, 0.004), (1.0, 1.019), (1.0, 1.021), (1.0, 1.0201)]
    check([yearly_cmp({"m_low": {"yearly": a}, "m_par": {"yearly": b}}) for a, b in yb] == [0, 1, -1, -1, 0, 1, -1, 0, 0, -1, 0], "the project's band: 2% of the larger ratio, at least 0.005")
    check(all(yearly_cmp({"m_low": {"yearly": a}, "m_par": {"yearly": b}}) == -yearly_cmp({"m_low": {"yearly": b}, "m_par": {"yearly": a}}) for a, b in yb), "mirror: the band is symmetric")
    check(floor_lines([]) == [fl[0]], "no units: the header only")
    fe = floor_lines([fu(6, 40.0 * (1 - 1e-12), 40.0), fu(6, 40.0 * (1 + 1e-12), 40.0)])
    check(fe[1].startswith("      6 |     2 |  x1.00 |   0 /   2 /   0 |"), fe)                                                  # a float-noise difference of 1e-12 is the same floor, not lower or higher
    s7 = score([fu(6, 20.0, 40.0), fu(8, 30.0, 40.0), fu(10, 80.0, 40.0)], [], (6, 8, 10))
    check(s7[6].startswith("HIT  (7)") and "over 3 of 3 units: x0.75 (hit: under x1.00); ceilings 6 and 8 alone x0.62 over 2 units" in s7[6], s7[6])
    check(score([fu(6, 40.0, 40.0)], [], (6,))[6].startswith("MISS (7)") and score([fu(6, 41.0, 40.0)], [], (6,))[6].startswith("MISS (7)") and score([fu(6, 39.0, 40.0)], [], (6,))[6].startswith("HIT  (7)"), "median exactly 1.0 is not under 1.0")
    check(score([unit(6, 1, 1, 0, 0)], [], (6,))[6].startswith("MISS (7)") and "x nan" not in score([unit(6, 1, 1, 0, 0)], [], (6,))[6] and "over 0 of 1 units: xnan" in score([unit(6, 1, 1, 0, 0)], [], (6,))[6], score([unit(6, 1, 1, 0, 0)], [], (6,))[6])   # units without money: nan, never a hit
    check(s7[7] == "HIT  (8) stop-outs: 0 of 3 lowered documents and 0 of the bases stopped out (hit: none)", s7[7])
    check(score([fu(6, 20.0, 40.0, sl=True)], [], (6,))[7].startswith("MISS (8)") and "1 of 1 lowered" in score([fu(6, 20.0, 40.0, sl=True)], [], (6,))[7]
          and score([fu(6, 20.0, 40.0, sb=True)], [], (6,))[7].startswith("MISS (8)") and "0 of 1 lowered documents and 1 of the bases" in score([fu(6, 20.0, 40.0, sb=True)], [], (6,))[7], "a stop-out of either document is a miss")
    check(score([], [], ())[7].startswith("HIT  (8)") and score([], [], ())[6].startswith("MISS (7)"), "nothing paired: no stop-out, no floor")
    # status: counts the candidates (the champion is not one) and the documents done per window
    with tempfile.TemporaryDirectory() as td2:
        with io.open(ceilp_file("SYM", td2), "w", encoding="utf-8") as f:
            json.dump({"chosen": ["champion", "p06_a", "p06_b"], "ceilings": [6]}, f)
        msgs = []
        got = status("SYM", log=msgs.append, store=td2, run_path=lambda sym, e, nm: __file__ if (e == "early" and nm == "p06_a") else os.path.join(td2, "nothing"))
        check(got == {"early": 1, "mid": 0} and msgs == ["[T-594] SYM: 2 paired candidates (ceilings [6]), documents done: early 1, mid 0"], (got, msgs))
    # the judged mini-run: five lines, each HIT or MISS with the number
    cy = lambda levels, profit, days: {"levels": levels, "profit": profit, "lifetime_hours": days * 24.0}                       # noqa: E731
    cdoc = {"ceiling_of": {"p06_x": 6}, "patch": {"p06_x": p6}}
    par_doc = {"cycles_raw": [cy(15, 2.0, 10)]}
    good = {"config_patch": dict(p6), "cycles_raw": [cy(6, 1.0, 400), cy(3, 1.0, 5)]}
    sm = smoke("EURCAD", "early", "p06_x", base, cdoc, good, par_doc)
    check(len(sm) == 6 and all(x.startswith("HIT ") for x in sm), sm)
    check("(%d fields; differing: none)" % len(p6) in sm[0] and "both ceilings are 6/6 (drawn 6)" in sm[1] and "validates (no problems)" in sm[2] and "largest levels is 6, at most ceiling + 1 = 7" in sm[3]
          and "2 cycles against the parent's 1 (year-long 1 against 0)" in sm[4], sm)
    cp_short = {k: v for k, v in p6.items() if k != "grid_step_base_pips_buy"}
    s1 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, config_patch=cp_short), par_doc)
    check(s1[0].startswith("MISS") and "'grid_step_base_pips_buy': (None, 23)" in s1[0] and s1[1].startswith("HIT "), s1[0])
    s2 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, config_patch=dict(p6, max_open_orders_base_sell=8)), par_doc)
    check(s2[1].startswith("MISS") and "6/8 (drawn 6)" in s2[1] and s2[0].startswith("MISS"), s2[:2])
    s3 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, config_patch=dict(p6, mult_start_base_buy=9)), par_doc)
    check(s3[2].startswith("MISS") and s3[0].startswith("HIT "), s3[:3])                                                                 # an extra invalid field is not a missing drawn field, but the config does not validate
    check(smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(8, 1.0, 400)]), par_doc)[3].startswith("MISS") and smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(7, 1.0, 400)]), par_doc)[3].startswith("HIT "), "levels: ceiling + 1 is allowed")
    s5 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(6, 2.0, 10)]), par_doc)
    check(s5[4].startswith("MISS") and "IDENTICAL profits" in s5[4] and "1 cycles against the parent's 1" in s5[4], s5[4])
    check(smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(6, 2.0 + 1e-12, 10)]), par_doc)[4].startswith("MISS") and smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(6, 2.0 + 1e-8, 10)]), par_doc)[4].startswith("HIT "),
          "profits within 1e-9 are the same")
    s6 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[]), {"cycles_raw": []})
    check(s6[3].startswith("HIT ") and "levels is 0" in s6[3] and s6[4].startswith("MISS") and "0 cycles against the parent's 0" in s6[4], s6)
    nl_cy = {"levels": None, "profit": None, "lifetime_hours": 24.0}
    s8 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[dict(nl_cy)]), {"cycles_raw": [dict(nl_cy)]})
    check(s8[3].startswith("HIT ") and "levels is 0" in s8[3] and s8[4].startswith("MISS") and "IDENTICAL" in s8[4], s8)                      # missing levels and profits are 0: two such documents are the same
    check(smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(6, 1e-9, 10)]), {"cycles_raw": [cy(6, 0.0, 10)]})[4].startswith("HIT ")
          and smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(6, 1.5e-9, 10)]), {"cycles_raw": [cy(6, 0.0, 10)]})[4].startswith("HIT "), "a profit differing by 1e-9 or more is a different cycle")
    s7 = smoke("EURCAD", "early", "p06_x", base, cdoc, dict(good, cycles_raw=[cy(6, 1.0, 400), cy(6, 1.0, 364.9)]), {"cycles_raw": [cy(15, 2.0, 365), cy(15, 3.0, 800)]})
    check("(year-long 1 against 2)" in s7[4], s7[4])                                                                                      # 400 d counts, 364.9 d does not; the parent's 365 and 800 count
    # install: the source is known to the tournament, its candidate file and worker are routed, the pool is untouched, a second call wraps nothing again
    import t509_rank_transfer as T
    saved = (T.SOURCES, T.cand_path, T.child_argv)
    try:
        before_cand, before_child = T.cand_path("EURCAD", "pool"), T.child_argv("EURCAD", "early", "f_x", "pool")
        install()
        check(os.path.basename(T.cache_path("EURCAD", SOURCE)) == "metrics_ceilp_EURCAD.json" and os.path.basename(T.cache_path("EURCAD", "pool")) == "metrics_EURCAD.json"
              and os.path.basename(T.cache_path("EURCAD", "fresh")) == "metrics_fresh_EURCAD.json", "a report of the paired source cannot write into the pool's metric cache (reader R6-E8)")
        wrapped = (T.cand_path, T.child_argv)
        check(SOURCE in T.SOURCES and T.cand_path("EURCAD", SOURCE) == ceilp_file("EURCAD") and T.cand_path("EURCAD", "pool") == before_cand, "cand_path routed")
        check(T.child_argv("EURCAD", "early", "p06_x", SOURCE) == [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", "EURCAD", "early", "p06_x"] and T.child_argv("EURCAD", "early", "f_x", "pool") == before_child, "child_argv routed")
        install()
        check((T.cand_path, T.child_argv) == wrapped and T.SOURCES.count(SOURCE) == 1, "a second install wraps nothing again")
    finally:
        T.SOURCES, T.cand_path, T.child_argv = saved
    # the parser
    hd = header(now="2026-10-14 00:00")
    check(hd[0] == "T-594: THE PAIRED CEILING COMPARISON (scripts/t594_ceiling_paired.py --score, 2026-10-14 00:00)" and hd[1].startswith("ПРОИСХОЖДЕНИЕ:") and "окно 2010-05-20..2022-05-01" in hd[1], hd)
    h2 = header(now="2026-10-15 00:00", legs="GBPCAD, GBPNZD")
    check("на пару (GBPCAD, GBPNZD) при потолках" in h2[1] and "EURCAD" not in h2[1] and "на пару (EURCAD, USDJPY) при потолках" in hd[1], h2[1][:160])                  # the stamp names the pairs of the report; the default is unchanged
    check(build_parser().parse_args(["--score"]).pool is None and build_parser().parse_args(["--score", "--pool", "x"]).pool == "x", "the --pool option")
    pa = build_parser().parse_args(["--score", "--legs", "EURCAD"])
    check(build_parser().parse_args([]).workers == 2 and build_parser().parse_args([]).eras == "early,mid", "parser defaults")
    check(pa.score and pa.legs == "EURCAD" and build_parser().parse_args([]).n == N and build_parser().parse_args(["--one", "A", "early", "p06_x"]).one == ["A", "early", "p06_x"], "parser")
    print("t594_ceiling_paired self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.candidates:
        candidates(a.candidates.upper(), tuple(int(x) for x in a.ceilings.split(",") if x), a.n)
        return 0
    if a.status:
        install()
        status(a.status.upper())
        return 0
    if a.smoke:
        import gzip
        import t594_geometry_hangs as G
        sym, era, name = a.smoke[0].upper(), a.smoke[1], a.smoke[2]
        with io.open(ceilp_file(sym), encoding="utf-8") as f:
            c = json.load(f)
        win = ERA_WINDOW[era]
        pool = G.POOL
        with gzip.open(os.path.join(pool, "%s_%s_%s.json.gz" % (sym, name, win)), "rt", encoding="utf-8") as f:
            dp = json.load(f)
        with gzip.open(os.path.join(pool, "%s_%s_%s.json.gz" % (sym, c["parent_of"][name], win)), "rt", encoding="utf-8") as f:
            df = json.load(f)
        lines = smoke(sym, era, name, real_base(sym)[0], c, dp, df)
        print("\n".join(lines))
        return 1 if any(x.startswith("MISS") for x in lines) else 0
    if a.score:
        try:
            import psutil
            psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)
        except Exception:
            pass
        units, missing, twins = compare([x.upper() for x in a.legs.split(",") if x], tuple(int(x) for x in a.ceilings.split(",") if x), pool=a.pool)
        if a.pool:
            print("POOL: " + a.pool + " (documents read from this directory, not from the adaptive pool)")
        print("\n".join(header(legs=", ".join(x.upper() for x in a.legs.split(",") if x))))
        print("BASIS: %d units against ceiling-15 twins (today's core), %d against the f_ parents of the pool" % (sum(1 for u in units if u["basis"] == "twin"), sum(1 for u in units if u["basis"] == "parent")))
        print("\n".join(twin_lines(twins)))
        print("\n".join(table(units, tuple(int(x) for x in a.ceilings.split(",") if x))))
        print("\n".join(floor_lines(units)))
        print("\n".join(episode_lines(units)))
        print("\n".join(mechanism_lines(units)))
        print("\n".join(window_lines(units)))
        print("\n".join(score(units, missing, tuple(int(x) for x in a.ceilings.split(",") if x))))
        return 0
    if a.one or a.run:
        install()
        import t509_rank_transfer as T
        if a.one:
            sym, era, name = a.one
            T.run_one(sym.upper(), era, name, source=SOURCE)
            return 0
        return T.run_pair(a.run.upper(), [e for e in a.eras.split(",") if e], a.workers, source=SOURCE)
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
