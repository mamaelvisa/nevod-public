# -*- coding: utf-8 -*-
"""T-635: THE KELLY DEPOSIT WITH RESTARTS - zero engine, existing era documents only.

QUESTION (operator, 02.11.2026, idea 5 of 6). How much to put on an account when ruin is allowed: the account holds D = m x floor,
every TP's profit leaves at once (the PIGGY BANK, scripts/t268_mutual_aid.withdrawal_machine, mode "tp"), a stop-out loses the account
and a fresh D is put on a fresh grid. Is there any m with positive long-run growth, and which m is growth-optimal?

WHAT IT READS. The three era views of the seven live legs that T-629 reads (scripts/t629_side_burden.load over
scripts/t508_floor_levers._era_views): 'ours' = the T215 robo champion control card 2022-06-01..2026-07-15, 'early' 2010-05-20..2014-12-01,
'mid' 2015-01-20..2022-05-01 (logs/t485_hist). The survival numbers of T-531.2 (x1 / x5 / x8 -> 0 / 25 / 50 percent of the 9-leg starts)
are a binary 'floor of a 4.1-year window below m x the floor of ours' per start and do not carry the cash before a death or the restart,
so this instrument RECOMPUTES survival from the hourly curves, and T-531.2 is the cross-check (first-account survival share).

THE RESTART WITHOUT THE ENGINE (an ESTIMATE). Each side of a run carries one basket at a time (checked on the documents: no basket of a
side opens before the previous one closed). A fresh account started at time R is modelled as the original run with every basket that
opened BEFORE R removed: a side joins at its first basket opened at or after R, its floating, margin and cycles from that hour on are the
run's own. That is exactly the run's path from R if the grid's first knee after a flat moment does not depend on the history before it
(a clean start opens its first knee at once; the model waits for the side's next natural opening - up to one basket lifetime late).
Starts: the era start and then every half year while at least 2 years of the era remain (ours 5, early 6, mid 11 per leg). After a
stop-out at hour d the next account starts at d + 1 hour on the same rule. At the era end an alive account is liquidated (its equity
minus D is counted, a negative floating included).

MONEY. Per start: net = cash withdrawn by the piggy machine over all lives - D x deaths + (equity - D of the last account if alive).
The arithmetic growth rate g(m) = net / (years x D) per year relative to the deposit; a start of the era is one observation, all starts
of the era weighted equally (pooled: every start of the three eras weighted equally). The main model loses the WHOLE deposit at a
stop-out (the operator's model); the equity left at the stop-out (50 percent of margin) is reported as a sensitivity.
Kelly view: an investor holds wealth W, puts D = f x W on the account and receives each life's outcome x = (cash - D x died +
end liquidation) / D as a fraction of the deposit; long-run log growth G(f) = mean over starts of sum over lives log(1 + f x) / years,
f* = argmax G (f <= 1: the deposit cannot exceed the wealth). G* > 0 exists iff the mean x per year is positive, so the sign answer is
the same in both views; the views differ in WHERE the optimum lies.

THE OPTIMUM IS IN-SAMPLE. The growth-optimal m is the argmax over a deposit grid on the same window - not a ranking of noisy candidates
(m is one ordered knob), but still read off the data it is judged on; its transfer to the other eras is printed next to it, and no m
found here is carried anywhere without that line.

    python -X utf8 scripts/t635_kelly_restart.py --report --write docs/reports/T635_kelly_restart.txt
    python -X utf8 scripts/t635_kelly_restart.py --mini       # the judged mini-run: EURUSD on ours
    python -X utf8 scripts/t635_kelly_restart.py --self-test

table:ok - the tables are growth rates of a restart model on curve estimates, not farm arm cards; every row carries the trades.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import io
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
HIST = ("early", "mid")
SIDES = ("long", "short")
PORT = "PORT7"
YEAR = 365.25 * 86400
HOUR = 3600
STEP = 182.625 * 86400          # a new start every half year
MIN_LEFT = 2.0 * YEAR           # a start needs at least two years of the era ahead of it
MULTS = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0, 20.0, 25.0, 32.0, 40.0, 50.0)
SHOW = (1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0)
BAND = 0.8                      # the band of the optimum: grid multiples whose growth is at least 80 percent of the best
MAX_DEATHS = 400                # a path that dies this often is cut (reported, never silently)
CACHE = os.path.join(ROOT, "logs", "t635_cache.pkl")


def _ep(s) -> int:
    if isinstance(s, (int, float)):
        return int(s)
    return int(dt.datetime.fromisoformat(str(s)[:19]).replace(tzinfo=dt.timezone.utc).timestamp())


def _day(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d")


# ----------------------------------------------------------------------------- the restart model
def arrays(doc: dict) -> dict:
    """The per-side hourly columns of an era document (closed hours carry the last live floating and margin, as t508 _leg does) and the
    baskets of each side as (open epoch, close epoch or None, profit, knees)."""
    import t354_short_ladder as S
    import closed_hours as CH
    sd = doc["sides"]
    ep = [int(e) for e in (sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"] or [])]
    car = {k: S.carry_floating(sd[k]["floating_close"]) for k in SIDES}
    mc = {k: CH.carried(sd[k]["margin_close"]) for k in SIDES}
    return {"ep": ep, "car": car, "mc": mc, "bask": baskets(doc), "a": _ep(doc["window"][0]), "b": _ep(doc["window"][1])}


def baskets(doc: dict) -> dict:
    out = {k: [] for k in SIDES}
    for c in doc.get("cycles_raw") or []:
        d = c.get("direction")
        if d not in (1, -1) or not c.get("open_time"):
            continue
        ce = _ep(c["close_time"]) if c.get("closed") and c.get("close_time") and c.get("profit") is not None else None
        out["long" if d == 1 else "short"].append((_ep(c["open_time"]), ce, float(c.get("profit") or 0.0), int(c.get("levels") or 0)))
    for k in SIDES:
        out[k].sort()
    return out


def overlaps(bask: dict) -> int:
    """Baskets of one side that open before the previous one of that side closed (the restart model needs 0)."""
    n = 0
    for k in SIDES:
        bs = bask[k]
        for i in range(1, len(bs)):
            ce = bs[i - 1][1]
            if ce is None or ce > bs[i][0]:
                n += 1
    return n


def masked_leg(A: dict, R: int, b: int | None = None) -> dict:
    """The leg of a fresh account started at R: hours [R, b), each side from the hour of its first basket opened at or after R, cycles of
    those baskets only. Same {hours: [(epoch, floating, margin)], cycles: [(epoch, profit)]} shape as t508 _leg."""
    ep, b = A["ep"], (A["b"] if b is None else b)
    i0, i1 = bisect.bisect_left(ep, R), bisect.bisect_left(ep, b)
    si = {}
    for k in SIDES:
        opens = [o for o, _c, _p, _l in A["bask"][k] if o >= R]
        si[k] = max(i0, bisect.bisect_right(ep, opens[0]) - 1) if opens else len(ep)
    car, mc = A["car"], A["mc"]
    nl, ns = len(car["long"]), len(car["short"])
    ml_n, ms_n = len(mc["long"]), len(mc["short"])
    sl, ss = si["long"], si["short"]
    hours = []
    for i in range(i0, i1):
        fl = mg = 0.0
        if i >= sl:
            fl += car["long"][i] if i < nl else 0.0
            mg += mc["long"][i] if i < ml_n else 0.0
        if i >= ss:
            fl += car["short"][i] if i < ns else 0.0
            mg += mc["short"][i] if i < ms_n else 0.0
        hours.append((ep[i], fl, mg))          # lab view: margins of the two sides add (t508 _margin with BOOK None)
    cycles = sorted((ce, p) for k in SIDES for o, ce, p, _l in A["bask"][k] if o >= R and ce is not None and ce < b)
    return {"hours": hours, "cycles": cycles}


def fresh_leg(As: list, R: int, b: int) -> dict:
    if len(As) == 1:
        return masked_leg(As[0], R, b)
    import t508_floor_levers as F
    return F._joint_leg([masked_leg(A, R, b) for A in As])


def one_life(leg: dict, D: float) -> dict:
    """One account on the leg: the piggy machine (mode tp, lab stop-out) with capital D. Returns cash, death epoch or None, equity at the
    last hour it saw (at the stop-out hour if it died), trades closed while it lived."""
    import t268_mutual_aid as M
    tr = []
    r = M.withdrawal_machine({"X": leg}, capital=D, mode="tp", track=tr)
    dead = r["dead_at"]
    eq = tr[-1][1] if tr else D
    trades = sum(1 for c in leg["cycles"] if dead is None or c[0] <= dead)
    return {"cash": r["cash"], "dead": dead, "eq": eq, "trades": trades}


def path(As: list, s: int, b: int, D: float, first=None) -> dict:
    """Accounts in sequence from s to b: a stop-out at d restarts a fresh D at d + 1 hour. `first` is the cached leg of the start."""
    R, lives, cut = s, [], False
    while True:
        leg = first if (first is not None and R == s) else fresh_leg(As, R, b)
        if not leg["hours"]:
            break
        L = one_life(leg, D)
        L["t0"], L["t1"] = R, (L["dead"] if L["dead"] is not None else b)
        lives.append(L)
        if L["dead"] is None:
            break
        if len(lives) >= MAX_DEATHS:
            cut = True
            break
        R = L["dead"] + HOUR
    return summarize(lives, D, (b - s) / YEAR, cut)


def summarize(lives: list, D: float, years: float, cut: bool = False) -> dict:
    deaths = sum(1 for L in lives if L["dead"] is not None)
    cash = sum(L["cash"] for L in lives)
    end = (lives[-1]["eq"] - D) if lives and lives[-1]["dead"] is None else 0.0
    resid = sum(max(0.0, L["eq"]) for L in lives if L["dead"] is not None)
    net = cash - D * deaths + end
    xs = [(L["cash"] - (D if L["dead"] is not None else 0.0) + ((L["eq"] - D) if L["dead"] is None else 0.0)) / D for L in lives]
    return {"D": D, "years": years, "deaths": deaths, "cash": cash, "end": end, "net": net, "net_resid": net + resid,
            "g": net / (years * D) if years > 0 and D > 0 else 0.0, "g_resid": (net + resid) / (years * D) if years > 0 and D > 0 else 0.0,
            "survived_first": bool(lives) and lives[0]["dead"] is None, "xs": xs, "trades": sum(L["trades"] for L in lives), "cut": cut}


# ----------------------------------------------------------------------------- the Kelly view
def log_growth(samples: list, f: float) -> float:
    """samples = [(xs, years)] one per start; mean over starts of sum log(1 + f x) / years."""
    tot = 0.0
    for xs, yrs in samples:
        tot += sum(math.log(1.0 + f * x) for x in xs) / yrs
    return tot / len(samples)


def kelly(samples: list) -> tuple:
    """(f*, G*) for f in [0, f_max]: f_max = 1 or just below the ruin bound 1 / -min(x). G is concave in f, so a ternary search."""
    if not samples:
        return 0.0, 0.0
    slope0 = sum(sum(xs) / yrs for xs, yrs in samples) / len(samples)
    if slope0 <= 0:
        return 0.0, 0.0
    lo_x = min(x for xs, _y in samples for x in xs)
    hi = 1.0
    if lo_x < 0:
        hi = min(1.0, (1.0 / -lo_x) * (1.0 - 1e-9))
    lo = 0.0
    for _ in range(200):
        m1, m2 = lo + (hi - lo) / 3.0, hi - (hi - lo) / 3.0
        if log_growth(samples, m1) < log_growth(samples, m2):
            lo = m1
        else:
            hi = m2
    f = 0.5 * (lo + hi)
    return f, log_growth(samples, f)


def closed_form_kelly(p: float, b: float) -> tuple:
    """A bet that wins b per unit with probability p and loses the stake otherwise: f* = p - (1 - p) / b, G = p log(1 + f b) + q log(1 - f)."""
    q = 1.0 - p
    f = max(0.0, p - q / b)
    return f, (p * math.log(1.0 + f * b) + q * math.log(1.0 - f)) if f > 0 else 0.0


# ----------------------------------------------------------------------------- the study
def starts(a: int, b: int) -> list:
    out, s = [], a
    while b - s >= MIN_LEFT - 1:
        out.append(int(s))
        s += STEP
    return out


def curve(paths: dict) -> dict:
    """paths[m] = [path summaries over starts] -> the growth curve: g, g_resid, Kelly, first-account survival, deaths per year, trades."""
    out = {}
    for m, P in paths.items():
        if not P:
            continue
        f, G = kelly([(p["xs"], p["years"]) for p in P])
        out[m] = {"g": sum(p["g"] for p in P) / len(P), "g_resid": sum(p["g_resid"] for p in P) / len(P),
                  "kelly_f": f, "kelly_G": G, "surv1": sum(1 for p in P if p["survived_first"]) / len(P),
                  "deaths_per_year": sum(p["deaths"] / p["years"] for p in P) / len(P),
                  "trades": sum(p["trades"] for p in P) / len(P), "starts": len(P), "cut": sum(1 for p in P if p["cut"])}
    return out


def optimum(cv: dict, key: str = "g") -> dict:
    """The grid multiple with the highest growth (None when no multiple has positive growth) and the band: the contiguous multiples
    around it whose growth is at least BAND of the best. rank:ok - argmax over one ordered knob of a reported in-sample curve; its transfer
    to the other eras is printed beside it and nothing found here is carried without that line."""
    ms = sorted(cv)
    best = None
    for m in ms:
        if cv[m][key] > 0 and (best is None or cv[m][key] > cv[best][key]):
            best = m
    if best is None:
        return {"m": None, "value": max((cv[m][key] for m in ms), default=None), "band": None}
    i = ms.index(best)
    lo = hi = i
    while lo - 1 >= 0 and cv[ms[lo - 1]][key] >= BAND * cv[best][key]:
        lo -= 1
    while hi + 1 < len(ms) and cv[ms[hi + 1]][key] >= BAND * cv[best][key]:
        hi += 1
    first_pos = next((m for m in ms if cv[m][key] > 0), None)
    return {"m": best, "value": cv[best][key], "band": (ms[lo], ms[hi]), "first_positive": first_pos}


def era_floor(doc: dict) -> float:
    """The piggy floor of the era document from its start on THIS model's leg (cycles at their exact close time). The unit of m."""
    import t354_short_ladder as S
    A = arrays(doc)
    return S.piggy_capital(masked_leg(A, A["a"]))


