# -*- coding: utf-8 -*-
"""T-629: WHICH LIVE LEG OR WHICH OF ITS DIRECTIONS MAKES US NERVOUS - zero engine, existing documents only.

WHY (operator, 02.11.2026). Which legs or directions (buy / sell) raise the floor and catch hangs more often than others, so that
leaving that direction out would have been better and its money could go to the other pairs. Measured earlier and NOT repeated here:
T-274.2 (side-off on our tape, 11 legs of the card pool), T-508.2 / T-524.5 (floor-side removal by calendar year on 7 history pairs).
New here: the SEVEN LIVE legs, all three eras side by side, hangs by side, the PORTFOLIO with the removed side's capital handed to the
other legs, and the TRANSFER of every removal between eras in both directions.

WHAT IT READS. The three era views every pair comparison reads (scripts/t625_tail_ruin.load_eras logic over
scripts/t508_floor_levers._era_views): 'ours' = the T215 robo champion CONTROL card (2022-06..2026-07), 'early' = 2010-05-20..2014-12-01,
'mid' = 2015-01-20..2022-05-01 (logs/t485_hist). A single-side leg is t508_floor_levers._leg(doc, keep=(side,)): the other side's
floating, margin and cycles removed. That is the side-off ESTIMATE, measured EXACT against real arms on three USDJPY windows (the two
sides of the engine do not interact, scripts/t508_weight_probe.py docstring). Money is the project's own: liquidation income minus the
floating carried in at the window start, piggy floor (t508 measure / _row_of).

WHY NO WEIGHT SEARCH. Yearly income / floor is invariant to scaling every leg by one factor, so "the removed side's capital goes to the
other legs pro rata" IS the comparison of the portfolio ratio with and without the side. Uneven redistribution would be a weight search,
which the ranking rule forbids without a pre-check; it is not done.

    python -X utf8 scripts/t629_side_burden.py --report --write docs/reports/T629_side_burden.txt
    python -X utf8 scripts/t629_side_burden.py --mini            # the judged mini-run: 2 legs, all eras, no portfolio of 7
    python -X utf8 scripts/t629_side_burden.py --self-test

table:ok - the tables here are curve ESTIMATES, not farm arm cards, so scripts/verdict_table.py (which reads card metrics) cannot render
them; every row prints the decomposition (income delta, floor delta) and the trades, which is what the helper enforces.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
SIDES = ("long", "short")
NAME = {"long": "buy", "short": "sell"}
TIE = 0.02                 # a ratio within 2 percent of the base ratio is a tie (the t508 band)
MATERIAL = 0.10            # a leg effect of 0.10 yearly income/floor or more is large (leg_or_law threshold)
YEAR = 365.25 * 86400
HANG_DAYS = 365


def _ep(s) -> int:
    if isinstance(s, (int, float)):
        return int(s)
    s = str(s)[:19]
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())


def _day(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d")


# ----------------------------------------------------------------------------- legs
def window_leg(doc: dict, keep=SIDES) -> dict:
    """The leg of the era view with only the `keep` sides, cut to the view window, with the floating carried in at the start (fl0)."""
    import t508_floor_levers as F
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    full = F._leg(doc, keep=tuple(keep))
    before = [h for h in full["hours"] if h[0] < a]
    leg = F._cut(full, a, b)
    leg["fl0"] = before[-1][1] if before else 0.0
    leg["carried"] = bool(before) and abs(leg["fl0"]) > 1e-9
    return leg


def row(leg: dict, years: float) -> dict:
    import t508_floor_levers as F
    return F._row_of(leg, years)


def joint(legs: list) -> dict:
    import t508_floor_levers as F
    return F._joint_leg(legs)


def hangs(doc: dict, side: str, a: int, b: int, days: int = HANG_DAYS) -> dict:
    """Baskets of the side that OPENED inside [a, b) and lived `days` or more: closed inside by lifetime, still open at b by age at b.
    Also the deepest such basket (most negative profit, or for an open one its last known profit) with its open date."""
    want = 1 if side == "long" else -1
    n_closed = n_open = 0
    worst = None
    for c in doc.get("cycles_raw") or []:
        if c.get("direction") != want or not c.get("open_time"):
            continue
        o = _ep(c["open_time"])
        if not (a <= o < b):
            continue
        ce = _ep(c["close_time"]) if c.get("close_time") else None
        if c.get("closed") and ce is not None and ce < b:
            if ce - o >= days * 86400:
                n_closed += 1
                if worst is None or float(c.get("profit") or 0.0) < worst[0]:
                    worst = (float(c.get("profit") or 0.0), o, int(c.get("levels") or 0), "closed")
        else:
            if b - o >= days * 86400:
                n_open += 1
                p = float(c.get("profit") or 0.0)
                if worst is None or p < worst[0]:
                    worst = (p, o, int(c.get("levels") or 0), "open at the window end")
    return {"closed": n_closed, "open": n_open, "total": n_closed + n_open, "worst": worst}


def floor_side(base_leg: dict, side_legs: dict) -> str:
    """The side whose floating is lower at the leg's worst combined hour (the side that carries the leg's floor)."""
    if not base_leg["hours"]:
        return "-"
    w = min(base_leg["hours"], key=lambda h: h[1])[0]
    val = {}
    for s, lg in side_legs.items():
        at = [h[1] for h in lg["hours"] if h[0] <= w]
        val[s] = at[-1] if at else 0.0
    return min(val, key=lambda s: val[s])


def worst_share(joint_leg: dict, parts: dict) -> tuple:
    """(epoch of the joint worst hour, {part: its floating at that hour}) - who digs the portfolio's deepest hole."""
    if not joint_leg["hours"]:
        return None, {}
    w = min(joint_leg["hours"], key=lambda h: h[1])[0]
    out = {}
    for k, lg in parts.items():
        at = [h[1] for h in lg["hours"] if h[0] <= w]
        out[k] = at[-1] if at else 0.0
    return w, out


