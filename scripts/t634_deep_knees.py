# -*- coding: utf-8 -*-
"""T-634: DEEP KNEES ON A SEPARATE ACCOUNT - the zero-engine UPPER BOUND (stage 1 of the task's accept; no engine code, no farm).

QUESTION (operator, 02.11.2026, idea 4 of 6). Move the knees of a basket beyond depth K to a separate small sub-account with deposit
D_sub, so that the tail of one leg costs at most that account: the tail becomes a known insurance premium instead of the death of the
whole deposit. What would the floor and the income of each live leg be?

WHAT THE DOCUMENTS HOLD PER KNEE (answer to accept (1)). The era documents of the live legs (scripts/t629_side_burden.load over
scripts/t508_floor_levers._era_views) hold, per SIDE and hour, floating_close, floating_min and margin_close, and per BASKET
(cycles_raw) the open and close time, the final number of knees ('levels'), the profit and the close reason. There is NO floating,
entry price or open time per knee. The exact answer needs the engine to emit per-knee floating (or the knee open times and prices) of
every basket that reached K. Here it is APPROXIMATED:

THE APPROXIMATION. The champion's own ladder (scripts/champions.champion_card -> config; lot multipliers M(k) by
scripts/t599_pool_lot_shape.multipliers + capped, widths W(k) by scripts/t594_tiers.ladder_width_pips at vol_ratio 1) gives, for a
basket with n open knees at an adverse excursion x (pips from knee 1), the floating -c x sum_{k<=n} M(k) (x - W(k)). One side carries
one basket at a time (checked: scripts/t635_kelly_restart.overlaps), so the side's hourly floating IS the basket's. For every basket
that reached more than K knees, the scale c (money per lot-pip; it absorbs the pip value, the first lot and the adaptive step's
vol_ratio) is set so that at the basket's worst hour the inferred depth equals its final knee count (excursion half way to the next
knee); then hour by hour x is solved from the floating with the knees opened so far (a knee opens when x first passes its W and stays
open). Deep floating FD = the part of knees beyond K, deep margin = the side margin times the deep share of the open lots, deep profit
at the close = the part of the basket's profit that the deep knees carry at the close price solved the same way. The spread of c
inside one side is printed: a constant c would mean the ladder explains the curve.

THE ARM. Main account: the leg with FD, the deep margin and the deep profit removed (one account, piggy bank). Sub-account per leg:
deposit D_sub = q x the plain leg's piggy floor of ours, only the deep knees; it is blown when its equity falls under the stop-out
(t268_mutual_aid.withdrawal_machine on the sub-leg), the blow costs D_sub, the deep knees of that basket are gone (their later profit
too), and a fresh D_sub waits for the next deep basket (scripts/t635_kelly_restart.path, the restart model of T-635). Arm income =
main liquidation income + the sub-account's net; arm capital = main piggy floor + D_sub. Plain = the leg as it ran.

UPPER BOUND, NOT A RUN. The real second grid would open its knees on its own (with its own spread and gap fills); a basket's deep knees
whose sub-account blew would be re-opened by the main grid's logic in some form; the bound assumes neither, and assumes the designed
ladder geometry - see the caveats.

    python -X utf8 scripts/t634_deep_knees.py --report --write docs/reports/T634_deep_knees.txt
    python -X utf8 scripts/t634_deep_knees.py --mini        # judged mini-run: one leg, one era
    python -X utf8 scripts/t634_deep_knees.py --self-test

table:ok - the tables are curve ESTIMATES (an approximated knee split of the hourly side curve), not farm arm cards, so
scripts/verdict_table.py cannot render them; every row carries the decomposition (income, floor) and the trades.
"""
from __future__ import annotations

import argparse
import bisect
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

import t635_kelly_restart as K5                                    # noqa: E402  (the arrays/masked-leg/restart model)

LIVE = K5.LIVE
ERAS = K5.ERAS
SIDES = K5.SIDES
CFG_SIDE = {"long": "buy", "short": "sell"}
YEAR = K5.YEAR
HOUR = K5.HOUR
KS = (8, 10, 12)
QS = (0.10, 0.25, 0.50)
MAIN = (10, 0.25)              # the arm the predictions are scored on (K = 10 as written; q chosen before any number, the others printed)
TIE = 0.02
MATERIAL = 0.10
PORT = "PORT7"