def era_floor_t508(doc: dict) -> float:
    """The same floor as T-629 prints it (t508 _leg stamps every cycle at 00:00 of its close day) - shown beside, never used."""
    import t629_side_burden as T
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    return T.row(T.window_leg(doc), (b - a) / YEAR)["floor"]


def run_unit(As: list, a: int, b: int, F: float, mults=MULTS, only_first: bool = False, log=print, name="") -> dict:
    """All starts of one era for one unit (a leg or the portfolio) at every multiple."""
    S = starts(a, b)[:1] if only_first else starts(a, b)
    firsts = {s: fresh_leg(As, s, b) for s in S}
    paths = {}
    for m in mults:
        paths[m] = [dict(path(As, s, b, m * F, first=firsts[s]), start=s) for s in S]
    log("[t635] %s: %d starts x %d multiples" % (name, len(S), len(mults)))
    return {"starts": S, "paths": paths}


def study(views: dict, mults=MULTS, portfolio: bool = True, only_first: bool = False, eras=ERAS, log=print) -> dict:
    R = {"floor": {}, "units": {}, "overlaps": {}, "windows": {}}
    A_all = {}
    for sym, ev in views.items():
        if "ours" not in ev:
            continue
        R["floor"][sym] = era_floor(ev["ours"])
        for era in eras:
            if era in ev:
                A_all[(sym, era)] = arrays(ev[era])
                R["overlaps"][(sym, era)] = overlaps(A_all[(sym, era)]["bask"])
    for (sym, era), A in sorted(A_all.items()):
        t = time.time()
        R["units"][(sym, era)] = run_unit([A], A["a"], A["b"], R["floor"][sym], mults, only_first, log=log, name="%s %s" % (sym, era))
        R["windows"][(sym, era)] = (A["a"], A["b"])
        log("[t635]   %.0f s" % (time.time() - t))
    if portfolio:
        import t629_side_burden as T
        import t508_floor_levers as F
        syms = [s for s in views if "ours" in views[s]]
        ours = [T.window_leg(views[s]["ours"]) for s in syms]
        a, b = _ep(views[syms[0]]["ours"]["window"][0]), _ep(views[syms[0]]["ours"]["window"][1])
        R["floor"][PORT] = T.row(T.joint(ours), (b - a) / YEAR)["floor"]
        for era in eras:
            As = [A_all[(s, era)] for s in syms if (s, era) in A_all]
            if len(As) < len(syms):
                log("[t635] portfolio %s: %d legs of %d - skipped" % (era, len(As), len(syms)))
                continue
            a, b = max(A["a"] for A in As), min(A["b"] for A in As)
            t = time.time()
            R["units"][(PORT, era)] = run_unit(As, a, b, R["floor"][PORT], mults, only_first, log=log, name="%s %s" % (PORT, era))
            R["windows"][(PORT, era)] = (a, b)
            log("[t635]   %.0f s" % (time.time() - t))
    return R