def verdict(base: float | None, arm: float | None, tie: float = TIE) -> str:
    if base is None or arm is None:
        return "n/a"
    band = tie * abs(base) if base else tie
    if arm > base + band:
        return "won"
    if arm < base - band:
        return "lost"
    return "tie"


def transfer(effects: dict, base: dict) -> list:
    """effects[era][key] = arm ratio, base[era] = base ratio. For every ordered pair of eras (X, Y): the removals that WON on X, and how
    many of them won on Y too. Returns [(X, Y, n_won_on_X, n_also_won_on_Y, keys)]."""
    out = []
    for X in ERAS:
        for Y in ERAS:
            if X == Y or X not in effects or Y not in effects:
                continue
            won_x = [k for k, v in effects[X].items() if verdict(base[X], v) == "won"]
            both = [k for k in won_x if k in effects[Y] and verdict(base[Y], effects[Y][k]) == "won"]
            out.append((X, Y, len(won_x), len(both), both))
    return out


# ----------------------------------------------------------------------------- loading
def load(symbols=LIVE, log=print) -> dict:
    """{sym: {era: doc}} on the common windows (t625 rule: an era without a document is absent, never fabricated)."""
    import t508_floor_levers as F
    out = {}
    for sym in symbols:
        try:
            out[sym] = F._era_views(F.era_docs(sym, with_cards=True))
        except F.NoCommonRun as exc:
            log("[t629] %s: %s" % (sym, exc))
            out[sym] = {}
        log("[t629] %s: eras %s" % (sym, ",".join(sorted(out[sym]))))
    return out