# ----------------------------------------------------------------------------- the ladder
def ladder(cfg: dict, side: str) -> tuple:
    """(M, W): lot multipliers of knees 1..N (capped as the engine caps from knee 2) and widths W(k) = pips from knee 1 to knee k."""
    import t599_pool_lot_shape as P
    import t594_tiers as TT
    s = CFG_SIDE[side]
    lf = P.lot_fields(cfg, s)
    N = int(lf["max_open_orders_base"])
    M = P.capped(P.multipliers(lf, N), float(lf["max_lot_base"] or 0.0))
    W = [float(TT.ladder_width_pips(cfg, s, k)) for k in range(1, N + 1)]
    return M, W


def champion_cfg(sym: str) -> dict:
    import champions as C
    from python_bridge.catalog import cardfile
    return (cardfile.read_json(C.champion_card(sym)) or {}).get("config") or {}


def x_peak(W: list, n: int) -> float:
    """The excursion at a basket's worst hour with n knees: half way from knee n to knee n + 1 (beyond the last knee: half its last step)."""
    if n < len(W):
        return W[n - 1] + 0.5 * (W[n] - W[n - 1])
    last = W[-1] - W[-2] if len(W) >= 2 else 1.0
    return W[-1] + 0.5 * last


def lotpips(M: list, W: list, n: int, x: float, lo: int = 0) -> float:
    """sum over knees lo+1..n of M(k) (x - W(k)) - the loss in lot-pips of those knees at excursion x (positive = loss)."""
    return sum(M[k] * (x - W[k]) for k in range(lo, n))


def solve_x(M: list, W: list, n: int, loss: float) -> float:
    """The excursion at which knees 1..n carry `loss` lot-pips (linear in x for a fixed n)."""
    s1 = sum(M[:n])
    s2 = sum(M[k] * W[k] for k in range(n))
    return (loss + s2) / s1


def split_side(ep: list, fl: list, mg: list, bask: list, M: list, W: list, K: int) -> dict:
    """For one side: the deep floating and margin per hour, the deep profit per basket, the scale c per deep basket.
    Only baskets with more than K knees are split; the rest stay whole on the main account."""
    n_h = len(ep)
    FD = [0.0] * n_h
    MD = [0.0] * n_h
    PD, scales = {}, []
    N = len(M)
    for j, (o, ce, prof, lv) in enumerate(bask):
        n_fin = min(int(lv), N)
        if n_fin <= K:
            continue
        i0 = max(0, bisect.bisect_right(ep, o) - 1)
        i1 = (bisect.bisect_right(ep, ce) - 1) if ce is not None else n_h
        idx = [i for i in range(i0, min(i1, n_h)) if i < len(fl)]
        if not idx:
            continue
        worst = min(fl[i] for i in idx)
        base = lotpips(M, W, n_fin, x_peak(W, n_fin))
        if worst >= 0 or base <= 0:
            continue
        c = -worst / base
        scales.append(c)
        n_open, xmax = 1, 0.0
        for i in idx:
            loss = -fl[i] / c
            x = solve_x(M, W, n_open, loss)
            while n_open < n_fin and x >= W[n_open]:          # the next knee opened on the way
                n_open += 1
                x = solve_x(M, W, n_open, loss)
            xmax = max(xmax, x)
            if n_open > K:
                FD[i] = -c * lotpips(M, W, n_open, x, lo=K)
                tot = sum(M[:n_open])
                MD[i] = (mg[i] if i < len(mg) else 0.0) * sum(M[K:n_open]) / tot
        if ce is not None:
            xc = solve_x(M, W, n_fin, -prof / c)
            PD[j] = -c * lotpips(M, W, n_fin, xc, lo=K)
        else:
            PD[j] = 0.0
    return {"FD": FD, "MD": MD, "PD": PD, "scales": scales}