def digest(R: dict) -> dict:
    """Curves per unit and era, pooled per unit (every start weighted equally, history pooled too), optima and their transfer."""
    D = {"curve": {}, "opt": {}, "kopt": {}, "transfer": {}}
    units = sorted({u for u, _e in R["units"]})
    for u in units:
        groups = {e: [e] for e in ERAS}
        groups["history"] = list(HIST)
        groups["pooled"] = list(ERAS)
        for g, eras in groups.items():
            have = [e for e in eras if (u, e) in R["units"]]
            if not have or (g in ("history", "pooled") and len(have) < len(eras)):
                continue
            paths = {m: [p for e in have for p in R["units"][(u, e)]["paths"][m]] for m in R["units"][(u, have[0])]["paths"]}
            cv = curve(paths)
            D["curve"][(u, g)] = cv
            D["opt"][(u, g)] = optimum(cv, "g")
            D["kopt"][(u, g)] = optimum(cv, "kelly_G")
        for X in ERAS:
            o = D["opt"].get((u, X))
            if not o or o["m"] is None:
                continue
            D["transfer"][(u, X)] = {Y: D["curve"][(u, Y)][o["m"]]["g"] for Y in ERAS if Y != X and (u, Y) in D["curve"]}
    return D


# ----------------------------------------------------------------------------- predictions
def score(D: dict) -> list:
    out = []
    # P1: the 7-leg portfolio on the history eras: no multiple with positive growth (each history era and the two pooled)
    hs = [D["opt"].get((PORT, g)) for g in ("early", "mid", "history")]
    if all(hs):
        hit = all(o["m"] is None for o in hs)
        ks = [D["kopt"].get((PORT, g)) for g in ("early", "mid", "history")]
        out.append(("P1", "p=0.65 portfolio on history 2010-2022: no multiple with positive growth",
                    "HIT" if hit else "MISS", "growth-optimal m: early %s, mid %s, history pooled %s (g %s); Kelly: %s / %s / %s (G* %s)" % (
                        _m(hs[0]), _m(hs[1]), _m(hs[2]), _g(hs[2]["value"]), _m(ks[0]), _m(ks[1]), _m(ks[2]),
                        ("%.3f" % ks[2]["value"]) if ks[2]["m"] is not None else "0")))
    o = D["opt"].get((PORT, "ours"))
    if o:
        cv = D["curve"][(PORT, "ours")]
        pos2 = cv.get(2.0, {}).get("g", -1) > 0
        hit = pos2 and o["m"] is not None and 2.0 <= o["m"] <= 5.0
        out.append(("P2", "p=0.55 ours alone: positive from about x2, optimum in [x2, x5]", "HIT" if hit else "MISS",
                    "g(x2) %s, first positive %s, optimum %s (g %s), band %s; Kelly optimum %s, band %s" % (
                        _g(cv.get(2.0, {}).get("g")), _m({"m": o.get("first_positive")}), _m(o), _g(o["value"]), _band(o),
                        _m(D["kopt"][(PORT, "ours")]), _band(D["kopt"][(PORT, "ours")]))))
    n_unstable, k_unstable, rows = 0, 0, []
    for sym in LIVE:
        ms = [D["opt"].get((sym, e), {}).get("m") for e in ERAS]
        if any((sym, e) not in D["opt"] for e in ERAS):
            continue
        unstable = any(m is None for m in ms) or (max(ms) / min(ms) > 3.0)
        n_unstable += unstable
        rows.append("%s %s" % (sym, "/".join(_m({"m": m}) for m in ms)))
        km = [D["kopt"].get((sym, e), {}).get("m") for e in ERAS]
        k_unstable += any(m is None for m in km) or (max(km) / min(km) > 3.0)
    out.append(("P3", "p=0.70 per leg the optimum differs between eras by more than x3 or is absent in an era on >= 5 of 7 legs",
                "HIT" if n_unstable >= 5 else "MISS", "%d of %d legs (early/mid/ours: %s); Kelly view %d of %d" % (
                    n_unstable, len(rows), "; ".join(rows), k_unstable, len(rows))))
    o = D["opt"].get((PORT, "pooled"))
    if o:
        hit = o["m"] is None or o["m"] > 8.0
        out.append(("P4", "p=0.60 pooled three eras: the optimum is none or above x8", "HIT" if hit else "MISS",
                    "pooled optimum %s (g %s), band %s; Kelly optimum %s, band %s (G* %s)" % (
                        _m(o), _g(o["value"]), _band(o), _m(D["kopt"][(PORT, "pooled")]), _band(D["kopt"][(PORT, "pooled")]),
                        ("%.3f" % D["kopt"][(PORT, "pooled")]["value"]) if D["kopt"][(PORT, "pooled")]["m"] is not None else "0")))
    return out


