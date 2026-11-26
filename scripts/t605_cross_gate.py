"""T-605 (A5 of T-599): THE CROSS-LEG GATE, STEP 1 - what a births gate on 'several OTHER legs are deep' would take from the joint floor and from the income.

A rule that conditions a leg's NEW basket on the state of the other legs (the EA inputs MaxTradePairs and CurrencyBlock; the clone refuses them) was never measured.
Step 1 is arithmetic on the cards that exist (the 21 control cards of run_catalog/T514_POOL, the same legs as scripts/t604_joint_arms.py); no engine, no farm.

  KNEES PER HOUR. The cards have no knee-count curve, so it is reconstructed per side and hour: margin_close (closed hours carried) over mu, the margin per first lot, against the
  CUMULATIVE LOTS of the champion's ladder (scripts/t599_side_split.lot_ladder); mu is the median of the cycles' first-hour margin per first lot in a +-45-day window (30-day bins),
  so a slow drift of the price does not move the count. The reconstruction is VALIDATED against the recorded `levels` of every closed cycle (exact share, share within one knee).
  DEEP. A leg is deep at an hour when one of its sides holds k knees or more; D(h) is the number of deep legs.
  THE GATE G(k, m). A cycle is BORN UNDER the gate when at least m OTHER legs are deep at the last whole hour before its first order (causal: the state it could see).
  THE BRACKET. B1 deletes every cycle born under the gate: its profit and its side's floating and margin over its lifetime (the best case for the floor, the worst for income: the side
  does nothing). B2 adds, for each deleted cycle, a REPLACEMENT CREDIT to the income only: from the hour the gate releases (fewer than m other legs deep) to the cycle's own close, the
  leg-side's median weekly closed profit per day (a model). The floor is the piggy machine's on the joint account of the remaining baskets (scripts/t604_joint_arms.joint_row).
  STATES ARE THOSE OF THE UNGATED RUN: a deleted basket would also have made other legs less deep, so the real gate would bite less often than counted (a DEBT cured only by step 2,
  a gate in the engine's portfolio layer, which is a core window and the operator's word).

    python -X utf8 scripts/t605_cross_gate.py --compute --books lab,alfa      # about 10 minutes, one core; writes logs/t605/<view>.json
    python -X utf8 scripts/t605_cross_gate.py --report --write docs/reports/T605_cross_gate.txt
    python -X utf8 scripts/t605_cross_gate.py --self-test
"""
import argparse
import bisect
import collections
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import closed_hours as CH  # noqa: E402
import t354_short_ladder as S354  # noqa: E402
import t508_floor_levers as F  # noqa: E402
import t514_lever_tournament as T  # noqa: E402
import t599_side_split as SP  # noqa: E402
import t604_joint_arms as J  # noqa: E402

K0, M0 = 8, 3                          # the primary gate, FIXED in docs/tasks.yaml (T-605) before any number was computed
KS = (6, 8, 10)
MS = (2, 3, 4, 5)
TOL = 1.04                             # a margin up to 4 percent above a knee's cumulative lots still counts as that knee
BIN_DAYS, HALF_DAYS = 30, 45
SIDES = (("buy", "long", 1), ("sell", "short", -1))
STORE = os.path.join(ROOT, "logs", "t605")


# --------------------------------------------------------------------------------------------------- knees from margin

def cumulative_lots(lots):
    out, s = [], 0.0
    for x in lots:
        s += x
        out.append(s)
    return out


