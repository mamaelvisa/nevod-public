#!/usr/bin/env python3
"""T-599 W3: SPLIT EVERY BOTH-SIDES LEVER ARM BY SIDE, from the run documents that already exist (no machine time).

WHY (17.10.2026, the T-599 'shapes' lens R1).  Every arm of the hang program (T-434 lot shapes, T-594 ceilings, T-595 take x0.7 / step x1.3, the age closes) patches BOTH sides of a
leg by one rule, while hangs are side events: T-434.2's whole lt7 gain is one GBPCAD buy basket; hangs are 97 buy against 69 sell; the floor follows the accumulated lot of the TIED side.
A run document of the history pool keeps the PER-SIDE hourly curves and the raw cycles with their direction, and the two sides of a single-leg run are separate engines (the engine lens:
no state of one side is read by the other, the account is the only meeting point), so the leg 'the arm on the buy side + the twin on the sell side' can be BUILT from two documents that
exist, and scored with the very machinery that scored the arm (scripts/t594_lever_paired.compare).  Both one-side legs are reported for every arm; no side is selected, so no ranking
pre-check is called.  What this is NOT: a measurement.  It is exact only while the two sides do not couple in a single-leg run (shared volatility / spread cooldowns are the place to look);
the judged check (one real per-side run per arm family, which must equal the recombination unit for unit) is the next step and is NOT done here.

    python -X utf8 scripts/t599_side_split.py --family lot --legs GBPCHF,GBPCAD,GBPNZD
    python -X utf8 scripts/t599_side_split.py --family lever --legs EURCAD,USDJPY --write docs/reports/T599_side_split_lever.txt
    python -X utf8 scripts/t599_side_split.py --self-test

The document passed to the scorer for the arm 'X on the buy side only' is the twin with: the buy side's curves (sides['long']) and cycles (direction 1) of the ARM, the sell side's of the TWIN;
config_patch = the twin's patch plus the arm's keys of the buy side; the summed 'leg' is dropped (the scorer rebuilds the leg from the sides).  The variant 'both' is the arm itself and
must score exactly like the plain comparison: the script checks that unit for unit before it prints a number.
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
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SIDES = ("buy", "sell")
SIDE_KEY = {"buy": "long", "sell": "short"}
DIRECTION = {"buy": 1, "sell": -1}
ONE_SIDE_SHARE = 0.90                     # a side 'carries' a unit's effect when it holds at least this share of the change
MIN_EFFECT_DAYS = 30.0                    # units whose days beyond day 180 move by less than this are 'quiet' for the attribution
F_SCALES = (0.58, 1.0, 1.41)              # the adaptive layer multiplies the factor by 1/sqrt(vol ratio), the ratio being clamped to 0.5..3: a lot arm is LIVE on a side when the ladders differ at any of these
BOOKS = ("lab", "alfa", "robo")           # the lab view (leverage 500, margin additive) and the two live books of scripts/t508_floor_levers.py BOOK
ARITH_K = (1.25, 2.0)                     # C1: the excursion at which the deep floating loss is read, in units of the twin's reach
TIE_PURE = 0.02                           # the pure 2 percent band; the project band is max(2 percent of the larger ratio, 0.005) (t514_lever_tournament.verdict)


def side_of_cycle(c):
    return "buy" if c.get("direction") == 1 else "sell"


def side_patch(patch, side):
    """The keys of a config patch that belong to one side (suffix _buy / _sell)."""
    return dict((k, v) for k, v in (patch or {}).items() if k.endswith("_" + side))


def lot_ladder(cfg, side, f_scale=1.0):
    """The lots of the knees 1..N of one side as the engine rounds them: floor(x*100 + 0.5)/100 of min(base * M(n), cap * base) from knee 2 (cap 0 = no cap), the factor times `f_scale` clamped to 1..3."""
    from python_bridge.lot_tiers import LotTierSettings, cumulative_lot_multiplier
    g = lambda k, d=0: cfg.get("%s_%s" % (k, side), d)
    n = int(g("max_open_orders_base", 15) or 15)
    base = float(g("lots_base", 0.01) or 0.01)
    cap = float(g("max_lot_base", 0.0) or 0.0)
    f = min(3.0, max(1.0, float(g("multi_lots_factor_base", 1.4) or 1.0) * f_scale))
    st = LotTierSettings(multi_lots_level1=int(g("mult_start_base", 3) or 0), multi_lots_factor=f, multi_lots_level2=int(g("multi_lots_level2_start_base", 0) or 0),
                         multi_lots_level2_corr=float(g("multi_lots_level2_corr_base", 0.0) or 0.0), multi_lots_level3=int(g("multi_lots_level3_base", 0) or 0),
                         multi_lots_level3_corr=float(g("multi_lots_level3_corr_base", 0.0) or 0.0), mult4=int(g("mult4_base", 0) or 0), mult4_add=float(g("mult4_add_base", 0.0) or 0.0),
                         mult_stop=int(g("mult_stop_base", 0) or 0))
    out = [int(base * 100 + 0.5) / 100.0]
    for k in range(2, n + 1):
        x = base * cumulative_lot_multiplier(st, k)
        if cap > 0:
            x = min(x, cap * base)
        out.append(int(x * 100 + 0.5) / 100.0)
    return tuple(out)


def side_live(base_cfg, twin_patch, arm_patch, side):
    """True when the arm changes the rounded lot ladder of the side, at any factor of F_SCALES: on a side where it does not (a flat ladder: mult_stop below mult_start; a cap that never binds) the arm is a NO-OP."""
    a, b = dict(base_cfg), dict(base_cfg)
    a.update(twin_patch or {})
    b.update(arm_patch or {})
    return any(lot_ladder(a, side, sc) != lot_ladder(b, side, sc) for sc in F_SCALES)


def step_ladder(cfg, side):
    """s[n] = pips to open knee n (n = 2..N; s[1] = 0), the engine's step formula (round 2 Q-C): tier 1 from grid_level (step + add x (j + 1 - grid_level)), tier 2 and 3 continue from the step of the knee BEFORE their start with their own add (they REPLACE the slope), each tier needs the previous one, grid_stop freezes j."""
    g = lambda k, d=0: int(cfg.get("%s_%s" % (k, side), d) or 0)
    n_max = g("max_open_orders_base", 15) or 15
    gs, gl, gv = g("grid_step_base_pips", 25), g("grid_level_base", 6), g("grid_add_pips_base", 1)
    gl2, a2, gl3, a3, gstop = g("grid_level2_start_base"), g("grid_level2_add_pips_base"), g("grid_level3_base"), g("grid_level3_add_pips_base"), g("grid_stop_base")
    s = {1: 0}
    for n in range(2, n_max + 1):
        j = min(n, gstop) if gstop else n
        if gl3 and gl2 and gl and j >= gl3:
            s[n] = s[gl3 - 1] + (j + 1 - gl3) * a3
        elif gl2 and gl and j >= gl2:
            s[n] = s[gl2 - 1] + (j + 1 - gl2) * a2
        elif gl and j >= gl:
            s[n] = gs + gv * (j + 1 - gl)
        else:
            s[n] = gs
    return s


def arith_side(cfg, side):
    """C1: the accumulated lot S, the lot-weighted entry distance xbar, the reach of the last knee and the required rebound R = reach - xbar (take and costs not added) of one side, from the config alone."""
    lots = lot_ladder(cfg, side, 1.0)
    st = step_ladder(cfg, side)
    reach = [0.0]
    for n in range(2, len(lots) + 1):
        reach.append(reach[-1] + st[n])
    tot = sum(lots)
    xbar = sum(l * r for l, r in zip(lots, reach)) / tot if tot else 0.0
    return {"S": tot, "xbar": xbar, "reach": reach[-1], "R": reach[-1] - xbar}


def arith_unit(base_cfg, twin_patch, arm_patch):
    """{'twin': {side: arith}, 'arm': {side: arith}} for the two configs."""
    out = {}
    for nm, patch in (("twin", twin_patch), ("arm", arm_patch)):
        cfg = dict(base_cfg)
        cfg.update(patch or {})
        out[nm] = dict((sd, arith_side(cfg, sd)) for sd in SIDES)
    return out


def arith_prediction(ar):
    """The analytic ratios of one unit: the deep floating loss of the arm over the twin's at k x the twin's reach (max over the sides), for k in ARITH_K, and the required-rebound ratio of the side whose TWIN rebound is larger."""
    t, a = ar["twin"], ar["arm"]
    floors = {}
    for k in ARITH_K:
        lt = max(t[sd]["S"] * (k * t[sd]["reach"] - t[sd]["xbar"]) for sd in SIDES)
        la = max(a[sd]["S"] * (k * t[sd]["reach"] - a[sd]["xbar"]) for sd in SIDES)
        floors[k] = la / lt if lt else None
    sd = max(SIDES, key=lambda x: t[x]["R"])
    return {"floor": floors, "rebound": (a[sd]["R"] / t[sd]["R"]) if t[sd]["R"] else None}