# ----------------------------------------------------------------------------- render
def _m(o) -> str:
    return "none" if not o or o.get("m") is None else "x%g" % o["m"]


def _g(v) -> str:
    return "n/a" if v is None else "%+.3f" % v


def _band(o) -> str:
    return "-" if not o or not o.get("band") else "x%g..x%g" % o["band"]


def render(R: dict, D: dict) -> str:
    L = ["T-635 THE KELLY DEPOSIT WITH RESTARTS (zero engine; deposit D = m x the piggy floor of ours; piggy bank; a stop-out loses D and restarts)",
         "ПРОИСХОЖДЕНИЕ: scripts/t635_kelly_restart.py --report; views = t629_side_burden.load -> t508_floor_levers._era_views (ours: T215 robo control",
         "  cards 2022-06-01..2026-07-15; early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01: logs/t485_hist); money = t268_mutual_aid.withdrawal_machine",
         "  mode tp, lab stop-out 50 percent; restart = the run with every basket opened before the restart removed (an ESTIMATE, see the docstring);",
         "  starts every half year while 2 years of the era remain; g = net / (years x D) per year, net = withdrawn - D x deaths + end liquidation;",
         "  every start weighted equally; Kelly G = mean over starts of sum log(1 + f x) / years, x = a life's outcome per unit of D, f <= 1.",
         ""]
    L.append("floor of ours (the unit of m): " + ", ".join("%s %.0f" % (u, R["floor"][u]) for u in sorted(R["floor"])))
    ov = sum(R["overlaps"].values())
    L.append("baskets of one side overlapping in time (the restart model needs 0): %d over %d leg-era documents" % (ov, len(R["overlaps"])))
    cut = sum(c["cut"] for cv in D["curve"].values() for c in cv.values())
    L.append("paths cut at %d deaths: %d (counted in the rows as they are)" % (MAX_DEATHS, cut))
    L.append("")
    L.append("1. GROWTH PER YEAR RELATIVE TO D, BY UNIT AND ERA (g at the multiples; surv1 = share of starts whose FIRST account lives to the era end)")
    hdr = ("unit    era      st | surv1 x1  x2  x5  x8 | " + " ".join("%7s" % ("g x%g" % m) for m in SHOW)
           + " | optimum  g*      band        d/yr | Kelly m  G*     f*   band        | trades")
    L.append(hdr)
    units = [u for u in list(LIVE) + [PORT] if any((u, e) in D["curve"] for e in ERAS)]
    for u in units:
        for g in ERAS + ("history", "pooled"):
            cv = D["curve"].get((u, g))
            if not cv:
                continue
            o, k = D["opt"][(u, g)], D["kopt"][(u, g)]
            st = next(iter(cv.values()))["starts"]
            sv = " ".join("%3.0f" % (100 * cv[m]["surv1"]) if m in cv else "  -" for m in (1.0, 2.0, 5.0, 8.0))
            gs = " ".join("%7s" % (_g(cv[m]["g"]) if m in cv else "-") for m in SHOW)
            tr = cv[o["m"]]["trades"] if o["m"] is not None else cv[max(cv)]["trades"]
            dy = cv[o["m"]]["deaths_per_year"] if o["m"] is not None else float("nan")
            L.append("%-7s %-8s %2d | %s     | %s | %-8s %-7s %-11s %4.2f | %-8s %-6s %-4s %-11s | %6.0f" % (
                u, g, st, sv, gs, _m(o), _g(o["value"]) if o["m"] is not None else "<=0", _band(o), dy,
                _m(k), ("%.3f" % k["value"]) if k["m"] is not None else "0", ("%.2f" % cv[k["m"]]["kelly_f"]) if k["m"] is not None else "0",
                _band(k), tr))
        L.append("")
    L.append("   g columns: mean over starts; surv1 in percent; optimum = grid multiple with the highest g (none = no multiple with g > 0);")
    L.append("   band = contiguous multiples with g >= %.0f percent of the best; d/yr = stop-outs per year at the optimum; Kelly m = multiple with" % (100 * BAND))
    L.append("   the highest log growth G* at its own f* (the fraction of wealth on the account), its band the same 80 percent rule on G*.")
    L.append("   g weights a start by its money, so one benign era (ours: no stop-out from any start at x1) can carry a pooled mean; G* charges a")
    L.append("   stop-out by its log, so the Kelly column is the growth-optimal answer for money that has to survive, g the expected profit per deposit.")
    L.append("   trades = closed cycles per start at the optimum (at the largest multiple when there is none).")
    L.append("")
    L.append("2. THE OPTIMUM OF ONE ERA ON THE OTHER ERAS (g of era X's growth-optimal m when judged on era Y)")
    for (u, X), tr in sorted(D["transfer"].items()):
        L.append("   %-7s optimum of %-5s %-5s -> %s" % (u, X, _m(D["opt"][(u, X)]), ", ".join("%s %s" % (Y, _g(v)) for Y, v in sorted(tr.items()))))
    L.append("")
    L.append("3. SENSITIVITY: THE EQUITY LEFT AT A STOP-OUT RETURNED (g_resid at the multiples, pooled three eras)")
    for u in units:
        cv = D["curve"].get((u, "pooled"))
        if cv:
            L.append("   %-7s " % u + " ".join("x%g %s" % (m, _g(cv[m]["g_resid"])) for m in SHOW if m in cv))
    L.append("")
    L.append("4. CROSS-CHECK WITH T-531.2 (9 legs, 4.1-year windows, binary floor test: x1 / x5 / x8 -> 0 / 25 / 50 percent of 16 starts)")
    for g in ("history", "ours", "pooled"):
        cv = D["curve"].get((PORT, g))
        if cv:
            L.append("   7-leg portfolio, %-7s first-account survival: %s" % (g, ", ".join("x%g %.0f%%" % (m, 100 * cv[m]["surv1"]) for m in (1.0, 2.0, 3.0, 5.0, 8.0) if m in cv)))
    L.append("")
    L.append("5. PREDICTIONS (predict_1102, written before any number)")
    for pid, text, verdict, why in score(D):
        L.append("   %s %s - %s: %s" % (pid, text, verdict, why))
    L.append("")
    L.append("6. CAVEATS")
    for c in CAVEATS:
        L.append("   " + c)
    L.append("")
    L.append("7. IN PLAIN WORDS")
    L += ["   " + x for x in plain(D)]
    return "\n".join(L) + "\n"


