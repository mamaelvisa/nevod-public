"""T-594: HANGS BY GEOMETRY - which step, take and lot factor make baskets live long, and how deep the long ones are, read off the 2,136 run documents of RANDOM-GEOMETRY candidates.

The operator (12.10): hangs happen not only at the 15th knee; shallow small grids hung for years in his MT5 experiments, 'maybe it was the step or the take'. The champions' own histories hold no shallow
multi-month basket (scripts/t594_hang_census.py, table B), but they are ONE family of geometries. The documents of the rank-transfer tournament T-509 / T-528 (logs/t485_hist/pool: the pool candidates c_*
and the fresh random candidates f_* of every pair on the two Dukascopy history windows 2010-05-20..2014-12-01 and 2015-01-20..2022-05-01, from a clean account, ~5.5 million baskets) vary the geometry
widely: step 2-50 pips, take 5-40 pips, lot factor 1.0-2.5, ceiling 15 knees on both sides (coupled caps). Each basket is read with the config of its OWN side: the champion card's config with the
document's own `config_patch` laid over it (reader round 2: the patch inside the document is the truth, the logs/t509 files agree with it in all 11,890 side-fields compared).

For every basket: knees (the FINAL count of the cycle), life in days, closed or not (open = still open at the last tape hour), the days the tape let us watch it (open -> last tape hour) and the config of
its side. Two kinds of rate: per 100,000 baskets of the bin (a SHARE of the cycles) and per 100 SIDE-YEARS (an INCIDENCE: a far take makes each cycle longer, so a side makes fewer baskets a year and the
per-basket share exaggerates the geometry effect ~25 times, reader round 2). A side-year is one side of one document over the NOMINAL window (1656 / 2658 days); the tape runs ~19 days longer.
STEP and TAKE are the BASE values of the first knees: the config also carries progression tiers (grid_level_base + grid_add_pips_base, the second step tier, take_proffit_level1_base + corr), active on
96% / 64-71% of sides. The tables by the EFFECTIVE take and the LADDER WIDTH at the ceiling (tier formulas of scripts/t594_tiers.py) are printed when the formulas are given.
A candidate is a random geometry, not a deployable set: the point is the DEPENDENCE of the hang on the geometry, not the level of any rate. f_ = unselected uniform draws (the randomized design),
c_ = candidates of a campaign pool (selected by TPE and by the passport gate): the key table is repeated for each. k<CC>_ = the ceiling corpus (scripts/t594_ceiling_corpus.py: the same draw with both
ceilings lowered to 6, 8, 10 or 12): sections (1)-(6) read the pool's ceiling 15 only, section (7) tabulates every ceiling.
EFFECTIVE take and LADDER WIDTH (scripts/t594_tiers.py) are NOMINAL, at vol_ratio 1: the pool's runs are ADAPTIVE (every champion card has the ADX gate on) and the engine rescales the base step and take
every H1 bar by vol_ratio (0.5-3.0), the tier add-ons unscaled (policy.py:62-77): an estimate of the geometry traded, exact only in static mode (DEBT T-594).

    python -X utf8 scripts/t594_geometry_hangs.py --self-test
    python -X utf8 scripts/t594_geometry_hangs.py --report [--write]      # reads ~3.6 GB, about 10-15 minutes
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import io
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
POOL = os.path.join(ROOT, "logs", "t485_hist", "pool")
OUT = os.path.join(ROOT, "docs", "reports", "T594_geometry_hangs.txt")
FILE_RX = re.compile(r"^([A-Z]{6})_((?:[fc]|k\d\d)_[0-9a-f]{8})_(2010-05-20_2014-12-01|2015-01-20_2022-05-01)\.json\.gz$")
ERA_DAYS = {"2010": 1656, "2015": 2658}                 # the nominal windows 2010-05-20..2014-12-01 and 2015-01-20..2022-05-01, in days
LONG = 90
YEAR = 365
TWO_YEARS = 730
POOL_CEIL = 15                                          # the ceiling of every f_ / c_ document of the rank-transfer pool; the k<CC>_ documents of scripts/t594_ceiling_corpus.py carry 6, 8, 10 or 12
SHALLOW = 10
FEW = 6                                                 # 'a few knees' (the operator): <= 6
STEP_EDGES = (5, 10, 20, 35, 50)
TAKE_EDGES = (10, 20, 30, 40)
RATIO_EDGES = (0.25, 0.5, 1, 2, 4, 8, 16)
LOT_EDGES = (1.3, 1.7, 2.1, 2.5)
ETAKE_EDGES = (0, 10, 20, 30, 45)                       # pips; fixed from the range the reader quoted (-26..+68), before any table was read
WIDTH_EDGES = (400, 700, 1000, 1400, 2000)              # pips; the reader's median ladder width was 1072
KNEE_CLASSES = ("<=4", "5-8", "9-12", "13-14", "15", "16+")
# the row: (sym, source f/c, era 4-digit start year, side buy/sell, knees, life days, closed, step, take, ceiling, lot factor, watched days, effective take at the ceiling, ladder width at the ceiling)
SYM, SRC, ERA, SIDE, KNEES, LIFE, CLOSED, STEP, TAKE, CEIL, LOTF, WATCH, ETAKE, WIDTH = range(14)
# an EXPOSURE is a pseudo-row of the same layout (so one key function reads both): LIFE = the side-years of the side, CLOSED True, KNEES = the baskets of that side that lived >= LONG days,
# WATCH = those that lived >= YEAR days (the counts the Poisson model of section 9 needs, one side of one document per exposure; the two exposures of a document are consecutive)


def _days(s: str) -> float:
    """The day number (with the fraction of the day) of an ISO stamp 'YYYY-MM-DDTHH:MM:SS...'."""
    return dt.date.fromisoformat(s[:10]).toordinal() + (int(s[11:13]) * 3600 + int(s[14:16]) * 60 + int(s[17:19])) / 86400.0


def rows_of_doc(doc: dict, cfg: dict, sym: str, src: str, era: str, tier_fn=None) -> tuple:
    """(rows, exposures) of one run document: each basket with the step, take, ceiling and lot factor of its own side taken from `cfg`, the days the tape watched it (to the last tape hour: the largest
    open + life of the document) and, when `tier_fn(cfg, side) -> (effective take, ladder width)` is given, the tier-aware geometry of the side; two exposures (buy, sell) of ERA_DAYS days each."""
    cyc = doc["cycles_raw"]
    opens = [_days(c["open_time"]) if c.get("open_time") else None for c in cyc]
    ends = [o + (c.get("lifetime_hours") or 0) / 24.0 for o, c in zip(opens, cyc) if o is not None]
    tape_end = max(ends) if ends else 0.0
    tiers = {s: (tier_fn(cfg, s) if tier_fn else (None, None)) for s in ("buy", "sell")}
    rows = []
    n90, n365 = {"buy": 0, "sell": 0}, {"buy": 0, "sell": 0}
    for o, c in zip(opens, cyc):
        side = "buy" if c["direction"] == 1 else "sell"
        life = (c.get("lifetime_hours") or 0) / 24.0
        n90[side] += 1 if life >= LONG else 0
        n365[side] += 1 if life >= YEAR else 0
        rows.append((sym, src, era, side, int(c.get("levels") or 0), (c.get("lifetime_hours") or 0) / 24.0, bool(c.get("closed")), cfg.get("grid_step_base_pips_" + side),
                     cfg.get("take_proffit_base_pips_" + side), cfg.get("max_open_orders_base_" + side), cfg.get("multi_lots_factor_base_" + side),
                     (tape_end - o) if o is not None else 0.0, tiers[side][0], tiers[side][1]))
    years = ERA_DAYS[era] / 365.25
    expo = [(sym, src, era, s, n90[s], years, True, cfg.get("grid_step_base_pips_" + s), cfg.get("take_proffit_base_pips_" + s), cfg.get("max_open_orders_base_" + s),
             cfg.get("multi_lots_factor_base_" + s), float(n365[s]), tiers[s][0], tiers[s][1]) for s in ("buy", "sell")]
    return rows, expo


def bin_of(v, edges) -> str:
    """The bin label of a value: '<=e' for the first edge it does not exceed, '>last' above the last edge."""
    for e in edges:
        if v <= e:
            return "<=%g" % e
    return ">%g" % edges[-1]


def knee_class(n: int) -> str:
    return "<=4" if n <= 4 else "5-8" if n <= 8 else "9-12" if n <= 12 else "13-14" if n <= 14 else "15" if n == 15 else "16+"


def knee_table(rows: list, ages=(60, 90, 180, 365, 730)) -> list:
    """[(age, n long, {knee class: n}, never closed, {knee class: n})]: the long baskets by knees and the ones still open at the tape end."""
    out = []
    for a in ages:
        L = [r for r in rows if r[LIFE] >= a]
        out.append((a, len(L), dict(collections.Counter(knee_class(r[KNEES]) for r in L)), sum(1 for r in L if not r[CLOSED]),
                    dict(collections.Counter(knee_class(r[KNEES]) for r in L if not r[CLOSED]))))
    return out


def knee_groups(rows: list, age: float = LONG) -> list:
    """[(label, n >= age, n >= a year, longest life of them, still open at the tape end)] for the knee groups <=4, 5-6, 7-8, 9-10, 11-12, 13-14, 15, 16+ (the FINAL knee count)."""
    groups = (("<=4", 0, 4), ("5-6", 5, 6), ("7-8", 7, 8), ("9-10", 9, 10), ("11-12", 11, 12), ("13-14", 13, 14), ("15", 15, 15), ("16+", 16, 10 ** 6))
    out = []
    for lab, lo, hi in groups:
        L = [r for r in rows if lo <= r[KNEES] <= hi and r[LIFE] >= age]
        out.append((lab, len(L), sum(1 for r in L if r[LIFE] >= YEAR), max([r[LIFE] for r in L] or [0.0]), sum(1 for r in L if not r[CLOSED])))
    return out


def shallow_fate(rows: list, long_days: float = LONG, shallow: int = SHALLOW) -> dict:
    """The shallow (<= `shallow` knees) baskets of at least `long_days`: how many, how many closed, the longest, the count by knees."""
    L = [r for r in rows if r[LIFE] >= long_days and r[KNEES] <= shallow]
    return {"n": len(L), "closed": sum(1 for r in L if r[CLOSED]), "open": sum(1 for r in L if not r[CLOSED]), "longest": max([r[LIFE] for r in L] or [0.0]),
            "knees": dict(sorted(collections.Counter(r[KNEES] for r in L).items()))}


def shallow_follow(rows: list, age: float = LONG, follow: float = YEAR, shallow: int = SHALLOW) -> dict:
    """The FIXED FOLLOW-UP of the shallow (<= `shallow` knees) baskets alive at `age` days: only those the tape watched for `follow` further days (open -> tape end >= age + follow), and how many of them
    closed within `follow` days after the age. A basket met near the tape end is not counted: its open state says nothing yet."""
    alive = [r for r in rows if r[LIFE] >= age and r[KNEES] <= shallow]
    L = [r for r in alive if r[WATCH] >= age + follow]
    done = [r for r in L if r[CLOSED] and r[LIFE] <= age + follow]
    return {"alive": len(alive), "watched": len(L), "closed": len(done), "longest": max([r[LIFE] for r in L] or [0.0])}


def rate_table(rows: list, expo: list, key, edges: tuple, sel=None) -> list:
    """[(bin, baskets, side-years, long90, long365, shallow90, open90, shallow long)] COUNTS by the bin of key(row); the side-years come from the exposures of the same bin.
    `sel(row)` restricts rows and exposures alike (a source or an era)."""
    labels = [bin_of(e, edges) for e in list(edges) + [edges[-1] + 1e-9]]
    agg = collections.OrderedDict((b, [0, 0.0, 0, 0, 0, 0]) for b in labels)
    for r in rows:
        if sel and not sel(r):
            continue
        if key(r) is None:
            continue
        a = agg[bin_of(key(r), edges)]
        a[0] += 1
        if r[LIFE] >= LONG:
            a[2] += 1
            a[4] += 1 if r[KNEES] <= SHALLOW else 0
            a[5] += 1 if not r[CLOSED] else 0
        if r[LIFE] >= YEAR:
            a[3] += 1
    for e in expo:
        if sel and not sel(e):
            continue
        if key(e) is None:
            continue
        agg[bin_of(key(e), edges)][1] += e[LIFE]
    return [(b, a[0], a[1], a[2], a[3], a[4], a[5]) for b, a in agg.items() if a[0] or a[1]]


def per(count: float, base: float, scale: float) -> float:
    """count per `scale` units of base; nan when the base is empty."""
    return scale * count / base if base else float("nan")


def cross_table(rows: list, expo: list) -> dict:
    """{(take bin, step bin): (baskets, side-years, long90, shallow long)}."""
    agg = collections.defaultdict(lambda: [0, 0.0, 0, 0])
    for r in rows:
        a = agg[(bin_of(r[TAKE], TAKE_EDGES), bin_of(r[STEP], STEP_EDGES))]
        a[0] += 1
        if r[LIFE] >= LONG:
            a[2] += 1
            a[3] += 1 if r[KNEES] <= SHALLOW else 0
    for e in expo:
        agg[(bin_of(e[TAKE], TAKE_EDGES), bin_of(e[STEP], STEP_EDGES))][1] += e[LIFE]
    return {k: tuple(a) for k, a in agg.items()}


def ceiling_table(rows: list, expo: list) -> list:
    """[(ceiling, documents, baskets, side-years, long90, long365, long730, long365 at the ceiling, long365 three or more knees below it, longest life, open90)] COUNTS per ceiling value of the side's own
    config; documents = exposures / 2 (two sides each). 'At the ceiling' = final knees >= the ceiling."""
    out = []
    for c in sorted({r[CEIL] for r in rows if r[CEIL] is not None} | {e[CEIL] for e in expo if e[CEIL] is not None}):
        R = [r for r in rows if r[CEIL] == c]
        E = [e for e in expo if e[CEIL] == c]
        L90 = [r for r in R if r[LIFE] >= LONG]
        L365 = [r for r in R if r[LIFE] >= YEAR]
        out.append((c, len(E) // 2, len(R), sum(e[LIFE] for e in E), len(L90), len(L365), sum(1 for r in R if r[LIFE] >= TWO_YEARS), sum(1 for r in L365 if r[KNEES] >= c),
                    sum(1 for r in L365 if r[KNEES] <= c - 3), max([r[LIFE] for r in R] or [0.0]), sum(1 for r in L90 if not r[CLOSED])))
    return out


def poisson_fit(X, y, offset, clusters, iters: int = 80) -> tuple:
    """Poisson regression with a log link and an offset by iteratively reweighted least squares; returns (beta, se) with CLUSTER-ROBUST (sandwich, no small-sample correction) standard errors, the clusters being
    the documents. A ridge of 1e-9 keeps a dummy with no events from singularity."""
    X, y, off = np.asarray(X, dtype=float), np.asarray(y, dtype=float), np.asarray(offset, dtype=float)
    cl = np.asarray(clusters)
    p = X.shape[1]
    beta = np.linalg.lstsq(X, np.log(y + 0.5) - off, rcond=None)[0]
    for _ in range(iters):
        eta = X @ beta + off
        mu = np.exp(np.clip(eta, -30, 30))
        z = eta - off + (y - mu) / mu
        xw = X.T * mu
        new = np.linalg.solve(xw @ X + 1e-9 * np.eye(p), xw @ z)
        done = np.max(np.abs(new - beta)) < 1e-10
        beta = new
        if done:
            break
    mu = np.exp(np.clip(X @ beta + off, -30, 30))
    inv = np.linalg.inv((X.T * mu) @ X + 1e-9 * np.eye(p))
    score = X * (y - mu)[:, None]
    meat = np.zeros((p, p))
    for c in np.unique(cl):
        t = score[cl == c].sum(axis=0)
        meat += np.outer(t, t)
    return beta, np.sqrt(np.diag(inv @ meat @ inv))


def rate_ratios(expo: list, slot: int, with_width: bool = False) -> dict:
    """The rate ratios of one outcome (the counts in `slot` of the exposures: KNEES = baskets >= 90 d, WATCH = >= 365 d) per side-year: Poisson with the offset log(side-years), the covariates log2 step, log2 take,
    the lot factor, the era, the source (c_ against f_), [log2 of the ladder width] and a dummy for every pair x side but one. Returns {name: (rate ratio, low, high)} per doubling (step, take, width) or per
    +1 (lot factor), a 95% interval from the cluster-robust errors, plus 'n' (sides) and 'events'."""
    E = [e for e in expo if e[STEP] and e[TAKE] and e[LOTF] is not None and e[LIFE] > 0 and (not with_width or e[WIDTH])]
    if len(E) < 10:
        return {}
    pairs = sorted({(e[SYM], e[SIDE]) for e in E})
    cols = [lambda e: 1.0, lambda e: np.log2(e[STEP]), lambda e: np.log2(e[TAKE]), lambda e: float(e[LOTF]), lambda e: 1.0 if e[ERA] == "2015" else 0.0, lambda e: 1.0 if e[SRC] == "c" else 0.0]
    names = ["const", "step", "take", "lot factor", "mid era", "c_ source"]
    if with_width:
        cols.append(lambda e: np.log2(e[WIDTH]))
        names.append("width")
    for pr in pairs[1:]:
        cols.append(lambda e, pr=pr: 1.0 if (e[SYM], e[SIDE]) == pr else 0.0)
    X = [[f(e) for f in cols] for e in E]
    cid = {id(e): i // 2 for i, e in enumerate(expo)}                       # the two sides of a document are consecutive: one cluster
    ids = [cid[id(e)] for e in E]
    y = [e[slot] for e in E]
    beta, se = poisson_fit(X, y, [np.log(e[LIFE]) for e in E], ids)
    out = {"n": len(E), "events": int(sum(y)), "se": {}}
    for k, nm in enumerate(names):
        if nm in ("step", "take", "lot factor", "width"):
            out[nm] = (float(np.exp(beta[k])), float(np.exp(beta[k] - 1.96 * se[k])), float(np.exp(beta[k] + 1.96 * se[k])))
            out["se"][nm] = float(se[k])
    return out


def open_knees(rows: list) -> list:
    """[(take bin, n open-long, knees <= 12, 13, 14, 15, 16+)]: the knees of the baskets open at the tape end for LONG days or more, by the take of their side."""
    out = []
    for e in TAKE_EDGES:
        lab = "<=%g" % e
        L = [r for r in rows if r[LIFE] >= LONG and not r[CLOSED] and bin_of(r[TAKE], TAKE_EDGES) == lab]
        c = collections.Counter(r[KNEES] for r in L)
        out.append((lab, len(L), sum(v for k, v in c.items() if k <= 12), c.get(13, 0), c.get(14, 0), c.get(15, 0), sum(v for k, v in c.items() if k >= 16)))
    return out


def load_rows(files: list, pool: str, base_of, log=print, reader=None, stats: dict = None, tier_fn=None) -> tuple:
    """(rows, exposures) of all the document files; `base_of(sym)` is the champion's config the document's own `config_patch` is laid over."""
    reader = reader or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
    rows, expo = [], []
    if stats is not None:
        stats["docs"] = collections.Counter()
    for k, f in enumerate(files):
        sym, name, win = FILE_RX.match(f).groups()
        doc = reader(os.path.join(pool, f))
        r, e = rows_of_doc(doc, dict(base_of(sym), **(doc.get("config_patch") or {})), sym, name[0], win[:4], tier_fn)
        rows.extend(r)
        expo.extend(e)
        if stats is not None:
            stats["docs"][(name[0], win[:4])] += 1
        if log and k % 250 == 0:
            log("[T-594] geometry: %d of %d documents, %d baskets" % (k, len(files), len(rows)))
    return rows, expo


def _rate_lines(title: str, rows: list, expo: list, key, edges: tuple) -> list:
    L = ["", "(3) BY %s: baskets | side-years | per 100 SIDE-YEARS: lived >= %d d, >= %d d, shallow (<= %d knees) and >= %d d, open at the tape end and >= %d d | per 100,000 BASKETS: lived >= %d d | shallow share of the long ones" % (title, LONG, YEAR, SHALLOW, LONG, LONG, LONG),
         "  bin     |  baskets | side-yrs | long90 | long365 | shallow90 | open90 | long90/100k | shallow share"]
    for b, n, sy, c90, c365, csh, cop in rate_table(rows, expo, key, edges):
        L.append("  %-7s | %8d | %8.0f | %6.1f | %7.1f | %9.2f | %6.1f | %11.1f | %s" % (b, n, sy, per(c90, sy, 100), per(c365, sy, 100), per(csh, sy, 100), per(cop, sy, 100), per(c90, n, 1e5),
                                                                                    ("%.1f%%" % (100.0 * csh / c90)) if c90 else "-"))
    return L


def select_files(listing, only_from=None) -> list:
    """The names of a document directory that match the pool's file pattern, sorted; with `only_from` (the names of ANOTHER directory) only those that exist there too - the same candidates on the same
    windows, so that two directories (adaptive pool, static twin) are compared on equal terms."""
    keep = set(only_from) if only_from is not None else None
    return [f for f in sorted(listing) if FILE_RX.match(f) and (keep is None or f in keep)]


def render(rows: list, expo: list = None, now: str = None, n_docs: dict = None, tiers: bool = None, label: str = "", source: str = "documents logs/t485_hist/pool") -> str:
    import provenance
    expo = expo or []
    all_rows, all_expo = rows, expo
    rows = [r for r in all_rows if r[CEIL] == POOL_CEIL]                 # sections (1)-(6) are the pool's (ceiling 15); section (7) reads every ceiling
    expo = [e for e in all_expo if e[CEIL] == POOL_CEIL]
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    has_tiers = any(r[ETAKE] is not None for r in rows) if tiers is None else tiers
    L = ["T-594: HANGS BY GEOMETRY%s (scripts/t594_geometry_hangs.py, %s)" % (" - " + label if label else "", now),
         provenance.stamp(profile="случайная геометрия (кандидаты пула c_ и свежие f_ рангового переноса T-509/T-528, остальное карточка чемпиона, потолок 15 колен), истории Dukascopy 2010-2022 с чистого счёта, интерливного драйвера нет; ноль новых прогонов" + ("; " + label if label else ""),
                          units={"деньги": "не используются: таблицы считают корзины, не деньги"}, window="2010-05-20..2022-05-01",
                          source="%s (в gitignore): числа выписаны сюда" % source),
         "READ WITH CARE: a candidate is a RANDOM geometry, not a deployable set; the tables show how the hang DEPENDS on the geometry, the level of a rate means nothing. Knees = the final count of the cycle.",
         "Rates: per 100 SIDE-YEARS (incidence; a side-year = one side of one document over the nominal window, %s days) and per 100,000 BASKETS (a share of the cycles; a far take makes each cycle longer, so it exaggerates);" % "/".join(str(v) for v in ERA_DAYS.values()),
         "'open' = still open at the last tape hour (the tape runs ~19 days past the window date); a basket is read with the config of its own side (the champion card + the document's own config_patch).",
         "STEP and TAKE are the BASE values of the first knees; the progression tiers (grid_level_base + grid_add_pips_base, the second step tier, take_proffit_level1_base + corr) are active on 96% / 64-71% of sides: " +
         ("tables (3) by the EFFECTIVE take and the LADDER WIDTH at the ceiling are given." if has_tiers else "DEBT T-594: the tables by the effective take and the ladder width wait for the tier formulas."),
         "The documents mix f_ (unselected uniform draws) and c_ (campaign-pool candidates): table (6) repeats the key table for each. The global levers (ADX gate, trading window, guards) are the champion's and constant."]
    if n_docs:
        tot = sum(n_docs.values())
        L.append("%d (candidate, window) documents (%s), %d baskets" % (tot, ", ".join("%s %s: %d" % (k[0], k[1], v) for k, v in sorted(n_docs.items())), len(all_rows)))
    else:
        L.append("%d baskets" % len(all_rows))
    L += ["", "(1) LONG BASKETS BY KNEES (the FINAL count): baskets that lived at least the age, and how many were still open at the tape end",
          "  age |   long | knees " + " / ".join(KNEE_CLASSES) + " | open at tape end | knees " + " / ".join(KNEE_CLASSES)]
    for a, n, kn, no, ko in knee_table(rows):
        L.append("  %3d | %6d | %s | %16d | %s" % (a, n, " / ".join("%d" % kn.get(k, 0) for k in KNEE_CLASSES), no, " / ".join("%d" % ko.get(k, 0) for k in KNEE_CLASSES)))
    L += ["", "(2) THE KNEE GROUPS OF THE BASKETS OF AT LEAST %d DAYS: n | of them >= %d d | the longest life in days | still open at the tape end" % (LONG, YEAR),
          "  knees  |   n | >= year | longest | open"]
    for lab, n, ny, lg, no in knee_groups(rows):
        L.append("  %-6s | %5d | %7d | %7.0f | %d" % (lab, n, ny, lg, no))
    sf = shallow_fate(rows)
    fl = shallow_follow(rows)
    few = shallow_follow(rows, shallow=FEW)
    L += ["", "(2b) THE SHALLOW (<= %d knees) BASKETS OF AT LEAST %d DAYS: %d, closed %d, still open %d, the longest %.0f days; by knees %s" % (SHALLOW, LONG, sf["n"], sf["closed"], sf["open"], sf["longest"], sf["knees"]),
          "     FIXED FOLLOW-UP (censoring): of the %d shallow baskets alive at %d d the tape watched %d for %d more days, and %d of those closed within the year (the longest life among them %.0f d); a basket met near the tape end is not counted" % (fl["alive"], LONG, fl["watched"], YEAR, fl["closed"], fl["longest"]),
          "     'A FEW KNEES' (<= %d): alive at %d d %d, watched a further year %d, closed within the year %d, the longest %.0f d" % (FEW, LONG, few["alive"], few["watched"], few["closed"], few["longest"])]
    keys = [("STEP (pips, BASE)", lambda r: r[STEP], STEP_EDGES), ("TAKE (pips, BASE)", lambda r: r[TAKE], TAKE_EDGES), ("TAKE / STEP (BASE: how many steps the price must come back)", lambda r: r[TAKE] / float(r[STEP]), RATIO_EDGES),
            ("LOT FACTOR (the martingale multiplier)", lambda r: r[LOTF], LOT_EDGES)]
    if has_tiers:
        keys += [("EFFECTIVE TAKE AT THE CEILING (pips, tier formulas)", lambda r: r[ETAKE], ETAKE_EDGES), ("LADDER WIDTH AT THE CEILING (pips, tier formulas)", lambda r: r[WIDTH], WIDTH_EDGES)]
    for title, key, edges in keys:
        L += _rate_lines(title, rows, expo, key, edges)
    ct = cross_table(rows, expo)
    L += ["", "(4) TAKE x STEP (BASE): per 100 side-years, baskets lived >= %d d (and, in brackets, the shallow ones among them)" % LONG, "  take \\ step | " + " | ".join("%14s" % ("<=%g" % e) for e in STEP_EDGES)]
    for te in TAKE_EDGES:
        cells = []
        for se in STEP_EDGES:
            c = ct.get(("<=%g" % te, "<=%g" % se))
            cells.append("%7.1f (%4.1f)" % (per(c[2], c[1], 100), per(c[3], c[1], 100)) if c and c[1] else "%14s" % "-")
        L.append("  take<=%-5g | %s" % (te, " | ".join(cells)))
    L += ["", "(5) THE KNEES OF THE BASKETS OPEN AT THE TAPE END FOR >= %d DAYS, by the take of their side" % LONG, "  take bin | open-long | knees <=12 | 13 | 14 | 15 (the ceiling) | 16+"]
    for lab, n, k12, k13, k14, k15, k16 in open_knees(rows):
        L.append("  %-8s | %9d | %10d | %2d | %2d | %d | %d" % (lab, n, k12, k13, k14, k15, k16))
    cols = (("all", None), ("f_", lambda r: r[SRC] == "f"), ("c_", lambda r: r[SRC] == "c"), ("early 2010-14", lambda r: r[ERA] == "2010"), ("mid 2015-22", lambda r: r[ERA] == "2015"))
    L += ["", "(6) ROBUSTNESS of the key tables: long90 per 100 SIDE-YEARS (and the shallow share of the long ones) in the sources f_ / c_ and the eras"]
    for title, key, edges in keys[:3]:
        per_col = {name: {b: (per(c90, sy, 100), (100.0 * csh / c90) if c90 else None) for b, n, sy, c90, c365, csh, cop in rate_table(rows, expo, key, edges, sel)} for name, sel in cols}
        L += ["  by " + title.split(" (")[0].lower() + ": bin | " + " | ".join("%13s" % name for name, _ in cols)]
        for b, *_x in rate_table(rows, expo, key, edges):
            cells = []
            for name, _sel in cols:
                v = per_col[name].get(b)
                cells.append("%13s" % ("-" if v is None or v[0] != v[0] else ("%.1f (%s)" % (v[0], "-" if v[1] is None else "%.0f%%" % v[1]))))
            L.append("    %-7s | %s" % (b, " | ".join(cells)))
    strata = (("take/step up to 0.5", lambda r: r[TAKE] / float(r[STEP]) <= 0.5), ("take/step 0.5 to 2", lambda r: 0.5 < r[TAKE] / float(r[STEP]) <= 2), ("take/step above 2", lambda r: r[TAKE] / float(r[STEP]) > 2))
    L += ["", "(8) THE BASE STEP WITHIN STRATA OF TAKE / STEP (the step gradient must hold inside each stratum, not come from the mix): per 100 side-years, lived >= %d d and >= %d d" % (LONG, YEAR),
          "  stratum              | step bin | side-yrs | long90 | long365"]
    for lab, sel in strata:
        for b, n, sy, c90, c365, csh, cop in rate_table(rows, expo, lambda r: r[STEP], STEP_EDGES, sel):
            L.append("  %-20s | %-8s | %8.0f | %6.1f | %7.1f" % (lab, b, sy, per(c90, sy, 100), per(c365, sy, 100)))
    L += ["", "(9) POISSON RATE RATIOS per side-year (pair x side effects, era, source in the model; cluster-robust 95% interval over documents): per doubling of the step, of the take, of the width; per +1 of the lot factor"]
    for slot, lab in ((KNEES, "lived >= %d d" % LONG), (WATCH, "lived >= %d d" % YEAR)):
        for ww in ((False, True) if has_tiers else (False,)):
            rr = rate_ratios(expo, slot, ww)
            if not rr:
                L.append("  %s%s: not enough sides" % (lab, " (with the ladder width)" if ww else ""))
                continue
            L.append("  %s%s (%d sides, %d baskets): " % (lab, " (with the ladder width)" if ww else "", rr["n"], rr["events"]) + "; ".join(
                "%s RR %.2f [%.2f, %.2f]" % (nm, *rr[nm]) for nm in ("step", "take", "lot factor") + (("width",) if ww else ())))
    L += ["", "(7) BY CEILING OF KNEES (the side's own max_open_orders): documents | baskets | side-years | per 100 side-years: lived >= %d d, >= %d d, >= %d d | of the %d-day baskets: at the ceiling (final knees >= it), three or more knees below it | longest life (d) | open at the tape end and >= %d d" % (LONG, YEAR, TWO_YEARS, YEAR, LONG),
          "  ceiling | docs | baskets | side-yrs | long90 | long365 | long730 | 365 at ceiling | 365 well below | longest | open90"]
    for c, nd, nb, sy, c90, c365, c730, at_c, below, lg, no in ceiling_table(all_rows, all_expo):
        L.append("  %7d | %4d | %7d | %8.0f | %6.1f | %7.1f | %7.2f | %13d | %14d | %7.0f | %d" % (c, nd, nb, sy, per(c90, sy, 100), per(c365, sy, 100), per(c730, sy, 100), at_c, below, lg, no))
    return "\n".join(L) + "\n"


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    cfg = {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 30, "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 5, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
           "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 2.0}
    # tape: the open baskets live to the last tape hour: the sell basket opened 2010-06-01 12:00 and lives 10 days -> tape end = 2010-06-11 12:00; the buy basket opened 2010-05-20 00:00, 100 days, closed
    doc = {"cycles_raw": [{"direction": 1, "levels": 4, "lifetime_hours": 100 * 24.0, "closed": True, "open_time": "2010-05-20T00:00:00.000000000"},
                          {"direction": -1, "levels": None, "lifetime_hours": 10 * 24.0, "closed": False, "open_time": "2010-06-01T12:00:00.123456789"}], "config_patch": {"grid_step_base_pips_buy": 7}}
    check(abs(_days("2010-05-20T00:00:00") - dt.date(2010, 5, 20).toordinal()) < 1e-12 and abs(_days("2010-05-20T06:00:30") - (dt.date(2010, 5, 20).toordinal() + 0.25 + 30 / 86400.0)) < 1e-9, "days")
    check(abs(_days("2010-05-20T13:17:30") - (dt.date(2010, 5, 20).toordinal() + 47850 / 86400.0)) < 1e-9, "days: hours, minutes and seconds")      # 13*3600 + 17*60 + 30 = 47850 s
    end = _days("2010-05-20T00:00:00") + 100                       # 2010-08-28 00:00: the buy basket closes after the sell one would end (06-11): the tape end is the LARGEST open + life
    rw, ex = rows_of_doc(doc, cfg, "AAAAAA", "f", "2010", tier_fn=lambda c, s: (30.0 if s == "buy" else 12.0, 700.0))
    check(len(rw) == 2 and rw[0][:11] == ("AAAAAA", "f", "2010", "buy", 4, 100.0, True, 10, 20, 15, 1.5) and rw[1][:11] == ("AAAAAA", "f", "2010", "sell", 0, 10.0, False, 30, 5, 15, 2.0), rw)
    check(abs(rw[0][WATCH] - 100.0) < 1e-9 and abs(rw[1][WATCH] - (end - _days("2010-06-01T12:00:00"))) < 1e-6 and rw[0][ETAKE] == 30.0 and rw[1][ETAKE] == 12.0 and rw[1][WIDTH] == 700.0, rw)
    check(len(ex) == 2 and [e[SIDE] for e in ex] == ["buy", "sell"] and abs(ex[0][LIFE] - 1656 / 365.25) < 1e-12 and ex[1][STEP] == 30 and ex[0][ETAKE] == 30.0 and ex[1][KNEES] == 0 and ex[0][CLOSED] is True, ex)
    check(ex[0][KNEES] == 1 and ex[1][KNEES] == 0 and ex[0][WATCH] == 0.0 and ex[1][WATCH] == 0.0, ex)                                                          # the buy basket lived 100 days: one >= 90, none >= 365
    dcount = {"cycles_raw": [{"direction": 1, "levels": 3, "lifetime_hours": 90 * 24.0, "closed": True}, {"direction": 1, "levels": 3, "lifetime_hours": 365 * 24.0, "closed": True}, {"direction": 1, "levels": 3, "lifetime_hours": 89.9 * 24.0, "closed": True},
                              {"direction": -1, "levels": 3, "lifetime_hours": 364.9 * 24.0, "closed": True}, {"direction": -1, "levels": 3, "lifetime_hours": 800 * 24.0, "closed": False}]}
    _rc, ec = rows_of_doc(dcount, cfg, "AAAAAA", "f", "2010")
    check((ec[0][KNEES], ec[0][WATCH], ec[1][KNEES], ec[1][WATCH]) == (2, 1.0, 2, 1.0), ec)                                                        # buy: 90 and 365 days; sell: 364.9 and 800 days
    docn = {"cycles_raw": [{"direction": 1, "levels": 3, "lifetime_hours": 100 * 24.0, "closed": True, "open_time": "2010-05-20T00:00:00"}, {"direction": -1, "levels": 2, "lifetime_hours": None, "closed": False, "open_time": "2011-01-01T00:00:00"}]}
    rn, _en = rows_of_doc(docn, cfg, "AAAAAA", "f", "2010")
    check(rn[1][LIFE] == 0.0 and rn[1][WATCH] == 0.0 and abs(rn[0][WATCH] - (dt.date(2011, 1, 1) - dt.date(2010, 5, 20)).days) < 1e-9, rn)   # a missing lifetime is 0, and the tape end is the latest open + life (here the open one, life 0)
    rw0, ex0 = rows_of_doc({"cycles_raw": [{"direction": 1, "levels": 2, "lifetime_hours": 5.0, "closed": True}]}, cfg, "AAAAAA", "c", "2015")
    check(rw0[0][WATCH] == 0.0 and rw0[0][ETAKE] is None and abs(ex0[0][LIFE] - 2658 / 365.25) < 1e-12 and rows_of_doc({"cycles_raw": []}, cfg, "A", "f", "2010")[0] == [], "no open time, no tier function, empty document")
    check(bin_of(5, STEP_EDGES) == "<=5" and bin_of(5.1, STEP_EDGES) == "<=10" and bin_of(50, STEP_EDGES) == "<=50" and bin_of(50.1, STEP_EDGES) == ">50" and bin_of(0.25, RATIO_EDGES) == "<=0.25" and bin_of(1.3, LOT_EDGES) == "<=1.3", "bins")
    check(bin_of(-26, ETAKE_EDGES) == "<=0" and bin_of(0, ETAKE_EDGES) == "<=0" and bin_of(68, ETAKE_EDGES) == ">45" and bin_of(1072, WIDTH_EDGES) == "<=1400", "tier bins")
    check([knee_class(n) for n in (4, 5, 8, 9, 12, 13, 14, 15, 16)] == ["<=4", "5-8", "5-8", "9-12", "9-12", "13-14", "13-14", "15", "16+"], "knee classes")
    check(abs(per(3, 6, 100) - 50.0) < 1e-12 and per(3, 0, 100) != per(3, 0, 100), "per")

    def row(knees, life, closed, step=10, take=20, side="buy", ceil=15, lotf=1.5, src="f", era="2010", watch=2000.0, etake=None, width=None):
        return ("S", src, era, side, knees, float(life), closed, step, take, ceil, lotf, float(watch), etake, width)

    def expo(years, step=10, take=20, src="f", era="2010", lotf=1.5, etake=None, width=None, ceil=15):
        return ("S", src, era, "buy", 0, float(years), True, step, take, ceil, lotf, 0.0, etake, width)
    rs = [row(3, 10, True), row(8, 120, True), row(10, 90, True), row(11, 90, True), row(15, 400, False), row(15, 365, True), row(6, 60, True), row(4, 100, False), row(16, 800, False)]
    kt = {a: (n, kn, no, ko) for a, n, kn, no, ko in knee_table(rs)}
    check(kt[60] == (8, {"5-8": 2, "9-12": 2, "15": 2, "<=4": 1, "16+": 1}, 3, {"15": 1, "<=4": 1, "16+": 1}), kt[60])      # lives >= 60: 8/120, 10/90, 11/90, 15/400, 15/365, 6/60, 4/100, 16/800 = 8 baskets
    check(kt[90][0] == 7 and kt[180][0] == 3 and kt[365][0] == 3 and kt[365][2] == 2 and kt[365][1] == {"15": 2, "16+": 1} and kt[730] == (1, {"16+": 1}, 1, {"16+": 1}), kt)
    kg = {x[0]: x[1:] for x in knee_groups(rs)}
    check(kg["<=4"] == (1, 0, 100.0, 1) and kg["5-6"] == (0, 0, 0.0, 0) and kg["7-8"] == (1, 0, 120.0, 0) and kg["9-10"] == (1, 0, 90.0, 0) and kg["11-12"] == (1, 0, 90.0, 0) and kg["13-14"] == (0, 0, 0.0, 0)
          and kg["15"] == (2, 2, 400.0, 1) and kg["16+"] == (1, 1, 800.0, 1), kg)                                          # the 6-knee basket lived 60 days: below the 90-day age
    rg = [row(k, 100, True) for k in (0, 1, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 40)]
    check({x[0]: x[1] for x in knee_groups(rg)} == {"<=4": 3, "5-6": 2, "7-8": 2, "9-10": 2, "11-12": 2, "13-14": 2, "15": 1, "16+": 2} and all(x[3] == 100.0 for x in knee_groups(rg)) and knee_groups(rg, age=101)[0][1:] == (0, 0, 0.0, 0), "knee group boundaries")
    sf = shallow_fate(rs)
    check(sf == {"n": 3, "closed": 2, "open": 1, "longest": 120.0, "knees": {4: 1, 8: 1, 10: 1}}, sf)                  # 8/120 closed, 10/90 closed, 4/100 open; 11 knees is not shallow
    check(shallow_fate(rs, long_days=365)["n"] == 0 and shallow_fate(rs, shallow=11)["n"] == 4 and shallow_fate([])["longest"] == 0.0, "shallow fate parameters")
    fw = [row(8, 120, True, watch=500), row(8, 120, True, watch=454), row(9, 100, False, watch=800), row(9, 100, True, watch=455), row(5, 460, True, watch=900), row(5, 80, True, watch=900), row(12, 300, True, watch=900), row(8, 95, True, watch=455), row(10, 150, True, watch=900), row(7, 455, True, watch=900)]
    sfw = shallow_follow(fw)
    check(sfw == {"alive": 8, "watched": 7, "closed": 5, "longest": 460.0}, sfw)                                          # alive >= 90, <= 10 knees: 8 (not 5/80, not 12 knees; the 10-knee one counts); watched >= 455: 7 (not watch 454); closed within 455 d: 120, 100, 95, 150, 455 (not the open one, not the 460-d one)
    check(shallow_follow([]) == {"alive": 0, "watched": 0, "closed": 0, "longest": 0.0}, "empty follow-up")
    check(shallow_follow(fw, shallow=6) == {"alive": 1, "watched": 1, "closed": 0, "longest": 460.0}, shallow_follow(fw, shallow=6))                      # the 5-knee basket lived 460 d: closed, but after the year
    check(shallow_follow(fw, age=100, follow=100) == {"alive": 7, "watched": 7, "closed": 4, "longest": 460.0}, shallow_follow(fw, age=100, follow=100))   # alive >= 100: 120, 120, 100, 100, 460, 150, 455 (95 d and 12 knees excluded); watched >= 200: all 7; closed with life <= 200: 120, 120, 100, 150 (the open 100, the 460 and the 455 not)
    ex1 = [expo(2.0), expo(3.0, step=60), expo(1.0, step=3)]
    rt = rate_table(rs, ex1, lambda r: r[STEP], STEP_EDGES)
    check([x[0] for x in rt] == ["<=5", "<=10", ">50"], rt)
    d = {x[0]: x[1:] for x in rt}
    check(d["<=10"] == (9, 2.0, 7, 3, 3, 3), d["<=10"])                                                                  # 9 baskets; long90: 8/120, 10/90, 11/90, 15/400, 15/365, 4/100, 16/800 = 7; long365: 400, 365, 800 = 3; shallow90 = 3; open90: 15/400, 4/100, 16/800 = 3
    check(d["<=5"] == (0, 1.0, 0, 0, 0, 0) and d[">50"] == (0, 3.0, 0, 0, 0, 0), d)                                       # exposures alone make a bin: baskets 0, side-years 1.0 and 3.0
    rsf = rate_table(rs + [row(15, 500, False, src="c")], ex1 + [expo(4.0, src="c")], lambda r: r[STEP], STEP_EDGES, sel=lambda r: r[SRC] == "c")
    check(rsf == [("<=10", 1, 4.0, 1, 1, 0, 1)], rsf)
    check(rate_table([row(3, 10, True, step=15)], [], lambda r: r[STEP], STEP_EDGES) == [("<=20", 1, 0.0, 0, 0, 0, 0)], "a bin with baskets and no exposure is kept")
    check(rate_table([row(3, 10, True, etake=None)], [expo(1.0)], lambda r: r[ETAKE], ETAKE_EDGES) == [], "a None key is skipped")
    ct = cross_table([row(3, 100, True, step=10, take=20), row(3, 10, True, step=10, take=20), row(12, 100, True, step=60, take=45), row(10, 100, True, step=10, take=20), row(11, 100, True, step=10, take=20)],
                     [expo(2.0, step=10, take=20), expo(1.0, step=60, take=45), expo(0.5, step=60, take=45)])
    check(ct[("<=20", "<=10")] == (4, 2.0, 3, 2) and ct[(">40", ">50")] == (1, 1.5, 1, 0) and len(ct) == 2, ct)
    ok = open_knees([row(15, 100, False, take=5), row(13, 100, False, take=5), row(15, 100, True, take=5), row(12, 100, False, take=35), row(14, 50, False, take=35), row(15, 200, False, take=35), row(16, 200, False, take=35), row(15, 90, False, take=5)])
    check(ok[0] == ("<=10", 3, 0, 1, 0, 2, 0) and ok[3] == ("<=40", 3, 1, 0, 0, 1, 1) and ok[1] == ("<=20", 0, 0, 0, 0, 0, 0), ok)

    # the Poisson fit: the intercept-only model is the pooled rate with a hand-computable sandwich error; a saturated binary model is the ratio of two rates
    X1 = [[1.0]] * 5
    b1, se1 = poisson_fit(X1, [2, 1, 4, 0, 3], np.log([1.0, 1.0, 2.0, 1.0, 2.0]), [0, 0, 1, 2, 2])
    check(abs(b1[0] - np.log(10.0 / 7.0)) < 1e-9 and abs(se1[0] - np.sqrt(146.0) / 70.0) < 1e-6, (b1, se1))                       # sum y 10 over sum E 7; clusters' residual sums 1/7, 8/7, -9/7 over the information 10
    b2, _se2 = poisson_fit([[1.0, 0.0], [1.0, 0.0], [1.0, 1.0]], [3.0, 5.0, 9.0], np.log([1.0, 1.0, 1.5]), [0, 1, 2])
    check(abs(b2[0] - np.log(4.0)) < 1e-9 and abs(b2[1] - np.log(1.5)) < 1e-9, b2)                                                  # rates 4 and 6: ratio 1.5
    # a full factorial of step, take, lot factor, era, source, side, width with an exact multiplicative rate: the ratios come back and the interval collapses
    fx = []
    import itertools
    for st, tk, lf, er, sr, sd, wd in itertools.product((5, 10), (10, 20), (1.0, 2.0), ("2010", "2015"), ("f", "c"), ("buy", "sell"), (200, 400)):
        rate = 3.0 * (st / 5.0) ** -1.0 * (tk / 10.0) ** 0.5 * np.exp(0.1 * (lf - 1.0)) * (1.2 if er == "2015" else 1.0) * (0.9 if sr == "c" else 1.0) * (1.7 if sd == "sell" else 1.0) * (wd / 200.0) ** 0.3
        fx.append(("A", sr, er, sd, 2.0 * rate, 2.0, True, st, tk, 15, lf, 2.0 * rate, 5.0, wd))                      # 2 side-years: the count is 2 x the rate, the same in the >= 90 d and the >= 365 d slot
    rr = rate_ratios(fx, KNEES, with_width=True)
    check(rr["n"] == 128 and abs(rr["step"][0] - 0.5) < 1e-6 and abs(rr["take"][0] - 2 ** 0.5) < 1e-6 and abs(rr["lot factor"][0] - np.exp(0.1)) < 1e-6 and abs(rr["width"][0] - 2 ** 0.3) < 1e-6, rr)
    check(abs(rr["step"][1] - rr["step"][0]) < 1e-6 and abs(rr["step"][2] - rr["step"][0]) < 1e-6 and abs(rr["events"] - sum(e[KNEES] for e in fx)) <= 1, "an exact fit has no residual: the interval is a point")
    rr0 = rate_ratios(fx, KNEES)
    check("width" not in rr0 and abs(rr0["step"][0] - 0.5) < 0.2 and rate_ratios(fx[:5], KNEES) == {}, "without the width column (the default); fewer than 10 sides give nothing")
    check(rate_ratios(fx[:10], KNEES)["n"] == 10 and rate_ratios(fx[:9], KNEES) == {}, "ten sides are enough, nine are not")
    junk = [("A", "f", "2010", "buy", 5.0, 2.0, True, None, 10, 15, 1.0, 5.0, 5.0, 200), ("A", "f", "2010", "buy", 5.0, 2.0, True, 5, None, 15, 1.0, 5.0, 5.0, 200), ("A", "f", "2010", "buy", 5.0, 2.0, True, 5, 10, 15, None, 5.0, 5.0, 200),
            ("A", "f", "2010", "buy", 5.0, 0.0, True, 5, 10, 15, 1.0, 5.0, 5.0, 200), ("A", "f", "2010", "buy", 5.0, 2.0, True, 5, 10, 15, 1.0, 5.0, 5.0, None)]
    check(rate_ratios(fx + junk[:4], KNEES)["n"] == 128 and rate_ratios(fx + junk, KNEES)["n"] == 129 and rate_ratios(fx + junk, KNEES, with_width=True)["n"] == 128, "an exposure without a step, a take, a lot factor or a life is left out; one without a width only from the width model")
    # a noisy fit has a real interval around the point
    nz = [e[:4] + (e[KNEES] * (1.4 if i % 3 == 0 else 0.7),) + e[5:11] + (e[KNEES] * (1.4 if i % 3 == 0 else 0.7),) + e[12:] for i, e in enumerate(fx)]
    rn = rate_ratios(nz, KNEES)
    check(rn["step"][1] < rn["step"][0] < rn["step"][2] and rn["step"][2] - rn["step"][1] > 0.01, rn)
    check(abs(rn["step"][1] - rn["step"][0] * np.exp(-1.96 * rn["se"]["step"])) < 1e-9 and abs(rn["step"][2] - rn["step"][0] * np.exp(1.96 * rn["se"]["step"])) < 1e-9 and rn["se"]["step"] > 0 and set(rn["se"]) == {"step", "take", "lot factor"}, "a 95% interval on the log scale")
    # the ceilings: 5 baskets of two ceilings, the exposures of two documents
    cr = [row(8, 400, False, ceil=8), row(5, 400, True, ceil=8), row(7, 800, False, ceil=8), row(3, 10, True, ceil=8), row(15, 400, False), row(6, 90, True, ceil=8), row(6, 365, True, ceil=8), row(6, 730, True, ceil=8)]
    ce = [expo(1.0, ceil=8), expo(1.0, ceil=8), expo(3.0), expo(3.0), expo(1.0, ceil=10), expo(1.0, ceil=10)]
    check(ceiling_table(cr, ce) == [(8, 1, 7, 2.0, 6, 5, 2, 1, 1, 800.0, 2), (10, 1, 0, 2.0, 0, 0, 0, 0, 0, 0.0, 0), (15, 1, 1, 6.0, 1, 1, 0, 1, 0, 400.0, 1)], ceiling_table(cr, ce))   # the boundaries 90, 365 and 730 days count; a ceiling with exposures and no basket has longest 0
    check(ceiling_table([], []) == [] and ceiling_table([row(9, 100, True, ceil=None)], [expo(1.0, ceil=None)]) == [], "no ceiling, no row")
    ctxt = render(cr, ce, now="2026-10-13 00:00").splitlines()
    check("        8 |    1 |       7 |        2 |  300.0 |   250.0 |  100.00 |             1 |              1 |     800 | 2" in ctxt, [x for x in ctxt if x.startswith("        8")])
    check("       10 |    1 |       0 |        2 |    0.0 |     0.0 |    0.00 |             0 |              0 |       0 | 0" in ctxt, [x for x in ctxt if x.startswith("       10")])
    check("       15 |    1 |       1 |        6 |   16.7 |    16.7 |    0.00 |             1 |              0 |     400 | 1" in ctxt, [x for x in ctxt if x.startswith("       15")])
    check("  <=10    |        1 |        6 |   16.7 |    16.7 |      0.00 |   16.7 |    100000.0 | 0.0%" in ctxt and "8 baskets" in ctxt, "sections (1)-(6) read the pool's ceiling only; the count line counts all")
    check(any(x.startswith("(7) BY CEILING") for x in ctxt) and any(x.startswith("(8) THE BASE STEP WITHIN STRATA") for x in ctxt) and any(x.startswith("(9) POISSON RATE RATIOS") and "cluster-robust 95% interval" in x and "95%%" not in x for x in ctxt), "sections 7, 8 and 9")
    check("  lived >= 90 d: not enough sides" in ctxt and "  lived >= 365 d: not enough sides" in ctxt, [x for x in ctxt if x.startswith("  lived")])
    ftxt = render([], fx, now="2026-10-13 00:00", tiers=True).splitlines()
    check("  lived >= 90 d (128 sides, %d baskets): step RR 0.50 [0.50, 0.50]; take RR 1.41 [1.41, 1.41]; lot factor RR 1.11 [1.11, 1.11]" % int(sum(e[KNEES] for e in fx)) in ftxt, [x for x in ftxt if x.startswith("  lived >= 90")])
    check(any(x.startswith("  lived >= 365 d (with the ladder width) (128 sides") and x.endswith("width RR 1.23 [1.23, 1.23]") for x in ftxt), [x for x in ftxt if "with the ladder width" in x])
    ex_lo = ("A", "f", "2010", "buy", 0.0, 2.0, True, 10, 5, 15, 1.0, 0.0, 5.0, 200)                                    # take/step 0.5: the lowest stratum
    ex_hi = ("A", "f", "2010", "buy", 0.0, 2.0, True, 10, 25, 15, 1.0, 0.0, 5.0, 200)                                   # take/step 2.5: the highest
    rw_hi = ("S", "f", "2010", "buy", 15, 400.0, False, 10, 25, 15, 1.0, 2000.0, 5.0, 200)                              # one long year-long basket of that exposure
    stx = render([rw_hi], fx + [ex_lo, ex_hi], now="2026-10-13 00:00", tiers=True).splitlines()
    check("  take/step up to 0.5  | <=10     |        2 |    0.0 |     0.0" in stx and "  take/step above 2    | <=10     |        2 |   50.0 |    50.0" in stx and "  take/step above 2    | <=5      |       64 |    0.0 |     0.0" in stx
          and "  take/step 0.5 to 2   | <=10     |      128 |    0.0 |     0.0" in stx, [x for x in stx if x.startswith("  take/step")])                          # 1 basket of >= 90 d and of >= 365 d over 2 side-years: 50 per 100
    check("  take/step 0.5 to 2   | <=5      |       64 |    0.0 |     0.0" in ftxt and "  take/step 0.5 to 2   | <=10     |      128 |    0.0 |     0.0" in ftxt and "  take/step above 2    | <=5      |       64 |    0.0 |     0.0" in ftxt
          and not any(x.startswith("  take/step up to 0.5") for x in ftxt), [x for x in ftxt if x.startswith("  take/step")])                                    # ratios 1 and 2 -> the middle stratum, 4 -> the upper one, none at or below 0.5
    check(FILE_RX.match("EURCAD_k08_0123abcd_2010-05-20_2014-12-01.json.gz").groups() == ("EURCAD", "k08_0123abcd", "2010-05-20_2014-12-01") and FILE_RX.match("EURCAD_f_0123abcd_2015-01-20_2022-05-01.json.gz")
          and FILE_RX.match("EURCAD_c_0123abcd_2015-01-20_2022-05-01.json.gz") and not FILE_RX.match("EURCAD_k8_0123abcd_2015-01-20_2022-05-01.json.gz") and not FILE_RX.match("EURCAD_x_0123abcd_2015-01-20_2022-05-01.json.gz"), "file names")
    # loading: the patch inside the document is laid over the champion's config; every file counts; the side's own fields are read
    files = ["AAAAAA_f_0000000a_2010-05-20_2014-12-01.json.gz", "AAAAAA_f_0000000b_2015-01-20_2022-05-01.json.gz", "AAAAAA_c_0000000c_2010-05-20_2014-12-01.json.gz"]
    seen = []
    docs = {os.path.join("P", files[0]): doc, os.path.join("P", files[1]): {"cycles_raw": doc["cycles_raw"]}, os.path.join("P", files[2]): {"cycles_raw": doc["cycles_raw"], "config_patch": None}}
    st = {}
    lr, le = load_rows(files, "P", lambda sym: cfg, log=seen.append, reader=lambda p: docs[p], stats=st)
    check(st["docs"] == collections.Counter({("f", "2010"): 1, ("f", "2015"): 1, ("c", "2010"): 1}), st)
    check(len(lr) == 6 and lr[0][STEP] == 7 and lr[0][SRC] == "f" and lr[0][ERA] == "2010" and lr[2][SRC] == "f" and lr[2][ERA] == "2015" and lr[2][STEP] == 10 and lr[4][SRC] == "c" and lr[4][STEP] == 10 and lr[1][STEP] == 30, lr)
    check(len(le) == 6 and abs(sum(e[LIFE] for e in le) - 2 * (1656 + 2658 + 1656) / 365.25) < 1e-9, le)
    check(len(seen) == 1 and "0 of 3 documents" in seen[0], seen)
    many = ["AAAAAA_f_%08x_2010-05-20_2014-12-01.json.gz" % i for i in range(252)]
    seen2 = []
    load_rows(many, "P", lambda sym: cfg, log=seen2.append, reader=lambda p: {"cycles_raw": []})
    check(len(seen2) == 2 and "0 of 252" in seen2[0] and "250 of 252" in seen2[1], seen2)
    lr2, le2 = load_rows(files[:1], "P", lambda sym: cfg, log=None, reader=lambda p: doc, tier_fn=lambda c, s: (c["grid_step_base_pips_" + s] * 2.0, 1.0))
    check(lr2[0][ETAKE] == 14.0 and lr2[1][ETAKE] == 60.0 and le2[0][ETAKE] == 14.0, (lr2, le2))                        # the tier function sees the config WITH the document's patch (buy step 7 -> 14)
    rs_t = [row(3, 100, True, etake=5.0, width=300.0), row(15, 400, False, etake=30.0, width=900.0)]
    ex_t = [expo(1.0, etake=5.0, width=300.0), expo(2.0, etake=30.0, width=900.0)]
    txt = render(rs + [row(15, 400, False, step=3, take=40)], ex1, now="2026-10-13 00:00", n_docs=collections.Counter({("f", "2010"): 2, ("c", "2015"): 1}))
    lines = txt.splitlines()
    check(lines[0].endswith("2026-10-13 00:00)") and "ПРОИСХОЖДЕНИЕ:" in lines[1] and "окно 2010-05-20..2022-05-01" in lines[1] and any(x.startswith("(5)") for x in lines) and any(x.startswith("(6)") for x in lines), lines[:2])
    check("3 (candidate, window) documents (c 2015: 1, f 2010: 2), 10 baskets" in lines and "10 baskets" in render(rs + [row(15, 400, False)], ex1, now="x").splitlines(), "the count line")
    check(any(x.startswith("(3) BY STEP") for x in lines) and any(x.startswith("(3) BY TAKE / STEP") for x in lines) and any(x.startswith("(3) BY LOT FACTOR") for x in lines) and any(x.startswith("(4) TAKE x STEP") for x in lines), "blocks")
    check(not any("EFFECTIVE TAKE" in x and x.startswith("(3)") for x in lines) and any("DEBT T-594: the tables by the effective take" in x for x in lines), "no tier tables without the formulas")
    txt_t = render(rs_t, ex_t, now="2026-10-13 00:00")
    check(any(x.startswith("(3) BY EFFECTIVE TAKE AT THE CEILING") for x in txt_t.splitlines()) and any(x.startswith("(3) BY LADDER WIDTH AT THE CEILING") for x in txt_t.splitlines()) and "DEBT T-594: the tables by the effective" not in txt_t, "tier tables")
    check("  <=10    |        9 |        2 |  350.0 |   150.0 |    150.00 |  150.0 |     77777.8 | 42.9%" in lines, [x for x in lines if x.startswith("  <=10")])             # 9 baskets, 2 side-years; long90 7, long365 3, shallow 3, open 3
    check("  <=2     |        9 |        2 |  350.0 |   150.0 |    150.00 |  150.0 |     77777.8 | 42.9%" in lines, [x for x in lines if x.startswith("  <=2 ")])             # the same nine baskets by take/step = 2
    check("  730 |      1 | 0 / 0 / 0 / 0 / 0 / 1 |                1 | 0 / 0 / 0 / 0 / 0 / 1" in lines, [x for x in lines if x.startswith("  730")])
    check("  take<=20    |     0.0 ( 0.0) |   350.0 (150.0) |              - |              - |              -" in lines, [x for x in lines if x.startswith("  take<=20")])    # (take<=20, step<=5): one side-year, no basket; (take<=20, step<=10): 350.0 (150.0)
    check("    <=10    |   350.0 (43%) |   350.0 (43%) |             - |   350.0 (43%) |             -" in lines, [x for x in lines if x.startswith("    <=10")])
    check(any(x.startswith("  by step: bin | ") for x in lines) and any(x.startswith("  by take / step: bin | ") for x in lines) and not any(x.startswith("  by lot factor") for x in lines), "robustness headers")
    check("  <=5     |        1 |        1 |  100.0 |   100.0 |      0.00 |  100.0 |    100000.0 | 0.0%" in lines, [x for x in lines if x.startswith("  <=5")])      # the extra basket: step 3, take 40, 400 d, 15 knees, open; one side-year
    check("    <=5     |    100.0 (0%) |    100.0 (0%) |             - |    100.0 (0%) |             -" in lines, [x for x in lines if x.startswith("    <=5")])    # the robustness row: all, f_, c_ (none), early, mid (none)
    import types
    saved = sys.modules.get("t594_tiers", "absent")
    try:
        sys.modules["t594_tiers"] = None                                   # an import that fails -> no tier function
        check(real_tier_fn() is None, "no tier module")
        sys.modules["t594_tiers"] = types.SimpleNamespace(effective_take_pips=lambda c, s, k: ("T", s, k), ladder_width_pips=lambda c, s, k: ("W", s, k))
        check(real_tier_fn()({}, "sell") == (("T", "sell", 15), ("W", "sell", 15)), "the tier function reads the ceiling 15 when the config has none")
        check(real_tier_fn()({"max_open_orders_base_buy": 8, "max_open_orders_base_sell": 6}, "buy") == (("T", "buy", 8), ("W", "buy", 8)), "the tier function reads the side's own ceiling")
    finally:
        if saved == "absent":
            sys.modules.pop("t594_tiers", None)
        else:
            sys.modules["t594_tiers"] = saved
    ok = "AAAAAA_f_00000001_2010-05-20_2014-12-01.json.gz"
    ok2 = "AAAAAA_c_00000002_2015-01-20_2022-05-01.json.gz"
    check(select_files([ok2, "junk.txt", ok, "AAAAAA_x_00000001_2010-05-20_2014-12-01.json.gz"]) == [ok2, ok], "sorted (c_ before f_), pattern only")
    check(select_files([ok, ok2], [ok]) == [ok] and select_files([ok, ok2], []) == [] and select_files([ok, ok2], [ok2, "junk"]) == [ok2], "only the names that exist in the other directory")
    lab = render([], [], now="2026-10-13 00:00", label="static twin", source="documents logs/t485_hist/static").splitlines()
    check(lab[0] == "T-594: HANGS BY GEOMETRY - static twin (scripts/t594_geometry_hangs.py, 2026-10-13 00:00)" and "; static twin" in lab[1] and "documents logs/t485_hist/static (в gitignore)" in lab[1], lab[:2])
    plain = render([], [], now="2026-10-13 00:00").splitlines()
    check(plain[0] == "T-594: HANGS BY GEOMETRY (scripts/t594_geometry_hangs.py, 2026-10-13 00:00)" and "documents logs/t485_hist/pool (в gitignore)" in plain[1] and "; static twin" not in plain[1], plain[:2])
    pa = build_parser().parse_args(["--report", "--dir", "d", "--out", "o", "--only-from", "p", "--label", "x y"])
    check((pa.dir, pa.out, pa.only_from, pa.label) == ("d", "o", "p", "x y") and build_parser().parse_args(["--report"]).dir is None and build_parser().parse_args(["--report"]).label == "", pa)
    check(build_parser().parse_args(["--report", "--write"]).write and not build_parser().parse_args(["--report"]).write, "parser")
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "help")
    check("usage:" in buf.getvalue(), "help text")
    print("t594_geometry_hangs self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T594_geometry_hangs.txt (or --out)")
    ap.add_argument("--dir", default=None, help="the document directory (default logs/t485_hist/pool); the static twin of T-596 lives in logs/t485_hist/static")
    ap.add_argument("--out", default=None, help="the report file (default docs/reports/T594_geometry_hangs.txt)")
    ap.add_argument("--only-from", default=None, help="keep only the documents that also exist in this directory (the same candidates on the same windows)")
    ap.add_argument("--label", default="", help="a words-only label for the title and the provenance profile, e.g. 'static twin'")
    return ap


def real_base_of():
    import t514_lever_tournament as K
    champ = {}

    def base_of(sym):
        if sym not in champ:
            champ[sym] = K.champion_card_config(sym)
        return champ[sym]
    return base_of


def real_tier_fn():
    """The tier formulas of scripts/t594_tiers.py when the module exists (None before it is written and verified against the engine)."""
    try:
        import t594_tiers as T
    except ImportError:
        return None
    return lambda cfg, side: (T.effective_take_pips(cfg, side, cfg.get("max_open_orders_base_" + side) or POOL_CEIL), T.ladder_width_pips(cfg, side, cfg.get("max_open_orders_base_" + side) or POOL_CEIL))


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        try:
            import psutil
            psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)               # the engine runs beside this reader: do not take the disk from it
        except Exception:
            pass
        src = os.path.abspath(a.dir) if a.dir else POOL
        files = select_files(os.listdir(src), os.listdir(os.path.abspath(a.only_from)) if a.only_from else None)
        st = {}
        rows, expo = load_rows(files, src, real_base_of(), stats=st, tier_fn=real_tier_fn())
        txt = render(rows, expo, n_docs=st["docs"], label=a.label, source="documents %s" % os.path.relpath(src, ROOT).replace("\\", "/"))
        print(txt)
        if a.write:
            out = os.path.abspath(a.out) if a.out else OUT
            with io.open(out, "w", encoding="utf-8", newline="") as f:
                f.write(txt)
            print("written:", os.path.relpath(out, ROOT))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