# ----------------------------------------------------------------------------- the study
def study(views: dict, portfolio: bool = True, log=print) -> dict:
    import leg_or_law as LL
    R = {"legs": {}, "port": {}, "judge": {}, "transfer": [], "rule": []}
    leg_cache = {}
    for sym, eras in views.items():
        for era, doc in eras.items():
            a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
            years = (b - a) / YEAR
            base = window_leg(doc)
            sl = {s: window_leg(doc, (s,)) for s in SIDES}
            leg_cache[(sym, era)] = (base, sl, years)
            rb = row(base, years)
            rs = {s: row(sl[s], years) for s in SIDES}
            # side OFF = the other side alone
            off = {s: rs["short" if s == "long" else "long"] for s in SIDES}
            R["legs"][(sym, era)] = {
                "window": doc["window"], "years": years, "base": rb, "side": rs, "off": off,
                "floor_side": floor_side(base, sl), "hangs": {s: hangs(doc, s, a, b) for s in SIDES},
                "verdict_off": {s: verdict(rb["yearly"], off[s]["yearly"]) for s in SIDES}}
            log("[t629] %s %s: base %.3f buy-off %s sell-off %s" % (
                sym, era, rb["yearly"] or 0.0, R["legs"][(sym, era)]["verdict_off"]["long"], R["legs"][(sym, era)]["verdict_off"]["short"]))
    for era in ERAS:
        for s in SIDES:
            eff = {}
            for sym in views:
                L = R["legs"].get((sym, era))
                if L and L["base"]["yearly"] is not None and L["off"][s]["yearly"] is not None:
                    eff[sym] = L["off"][s]["yearly"] - L["base"]["yearly"]
            if eff:
                R["judge"][(era, s)] = LL.judge(eff, material=MATERIAL, name="%s off, %s" % (NAME[s], era))
    if not portfolio:
        return R
    effects, base_ratio = {}, {}
    for era in ERAS:
        syms = [sym for sym in views if (sym, era) in leg_cache]
        if len(syms) < 2:
            continue
        years = max(leg_cache[(sym, era)][2] for sym in syms)
        legs = {sym: leg_cache[(sym, era)][0] for sym in syms}
        jb = joint(list(legs.values()))
        rb = row(jb, years)
        parts = {(sym, s): leg_cache[(sym, era)][1][s] for sym in syms for s in SIDES}
        w, share = worst_share(jb, parts)
        arms = {}
        for sym in syms:
            for s in SIDES:
                keep_other = leg_cache[(sym, era)][1]["short" if s == "long" else "long"]
                jl = joint([keep_other if k == sym else lg for k, lg in legs.items()])
                arms[(sym, s)] = row(jl, years)
                log("[t629] portfolio %s without %s %s: %.3f (base %.3f)" % (era, sym, NAME[s], arms[(sym, s)]["yearly"] or 0.0, rb["yearly"] or 0.0))
        R["port"][era] = {"legs": syms, "years": years, "base": rb, "arms": arms, "worst_at": w, "worst_share": share}
        effects[era] = {k: v["yearly"] for k, v in arms.items()}
        base_ratio[era] = rb["yearly"]
    R["transfer"] = transfer(effects, base_ratio)
    # the rule: remove, on era Y, the side that carried the leg floor on era X (each leg alone in the portfolio of Y)
    for X in ERAS:
        for Y in ERAS:
            if X == Y or Y not in effects:
                continue
            res = []
            for sym in views:
                LX = R["legs"].get((sym, X))
                if not LX or LX["floor_side"] not in SIDES or (sym, LX["floor_side"]) not in effects[Y]:
                    continue
                res.append((sym, LX["floor_side"], verdict(base_ratio[Y], effects[Y][(sym, LX["floor_side"])])))
            R["rule"].append((X, Y, res))
    return R


# ----------------------------------------------------------------------------- report
def _f(x, nd=0):
    return "-" if x is None else ("%.*f" % (nd, x))