CAVEATS = (
    "ГРАНИЦА КОРПУСА: one tape per era and overlapping starts - the 22 starts per leg are not 22 independent paths; the history eras are 2 "
    "observations of a regime, not 17.",
    "DEBT T-635: the restart waits for each side's next natural basket instead of opening a fresh grid at the stop-out hour, so the new account "
    "sits out the rest of the excursion that killed the old one (it neither suffers its continuation nor earns its recovery); a second stop-out "
    "inside the same excursion is never counted, so the deaths per year are probably UNDER-stated at small multiples. An engine clean start at "
    "every stop-out date settles it; owned by T-635 (reader step before FINDINGS).",
    "ГРАНИЦА КОРПУСА: the deposit is lost in full at a stop-out (the operator's model); the sensitivity with the equity left at the stop-out is "
    "section 3 - a backtest does not know the restart slippage either.",
    "ГРАНИЦА КОРПУСА: the history eras run today's swap specification (T-537.1 measured the historical swap on the 9-leg portfolio: early income "
    "22 percent lower, mid loss 17 percent smaller) and the lab stop-out 50 percent, not Alfa's 81.",
)


def plain(D: dict) -> list:
    out = []
    for g in ("history", "ours", "pooled"):
        o = D["opt"].get((PORT, g))
        if not o:
            continue
        if o["m"] is None:
            out.append("7-leg portfolio, %s: NO deposit on the grid x0.5..x50 gives positive growth (best g %s per year)." % (g, _g(o["value"])))
        else:
            k = D["kopt"][(PORT, g)]
            out.append("7-leg portfolio, %s: positive growth exists; best at %s of the floor of ours, %s of the deposit per year, band %s; "
                       "growth-optimal for money that must survive (Kelly) %s, band %s." % (g, _m(o), _g(o["value"]), _band(o), _m(k), _band(k)))
    pos = [u for u in LIVE if D["opt"].get((u, "pooled")) and D["opt"][(u, "pooled")]["m"] is not None]
    out.append("Legs with a positive pooled growth at some multiple: %d of 7 (%s)." % (len(pos), ", ".join(pos) or "none"))
    return out