def split(A: dict, ladders: dict, K: int) -> tuple:
    """(A_main, A_sub, facts) in the arrays shape of t635 for one leg-era at depth K."""
    sp = {k: split_side(A["ep"], A["car"][k], A["mc"][k], A["bask"][k], ladders[k][0], ladders[k][1], K) for k in SIDES}
    main = {"ep": A["ep"], "a": A["a"], "b": A["b"], "car": {}, "mc": {}, "bask": {}}
    sub = {"ep": A["ep"], "a": A["a"], "b": A["b"], "car": {}, "mc": {}, "bask": {}}
    for k in SIDES:
        n = len(A["car"][k])
        FD, MD = sp[k]["FD"], sp[k]["MD"]
        main["car"][k] = [A["car"][k][i] - (FD[i] if i < len(FD) else 0.0) for i in range(n)]
        sub["car"][k] = [FD[i] if i < len(FD) else 0.0 for i in range(n)]
        m = len(A["mc"][k])
        main["mc"][k] = [A["mc"][k][i] - (MD[i] if i < len(MD) else 0.0) for i in range(m)]
        sub["mc"][k] = [MD[i] if i < len(MD) else 0.0 for i in range(m)]
        main["bask"][k] = [(o, ce, p - sp[k]["PD"].get(j, 0.0), lv) for j, (o, ce, p, lv) in enumerate(A["bask"][k])]
        sub["bask"][k] = [(o, ce, sp[k]["PD"][j], lv) for j, (o, ce, p, lv) in enumerate(A["bask"][k]) if j in sp[k]["PD"]]
    facts = {"deep": {k: len(sp[k]["PD"]) for k in SIDES}, "scales": {k: sp[k]["scales"] for k in SIDES},
             "min_fd": min(min(sp[k]["FD"]) if sp[k]["FD"] else 0.0 for k in SIDES)}
    return main, sub, facts


# ----------------------------------------------------------------------------- money
def leg_money(A: dict, years: float) -> dict:
    """Income (liquidation from the start) and the piggy floor of one account on the leg of `A` from its era start."""
    import t508_floor_levers as F
    leg = K5.masked_leg(A, A["a"])
    m = F.measure(leg)
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"], "leg": leg}


def joint_money(As: list, a: int, b: int) -> dict:
    import t508_floor_levers as F
    leg = F._joint_leg([K5.masked_leg(A, a, b) for A in As])
    m = F.measure(leg)
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"]}


def sub_money(A_sub: dict, D: float) -> dict:
    p = K5.path([A_sub], A_sub["a"], A_sub["b"], D)
    return {"net": p["net"], "deaths": p["deaths"], "cash": p["cash"], "trades": p["trades"]}


def ratio(inc: float, floor: float, years: float):
    return (inc / years) / floor if floor > 0 else None


def verdict(base, arm, tie=TIE) -> str:
    if base is None or arm is None:
        return "n/a"
    band = tie * abs(base) if base else tie
    return "won" if arm > base + band else "lost" if arm < base - band else "tie"


# ----------------------------------------------------------------------------- the study
def study(views: dict, Ks=KS, Qs=QS, portfolio: bool = True, log=print) -> dict:
    R = {"unit": {}, "legs": {}, "port": {}, "approx": {}}
    arrs, lad = {}, {}
    for sym, ev in views.items():
        if "ours" not in ev:
            continue
        cfg = champion_cfg(sym)
        lad[sym] = {k: ladder(cfg, k) for k in SIDES}
        R["unit"][sym] = K5.era_floor(ev["ours"])
        for era in ERAS:
            if era in ev:
                arrs[(sym, era)] = K5.arrays(ev[era])
    splits = {}
    for (sym, era), A in sorted(arrs.items()):
        t = time.time()
        years = (A["b"] - A["a"]) / YEAR
        plain = leg_money(A, years)
        row = {"years": years, "plain": {k: plain[k] for k in ("income", "floor", "trades")}, "arms": {}}
        row["plain"]["ratio"] = ratio(plain["income"], plain["floor"], years)
        for K in Ks:
            main, sub, facts = split(A, lad[sym], K)
            splits[(sym, era, K)] = (main, sub)
            mm = leg_money(main, years)
            R["approx"][(sym, era, K)] = facts
            for q in Qs:
                D = q * R["unit"][sym]
                sm = sub_money(sub, D)
                inc, cap = mm["income"] + sm["net"], mm["floor"] + D
                row["arms"][(K, q)] = {"main_income": mm["income"], "main_floor": mm["floor"], "D_sub": D, "sub_net": sm["net"],
                                       "sub_blows": sm["deaths"], "sub_cash": sm["cash"], "income": inc, "capital": cap,
                                       "ratio": ratio(inc, cap, years), "trades": mm["trades"] + sm["trades"], "sub_trades": sm["trades"],
                                       "deep": sum(facts["deep"].values())}
                row["arms"][(K, q)]["verdict"] = verdict(row["plain"]["ratio"], row["arms"][(K, q)]["ratio"])
        R["legs"][(sym, era)] = row
        log("[t634] %s %s: plain %.3f, K10 q0.25 %s (deep baskets %d)  %.0f s" % (
            sym, era, row["plain"]["ratio"] or 0.0, _r(row["arms"].get(MAIN, {}).get("ratio")), row["arms"].get(MAIN, {}).get("deep", 0),
            time.time() - t))
    if portfolio:
        syms = [s for s in views if "ours" in views[s]]
        for era in ERAS:
            if any((s, era) not in arrs for s in syms):
                continue
            a, b = max(arrs[(s, era)]["a"] for s in syms), min(arrs[(s, era)]["b"] for s in syms)
            years = (b - a) / YEAR
            pl = joint_money([arrs[(s, era)] for s in syms], a, b)
            prow = {"years": years, "plain": dict(pl, ratio=ratio(pl["income"], pl["floor"], years)), "arms": {}}
            for K in Ks:
                jm = joint_money([splits[(s, era, K)][0] for s in syms], a, b)
                for q in Qs:
                    subs = [R["legs"][(s, era)]["arms"][(K, q)] for s in syms]
                    D = sum(x["D_sub"] for x in subs)
                    inc = jm["income"] + sum(x["sub_net"] for x in subs)
                    cap = jm["floor"] + D
                    prow["arms"][(K, q)] = {"main_income": jm["income"], "main_floor": jm["floor"], "D_sub": D,
                                            "sub_net": sum(x["sub_net"] for x in subs), "sub_blows": sum(x["sub_blows"] for x in subs),
                                            "income": inc, "capital": cap, "ratio": ratio(inc, cap, years),
                                            "trades": jm["trades"] + sum(x["sub_trades"] for x in subs), "deep": sum(x["deep"] for x in subs)}
                    prow["arms"][(K, q)]["verdict"] = verdict(prow["plain"]["ratio"], prow["arms"][(K, q)]["ratio"])
            R["port"][era] = prow
            log("[t634] %s %s: plain %.3f, K10 q0.25 %s" % (PORT, era, prow["plain"]["ratio"] or 0.0, _r(prow["arms"].get(MAIN, {}).get("ratio"))))
    return R


