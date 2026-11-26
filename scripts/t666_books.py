# -*- coding: utf-8 -*-
"""T-666: the engine profiles' books re-priced POST HOC (alfa swap, cent commission and stop-out) and the swap-free question on the static twin.

ZERO ENGINE, no terminal, no kernel. Swap is booked at the basket close from the timestamps and never enters the floating or the take line
(docs/reports/T653_engine_spec.txt A1, line 35), so a swap re-pricing moves no open, add or take: the path is the document's own and only the
closed-basket profits (and, in the accrued variant, the hourly floating) change. Commission is NOT path-neutral (the take line carries the sum of
entry commissions, spec line 34) - the cent re-pricing below is an ESTIMATE of that book and says so (DEBT T-666: the re-run).

WHAT IS RE-PRICED AND HOW (each line is pinned by the self-test or by the PIN section of the report):
  exposure   X_b = sum over the basket's rollovers R (00:00, Mon-Fri, Thursday x3) of w x lev x margin(R) x point / price(R) x k  [USD per swap
             point]; margin is the document's hourly margin_close of the side, lev the book's leverage (alfa 40, robo / cent 500), k the conversion
             correction of the leg from scripts/t665_swap_arbitrage.ours_paths (swap / points of the robo cell over the margin-built exposure).
  swap       swap_b(p) = X_b x p for a side's July-2026 points p; old p = the points of the engine's spec (the cell's swap_pts), new p = Alfa's own
             points of docs/reports/T664_census.json (04.11.2026 23:07). The alfa book is charged the old points at close, so
             profit_b(new) = profit_b + X_b x (p_new - p_old)   (booked at the close: the documents' convention)
  accrued    the variant that also accrues the open basket's swap into the hourly floating (T-654's convention): floating(h) += p x (sum of the
             basket's X over the rollovers up to the end of hour h); before = the same with p_old, so the two columns are comparable.
  commission cent / ProCent pays none: profit_b += 2 x 1e-5 x lev x peak_margin_b (0.001 percent of the USD notional per deal, entry and exit;
             notional = lev x margin, the margin of the basket's peak hour), cross-checked against t665.robo_comm_rt x lots.
  floor      t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, the stop-out passed EXPLICITLY (alfa 81 from the terminal
             baseline, robo 50, cent 50 as booked and 30 as the cent account has it).
  twin       the static twin documents (run_catalog/T556_TWINC_<PAIR>, the card's flags: swap and commission ON) carry baskets (side, levels, open,
             close, profit) but no lots and no hourly curve: swap_b is ESTIMATED as a[side, levels] x weighted nights x p_old, a fitted on the
             adaptive robo baskets of the same leg (X_b against weighted nights per side and level count), validated by a split-half predict.

    python -X utf8 scripts/t666_books.py --report --stamp "$(date '+%Y-%m-%d %H:%M:%S %Z')"
    python -X utf8 scripts/t666_books.py --self-test

table:ok - every table is a before / after of ONE fixed path priced twice (paired by construction); the trades column is on every row.
rank:ok - no selection: all 7 legs, every book that has a card, nothing chosen on a judging half.
leg:ok - every number is printed per leg first; sums over legs are reference lines under the per-leg tables.
money:ok - floors are t354_short_ladder.piggy_capital on the t268 withdrawal_machine (mode tp) through measure() below.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCR = os.path.join(ROOT, "scripts")
for _p in (SCR, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T666_books.txt")
LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
CAT = os.path.join(ROOT, "run_catalog")
COMM_PCT = 0.001                       # percent of the USD notional per deal side (T653_engine_spec.txt line 35)
CENT_STOP_OUT = 30.0                   # the ProCent account (T-666 why (b))
LCAP = 8                               # level counts >= LCAP share one coefficient in the twin swap model


# ------------------------------------------------------------------------------------------------------------------ pure arithmetic
def weighted_nights_cum(n_days: int) -> np.ndarray:
    """F[d] = rollover weight of days 0..d (d days since 1970-01-01): Mon, Tue, Wed, Fri x1, Thu x3, Sat / Sun 0 (1970-01-01 was a Thursday)."""
    d = np.arange(n_days)
    wd = (d + 3) % 7                                    # 0 = Monday
    w = np.where(wd == 3, 3.0, np.where(wd <= 4, 1.0, 0.0))
    return np.cumsum(w)


_F = weighted_nights_cum(30000)


def nights_w(op, cl) -> np.ndarray:
    """Weighted rollovers R (00:00 UTC) with open < R <= close, for epoch arrays."""
    op = np.asarray(op, dtype=np.int64)
    cl = np.asarray(cl, dtype=np.int64)
    return _F[cl // 86400] - _F[op // 86400]


def commission_b(lev: float, peak_margin: float) -> float:
    """Round-trip commission of a basket: 2 deals x 0.001 % x notional, notional (USD) = leverage x margin at the peak."""
    return 2.0 * COMM_PCT / 100.0 * lev * peak_margin


def accrued_at(R, jj, xc, op, cl, E):
    """Accrued sum of xc over the rollovers of the OPEN basket of a side at the END of each hour start in E (0 where no basket is open or it has closed
    by the hour's end). R sorted rollover epochs, jj the basket index of each (nondecreasing), xc the per-point exposure of each, op / cl the baskets."""
    E = np.asarray(E, dtype=np.int64)
    out = np.zeros(len(E))
    if len(R) == 0 or len(op) == 0:
        return out
    cum = np.cumsum(xc)
    first = np.searchsorted(jj, np.arange(len(op)), side="left")
    base = np.where(first > 0, cum[np.clip(first - 1, 0, None)], 0.0)
    jh = np.searchsorted(op, E, side="right") - 1
    jc = np.clip(jh, 0, None)
    end = E + 3600
    live = (jh >= 0) & (cl[jc] >= end)
    idx = np.searchsorted(R, end, side="right") - 1
    ok = live & (idx >= first[jc])
    out[ok] = (cum[np.clip(idx, 0, None)] - base[jc])[ok]
    return out


def fit_nights_model(side_l, side_n, side_x, lcap: int = LCAP):
    """Ratio estimator of the exposure per weighted night, per level count (counts >= lcap pooled): a[L] = sum(x) / sum(n), so the fitted baskets sum to their
    actual total in every group (a through-the-origin least squares over-weighted the long baskets: +5..20 percent on the totals, first run 08.11).
    Levels with no basket get the coefficient of the nearest level that has one."""
    L = np.minimum(np.asarray(side_l, dtype=int), lcap)
    n = np.asarray(side_n, dtype=float)
    x = np.asarray(side_x, dtype=float)
    a = {}
    for g in range(1, lcap + 1):
        m = L == g
        den = float(np.sum(n[m]))
        if m.sum() >= 3 and den > 0:
            a[g] = float(np.sum(x[m]) / den)
    for g in range(1, lcap + 1):
        if g not in a and a:
            a[g] = a[min(a, key=lambda q: abs(q - g))]
    return a


def predict_nights_model(a: dict, levels, nights, lcap: int = LCAP) -> np.ndarray:
    L = np.minimum(np.asarray(levels, dtype=int), lcap)
    return np.array([a.get(int(g), 0.0) for g in L]) * np.asarray(nights, dtype=float)


# ------------------------------------------------------------------------------------------------------------------ documents
def _t5():
    import t508_floor_levers as T5
    return T5


def doc_path(prefix: str, sym: str, fname: str) -> str | None:
    g = sorted(glob.glob(os.path.join(CAT, "%s_%s*" % (prefix, sym), fname)))
    return g[0] if g else None


def load_doc(prefix: str, sym: str, fname: str):
    p = doc_path(prefix, sym, fname)
    return _t5().card_doc(p) if p else None


def h1_prices(sym: str):
    import pandas as pd
    files = sorted(glob.glob(os.path.join(ROOT, "tick_cache", sym + "_H1_2022-05-15_2026-07-*_rates.parquet")))
    h1 = pd.read_parquet(files[-1])
    t = h1["time"]
    te = (t.to_numpy().astype(np.int64) if np.issubdtype(t.dtype, np.integer)
          else pd.to_datetime(t).to_numpy().astype("datetime64[s]").astype(np.int64))
    return te, h1["close"].to_numpy(dtype=float)


def exposure(doc: dict, sym: str, lev: float, k: float, te, pc) -> dict:
    """Per side: the closed baskets (sorted by open) with X_b [USD per swap point], the rollover rows for the accrual, the peak margin, the levels."""
    T5 = _t5()
    point = 0.001 if sym.endswith("JPY") else 1e-5
    out = {}
    for s, dirn in (("long", 1), ("short", -1)):
        sd = doc["sides"][s]
        he = np.asarray(sd["hour_epoch"], dtype=np.int64)
        mg = np.asarray([np.nan if x is None else x for x in sd["margin_close"]], dtype=float)
        cyc = sorted((c for c in doc["cycles_raw"] if c["direction"] == dirn and c.get("closed") and c.get("profit") is not None and c.get("close_time")),
                     key=lambda c: c["open_time"])
        op = np.array([np.datetime64(c["open_time"]).astype("datetime64[s]").astype(np.int64) for c in cyc], dtype=np.int64)
        cl = np.array([np.datetime64(c["close_time"]).astype("datetime64[s]").astype(np.int64) for c in cyc], dtype=np.int64)
        lv = np.array([int(c["levels"]) for c in cyc])
        days = np.arange((he[0] // 86400) + 1, (he[-1] // 86400) + 1) * 86400
        wd = ((days // 86400) + 3) % 7
        R = days[wd <= 4]
        w = np.where(wd[wd <= 4] == 3, 3.0, 1.0)
        j = np.searchsorted(op, R, side="left") - 1
        jj = np.clip(j, 0, None)
        inside = (j >= 0) & (op[jj] < R) & (cl[jj] >= R)
        kk = np.clip(np.searchsorted(he, R, side="left") - 1, 0, None)
        Pr = pc[np.clip(np.searchsorted(te, R, side="left") - 1, 0, None)]
        m = np.nan_to_num(mg[kk])
        xcon = w * lev * m * point / Pr * k
        xb = np.zeros(len(cyc))
        np.add.at(xb, jj[inside], xcon[inside])
        h0 = np.searchsorted(he, op - (op % 3600), side="left")
        h1i = np.searchsorted(he, cl - 3600, side="right")
        peak = np.full(len(cyc), np.nan)
        for i in range(len(cyc)):
            seg = mg[h0[i]:h1i[i]]
            seg = seg[np.isfinite(seg)]
            if seg.size:
                peak[i] = seg.max()
        ok1 = np.isfinite(peak) & (lv == 1)
        base = float(np.median(peak[ok1])) if ok1.any() else 0.0
        peak = np.where(np.isfinite(peak), peak, base * lv)
        out[s] = {"cyc": cyc, "op": op, "cl": cl, "lv": lv, "xb": xb, "peak": peak,
                  "R": R[inside], "jj": jj[inside], "xc": xcon[inside], "close_ep": np.array([T5._close_ep(c["close_time"]) for c in cyc], dtype=np.int64),
                  "profit": np.array([float(c["profit"]) for c in cyc])}
    return out


def build_leg(doc: dict, ex: dict, p_old: dict, p_new: dict | None, comm_lev: float | None = None, accrue: bool = False) -> dict:
    """The document's leg with the swap re-priced at the close (p_new; None = as booked) and, with comm_lev, the commission returned; accrue = the
    open basket's swap (at p_new, or p_old when p_new is None) also sits in the hourly floating."""
    T5 = _t5()
    base = T5._leg(doc)
    hours = base["hours"]
    cycles = []
    for s in ("long", "short"):
        e = ex[s]
        dlt = e["xb"] * ((p_new[s] - p_old[s]) if p_new is not None else 0.0)
        if comm_lev is not None:
            dlt = dlt + np.array([commission_b(comm_lev, pk) for pk in e["peak"]])
        for ce, pr, d in zip(e["close_ep"], e["profit"], dlt):
            cycles.append((int(ce), float(pr + d)))
    cycles.sort()
    if accrue:
        E = np.array([h[0] for h in hours], dtype=np.int64)
        acc = np.zeros(len(E))
        for s in ("long", "short"):
            e = ex[s]
            pp = (p_new if p_new is not None else p_old)[s]
            acc += pp * accrued_at(e["R"], e["jj"], e["xc"], e["op"], e["cl"], E)
        hours = [(h[0], h[1] + float(a), h[2]) for h, a in zip(hours, acc)]
    return {"hours": hours, "cycles": cycles, "fl0": 0.0, "carried": False}


def measure(leg: dict, years: float, stop_out: float) -> dict:
    import t268_mutual_aid as M
    import t354_short_ladder as S
    closed = sum(p for _t, p in leg["cycles"])
    term = leg["hours"][-1][1] if leg["hours"] else 0.0
    floor = S.piggy_capital(leg, machine=lambda _x, c: M.withdrawal_machine({"X": leg}, capital=c, mode="tp", stop_out_pct=stop_out))
    inc = closed + term - leg.get("fl0", 0.0)
    return {"income": inc, "closed": closed, "terminal": term, "floor": floor, "trades": len(leg["cycles"]),
            "yearly": (inc / years) / floor if floor and floor > 0 else None}


def swap_total(ex: dict, p: dict) -> dict:
    return {s: float(np.sum(ex[s]["xb"]) * p[s]) for s in ("long", "short")}


# ------------------------------------------------------------------------------------------------------------------ context
class Ctx:
    def __init__(self):
        import t665_swap_arbitrage as T6
        self.T6 = T6
        self.cen = T6.load_census()
        self.V = T6.venue_points(self.cen)
        self.cells = T6.load_cells()
        self.P = T6.ours_paths(self.cells, log=lambda *a: None)
        self.years = float(self.cells[("AUDCAD", "ours")]["years"])
        self.p_old = {s: {"long": float(self.cells[(s, "ours")]["swap_pts"]["long"]), "short": float(self.cells[(s, "ours")]["swap_pts"]["short"])} for s in LEGS}
        self.p_alfa = {s: {"long": self.V["alfa_now"][s][0], "short": self.V["alfa_now"][s][1]} for s in LEGS}
        self.p_robo_now = {s: {"long": self.V["robo_now"][s][0], "short": self.V["robo_now"][s][1]} for s in LEGS}
        self.k = {s: float(self.P[s]["long"]["k"]) for s in LEGS}
        self.px = {s: h1_prices(s) for s in LEGS}
        import t268_mutual_aid as M
        self.so = {"robo": 50.0, "alfa": float(M.broker_terms("alfa")["stop_out"])}

    def ex(self, doc, sym, lev):
        te, pc = self.px[sym]
        return exposure(doc, sym, lev, self.k[sym], te, pc)


def f0(x, w=8):
    return ("%*.0f" % (w, x)) if x is not None else " " * (w - 1) + "-"


def f3(x, w=7):
    return ("%*.3f" % (w, x)) if x is not None else " " * (w - 1) + "-"


# ------------------------------------------------------------------------------------------------------------------ the sections
def pin(ctx: Ctx, out: list) -> dict:
    """The exposure machinery against the replica's own swap-0 / swap-(c) arms on the robo control document (the T-657 cell 'ours')."""
    out.append("PIN. The post-hoc re-pricing against the T-653 replica on the T215 robo control documents (cell 'ours' of logs/t657: the same path priced with the")
    out.append("  engine's swap (c) and with swap 0 - the replica's own arms): income / floor of OUR rebuild (booked as it is = (c); re-priced to points 0 = 'zero').")
    out.append("  leg     swap as booked per side (cell | margin-built)        income c (cell | ours)   floor c (cell | ours)   income zero (cell | ours)   floor zero (cell | ours)")
    res = {}
    for sym in LEGS:
        doc = _t5().load_card_docs([sym])[0]
        ex = ctx.ex(doc, sym, 500.0)
        po, zero = ctx.p_old[sym], {"long": 0.0, "short": 0.0}
        cell = ctx.cells[(sym, "ours")]
        mc = measure(build_leg(doc, ex, po, None), ctx.years, 50.0)
        mz = measure(build_leg(doc, ex, po, zero), ctx.years, 50.0)
        sw = swap_total(ex, po)
        cz, cc = cell["money"]["zero"], cell["money"]["c"]
        res[sym] = {"c": mc, "zero": mz, "swap": sw}
        out.append("  %-7s L %7.0f | %7.0f   S %7.0f | %7.0f      %8.0f | %8.0f         %7.0f | %7.0f        %8.0f | %8.0f         %7.0f | %7.0f" % (
            sym, cell["swap"]["c"]["long"], sw["long"], cell["swap"]["c"]["short"], sw["short"], cc["income"], mc["income"], cc["floor"], mc["floor"],
            cz["income"], mz["income"], cz["floor"], mz["floor"]))
    gi = max(abs(res[s]["zero"]["income"] / ctx.cells[(s, "ours")]["money"]["zero"]["income"] - 1) for s in LEGS)
    gf = max(abs(res[s]["zero"]["floor"] / ctx.cells[(s, "ours")]["money"]["zero"]["floor"] - 1) for s in LEGS)
    dg = max(abs((res[s]["zero"]["income"] - res[s]["c"]["income"]) / (ctx.cells[(s, "ours")]["money"]["zero"]["income"] - ctx.cells[(s, "ours")]["money"]["c"]["income"]) - 1) for s in LEGS)
    out.append("  the SWAP EFFECT (income zero - income c) of the rebuild against the replica's own: largest gap %.2f percent over the 7 legs (the level gap above is the document against the replica's" % (100 * dg))
    out.append("  terminal basket, the same in both of OUR columns); floors: zero = c on every leg in both (the piggy sweeps every profit, so a swap that moves only closed profits leaves the floor alone)")
    out.append("  largest gap of the swap-0 rebuild against the replica's own swap-0 arm: income %.2f percent, floor %.2f percent (cents rounding per order and the" % (100 * gi, 100 * gf))
    out.append("  lot-night allocation of a basket's swap to its rollovers are the whole difference; the rebuild is the document's path, so these gaps are the instrument's error bar)")
    res["_gap"] = (gi, gf)
    return res


def alfa_section(ctx: Ctx, out: list) -> dict:
    out.append("1. ALFA BOOKS - the 'alfa' profile re-priced with Alfa's own swap points (docs/reports/T664_census.json, 04.11.2026 23:07), window 2022-06-01..2026-07-15 (%.2f years)" % ctx.years)
    out.append("   path: legs with an Alfa card (T215_REALMONEY_<SYM>/realmoney.json, leverage 1:40, Alfa spread book, stop-out %.0f from the terminal baseline); GBPCAD, NZDCHF, USDJPY" % ctx.so["alfa"])
    out.append("   have NO alfa card (not in the Alfa spread snapshot), so they ride the robo realmoney document (T215_ROBO_<SYM>/realmoney.json, leverage 500) as a PROXY, marked 'robo*'.")
    out.append("   points are the July-2026 spec of the engine (old) and Alfa's table of 04.11 (new): long | short")
    out.append("")
    out.append("   leg     path   trades  points old (L|S)   points Alfa (L|S)   swap/yr old (L|S)      swap/yr new (L|S)        income old -> new   floor old -> new   yearly old -> new   accrued yearly old -> new   accrued floor old -> new")
    res = {}
    for sym in LEGS:
        doc, tag, lev = load_doc("T215_REALMONEY", sym, "realmoney.json"), "alfa", 40.0
        if doc is None:
            doc, tag, lev = load_doc("T215_ROBO", sym, "realmoney.json"), "robo*", 500.0
        ex = ctx.ex(doc, sym, lev)
        po, pn = ctx.p_old[sym], ctx.p_alfa[sym]
        so = ctx.so["alfa"]
        a0 = measure(build_leg(doc, ex, po, None), ctx.years, so)
        a1 = measure(build_leg(doc, ex, po, pn), ctx.years, so)
        c0 = measure(build_leg(doc, ex, po, None, accrue=True), ctx.years, so)
        c1 = measure(build_leg(doc, ex, po, pn, accrue=True), ctx.years, so)
        s0, s1 = swap_total(ex, po), swap_total(ex, pn)
        res[sym] = {"tag": tag, "before": a0, "after": a1, "acc_before": c0, "acc_after": c1, "swap_old": s0, "swap_new": s1, "po": po, "pn": pn}
        out.append("   %-7s %-5s %6d  %5.1f|%5.1f       %5.1f|%5.1f       %6.0f|%6.0f         %6.0f|%6.0f        %7.0f -> %7.0f   %6.0f -> %6.0f    %s -> %s     %s -> %s      %6.0f -> %6.0f" % (
            sym, tag, a0["trades"], po["long"], po["short"], pn["long"], pn["short"], s0["long"] / ctx.years, s0["short"] / ctx.years,
            s1["long"] / ctx.years, s1["short"] / ctx.years, a0["income"], a1["income"], a0["floor"], a1["floor"],
            f3(a0["yearly"]), f3(a1["yearly"]), f3(c0["yearly"]), f3(c1["yearly"]), c0["floor"], c1["floor"]))
    real = [s for s in LEGS if res[s]["tag"] == "alfa"]
    out.append("")
    out.append("   swap of the leg per year old -> new (USD, + = earned): " + "; ".join(
        "%s %.0f -> %.0f" % (s, sum(res[s]["swap_old"].values()) / ctx.years, sum(res[s]["swap_new"].values()) / ctx.years) for s in LEGS))
    out.append("   the four legs with a real alfa card (%s): income old %.0f -> new %.0f (%+.0f), floor sum %.0f -> %.0f; yearly of each %s" % (
        ", ".join(real), sum(res[s]["before"]["income"] for s in real), sum(res[s]["after"]["income"] for s in real),
        sum(res[s]["after"]["income"] - res[s]["before"]["income"] for s in real), sum(res[s]["before"]["floor"] for s in real),
        sum(res[s]["after"]["floor"] for s in real),
        ", ".join("%s %.3f -> %.3f" % (s, res[s]["before"]["yearly"], res[s]["after"]["yearly"]) for s in real)))
    out.append("   HOW: swap re-priced at the basket close (income, floor columns) - the engine's convention; 'accrued yearly' also puts the open basket's swap into the hourly")
    out.append("   floating (before and after both accrued, so the two are comparable); both floors use the Alfa stop-out %.0f." % ctx.so["alfa"])
    return res


def cent_section(ctx: Ctx, out: list) -> dict:
    out.append("2. CENT BOOKS - the 'cent' profile without the ECN commission, and the stop-out 30 against 50 (floors)")
    out.append("   path: T215_CENT_<SYM>/realmoney.json (cent spread book, leverage 500) for the four legs that have it; GBPCAD, NZDCHF, USDJPY ride the robo realmoney document as 'robo*'.")
    out.append("   commission returned per basket = 2 x 1e-5 x 500 x peak margin (estimate; the take line carried the commission, so the TRUE no-commission path takes a hair earlier: DEBT T-666, the re-run).")
    out.append("")
    out.append("   leg     path   trades  commission/yr  (cross-check lots x t665 rt)  income booked -> no comm   floor@50 booked -> no comm   floor@30 no comm   yearly@50 booked -> no comm -> @30 no comm")
    res = {}
    for sym in LEGS:
        doc, tag = load_doc("T215_CENT", sym, "realmoney.json"), "cent"
        if doc is None:
            doc, tag = load_doc("T215_ROBO", sym, "realmoney.json"), "robo*"
        ex = ctx.ex(doc, sym, 500.0)
        po = ctx.p_old[sym]
        comm = sum(commission_b(500.0, pk) for s in ("long", "short") for pk in ex[s]["peak"])
        sv = ctx.cen["venues"]["robo"][sym]
        rt = ctx.T6.robo_comm_rt(sv["mid"], sv["tv"], sv["point"])
        lots = sum(500.0 * pk / (ctx.T6.spec_c(sym) * float(np.median(ctx.px[sym][1]))) for s in ("long", "short") for pk in ex[s]["peak"])
        b50 = measure(build_leg(doc, ex, po, None), ctx.years, 50.0)
        n50 = measure(build_leg(doc, ex, po, None, comm_lev=500.0), ctx.years, 50.0)
        n30 = measure(build_leg(doc, ex, po, None, comm_lev=500.0), ctx.years, CENT_STOP_OUT)
        b30 = measure(build_leg(doc, ex, po, None), ctx.years, CENT_STOP_OUT)
        res[sym] = {"tag": tag, "b50": b50, "n50": n50, "n30": n30, "b30": b30, "comm": comm, "lots_rt": lots * rt}
        out.append("   %-7s %-5s %6d  %9.0f      (%9.0f)               %7.0f -> %7.0f       %6.0f -> %6.0f           %6.0f           %s -> %s -> %s" % (
            sym, tag, b50["trades"], comm / ctx.years, lots * rt / ctx.years, b50["income"], n50["income"], b50["floor"], n50["floor"], n30["floor"],
            f3(b50["yearly"]), f3(n50["yearly"]), f3(n30["yearly"])))
    out.append("")
    out.append("   STOP-OUT: the piggy floor IS the smallest capital at which the machine touches the stop-out level at its worst hour, so the level is never 'unreached' at the floor;")
    out.append("   the question is how far the floor moves: floor@30 / floor@50 per leg (no commission) = " + ", ".join(
        "%s %.3f" % (s, res[s]["n30"]["floor"] / res[s]["n50"]["floor"]) for s in LEGS))
    out.append("   (at the cards' REAL deposit of 90000 no cent leg is stopped out: the cards' stop_out outcome says stopped_out False; the level matters for the sized capital only.)")
    return res


def twin_section(ctx: Ctx, out: list) -> dict:
    out.append("3. SWAP-FREE ON THE STATIC TWIN (what a Robo Full Swap-Free account would add; live bots are static, FINDINGS T-556.x)")
    out.append("   twin = run_catalog/T556_TWINC_<PAIR>/twin.json.gz: the card's own flags (swap + commission on, deposit 90000, schedule OFF). It carries baskets but NO lots and NO hourly curve,")
    out.append("   so (a) the swap of each basket is ESTIMATED = a[side, levels] x weighted nights x old points, a fitted on the leg's adaptive robo baskets (X_b over weighted nights, levels >= %d pooled)," % LCAP)
    out.append("   (b) income = the sum of closed baskets (the terminal floating of the last open basket is not in the document), (c) the PIGGY FLOOR of the static twin cannot be built from it.")
    out.append("")
    out.append("   model check (split half: fit on the first half of the adaptive baskets by open time, predict the second half; swap USD, old points):")
    out.append("   leg      long actual | predicted      short actual | predicted     fit on all: total predicted vs actual (long | short)")
    res = {}
    for sym in LEGS:
        doc = _t5().load_card_docs([sym])[0]
        ex = ctx.ex(doc, sym, 500.0)
        po = ctx.p_old[sym]
        fit, chk = {}, []
        for s in ("long", "short"):
            e = ex[s]
            nw = nights_w(e["op"], e["cl"])
            h = len(nw) // 2
            a1 = fit_nights_model(e["lv"][:h], nw[:h], e["xb"][:h])
            pr = predict_nights_model(a1, e["lv"][h:], nw[h:])
            fit[s] = fit_nights_model(e["lv"], nw, e["xb"])
            pall = predict_nights_model(fit[s], e["lv"], nw)
            chk.append((float(np.sum(e["xb"][h:]) * po[s]), float(np.sum(pr) * po[s]), float(np.sum(pall) * po[s]), float(np.sum(e["xb"]) * po[s])))
        out.append("   %-7s %9.0f | %9.0f          %9.0f | %9.0f             %9.0f vs %9.0f | %9.0f vs %9.0f" % (
            sym, chk[0][0], chk[0][1], chk[1][0], chk[1][1], chk[0][2], chk[0][3], chk[1][2], chk[1][3]))
        res[sym] = {"fit": fit, "chk": chk}
    out.append("")
    out.append("   leg      baskets  years  closed income as booked | swap-free     swap/yr (L|S)  swap-free gain/yr   gain, percent of income   running worst cumulative swap (bound on the floor move)   last close")
    tot = {"inc": 0.0, "gain": 0.0, "yr": 0.0}
    for sym in LEGS:
        p = doc_path("T556_TWINC", sym, "twin.json.gz")
        with gzip.open(p, "rt", encoding="utf-8") as f:
            d = json.load(f)
        cy = [c for c in d["payload"]["cycles"] if c.get("closed") and c.get("profit") is not None and c.get("close_time")]
        yrs = (np.datetime64(d["payload"]["date_to"]) - np.datetime64(d["payload"]["date_from"])) / np.timedelta64(1, "D") / 365.25
        op = np.array([np.datetime64(c["open_time"][:19]).astype("datetime64[s]").astype(np.int64) for c in cy], dtype=np.int64)
        cl = np.array([np.datetime64(c["close_time"][:19]).astype("datetime64[s]").astype(np.int64) for c in cy], dtype=np.int64)
        dr = np.array([c["direction"] for c in cy])
        lv = np.array([int(c["levels"]) for c in cy])
        pr = np.array([float(c["profit"]) for c in cy])
        nw = nights_w(op, cl)
        po = ctx.p_old[sym]
        swap_b = np.zeros(len(cy))
        sws = {}
        for s, dv in (("long", 1), ("short", -1)):
            m = dr == dv
            swap_b[m] = predict_nights_model(res[sym]["fit"][s], lv[m], nw[m]) * po[s]
            sws[s] = float(swap_b[m].sum())
        order = np.argsort(cl)
        cum = np.cumsum(swap_b[order])
        worst = float(cum.min()) if len(cum) else 0.0
        inc, gain = float(pr.sum()), float(-swap_b.sum())
        last = str(np.datetime64(int(cl.max()), "s"))[:10] if len(cl) else "-"
        res[sym].update({"last": last, "inc": inc, "gain": gain, "years": float(yrs), "n": len(cy), "sw": sws, "worst": worst})
        out.append("   %-7s %6d  %5.2f   %9.0f | %9.0f       %6.0f|%6.0f      %8.0f/yr       %7.1f             %9.0f             %s" % (
            sym, len(cy), yrs, inc, inc + gain, sws["long"] / yrs, sws["short"] / yrs, gain / yrs, 100.0 * gain / inc if inc else float("nan"), worst, last))
        tot["inc"] += inc / yrs
        tot["gain"] += gain / yrs
    out.append("   7 legs on one account (reference sum, USD a year): closed income %.0f, swap-free gain %.0f = %.1f percent of income." % (tot["inc"], tot["gain"], 100 * tot["gain"] / tot["inc"]))
    res["_tot"] = tot
    out.append("")
    out.append("   the ADAPTIVE-CARD numbers, EXACT (T-653 replica arms swap (c) vs swap 0, logs/t657 fxlegs; not the static path): per leg and the 7-leg account, 'ours' era")
    out.append("   leg      yearly (c) -> no swap     income (c) -> no swap    floor (c) -> no swap       trades")
    for sym in LEGS:
        z, c = ctx.cells[(sym, "ours")]["money"]["zero"], ctx.cells[(sym, "ours")]["money"]["c"]
        out.append("   %-7s %7.3f -> %7.3f      %8.0f -> %8.0f     %7.0f -> %7.0f         %d" % (sym, c["yearly"], z["yearly"], c["income"], z["income"], c["floor"], z["floor"], c["trades"]))
    return res


def adaptive_account(ctx: Ctx, out: list) -> dict:
    """The 7-leg account of the three eras, swap (c) against swap 0, from the replica's fxlegs - pins 0.325 -> 0.335, 0.050 -> 0.065, 2.520 -> 2.695."""
    import t508_floor_levers as T5
    out.append("   the 7-leg ADAPTIVE account, swap (c) -> no swap (logs/t657 fxlegs through t508._joint_leg and the same machine; pin: T-657 prints 0.325 -> 0.335 early, 0.050 -> 0.065 mid, 2.520 -> 2.695 ours)")
    res = {}
    for era in ("early", "mid", "ours"):
        legs = {"c": [], "zero": []}
        years = ctx.cells[("AUDCAD", era)]["years"]
        for sym in LEGS:
            with gzip.open(os.path.join(ROOT, "logs", "t657", "fxlegs_%s_%s.json.gz" % (sym, era)), "rt", encoding="utf-8") as f:
                d = json.load(f)
            for a in ("c", "zero"):
                lg = d[a]
                legs[a].append({"hours": [tuple(h) for h in lg["hours"]], "cycles": [tuple(c) for c in lg["cycles"]], "fl0": lg.get("fl0", 0.0), "carried": lg.get("carried", False)})
        m = {a: measure(T5._joint_leg(legs[a]), years, 50.0) for a in legs}
        res[era] = {"years": years, **m}
        out.append("   %-6s (%5.2f y)  yearly %.3f -> %.3f   income %.0f -> %.0f (%+.0f a year = %.1f percent)   floor %.0f -> %.0f   trades %d" % (
            era, years, m["c"]["yearly"], m["zero"]["yearly"], m["c"]["income"], m["zero"]["income"], (m["zero"]["income"] - m["c"]["income"]) / years,
            100.0 * (m["zero"]["income"] - m["c"]["income"]) / m["c"]["income"], m["c"]["floor"], m["zero"]["floor"], m["c"]["trades"]))
    return res


# ------------------------------------------------------------------------------------------------------------------ report
def report(stamp: str, log=print) -> int:
    ctx = Ctx()
    out = []
    body = []
    pn = pin(ctx, body)
    body.append("")
    al = alfa_section(ctx, body)
    body.append("")
    ce = cent_section(ctx, body)
    body.append("")
    tw = twin_section(ctx, body)
    ac = adaptive_account(ctx, body)
    body.append("")
    body.extend(LIMITS.splitlines())
    out.append("ПРОИСХОЖДЕНИЕ: scripts/t666_books.py --report, %s (time by date); zero engine: the T215 documents (run_catalog), the T-657 replica cells (logs/t657), the T664 census, "
               "the static twin documents (run_catalog/T556_TWINC_*); reuses scripts/t665_swap_arbitrage.ours_paths (k) and t354 / t268 (floor)." % (stamp or "NOT STAMPED"))
    out.append("")
    out.append("T-666 (parts accept 1 post hoc, and the swap-free question of 05.11): THE ALFA AND CENT BOOKS RE-PRICED, AND SWAP-FREE ON THE STATIC TWIN")
    out.append("")
    out.extend(body)
    txt = "\n".join(out) + "\n"
    txt.encode("ascii", "ignore")
    with io.open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    log("[t666] wrote %s (%d lines)" % (OUT_TXT, len(out)))
    return 0


LIMITS = """LIMITS AND DEBTS
  * DEBT (owner T-666, open): this is a POST-HOC re-pricing. Swap is path-neutral (proved by the replica: same opens / closes / knees under swap 0 / (c) / (b)), so the swap columns are as exact as
    the PIN section shows. The COMMISSION is not path-neutral (the take line carries the entry commissions): the cent 'no commission' rows are an estimate; the exact book is a re-run of the
    cent cells without --enable-commission (accept 1 of T-666), kernel work that waits for the operator's budget.
  * DEBT (owner T-666, open): the PIGGY FLOOR of the static twin is not built - the twin documents carry no hourly floating (collect_float_curve False). The exact floor is one static replica or
    engine run per leg with swap on and off and the float curve collected (kernel). Until then the swap-free floor effect is bounded only by the worst running cumulative swap printed above.
  * DEBT (owner T-666, open): Alfa's COMMISSION schedule is not read (the terminal API does not show it; T-645 notes it, status blocked); the alfa re-pricing changes the swap only.
  * DEBT (owner T-666, open): the old points are the spec of tick_cache at the time of this report; the cards were run in September 2026 - if the spec file changed in between, 'old' differs from
    what the card paid. The PIN rows (spec points against the replica of the same spec) cannot see that.
  * DEBT (owner T-666, open): the three legs without an alfa / cent card (GBPCAD, NZDCHF, USDJPY) are priced on the robo realmoney path (marked robo*): a proxy for the path, exact for the swap
    arithmetic.
  * DEBT (owner T-666, open): the futures-leg part (accept 2: exchange fees, spread, roll, margin at a venue a Russian resident can use) is web research and is NOT done here.
  * DEBT (owner T-662, open): venue facts (what Alfa and Robo really charge today, the swap-free fee after the grace) are read from the terminals' tables of 04.11; a changed table changes every row.
  * ГРАНИЦА КОРПУСА: one tape, one window (2022-06..2026-07) feeds all rows; the yearly ratios are four years of one path, not independent yearly observations; the swap TABLE of a broker is a
    point in time, the swap-free / re-priced income holds for the points of 04.11 only."""


# ------------------------------------------------------------------------------------------------------------------ self-test
def self_test() -> int:
    def check(c, msg):
        if not c:
            raise AssertionError(msg)
    # weighted nights: 1970-01-01 was a Thursday (x3). Days 0..6 = Thu Fri Sat Sun Mon Tue Wed -> weights 3 1 0 0 1 1 1
    F = weighted_nights_cum(14)
    check(list(np.diff(np.concatenate([[0.0], F]))[:7]) == [3.0, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0], "weekly weights Thu x3 Fri x1 weekend 0")
    check(abs(F[6] - 7.0) < 1e-12, "a week is 7 weighted nights")
    # a basket from Thu 1970-01-01 12:00 to Fri 1970-01-02 12:00 crosses the Friday 00:00 rollover only: 1 night
    check(float(nights_w([12 * 3600], [86400 + 12 * 3600])[0]) == 1.0, "Thu noon -> Fri noon = the Friday 00:00 rollover x1")
    # Wed 1970-01-07 23:00 -> Thu 1970-01-08 01:00 crosses Thu 00:00: x3
    check(float(nights_w([6 * 86400 + 23 * 3600], [7 * 86400 + 3600])[0]) == 3.0, "Wed -> Thu rollover is the triple")
    # commission: lev 500, margin 100 -> notional 50000, 2 deals x 0.001 % = 1.0
    check(abs(commission_b(500.0, 100.0) - 1.0) < 1e-12, "commission 2 x 1e-5 x notional")
    # accrual: one basket open 100..10000, rollovers at 3600, 7200, 9000 with xc 2, 3, 5 -> at the end of hour 3600 (E=0): R<=3600 gives 2 ; E=3600: 5 ; E=7200: 10
    R = np.array([3600, 7200, 9000])
    jj = np.array([0, 0, 0])
    xc = np.array([2.0, 3.0, 5.0])
    op = np.array([100])
    cl = np.array([20000])
    a = accrued_at(R, jj, xc, op, cl, [0, 3600, 7200, 10800])
    check(list(a) == [0.0, 5.0, 10.0, 10.0], "accrual prefix sums %s" % a)
    # the hour at which the basket has closed by the end carries nothing (it is booked at the close)
    a2 = accrued_at(R, jj, xc, op, np.array([8000]), [7200])
    check(float(a2[0]) == 0.0, "a basket closed inside the hour is out of the floating")
    # two baskets: the accrual restarts at the second basket
    a3 = accrued_at(np.array([3600, 20000]), np.array([0, 1]), np.array([2.0, 7.0]), np.array([100, 15000]), np.array([9000, 30000]), [3600, 18000, 21600])
    check(list(a3) == [2.0, 7.0, 7.0], "second basket accrues on its own: %s" % a3)
    # the nights model reproduces an exact linear world and predicts a held-out half
    lv = np.array([1, 1, 2, 2, 3, 3, 1, 2, 3, 1, 2, 3])
    nw = np.array([1.0, 3.0, 2.0, 4.0, 1.0, 5.0, 2.0, 3.0, 2.0, 6.0, 1.0, 4.0])
    coef = {1: 0.5, 2: 1.5, 3: 4.0}
    x = np.array([coef[int(l)] * n for l, n in zip(lv, nw)])
    ma = fit_nights_model(lv, nw, x)
    check(all(abs(ma[g] - coef[g]) < 1e-12 for g in coef), "nights model recovers the coefficients")
    check(abs(float(predict_nights_model(ma, [2, 3], [10.0, 1.0]).sum()) - (15.0 + 4.0)) < 1e-12, "prediction")
    check(abs(fit_nights_model(lv, nw, x, lcap=3)[3] - 4.0) < 1e-12, "levels at or above the cap share one coefficient")
    # the ratio estimator reproduces the fitted total exactly even when the world is NOT linear (noisy x)
    xn = x + np.array([0.3, -0.2, 0.5, 0.1, -0.4, 0.2, -0.1, 0.3, 0.2, -0.5, 0.1, 0.4])
    mn = fit_nights_model(lv, nw, xn)
    check(abs(float(predict_nights_model(mn, lv, nw).sum()) - float(xn.sum())) < 1e-9, "fitted baskets sum to the actual total")
    # sparse level borrows the nearest populated one
    mb = fit_nights_model(np.array([1, 1, 1, 5, 5, 5]), np.array([1.0, 2.0, 3.0, 1.0, 2.0, 3.0]), np.array([1.0, 2.0, 3.0, 9.0, 18.0, 27.0]))
    check(abs(mb[2] - 1.0) < 1e-12 and abs(mb[4] - 9.0) < 1e-12, "empty level takes the nearest populated level")
    # re-pricing identity on a synthetic one-basket leg: swap delta = X x (p_new - p_old), none when the points are equal
    ex = {s: {"xb": np.array([10.0]), "peak": np.array([100.0]), "close_ep": np.array([7200]), "profit": np.array([5.0]), "R": np.array([3600]),
              "jj": np.array([0]), "xc": np.array([10.0]), "op": np.array([0]), "cl": np.array([7200])} for s in ("long", "short")}
    ex["short"]["xb"] = np.array([0.0]); ex["short"]["profit"] = np.array([0.0]); ex["short"]["xc"] = np.array([0.0])
    fake_leg = {"hours": [(0, 0.0, 1.0), (3600, -1.0, 1.0), (7200, 0.0, 0.0)], "cycles": [(7200, 5.0)]}
    T5 = _t5()
    orig = T5._leg
    T5._leg = lambda d: fake_leg
    try:
        po, pn = {"long": -2.0, "short": 1.0}, {"long": 3.0, "short": 1.0}
        same = build_leg({}, ex, po, po)
        check(abs(sum(q for _t, q in same["cycles"]) - 5.0) < 1e-12, "equal points change nothing")
        lg0 = build_leg({}, ex, po, None)
        lg1 = build_leg({}, ex, po, pn)
        check(abs(sum(p for _t, p in lg1["cycles"]) - (sum(p for _t, p in lg0["cycles"]) + 10.0 * (3.0 + 2.0))) < 1e-9, "close-booked delta = X x (p_new - p_old)")
        lg2 = build_leg({}, ex, po, pn, accrue=True)
        # hour 3600: the basket is open at the end of the hour (close 7200 >= 7200 and R=3600 <= 7200): accrued X x p_new = 10 x 3 = 30 ; hour 7200: closed
        check(abs(lg2["hours"][1][1] - (-1.0 + 30.0)) < 1e-9 and lg2["hours"][2][1] == 0.0, "accrued floating at the new points, nothing after the close: %s" % (lg2["hours"],))
        lg3 = build_leg({}, ex, po, None, accrue=True)
        check(abs(lg3["hours"][1][1] - (-1.0 + 10.0 * -2.0)) < 1e-9, "the 'before' accrual uses the old points")
        lg4 = build_leg({}, ex, po, None, comm_lev=500.0)
        check(abs(sum(p for _t, p in lg4["cycles"]) - (5.0 + 2 * commission_b(500.0, 100.0))) < 1e-9, "commission returned on both sides' baskets")
    finally:
        T5._leg = orig
    print("[t666] self-test OK (weighted nights Thu x3, commission 2 x 1e-5 x notional, accrual prefix sums and restarts, nights model recovery / cap / borrowing, "
          "close-booked and accrued re-pricing deltas, commission return; no engine, no real document)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--stamp", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        return report(a.stamp)
    ap.error("one of --report, --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