def to_json(R: dict, D: dict) -> dict:
    def k(t):
        return "%s|%s" % t
    return {"floor": R["floor"], "overlaps": {k(x): v for x, v in R["overlaps"].items()},
            "windows": {k(x): [_day(a), _day(b)] for x, (a, b) in R["windows"].items()},
            "curve": {k(x): {str(m): {kk: vv for kk, vv in c.items()} for m, c in cv.items()} for x, cv in D["curve"].items()},
            "optimum": {k(x): o for x, o in D["opt"].items()}, "kelly_optimum": {k(x): o for x, o in D["kopt"].items()},
            "transfer": {k(x): v for x, v in D["transfer"].items()},
            "starts": {k(x): [_day(s) for s in U["starts"]] for x, U in R["units"].items()},
            "paths": {k(x): {str(m): [{"start": _day(p["start"]), "deaths": p["deaths"], "net": round(p["net"], 2), "g": round(p["g"], 5),
                                         "trades": p["trades"]} for p in P] for m, P in U["paths"].items()} for x, U in R["units"].items()},
            "predictions": [{"id": a, "text": b, "verdict": c, "why": d} for a, b, c, d in score(D)]}


# ----------------------------------------------------------------------------- self-test
def _synthetic() -> dict:
    """One long side over 100 hours, margin 100 while a basket is open. Basket 1 opens at 0:01, dips to -200 at hour 20, closes +10 at
    40:01; basket 2 opens 41:01, closes +20 at 80:01; basket 3 opens 81:01 and stays open at -5."""
    ep = [i * HOUR for i in range(100)]
    fl, mg = [], []
    for i in range(100):
        if i < 40:
            fl.append(-200.0 if i == 20 else -10.0)
            mg.append(100.0)
        elif i in (40, 80):
            fl.append(0.0)
            mg.append(0.0)
        else:
            fl.append(-5.0)
            mg.append(100.0)
    bask = {"long": [(60, 40 * HOUR + 60, 10.0, 3), (41 * HOUR + 60, 80 * HOUR + 60, 20.0, 2), (81 * HOUR + 60, None, 0.0, 1)], "short": []}
    return {"ep": ep, "car": {"long": fl, "short": [0.0] * 100}, "mc": {"long": mg, "short": [0.0] * 100}, "bask": bask, "a": 0, "b": 100 * HOUR}