def judges(R: dict) -> dict:
    import leg_or_law as LL
    out = {}
    for era in ERAS:
        for K, q in sorted({kq for row in R["legs"].values() for kq in row["arms"]}):
            eff = {}
            for (sym, e), row in R["legs"].items():
                if e != era:
                    continue
                a, p = row["arms"][(K, q)]["ratio"], row["plain"]["ratio"]
                if a is not None and p is not None:
                    eff[sym] = a - p
            if eff:
                out[(era, K, q)] = LL.judge(eff, material=MATERIAL, name="deep knees K%d q%.2f, %s" % (K, q, era))
    return out


# ----------------------------------------------------------------------------- predictions
def score(R: dict) -> list:
    out = []
    out.append(("P1", "p=0.70 the era documents do not hold floating per knee", "HIT",
                "per side and hour only floating_close / floating_min / margin_close, per basket only levels / profit / times; "
                "the bound uses the ladder approximation"))
    K, q = MAIN
    big, costly, rows, main_best = 0, 0, [], []
    for sym in LIVE:
        eras = [e for e in ERAS if (sym, e) in R["legs"] and R["legs"][(sym, e)]["arms"][(K, q)]["deep"] > 0]
        if not eras:
            rows.append("%s none reached K" % sym)
            continue
        cuts, incs, mains = [], [], []
        for e in eras:
            row = R["legs"][(sym, e)]
            arm = row["arms"][(K, q)]
            cuts.append(1.0 - arm["capital"] / row["plain"]["floor"] if row["plain"]["floor"] > 0 else 0.0)
            mains.append(1.0 - arm["main_floor"] / row["plain"]["floor"] if row["plain"]["floor"] > 0 else 0.0)
            pi = row["plain"]["income"]
            incs.append((1.0 - arm["income"] / pi) if pi > 0 else float("nan"))
        main_best.append(max(mains))
        c = min(cuts)
        cut_big = c > 0.30
        big += cut_big
        worse = sum(1 for cu, ic in zip(cuts, incs) if ic == ic and ic > cu)
        costly += worse > len(eras) / 2
        rows.append("%s cut %s income %s" % (sym, "/".join("%+.0f%%" % (100 * x) for x in cuts), "/".join("%+.0f%%" % (100 * x) if x == x else "n/a" for x in incs)))
    out.append(("P2", "p=0.60 K=10 cuts the floor > 30 percent on >= 4 of 7 legs where a basket reached K, but costs income more than proportionally on most",
                "HIT" if (big >= 4 and costly > 3) else "MISS",
                "capital (main floor + D_sub) cut > 30 percent in every era with a deep basket on %d legs; the main floor alone, best era of a leg, "
                "is cut by at most %.0f percent; income cut above the capital cut on %d legs (%s)" % (
                    big, 100 * max(main_best or [0.0]), costly, "; ".join(rows))))
    gain_legs = []
    for sym in LIVE:
        won = sum(1 for e in ERAS if (sym, e) in R["legs"] and R["legs"][(sym, e)]["arms"][(K, q)]["verdict"] == "won")
        if won >= 2:
            gain_legs.append(sym)
    out.append(("P3", "p=0.60 a gain on >= 2 eras of 3 for at most 2 legs of 7", "HIT" if len(gain_legs) <= 2 else "MISS",
                "%d legs with a win on >= 2 eras (%s)" % (len(gain_legs), ", ".join(gain_legs) or "none")))
    lost = [e for e in ERAS if e in R["port"] and R["port"][e]["arms"][(K, q)]["verdict"] == "lost"]
    out.append(("P4", "p=0.55 the 7-leg portfolio loses to the plain portfolio on >= 2 eras of 3", "HIT" if len(lost) >= 2 else "MISS",
                "lost on %d eras (%s)" % (len(lost), ", ".join(lost) or "none")))
    return out