def render(R: dict, views: dict) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)
    p("T-629 SIDE BURDEN OF THE LIVE LEGS ON THREE ERAS (zero engine, side-off = the other side's curves alone, an estimate measured exact)")
    p("ПРОИСХОЖДЕНИЕ: scripts/t629_side_burden.py --report; views = t508_floor_levers._era_views (ours: T215 robo control cards 2022-06..2026-07;")
    p("  early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01: logs/t485_hist); money = liquidation income minus carried-in floating, piggy floor;")
    p("  yearly = income per year / floor; tie band %.0f percent of the base ratio; hang = basket of %d days or more (closed inside by lifetime, open at the end by age)." % (TIE * 100, HANG_DAYS))
    for sym, eras in views.items():
        for era in ERAS:
            L = R["legs"].get((sym, era))
            if L:
                p("  source %s %s: window %s..%s%s" % (sym, era, L["window"][0][:10], L["window"][1][:10], ", floating carried in" if L["base"]["carried"] else ""))
    p("")
    p("1. PER LEG AND ERA: each side alone, the floor side, hangs by side")
    p("%-7s %-5s | %9s %8s %6s %6s | %9s %8s %6s %5s | %9s %8s %6s %5s | %-5s" % (
        "leg", "era", "base inc", "floor", "yearly", "trades", "buy inc", "floor", "hangs", "", "sell inc", "floor", "hangs", "", "floor"))
    for sym in views:
        for era in ERAS:
            L = R["legs"].get((sym, era))
            if not L:
                continue
            b, sb, ss = L["base"], L["side"]["long"], L["side"]["short"]
            hb, hs = L["hangs"]["long"], L["hangs"]["short"]
            p("%-7s %-5s | %9s %8s %6s %6d | %9s %8s %6s %5s | %9s %8s %6s %5s | %-5s" % (
                sym, era, _f(b["income"]), _f(b["floor"]), _f(b["yearly"], 3), b["trades"],
                _f(sb["income"]), _f(sb["floor"]), "%d+%d" % (hb["closed"], hb["open"]), "",
                _f(ss["income"]), _f(ss["floor"]), "%d+%d" % (hs["closed"], hs["open"]), "", NAME.get(L["floor_side"], "-")))
    p("  hangs = closed + open at the window end")
    p("")
    p("   the deepest long basket by side (profit at close or at the window end, open date, knees)")
    for sym in views:
        for era in ERAS:
            L = R["legs"].get((sym, era))
            if not L:
                continue
            bits = []
            for s in SIDES:
                w = L["hangs"][s]["worst"]
                bits.append("%s: %s" % (NAME[s], "none" if w is None else "%.0f opened %s, %d knees, %s" % (w[0], _day(w[1]), w[2], w[3])))
            p("   %-7s %-5s %s" % (sym, era, " | ".join(bits)))
    p("")
    p("2. PER LEG AND ERA: the leg without one side against the leg with both (paired, decomposed, trades)")
    p("%-7s %-5s | %6s | %-8s %6s %9s %9s %6s | %-8s %6s %9s %9s %6s" % (
        "leg", "era", "base", "buy off", "yearly", "d income", "d floor", "trades", "sell off", "yearly", "d income", "d floor", "trades"))
    for sym in views:
        for era in ERAS:
            L = R["legs"].get((sym, era))
            if not L:
                continue
            b = L["base"]
            cells = []
            for s in SIDES:
                a = L["off"][s]
                cells.append("%-8s %6s %9s %9s %6d" % (L["verdict_off"][s], _f(a["yearly"], 3), _f(a["income"] - b["income"]),
                                                       _f(a["floor"] - b["floor"]), a["trades"]))
            p("%-7s %-5s | %6s | %s | %s" % (sym, era, _f(b["yearly"], 3), cells[0], cells[1]))
    for era in ERAS:
        cnt = {s: {"won": 0, "lost": 0, "tie": 0, "n/a": 0} for s in SIDES}
        for sym in views:
            L = R["legs"].get((sym, era))
            if L:
                for s in SIDES:
                    cnt[s][L["verdict_off"][s]] += 1
        p("  %-5s buy off won/lost/tied %d/%d/%d, sell off %d/%d/%d" % (era, cnt["long"]["won"], cnt["long"]["lost"], cnt["long"]["tie"],
                                                                     cnt["short"]["won"], cnt["short"]["lost"], cnt["short"]["tie"]))
    p("")
    p("   per-leg word (scripts/leg_or_law.judge, effect = yearly ratio without the side minus with it, material %.2f)" % MATERIAL)
    for (era, s), j in sorted(R["judge"].items()):
        ups = sum(1 for v in j["effects"].values() if v > 0)          # own count: sign_test returns pos 0 below 3 legs
        p("   %-5s %-4s off: %s; %d legs, %d up; strongest %s %+.3f; sign test p %s" % (
            era, NAME[s], j["verdict"], j["n_legs"], ups, j["top_leg"], j["top_effect"], _f(j["p_sign"], 3)))
    if not R["port"]:
        return o.getvalue()
    p("")
    p("3. PORTFOLIO OF THE LIVE LEGS ON ONE ACCOUNT: without one side of one leg (the freed capital goes to the others pro rata: the ratio is")
    p("   scale-invariant, so the ratio comparison IS the redistribution; no weight search)")
    for era in ERAS:
        P = R["port"].get(era)
        if not P:
            continue
        b = P["base"]
        p("  %s: %d legs, base income %s, joint floor %s, yearly %s, trades %d; deepest joint hour %s" % (
            era, len(P["legs"]), _f(b["income"]), _f(b["floor"]), _f(b["yearly"], 3), b["trades"], _day(P["worst_at"]) if P["worst_at"] else "-"))
        tot = sum(v for v in P["worst_share"].values() if v < 0)
        p("   who digs the deepest joint hour (floating of each leg-side at that hour; share of the negative total %.0f):" % tot)
        parts = sorted(P["worst_share"].items(), key=lambda kv: kv[1])          # rank:ok - display order of a decomposition, nothing is selected
        p("   " + ", ".join("%s %s %.0f" % (k[0], NAME[k[1]], v) for k, v in parts[:6]))
        p("   %-7s %-4s | %-6s %6s %9s %9s %6s" % ("leg", "off", "verdict", "yearly", "d income", "d floor", "trades"))
        for (sym, s), a in sorted(P["arms"].items()):
            p("   %-7s %-4s | %-6s %6s %9s %9s %6d" % (sym, NAME[s], verdict(b["yearly"], a["yearly"]), _f(a["yearly"], 3),
                                                     _f(a["income"] - b["income"]), _f(a["floor"] - b["floor"]), a["trades"]))
        c = {"won": 0, "lost": 0, "tie": 0}
        for a in P["arms"].values():
            v = verdict(b["yearly"], a["yearly"])
            if v in c:
                c[v] += 1
        both_down = sum(1 for a in P["arms"].values() if b["income"] > 0 and b["floor"] > 0 and
                        (b["income"] - a["income"]) / b["income"] > (b["floor"] - a["floor"]) / b["floor"])
        p("   %s: removals won/lost/tied %d/%d/%d of %d; income falls by a larger share than the floor in %d of %d" % (
            era, c["won"], c["lost"], c["tie"], len(P["arms"]), both_down, len(P["arms"])))
    p("")
    p("4. TRANSFER: a removal that won on era X, judged on era Y (both directions)")
    for X, Y, nx, nb, keys in R["transfer"]:
        p("   %-5s -> %-5s: won on %s %d, also won on %s %d%s" % (X, Y, X, nx, Y, nb, (" (" + ", ".join("%s %s" % (k[0], NAME[k[1]]) for k in keys) + ")") if keys else ""))
    tx = sum(t[2] for t in R["transfer"])
    tb = sum(t[3] for t in R["transfer"])
    p("   pooled over the ordered pairs: %d of %d (reference only)" % (tb, tx))
    p("")
    p("5. THE RULE 'remove the side that carried the leg floor on era X', judged on the portfolio of era Y, one leg at a time")
    for X, Y, res in R["rule"]:
        c = {"won": 0, "lost": 0, "tie": 0, "n/a": 0}
        for _s, _side, v in res:
            c[v] += 1
        p("   %-5s -> %-5s: won/lost/tied %d/%d/%d  (%s)" % (X, Y, c["won"], c["lost"], c["tie"],
                                                       ", ".join("%s %s %s" % (sym, NAME[sd], v) for sym, sd, v in res)))
    p("")
    p("LIMITS. ГРАНИЦА КОРПУСА: three eras are three observations per leg, and the seven legs share currencies and dates (3.2 independent")
    p("blocks, T-583.1). The side-off figure is an estimate from the curves, measured exact on USDJPY (t508_weight_probe); the cost book of")
    p("each era is the one its documents were run with (ours: robo control cards; history: Dukascopy runs).")
    return o.getvalue()