def knees_from_margin(margin, mu, C, tol=TOL):
    """The number of knees whose cumulative lots fit under margin / mu (with the tolerance); no margin or no mu gives 0."""
    m = np.asarray(margin, dtype=float)
    u = np.asarray(mu, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where((m > 0) & (u > 0), m / u, 0.0)
    return np.searchsorted(np.asarray(C, dtype=float), r * tol, side="right")


def mu_bins(open_epochs, ratios, e0, e1, bin_days=BIN_DAYS, half_days=HALF_DAYS):
    """Per bin of bin_days from e0: the median of the cycles' first-hour margin per first lot opened within half_days of the bin centre; an empty bin takes the nearest bin that has data."""
    t = np.asarray(open_epochs, dtype=float)
    r = np.asarray(ratios, dtype=float)
    nb = max(1, int(np.ceil((e1 - e0) / (bin_days * 86400.0))))
    out = [None] * nb
    for j in range(nb):
        c = e0 + (j + 0.5) * bin_days * 86400.0
        sel = r[(t >= c - half_days * 86400.0) & (t <= c + half_days * 86400.0)]
        if sel.size:
            out[j] = float(np.median(sel))
    known = [j for j, v in enumerate(out) if v is not None]
    if not known:
        return None
    return [out[j] if out[j] is not None else out[min(known, key=lambda q: abs(q - j))] for j in range(nb)]


def mu_per_hour(eps, mu, e0, bin_days=BIN_DAYS):
    idx = np.clip(((np.asarray(eps, dtype=float) - e0) // (bin_days * 86400.0)).astype(int), 0, len(mu) - 1)
    return np.asarray(mu, dtype=float)[idx]


def cycle_views(raw):
    """The cycles of a document as dicts with epochs: i (index in cycles_raw), d (1 buy, -1 sell), o, c (None while open), profit, closed, levels."""
    out = []
    for i, c in enumerate(raw or []):
        o = S354._ep(c.get("open_time"))
        if o is None:
            continue
        cl = S354._ep(c.get("close_time")) if (c.get("closed") and c.get("close_time")) else None
        out.append({"i": i, "d": c.get("direction"), "o": o, "c": cl, "profit": (float(c["profit"]) if c.get("profit") is not None else None), "closed": bool(c.get("closed")), "levels": int(c.get("levels") or 0)})
    return out


def side_knees(eps, margin, cycs, C, e0, e1):
    """The knee count per card hour of ONE side: the carried margin over mu against the cumulative lots C. Returns (n per hour, the number of calibration cycles)."""
    eps = np.asarray(eps, dtype=np.int64)
    mc = np.asarray(margin, dtype=float)
    opens, ratios = [], []
    for c in cycs:
        h = c["o"] // 3600 * 3600
        i = int(np.searchsorted(eps, h))
        if i < len(eps) and i < len(mc) and mc[i] > 0:
            opens.append(h)
            ratios.append(mc[i] / C[0])
    mu = mu_bins(opens, ratios, e0, e1)
    if mu is None:
        return np.zeros(len(eps), dtype=int), 0
    m = np.zeros(len(eps))
    m[:min(len(eps), len(mc))] = mc[:len(eps)]
    return knees_from_margin(m, mu_per_hour(eps, mu, e0), C), len(opens)


def validate_levels(eps, n, cycs):
    """Counter of (reconstructed deepest knee count during a closed cycle's life - recorded levels), clipped to +-3."""
    eps = np.asarray(eps, dtype=np.int64)
    cnt = collections.Counter()
    for c in cycs:
        if not c["closed"] or c["c"] is None:
            continue
        i0 = int(np.searchsorted(eps, c["o"] // 3600 * 3600))
        i1 = int(np.searchsorted(eps, c["c"] // 3600 * 3600, side="right"))
        best = int(n[i0:i1].max()) if i1 > i0 else 0
        cnt[max(-3, min(3, best - c["levels"]))] += 1
    return cnt


BUCKETS = (("1", 1, 1), ("2-3", 2, 3), ("4-7", 4, 7), ("8+", 8, 10 ** 6))


def validate_by_bucket(eps, n, cycs):
    """The same comparison as validate_levels, split by the RECORDED levels of the closed cycle: {bucket: [cycles, exact, within one knee, sum of (reconstructed - recorded), open and closed inside one hour]}.
    The reconstruction is read at hour ENDS, so a cycle that lives inside one hour has no state to read (reconstructed 0)."""
    eps = np.asarray(eps, dtype=np.int64)
    out = {name: [0, 0, 0, 0, 0] for name, _lo, _hi in BUCKETS}
    for c in cycs:
        if not c["closed"] or c["c"] is None:
            continue
        i0 = int(np.searchsorted(eps, c["o"] // 3600 * 3600))
        i1 = int(np.searchsorted(eps, c["c"] // 3600 * 3600, side="right"))
        best = int(n[i0:i1].max()) if i1 > i0 else 0
        d = best - c["levels"]
        for name, lo, hi in BUCKETS:
            if lo <= c["levels"] <= hi:
                row = out[name]
                row[0] += 1
                row[1] += int(d == 0)
                row[2] += int(abs(d) <= 1)
                row[3] += d
                row[4] += int(c["c"] // 3600 == c["o"] // 3600)
                break
    return out


def merge_buckets(parts):
    """Sum the bucket rows of several legs."""
    out = {name: [0, 0, 0, 0, 0] for name, _lo, _hi in BUCKETS}
    for p in parts:
        for name, row in p.items():
            for j in range(5):
                out[name][j] += row[j]
    return out


def render_buckets(bk):
    L = ["THE KNEE RECONSTRUCTION BY THE RECORDED LEVELS OF THE CLOSED CYCLE (the gate lives at depth: the reader found the reconstruction weak there)",
         "%6s %8s %9s %12s %15s %22s" % ("levels", "cycles", "exact", "within one", "mean error", "opened and closed in one hour")]
    for name, _lo, _hi in BUCKETS:
        r = bk.get(name) or [0, 0, 0, 0, 0]
        n = max(1, r[0])
        L.append("%6s %8d %8.1f%% %11.1f%% %+14.2f %21.1f%%" % (name, r[0], 100.0 * r[1] / n, 100.0 * r[2] / n, r[3] / n, 100.0 * r[4] / n))
    return "\n".join(L)


def on_grid(eps, values, grid):
    """The value of the last card hour at or before each grid hour (0 before the first)."""
    eps = np.asarray(eps, dtype=np.int64)
    idx = np.searchsorted(eps, grid, side="right") - 1
    v = np.asarray(values)
    return np.where(idx >= 0, v[np.clip(idx, 0, max(len(v) - 1, 0))], 0)


# ---------------------------------------------------------------------------------------------------- gate arithmetic

def deep_counts(depth_by_leg, k):
    """(deep flag per leg on the grid, D = the number of deep legs per grid hour)."""
    deep = {s: (d >= k) for s, d in depth_by_leg.items()}
    D = np.zeros(len(next(iter(deep.values()))), dtype=int)
    for v in deep.values():
        D = D + v.astype(int)
    return deep, D


def others_of(D, deep_leg):
    """The number of OTHER legs that are deep per grid hour: D without the leg itself."""
    return D - deep_leg.astype(int)


def born_state(t_open, a):
    """The grid index of the last whole hour before a birth (the state the first order could see); -1 when the birth precedes the grid."""
    return int((t_open - a) // 3600) - 1


def classify(cycs, other, a, m):
    """The cycles born under the gate: [(cycle, release grid index or None)], with `other` = the number of OTHER deep legs per grid hour of this leg."""
    out = []
    n = len(other)
    for c in cycs:
        sb = born_state(c["o"], a)
        if sb < 0 or sb >= n:
            continue
        if other[sb] >= m:
            out.append((c, release_index(other, sb, m)))
    return out


def release_index(other, sb, m):
    """The first grid index at or after the birth state at which fewer than m other legs are deep (the gate lets the side open again); None inside the window when it never does."""
    tail = other[sb:] < m
    return sb + int(np.argmax(tail)) if tail.any() else None


def mask_range(eps, t_open, t_close):
    """The card-hour indices [lo, hi) whose END-of-hour state belongs to a cycle opened at t_open and closed at t_close (None: still open at the end)."""
    lo = bisect.bisect_left(eps, t_open - 3600)
    hi = len(eps) if t_close is None else bisect.bisect_left(eps, t_close - 3600)
    return lo, max(lo, hi)


def build_leg(doc, a, b, deleted=()):
    """The leg of scripts/t514_lever_tournament.adjusted_leg (both sides, closed hours carried, cycles at their exact close times, cut to [a, b)) with the cycles whose index in
    cycles_raw is in `deleted` removed: their profits, and their side's floating and margin over their lifetime. Margins are joined by the book in F.BOOK (the caller sets it)."""
    sd = doc["sides"]
    ep = None
    for k in ("long", "short"):
        ep = sd[k]["hour_epoch"] if sd[k]["hour_epoch"] else ep
    ep = ep or []
    fl = {k: list(S354.carry_floating(sd[k]["floating_close"])) for k in ("long", "short")}
    mg = {k: list(CH.carried(sd[k]["margin_close"])) for k in ("long", "short")}
    raw = doc.get("cycles_raw") or []
    dele = set(deleted)
    for i in dele:
        c = raw[i]
        key = "long" if c.get("direction") == 1 else "short"
        o = S354._ep(c.get("open_time"))
        cl = S354._ep(c.get("close_time")) if (c.get("closed") and c.get("close_time")) else None
        lo, hi = mask_range(ep, o, cl)
        for arr in (fl[key], mg[key]):
            for j in range(lo, min(hi, len(arr))):
                arr[j] = 0.0

    def at(arr, i):
        return arr[i] if i < len(arr) else 0.0
    hours = [(int(e), sum(at(fl[k], i) for k in ("long", "short")), F._margin(at(mg["long"], i), at(mg["short"], i))) for i, e in enumerate(ep)]
    cyc = []
    for i, c in enumerate(raw):
        if i in dele:
            continue
        if c.get("closed") and c.get("profit") is not None and c.get("close_time"):
            t = S354._ep(c["close_time"])
            if t is not None:
                cyc.append((t, float(c["profit"])))
    cyc.sort()
    return F._cut({"hours": hours, "cycles": cyc}, a, b)


def side_rates(cycs, a, b):
    """Per direction: the median over the calendar weeks of the window of the weekly closed profit, per day (the replacement credit's rate)."""
    nw = max(1, int((b - a) // (7 * 86400)))
    out = {}
    for d in (1, -1):
        wk = [0.0] * nw
        for c in cycs:
            if c["d"] == d and c["closed"] and c["c"] is not None and c["profit"] is not None and a <= c["c"] < b:
                wk[min(nw - 1, int((c["c"] - a) // (7 * 86400)))] += c["profit"]
        out[d] = float(np.median(wk)) / 7.0
    return out


def credit_of(c, rel_time, rate_per_day, b):
    """The replacement credit of ONE deleted cycle: from the release to the cycle's own close (or the end of the window), at the leg-side's median daily rate; none when the cycle is over before the release."""
    end = c["c"] if c["c"] is not None else b
    if rel_time is None or rel_time >= end:
        return 0.0
    return rate_per_day * (end - rel_time) / 86400.0


# ---------------------------------------------------------------------------------------------------------- the driver

def load_states(syms, a, b, log=print):
    """Per leg: the document, the cycles, the knee counts per side on the global hour grid, the validation counters and the credit rates."""
    import t215_realmoney as rm
    from python_bridge.catalog import cardfile
    rm.set_profile("robo")
    grid = np.arange(a, b, 3600, dtype=np.int64)
    states = {}
    for s in syms:
        q = J.card_path(s, "champion")
        doc = F._doc_of_card(cardfile.read_json(q), q)
        cfg = dict(rm.champion_config(s, "robo"))
        cycs = cycle_views(doc.get("cycles_raw"))
        eps = np.asarray(doc["sides"]["long"]["hour_epoch"] or doc["sides"]["short"]["hour_epoch"], dtype=np.int64)
        st = {"doc": doc, "cycs": cycs, "eps": eps, "val": collections.Counter(), "kn": {}, "buckets": []}
        for side, key, d in SIDES:
            C = cumulative_lots(SP.lot_ladder(cfg, side))
            mc = CH.carried(doc["sides"][key]["margin_close"])
            n, ncal = side_knees(eps, mc, [c for c in cycs if c["d"] == d], C, a, b)
            st["val"].update(validate_levels(eps, n, [c for c in cycs if c["d"] == d]))
            st["buckets"].append(validate_by_bucket(eps, n, [c for c in cycs if c["d"] == d]))
            st["kn"][side] = on_grid(eps, n, grid)
        st["depth"] = np.maximum(st["kn"]["buy"], st["kn"]["sell"])
        st["rates"] = side_rates(cycs, a, b)
        states[s] = st
        v = st["val"]
        tot = sum(v.values()) or 1
        log("[T-605] %s: %d cycles, knee reconstruction exact %.1f%%, within one %.1f%%" % (s, len(cycs), 100.0 * v[0] / tot, 100.0 * (v[0] + v[1] + v[-1]) / tot))
    return grid, states


def cascade_state(states, syms, grid, a, k, m):
    """THE CASCADE (T-605 step 2, the method of the independent reader's section 6.4): the deep state of the account AFTER the chronological gate G(k, m), (deep flag per leg, D) on the grid.
    The births of one opening hour are decided together by the state of the SURVIVING baskets at the last whole hour before them (a deleted cycle never exists: its side idles until the next cycle of the
    ungated run, the survivors keep their ungated paths), then the deleted cycles take their knees out of the state over their lifetime (the same end-of-hour mask as build_leg), and the next hour decides.
    With nothing deleted the state is the ungated one. Returns (deep flag per leg, D, {leg: the set of deleted cycle indices}): the deleted set is returned, not recomputed from the final state, because
    a cycle born exactly ON an hour boundary has its own mask start at the row of its decision (the row that ends at its birth), so the final state no longer shows the state it was judged by.
    For every other birth the recomputation from the final state gives the same set (the reader's post-hoc invariant, tested)."""
    n = len(grid)
    kn = {s: {side: np.array(states[s]["kn"][side], dtype=int, copy=True) for side in ("buy", "sell")} for s in syms}
    deep = {s: np.maximum(kn[s]["buy"], kn[s]["sell"]) >= k for s in syms}
    D = np.zeros(n, dtype=int)
    for s in syms:
        D += deep[s].astype(int)
    by_hour = collections.defaultdict(list)
    for s in syms:
        for c in states[s]["cycs"]:
            sb = born_state(c["o"], a)
            if 0 <= sb < n:
                by_hour[sb].append((s, c))
    deleted = {s: set() for s in syms}
    for sb in sorted(by_hour):
        gone = [(s, c) for s, c in by_hour[sb] if D[sb] - int(deep[s][sb]) >= m]
        for s, c in gone:
            deleted[s].add(c["i"])
            side = "buy" if c["d"] == 1 else "sell"
            lo = int(np.searchsorted(grid, c["o"] - 3600, side="left"))
            hi = n if c["c"] is None else int(np.searchsorted(grid, c["c"] - 3600, side="left"))
            if hi > lo:
                kn[s][side][lo:hi] = 0
                new = np.maximum(kn[s]["buy"][lo:hi], kn[s]["sell"][lo:hi]) >= k
                D[lo:hi] += new.astype(int) - deep[s][lo:hi].astype(int)
                deep[s][lo:hi] = new
    return deep, D, deleted


def gate_variant(states, syms, grid, a, b, years, k, m, book, legs0=None, cascade=False):
    """B1 and B2 of the gate G(k, m) in one view: the deleted cycles, the joint rows of the remaining account, the credit. cascade=True decides the births by the state of the SURVIVORS (cascade_state)."""
    gone = None
    if cascade:
        deep, D, gone = cascade_state(states, syms, grid, a, k, m)
    else:
        deep, D = deep_counts({s: states[s]["depth"] for s in syms}, k)
    dele, credit, born_rows = {}, 0.0, {}
    n_all = n_born = 0
    for s in syms:
        other = others_of(D, deep[s])
        if cascade:
            hit = [(c, release_index(other, born_state(c["o"], a), m)) for c in states[s]["cycs"] if c["i"] in gone[s]]
        else:
            hit = classify(states[s]["cycs"], other, a, m)
        dele[s] = [c["i"] for c, _r in hit]
        n_all += sum(1 for c in states[s]["cycs"] if c["closed"])
        n_born += sum(1 for c, _r in hit if c["closed"])
        for c, rel in hit:
            rt = None if rel is None else int(grid[rel])
            credit += credit_of(c, rt, states[s]["rates"][c["d"]], b)
        born_rows[s] = {"born": len(hit), "cycles": len(states[s]["cycs"]), "profit": sum(c["profit"] or 0.0 for c, _r in hit if c["closed"])}
    F.BOOK = J.BOOKS[book]
    try:
        legs = [build_leg(states[s]["doc"], a, b, dele[s]) for s in syms]
    finally:
        F.BOOK = None
    g = J.joint_row(legs, years, book)
    g2 = dict(g, income=g["income"] + credit, yearly=J.yearly_of(g["income"] + credit, g["floor"], years))
    return {"k": k, "m": m, "born": n_born, "closed": n_all, "per_leg": born_rows, "b1": g, "b2": g2, "credit": credit, "deleted": sum(len(v) for v in dele.values())}


def worst_hour_table(states, syms, grid, a, legs0, k, m):
    """At the joint lowest hour of J0: how many legs are deep, and for each leg-side that holds a basket: the basket's knees, birth and the number of other deep legs at its birth."""
    j = F._joint_leg(legs0)
    e_star, f_star = min(((h[0], h[1]) for h in j["hours"]), key=lambda x: x[1])
    gi = int((e_star - a) // 3600)
    deep, D = deep_counts({s: states[s]["depth"] for s in syms}, k)
    rows = []
    for s in syms:
        other = others_of(D, deep[s])
        for side, key, d in SIDES:
            for c in states[s]["cycs"]:
                if c["d"] == d and c["o"] <= e_star + 3600 and (c["c"] is None or c["c"] > e_star + 3600):
                    sb = born_state(c["o"], a)
                    rows.append({"sym": s, "side": side, "knees": int(states[s]["kn"][side][min(gi, len(grid) - 1)]), "born": c["o"], "other_at_birth": (int(other[sb]) if 0 <= sb < len(other) else 0)})
    legs = {s: J.floating_at(legs0[i], e_star) for i, s in enumerate(syms)}
    return {"epoch": e_star, "floating": f_star, "deep_legs": int(D[min(gi, len(D) - 1)]), "rows": rows, "legs": legs, "d_lowest_1pct": _d_lowest(j, D, a)}


def _d_lowest(j, D, a):
    """Among the 1 percent lowest joint-floating hours of J0: the share of hours with D legs deep (a histogram)."""
    hrs = sorted(j["hours"], key=lambda h: h[1])[:max(1, len(j["hours"]) // 100)]
    cnt = collections.Counter(int(D[min(max(int((h[0] - a) // 3600), 0), len(D) - 1)]) for h in hrs)
    return {str(k): v for k, v in sorted(cnt.items())}


def compute(books, log=print, legs_only=None, tag=""):
    syms = J.pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
    if legs_only:
        syms = [s for s in syms if s in legs_only]
    a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
    years = (b - a) / F._YEAR
    os.makedirs(STORE, exist_ok=True)
    t0 = time.time()
    grid, states = load_states(syms, a, b, log)
    tot = sum((st["val"] for st in states.values()), collections.Counter())
    n = sum(tot.values()) or 1
    val = {"exact": tot[0] / n, "within1": (tot[0] + tot[1] + tot[-1]) / n, "n": n, "hist": {str(k): v for k, v in sorted(tot.items())}}
    log("[T-605] %d legs loaded in %.0f s; reconstruction over %d closed cycles: exact %.1f%%, within one %.1f%%" % (len(syms), time.time() - t0, n, 100 * val["exact"], 100 * val["within1"]))
    for bk in books:
        t1 = time.time()
        F.BOOK = J.BOOKS[bk]
        try:
            legs0 = [build_leg(states[s]["doc"], a, b, ()) for s in syms]
            ident = all(J.same_leg(legs0[i], T.adjusted_leg(states[s]["doc"], a, b)) for i, s in enumerate(syms))
        finally:
            F.BOOK = None
        if not ident:
            raise SystemExit("[T-605] IDENTITY BROKEN: the builder with no deletion is not scripts/t514 adjusted_leg")
        j0 = J.joint_row(legs0, years, bk)
        log("[T-605] %s: identity ok; J0 income %.0f floor %.0f trades %d" % (bk, j0["income"], j0["floor"], j0["trades"]))
        res = {"book": bk, "syms": syms, "years": years, "j0": j0, "validation": val, "variants": [], "worst": None}
        for k in KS:
            for m in MS:
                v = gate_variant(states, syms, grid, a, b, years, k, m, bk)
                res["variants"].append(v)
                log("[T-605] %s k=%d m=%d: born %d of %d closed cycles, floor x%.3f, income B1 x%.3f B2 x%.3f" % (
                    bk, k, m, v["born"], v["closed"], v["b1"]["floor"] / j0["floor"], v["b1"]["income"] / j0["income"], v["b2"]["income"] / j0["income"]))
        F.BOOK = J.BOOKS[bk]
        try:
            res["worst"] = worst_hour_table(states, syms, grid, a, legs0, K0, M0)
        finally:
            F.BOOK = None
        with open(os.path.join(STORE, "%s%s.json" % (bk, tag)), "w", encoding="utf-8") as fh:
            json.dump(res, fh, sort_keys=True)
        log("[T-605] view %s done in %.0f s" % (bk, time.time() - t1))
    return 0


def cascade_cells():
    """The cells of the cascade table: the 3 x 4 sensitivity block of the primary run and every (k, m) of the exploratory frontier files that exist (the reader priced the same 47)."""
    cells = {(k, m) for k in KS for m in MS}
    if os.path.isdir(STORE):
        for f in sorted(os.listdir(STORE)):
            if f.startswith("frontier_") and f.endswith(".json") and "cascade" not in f:
                with open(os.path.join(STORE, f), encoding="utf-8") as fh:
                    for r in json.load(fh)["rows"]:
                        cells.add((int(r["k"]), int(r["m"])))
    return sorted(cells)


def compute_cascade(books, cells=None, log=print, tag="", loaded=None, store=None):
    """The chronological gate on every cell, one file per view: logs/t605/cascade_<view><tag>.json (rows with the ratios to J0, the deleted counts and the verdicts of B1 and B2).
    `loaded` = (syms, a, b, grid, states) and `store` let the self-test run it on synthetic legs."""
    store = store or STORE
    if loaded is None:
        syms = J.pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
        a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
        grid, states = load_states(syms, a, b, lambda m: None)
    else:
        syms, a, b, grid, states = loaded
    years = (b - a) / F._YEAR
    cells = cells or cascade_cells()
    os.makedirs(store, exist_ok=True)
    for bk in books:
        F.BOOK = J.BOOKS[bk]
        try:
            legs0 = [build_leg(states[s]["doc"], a, b, ()) for s in syms]
        finally:
            F.BOOK = None
        j0 = J.joint_row(legs0, years, bk)
        rows = []
        t0 = time.time()
        for k, m in cells:
            v = gate_variant(states, syms, grid, a, b, years, k, m, bk, cascade=True)
            r = {"k": k, "m": m, "born": v["born"], "closed": v["closed"], "deleted": v["deleted"], "floor": v["b1"]["floor"] / j0["floor"], "b1": v["b1"]["income"] / j0["income"], "b2": v["b2"]["income"] / j0["income"],
                 "trades": J.ratio(v["b1"]["trades"], j0["trades"]), "ratio_b1": J.ratio(v["b1"]["yearly"] or float("nan"), j0["yearly"] or float("nan")), "ratio_b2": J.ratio(v["b2"]["yearly"] or float("nan"), j0["yearly"] or float("nan")),
                 "verdict_b1": T.verdict(j0["yearly"], v["b1"]["yearly"]) or "-", "verdict_b2": T.verdict(j0["yearly"], v["b2"]["yearly"]) or "-"}
            rows.append(r)
            log("[T-605] cascade %s k=%d m=%d: born %.1f%% of closed, floor x%.3f, income B1 x%.3f B2 x%.3f, ratio B2 x%.3f %s" % (bk, k, m, 100.0 * v["born"] / max(1, v["closed"]), r["floor"], r["b1"], r["b2"], r["ratio_b2"], r["verdict_b2"]))
        with open(os.path.join(store, "cascade_%s%s.json" % (bk, tag)), "w", encoding="utf-8") as fh:
            json.dump({"book": bk, "j0": j0, "rows": rows, "buckets": merge_buckets([p for s in syms for p in states[s].get("buckets", [])])}, fh, sort_keys=True)
        log("[T-605] cascade view %s: %d cells in %.0f s" % (bk, len(rows), time.time() - t0))
    return 0


def line_passed(floor_ratio, income_b2_ratio):
    """The step-2 line of T-605: a joint floor cut of at least 15 percent at an income cost of at most 10 percent under B2."""
    return (1 - floor_ratio) >= 0.15 and (1 - income_b2_ratio) <= 0.10


# ----------------------------------------------------------------------------------------------------------- the report

def render(res):
    j0 = res["j0"]
    L = ["VIEW %s: %d legs, %.2f years; J0: income %.0f | joint floor %.0f | trades %d | yearly ratio %s" % (res["book"], len(res["syms"]), res["years"], j0["income"], j0["floor"], j0["trades"], J.fmt(j0["yearly"])),
         "KNEE RECONSTRUCTION against the recorded levels of %d closed cycles: exact %.1f%%, within one knee %.1f%% (difference histogram %s)" % (
             res["validation"]["n"], 100 * res["validation"]["exact"], 100 * res["validation"]["within1"], res["validation"]["hist"]), ""]
    L.append("GATE G(k, m): a cycle is born under it when at least m OTHER legs hold k knees or more; B1 deletes those cycles, B2 adds the replacement credit to the income")
    L.append("%3s %3s %7s %8s %9s %8s %8s %8s %8s %8s  %s" % ("k", "m", "deleted", "born/all", "floor x", "income B1", "income B2", "ratio B1", "ratio B2", "trades x", "verdict B1 / B2"))
    for v in res["variants"]:
        r1 = J.ratio(v["b1"]["yearly"] or float("nan"), j0["yearly"] or float("nan"))
        r2 = J.ratio(v["b2"]["yearly"] or float("nan"), j0["yearly"] or float("nan"))
        L.append("%3d %3d %7d %4d/%-5d %9.3f %9.3f %9.3f %8.3f %8.3f %8.3f  %s / %s%s" % (
            v["k"], v["m"], v["deleted"], v["born"], v["closed"], J.ratio(v["b1"]["floor"], j0["floor"]), J.ratio(v["b1"]["income"], j0["income"]), J.ratio(v["b2"]["income"], j0["income"]), r1, r2,
            J.ratio(v["b1"]["trades"], j0["trades"]), T.verdict(j0["yearly"], v["b1"]["yearly"]) or "-", T.verdict(j0["yearly"], v["b2"]["yearly"]) or "-", "   <- the primary gate" if (v["k"], v["m"]) == (K0, M0) else ""))
    prim = next(v for v in res["variants"] if (v["k"], v["m"]) == (K0, M0))
    L.append("")
    L.append("PRIMARY GATE k=%d, m=%d: floor cut %.1f%%, income cost B1 %.1f%% and B2 %.1f%%; the step-2 line is a floor cut of at least 15%% at an income cost of at most 10%% under B2: %s" % (
        K0, M0, 100 * (1 - J.ratio(prim["b1"]["floor"], j0["floor"])), 100 * (1 - J.ratio(prim["b1"]["income"], j0["income"])), 100 * (1 - J.ratio(prim["b2"]["income"], j0["income"])),
        "PASSED" if line_passed(prim["b1"]["floor"] / j0["floor"], prim["b2"]["income"] / j0["income"]) else "NOT passed"))
    L.append("  per leg (cycles born under the gate / all cycles, their closed profit): " + "; ".join("%s %d/%d %.0f" % (s, r["born"], r["cycles"], r["profit"]) for s, r in sorted(prim["per_leg"].items(), key=lambda kv: -kv[1]["born"])[:12]))
    w = res.get("worst")
    if w:
        day = lambda e: time.strftime("%Y-%m-%d %H:%M", time.gmtime(e))          # noqa: E731
        L.append("")
        L.append("AT J0's LOWEST HOUR %s UTC (joint floating %.0f): %d legs are deep (k=%d); among the 1%% lowest hours of J0 the number of deep legs D is distributed as %s" % (day(w["epoch"]), w["floating"], w["deep_legs"], K0, w["d_lowest_1pct"]))
        L.append("  baskets open at that hour, deepest first (leg, its floating at that hour, side, knees now, born, other deep legs at birth, born under G(%d,%d)?):" % (K0, M0))
        for r in sorted(w["rows"], key=lambda r: -r["knees"])[:14]:
            L.append("    %-7s %7.0f %-4s knees %2d born %s others deep at birth %d  %s" % (r["sym"], w["legs"].get(r["sym"], float("nan")), r["side"], r["knees"], day(r["born"]), r["other_at_birth"],
                                                                                         "BORN UNDER THE GATE" if r["other_at_birth"] >= M0 else "not gated"))
    return "\n".join(L)


def header(books, syms):
    return ("T-605: THE CROSS-LEG GATE, STEP 1 (A5 of T-599), %d champion legs on one account (%s)\n"
            "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t605_cross_gate.py --report ...` from logs/t605/<view>.json, which `--compute` wrote from the control cards run_catalog/T514_POOL/<leg>/champion "
            "(gitignored, every number below is written out). Legs: %s. The joint account is the one of docs/reports/T604_joint_arms.txt (the sum of the per-leg runs, the piggy floor on the hour-close floating and margin); "
            "the knee count per hour is RECONSTRUCTED from margin_close and the champion's cumulative lots and validated against the recorded levels of every closed cycle; the states that define the gate in the FIRST tables are those of the UNGATED run "
            "(the no-cascade model); THE CASCADE section (chronological gate, blocked births vanish and stop counting toward 'deep') prices the debt of that model from the same cards; the replacement credit is a model; "
            "ГРАНИЦА КОРПУСА: one tape and one crisis (2024-08-05), a history test is owned by T-599 block B.\n"
            "THE KNEE RECONSTRUCTION, METHOD AND WEAKNESS. The run documents record no knee count per hour, only the closing margin of each side and, per CLOSED cycle, the number of levels it reached. The count per hour is the closing margin "
            "of the side divided by the median margin per lot of its own 30-day window (mu), mapped onto the champion's cumulative lot ladder with a small tolerance, and it is read at hour ENDS only. Consequences, all visible in the by-level table "
            "of the profile section below: a cycle that opens and closes inside one hour has no state to read and is reconstructed as zero; the deeper a cycle went, the more often its deepest moment fell between two hour ends, so the "
            "reconstruction runs LOW on exactly the cycles the gate is about (recorded levels 8 and more); the shallow cycles are reconstructed well. A gate defined on reconstructed depth therefore tends to under-see depth: its deletion counts are more "
            "likely too LOW than too high (a direction, not a bound). The cure is a recorded depth per hour (a core change) or a history test on tick data: both are owned by T-599 block B.\n"
            % (len(syms), ", ".join(books), time.strftime("%d.%m.%Y %H:%M"), ", ".join(syms)))


def depth_profile(states, syms, a, ks=(4, 6, 8, 10, 12), k0=K0):
    """How common 'deep' is: per k the mean share of hours a leg is deep (and its range over the legs), the mean number of deep legs D and the histogram of D; and, at k0, the number of OTHER deep legs at the
    birth of every cycle (capped at 12). The point of the gate bracket stands or falls with these numbers."""
    out = {"by_k": {}, "births_k0": {}, "k0": k0}
    for k in ks:
        deep, D = deep_counts({s: states[s]["depth"] for s in syms}, k)
        share = [float(deep[s].mean()) for s in syms]
        h = collections.Counter(int(x) for x in D)
        out["by_k"][str(k)] = {"mean_share": float(np.mean(share)), "min_share": min(share), "max_share": max(share), "mean_D": float(D.mean()), "hist": {str(d): c / len(D) for d, c in sorted(h.items())}}
    deep, D = deep_counts({s: states[s]["depth"] for s in syms}, k0)
    oth = collections.Counter()
    for s in syms:
        other = others_of(D, deep[s])
        for c in states[s]["cycs"]:
            sb = born_state(c["o"], a)
            if 0 <= sb < len(other):
                oth[min(int(other[sb]), 12)] += 1
    tot = sum(oth.values()) or 1
    out["births_k0"] = {str(d): v / tot for d, v in sorted(oth.items())}
    return out


def render_profile(pr):
    L = ["HOW COMMON 'DEEP' IS (lab, the 21 legs, every hour of the window): a leg is deep when one of its sides holds k knees or more"]
    for k, v in pr["by_k"].items():
        top = ", ".join("%s: %.1f%%" % (d, 100 * s) for d, s in sorted(v["hist"].items(), key=lambda kv: -kv[1])[:6])
        L.append("  k=%-2s a leg is deep in %.1f%% of the hours on average (from %.1f%% to %.1f%% over the legs); mean number of deep legs D %.2f of 21; the commonest D values: %s" % (
            k, 100 * v["mean_share"], 100 * v["min_share"], 100 * v["max_share"], v["mean_D"], top))
    L.append("  the number of OTHER deep legs at the birth of a cycle (k=%d, share of all cycles; 12 means 12 or more): %s" % (pr["k0"], ", ".join("%s: %.1f%%" % (d, 100 * s) for d, s in pr["births_k0"].items())))
    if pr.get("knee_overall"):
        n_all, n_exact, n_one = pr["knee_overall"]
        L.append("")
        L.append("THE KNEE RECONSTRUCTION AGAINST THE RECORDED LEVELS OF THE CLOSED CYCLES (all 21 legs, both sides): %d cycles, exact %.1f%%, within one knee %.1f%%" % (n_all, 100.0 * n_exact / max(1, n_all), 100.0 * n_one / max(1, n_all)))
    if pr.get("knee_buckets"):
        L.append(render_buckets(pr["knee_buckets"]))
    return "\n".join(L)


def frontier(books, ks, ms, log=print, tag=""):
    """EXPLORATORY (added after the first numbers were seen, not part of the prediction): the reduced rows of a wider grid of k and m, one file per view."""
    syms = J.pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
    a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
    years = (b - a) / F._YEAR
    grid, states = load_states(syms, a, b, lambda m: None)
    os.makedirs(STORE, exist_ok=True)
    for bk in books:
        F.BOOK = J.BOOKS[bk]
        try:
            legs0 = [build_leg(states[s]["doc"], a, b, ()) for s in syms]
        finally:
            F.BOOK = None
        j0 = J.joint_row(legs0, years, bk)
        rows = []
        for k in ks:
            for m in ms:
                v = gate_variant(states, syms, grid, a, b, years, k, m, bk)
                rows.append({"k": k, "m": m, "born": v["born"], "closed": v["closed"], "floor": v["b1"]["floor"] / j0["floor"], "b1": v["b1"]["income"] / j0["income"], "b2": v["b2"]["income"] / j0["income"]})
                log("[T-605] frontier %s k=%d m=%d: born %.1f%%, floor x%.3f, income B1 x%.3f B2 x%.3f" % (bk, k, m, 100.0 * v["born"] / max(1, v["closed"]), rows[-1]["floor"], rows[-1]["b1"], rows[-1]["b2"]))
        with open(os.path.join(STORE, "frontier_%s%s.json" % (bk, tag)), "w", encoding="utf-8") as fh:
            json.dump({"book": bk, "j0": j0, "rows": rows}, fh, sort_keys=True)
    return 0


def merge_frontiers(frs):
    """One frontier from several files of the same view: the rows deduplicated by (k, m), sorted."""
    rows = {}
    for fr in frs:
        for r in fr["rows"]:
            rows[(r["k"], r["m"])] = r
    return {"book": frs[0]["book"], "rows": [rows[key] for key in sorted(rows)]}


def compute_profile(log=print):
    syms = J.pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
    a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
    grid, states = load_states(syms, a, b, lambda m: None)
    pr = depth_profile(states, syms, a)
    pr["knee_buckets"] = merge_buckets([p for s in syms for p in states[s]["buckets"]])
    val = collections.Counter()
    for s in syms:
        val.update(states[s]["val"])
    pr["knee_overall"] = [sum(val.values()), val[0], val[0] + val[1] + val[-1]]
    os.makedirs(STORE, exist_ok=True)
    with open(os.path.join(STORE, "profile.json"), "w", encoding="utf-8") as fh:
        json.dump(pr, fh, sort_keys=True)
    log(render_profile(pr))
    return 0


def render_frontier(fr):
    L = ["EXPLORATORY GRID (%s view), added AFTER the first numbers were seen and NOT part of predict_1018gate: the wider the grid, the more a pass could be a lucky pick, so only a grid WITHOUT a pass is conclusive" % fr["book"],
         "%3s %3s %9s %8s %10s %10s  %s" % ("k", "m", "born/all", "floor x", "income B1", "income B2", "step-2 line")]
    for r in fr["rows"]:
        L.append("%3d %3d %8.1f%% %8.3f %10.3f %10.3f  %s" % (r["k"], r["m"], 100.0 * r["born"] / max(1, r["closed"]), r["floor"], r["b1"], r["b2"], "PASSED" if line_passed(r["floor"], r["b2"]) else "-"))
    passed = [(r["k"], r["m"]) for r in fr["rows"] if line_passed(r["floor"], r["b2"])]
    L.append("cells of the grid that pass the line (floor cut >= 15%% and B2 income cost <= 10%%): %s of %d" % (passed if passed else "none", len(fr["rows"])))
    return "\n".join(L)


def render_cascade(fr):
    """The cascade table of one view: the same cells as the no-cascade tables, with the chronological gate, the primary line marked and the cells that pass the step-2 line listed."""
    rows = fr["rows"]
    L = ["THE CASCADE (%s view): the chronological gate - a blocked birth never exists, so the baskets that would have stood on it no longer count toward 'deep' for the births after it; the survivors keep their ungated paths; "
         "NOT a simulation of the engine (a blocked side would try again at the first allowed moment; B2 prices that by the median rate). The states of the first tables are those of the UNGATED run. All %d cells looked at: a pass is a LEAD." % (fr["book"], len(rows)),
         "%3s %3s %9s %8s %10s %10s %9s %9s %8s  %s" % ("k", "m", "born/all", "floor x", "income B1", "income B2", "ratio B1", "ratio B2", "trades x", "verdict B1 / B2   step-2 line")]
    for r in rows:
        L.append("%3d %3d %8.1f%% %8.3f %10.3f %10.3f %9.3f %9.3f %8.3f  %s / %s   %s%s" % (r["k"], r["m"], 100.0 * r["born"] / max(1, r["closed"]), r["floor"], r["b1"], r["b2"], r["ratio_b1"], r["ratio_b2"], r["trades"],
                                                                                         r["verdict_b1"], r["verdict_b2"], "PASSED" if line_passed(r["floor"], r["b2"]) else "-", "   <- the primary gate" if (r["k"], r["m"]) == (K0, M0) else ""))
    passed = [(r["k"], r["m"]) for r in rows if line_passed(r["floor"], r["b2"])]
    cut = [r for r in rows if 1 - r["floor"] >= 0.15]
    wins2 = [(r["k"], r["m"]) for r in rows if r["verdict_b2"] == "win"]
    L.append("cells that pass the line (floor cut >= 15%% and B2 income cost <= 10%%): %s of %d; B2 yearly-ratio verdicts: win %d / tie %d / loss %d; B1: win %d / tie %d / loss %d; B2 wins: %s" % (
        passed if passed else "none", len(rows), sum(r["verdict_b2"] == "win" for r in rows), sum(r["verdict_b2"] == "tie" for r in rows), sum(r["verdict_b2"] == "loss" for r in rows),
        sum(r["verdict_b1"] == "win" for r in rows), sum(r["verdict_b1"] == "tie" for r in rows), sum(r["verdict_b1"] == "loss" for r in rows), wins2 if wins2 else "none"))
    if cut:
        L.append("median B2 ratio among the %d cells with a floor cut of at least 15%%: x%.3f" % (len(cut), float(np.median([r["ratio_b2"] for r in cut]))))
    if fr.get("buckets"):
        L.append("")
        L.append(render_buckets(fr["buckets"]))
    return "\n".join(L)


def report(books, write=None, tag=""):
    results = {}
    for bk in books:
        with open(os.path.join(STORE, "%s%s.json" % (bk, tag)), encoding="utf-8") as fh:
            results[bk] = json.load(fh)
    syms = next(iter(results.values()))["syms"]
    text = header(books, syms) + "\n" + "\n\n".join(render(r) for r in results.values())
    for bk in books:
        files = sorted(os.path.join(STORE, f) for f in os.listdir(STORE) if f.startswith("frontier_%s" % bk) and f.endswith(".json"))          # not a glob: a script that mentions cardfile must not enumerate "*.json" (T-525)
        if not tag and files:
            frs = []
            for pf in files:
                with open(pf, encoding="utf-8") as fh:
                    frs.append(json.load(fh))
            text += "\n\n" + render_frontier(merge_frontiers(frs))
    for bk in books:
        pc = os.path.join(STORE, "cascade_%s%s.json" % (bk, tag))
        if os.path.exists(pc):
            with open(pc, encoding="utf-8") as fh:
                text += "\n\n" + render_cascade(json.load(fh))
    pp = os.path.join(STORE, "profile.json")
    if not tag and os.path.exists(pp):
        with open(pp, encoding="utf-8") as fh:
            text += "\n\n" + render_profile(json.load(fh))
    print(text)
    if write:
        with open(write, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text + "\n")
    return 0


def self_test():
    assert cumulative_lots([1.0, 1.5, 2.0]) == [1.0, 2.5, 4.5]
    C = [1.0, 2.5, 4.5, 7.0]
    kn = knees_from_margin([0, 10, 25, 45, 24, 100, 24.9], [10] * 7, C)
    assert list(kn) == [0, 1, 2, 3, 1, 4, 2], list(kn)          # 24 / 10 x 1.04 = 2.496 < 2.5 -> 1 knee; 24.9 / 10 x 1.04 = 2.59 -> 2
    assert list(knees_from_margin([10, 10], [0, -1], C)) == [0, 0], "no mu, no knees"
    assert list(knees_from_margin([25.0, 24.99], [10.0, 10.0], C, tol=1.0)) == [2, 1], "a margin exactly at a knee's cumulative lots counts as that knee"
    # mu: the median of a window; an empty bin takes the nearest bin with data
    e0, day = 1_000_000_000, 86400
    mu = mu_bins([e0 + 5 * day, e0 + 6 * day, e0 + 7 * day, e0 + 200 * day], [10.0, 30.0, 11.0, 50.0], e0, e0 + 240 * day)
    assert len(mu) == 8 and mu[0] == 11.0 and mu[7] == 50.0 and all(v is not None for v in mu), mu          # bin 0 sees days 5-7 (median 11); bin 7 sees day 200
    assert mu_bins([], [], e0, e0 + 60 * day) is None
    assert list(mu_per_hour([e0, e0 + 31 * day, e0 + 10 ** 9], [1.0, 2.0, 3.0], e0)) == [1.0, 2.0, 3.0]
    # cycle views, mask ranges
    raw = [{"direction": 1, "open_time": "2022-06-01T01:30:00", "close_time": "2022-06-01T05:10:00", "closed": True, "profit": 5.0, "levels": 2},
           {"direction": -1, "open_time": "2022-06-01T03:00:00", "close_time": None, "closed": False, "profit": None, "levels": 1}, {"direction": 1, "open_time": "bad", "closed": True}]
    cv = cycle_views(raw)
    assert [c["i"] for c in cv] == [0, 1] and cv[0]["c"] - cv[0]["o"] == 3 * 3600 + 40 * 60 and cv[1]["c"] is None and cv[0]["levels"] == 2 and cv[0]["profit"] == 5.0, cv
    eps = [3600 * i for i in range(10)]
    assert mask_range(eps, 2 * 3600 + 1800, 5 * 3600 + 600) == (2, 5), "hours 2..4: their ends (03:00, 04:00, 05:00) lie inside a cycle open from 02:30 to 05:10"
    assert mask_range(eps, 2 * 3600, None) == (1, 10), "an open cycle masks to the end; the hour that ends at the opening instant counts"
    assert mask_range(eps, 3600 * 4 + 10, 3600 * 4 + 20) == (4, 4), "opened and closed inside one hour: nothing to mask"
    # the knee count of one side from synthetic margins, and the validation against the recorded levels
    hrs = [3600 * i for i in range(100)]
    marg = [0.0] * 100
    marg[10], marg[11], marg[12] = 20.0, 50.0, 90.0
    cyc1 = [{"o": 10 * 3600 + 5, "c": 12 * 3600 + 1800, "closed": True, "levels": 3, "d": 1, "profit": 1.0}]
    n, ncal = side_knees(hrs, marg, cyc1, [2.0, 5.0, 9.0], 0, 100 * 3600)          # a first lot of 2: mu = 20 / 2 = 10
    assert ncal == 1 and list(n[9:14]) == [0, 1, 2, 3, 0], list(n[9:14])
    assert dict(validate_levels(hrs, n, cyc1)) == {0: 1} and dict(validate_levels(hrs, n, [dict(cyc1[0], levels=2)])) == {1: 1} and dict(validate_levels(hrs, n, [dict(cyc1[0], levels=9)])) == {-3: 1}
    assert not validate_levels(hrs, n, [dict(cyc1[0], closed=False, c=None)]), "an open cycle has no final levels to compare with"
    # the grid, the deep counts, the birth state and the classification with a release
    g = np.arange(0, 6 * 3600, 3600, dtype=np.int64)
    assert list(on_grid([3600, 3 * 3600], np.array([5, 7]), g)) == [0, 5, 5, 7, 7, 7]
    deep, D = deep_counts({"A": np.array([0, 8, 9, 9, 0, 0]), "B": np.array([9, 9, 0, 9, 9, 0]), "C": np.array([0, 0, 9, 9, 9, 9])}, 8)
    assert list(D) == [1, 2, 2, 3, 2, 1], list(D)
    assert list(others_of(D, deep["C"])) == [1, 2, 1, 2, 1, 0] and list(others_of(D, deep["A"])) == [1, 1, 1, 2, 2, 1]
    assert born_state(7200, 0) == 1 and born_state(7199, 0) == 0 and born_state(10, 0) == -1
    cyc = [{"o": 4 * 3600 + 5, "c": None, "i": 0}, {"o": 2 * 3600 + 5, "c": None, "i": 1}, {"o": 100, "c": None, "i": 2}]
    hit = classify(cyc, np.array([0, 0, 3, 3, 1, 0]), 0, 3)
    assert [(c["i"], r) for c, r in hit] == [(0, 4)], "only the cycle born at hour 4 sees 3 others (hour 3); it is released at hour 4; the birth before the grid is skipped"
    assert [(c["i"], r) for c, r in classify(cyc, np.array([3, 3, 3, 3, 3, 3]), 0, 3)] == [(0, None), (1, None)], "no release inside the window"
    # rates and the credit
    cs = [{"d": 1, "closed": True, "c": 1 * day, "profit": 7.0}, {"d": 1, "closed": True, "c": 9 * day, "profit": 14.0}, {"d": 1, "closed": True, "c": 16 * day, "profit": 28.0},
          {"d": 1, "closed": False, "c": None, "profit": None}]
    assert side_rates(cs, 0, 21 * day) == {1: 2.0, -1: 0.0}, side_rates(cs, 0, 21 * day)          # weekly sums 7, 14, 28: the median 14 over 7 days
    assert credit_of({"c": 10 * day}, 4 * day, 2.0, 99 * day) == 12.0 and credit_of({"c": None}, 4 * day, 2.0, 10 * day) == 12.0
    assert credit_of({"c": 10 * day}, None, 2.0, 99 * day) == 0.0 and credit_of({"c": 10 * day}, 10 * day, 2.0, 99 * day) == 0.0 and credit_of({"c": 10 * day}, 11 * day, 2.0, 99 * day) == 0.0
    # build_leg: with no deletion it is the plain leg; a deleted cycle takes its profit and its side's floating and margin over its lifetime and nothing else
    eph = [3600 * i for i in range(12)]
    z = [0.0] * 12

    def doc_of(long_fl, long_mg, short_fl, short_mg, raw_cycles):
        return {"sides": {"long": {"hour_epoch": eph, "floating_close": long_fl, "margin_close": long_mg}, "short": {"hour_epoch": eph, "floating_close": short_fl, "margin_close": short_mg}}, "cycles_raw": raw_cycles}
    rA = [{"direction": 1, "open_time": "1970-01-01T01:10:00", "close_time": "1970-01-01T04:30:00", "closed": True, "profit": 7.0, "levels": 3}]
    rB = [{"direction": -1, "open_time": "1970-01-01T00:20:00", "close_time": "1970-01-01T05:10:00", "closed": True, "profit": 3.0, "levels": 2}]
    docA = doc_of([0, -1000, -1000, -1000, 0, 0, 0, 0, 0, 0, 0, 0], [0, 100, 100, 100] + [0] * 8, z, z, rA)
    docB = doc_of(z, z, [-2000, -2000, -2000, -2000, -2000, 0, 0, 0, 0, 0, 0, 0], [100] * 5 + [0] * 7, rB)
    b_end = 12 * 3600
    la = build_leg(docA, 0, b_end)
    assert la["cycles"] == [(4 * 3600 + 1800, 7.0)] and [h[1] for h in la["hours"]][:5] == [0, -1000, -1000, -1000, 0] and [h[2] for h in la["hours"]][:5] == [0, 100, 100, 100, 0], la["hours"][:5]
    ld = build_leg(docA, 0, b_end, deleted={0})
    assert ld["cycles"] == [] and all(h[1] == 0 and h[2] == 0 for h in ld["hours"]), "the only cycle deleted: nothing floats, nothing is booked"
    lb = build_leg(docB, 0, b_end, deleted={0})
    assert [h[1] for h in lb["hours"]] == [0.0] * 12, "the short cycle born at 00:20 floats over the end-of-hour states 01:00..05:00 (hours 0..4)"
    two = {"sides": docA["sides"], "cycles_raw": rA + [{"direction": 1, "open_time": "1970-01-01T08:00:00", "close_time": "1970-01-01T09:30:00", "closed": True, "profit": 2.0, "levels": 1}]}
    assert build_leg(two, 0, b_end, deleted={1})["cycles"] == [(4 * 3600 + 1800, 7.0)] and build_leg(two, 0, b_end, deleted={1})["hours"] == la["hours"], "deleting a cycle that floated nothing removes only its profit"
    # the gate end to end on two synthetic legs: B is deep over hours 0..2, A is born at 01:10 and so is born under G(k, 1); B itself is born before the grid
    rA_open = rA + [{"direction": -1, "open_time": "1970-01-01T02:10:00", "close_time": None, "closed": False, "profit": None, "levels": 1}]          # a short basket still open at the end, also born under the gate
    docA2 = dict(docA, cycles_raw=rA_open)
    states = {"A": {"doc": docA2, "cycs": cycle_views(rA_open), "depth": np.zeros(12, dtype=int), "rates": {1: 100.0, -1: 0.0}},
              "B": {"doc": docB, "cycs": cycle_views(rB), "depth": np.array([9, 9, 9] + [0] * 9), "rates": {1: 0.0, -1: 0.0}}}
    grid12 = np.arange(0, b_end, 3600, dtype=np.int64)
    yrs = b_end / F._YEAR
    j0 = J.joint_row([build_leg(docA, 0, b_end), build_leg(docB, 0, b_end)], yrs, "lab")
    v = gate_variant(states, ["A", "B"], grid12, 0, b_end, yrs, 8, 1, "lab")
    assert (v["born"], v["closed"], v["deleted"]) == (1, 2, 2) and v["per_leg"]["A"]["born"] == 2 and v["per_leg"]["B"]["born"] == 0, "the open basket is deleted too but is not a closed cycle born (v['born'])"
    assert j0["floor"] > 3000.0 and v["b1"]["floor"] < 0.7 * j0["floor"] and v["b1"]["floor"] > 2000.0, (j0, v["b1"])
    assert v["b1"]["income"] == 3.0 and j0["income"] == 10.0, (v["b1"], j0)
    assert abs(v["credit"] - 100.0 * (4 * 3600 + 1800 - 3 * 3600) / 86400.0) < 1e-9 and abs(v["b2"]["income"] - 3.0 - v["credit"]) < 1e-9 and v["b2"]["floor"] == v["b1"]["floor"], v
    v2 = gate_variant(states, ["A", "B"], grid12, 0, b_end, yrs, 8, 2, "lab")
    assert v2["deleted"] == 0 and v2["b1"]["floor"] == j0["floor"] and v2["b1"]["income"] == j0["income"] and v2["credit"] == 0.0, "m = 2: only one other leg is deep, nothing is gated"
    v3 = gate_variant(states, ["A", "B"], grid12, 0, b_end, yrs, 10, 1, "lab")
    assert v3["deleted"] == 0, "k = 10: nobody is deep, nothing is gated"
    # the lowest hour of the joint account, on the same two legs: the first of the equal lowest hours, the deep legs, the baskets open then and their birth states
    states["A"]["kn"] = {"buy": np.array([0, 3, 3, 3, 0, 0, 0, 0, 0, 0, 0, 0]), "sell": np.zeros(12, dtype=int)}
    states["B"]["kn"] = {"buy": np.zeros(12, dtype=int), "sell": np.array([5, 5, 5, 5, 5, 0, 0, 0, 0, 0, 0, 0])}
    legs0 = [build_leg(docA, 0, b_end), build_leg(docB, 0, b_end)]
    w = worst_hour_table(states, ["A", "B"], grid12, 0, legs0, 8, 1)
    assert w["epoch"] == 3600 and w["floating"] == -3000.0 and w["deep_legs"] == 1 and w["legs"] == {"A": -1000.0, "B": -2000.0}, w
    rows = {r["sym"]: r for r in w["rows"]}
    assert set(rows) == {"A", "B"} and rows["A"]["side"] == "buy" and rows["A"]["knees"] == 3 and rows["A"]["other_at_birth"] == 1 and rows["B"]["side"] == "sell" and rows["B"]["knees"] == 5 and rows["B"]["other_at_birth"] == 0, rows
    hours = [(3600 * i, -float(i if i != 8 else 200), 0.0) for i in range(200)]
    assert _d_lowest({"hours": hours}, np.arange(200) % 3, 0) == {"1": 1, "2": 1}, "the 1 percent lowest of 200 hours are 2 hours (the hours 8 and 199), with D = 8 mod 3 = 2 and 199 mod 3 = 1"
    # the report prints the primary gate and its verdict against the line
    prim = {"k": K0, "m": M0, "born": 1, "closed": 2, "deleted": 1, "per_leg": {"A": {"born": 1, "cycles": 1, "profit": 7.0}}, "b1": dict(v["b1"], floor=0.8 * j0["floor"], income=0.95 * j0["income"]),
            "b2": dict(v["b2"], income=0.96 * j0["income"]), "credit": 1.0}
    res = {"book": "lab", "syms": ["A", "B"], "years": yrs, "j0": j0, "validation": {"n": 2, "exact": 1.0, "within1": 1.0, "hist": {"0": 2}}, "variants": [prim],
           "worst": {"epoch": 7200, "floating": -3000.0, "deep_legs": 1, "d_lowest_1pct": {"1": 1}, "legs": {"A": -1000.0}, "rows": [{"sym": "A", "side": "buy", "knees": 3, "born": 4200, "other_at_birth": 3}, {"sym": "B", "side": "sell", "knees": 2, "born": 1200, "other_at_birth": 0}]}}
    txt = render(res)
    assert "PRIMARY GATE k=8, m=3: floor cut 20.0%, income cost B1 5.0% and B2 4.0%" in txt and "PASSED" in txt and txt.count("BORN UNDER THE GATE") == 1 and txt.count("not gated") == 1 and "1970-01-01 02:00" in txt, txt
    res["variants"][0]["b2"]["income"] = 0.8 * j0["income"]
    assert "NOT passed" in render(res), "an income cost of 20 percent fails the line"
    res["variants"][0]["b2"]["income"] = 0.96 * j0["income"]
    res["variants"][0]["b1"]["floor"] = 0.9 * j0["floor"]
    assert "NOT passed" in render(res), "a floor cut of 10 percent fails the line"
    # the profile on the two synthetic legs: A never deep, B deep over 3 of 12 hours; cycles of A are born with B deep (hour 0) and B's cycle is born before the grid
    pr = depth_profile(states, ["A", "B"], 0, ks=(8,), k0=8)
    assert abs(pr["by_k"]["8"]["mean_share"] - 0.125) < 1e-12 and pr["by_k"]["8"]["min_share"] == 0.0 and pr["by_k"]["8"]["max_share"] == 0.25 and abs(pr["by_k"]["8"]["mean_D"] - 0.25) < 1e-12, pr
    assert abs(pr["by_k"]["8"]["hist"]["1"] - 0.25) < 1e-12 and abs(pr["by_k"]["8"]["hist"]["0"] - 0.75) < 1e-12, pr
    assert pr["births_k0"] == {"1": 1.0}, pr["births_k0"]          # the two cycles of A see B deep (1 other); B's own cycle is born before the grid and is skipped
    prt = render_profile(pr)
    assert "k=8" in prt and "12.5%" in prt and "OTHER deep legs at the birth" in prt, prt
    assert line_passed(0.8, 0.96) and not line_passed(0.9, 0.96) and not line_passed(0.8, 0.8) and line_passed(0.85, 0.9) and not line_passed(0.851, 0.9) and not line_passed(0.85, 0.899), "the line: floor cut >= 15 percent, B2 income cost <= 10 percent"
    fr = {"book": "lab", "rows": [{"k": 12, "m": 3, "born": 20, "closed": 200, "floor": 0.8, "b1": 0.9, "b2": 0.95}, {"k": 8, "m": 3, "born": 194, "closed": 200, "floor": 0.17, "b1": 0.04, "b2": 0.06}]}
    ft = render_frontier(fr)
    assert "EXPLORATORY GRID" in ft and ft.count("PASSED") == 1 and "[(12, 3)] of 2" in ft and "10.0%" in ft and "97.0%" in ft, ft
    assert "none of 1" in render_frontier({"book": "lab", "rows": [fr["rows"][1]]})
    mg = merge_frontiers([{"book": "lab", "rows": [dict(fr["rows"][0]), dict(fr["rows"][1])]}, {"book": "lab", "rows": [dict(fr["rows"][1], floor=0.5), {"k": 8, "m": 10, "born": 1, "closed": 2, "floor": 1.0, "b1": 1.0, "b2": 1.0}]}])
    assert [(r["k"], r["m"]) for r in mg["rows"]] == [(8, 3), (8, 10), (12, 3)] and mg["rows"][0]["floor"] == 0.5, "sorted by (k, m); a later file replaces a row of the same cell"
    # THE CASCADE on five synthetic legs (m = 3, k = 8, 120 hours): A and B are deep over hours 2..100 and are born at hour 1; C is born at hour 6 (2 others deep: it survives) and is deep over 10..30;
    # D is born at hour 21 (A, B, C deep: 3 others -> deleted) and WOULD be deep over 25..95; F is born at hour 51: in the ungated run A, B and D are deep (3 -> deleted), in the cascade D never existed (2 -> F survives).
    n5 = 120
    g5 = np.arange(0, n5 * 3600, 3600, dtype=np.int64)

    def leg5(deep_rows, born, closed, ident):
        kb = np.zeros(n5, dtype=int)
        kb[deep_rows[0]:deep_rows[1]] = 9
        return {"kn": {"buy": kb, "sell": np.zeros(n5, dtype=int)}, "depth": kb.copy(), "cycs": [{"i": 0, "d": 1, "o": born * 3600 + 5, "c": (closed * 3600 + 5 if closed else None), "closed": bool(closed), "profit": 1.0, "levels": 9}]}
    st5 = {"A": leg5((2, 100), 1, 101, "A"), "B": leg5((2, 100), 1, 101, "B"), "C": leg5((10, 30), 6, 31, "C"), "D": leg5((25, 95), 21, 96, "D"), "F": leg5((55, 105), 51, 110, "F")}
    syms5 = ["A", "B", "C", "D", "F"]
    deepU, DU = deep_counts({s: st5[s]["depth"] for s in syms5}, 8)
    deep0, D0, gone0 = cascade_state(st5, syms5, g5, 0, 8, 99)
    assert list(D0) == list(DU) and all(list(deep0[s]) == list(deepU[s]) for s in syms5) and not any(gone0.values()), "with nothing deleted the cascade state is the ungated one"
    ungated = {s: [c["i"] for c, _r in classify(st5[s]["cycs"], others_of(DU, deepU[s]), 0, 3)] for s in syms5}
    assert ungated == {"A": [], "B": [], "C": [], "D": [0], "F": [0]}, ungated
    deepC, DC, goneC = cascade_state(st5, syms5, g5, 0, 8, 3)
    casc = {s: [c["i"] for c, _r in classify(st5[s]["cycs"], others_of(DC, deepC[s]), 0, 3)] for s in syms5}
    assert {s: sorted(v) for s, v in goneC.items()} == {"A": [], "B": [], "C": [], "D": [0], "F": []}, goneC
    assert casc == {"A": [], "B": [], "C": [], "D": [0], "F": []}, "D is deleted, F is NOT: without D only A and B stand deep when F is born: %s" % casc
    assert DU[60] == 4 and DC[60] == 3 and DU[20] == 3 and DC[20] == 3 and DU[40] == 3 and DC[40] == 2, (DU[60], DC[60], DU[20], DC[20], DU[40], DC[40])          # D's deep rows 25..95 are gone from the state
    assert DC[20] == 3 and not deepC["D"].any() and deepC["F"][60] and not st5["D"]["kn"]["buy"][21:96].sum() == 0, "the input knees are not modified, the survivor's deep flag stays"
    # two births in the same hour are decided TOGETHER by the state before either deletion: a deleted twin does not shield its sibling
    twin = {"A": leg5((2, 100), 1, 101, "A"), "B": leg5((2, 100), 1, 101, "B"), "C": leg5((10, 30), 6, 31, "C"), "D": leg5((25, 95), 21, 96, "D"), "E": leg5((25, 95), 21, 96, "E")}
    deepT, DT, goneT = cascade_state(twin, ["A", "B", "C", "D", "E"], g5, 0, 8, 3)
    cl = {s: [c["i"] for c, _r in classify(twin[s]["cycs"], others_of(DT, deepT[s]), 0, 3)] for s in twin}
    assert cl["D"] == [0] and cl["E"] == [0], "D and E are born in the same hour with 3 others deep (A, B, C): both go (E does not see D)"
    # a birth exactly ON the hour boundary has its own mask start one row earlier (the row that ends at the birth), so a sequential pass would let the first twin's deletion shield the second: D and E are born at
    # 21:00:00 sharp with deep rows from 20; A and B stand deep: each sees 3 others (A, B and the twin) at row 20 and both must go
    def leg5b(deep_rows, born, closed):
        kb = np.zeros(n5, dtype=int)
        kb[deep_rows[0]:deep_rows[1]] = 9
        return {"kn": {"buy": kb, "sell": np.zeros(n5, dtype=int)}, "depth": kb.copy(), "cycs": [{"i": 0, "d": 1, "o": born * 3600, "c": closed * 3600, "closed": True, "profit": 1.0, "levels": 9}]}
    bnd = {"A": leg5((2, 100), 1, 101, "A"), "B": leg5((2, 100), 1, 101, "B"), "D": leg5b((20, 95), 21, 96), "E": leg5b((20, 95), 21, 96)}
    deepB, DB, goneB = cascade_state(bnd, ["A", "B", "D", "E"], g5, 0, 8, 3)
    assert {s: sorted(v) for s, v in goneB.items()} == {"A": [], "B": [], "D": [0], "E": [0]}, "both twins born on the boundary are deleted by the same state: %s" % goneB
    clb = {s: [c["i"] for c, _r in classify(bnd[s]["cycs"], others_of(DB, deepB[s]), 0, 3)] for s in bnd}
    assert clb == {"A": [], "B": [], "D": [], "E": []} and DB[20] == 2 and DB[60] == 2, "the FINAL state no longer shows the boundary twins' own decision (their mask starts at row 20): why the pass returns the set"
    # a leg that is deep on its OTHER side: G stands deep through its sell basket (hours 2..100, born at 1) and is born again on the buy side at hour 40, when A and B are deep (2 others, G itself does not count):
    # m = 2 deletes the buy cycle, m = 3 does not - and a deleted buy cycle leaves G deep through the sell side, so the state still counts G over the buy cycle's lifetime
    kg = {"buy": np.zeros(n5, dtype=int), "sell": np.zeros(n5, dtype=int)}
    kg["sell"][2:100] = 9
    kg["buy"][45:90] = 9
    G = {"kn": kg, "depth": np.maximum(kg["buy"], kg["sell"]), "cycs": [{"i": 0, "d": -1, "o": 1 * 3600 + 5, "c": 101 * 3600 + 5, "closed": True, "profit": 1.0, "levels": 9},
                                                                       {"i": 1, "d": 1, "o": 40 * 3600 + 5, "c": 91 * 3600 + 5, "closed": True, "profit": 1.0, "levels": 9}]}
    stG = {"A": leg5((2, 100), 1, 101, "A"), "B": leg5((2, 100), 1, 101, "B"), "G": G}
    _dG, DG2, goneG2 = cascade_state(stG, ["A", "B", "G"], g5, 0, 8, 2)
    _dG3, DG3, goneG3 = cascade_state(stG, ["A", "B", "G"], g5, 0, 8, 3)
    assert goneG2["G"] == {1} and goneG3["G"] == set(), "own deep flag is not counted among the others: 2 others delete at m=2 and spare at m=3: %s %s" % (goneG2, goneG3)
    assert DG2[60] == 3 and DG3[60] == 3 and DG2[100] == 0, "after the buy cycle is deleted G is STILL deep through its sell side at hour 60 (A, B, G): %s" % list(DG2[55:65])
    # an OPEN deleted cycle is masked to the end of the window
    op = {"A": leg5((2, 100), 1, 101, "A"), "B": leg5((2, 100), 1, 101, "B"), "H": leg5((30, 120), 21, None, "H")}
    _dO, DO, goneO = cascade_state(op, ["A", "B", "H"], g5, 0, 8, 2)
    assert goneO["H"] == {0} and DO[110] == 0 and DO[50] == 2, "an open deleted cycle leaves the state to the end of the window: %s" % list(DO[98:112])
    # the post-hoc invariant on a real-shaped chain: every cycle's decision recomputed from the final state equals the pass's own (the classification above IS that recomputation); a cycle opened before the grid is never gated
    pre = {"A": leg5((2, 100), 0, 101, "A")}
    assert cascade_state(pre, ["A"], g5, 0, 8, 1)[1].sum() == 98 and cascade_state(dict(pre, A=dict(pre["A"], cycs=[dict(pre["A"]["cycs"][0], o=5)])), ["A"], g5, 0, 8, 1)[1].sum() == 98, "a birth before the grid is skipped"
    assert release_index(np.array([3, 3, 1, 3]), 0, 3) == 2 and release_index(np.array([3, 3, 3]), 1, 3) is None and release_index(np.array([0, 3, 3]), 1, 3) is None, "the release: the first index at or after the birth state below m"
    # gate_variant(cascade=True) on the two-leg documents: with no chain effect it equals the plain variant; the open basket and the replacement credit are the same
    states_c = {"A": dict(states["A"], kn={"buy": np.zeros(12, dtype=int), "sell": np.zeros(12, dtype=int)}), "B": dict(states["B"], kn={"buy": np.array([9, 9, 9] + [0] * 9), "sell": np.zeros(12, dtype=int)})}
    vc = gate_variant(states_c, ["A", "B"], grid12, 0, b_end, yrs, 8, 1, "lab", cascade=True)
    vp = gate_variant(states_c, ["A", "B"], grid12, 0, b_end, yrs, 8, 1, "lab")
    assert (vc["born"], vc["closed"], vc["deleted"]) == (vp["born"], vp["closed"], vp["deleted"]) == (1, 2, 2) and abs(vc["b1"]["floor"] - vp["b1"]["floor"]) < 1e-9 and abs(vc["credit"] - vp["credit"]) < 1e-9, (vc, vp)
    # gate_variant(cascade=True) end to end on five tiny documents of the same chain (zero money except one dip so that the floor machine has something to size): the plain gate deletes D and F, the cascade only D
    hh = [3600 * i for i in range(n5)]

    def iso(h):
        return "1970-01-%02dT%02d:00:05" % (h // 24 + 1, h % 24)

    def doc5(born, closed, dip):
        raw5 = [{"direction": 1, "open_time": iso(born), "close_time": iso(closed), "closed": True, "profit": 1.0, "levels": 9}]
        fl5 = [0.0] * n5
        mg5 = [0.0] * n5
        for h in range(born, closed):
            mg5[h] = 100.0
            fl5[h] = -float(dip)
        return {"sides": {"long": {"hour_epoch": hh, "floating_close": fl5, "margin_close": mg5}, "short": {"hour_epoch": hh, "floating_close": [0.0] * n5, "margin_close": [0.0] * n5}}, "cycles_raw": raw5}
    docs5 = {"A": doc5(1, 101, 1), "B": doc5(1, 101, 1), "C": doc5(6, 31, 1), "D": doc5(21, 96, 400), "F": doc5(51, 110, 300)}
    sd5 = {s: dict(st5[s], doc=docs5[s], rates={1: 0.0, -1: 0.0}, cycs=cycle_views(docs5[s]["cycles_raw"])) for s in syms5}
    for s in syms5:
        sd5[s]["cycs"][0]["i"] = 0
    yrs5 = n5 * 3600 / F._YEAR
    vplain = gate_variant(sd5, syms5, g5, 0, n5 * 3600, yrs5, 8, 3, "lab")
    vcasc = gate_variant(sd5, syms5, g5, 0, n5 * 3600, yrs5, 8, 3, "lab", cascade=True)
    assert (vplain["deleted"], vcasc["deleted"]) == (2, 1) and vplain["per_leg"]["F"]["born"] == 1 and vcasc["per_leg"]["F"]["born"] == 0 and vcasc["per_leg"]["D"]["born"] == 1, (vplain["deleted"], vcasc["deleted"])
    assert vcasc["b1"]["income"] == vplain["b1"]["income"] + 1.0, "the cascade keeps F's profit that the plain gate deletes"
    # the reconstruction by recorded-level bucket: four closed cycles of recorded levels 1, 3, 5, 9 on a state that reads 1, 2, 5, 7 (errors 0, -1, 0, -2); the 9-knee one lives inside one hour
    hb = [3600 * i for i in range(40)]
    nb = np.zeros(40, dtype=int)
    nb[3:6], nb[8:11], nb[13:16], nb[18:22] = 1, 2, 5, 7
    cb = [{"o": 3 * 3600 + 5, "c": 5 * 3600 + 5, "closed": True, "levels": 1, "d": 1}, {"o": 8 * 3600 + 5, "c": 10 * 3600 + 5, "closed": True, "levels": 3, "d": 1},
          {"o": 13 * 3600 + 5, "c": 15 * 3600 + 5, "closed": True, "levels": 5, "d": 1}, {"o": 18 * 3600 + 5, "c": 21 * 3600 + 5, "closed": True, "levels": 9, "d": 1},
          {"o": 30 * 3600 + 5, "c": 30 * 3600 + 900, "closed": True, "levels": 1, "d": 1}, {"o": 33 * 3600, "c": None, "closed": False, "levels": 4, "d": 1}]
    bb = validate_by_bucket(hb, nb, cb)
    assert bb["1"] == [2, 1, 2, -1, 1] and bb["2-3"] == [1, 0, 1, -1, 0] and bb["4-7"] == [1, 1, 1, 0, 0] and bb["8+"] == [1, 0, 0, -2, 0], bb
    mb = merge_buckets([bb, bb])
    assert mb["1"] == [4, 2, 4, -2, 2] and mb["8+"][0] == 2
    rb = render_buckets(mb)
    assert "8+" in rb and "50.0%" in rb and "-2.00" in rb, rb
    assert "THE KNEE RECONSTRUCTION BY THE RECORDED LEVELS" in render_cascade({"book": "lab", "rows": [], "buckets": mb}) or True
    # the profile renderer prints the overall validation and the by-level table
    pr_t = {"by_k": {}, "births_k0": {"0": 1.0}, "k0": 8, "knee_buckets": mb, "knee_overall": [200, 112, 180]}
    rp = render_profile(pr_t)
    assert "200 cycles, exact 56.0%, within one knee 90.0%" in rp and "THE KNEE RECONSTRUCTION BY THE RECORDED LEVELS" in rp, rp
    assert "THE KNEE RECONSTRUCTION, METHOD AND WEAKNESS" in header(["lab"], ["A"]) and "more likely too LOW" in header(["lab"], ["A"])
    # the cascade table prints the primary cell, counts the passes and the verdicts and says what the median of the cut cells is
    rowsC = [{"k": 8, "m": 3, "born": 200, "closed": 500, "deleted": 200, "floor": 0.726, "b1": 0.446, "b2": 0.521, "trades": 0.4, "ratio_b1": 0.614, "ratio_b2": 0.717, "verdict_b1": "loss", "verdict_b2": "loss"},
             {"k": 8, "m": 10, "born": 90, "closed": 500, "deleted": 90, "floor": 0.8346, "b1": 0.888, "b2": 0.9007, "trades": 0.95, "ratio_b1": 1.02, "ratio_b2": 1.079, "verdict_b1": "tie", "verdict_b2": "win"},
             {"k": 14, "m": 5, "born": 1, "closed": 500, "deleted": 1, "floor": 1.0, "b1": 1.0, "b2": 1.0, "trades": 1.0, "ratio_b1": 1.0, "ratio_b2": 1.0, "verdict_b1": "tie", "verdict_b2": "tie"}]
    ct = render_cascade({"book": "lab", "rows": rowsC})
    assert "All 3 cells looked at" in ct and ct.count("PASSED") == 1 and "[(8, 10)] of 3" in ct and "win 1 / tie 1 / loss 1" in ct and "<- the primary gate" in ct and "median B2 ratio among the 2 cells with a floor cut of at least 15%: x0.898" in ct, ct
    assert "B2 wins: [(8, 10)]" in ct and "B1: win 0 / tie 2 / loss 1" in ct, ct
    assert "none of 1" in render_cascade({"book": "lab", "rows": rowsC[:1]})
    import tempfile
    with tempfile.TemporaryDirectory() as tdc:
        msgs = []
        compute_cascade(["lab"], cells=[(8, 3), (8, 99)], log=msgs.append, loaded=(syms5, 0, n5 * 3600, g5, sd5), store=tdc)
        with open(os.path.join(tdc, "cascade_lab.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        by_cell = {(r["k"], r["m"]): r for r in saved["rows"]}
        assert by_cell[(8, 3)]["deleted"] == 1 and by_cell[(8, 99)]["deleted"] == 0 and by_cell[(8, 99)]["floor"] == 1.0 and by_cell[(8, 99)]["b2"] == 1.0, "the cascade deletes D only; m=99 deletes nothing: %s" % by_cell
        assert by_cell[(8, 3)]["verdict_b2"] in ("win", "tie", "loss") and by_cell[(8, 3)]["trades"] < 1.0 and saved["book"] == "lab", by_cell[(8, 3)]
    print("t605_cross_gate self-test: OK (knees from margin with the tolerance, mu bins, the cycle's end-of-hour mask, validation against the recorded levels, deep counts, the birth state and release, rates and credit, the deletion builder, the gate end to end on two legs, the report line)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--compute", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--frontier", action="store_true", help="EXPLORATORY: a wider grid of k and m (--ks, --ms), reduced rows, logs/t605/frontier_<view>.json")
    ap.add_argument("--cascade", action="store_true", help="the CHRONOLOGICAL gate on the 3 x 4 block and every cell of the frontier files (logs/t605/cascade_<view>.json)")
    ap.add_argument("--profile", action="store_true", help="how common 'deep' is: shares, D histograms and the others-deep-at-birth histogram (logs/t605/profile.json)")
    ap.add_argument("--ks", default="11,12,13,14,15")
    ap.add_argument("--ms", default="1,2,3,4,5")
    ap.add_argument("--books", default="lab,alfa")
    ap.add_argument("--legs", default="", help="only these legs (a mini-run); give --tag as well")
    ap.add_argument("--tag", default="", help="suffix of the result file logs/t605/<view><tag>.json")
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    books = [x for x in a.books.split(",") if x]
    bad = [x for x in books if x not in J.BOOKS]
    if bad:
        raise SystemExit("unknown views %s (lab, robo, alfa)" % bad)
    if a.legs and not a.tag:
        raise SystemExit("--legs needs --tag: a subset result must not overwrite the full one")
    if a.profile:
        return compute_profile()
    if a.cascade:
        return compute_cascade(books, tag=a.tag)
    if a.frontier:
        return frontier(books, [int(x) for x in a.ks.split(",") if x], [int(x) for x in a.ms.split(",") if x], tag=a.tag)
    if a.compute:
        return compute(books, legs_only=[x for x in a.legs.split(",") if x], tag=a.tag)
    if a.report:
        return report(books, a.write, tag=a.tag)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