def rank_avg(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return r


def spearman(a, b):
    """Rank correlation with average ranks; None for fewer than three pairs or a constant series."""
    if len(a) != len(b) or len(a) < 3:
        return None
    ra, rb = rank_avg(a), rank_avg(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num / den if den else None


def c1_rows(units, arm):
    """C1 per arm over the units that carry an analytic prediction: Spearman and sign agreement of (measured days ratio, analytic rebound ratio) on units whose twin has >= 180 days beyond day 180 in total, and of (measured floor ratio, analytic deep-floor ratio) at each k; plus the medians."""
    U = [u for u in units if u["arm"] == arm and (u["m_low"].get("arith") is not None)]
    out = {"n": len(U)}
    days = [(u["stuck"][0] / u["stuck"][1], arith_prediction(u["m_low"]["arith"])["rebound"]) for u in U if u["stuck"][1] >= 180.0]
    days = [(m, a) for m, a in days if a is not None]
    out["days_n"] = len(days)
    out["days_rho"] = spearman([m for m, _a in days], [a for _m, a in days])
    out["days_sign"] = (sum(1 for m, a in days if (m - 1.0) * (a - 1.0) > 0) / float(len(days))) if days else None
    out["days_med"] = (_med([m for m, _a in days]), _med([a for _m, a in days]))
    for k in ARITH_K:
        fl = [(u["floor_ratio"], arith_prediction(u["m_low"]["arith"])["floor"][k]) for u in U if u["floor_ratio"] is not None]
        fl = [(m, a) for m, a in fl if a is not None]
        out["floor_rho_%s" % k] = spearman([m for m, _a in fl], [a for _m, a in fl])
        out["floor_sign_%s" % k] = (sum(1 for m, a in fl if (m - 1.0) * (a - 1.0) > 0) / float(len(fl))) if fl else None
        out["floor_med_%s" % k] = (_med([m for m, _a in fl]), _med([a for _m, a in fl]))
    return out


def recombine(twin, arm, take, base_cfg=None):
    """The run document of 'the arm on the sides in `take`, the twin on the others'.  Refuses documents that do not share a window and an hourly grid.  With a base config the result carries `live`: per side, whether the ARM (whole) changes the lot ladder of that side."""
    take = tuple(take)
    if not take or any(s not in SIDES for s in take):
        raise ValueError("take must be a non-empty subset of %r, got %r" % (SIDES, take))
    for nm, d in (("twin", twin), ("arm", arm)):
        if not d.get("sides") or "long" not in d["sides"] or "short" not in d["sides"]:
            raise ValueError("the %s document has no per-side curves" % nm)
    if list(twin.get("window") or []) != list(arm.get("window") or []):
        raise ValueError("windows differ: twin %r, arm %r" % (twin.get("window"), arm.get("window")))
    for s in SIDES:
        if list(twin["sides"][SIDE_KEY[s]]["hour_epoch"]) != list(arm["sides"][SIDE_KEY[s]]["hour_epoch"]):
            raise ValueError("the hourly grids of the %s side differ between the twin and the arm" % s)
    out = dict(twin)
    out["sides"] = dict((SIDE_KEY[s], (arm if s in take else twin)["sides"][SIDE_KEY[s]]) for s in SIDES)
    out["cycles_raw"] = [c for s in SIDES for c in (arm if s in take else twin)["cycles_raw"] if side_of_cycle(c) == s]
    patch = dict(twin.get("config_patch") or {})
    for s in take:
        patch.update(side_patch(arm.get("config_patch"), s))
    out["config_patch"] = patch
    out["arm"] = "%s[%s]" % (arm.get("arm"), "+".join(take))
    if base_cfg is not None:
        out["live"] = dict((sd, side_live(base_cfg, twin.get("config_patch"), arm.get("config_patch"), sd)) for sd in SIDES)
        out["arith"] = arith_unit(base_cfg, twin.get("config_patch"), arm.get("config_patch"))
    out.pop("leg", None)                      # the summed leg of the twin would be stale: the scorer rebuilds the leg from the sides
    out.pop("leg_min", None)
    return out


def parse_name(path):
    """(symbol, tag, hex, window) of a pool document SYMBOL_TAG_HEX_FROM_TO.json.gz, else None."""
    base = os.path.basename(path)
    if not base.endswith(".json.gz"):
        return None
    parts = base[:-len(".json.gz")].split("_")
    if len(parts) != 5:
        return None
    return parts[0], parts[1], parts[2], parts[3] + "_" + parts[4]


def twin_path(path, info, exists=os.path.exists):
    """The ceiling-15 twin p15_<hex> of an arm document, else its f_<hex> parent, in the same directory (the base of t594_lever_paired.compare)."""
    sym, _tag, hx, win = info
    d = os.path.dirname(path)
    t = os.path.join(d, "%s_p15_%s_%s.json.gz" % (sym, hx, win))
    return t if exists(t) else os.path.join(d, "%s_f_%s_%s.json.gz" % (sym, hx, win))


class Loader:
    """Loads pool documents; twins and parents (documents that are not an arm) are kept, because every arm of a candidate needs the same twin: 64 of them at most, oldest dropped first."""

    def __init__(self, load=None, keep=64):
        self.load = load or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
        self.keep = keep
        self.cache, self.order, self.loads = {}, [], 0

    def get(self, path, remember):
        if path in self.cache:
            return self.cache[path]
        self.loads += 1
        doc = self.load(path)
        if remember:
            self.cache[path] = doc
            self.order.append(path)
            if len(self.order) > self.keep:
                self.cache.pop(self.order.pop(0), None)
        return doc


def make_reader(take, arm_tags, loader=None, exists=os.path.exists, base_of=None):
    """A reader for t594_lever_paired.compare: the arm documents come back recombined (take = the sides taken from the arm; None = as they are), everything else as it is."""
    loader = loader or Loader()

    def reader(path):
        info = parse_name(path)
        is_arm = info is not None and info[1] in arm_tags
        doc = loader.get(path, remember=not is_arm)
        if not is_arm or take is None:
            return doc
        return recombine(loader.get(twin_path(path, info, exists), remember=True), doc, take, base_of(info[0]) if base_of else None)
    return reader


def truncate_candidates(c, n):
    """The candidate file of a family cut to the arms of its first `n` parents (in the order of the file); 'champion' stays when it is there.  For a mini-run."""
    names = [x for x in c["chosen"] if x != "champion"]
    parents = []
    for x in names:
        par = c["parent_of"][x]
        if par not in parents:
            parents.append(par)
    keep_par = set(parents[:n])
    keep = [x for x in names if c["parent_of"][x] in keep_par]
    out = dict(c)
    out["chosen"] = (["champion"] if "champion" in c["chosen"] else []) + keep
    out["patch"] = dict((k, v) for k, v in c["patch"].items() if k in keep or k in keep_par or k == "champion")
    out["arm_of"] = dict((k, v) for k, v in c["arm_of"].items() if k in keep)
    out["parent_of"] = dict((k, v) for k, v in c["parent_of"].items() if k in keep)
    return out


def unit_key(u):
    return (u["sym"], u["era"], u["name"])


def _d(u, i):
    """days beyond day 180: arm (i = 0) or base (i = 1)."""
    return u["stuck"][i]


def check_both(plain, both):
    """The variant 'both' must score exactly like the plain comparison, unit for unit.  [] when it does, else the first disagreements."""
    pk = dict((unit_key(u), u) for u in plain)
    bad = []
    if sorted(pk) != sorted(unit_key(u) for u in both):
        return ["the unit sets differ: %d plain, %d recombined" % (len(plain), len(both))]
    for u in both:
        p = pk[unit_key(u)]
        for what, a, b in (("days beyond 180", p["stuck"], u["stuck"]), ("baskets >= 365", (p["low"]["n365"], p["par"]["n365"]), (u["low"]["n365"], u["par"]["n365"])),
                           ("income", (p["m_low"]["income"], p["m_par"]["income"]), (u["m_low"]["income"], u["m_par"]["income"])),
                           ("floor", (p["m_low"]["floor"], p["m_par"]["floor"]), (u["m_low"]["floor"], u["m_par"]["floor"])), ("verdict", p["verdict"], u["verdict"])):
            same = (a == b) if isinstance(a, str) else all(abs(x - y) <= 1e-9 * max(1.0, abs(x)) for x, y in zip(a, b))
            if not same:
                bad.append("%s %s %s: %s plain %r, recombined %r" % (u["sym"], u["era"], u["name"], what, a, b))
                break
    return bad[:5]


def additivity_gap(both, buy, sell):
    """The largest relative gap of the identity  income(both) - income(twin) = [income(buy) - income(twin)] + [income(sell) - income(twin)]  over the units (closed profits and the end mark add over the sides)."""
    bk, sk = dict((unit_key(u), u) for u in buy), dict((unit_key(u), u) for u in sell)
    worst = 0.0
    for u in both:
        b, s = bk.get(unit_key(u)), sk.get(unit_key(u))
        if b is None or s is None:
            continue
        base = u["m_par"]["income"]
        lhs = u["m_low"]["income"] - base
        rhs = (b["m_low"]["income"] - base) + (s["m_low"]["income"] - base)
        worst = max(worst, abs(lhs - rhs) / max(1.0, abs(lhs), abs(rhs)))
    return worst


def _med(v):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def pure_verdict(r_base, r_arm, tie=TIE_PURE):
    """win / loss / tie of the arm's yearly ratio against the base's with a PURE relative band (the project band adds a floor of 0.005 on the tolerance, t514 verdict); None for a missing or NaN ratio."""
    if r_base is None or r_arm is None or r_base != r_base or r_arm != r_arm:
        return None
    tol = tie * max(abs(r_base), abs(r_arm))
    return "win" if r_arm - r_base > tol else "loss" if r_base - r_arm > tol else "tie"


def make_metric(real_metric, t8):
    """A metric for t594_lever_paired.compare that scores the document in the lab view AND in every book of BOOKS (t508 BOOK is a module switch), and carries the document's `live` flags."""
    memo = {}

    def metric(doc, era):
        arm = doc.get("arm")
        if arm is None:
            return score(doc, era)                         # a document without a label is never remembered
        key = (doc.get("symbol"), arm, tuple(doc.get("window") or ()), era)
        if key not in memo:                                # a twin serves every arm of its candidate: one scoring, not sixteen
            memo[key] = score(doc, era)
        return memo[key]

    def score(doc, era):
        out = {}
        for b in BOOKS:
            t8.BOOK = None if b == "lab" else b
            try:
                out[b] = real_metric(doc, era)
            finally:
                t8.BOOK = None
        m = dict(out["lab"])
        m["books"] = out
        m["live"] = doc.get("live")
        m["arith"] = doc.get("arith")
        return m
    return metric


def book_unit(u, book, tie_verdict):
    """The unit as it reads in a book: the metrics, the verdict (base first, as compare() calls it) and the floor ratio of that book."""
    ml, mb = u["m_low"]["books"][book], u["m_par"]["books"][book]
    return dict(u, m_low=ml, m_par=mb, verdict=tie_verdict(mb["yearly"], ml["yearly"]), floor_ratio=(ml["floor"] / float(mb["floor"])) if mb["floor"] else None)


def stratum(u):
    """both / buy / sell / none: the sides on which the arm changes the lot ladder (a unit without `live` is counted as both)."""
    lv = (u.get("m_low") or {}).get("live")
    if lv is None:
        return "both"
    return "both" if lv.get("buy") and lv.get("sell") else "buy" if lv.get("buy") else "sell" if lv.get("sell") else "none"


def only_stratum(units, which):
    return [u for u in units if stratum(u) == which]


def strata_counts(units, arm):
    U = [u for u in units if u["arm"] == arm]
    return dict((k, sum(1 for u in U if stratum(u) == k)) for k in ("both", "buy", "sell", "none"))


def single_live_check(both, buy, sell):
    """On units where only ONE side is live the variant that takes the arm on the DEAD side must equal the twin and the variant that takes it on the live side must equal 'both' (days and income).  Returns (checked, failures)."""
    bk, sk = dict((unit_key(u), u) for u in buy), dict((unit_key(u), u) for u in sell)
    checked, bad = 0, []
    for u in both:
        st = stratum(u)
        if st not in ("buy", "sell"):
            continue
        live_v, dead_v = (bk.get(unit_key(u)), sk.get(unit_key(u))) if st == "buy" else (sk.get(unit_key(u)), bk.get(unit_key(u)))
        if live_v is None or dead_v is None:
            continue
        checked += 1
        ok_live = abs(_d(live_v, 0) - _d(u, 0)) < 1e-6 and abs(live_v["m_low"]["income"] - u["m_low"]["income"]) <= 1e-6 * max(1.0, abs(u["m_low"]["income"]))
        ok_dead = abs(_d(dead_v, 0) - _d(dead_v, 1)) < 1e-6 and abs(dead_v["m_low"]["income"] - dead_v["m_par"]["income"]) <= 1e-6 * max(1.0, abs(dead_v["m_par"]["income"]))
        if not (ok_live and ok_dead):
            bad.append("%s %s %s (only %s live): live-side variant == both: %s, dead-side variant == twin: %s" % (u["sym"], u["era"], u["name"], st, ok_live, ok_dead))
    return checked, bad[:5]


def variant_row(units, arm):
    U = [u for u in units if u["arm"] == arm]
    if not U:
        return None
    return {"n": len(U), "days_base": sum(_d(u, 1) for u in U), "days_arm": sum(_d(u, 0) for u in U), "n365_base": sum(u["par"]["n365"] for u in U), "n365_arm": sum(u["low"]["n365"] for u in U),
            "won": sum(1 for u in U if u["verdict"] == "win"), "lost": sum(1 for u in U if u["verdict"] == "loss"), "tied": sum(1 for u in U if u["verdict"] == "tie"),
            "won2": sum(1 for u in U if pure_verdict(u["m_par"]["yearly"], u["m_low"]["yearly"]) == "win"), "lost2": sum(1 for u in U if pure_verdict(u["m_par"]["yearly"], u["m_low"]["yearly"]) == "loss"),
            "tied2": sum(1 for u in U if pure_verdict(u["m_par"]["yearly"], u["m_low"]["yearly"]) == "tie"),
            "d_income": sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U), "d_closed": sum(u["m_low"]["closed"] - u["m_par"]["closed"] for u in U),
            "d_mark": sum(u["m_low"]["terminal"] - u["m_par"]["terminal"] for u in U), "floor_x": _med([u["floor_ratio"] for u in U]), "trades_x": _med([u["trades_ratio"] for u in U])}


def attribution(both, buy, sell, arm):
    """Per arm: how the change of days beyond day 180 splits over the sides.  A unit is 'quiet' when the days move by less than MIN_EFFECT_DAYS; else its effect is carried by the buy side, the sell side (>= ONE_SIDE_SHARE
    of the summed one-side changes), or both.  And which one-side leg's piggy floor is closer to the both-sides floor (the floor follows ...)."""
    bk, sk = dict((unit_key(u), u) for u in buy), dict((unit_key(u), u) for u in sell)
    out = {"units": 0, "quiet": 0, "buy": 0, "sell": 0, "split": 0, "floor_buy": 0, "floor_sell": 0, "floor_same": 0, "d_buy": 0.0, "d_sell": 0.0, "top": []}
    for u in both:
        if u["arm"] != arm:
            continue
        b, s = bk.get(unit_key(u)), sk.get(unit_key(u))
        if b is None or s is None:
            continue
        out["units"] += 1
        db, ds = _d(b, 0) - _d(b, 1), _d(s, 0) - _d(s, 1)
        out["d_buy"] += db
        out["d_sell"] += ds
        tot = db + ds
        if abs(db) + abs(ds) < MIN_EFFECT_DAYS:
            out["quiet"] += 1
        else:
            den = abs(db) + abs(ds)
            if abs(db) / den >= ONE_SIDE_SHARE:
                out["buy"] += 1
            elif abs(ds) / den >= ONE_SIDE_SHARE:
                out["sell"] += 1
            else:
                out["split"] += 1
            out["top"].append((abs(tot), unit_key(u), db, ds))
        fb, fs, fa = b["m_low"]["floor"], s["m_low"]["floor"], u["m_low"]["floor"]
        gb, gs = abs(fb - fa), abs(fs - fa)
        if abs(gb - gs) <= 1e-9 * max(1.0, fa):
            out["floor_same"] += 1
        elif gb < gs:
            out["floor_buy"] += 1
        else:
            out["floor_sell"] += 1
    out["top"].sort(reverse=True)
    out["top"] = out["top"][:5]
    return out


def c1_lines(arms, c1):
    L = ["C1: CONFIG ARITHMETIC AGAINST THE MEASURED (both-live units; the analytic numbers come from the two configs alone: lots with the engine's rounding, the step formula, S = accumulated lot, xbar = lot-weighted entry distance, R = reach - xbar):"]
    for arm in arms:
        r = c1.get(arm)
        if not r or not r["n"]:
            continue

        def f(x, fmt="%.2f"):
            return (fmt % x) if x is not None else "-"
        L.append("  %-4s n %3d | hang days (n %3d): Spearman(measured days ratio, analytic rebound ratio) %s, same side of 1 in %s, medians measured %s analytic %s" % (
            arm, r["n"], r["days_n"], f(r["days_rho"]), f(r["days_sign"]), f(r["days_med"][0]), f(r["days_med"][1])))
        for k in ARITH_K:
            L.append("        floor at %.2f x reach: Spearman(measured floor ratio, analytic) %s, same side of 1 in %s, medians measured %s analytic %s" % (
                k, f(r["floor_rho_%s" % k]), f(r["floor_sign_%s" % k]), f(r["floor_med_%s" % k][0]), f(r["floor_med_%s" % k][1])))
    return L


def render(arms, rows, attr, gap, title, strata=None, book_rows=None, live_check=None, c1=None):
    L = [title]
    L.append("variants: both = the arm as run | buy = the arm's buy side + the twin's sell side | sell = the arm's sell side + the twin's buy side (documents recombined, not re-run)")
    if strata:
        L.append("STRATA (units whose lot ladder the arm changes on: both sides LIVE | only buy | only sell | neither = a no-op unit, counted out); every table below is the BOTH-LIVE stratum unless it says otherwise:")
        for arm in arms:
            c = strata.get(arm)
            if c:
                L.append("  %-4s both %d | only buy %d | only sell %d | none %d" % (arm, c["both"], c["buy"], c["sell"], c["none"]))
    L.append("arm  variant | units | days beyond day 180: twin -> variant | baskets >= 365 d: twin -> variant | yearly ratio won / lost / tied (project band | pure 2 percent) | d income = closed + end mark | median floor x | median trades x")
    for arm in arms:
        for v in ("both", "buy", "sell"):
            r = rows.get((arm, v))
            if r is None:
                continue
            red = ("%+.0f%%" % (100.0 * (r["days_arm"] - r["days_base"]) / r["days_base"])) if r["days_base"] else "-"
            L.append("%-4s %-7s | %5d | %9.0f -> %-9.0f %5s | %6d -> %-6d | %4d / %-4d / %-4d | %4d / %-4d / %-4d | %12.0f = %.0f + %.0f | %s | %s" % (
                arm, v, r["n"], r["days_base"], r["days_arm"], red, r["n365_base"], r["n365_arm"], r["won"], r["lost"], r["tied"], r["won2"], r["lost2"], r["tied2"], r["d_income"], r["d_closed"], r["d_mark"],
                ("x%.2f" % r["floor_x"]) if r["floor_x"] is not None else "-", ("x%.2f" % r["trades_x"]) if r["trades_x"] is not None else "-"))
    L.append("")
    L.append("WHERE THE EFFECT SITS (days beyond day 180; a unit is quiet when the two one-side changes together move less than %d days; a side carries a unit at >= %.0f%% of the summed absolute change):" % (MIN_EFFECT_DAYS, 100 * ONE_SIDE_SHARE))
    for arm in arms:
        a = attr.get(arm)
        if not a or not a["units"]:
            continue
        L.append("  %-4s units %d: quiet %d | carried by BUY %d | carried by SELL %d | split %d | sum of change buy %+.0f days, sell %+.0f days | the piggy floor of the both-sides leg is closer to the BUY-only leg in %d units, to the SELL-only leg in %d, equal in %d" % (
            arm, a["units"], a["quiet"], a["buy"], a["sell"], a["split"], a["d_buy"], a["d_sell"], a["floor_buy"], a["floor_sell"], a["floor_same"]))
        for tot, key, db, ds in a["top"]:
            L.append("        largest: %s %s %s  buy %+.0f days, sell %+.0f days" % (key[0], key[1], key[2], db, ds))
    if book_rows:
        L.append("")
        L.append("THE BROKER-BOOK VIEWS of the variant 'both' (the same documents re-scored: alfa = leverage 1:40, stop-out 81 percent, hedge rule X/C 1.0; robo = 1:500, X/C 0.5; t508_floor_levers BOOK) - both-live stratum and all units:")
        for arm in arms:
            for book in ("lab", "alfa", "robo"):
                for scope in ("live", "all"):
                    r = book_rows.get((arm, book, scope))
                    if r:
                        L.append("  %-4s %-5s %-4s | units %3d | yearly ratio won / lost / tied (project band) %3d / %-3d / %-3d | median floor x %s | d income %12.0f" % (
                            arm, book, scope, r["n"], r["won"], r["lost"], r["tied"], ("%.2f" % r["floor_x"]) if r["floor_x"] is not None else "-", r["d_income"]))
    if c1:
        L.append("")
        L.extend(c1_lines(arms, c1))
    L.append("")
    if live_check is not None:
        L.append("INSTRUMENT CHECK ON ONE-LIVE-SIDE UNITS: %d units checked; the variant that takes the arm on the dead side equals the twin and the one that takes it on the live side equals 'both': %s" % (
            live_check[0], "all agree" if not live_check[1] else "FAILURES " + " ; ".join(live_check[1])))
    L.append("INSTRUMENT CHECKS: the variant 'both' scores like the plain comparison unit for unit; income adds over the sides (largest relative gap of the identity %.2e)." % gap)
    L.append("NOT A MEASUREMENT of one-side runs: exact only while the two sides do not couple in a single-leg run; the judged check (a real per-side run must equal the recombination) is open.")
    return L


def run_split(family, syms, eras, log=print, max_cands=None):
    """(rows, attr, gap, arms, missing, problems, strata, book_rows, live_check): the three variants scored with t594_lever_paired.compare, every document in every book of BOOKS."""
    import t508_floor_levers as T8
    import t594_age_report as AR
    import t594_geometry_hangs as G
    import t594_lever_paired as L
    L.use_family(family)
    arms = tuple(L.ARMS)
    tags = set(L.TAG[a] for a in arms)
    loader = Loader()
    base_of = G.real_base_of()
    metric = make_metric(L.real_metric, T8)
    store = None
    if max_cands:
        import tempfile
        store = tempfile.mkdtemp(prefix="t599_split_store_")
        for sym in syms:
            with io.open(L.levp_file(sym), encoding="utf-8") as fh:
                cand = json.load(fh)
            with io.open(L.levp_file(sym, store), "w", encoding="utf-8") as fh:
                json.dump(truncate_candidates(cand, max_cands), fh)
    plain, missing = L.compare(syms, eras, reader=make_reader(None, tags, loader), metric=metric, base_of=base_of, store=store, log=log)
    units = {}
    for name, take in (("both", SIDES), ("buy", ("buy",)), ("sell", ("sell",))):
        units[name], _m = L.compare(syms, eras, reader=make_reader(take, tags, loader, base_of=base_of), metric=metric, base_of=base_of, store=store, log=log)
    problems = check_both(plain, units["both"])
    gap = additivity_gap(units["both"], units["buy"], units["sell"])
    live_keys = dict((unit_key(u), stratum(u)) for u in units["both"])
    by_variant = dict((v, [u for u in us if live_keys.get(unit_key(u)) == "both"]) for v, us in units.items())
    rows = dict(((a, v), variant_row(by_variant[v], a)) for a in arms for v in units)
    attr = dict((a, attribution(by_variant["both"], by_variant["buy"], by_variant["sell"], a)) for a in arms)
    strata = dict((a, strata_counts(units["both"], a)) for a in arms)
    book_rows = {}
    for a in arms:
        for book in BOOKS:
            allu = [book_unit(u, book, AR.tie_verdict) for u in units["both"]]
            book_rows[(a, book, "all")] = variant_row(allu, a)
            book_rows[(a, book, "live")] = variant_row([u for u in allu if live_keys.get(unit_key(u)) == "both"], a)
    live_check = single_live_check(units["both"], units["buy"], units["sell"])
    c1 = dict((a, c1_rows(by_variant["both"], a)) for a in arms)
    return rows, attr, gap, arms, missing, problems, strata, book_rows, live_check, c1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 2)[0])
    ap.add_argument("--family", default="lot", choices=("lot", "lever"))
    ap.add_argument("--legs", default="")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--max-cands", type=int, default=0, help="a mini-run: only the first N candidates (parents) of each pair")
    ap.add_argument("--write", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.legs:
        ap.error("--legs SYM[,SYM] is required")
    syms = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    rows, attr, gap, arms, missing, problems, strata, book_rows, live_check, c1 = run_split(a.family, syms, tuple(e for e in a.eras.split(",") if e), max_cands=a.max_cands or None)
    if problems:
        print("INSTRUMENT CHECK FAILED: the variant 'both' does not score like the plain comparison:")
        for p in problems:
            print("  -", p)
        return 2
    title = "T-599 W3: SIDE SPLIT of the %s arms on %s (%d unit documents missing)" % (a.family, ",".join(syms), len(missing))
    lines = render(arms, rows, attr, gap, title, strata, book_rows, live_check, c1)
    print("\n".join(lines))
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(title + "\nПРОИСХОЖДЕНИЕ: scripts/t599_side_split.py --family %s --legs %s (documents of logs/t485_hist/pool recombined by side, no run)\n" % (a.family, ",".join(syms)) + "\n".join(lines[1:]) + "\n")
        print("written", a.write)
    return 0


def self_test():
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def raises(fn, msg, contains=""):
        try:
            fn()
        except ValueError as e:
            if contains not in str(e):
                bad.append("%s (wrong message: %s)" % (msg, e))
            return
        except Exception as e:
            bad.append("%s (raised %s)" % (msg, type(e).__name__))
            return
        bad.append(msg)

    def side(tag, n=4):
        return {"hour_epoch": [100 + i for i in range(n)], "floating_close": [tag * 10.0 + i for i in range(n)], "floating_min": [tag + i for i in range(n)], "margin_close": [tag * 100.0 + i for i in range(n)]}

    def cyc(direction, tag, n=2):
        return [{"direction": direction, "levels": 3, "open_time": "2012-01-0%d" % (i + 1), "close_time": "2012-02-0%d" % (i + 1), "lifetime_hours": 24.0 * 30, "profit": tag + i, "closed": True} for i in range(n)]
    twin = {"symbol": "XXX", "window": ["2010-05-20", "2014-12-01"], "arm": "p15_a", "config_patch": {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 21},
            "sides": {"long": side(1), "short": side(2)}, "cycles_raw": cyc(1, 1.0) + cyc(-1, 2.0), "leg": {"hours": [], "cycles": []}, "leg_min": {"hours": []}, "stop_out": {"outcome": {}}}
    arm = {"symbol": "XXX", "window": ["2010-05-20", "2014-12-01"], "arm": "lt7_a", "config_patch": {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 21, "max_lot_base_buy": 8, "max_lot_base_sell": 9, "buy_bias_sell": 5},
           "sides": {"long": side(3), "short": side(4)}, "cycles_raw": cyc(1, 3.0) + cyc(-1, 4.0), "leg": {"hours": [], "cycles": []}, "leg_min": {"hours": []}}
    rb = recombine(twin, arm, ("buy",))
    check(rb["sides"]["long"] is arm["sides"]["long"] and rb["sides"]["short"] is twin["sides"]["short"], "buy = the arm's long curves and the twin's short curves")
    check([c["profit"] for c in rb["cycles_raw"]] == [3.0, 4.0, 2.0, 3.0] and [side_of_cycle(c) for c in rb["cycles_raw"]] == ["buy", "buy", "sell", "sell"], "cycles: the arm's buy cycles then the twin's sell cycles, in the documents' order: %s" % [c["profit"] for c in rb["cycles_raw"]])
    check(rb["config_patch"] == {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 21, "max_lot_base_buy": 8}, "patch = the twin's plus the arm's keys of the buy side only: %s" % rb["config_patch"])
    rs = recombine(twin, arm, ("sell",))
    check(rs["sides"]["short"] is arm["sides"]["short"] and rs["sides"]["long"] is twin["sides"]["long"] and rs["config_patch"].get("max_lot_base_sell") == 9 and "max_lot_base_buy" not in rs["config_patch"] and rs["config_patch"].get("buy_bias_sell") == 5 and "buy_bias_sell" not in rb["config_patch"], "sell mirrors buy; a key is a side's by its SUFFIX, not by containing the word")
    check([c["profit"] for c in rs["cycles_raw"]] == [1.0, 2.0, 4.0, 5.0], "sell cycles: the twin's buy cycles then the arm's sell cycles")
    rboth = recombine(twin, arm, SIDES)
    check(rboth["sides"]["long"] is arm["sides"]["long"] and rboth["sides"]["short"] is arm["sides"]["short"] and rboth["cycles_raw"] == arm["cycles_raw"] and rboth["config_patch"] == arm["config_patch"], "both = the arm itself")
    check("leg" not in rb and "leg_min" not in rb and "leg" in twin, "the stale summed leg is dropped from the result, not from the input")
    check(rb["arm"] == "lt7_a[buy]" and rboth["arm"] == "lt7_a[buy+sell]", "the label names the sides taken: %s %s" % (rb["arm"], rboth["arm"]))
    check(rb["stop_out"] is twin["stop_out"], "everything else comes from the twin")
    raises(lambda: recombine(twin, arm, ()), "an empty take is refused", "non-empty")
    raises(lambda: recombine(twin, arm, ("left",)), "an unknown side is refused", "subset")
    raises(lambda: recombine(twin, dict(arm, window=["2015-01-20", "2022-05-01"]), ("buy",)), "different windows are refused", "windows differ")
    arm_bad = dict(arm, sides={"long": dict(side(3), hour_epoch=[100, 101, 102, 999]), "short": side(4)})
    raises(lambda: recombine(twin, arm_bad, ("buy",)), "a different hourly grid is refused", "grids")
    raises(lambda: recombine(twin, dict(arm, sides=None), ("buy",)), "a document without side curves is refused", "per-side")
    check(parse_name("C:/p/GBPCAD_lt7_258380df_2010-05-20_2014-12-01.json.gz") == ("GBPCAD", "lt7", "258380df", "2010-05-20_2014-12-01") and parse_name("x.json") is None and parse_name("A_B_C.json.gz") is None and parse_name("SYM_tag_hex_2010-05-20_2014-12-01.json") is None, "pool file names are parsed; only .json.gz is a pool document")
    info = ("GBPCAD", "lt7", "258380df", "2010-05-20_2014-12-01")
    p15 = os.path.join("D", "GBPCAD_p15_258380df_2010-05-20_2014-12-01.json.gz")
    fpar = os.path.join("D", "GBPCAD_f_258380df_2010-05-20_2014-12-01.json.gz")
    check(twin_path(os.path.join("D", "x.json.gz"), info, exists=lambda p: p == p15) == p15 and twin_path(os.path.join("D", "x.json.gz"), info, exists=lambda p: False) == fpar, "the twin is p15_<hex>, else the f_<hex> parent")
    store = {os.path.join("D", "GBPCAD_lt7_258380df_2010-05-20_2014-12-01.json.gz"): arm, p15: twin}
    ld = Loader(load=lambda p: store[p])
    rd = make_reader(("buy",), {"lt7"}, loader=ld, exists=lambda p: p in store)
    arm_path = os.path.join("D", "GBPCAD_lt7_258380df_2010-05-20_2014-12-01.json.gz")
    got = rd(arm_path)
    check(got["arm"] == "lt7_a[buy]" and rd(p15) is twin, "the reader recombines an arm document and passes a twin through")
    got2 = rd(arm_path)
    check(ld.loads == 3 and got2["arm"] == "lt7_a[buy]", "the twin is loaded once for two reads of the arm (arm 2 + twin 1 = 3 loads): %d" % ld.loads)
    rd_none = make_reader(None, {"lt7"}, loader=ld, exists=lambda p: p in store)
    check(rd_none(arm_path) is arm and rd_none(p15) is twin, "take = None returns every document as it is")
    small = Loader(load=lambda p: {"p": p}, keep=2)
    a1, a2, a3 = small.get("a", True), small.get("b", True), small.get("c", True)
    check(small.get("a", True) is not a1 and small.get("c", True) is a3 and small.loads == 4, "the oldest remembered document is dropped beyond `keep`: loads %d" % small.loads)
    check(small.get("zz", False) is not small.get("zz", False) and "zz" not in small.cache, "a document that is not remembered is loaded again")

    def unit(sym, era, name, arm_, stuck, n365, floor_arm, floor_par, income_arm=10.0, income_par=4.0, verdict="win", y_arm=1.0, y_par=1.0, live=None):
        return {"sym": sym, "era": era, "name": name, "arm": arm_, "stuck": stuck, "low": {"n365": n365[0]}, "par": {"n365": n365[1]}, "verdict": verdict,
                "m_low": {"income": income_arm, "floor": floor_arm, "closed": income_arm - 1.0, "terminal": 1.0, "yearly": y_arm, "live": live},
                "m_par": {"income": income_par, "floor": floor_par, "closed": income_par - 1.0, "terminal": 1.0, "yearly": y_par},
                "floor_ratio": floor_arm / floor_par, "trades_ratio": 1.0}
    both = [unit("A", "early", "lt7_1", "lt7", (100.0, 400.0), (1, 3), 50.0, 100.0), unit("A", "mid", "lt7_2", "lt7", (300.0, 400.0), (1, 1), 90.0, 100.0), unit("A", "mid", "lt7_3", "lt7", (5.0, 12.0), (0, 0), 99.0, 100.0, verdict="tie"),
            unit("B", "mid", "lt7_4", "lt7", (300.0, 500.0), (0, 2), 80.0, 100.0, verdict="loss")]
    buy = [unit("A", "early", "lt7_1", "lt7", (110.0, 400.0), (1, 3), 55.0, 100.0), unit("A", "mid", "lt7_2", "lt7", (400.0, 400.0), (1, 1), 100.0, 100.0), unit("A", "mid", "lt7_3", "lt7", (8.0, 12.0), (0, 0), 99.0, 100.0),
           unit("B", "mid", "lt7_4", "lt7", (400.0, 500.0), (1, 2), 90.0, 100.0)]
    sell = [unit("A", "early", "lt7_1", "lt7", (390.0, 400.0), (3, 3), 99.0, 100.0), unit("A", "mid", "lt7_2", "lt7", (300.0, 400.0), (1, 1), 90.0, 100.0), unit("A", "mid", "lt7_3", "lt7", (9.0, 12.0), (0, 0), 99.0, 100.0),
            unit("B", "mid", "lt7_4", "lt7", (400.0, 500.0), (1, 2), 80.0, 100.0)]
    at = attribution(both, buy, sell, "lt7")
    check(at["units"] == 4 and at["quiet"] == 1, "units counted, the quiet unit recognised: %s" % at)
    check(at["buy"] == 1 and at["sell"] == 1 and at["split"] == 1, "the first unit is carried by the BUY side (-290 against -10), the second by SELL (0 against -100), the fourth is split: %s" % at)
    check(abs(at["d_buy"] - (-290.0 + 0.0 - 4.0 - 100.0)) < 1e-9 and abs(at["d_sell"] - (-10.0 - 100.0 - 3.0 - 100.0)) < 1e-9, "the summed changes per side: %s %s" % (at["d_buy"], at["d_sell"]))
    check(at["floor_buy"] == 1 and at["floor_sell"] == 2 and at["floor_same"] == 1, "the floor follows the side whose one-side leg is closer to the both-sides floor: %s" % at)
    check(at["top"][0][1] == ("A", "early", "lt7_1") and len(at["top"]) == 3, "the largest unit is first, quiet units are not listed: %s" % at["top"])
    check(attribution(both, buy, sell, "zzz")["units"] == 0 and attribution(both, buy[:1], sell[:1], "lt7")["units"] == 1, "an unknown arm has no units; a unit missing from a variant is left out")
    r = variant_row(both, "lt7")
    check(r["n"] == 4 and r["days_base"] == 1312.0 and r["days_arm"] == 705.0 and r["n365_base"] == 6 and r["n365_arm"] == 2 and (r["won"], r["lost"], r["tied"]) == (2, 1, 1) and (r["won2"], r["lost2"], r["tied2"]) == (0, 0, 4), "the variant row: %s" % r)
    check(abs(r["d_income"] - 24.0) < 1e-9 and abs(r["d_closed"] - 24.0) < 1e-9 and abs(r["d_mark"]) < 1e-9 and abs(r["floor_x"] - 0.85) < 1e-12 and r["trades_x"] == 1.0, "income parts and medians: %s" % r)
    check(variant_row(both, "zzz") is None, "an arm with no units has no row")
    check(check_both(both, [dict(u) for u in both]) == [], "identical unit lists agree")
    other = [dict(u) for u in both]
    other[1] = dict(other[1], stuck=(391.0, 400.0))
    check(len(check_both(both, other)) == 1 and "days beyond 180" in check_both(both, other)[0], "a disagreement is named")
    other2 = [dict(u) for u in both]
    other2[2] = dict(other2[2], verdict="win")
    check("verdict" in check_both(both, other2)[0], "a different verdict is a disagreement")
    check("unit sets differ" in check_both(both, both[:3])[0], "different unit sets are named")
    check(additivity_gap(both, buy, sell) >= 0.0, "the gap is a number")
    add_b = [dict(u, m_low=dict(u["m_low"], income=7.0)) for u in buy]
    add_s = [dict(u, m_low=dict(u["m_low"], income=7.0)) for u in sell]
    add_both = [dict(u, m_low=dict(u["m_low"], income=10.0)) for u in both]
    check(additivity_gap(add_both, add_b, add_s) < 1e-12, "income(both)-twin = 6 = (7-4)+(7-4): the identity holds")
    check(additivity_gap(add_both, [dict(u, m_low=dict(u["m_low"], income=9.0)) for u in buy], add_s) > 0.1, "a broken identity shows as a gap")
    multi = [dict(u) for u in both]
    multi[1] = dict(multi[1], stuck=(391.0, 400.0), verdict="loss")
    check(len(check_both(both, multi)) == 1, "one unit with two disagreements gives ONE line, not two: %s" % check_both(both, multi))
    big_both = [unit("A", "early", "lt7_1", "lt7", (1.0, 2.0), (0, 0), 1.0, 1.0, income_arm=1006000.0, income_par=1000000.0)]
    big_buy = [unit("A", "early", "lt7_1", "lt7", (1.0, 2.0), (0, 0), 1.0, 1.0, income_arm=1003000.5, income_par=1000000.0)]
    big_sell = [unit("A", "early", "lt7_1", "lt7", (1.0, 2.0), (0, 0), 1.0, 1.0, income_arm=1003000.0, income_par=1000000.0)]
    check(0.0 < additivity_gap(big_both, big_buy, big_sell) < 1e-3, "the gap is RELATIVE: 0.5 off on 6000 is about 8e-5: %s" % additivity_gap(big_both, big_buy, big_sell))
    check(_med([None, 2.0, 4.0]) == 3.0 and _med([]) is None and _med([None]) is None and _med([5.0, 1.0, 3.0]) == 3.0, "the median skips None, takes the mean of the middle pair, and is None for nothing")

    def mini(db, ds, name="m"):
        b = unit("Z", "mid", name, "lt7", (100.0 + db, 100.0), (0, 0), 1.0, 1.0)
        s_ = unit("Z", "mid", name, "lt7", (100.0 + ds, 100.0), (0, 0), 1.0, 1.0)
        bo = unit("Z", "mid", name, "lt7", (100.0 + db + ds, 100.0), (0, 0), 1.0, 1.0)
        return [bo], [b], [s_]
    check(attribution(*mini(-20.0, -10.0), "lt7")["quiet"] == 0, "30 days of change is not quiet (the limit is 'less than 30')")
    check(attribution(*mini(-20.0, -9.0), "lt7")["quiet"] == 1, "29 days of change is quiet")
    ab = attribution(*mini(-90.0, -10.0), "lt7")
    check(ab["buy"] == 1 and ab["sell"] == 0 and ab["split"] == 0, "a side with exactly 90 percent carries the unit (buy): %s" % ab)
    asl = attribution(*mini(-10.0, -90.0), "lt7")
    check(asl["sell"] == 1 and asl["buy"] == 0, "a side with exactly 90 percent carries the unit (sell): %s" % asl)
    seven = [mini(-100.0, 0.0, "m%d" % i) for i in range(7)]
    a7 = attribution(sum((x[0] for x in seven), []), sum((x[1] for x in seven), []), sum((x[2] for x in seven), []), "lt7")
    check(a7["units"] == 7 and len(a7["top"]) == 5, "the list of the largest units holds five: %d" % len(a7["top"]))
    rows = dict((("lt7", v), variant_row(us, "lt7")) for v, us in (("both", both), ("buy", buy), ("sell", sell)))

    # ---- C1: config arithmetic
    cfg_a = {"lots_base_buy": 0.01, "max_open_orders_base_buy": 3, "mult_start_base_buy": 0, "multi_lots_factor_base_buy": 1.0, "grid_step_base_pips_buy": 25, "grid_level_base_buy": 0}
    ar = arith_side(cfg_a, "buy")
    check(abs(ar["S"] - 0.03) < 1e-12 and abs(ar["xbar"] - 25.0) < 1e-9 and ar["reach"] == 50.0 and abs(ar["R"] - 25.0) < 1e-9, "three flat lots 25 pips apart: S 0.03, xbar 25, reach 50, R 25: %s" % ar)
    cfg_g = {"max_open_orders_base_buy": 5, "grid_step_base_pips_buy": 10, "grid_level_base_buy": 3, "grid_add_pips_base_buy": 2}
    check([step_ladder(cfg_g, "buy")[n] for n in range(2, 6)] == [10, 12, 14, 16], "tier 1 widens by the add per knee from grid_level: %s" % step_ladder(cfg_g, "buy"))
    cfg_g2 = dict(cfg_g, grid_level2_start_base_buy=5, grid_level2_add_pips_base_buy=1)
    check(step_ladder(cfg_g2, "buy")[5] == 15 and step_ladder(cfg_g2, "buy")[4] == 14, "tier 2 continues from the step of the knee before its start with ITS OWN add (it replaces the slope): %s" % step_ladder(cfg_g2, "buy"))
    cfg_g3 = dict(cfg_g, grid_stop_base_buy=4)
    check(step_ladder(cfg_g3, "buy")[5] == 14 and step_ladder(cfg_g3, "buy")[4] == 14, "grid_stop freezes the step at its value at the stop knee: %s" % step_ladder(cfg_g3, "buy"))
    cfg_g4 = dict(cfg_g, grid_level_base_buy=0, grid_level2_start_base_buy=4, grid_level2_add_pips_base_buy=5)
    check(set(step_ladder(cfg_g4, "buy")[n] for n in range(2, 6)) == {10}, "no tier 1 means no tier 2 (each tier needs the one before)")
    cfg_g5 = dict(cfg_g2, grid_level3_base_buy=0, grid_level3_add_pips_base_buy=9)
    check(step_ladder(cfg_g5, "buy") == step_ladder(cfg_g2, "buy"), "tier 3 off (start 0): the add is not read")
    cfg_g6 = dict(cfg_g2, max_open_orders_base_buy=7, grid_level3_base_buy=7, grid_level3_add_pips_base_buy=3)
    check(step_ladder(cfg_g6, "buy")[7] == step_ladder(cfg_g6, "buy")[6] + 3 and step_ladder(cfg_g6, "buy")[6] == 16, "tier 3 continues from the step of the knee before its start: %s" % step_ladder(cfg_g6, "buy"))
    cfg_g7 = dict(cfg_g, grid_level3_base_buy=4, grid_level3_add_pips_base_buy=9)
    check([step_ladder(cfg_g7, "buy")[n] for n in range(2, 6)] == [10, 12, 14, 16], "tier 3 without tier 2 is not read: %s" % step_ladder(cfg_g7, "buy"))
    cfg_c = {"lots_base_buy": 0.01, "max_open_orders_base_buy": 3, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0, "grid_step_base_pips_buy": 25, "grid_level_base_buy": 0}
    arc = arith_side(cfg_c, "buy")
    check(abs(arc["S"] - 0.07) < 1e-12 and abs(arc["xbar"] - (0.02 * 25 + 0.04 * 50) / 0.07) < 1e-9 and abs(arc["R"] - (50 - (0.02 * 25 + 0.04 * 50) / 0.07)) < 1e-9 and arc["reach"] == 50.0,
          "a compounding ladder 0.01 0.02 0.04 over 25-pip steps: xbar is lot-weighted: %s" % arc)
    bc = dict(cfg_a, lots_base_sell=0.01, max_open_orders_base_sell=3, mult_start_base_sell=0, multi_lots_factor_base_sell=1.0, grid_step_base_pips_sell=25, grid_level_base_sell=0)
    arith_unit(bc, {"lots_base_buy": 0.05}, {"lots_base_buy": 0.02})
    check(bc["lots_base_buy"] == 0.01, "the base config is not changed by the patches")
    au = arith_unit(dict(cfg_a, lots_base_sell=0.01, max_open_orders_base_sell=3, mult_start_base_sell=0, multi_lots_factor_base_sell=1.0, grid_step_base_pips_sell=25, grid_level_base_sell=0), {}, {"lots_base_buy": 0.02})
    check(set(au) == {"twin", "arm"} and set(au["twin"]) == set(SIDES) and abs(au["arm"]["buy"]["S"] - 0.06) < 1e-12 and abs(au["twin"]["buy"]["S"] - 0.03) < 1e-12 and abs(au["arm"]["sell"]["S"] - 0.03) < 1e-12,
          "arith_unit lays each patch over the base and keeps the sides apart: %s" % au)
    pr = arith_prediction(au)
    check(abs(pr["floor"][2.0] - 2.0) < 1e-9 and abs(pr["floor"][1.25] - 2.0) < 1e-9 and abs(pr["rebound"] - 1.0) < 1e-9, "doubling the buy lot doubles the deep floating loss and leaves the rebound alone: %s" % pr)
    au2 = {"twin": {"buy": {"S": 1.0, "xbar": 10.0, "reach": 100.0, "R": 90.0}, "sell": {"S": 1.0, "xbar": 10.0, "reach": 60.0, "R": 50.0}},
           "arm": {"buy": {"S": 1.0, "xbar": 20.0, "reach": 100.0, "R": 80.0}, "sell": {"S": 3.0, "xbar": 10.0, "reach": 60.0, "R": 50.0}}}
    pr2 = arith_prediction(au2)
    check(abs(pr2["rebound"] - 80.0 / 90.0) < 1e-12, "the rebound ratio is read on the side whose TWIN rebound is larger (buy): %s" % pr2)
    check(abs(pr2["floor"][2.0] - max(1.0 * (200 - 20), 3.0 * (120 - 10)) / max(1.0 * (200 - 10), 1.0 * (120 - 10))) < 1e-12 and abs(pr2["floor"][1.25] - max(1.0 * (125 - 20), 3.0 * (75 - 10)) / max(1.0 * (125 - 10), 1.0 * (75 - 10))) < 1e-12,
          "the deep floor is max over the sides of S x (k x the TWIN's reach - xbar), arm over twin: %s" % pr2)
    au3 = {"twin": {"buy": {"S": 1.0, "xbar": 10.0, "reach": 100.0, "R": 90.0}, "sell": {"S": 1.0, "xbar": 10.0, "reach": 60.0, "R": 50.0}},
           "arm": {"buy": {"S": 1.0, "xbar": 10.0, "reach": 150.0, "R": 140.0}, "sell": {"S": 1.0, "xbar": 10.0, "reach": 60.0, "R": 50.0}}}
    check(abs(arith_prediction(au3)["floor"][2.0] - 1.0) < 1e-12, "the excursion is the TWIN's reach for both configs, so a longer reach of the arm shows up through xbar only: %s" % arith_prediction(au3))
    check(arith_prediction({"twin": {"buy": {"S": 1.0, "xbar": 0.0, "reach": 0.0, "R": 0.0}, "sell": {"S": 1.0, "xbar": 0.0, "reach": 0.0, "R": 0.0}}, "arm": {"buy": {"S": 1.0, "xbar": 0.0, "reach": 0.0, "R": 0.0}, "sell": {"S": 1.0, "xbar": 0.0, "reach": 0.0, "R": 0.0}}}) == {"floor": {1.25: None, 2.0: None}, "rebound": None},
          "a twin with no reach gives no ratios")
    check(rank_avg([3.0, 1.0, 2.0]) == [3.0, 1.0, 2.0] and rank_avg([1.0, 1.0, 2.0]) == [1.5, 1.5, 3.0] and rank_avg([5.0, 5.0, 5.0]) == [2.0, 2.0, 2.0], "average ranks")
    check(abs(spearman([1.0, 2.0, 3.0, 4.0], [10.0, 20.0, 30.0, 45.0]) - 1.0) < 1e-12 and abs(spearman([1.0, 2.0, 3.0, 4.0], [4.0, 3.0, 2.0, 1.0]) + 1.0) < 1e-12 and spearman([1.0, 2.0], [1.0, 2.0]) is None and spearman([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None,
          "Spearman: +1, -1, None for two pairs and for a constant series")
    check(abs(spearman([1.0, 2.0, 3.0, 4.0, 5.0], [2.0, 1.0, 4.0, 3.0, 5.0]) - 0.8) < 1e-12, "Spearman on a hand-checked permutation: %s" % spearman([1.0, 2.0, 3.0, 4.0, 5.0], [2.0, 1.0, 4.0, 3.0, 5.0]))

    def cu(name, stuck, floor_ratio, ar_):
        u = unit("A", "early", name, "lt7", stuck, (0, 0), 1.0, 1.0)
        u["floor_ratio"] = floor_ratio
        u["m_low"]["arith"] = ar_
        return u

    def mk(rb, fa):
        base = {"buy": {"S": 1.0, "xbar": 10.0, "reach": 100.0, "R": 100.0}, "sell": {"S": 1.0, "xbar": 10.0, "reach": 50.0, "R": 40.0}}
        arm_ = {"buy": {"S": fa, "xbar": 10.0, "reach": 100.0, "R": 100.0 * rb}, "sell": {"S": 1.0, "xbar": 10.0, "reach": 50.0, "R": 40.0}}
        return {"twin": base, "arm": arm_}
    cu_units = [cu("c1", (50.0, 400.0), 0.5, mk(0.5, 0.5)), cu("c2", (200.0, 400.0), 0.8, mk(0.8, 0.8)), cu("c3", (400.0, 400.0), 1.0, mk(1.0, 1.0)), cu("c4", (800.0, 400.0), 1.5, mk(1.5, 1.5)),
                cu("c5", (5.0, 10.0), 9.0, mk(9.0, 9.0)), cu("c6", (100.0, 400.0), None, mk(0.7, 0.7)), cu("c7", (100.0, 400.0), 0.6, None)]
    r1 = c1_rows(cu_units, "lt7")
    check(r1["n"] == 6 and r1["days_n"] == 5 and abs(r1["days_rho"] - 1.0) < 1e-12 and r1["days_sign"] == 0.8, "C1 rows: units without an analytic block are left out; days need a twin with >= 180 days; rho on the monotone series is 1: %s" % r1)
    check(abs(r1["days_med"][0] - 0.5) < 1e-12 and abs(r1["days_med"][1] - 0.8) < 1e-9, "medians of the measured and the analytic days ratios: %s" % (r1["days_med"],))
    check(abs(r1["floor_rho_2.0"] - 1.0) < 1e-12 and abs(r1["floor_sign_2.0"] - 0.8) < 1e-12 and abs(r1["floor_rho_1.25"] - 1.0) < 1e-12, "the floor read at both excursions skips a unit without a measured floor ratio: %s" % r1)
    edge = [cu("e1", (90.0, 180.0), 0.5, mk(0.5, 0.5)), cu("e2", (90.0, 179.0), 0.6, mk(0.6, 0.6)), cu("e3", (400.0, 400.0), 1.5, mk(1.5, 1.5))]
    check(c1_rows(edge, "lt7")["days_n"] == 2, "180 days of the twin is enough, 179 is not: %s" % c1_rows(edge, "lt7")["days_n"])
    check(c1_rows(cu_units, "zzz") == {"n": 0, "days_n": 0, "days_rho": None, "days_sign": None, "days_med": (None, None), "floor_rho_1.25": None, "floor_sign_1.25": None, "floor_med_1.25": (None, None),
                                      "floor_rho_2.0": None, "floor_sign_2.0": None, "floor_med_2.0": (None, None)}, "an arm with no units gives an empty row: %s" % c1_rows(cu_units, "zzz"))
    ctext = "\n".join(c1_lines(("lt7", "lc4"), {"lt7": r1, "lc4": {"n": 0}}))
    check("C1: CONFIG ARITHMETIC" in ctext and "lt7  n   6" in ctext and "hang days (n   5)" in ctext and "floor at 1.25 x reach" in ctext and "lc4" not in ctext.split("\n", 1)[1], "the C1 lines name the arm, the counts and both excursions; an empty arm is silent: %s" % ctext[:300])
    check("C1: CONFIG ARITHMETIC" in "\n".join(render(("lt7",), rows, {"lt7": at}, 0.0, "T", None, None, None, {"lt7": r1})), "the report carries the C1 block when it is given")
    rcc = recombine(twin, arm, ("buy",), base_cfg={"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6, "mult_start_base_buy": 3, "mult_start_base_sell": 3,
                                                   "multi_lots_factor_base_buy": 2.0, "multi_lots_factor_base_sell": 2.0, "max_lot_base_buy": 0, "max_lot_base_sell": 0, "grid_step_base_pips_buy": 25, "grid_step_base_pips_sell": 25,
                                                   "grid_level_base_buy": 0, "grid_level_base_sell": 0})
    check(set(rcc["arith"]) == {"twin", "arm"} and abs(rcc["arith"]["twin"]["buy"]["S"] - 0.32) < 1e-12 and abs(rcc["arith"]["arm"]["buy"]["S"] - 0.24) < 1e-12, "recombine carries the config arithmetic of the twin and of the WHOLE arm: %s" % rcc.get("arith"))
    check("arith" not in recombine(twin, arm, ("buy",)), "no base config, no arithmetic")
    check(make_metric(lambda d, e: {"yearly": 1.0}, type("T8", (), {"BOOK": None})())({"arith": {"x": 1}}, "early")["arith"] == {"x": 1}, "the metric carries the arithmetic of the document")

    # ---- a mini-run keeps the arms of the first N parents only
    cand = {"chosen": ["champion", "lc4_a", "lt7_a", "lc4_b", "lt7_b", "lc4_c"], "patch": {"champion": {}, "f_a": {"x": 1}, "f_b": {"x": 2}, "f_c": {"x": 3}, "lc4_a": {}, "lt7_a": {}, "lc4_b": {}, "lt7_b": {}, "lc4_c": {}},
            "arm_of": {"lc4_a": "lc4", "lt7_a": "lt7", "lc4_b": "lc4", "lt7_b": "lt7", "lc4_c": "lc4"}, "parent_of": {"lc4_a": "f_a", "lt7_a": "f_a", "lc4_b": "f_b", "lt7_b": "f_b", "lc4_c": "f_c"}, "skipped": ["z"]}
    t2 = truncate_candidates(cand, 2)
    check(t2["chosen"] == ["champion", "lc4_a", "lt7_a", "lc4_b", "lt7_b"] and sorted(t2["arm_of"]) == ["lc4_a", "lc4_b", "lt7_a", "lt7_b"] and sorted(t2["parent_of"]) == ["lc4_a", "lc4_b", "lt7_a", "lt7_b"],
          "the first two parents keep their arms, in the file's order, with the champion: %s" % t2["chosen"])
    check(sorted(t2["patch"]) == ["champion", "f_a", "f_b", "lc4_a", "lc4_b", "lt7_a", "lt7_b"] and t2["skipped"] == ["z"] and len(cand["chosen"]) == 6, "patches follow the kept names; other keys stay; the input is not changed")
    check(truncate_candidates(cand, 1)["chosen"] == ["champion", "lc4_a", "lt7_a"] and truncate_candidates(cand, 9)["chosen"] == cand["chosen"] and truncate_candidates({"chosen": ["lc4_a"], "patch": {}, "arm_of": {"lc4_a": "lc4"}, "parent_of": {"lc4_a": "f_a"}}, 1)["chosen"] == ["lc4_a"],
          "n = 1 keeps one parent; a large n keeps everything; no champion in the file, none added")

    # ---- lot ladders, liveness, verdict bands, strata, books (the design critic's W3 / C2)
    cfg_l = {"lots_base_buy": 0.01, "max_open_orders_base_buy": 5, "mult_start_base_buy": 3, "multi_lots_factor_base_buy": 2.0, "max_lot_base_buy": 0}
    check(lot_ladder(cfg_l, "buy") == (0.01, 0.01, 0.02, 0.04, 0.08), "ladder: flat to the start, then x2 per knee: %s" % (lot_ladder(cfg_l, "buy"),))
    check(lot_ladder(dict(cfg_l, max_lot_base_buy=3), "buy") == (0.01, 0.01, 0.02, 0.03, 0.03), "ladder with a cap of 3 first lots: %s" % (lot_ladder(dict(cfg_l, max_lot_base_buy=3), "buy"),))
    check(lot_ladder(cfg_l, "buy", 0.58) == (0.01, 0.01, 0.01, 0.01, 0.02), "factor x0.58 clamped to 1.0..3 and rounded to the 0.01 grid: %s" % (lot_ladder(cfg_l, "buy", 0.58),))
    check(lot_ladder(dict(cfg_l, multi_lots_factor_base_buy=2.5), "buy", 3.0)[-1] == lot_ladder(dict(cfg_l, multi_lots_factor_base_buy=3.0), "buy")[-1] and len(lot_ladder(dict(cfg_l, max_open_orders_base_buy=7), "buy")) == 7,
          "the scaled factor is clamped to 3; N knees")
    check(lot_ladder({"lots_base_sell": 0.02, "max_open_orders_base_sell": 3, "mult_start_base_sell": 2, "multi_lots_factor_base_sell": 1.5}, "sell") == (0.02, 0.03, 0.05),
          "sides are independent and a base of 0.02 rounds half up: %s" % (lot_ladder({"lots_base_sell": 0.02, "max_open_orders_base_sell": 3, "mult_start_base_sell": 2, "multi_lots_factor_base_sell": 1.5}, "sell"),))
    check(side_live(cfg_l, {}, {"max_lot_base_buy": 3}, "buy"), "a cap that binds changes the ladder: LIVE")
    flat = dict(cfg_l, mult_stop_base_buy=2)
    check(not side_live(flat, {}, {"max_lot_base_buy": 3}, "buy"), "a flat ladder (mult_stop below mult_start) is not changed by a cap: NO-OP")
    check(not side_live(cfg_l, {}, {"multi_lots_level3_base_buy": 99, "multi_lots_level3_corr_base_" + "buy": 0.5}, "buy"), "a tier that starts beyond the last knee changes nothing: NO-OP")
    cfg_s = {"lots_base_buy": 0.1, "max_open_orders_base_buy": 4, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 1.2, "max_lot_base_buy": 0}
    check(side_live(cfg_s, {}, {"max_lot_base_buy": 2.0}, "buy"), "a cap that binds only at the factor x1.41 is LIVE (the adaptive layer can lift the factor)")
    check(not side_live(cfg_s, {}, {"max_lot_base_buy": 9.0}, "buy"), "a cap that binds at no factor is NO-OP")
    check(side_live(cfg_l, {}, {"max_lot_base_buy": 3}, "sell") is False, "the other side has its own fields: the buy cap does not touch the sell ladder")
    check(side_live(cfg_l, {"max_lot_base_buy": 3}, {"max_lot_base_buy": 3}, "buy") is False, "the twin's own patch is laid over the base before the comparison: the same cap on both is NO-OP")
    check(lot_ladder(dict(cfg_l, multi_lots_factor_base_buy=1.1), "buy", 0.58) == (0.01, 0.01, 0.01, 0.01, 0.01), "a scaled factor below 1 is clamped to 1 (flat lots): %s" % (lot_ladder(dict(cfg_l, multi_lots_factor_base_buy=1.1), "buy", 0.58),))
    rl = recombine(twin, arm, ("buy",), base_cfg={"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6, "mult_start_base_buy": 3, "mult_start_base_sell": 3,
                                                  "multi_lots_factor_base_buy": 2.0, "multi_lots_factor_base_sell": 2.0, "max_lot_base_buy": 0, "max_lot_base_sell": 0})
    check(rl["live"] == {"buy": True, "sell": True}, "recombine carries the liveness of the WHOLE arm on both sides: %s" % rl.get("live"))
    check("live" not in recombine(twin, arm, ("buy",)), "no base config, no liveness")
    ld2 = Loader(load=lambda p_: store[p_])
    rd2 = make_reader(("sell",), {"lt7"}, loader=ld2, exists=lambda p_: p_ in store, base_of=lambda sym_: {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_open_orders_base_buy": 6, "max_open_orders_base_sell": 6,
                      "mult_start_base_buy": 3, "mult_start_base_sell": 3, "multi_lots_factor_base_buy": 2.0, "multi_lots_factor_base_sell": 2.0, "max_lot_base_buy": 0, "max_lot_base_sell": 0})
    check(rd2(arm_path)["live"] == {"buy": True, "sell": True} and "live" not in rd2(p15), "the reader passes the symbol to base_of and the liveness to the document")
    check(pure_verdict(0.050, 0.0549) == "win" and pure_verdict(0.0549, 0.050) == "loss" and pure_verdict(0.05, 0.05) == "tie", "the pure 2 percent band: a 10 percent gain at ratio 0.05 is a win")
    check(pure_verdict(None, 1.0) is None and pure_verdict(1.0, None) is None and pure_verdict(float("nan"), 1.0) is None and pure_verdict(1.0, 1.0203) == "tie" and pure_verdict(1.0, 1.0205) == "win" and pure_verdict(1.0205, 1.0) == "loss",
          "missing or NaN ratios give no verdict; the band is 2 percent of the LARGER ratio: %s %s" % (pure_verdict(1.0, 1.0203), pure_verdict(1.0, 1.0205)))

    class FakeT8:
        BOOK = None
    ft8 = FakeT8()
    seen = []

    def fake_real(doc, era):
        seen.append(ft8.BOOK)
        return {"yearly": 1.0 if ft8.BOOK is None else 2.0 if ft8.BOOK == "alfa" else 3.0, "floor": 10.0, "income": 1.0}
    metric = make_metric(fake_real, ft8)
    m = metric({"live": {"buy": True, "sell": False}}, "early")
    check(seen == [None, "alfa", "robo"] and ft8.BOOK is None, "the metric scores the lab view, alfa and robo and restores the switch: %s %s" % (seen, ft8.BOOK))
    check(m["yearly"] == 1.0 and m["books"]["alfa"]["yearly"] == 2.0 and m["books"]["robo"]["yearly"] == 3.0 and m["books"]["lab"]["yearly"] == 1.0 and m["live"] == {"buy": True, "sell": False},
          "the lab view stays the top level; the books are nested; the live flags travel: %s" % m)
    check(metric({}, "mid")["live"] is None, "a document without liveness gives None")
    calls = []

    def counting(doc, era):
        calls.append((doc.get("arm"), era))
        return {"yearly": 1.0, "floor": 1.0, "income": 1.0}
    cm = make_metric(counting, FakeT8())
    d1 = {"symbol": "S", "arm": "p15_x", "window": ["2010-05-20", "2014-12-01"]}
    r1, r2 = cm(d1, "early"), cm(dict(d1), "early")
    check(len(calls) == len(BOOKS) and r1 is r2, "a document seen twice is scored once (all books): %d calls" % len(calls))
    cm(d1, "mid")
    cm(dict(d1, arm="lt7_x[buy]"), "early")
    cm(dict(d1, window=["2015-01-20", "2022-05-01"]), "early")
    cm(dict(d1, symbol="T"), "early")
    check(len(calls) == 5 * len(BOOKS), "another era, another arm label, another window, another symbol are scored again: %d calls" % len(calls))
    cm({"symbol": "S", "window": ["a", "b"]}, "early")
    cm({"symbol": "S", "window": ["a", "b"]}, "early")
    check(len(calls) == 7 * len(BOOKS), "a document without an arm label is never remembered: %d calls" % len(calls))

    def boom(doc, era):
        raise RuntimeError("x")
    try:
        make_metric(boom, ft8)({}, "early")
    except RuntimeError:
        pass
    check(ft8.BOOK is None, "the switch is restored even when the scoring raises")
    ub = unit("A", "early", "lt7_1", "lt7", (100.0, 400.0), (1, 3), 50.0, 100.0)
    ub["m_low"]["books"] = {"alfa": {"income": 9.0, "floor": 60.0, "closed": 8.0, "terminal": 1.0, "yearly": 2.0}}
    ub["m_par"]["books"] = {"alfa": {"income": 4.0, "floor": 30.0, "closed": 3.0, "terminal": 1.0, "yearly": 1.0}}
    bu = book_unit(ub, "alfa", lambda base, arm_: "win" if arm_ > base else "loss")
    check(bu["m_low"]["floor"] == 60.0 and bu["floor_ratio"] == 2.0 and bu["verdict"] == "win" and bu["sym"] == "A" and ub["m_low"]["floor"] == 50.0, "a book view re-reads floors, the floor ratio and the verdict (base first) and leaves the lab unit alone")
    ub2 = dict(ub, m_par=dict(ub["m_par"], books={"alfa": dict(ub["m_par"]["books"]["alfa"], floor=0.0)}))
    check(book_unit(ub2, "alfa", lambda base, arm_: "tie")["floor_ratio"] is None, "a zero base floor gives no ratio")
    live_b, live_s, live_n, live_x = {"buy": True, "sell": False}, {"buy": False, "sell": True}, {"buy": False, "sell": False}, {"buy": True, "sell": True}
    ustr = [unit("A", "early", "lt7_%d" % i, "lt7", (1.0, 2.0), (0, 0), 1.0, 1.0, live=lv) for i, lv in enumerate((live_x, live_x, live_b, live_s, live_n))]
    check([stratum(u) for u in ustr] == ["both", "both", "buy", "sell", "none"] and stratum(unit("A", "e", "n", "lt7", (1.0, 1.0), (0, 0), 1.0, 1.0)) == "both", "strata by the live flags; a unit without them counts as both")
    check(strata_counts(ustr, "lt7") == {"both": 2, "buy": 1, "sell": 1, "none": 1} and strata_counts(ustr, "zzz") == {"both": 0, "buy": 0, "sell": 0, "none": 0} and len(only_stratum(ustr, "both")) == 2,
          "strata are counted per arm: %s" % strata_counts(ustr, "lt7"))
    ub_both = [unit("Z", "mid", "m1", "lt7", (100.0, 400.0), (0, 0), 50.0, 100.0, income_arm=10.0, live=live_b)]
    ub_buy = [unit("Z", "mid", "m1", "lt7", (100.0, 400.0), (0, 0), 50.0, 100.0, income_arm=10.0, live=live_b)]
    ub_sell = [unit("Z", "mid", "m1", "lt7", (400.0, 400.0), (0, 0), 100.0, 100.0, income_arm=4.0, live=live_b)]
    check(single_live_check(ub_both, ub_buy, ub_sell) == (1, []), "one live side: the live-side variant equals 'both', the dead-side variant equals the twin")
    ub_sell_bad = [unit("Z", "mid", "m1", "lt7", (399.0, 400.0), (0, 0), 100.0, 100.0, income_arm=4.0, live=live_b)]
    chk = single_live_check(ub_both, ub_buy, ub_sell_bad)
    check(chk[0] == 1 and len(chk[1]) == 1 and "dead-side variant == twin: False" in chk[1][0], "a dead-side variant that moves is named: %s" % (chk,))
    ub_buy_bad = [unit("Z", "mid", "m1", "lt7", (101.0, 400.0), (0, 0), 50.0, 100.0, income_arm=10.0, live=live_b)]
    chk2 = single_live_check(ub_both, ub_buy_bad, ub_sell)
    check(len(chk2[1]) == 1 and "live-side variant == both: False" in chk2[1][0], "a live-side variant that differs from both is named")
    ub_inc = [unit("Z", "mid", "m1", "lt7", (100.0, 400.0), (0, 0), 50.0, 100.0, income_arm=10.5, live=live_b)]
    check(len(single_live_check(ub_both, ub_inc, ub_sell)[1]) == 1, "an income that differs breaks the live-side equality too")
    ub_sell_inc = [unit("Z", "mid", "m1", "lt7", (400.0, 400.0), (0, 0), 100.0, 100.0, income_arm=4.5, live=live_b)]
    check(len(single_live_check(ub_both, ub_buy, ub_sell_inc)[1]) == 1, "an income that moves on the dead side is named")
    ub_two = [unit("Z", "mid", "m2", "lt7", (100.0, 400.0), (0, 0), 50.0, 100.0, live=live_x)]
    check(single_live_check(ub_two, ub_two, ub_two) == (0, []), "units with two live sides are not part of this check")
    ub_s = [unit("Z", "mid", "m3", "lt7", (100.0, 400.0), (0, 0), 50.0, 100.0, income_arm=10.0, live=live_s)]
    ub_s_buy = [unit("Z", "mid", "m3", "lt7", (400.0, 400.0), (0, 0), 100.0, 100.0, income_arm=4.0, live=live_s)]
    check(single_live_check(ub_s, ub_s_buy, ub_s) == (1, []), "only the sell side live: the SELL variant equals both, the BUY variant equals the twin")
    pband = [unit("A", "early", "p1", "lt7", (1.0, 1.0), (0, 0), 1.0, 1.0, verdict="tie", y_par=0.050, y_arm=0.0549)]
    rp = variant_row(pband, "lt7")
    check((rp["won"], rp["lost"], rp["tied"]) == (0, 0, 1) and (rp["won2"], rp["lost2"], rp["tied2"]) == (1, 0, 0), "the same unit is a tie under the project band and a win under the pure band: %s" % rp)
    book_rows = dict((("lt7", b, sc), variant_row(both, "lt7")) for b in ("lab", "alfa", "robo") for sc in ("live", "all"))
    text2 = "\n".join(render(("lt7",), rows, {"lt7": at}, 0.0, "TITLE", {"lt7": {"both": 2, "buy": 1, "sell": 1, "none": 1}}, book_rows, (3, [])))
    check("STRATA" in text2 and "both 2 | only buy 1 | only sell 1 | none 1" in text2 and "THE BROKER-BOOK VIEWS" in text2 and "lt7  alfa  live" in text2 and "lt7  robo  all" in text2
          and "3 units checked" in text2 and "all agree" in text2, "the report shows strata, books and the one-live-side check: %s" % text2[:300])
    check("FAILURES x" in "\n".join(render(("lt7",), rows, {"lt7": at}, 0.0, "T", None, None, (1, ["x"]))), "a failed one-live-side check is printed")
    lines = render(("lt7",), rows, {"lt7": at}, 0.0, "TITLE")
    text = "\n".join(lines)
    check("-46%" in text and "+46%" not in text, "the change of days is (variant - twin) / twin: %s" % text[:400])
    check(lines[0] == "TITLE" and "lt7  both" in text and "lt7  buy" in text and "lt7  sell" in text and "carried by BUY 1 | carried by SELL 1 | split 1" in text and "largest: A early lt7_1" in text and "1312 -> 705" in text, "the report names variants, carriers and the largest unit: %s" % text[:600])
    if bad:
        print("t599_side_split self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("t599_side_split self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