def to_json(R: dict) -> dict:
    return {"legs": {"%s|%s" % k: {kk: vv for kk, vv in v.items()} for k, v in R["legs"].items()},
            "port": {e: {"base": P["base"], "arms": {"%s|%s" % k: a for k, a in P["arms"].items()}, "worst_at": P["worst_at"],
                         "worst_share": {"%s|%s" % k: a for k, a in P["worst_share"].items()}} for e, P in R["port"].items()},
            "transfer": [[x, y, n, m, ["%s|%s" % k for k in ks]] for x, y, n, m, ks in R["transfer"]],
            "rule": [[x, y, [list(r) for r in res]] for x, y, res in R["rule"]],
            "judge": {"%s|%s" % k: {kk: vv for kk, vv in j.items() if kk != "effects"} for k, j in R["judge"].items()}}


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    bad, seen = [], []

    def ok(c, m):
        seen.append(m)
        if not c:
            bad.append(m)

    d0 = _ep("2020-01-01T00:00:00")
    doc = {"cycles_raw": [
        {"direction": 1, "open_time": "2020-01-02T00:00:00", "close_time": "2020-01-03T00:00:00", "profit": 5.0, "closed": True, "levels": 1},
        {"direction": 1, "open_time": "2020-01-05T00:00:00", "close_time": "2021-02-01T00:00:00", "profit": -50.0, "closed": True, "levels": 9},
        {"direction": -1, "open_time": "2020-02-01T00:00:00", "close_time": None, "profit": -300.0, "closed": False, "levels": 14},
        {"direction": -1, "open_time": "2021-06-01T00:00:00", "close_time": None, "profit": -1.0, "closed": False, "levels": 2},
        {"direction": -1, "open_time": "2019-01-01T00:00:00", "close_time": "2021-01-01T00:00:00", "profit": -9.0, "closed": True, "levels": 3},
    ]}
    b = _ep("2021-12-31T00:00:00")
    hb, hs = hangs(doc, "long", d0, b), hangs(doc, "short", d0, b)
    ok(hb["closed"] == 1 and hb["open"] == 0, "buy: one closed basket of 392 days counts, the 1-day one does not: %r" % hb)
    ok(hs["open"] == 1 and hs["closed"] == 0, "sell: open since 2020-02 counts, open since 2021-06 (213 days) does not, opened before the window does not: %r" % hs)
    ok(hs["worst"][0] == -300.0 and hs["worst"][2] == 14, "the deepest sell basket is the 14-knee open one: %r" % (hs["worst"],))
    hcut = hangs(doc, "long", d0, _ep("2020-06-01T00:00:00"))
    ok(hcut["total"] == 0, "a basket closed after the window end is open at the end, and 148 days old there - not a hang: %r" % hcut)

    ok(verdict(1.0, 1.03) == "won" and verdict(1.0, 0.97) == "lost" and verdict(1.0, 1.01) == "tie", "tie band 2 percent of the base")
    ok(verdict(-0.5, -0.4) == "won", "on a negative base a higher ratio still wins")
    ok(verdict(None, 1.0) == "n/a", "no base, no verdict")

    eff = {"early": {("A", "long"): 1.2, ("B", "short"): 0.5}, "mid": {("A", "long"): 1.3, ("B", "short"): 1.5}, "ours": {("A", "long"): 0.9, ("B", "short"): 1.0}}
    base = {"early": 1.0, "mid": 1.0, "ours": 1.0}
    T = {(x, y): (n, m) for x, y, n, m, _k in transfer(eff, base)}
    ok(T[("early", "mid")] == (1, 1), "early -> mid: A buy won on both: %r" % (T[("early", "mid")],))
    ok(T[("mid", "early")] == (2, 1), "mid -> early: two won on mid, one of them on early: %r" % (T[("mid", "early")],))
    ok(T[("early", "ours")] == (1, 0), "early -> ours: A buy lost on ours: %r" % (T[("early", "ours")],))
    ok(len(T) == 6, "six ordered pairs of eras")

    lg_a = {"hours": [(0, 0.0, 0.0), (10, -5.0, 1.0), (20, -1.0, 1.0)], "cycles": []}
    lg_b = {"hours": [(0, 0.0, 0.0), (10, -1.0, 1.0), (20, -9.0, 1.0)], "cycles": []}
    ok(floor_side({"hours": [(0, 0.0, 0), (10, -6.0, 0), (20, -10.0, 0)]}, {"long": lg_a, "short": lg_b}) == "short",
       "the floor side is the lower side at the combined worst hour (20), not at its own worst")
    w, sh = worst_share({"hours": [(0, 0.0, 0), (10, -6.0, 0), (20, -10.0, 0)]}, {"a": lg_a, "b": lg_b})
    ok(w == 20 and sh == {"a": -1.0, "b": -9.0}, "the shares are the parts' floating at the joint worst hour: %r %r" % (w, sh))

    # end to end through t508 on a synthetic two-sided document: buy-off = the sell side alone, and the sides add up to the base
    import t508_floor_levers as F
    n = 48
    ep = [d0 + 3600 * i for i in range(n)]
    fl_l = [0.0] * 10 + [-float(i) for i in range(1, 21)] + [0.0] * 18
    fl_s = [-0.5] * n
    sdoc = {"symbol": "TEST", "window": ["2020-01-01T00:00:00", "2020-01-03T00:00:00"],
            "sides": {"long": {"hour_epoch": ep, "floating_close": fl_l, "floating_min": fl_l, "margin_close": [1.0] * n},
                      "short": {"hour_epoch": ep, "floating_close": fl_s, "floating_min": fl_s, "margin_close": [1.0] * n}},
            "cycles_raw": [{"direction": 1, "open_time": "2020-01-01T09:00:00", "close_time": "2020-01-02T07:00:00", "profit": 30.0, "closed": True, "levels": 3},
                           {"direction": -1, "open_time": "2020-01-01T01:00:00", "close_time": "2020-01-02T10:00:00", "profit": 2.0, "closed": True, "levels": 1}]}
    base = window_leg(sdoc)
    only_l, only_s = window_leg(sdoc, ("long",)), window_leg(sdoc, ("short",))
    ok(all(abs(bh[1] - (lh[1] + sh_[1])) < 1e-9 for bh, lh, sh_ in zip(base["hours"], only_l["hours"], only_s["hours"])),
       "the base floating is the sum of the two single-side legs hour by hour")
    ok(sum(p for _t, p in only_l["cycles"]) == 30.0 and sum(p for _t, p in only_s["cycles"]) == 2.0, "cycles go to their own side")
    ok(floor_side(base, {"long": only_l, "short": only_s}) == "long", "the buy side digs the synthetic floor")
    years = (_ep(sdoc["window"][1]) - _ep(sdoc["window"][0])) / YEAR
    r_b, r_s = row(base, years), row(only_s, years)
    ok(r_b["floor"] > r_s["floor"] > 0, "the leg without the buy side needs a smaller floor: %r %r" % (r_b["floor"], r_s["floor"]))
    ok(abs(r_b["income"] - (30.0 + 2.0 + base["hours"][-1][1])) < 1e-6, "income = closed + terminal floating: %r" % r_b["income"])
    jl = joint([only_l, only_s])
    ok(all(abs(a[1] - b_[1]) < 1e-9 for a, b_ in zip(jl["hours"], base["hours"])), "two sides on one account = the base leg")
    R = study({"TEST": {"early": sdoc}}, portfolio=False, log=lambda *_a: None)
    L = R["legs"][("TEST", "early")]
    ok(L["off"]["long"]["floor"] == L["side"]["short"]["floor"], "buy off reads the sell side alone")
    ok(L["floor_side"] == "long", "the study names the floor side")

    for m in bad:
        print("FAIL:", m)
    print("[t629] self-test: %d checks, %d failed" % (len(seen), len(bad)))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: EURUSD and GBPCAD, all eras, portfolio of the two")
    ap.add_argument("--write", help="write the report here (and the numbers next to it as .json)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.report or a.mini):
        ap.print_help()
        return 2
    syms = ("EURUSD", "GBPCAD") if a.mini else LIVE
    views = load(syms)
    R = study(views, portfolio=True)
    txt = render(R, views)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"
        with io.open(js, "w", encoding="utf-8") as f:
            json.dump(to_json(R), f, ensure_ascii=False, indent=1, default=str)
        print("[t629] wrote %s and %s" % (a.write, os.path.relpath(js, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