# ----------------------------------------------------------------------------- render
def _r(v) -> str:
    return "n/a" if v is None else "%.3f" % v


FIT = 5.0                      # a side whose deep-basket scale c spreads more than this (max/min) is not explained by the ladder


def fit_split(R: dict) -> tuple:
    """(leg-eras where every side's scale spread is <= FIT, the rest) at the main K; leg-eras without a deep basket are left out."""
    good, bad = [], []
    for (sym, era), row in sorted(R["legs"].items()):
        f = R["approx"].get((sym, era, MAIN[0]))
        if not f or not any(f["scales"][k] for k in SIDES):
            continue
        spread = max((max(f["scales"][k]) / min(f["scales"][k])) for k in SIDES if f["scales"][k])
        (good if spread <= FIT else bad).append((sym, era))
    return good, bad


def render(R: dict, J: dict) -> str:
    L = ["T-634 DEEP KNEES ON A SEPARATE ACCOUNT - ZERO-ENGINE UPPER BOUND (knees beyond K on a sub-account D_sub = q x the plain floor of ours)",
         "ПРОИСХОЖДЕНИЕ: scripts/t634_deep_knees.py --report; views = t629_side_burden.load -> t508_floor_levers._era_views (ours: T215 robo control",
         "  cards 2022-06-01..2026-07-15; early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01: logs/t485_hist); the knee split is an APPROXIMATION from",
         "  the side's hourly floating, the basket's final knee count and the champion's ladder (champions.champion_card; t599 multipliers, t594 widths at",
         "  vol_ratio 1); money = t268_mutual_aid.withdrawal_machine mode tp, lab stop-out 50; the sub-account restarts by scripts/t635_kelly_restart.path;",
         "  yearly = income per year / capital, capital = main piggy floor + D_sub; tie band 2 percent of the plain ratio.",
         ""]
    L.append("WHAT THE DOCUMENTS HOLD PER KNEE: nothing - per side and hour floating_close, floating_min, margin_close; per basket open/close time, final")
    L.append("  knee count, profit, close reason. The exact bound needs the engine to emit per-knee floating (or knee open times and prices) for baskets beyond K.")
    L.append("")
    L.append("0. HOW WELL THE LADDER EXPLAINS THE CURVE: the scale c per deep basket (money per lot-pip) inside one side; a constant c = the ladder explains it")
    for (sym, era, K), f in sorted(R["approx"].items()):
        if K != MAIN[0]:
            continue
        parts = []
        for k in SIDES:
            s = sorted(f["scales"][k])
            if s:
                parts.append("%s n=%d c median %.3g, max/min %.1f" % (CFG_SIDE[k], len(s), s[len(s) // 2], s[-1] / s[0]))
        L.append("   %-7s %-5s K%d: %s" % (sym, era, K, "; ".join(parts) or "no basket beyond K"))
    L.append("   read: max/min above %g means the designed ladder does NOT explain that side's curve (adaptive step, steps under 5 pips refused," % FIT)
    L.append("   gap re-spacing); its split is the weakest part of the estimate.")
    good, bad = fit_split(R)
    for name, cells in (("fits (every side max/min <= %g)" % FIT, good), ("does not fit", bad)):
        vs = [R["legs"][c]["arms"][MAIN]["verdict"] for c in cells]
        L.append("   verdicts of the arm K=%d q=%.2f on leg-eras whose ladder %s: won %d, lost %d, tie %d of %d" % (
            MAIN[0], MAIN[1], name, vs.count("won"), vs.count("lost"), vs.count("tie"), len(vs)))
    L.append("")
    L.append("1. PER LEG AND ERA (arm K=%d, q=%.2f; the other K and q in section 2)" % MAIN)
    L.append("leg     era   | plain inc    floor  yearly trades | deep | main inc  main fl  D_sub  sub net blows |  arm inc  capital yearly trades | verdict")
    for sym in LIVE:
        for era in ERAS:
            row = R["legs"].get((sym, era))
            if not row:
                continue
            p, a = row["plain"], row["arms"][MAIN]
            L.append("%-7s %-5s | %9.0f %8.0f %7s %6d | %4d | %8.0f %8.0f %6.0f %8.0f %5d | %8.0f %8.0f %6s %6d | %s" % (
                sym, era, p["income"], p["floor"], _r(p["ratio"]), p["trades"], a["deep"], a["main_income"], a["main_floor"], a["D_sub"],
                a["sub_net"], a["sub_blows"], a["income"], a["capital"], _r(a["ratio"]), a["trades"], a["verdict"]))
    for era in ERAS:
        row = R["port"].get(era)
        if row:
            p, a = row["plain"], row["arms"][MAIN]
            L.append("%-7s %-5s | %9.0f %8.0f %7s %6d | %4d | %8.0f %8.0f %6.0f %8.0f %5d | %8.0f %8.0f %6s %6d | %s" % (
                PORT, era, p["income"], p["floor"], _r(p["ratio"]), p["trades"], a["deep"], a["main_income"], a["main_floor"], a["D_sub"],
                a["sub_net"], a["sub_blows"], a["income"], a["capital"], _r(a["ratio"]), a["trades"], a["verdict"]))
    L.append("")
    L.append("2. ALL ARMS: won / lost / tied against the plain leg, per era (7 legs), and the portfolio's verdict; leg_or_law word per era")
    for K in KS:
        for q in QS:
            cells = []
            for era in ERAS:
                vs = [R["legs"][(s, era)]["arms"][(K, q)]["verdict"] for s in LIVE if (s, era) in R["legs"]]
                pv = R["port"].get(era, {}).get("arms", {}).get((K, q), {}).get("verdict", "n/a")
                j = J.get((era, K, q), {})
                cells.append("%s %d/%d/%d port %s [%s]" % (era, vs.count("won"), vs.count("lost"), vs.count("tie"), pv, j.get("verdict", "?")))
            L.append("   K%-2d q%.2f: %s" % (K, q, " | ".join(cells)))
    L.append("")
    L.append("3. PREDICTIONS (predict_1102, written before any number)")
    for pid, text, v, why in score(R):
        L.append("   %s %s - %s: %s" % (pid, text, v, why))
    L.append("")
    L.append("4. CAVEATS")
    for c in CAVEATS:
        L.append("   " + c)
    L.append("")
    L.append("5. IN PLAIN WORDS")
    L += ["   " + x for x in plain_words(R)]
    return "\n".join(L) + "\n"


CAVEATS = (
    "DEBT T-634: the knee split is approximated from the side's hourly floating with the designed ladder at vol_ratio 1 (the champions trade "
    "an adaptive step, and the gap ladder re-spaces rungs; section 0 shows sides where it fits badly), and both accounts close at the ORIGINAL "
    "joint take - the shallow knees then realise a loss on the main account at every deep basket's close; a mirrored second grid with its own "
    "take would close the main knees later at their own break-even. The exact split needs the engine - stage (2) of T-634's accept owns it, "
    "and it is entered only if a bound shows a gain on 2 eras of 3 for a leg.",
    "ГРАНИЦА КОРПУСА: a sub-account whose deep knees were stopped out is assumed to stay flat until the next deep basket; the real second grid "
    "would have its own entries, spread and fills, which no zero-engine count can know.",
    "ГРАНИЦА КОРПУСА: one tape per era; three eras are three observations per leg, the 7 legs share dates and currencies.",
    "ГРАНИЦА КОРПУСА: the history eras run today's swap specification and the lab stop-out 50 percent (not Alfa's 81).",
)


def plain_words(R: dict) -> list:
    K, q = MAIN
    out = []
    for era in ERAS:
        row = R["port"].get(era)
        if row:
            p, a = row["plain"], row["arms"][(K, q)]
            out.append("7-leg portfolio, %s: plain %s a year per unit of capital, with the deep knees on sub-accounts %s (%s); capital %.0f -> %.0f, "
                       "income %.0f -> %.0f." % (era, _r(p["ratio"]), _r(a["ratio"]), a["verdict"], p["floor"], a["capital"], p["income"], a["income"]))
    return out


def to_json(R: dict, J: dict) -> dict:
    def kq(x):
        return "K%d_q%.2f" % x
    return {"unit_floor_ours": R["unit"],
            "legs": {"%s|%s" % k: {"years": v["years"], "plain": v["plain"], "arms": {kq(a): b for a, b in v["arms"].items()}} for k, v in R["legs"].items()},
            "port": {e: {"years": v["years"], "plain": v["plain"], "arms": {kq(a): b for a, b in v["arms"].items()}} for e, v in R["port"].items()},
            "approx": {"%s|%s|K%d" % k: {"deep": f["deep"], "scales": f["scales"]} for k, f in R["approx"].items()},
            "judge": {"%s|K%d_q%.2f" % k: {"verdict": v.get("verdict"), "p_sign": v.get("p_sign"), "pos": v.get("pos"), "n": v.get("n_signed")} for k, v in J.items()},
            "predictions": [{"id": a, "text": b, "verdict": c, "why": d} for a, b, c, d in score(R)]}


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def ok(c, m):
        if not c:
            fails.append(m)

    M = [1.0, 1.0, 2.0, 4.0]
    W = [0.0, 10.0, 20.0, 30.0]
    # lot-pips and its inverse
    ok(abs(lotpips(M, W, 3, 25.0) - (25 + 15 + 10)) < 1e-12, "lotpips of 3 knees at 25")
    ok(abs(solve_x(M, W, 3, 50.0) - 25.0) < 1e-12, "solve_x inverts lotpips")
    ok(abs(x_peak(W, 3) - 25.0) < 1e-12 and abs(x_peak(W, 4) - 35.0) < 1e-12, "x_peak half way / beyond the last knee")
    # a synthetic basket with c = 2 money per lot-pip: x goes 5, 15, 25, 35, 31, then closes at x = 14 (profit)
    xs = [5.0, 15.0, 25.0, 35.0, 31.0]
    c = 2.0
    nopen = [1, 2, 3, 4, 4]
    fl = [-c * lotpips(M, W, n, x) for n, x in zip(nopen, xs)]
    mg = [10.0 * sum(M[:n]) for n in nopen]
    ep = [i * HOUR for i in range(7)]
    fl += [0.0, 0.0]
    mg += [0.0, 0.0]
    xc = 14.0
    prof = -c * lotpips(M, W, 4, xc)
    bask = [(60, 5 * HOUR + 60, prof, 4)]
    sp = split_side(ep, fl, mg, bask, M, W, 2)
    ok(len(sp["scales"]) == 1 and abs(sp["scales"][0] - c) < 1e-9, "the scale is recovered: %r" % sp["scales"])
    want_fd = [0.0, 0.0, -c * M[2] * (25 - 20), -c * (M[2] * (35 - 20) + M[3] * (35 - 30)), -c * (M[2] * (31 - 20) + M[3] * (31 - 30)), 0.0, 0.0]
    ok(all(abs(a - b) < 1e-9 for a, b in zip(sp["FD"], want_fd)), "deep floating by hour: %r vs %r" % (sp["FD"], want_fd))
    ok(abs(sp["MD"][3] - mg[3] * 6.0 / 8.0) < 1e-9, "deep margin share of the open lots")
    want_pd = -c * (M[2] * (14 - 20) + M[3] * (14 - 30))
    ok(abs(sp["PD"][0] - want_pd) < 1e-9 and sp["PD"][0] > 0, "the deep knees carry their part of the take: %r vs %r" % (sp["PD"], want_pd))
    sp_shallow = split_side(ep, fl, mg, bask, M, W, 4)
    ok(not sp_shallow["PD"] and all(v == 0.0 for v in sp_shallow["FD"]), "a basket that did not pass K stays whole")
    # split conserves the leg: main + sub = plain, hour by hour and in profit
    A = {"ep": ep, "a": 0, "b": 7 * HOUR, "car": {"long": fl, "short": [0.0] * 7}, "mc": {"long": mg, "short": [0.0] * 7},
         "bask": {"long": bask, "short": []}}
    main, sub, facts = split(A, {"long": (M, W), "short": (M, W)}, 2)
    ok(all(abs(main["car"]["long"][i] + sub["car"]["long"][i] - fl[i]) < 1e-9 for i in range(7)), "main + sub floating = plain")
    ok(abs(main["bask"]["long"][0][2] + sub["bask"]["long"][0][2] - prof) < 1e-9, "main + sub profit = plain profit")
    ok(facts["deep"]["long"] == 1, "one deep basket")
    # the sub-account: big enough -> no blow, keeps the deep take; tiny -> blown once, loses D_sub and the take
    big = sub_money(sub, 1000.0)
    ok(big["deaths"] == 0 and abs(big["net"] - want_pd) < 1e-9, "a sub-account that lives keeps the deep take: %r" % big)
    tiny = sub_money(sub, 10.0)
    ok(tiny["deaths"] == 1 and abs(tiny["net"] + 10.0) < 1e-9, "a blown sub-account costs D_sub and its take: %r" % tiny)
    fakeR = {"legs": {("X", "ours"): {}, ("Y", "ours"): {}, ("Z", "ours"): {}},
             "approx": {("X", "ours", MAIN[0]): {"scales": {"long": [1.0, 4.0], "short": []}},
                        ("Y", "ours", MAIN[0]): {"scales": {"long": [1.0, 6.0], "short": [1.0]}},
                        ("Z", "ours", MAIN[0]): {"scales": {"long": [], "short": []}}}}
    ok(fit_split(fakeR) == ([("X", "ours")], [("Y", "ours")]), "fit split: spread 4 fits, 6 does not, no deep basket left out")
    ok(verdict(1.0, 1.03) == "won" and verdict(1.0, 1.01) == "tie" and verdict(-1.0, -1.05) == "lost", "tie band verdicts")
    if fails:
        print("[t634 self-test] FAIL %d" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("[t634 self-test] OK (lot-pips and its inverse, scale recovery, deep floating/margin/take of a synthetic basket, conservation, sub-account blow)")
    return 0


# ----------------------------------------------------------------------------- CLI
def mini(sym: str = "GBPCAD", era: str = "mid") -> int:
    """Judged mini-run: one leg, one era. The changed path fires iff deep baskets exist and the arm's capital differs from the plain floor;
    conservation (main + sub = plain) is checked on the real document."""
    import t629_side_burden as T
    V = T.load((sym,), log=lambda *a: None)
    R = study(V, Ks=(10,), Qs=(0.25,), portfolio=False, log=print)
    A = K5.arrays(V[sym][era])
    main, sub, facts = split(A, {k: ladder(champion_cfg(sym), k) for k in SIDES}, 10)
    cons = max(abs(main["car"][k][i] + sub["car"][k][i] - A["car"][k][i]) for k in SIDES for i in range(len(A["car"][k])))
    consp = max(abs(main["bask"][k][j][2] - A["bask"][k][j][2] + next((x[2] for x in sub["bask"][k] if x[0] == A["bask"][k][j][0]), 0.0))
                for k in SIDES for j in range(len(A["bask"][k])))
    row = R["legs"][(sym, era)]
    print("[t634 mini] %s %s: deep baskets %r, min deep floating %.0f, conservation floating %.2e profit %.2e" % (sym, era, facts["deep"], facts["min_fd"], cons, consp))
    print("[t634 mini]   plain income %.0f floor %.0f | arm main floor %.0f + D_sub %.0f, sub net %.0f, blows %d, ratio %s vs %s" % (
        row["plain"]["income"], row["plain"]["floor"], row["arms"][(10, 0.25)]["main_floor"], row["arms"][(10, 0.25)]["D_sub"],
        row["arms"][(10, 0.25)]["sub_net"], row["arms"][(10, 0.25)]["sub_blows"], _r(row["arms"][(10, 0.25)]["ratio"]), _r(row["plain"]["ratio"])))
    return 0 if cons < 1e-6 and consp < 1e-6 else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        return mini()
    if not a.report:
        ap.print_help()
        return 2
    import t629_side_burden as T
    views = T.load(LIVE, log=lambda s: print(s, flush=True))
    R = study(views, log=lambda s: print(s, flush=True))
    J = judges(R)
    txt = render(R, J)
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        with io.open(os.path.splitext(a.write)[0] + ".json", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(to_json(R, J), fh, ensure_ascii=False, indent=1, default=str)
        print("[t634] wrote %s (+ .json)" % a.write)
    else:
        sys.stdout.write(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