def self_test() -> int:
    fails = []

    def ok(c, msg):
        if not c:
            fails.append(msg)

    # 1. Kelly against the closed form of a binary bet (win b per unit with p, lose the stake with q)
    for p, b in ((0.6, 1.0), (0.55, 2.0), (0.3, 3.0), (0.5, 1.0)):
        n = 20
        wins = int(round(p * n))
        samples = [([b], 1.0)] * wins + [([-1.0], 1.0)] * (n - wins)
        f, G = kelly(samples)
        fc, Gc = closed_form_kelly(wins / n, b)
        ok(abs(f - fc) < 1e-4, "kelly f %r vs closed form %r at p=%s b=%s" % (f, fc, p, b))
        ok(abs(G - Gc) < 1e-7, "kelly G %r vs closed form %r" % (G, Gc))
    # a fair bet has no positive growth; years scale the rate
    ok(kelly([([1.0], 1.0), ([-1.0], 1.0)]) == (0.0, 0.0), "a fair bet must give f* = 0")
    f2, G2 = kelly([([1.0], 2.0)] * 12 + [([-1.0], 2.0)] * 8)
    ok(abs(G2 - closed_form_kelly(0.6, 1.0)[1] / 2.0) < 1e-7, "growth per year must halve over two-year lives")
    # 2. the restart model on a synthetic side
    A = _synthetic()
    ok(overlaps(A["bask"]) == 0, "synthetic baskets do not overlap")
    leg0 = masked_leg(A, 0)
    ok(len(leg0["hours"]) == 100 and leg0["cycles"] == [(40 * HOUR + 60, 10.0), (80 * HOUR + 60, 20.0)], "masked leg at the start = the run")
    leg21 = masked_leg(A, 21 * HOUR)
    ok(leg21["hours"][0][0] == 21 * HOUR and all(h[1] == 0.0 and h[2] == 0.0 for h in leg21["hours"] if h[0] < 41 * HOUR),
       "a restart excludes the basket open at the restart until the side's next basket")
    ok(leg21["cycles"] == [(80 * HOUR + 60, 20.0)], "a restart keeps only the cycles of baskets opened after it")
    big = path([A], 0, A["b"], 1000.0)
    ok(big["deaths"] == 0 and abs(big["cash"] - 30.0) < 1e-9 and abs(big["net"] - 25.0) < 1e-9, "survivor: cash 30, end -5, net 25: %r" % big)
    small = path([A], 0, A["b"], 240.0)
    ok(small["deaths"] == 1 and abs(small["cash"] - 20.0) < 1e-9 and abs(small["net"] - (20.0 - 240.0 - 5.0)) < 1e-9,
       "one stop-out at hour 20 (eq 40 of margin 100), restart takes basket 2 only: %r" % small)
    ok(abs(small["xs"][0] - (-1.0)) < 1e-12 and abs(small["xs"][1] - (20.0 - 5.0) / 240.0) < 1e-12, "life outcomes per unit of D")
    ok(abs(small["net_resid"] - small["net"] - 40.0) < 1e-9, "the residual equity at the stop-out is 40")
    ok(abs(small["g"] - small["net"] / (240.0 * 100 * HOUR / YEAR)) < 1e-9, "g = net / (years x D)")
    # 3. optimum and band on a known curve
    cv = {m: {"g": v} for m, v in ((1.0, -0.5), (2.0, 0.10), (3.0, 0.20), (5.0, 0.17), (8.0, 0.12))}
    o = optimum(cv)
    ok(o["m"] == 3.0 and o["band"] == (3.0, 5.0) and o["first_positive"] == 2.0, "optimum x3, band x3..x5: %r" % o)
    ok(optimum({1.0: {"g": -0.1}, 2.0: {"g": 0.0}})["m"] is None, "no positive growth -> none")
    # 4. starts every half year while 2 years remain
    ok(len(starts(0, int(4.12 * YEAR))) == 5 and len(starts(0, int(7.28 * YEAR))) == 11, "start counts ours 5, mid 11")
    if fails:
        print("[t635 self-test] FAIL %d" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("[t635 self-test] OK (Kelly vs closed form 4 bets, restart model on a synthetic side, optimum and band, start grid)")
    return 0


# ----------------------------------------------------------------------------- CLI
def mini() -> int:
    """The judged mini-run: EURUSD on ours. (a) the masked leg at the era start reproduces t629's window_leg hour by hour and cycle by
    cycle; (b) at m slightly below 1 the first account dies and the restart path fires, at m = 1 from the era start it lives."""
    import t629_side_burden as T
    V = T.load(("EURUSD",), log=lambda *a: None)
    doc = V["EURUSD"]["ours"]
    A = arrays(doc)
    base = T.window_leg(doc)
    m0 = masked_leg(A, A["a"])
    same_h = len(base["hours"]) == len(m0["hours"]) and all(abs(x[1] - y[1]) < 1e-9 and abs(x[2] - y[2]) < 1e-9 for x, y in zip(base["hours"], m0["hours"]))
    day = lambda e: e - e % 86400                                                           # noqa: E731
    same_c = sorted(base["cycles"]) == sorted((day(t), p) for t, p in m0["cycles"])         # t508 stamps a cycle at 00:00 of its close day
    F, F508 = era_floor(doc), era_floor_t508(doc)
    print("[t635 mini] EURUSD ours: floor %.1f (t508 day-stamped cycles: %.1f); overlaps %d; masked leg = window_leg: hours %s (%d), "
          "cycles by close day %s (%d)" % (F, F508, overlaps(A["bask"]), same_h, len(m0["hours"]), same_c, len(m0["cycles"])))
    for m in (0.9, 1.0, 1.01, 2.0, 5.0):
        p = path([A], A["a"], A["b"], m * F)
        print("[t635 mini]   x%-4g D %8.1f deaths %3d cash %9.1f net %9.1f g %+.3f trades %d" % (m, m * F, p["deaths"], p["cash"], p["net"], p["g"], p["trades"]))
    return 0 if (same_h and same_c) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--from-cache", action="store_true", help="re-render from logs/t635_cache.pkl (the study of the last --report)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        return mini()
    if not a.report:
        ap.print_help()
        return 2
    import pickle
    if a.from_cache and os.path.exists(CACHE):
        with open(CACHE, "rb") as fh:
            R = pickle.load(fh)
    else:
        import t629_side_burden as T
        views = T.load(LIVE, log=lambda s: print(s, flush=True))
        R = study(views, log=lambda s: print(s, flush=True))
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "wb") as fh:
            pickle.dump(R, fh)
    D = digest(R)
    txt = render(R, D)
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        with io.open(os.path.splitext(a.write)[0] + ".json", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(to_json(R, D), fh, ensure_ascii=False, separators=(",", ":"))
        print("[t635] wrote %s (+ .json)" % a.write)
    else:
        sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
