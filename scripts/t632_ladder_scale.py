# -*- coding: utf-8 -*-
"""T-632 D (the DEBT of the tail passport, 03.11.2026): the SCALE of the tail after a ladder breaks, per live leg and side, for the
champion's lot ladder and the two lot forms of T-623 (flat, dec8). ZERO engine, zero ticks (the daily mids of logs/t631 only).

WHY. The T-632 reader (docs/reports/T632_reader_recount.txt, section 3) showed that the excursion tail index of the live legs is the
fair walk's (about 1) and that the shape of a ladder cannot change the index - it changes the SCALE. After the last knee the position
is frozen; the basket exits when price comes back to its lot-weighted mean (plus the take). So the distance that matters is
    D = W(N) - o_bar(N)        (the last knee's offset minus the basket's lot-weighted mean offset, pips; the reader's 'reach - o_bar')
    E = D + take(N)            (the exact exit: the take in force with N orders is added to the break-even; it may be negative)
and for a driftless walk (index 1, gambler's ruin) started at the break:
    P(price runs another y beyond the break before it is back at the exit) = E / (E + y)       (the reader's D / (D + y) with take 0)
    a stop s beyond the break: P(stop) = E / (E + s); the loss when hit = (D + s) per unit total lot, the gain otherwise = take(N);
    the EXPECTED result is -D per unit total lot for EVERY s (optional stopping: the mark at the break is -D, a martingale keeps it);
    E[time to stop or exit] = E x s / sigma_day^2 days (Brownian exit time between two barriers).
At y = c x D the first line is 1 / (1 + c) for every shape - in its own units every ladder is the same; the shapes differ only
through D in pips, so the tables put D in pips, in daily volatilities, and the probabilities at a COMMON yardstick (the champion's D,
and 5 daily vols).

THE GEOMETRY (as the T-633 / T-634 toy builders): config = the T-629 control card run_catalog/T629_SIDEOFF_<LEG>/<leg>_control_pad0p30_*
.json (t632_tail_passport.champion_card); widths W(k) = scripts/t594_tiers.ladder_width_pips (sum of step_at_level(2..k), NOMINAL bases
at vol_ratio 1); takes = t594_tiers.take_at_count; lots = scripts/t599_pool_lot_shape: multipliers -> capped (max_lot_base is a
coefficient, knee 1 uncapped) -> rounded_first_lots (in first lots of the arm's own base). The arms are the patches of
scripts/t623_lotform.arm_patch over the same config: flat (factor 1.0, corrections 0, cap 1.0) and dec8 (factor 0.8, corrections 0,
base x20). Cross-checked on every leg, side and arm against scripts/t363_geometry.ladder (the engine formula port): lots and widths.
Daily volatility = the standard deviation of day-to-day changes of the daily mid of scripts/t631_samples cells (gaps over 4 days
dropped), per era (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15).

THE T-632 CONVENTION (reproduced in the mini-run): t632_tail_passport section 3 put knee k at sum step(1..k-1) (reach_requirement's
ladder_reach_pips counts from level 1, the engine from level 2), the break at reach = sum step(1..N) (one base step BEYOND the last knee)
and pure lot shapes from knee 1 (factor^k, flat, (1/factor)^k) with no tiers, cap or rounding.

    python -X utf8 scripts/t632_ladder_scale.py --self-test
    python -X utf8 scripts/t632_ladder_scale.py --mini                         # AUDCAD buy: reproduce 240 / 684 / 914 and decompose the difference
    python -X utf8 scripts/t632_ladder_scale.py --report [--write]             # docs/reports/T632_ladder_scale.txt + .json

table:ok - geometry and walk probabilities per leg and side, not a run-result table of a lever; the T-623 run numbers are QUOTED from
  logs/t623/score.json with their trades and decomposed (income and floor apart), no new verdict is formed.
rank:ok - nothing is selected or ranked; 'the smallest D of the three arms' only scores the registered prediction (D1).
leg:ok - every number is per leg and side; the only cross-leg numbers are the medians the prediction (D3) names.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
SIDES = ("buy", "sell")
ARMS = ("champion", "flat", "dec8")
ERAS = ("early", "mid", "ours")
YS = (1.0, 2.0, 5.0)                       # y in units of the champion's D
DV_Y = 5.0                                 # y and the stop in daily vols
REPORT = os.path.join(ROOT, "docs", "reports", "T632_ladder_scale.txt")
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T632_ladder_scale.json")
T623_SCORE = os.path.join(ROOT, "logs", "t623", "score.json")
READER = {"geometric": 240.0, "flat": 684.0, "decreasing": 914.0}     # docs/reports/T632_reader_recount.txt section 3, AUDCAD buy

PRED = [
    ("D1", 0.80, "the champion's D is the smallest of the three arms on at least 12 of 14 sides, yet its mark at the break per first "
                 "lot (D x total lot) is the largest of the three on at least 12 of 14 sides"),
    ("D2", 0.60, "the flat/champion D ratio lies in 1.5..4.0 on at least 10 of 14 sides and the dec8/flat ratio in 1.0..1.5 on 14 of 14"),
    ("D3", 0.55, "the champion's D in daily vols of era ours has a median over the 14 sides between 2 and 8, and the chance that price "
                 "runs another 5 daily vols beyond the break before it comes back to the champion's exit is below 0.5 on at least 10 "
                 "of 14 sides"),
    ("M1", 0.95, "mini: the t632 convention reproduces the reader's 240 / 684 / 914 (AUDCAD buy) to the pip"),
    ("M2", 0.60, "mini: the engine-geometry champion D of AUDCAD buy differs from 240 by more than 10 percent"),
]


# ============================================================================== pure arithmetic
def o_bar(W, w, k=None) -> float:
    """Lot-weighted mean offset (pips) of the first k knees."""
    k = len(W) if k is None else int(k)
    W = np.asarray(W[:k], dtype=float)
    w = np.asarray(w[:k], dtype=float)
    return float((W * w).sum() / w.sum())


def p_run(e: float, y: float) -> float:
    """Gambler's ruin on a driftless walk started at the break: P(another y adverse before back at the exit e pips away)."""
    if y <= 0:
        return 1.0
    if e <= 0:
        return 0.0
    return e / (e + y)


def stop_terms(d: float, take: float, s: float, sigma_day: float) -> dict:
    """A stop s pips beyond the break, per unit total lot: P(stop), loss when hit, gain otherwise, expectation (= -d), E[days]."""
    e = d + take
    ph = p_run(e, s)
    exp = -(d + s) * ph + take * (1.0 - ph)
    days = (e * s / sigma_day ** 2) if sigma_day and sigma_day > 0 else None
    return {"p_stop": ph, "loss_hit": d + s, "gain": take, "expected": exp, "days": days}


def retrace(W, w, takes, k) -> dict:
    """At depth k: the retrace from the deepest knee to the exit (pips) and the number of knee levels price passes on the way."""
    ob = o_bar(W, w, k)
    exit_off = ob - float(takes[k - 1])
    r = float(W[k - 1]) - exit_off
    knees = int(sum(1 for j in range(k - 1) if float(W[j]) > exit_off))
    return {"pips": r, "knees": knees}


def scale(geo: dict) -> dict:
    W, w, takes = geo["W"], geo["w"], geo["takes"]
    n = len(W)
    ob = o_bar(W, w)
    d = float(W[-1]) - ob
    t = float(takes[-1])
    L = float(sum(w))
    out = {"N": n, "W_N": float(W[-1]), "take_N": t, "L": L, "o_bar": ob, "D": d, "E": d + t, "mark": d * L,
           "R": {str(k): retrace(W, w, takes, k) for k in (5, 10, n) if k <= n}}
    return out


# ============================================================================== geometry
def card_cfg(leg: str) -> tuple:
    import t632_tail_passport as P
    path, card = P.champion_card(leg)
    cfg = dict(card["config"])
    cfg.pop("symbol", None)
    return os.path.relpath(path, ROOT).replace("\\", "/"), cfg


def arm_cfg(cfg: dict, arm: str) -> dict:
    if arm == "champion":
        return dict(cfg)
    import t623_lotform as A
    return dict(cfg, **A.arm_patch(cfg, arm))


def geometry(cfg: dict, side: str) -> dict:
    import t599_pool_lot_shape as LS
    import t594_tiers as TI
    lf = LS.lot_fields(cfg, side)
    n = int(lf["max_open_orders_base"])
    base = float(lf["lots_base"])
    M = LS.multipliers(lf, n)
    w = LS.rounded_first_lots(LS.capped(M, float(lf["max_lot_base"] or 0.0)), base)
    W = [float(TI.ladder_width_pips(cfg, side, k)) for k in range(1, n + 1)]
    takes = [float(TI.take_at_count(cfg, side, k)) for k in range(1, n + 1)]
    return {"W": W, "w": [float(x) for x in w], "takes": takes, "base": base}


def t363_mismatch(cfg: dict, side: str, geo: dict) -> int:
    """Knees where t599/t594 disagree with t363_geometry.ladder (the engine formula port) on the lot (in lots) or the width."""
    import t363_geometry as G
    lad = G.ladder(G.eng_of(cfg, side))
    bad = 0
    for k in range(len(geo["W"])):
        if abs(lad["lots"][k] - geo["w"][k] * geo["base"]) > 1e-9 or abs(lad["dist"][k] - geo["W"][k]) > 1e-9:
            bad += 1
    return bad + abs(len(lad["lots"]) - len(geo["W"]))


def t632_convention(leg: str, side: str) -> dict:
    """The reader's numbers: t632_tail_passport.ladder offsets and reach, pure shapes from knee 1."""
    import t632_tail_passport as P
    lad = P.ladder(leg)[side]
    out = {"reach": lad["reach"], "factor": lad["factor"], "last_knee": float(lad["offsets"][-1])}
    for shape in ("geometric", "flat", "decreasing"):
        l = P.shape_lots(len(lad["offsets"]), lad["factor"], shape)
        ob = float((l * np.asarray(lad["offsets"], dtype=float)).sum())
        out[shape] = {"o_bar": ob, "D": lad["reach"] - ob}
    return out


def pure_shape_on(W, factor: float, shape: str) -> float:
    """D at the last knee for a pure shape from knee 1 on the engine widths (the middle step of the decomposition)."""
    f = {"geometric": factor, "flat": 1.0, "decreasing": 1.0 / factor}[shape]
    w = f ** np.arange(len(W), dtype=float)
    return float(W[-1]) - o_bar(W, w)


# ============================================================================== daily volatility
def daily_vol(leg: str, era: str):
    import t631_samples as S
    p = S.cell_path(leg, era)
    if not os.path.exists(p):
        return None
    z = np.load(p)
    d_ep, d_mid = z["d_epoch"], z["d_mid"]
    pip = 0.01 if leg.endswith("JPY") else 0.0001
    gap = np.diff(d_ep) / 86400.0 if d_ep.max() > 1e6 else np.diff(d_ep)
    dm = np.diff(d_mid) / pip
    ok = (gap > 0) & (gap <= 4.0) & np.isfinite(dm)
    return float(np.std(dm[ok], ddof=1)) if ok.sum() > 20 else None


# ============================================================================== T-623 quoted
def t623_rows(path: str = T623_SCORE) -> dict:
    """{leg: {arm: {era: {income, c_income, floor, c_floor, trades, c_trades, n365, c_n365}}}} on the STATIC route (flat vs noop, dec8 vs
    ch20 - the arms' own controls in t623_lotform)."""
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as f:
        cells = json.load(f)["cells"]
    ctrl = {"flat": "noop", "dec8": "ch20"}
    out = {}
    for leg in LIVE:
        for arm, c in ctrl.items():
            for era in ("early", "mid"):
                a = cells.get("%s|%s|static|%s" % (leg, era, arm))
                b = cells.get("%s|%s|static|%s" % (leg, era, c))
                if not a or not b:
                    continue
                out.setdefault(leg, {}).setdefault(arm, {})[era] = {
                    "income": a["income"], "c_income": b["income"], "floor": a["floor"], "c_floor": b["floor"],
                    "trades": a["trades"], "c_trades": b["trades"], "n365": a["n365"], "c_n365": b["n365"]}
    return out


# ============================================================================== build
def build(legs=LIVE, log=print) -> dict:
    res = {"legs": {}, "dvol": {}, "t623": t623_rows()}
    for leg in legs:
        card, cfg = card_cfg(leg)
        res["dvol"][leg] = {e: daily_vol(leg, e) for e in ERAS}
        row = {"card": card, "cap": float(cfg.get("max_lot_base_buy") or 0.0), "cap_sell": float(cfg.get("max_lot_base_sell") or 0.0)}
        for side in SIDES:
            sd = {}
            for arm in ARMS:
                c = arm_cfg(cfg, arm)
                g = geometry(c, side)
                s = scale(g)
                s["w"] = g["w"]
                s["W"] = g["W"]
                s["t363_mismatch"] = t363_mismatch(c, side, g)
                sd[arm] = s
            g20 = geometry(arm_cfg(cfg, "ch20"), side)
            sd["ch20_D"] = scale(g20)["D"]                     # the champion at base x20: the control of dec8 in T-623 (rounding differs)
            sd["t632"] = t632_convention(leg, side)
            row[side] = sd
        res["legs"][leg] = row
        log("  %s done" % leg)
    return res


def derived(res: dict) -> dict:
    """Probabilities, stops and ratios per leg / side / arm."""
    out = {}
    for leg, row in res["legs"].items():
        dv = res["dvol"][leg].get("ours")
        for side in SIDES:
            dch = row[side]["champion"]["D"]
            for arm in ARMS:
                s = row[side][arm]
                x = {"p_y": [p_run(s["D"], c * dch) for c in YS],
                     "p_y_exit": [p_run(s["E"], c * dch) for c in YS],
                     "D_dv": {e: (s["D"] / v if v else None) for e, v in res["dvol"][leg].items()},
                     "p_5dv_exit": p_run(s["E"], DV_Y * dv) if dv else None,
                     "p_5dv": p_run(s["D"], DV_Y * dv) if dv else None,
                     "stop_5dv": stop_terms(s["D"], s["take_N"], DV_Y * dv, dv) if dv else None}
                out[(leg, side, arm)] = x
    return out


# ============================================================================== scoring
def score(res: dict, der: dict) -> list:
    rows = []
    sides = [(l, s) for l in res["legs"] for s in SIDES]
    n = len(sides)
    small = sum(1 for l, s in sides if res["legs"][l][s]["champion"]["D"] <= min(res["legs"][l][s][a]["D"] for a in ARMS) + 1e-9)
    big = sum(1 for l, s in sides if res["legs"][l][s]["champion"]["mark"] >= max(res["legs"][l][s][a]["mark"] for a in ARMS) - 1e-9)
    hit = small >= 12 and big >= 12
    rows.append(("D1", hit, "champion D smallest of 3 on %d of %d (needs 12); champion mark D x L largest of 3 on %d of %d (needs 12)" % (small, n, big, n)))
    r1 = [res["legs"][l][s]["flat"]["D"] / res["legs"][l][s]["champion"]["D"] for l, s in sides if res["legs"][l][s]["champion"]["D"] > 0]
    r2 = [res["legs"][l][s]["dec8"]["D"] / res["legs"][l][s]["flat"]["D"] for l, s in sides if res["legs"][l][s]["flat"]["D"] > 0]
    a = sum(1 for r in r1 if 1.5 <= r <= 4.0)
    b = sum(1 for r in r2 if 1.0 <= r <= 1.5)
    rows.append(("D2", a >= 10 and b == n, "flat/champion D in 1.5..4.0 on %d of %d (needs 10; range %.2f..%.2f); dec8/flat in 1.0..1.5 on %d of %d (needs %d; range %.2f..%.2f)"
                 % (a, len(r1), min(r1), max(r1), b, len(r2), n, min(r2), max(r2))))
    dvs = [der[(l, s, "champion")]["D_dv"]["ours"] for l, s in sides if der[(l, s, "champion")]["D_dv"]["ours"] is not None]
    med = float(np.median(dvs)) if dvs else float("nan")
    lo = sum(1 for l, s in sides if der[(l, s, "champion")]["p_5dv_exit"] is not None and der[(l, s, "champion")]["p_5dv_exit"] < 0.5)
    rows.append(("D3", 2.0 <= med <= 8.0 and lo >= 10, "median champion D over %d sides = %.2f daily vols of ours (needs 2..8); P(another 5 dvol before the exit) < 0.5 on %d of %d (needs 10)"
                 % (len(dvs), med, lo, n)))
    if "AUDCAD" in res["legs"]:
        t = res["legs"]["AUDCAD"]["buy"]["t632"]
        got = [round(t[k]["D"]) for k in ("geometric", "flat", "decreasing")]
        want = [READER[k] for k in ("geometric", "flat", "decreasing")]
        rows.append(("M1", got == want, "t632 convention AUDCAD buy D = %s, the reader's %s" % (" / ".join(str(int(x)) for x in got), " / ".join(str(int(x)) for x in want))))
        dch = res["legs"]["AUDCAD"]["buy"]["champion"]["D"]
        rows.append(("M2", abs(dch - 240.0) / 240.0 > 0.10, "engine-geometry champion D AUDCAD buy = %.1f pips, %+.1f percent from 240" % (dch, 100.0 * (dch - 240.0) / 240.0)))
    return rows


# ============================================================================== render
def _f(v, spec="%.0f", none="-"):
    if v is None:
        return none
    if isinstance(v, float) and math.isinf(v):
        return "inf"
    return spec % v


def mini_lines(res: dict) -> list:
    L = []
    row = res["legs"]["AUDCAD"]["buy"]
    t = row["t632"]
    ch = row["champion"]
    W = ch["W"]
    f = t["factor"]
    L.append("1. THE JUDGED MINI-RUN: AUDCAD buy, the reader's 240 / 684 / 914 and where the engine geometry differs")
    L.append("   step a, the T-632 convention (knee k at sum step(1..k-1), break at reach = sum step(1..N), pure shapes from knee 1, factor %.4f):" % f)
    L.append("      reach %.0f; o_bar geometric %.1f / flat %.1f / 1-over-factor %.1f; D = %.1f / %.1f / %.1f   (reader: 240 / 684 / 914)"
             % (t["reach"], t["geometric"]["o_bar"], t["flat"]["o_bar"], t["decreasing"]["o_bar"], t["geometric"]["D"], t["flat"]["D"], t["decreasing"]["D"]))
    L.append("   step b, the engine widths (t594: knee k at sum step(2..k), break AT the last knee W(N) = %.0f), the same pure shapes:" % W[-1])
    L.append("      D = %.1f / %.1f / %.1f   (the T-632 convention put every knee one level shallower - its last knee at %.0f, its break %.0f pips"
             % (pure_shape_on(W, f, "geometric"), pure_shape_on(W, f, "flat"), pure_shape_on(W, f, "decreasing"), t["last_knee"], t["reach"] - t["last_knee"]))
    L.append("      = one deep step beyond it; on the engine widths the last knee IS the break at %.0f, and a pure geometric ladder, whose weight sits on"
             % W[-1])
    L.append("      the deepest knee, has almost no distance left to its mean)")
    L.append("   step c, the engine lots (t599: knees 1..%d at 1 first lot until mult_start, the tiers, the coefficient cap, rounding at 0.01):"
             % (ch["N"]))
    L.append("      champion D = %.1f, flat arm %.1f, dec8 arm %.1f (dec8 = factor 0.8 at base x20, not 1/factor = %.3f)"
             % (ch["D"], row["flat"]["D"], row["dec8"]["D"], 1.0 / f))
    L.append("      champion lots in first lots: %s" % " ".join(("%.0f" % x if abs(x - round(x)) < 1e-9 else "%.1f" % x) for x in ch["w"]))
    L.append("      dec8 lots in its own first lots: %s" % " ".join("%.2f" % x for x in row["dec8"]["w"]))
    L.append("      the champion's lot cap max_lot_base %.2f x base freezes the lot from knee %d on: the deep ladder is FLAT at %.0f first lots"
             % (res["legs"]["AUDCAD"]["cap"], next((k + 1 for k in range(1, len(ch["w"])) if abs(ch["w"][k] - ch["w"][-1]) < 1e-9), 0), ch["w"][-1]))
    L.append("      widths W(k): %s" % " ".join("%.0f" % x for x in W))
    L.append("   JUDGED: the changed path fired - the champion's D of step c (%.0f) is a number no pure-shape quantity of steps a-b produces: the tier start"
             % ch["D"])
    L.append("   at knee 4 keeps knees 1-3 at one lot and the cap freezes the deep knees, so its o_bar sits far shallower than a pure geometric one;")
    L.append("   t363 engine-formula mismatches on this side: champion %d, flat %d, dec8 %d knees"
             % (ch["t363_mismatch"], row["flat"]["t363_mismatch"], row["dec8"]["t363_mismatch"]))
    return L


def cap_knee(w) -> int:
    """The first knee from which the lot stays at its last value (the cap or mult_stop froze it); N + 1 when it grows to the end."""
    k = len(w)
    while k > 1 and abs(w[k - 2] - w[-1]) < 1e-9:
        k -= 1
    return k if k < len(w) else len(w) + 1


def reading_lines(res: dict, der: dict) -> list:
    sides = [(l, s) for l in res["legs"] for s in SIDES]
    g = lambda l, s, a, k: res["legs"][l][s][a][k]
    rf = [g(l, s, "flat", "D") / g(l, s, "champion", "D") for l, s in sides]
    rd = [g(l, s, "dec8", "D") / g(l, s, "flat", "D") for l, s in sides]
    rm = [g(l, s, "champion", "mark") / g(l, s, "flat", "mark") for l, s in sides]
    lc = [g(l, s, "champion", "L") for l, s in sides]
    cks = [cap_knee(g(l, s, "champion", "w")) for l, s in sides]
    frozen = sum(1 for k in cks if k <= 15)
    pch = [der[(l, s, "champion")]["stop_5dv"]["p_stop"] for l, s in sides if der[(l, s, "champion")]["stop_5dv"]]
    dvo = [der[(l, s, "champion")]["D_dv"]["ours"] for l, s in sides]
    kn = {a: [g(l, s, a, "R")[str(g(l, s, a, "N"))]["knees"] for l, s in sides] for a in ARMS}
    L = ["6. READING (per side ranges over the 14 sides; every number per side is in sections 2-4)"]
    L.append("  * The champion's lot ladder is NOT geometric in the deep: its lot stops growing at knee %s (%d of 14 sides frozen before knee 15 by"
             % ("/".join(str(k) for k in sorted(set(cks))), frozen))
    L.append("    the coefficient cap or mult_stop), so its D is only %.2f..%.2f times SMALLER than the flat arm's (flat / champion), while it carries"
             % (min(rf), max(rf)))
    L.append("    %.0f..%.0f first lots against flat's 15: its floating at the break per first lot (mark = D x L) is %.1f..%.1f times the flat arm's."
             % (min(lc), max(lc), min(rm), max(rm)))
    L.append("  * dec8 sits %.2f..%.2f times further than flat. Every form needs a deeper retrace to its take at full depth: champion %d..%d knee levels,"
             % (min(rd), max(rd), min(kn["champion"]), max(kn["champion"])))
    L.append("    flat %d..%d, dec8 %d..%d (T-623.1's '7-10 knees instead of 5'); the T-623 runs paid that in income on every leg (section 4)."
             % (min(kn["flat"]), max(kn["flat"]), min(kn["dec8"]), max(kn["dec8"])))
    L.append("  * In daily vols of era ours the champion's D is %.1f..%.1f (median %.1f): a broken champion basket needs a retrace of that many daily"
             % (min(dvo), max(dvo), float(np.median(dvo))))
    L.append("    standard deviations; a stop 5 daily vols beyond the break is hit with chance %.2f..%.2f, and whatever the stop the expected result at the"
             % (min(pch), max(pch)))
    L.append("    break is the mark itself (-D x L): the stop decides how the loss is paid, the ladder's D x L decides how large it is.")
    return L


def render(res: dict, der: dict, now: str) -> str:
    L = []
    L.append("T-632 D: THE SCALE OF THE TAIL AFTER A LADDER BREAKS, per live leg and side, for the champion's lot ladder and the T-623 flat and dec8 forms (zero engine)")
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t632_ladder_scale.py --report --write, %s; configs = the T-629 control cards run_catalog/T629_SIDEOFF_<LEG>/<leg>_control_pad0p30_*.json "
             "(t632_tail_passport.champion_card); widths and takes = scripts/t594_tiers (nominal bases, vol_ratio 1); lots = scripts/t599_pool_lot_shape "
             "(multipliers, coefficient cap, rounding); arms = scripts/t623_lotform.arm_patch (flat, dec8); checked against scripts/t363_geometry.ladder; daily vol = "
             "day-to-day changes of the daily mid of the logs/t631 cells (scripts/t631_samples, no tick read); T-623 run numbers quoted from logs/t623/score.json "
             "(docs/reports/T623_lotform_score.txt, static route)." % now)
    L.append("")
    L.append("THE OBJECT. After the last knee N the position is frozen. D = W(N) - o_bar (pips from the break back to the basket's lot-weighted mean),")
    L.append("E = D + take(N) (the exit). On a driftless walk (the passport measured index 1 on every leg, docs/reports/T632_reader_recount.txt):")
    L.append("  P(another y beyond the break before the exit) = E / (E + y); with y = c x D that is 1/(1+c) for EVERY shape (c = 1, 2, 5 -> 0.50, 0.33, 0.17")
    L.append("  when the take is 0) - the shapes differ only in D in pips, so section 3 states P at a COMMON yardstick (the champion's D, and 5 daily vols).")
    L.append("  A stop s beyond the break: P(stop) = E/(E+s), loss when hit (D+s) x total lot, gain take(N) x total lot otherwise; the EXPECTED")
    L.append("  result is -D x total lot for every s (optional stopping) - a stop changes the shape of the loss, never its mean; mean wait E x s / sigma_day^2.")
    L.append("")
    L.extend(mini_lines(res))
    L.append("")
    tot = sum(res["legs"][l][s][a]["t363_mismatch"] for l in res["legs"] for s in SIDES for a in ARMS)
    L.append("2. D PER LEG, SIDE AND ARM (N knees; L = total lot in the arm's own first lots; W(N) last knee pips; o_bar; D; E = D + take(N);")
    L.append("   D in daily vols of early / mid / ours; mark = D x L = the floating at the break per first lot, pips x first lots)")
    L.append("   t363 engine-formula check over all 42 ladders: %d mismatching knees" % tot)
    hdr = "%-7s %-4s %-8s %3s %7s %6s %6s %6s %5s %6s | %5s %5s %5s | %8s" % ("leg", "side", "arm", "N", "L", "W(N)", "o_bar", "D", "take", "E", "dv_e", "dv_m", "dv_o", "mark")
    L.append(hdr)
    for leg, row in res["legs"].items():
        for side in SIDES:
            for arm in ARMS:
                s = row[side][arm]
                x = der[(leg, side, arm)]
                L.append("%-7s %-4s %-8s %3d %7.1f %6.0f %6.0f %6.0f %5.0f %6.0f | %5s %5s %5s | %8.0f" % (
                    leg, side, arm, s["N"], s["L"], s["W_N"], s["o_bar"], s["D"], s["take_N"], s["E"],
                    _f(x["D_dv"]["early"], "%.1f"), _f(x["D_dv"]["mid"], "%.1f"), _f(x["D_dv"]["ours"], "%.1f"), s["mark"]))
    L.append("   daily vol (pips, sd of day-to-day mid changes) early / mid / ours: " + "; ".join(
        "%s %s/%s/%s" % (l, _f(v["early"], "%.0f"), _f(v["mid"], "%.0f"), _f(v["ours"], "%.0f")) for l, v in res["dvol"].items()))
    L.append("")
    L.append("3. HOW FAR PRICE RUNS ON BEYOND THE BREAK (index 1, gambler's ruin from the break). P(y) = D/(D+y) at y = 1, 2, 5 x the CHAMPION's D")
    L.append("   of that side (the reader's formula, take 0). P5dv = E/(E+y) at y = 5 daily vols of ours with the exact exit E = the chance that a")
    L.append("   STOP 5 daily vols beyond the break is hit; loss = (D + 5 dvol) pips x total lot when it is; days = the mean wait to the stop or the")
    L.append("   exit, E x s / sigma_day^2 in trading days; the expectation is -D x total lot for that stop and for every other.")
    L.append("%-7s %-4s %-8s %6s | %5s %5s %5s | %5s %7s %6s" % ("leg", "side", "arm", "D", "P1D", "P2D", "P5D", "P5dv", "loss", "days"))
    for leg, row in res["legs"].items():
        for side in SIDES:
            for arm in ARMS:
                s = row[side][arm]
                x = der[(leg, side, arm)]
                st = x["stop_5dv"] or {}
                L.append("%-7s %-4s %-8s %6.0f | %5.2f %5.2f %5.2f | %5s %7s %6s" % (
                    leg, side, arm, s["D"], x["p_y"][0], x["p_y"][1], x["p_y"][2], _f(st.get("p_stop"), "%.2f"),
                    _f(st.get("loss_hit"), "%.0f"), _f(st.get("days"), "%.0f")))
    L.append("")
    L.append("4. WHAT THE SHAPE TRADES: the retrace from the deepest knee to the exit at depth 5 / 10 / N (pips, and knee levels passed on the way")
    L.append("   at N), against the T-623 static-route runs of the same leg (quoted, NOT re-run): income and floor of the arm against its own control")
    L.append("   (flat vs the champion, dec8 vs ch20 = the champion at the same x20 scale), early + mid summed; trades; baskets of a year (n365).")
    L.append("%-7s %-4s %-8s %5s %5s %5s %4s" % ("leg", "side", "arm", "R5", "R10", "RN", "kN"))
    for leg, row in res["legs"].items():
        for side in SIDES:
            for arm in ARMS:
                R = row[side][arm]["R"]
                n = str(row[side][arm]["N"])
                L.append("%-7s %-4s %-8s %5s %5s %5s %4s" % (leg, side, arm, _f(R.get("5", {}).get("pips")), _f(R.get("10", {}).get("pips")),
                                                             _f(R.get(n, {}).get("pips")), _f(R.get(n, {}).get("knees"), "%d")))
    L.append("   T-623 static route, early + mid (arm / control): income, floor, trades, n365; D of the arm over D of its control (flat / champion, dec8 / ch20)")
    L.append("%-7s %-5s %10s %10s %9s %9s %7s %7s %5s %5s | %9s %9s" % ("leg", "arm", "income", "c_income", "floor", "c_floor", "trades", "c_trad", "n365", "c365", "D/D buy", "D/D sell"))
    t6 = res.get("t623") or {}
    for leg in res["legs"]:
        for arm in ("flat", "dec8"):
            e = (t6.get(leg) or {}).get(arm) or {}
            if not e:
                continue
            sm = {k: sum(v[k] for v in e.values()) for k in ("income", "c_income", "trades", "c_trades", "n365", "c_n365")}
            fl = max(v["floor"] for v in e.values())
            cf = max(v["c_floor"] for v in e.values())
            def ctl_d(side):
                r = res["legs"][leg][side]
                return r["champion"]["D"] if arm == "flat" else r["ch20_D"]
            rb = res["legs"][leg]["buy"][arm]["D"] / ctl_d("buy")
            rs = res["legs"][leg]["sell"][arm]["D"] / ctl_d("sell")
            L.append("%-7s %-5s %10.0f %10.0f %9.0f %9.0f %7d %7d %5d %5d | %9.2f %9.2f" % (
                leg, arm, sm["income"], sm["c_income"], fl, cf, sm["trades"], sm["c_trades"], sm["n365"], sm["c_n365"], rb, rs))
    L.append("   (floor = the larger of the two eras' floors; dec8 and its control ch20 are in x20 money, flat and its control in x1 money)")
    L.append("")
    L.append("5. PREDICTIONS (docs/tasks.yaml T-632 predict_d_1103, written 03.11.2026 00:30 by date before any number)")
    for (pid, p, text), (sid, hit, why) in zip(PRED, score(res, der)):
        L.append("  (%s) p=%.2f %s" % (pid, p, text))
        L.append("       -> %s: %s" % ("HIT" if hit else "MISS", why))
    L.append("")
    L.extend(reading_lines(res, der))
    L.append("")
    L.append("7. LIMITS")
    L.append("  DEBT T-594: the widths are NOMINAL (vol_ratio 1); the champions trade the adaptive route, which rescales the base step every hour, and")
    L.append("    the op_stop gap ladder re-spaces rungs - a real D is the nominal D times the vol_ratio of the basket's life, not this number.")
    L.append("  DEBT T-632: the walk is frictionless - no swap over the wait, no spread at the exit; the mean wait of section 3 is the number the swap")
    L.append("    cost must be multiplied by, and that product is not computed here.")
    L.append("  ГРАНИЦА КОРПУСА: index 1 is the passport's reading at the cut-offs the tape supports (7-19 episodes decide the deepest cut); the")
    L.append("    probabilities beyond the break assume it holds out to y; no run on these tapes can add the episodes that would test it there.")
    L.append("  ГРАНИЦА КОРПУСА: the T-623 run numbers are two history eras per leg; the D of this script is exact arithmetic of the config, the run")
    L.append("    numbers are one draw of history each.")
    return "\n".join(L) + "\n"


def to_json(res: dict, der: dict) -> dict:
    out = {"legs": res["legs"], "dvol": res["dvol"], "derived": {"%s|%s|%s" % k: v for k, v in der.items()},
           "score": [{"id": a, "hit": b, "why": c} for a, b, c in score(res, der)]}
    return out


# ============================================================================== self-test
def self_test() -> int:
    fails = []

    def check(ok, what):
        print("  %s %s" % ("ok  " if ok else "FAIL", what))
        if not ok:
            fails.append(what)

    # 1. o_bar and D on a hand ladder
    W = [0.0, 10.0, 20.0]
    w = [1.0, 2.0, 4.0]
    ob = o_bar(W, w)
    check(abs(ob - 100.0 / 7.0) < 1e-12, "o_bar of steps 10 with lots 1/2/4 = 100/7")
    g = scale({"W": W, "w": w, "takes": [5.0, 5.0, 3.0]})
    check(abs(g["D"] - (20.0 - 100.0 / 7.0)) < 1e-12 and abs(g["E"] - g["D"] - 3.0) < 1e-12 and abs(g["mark"] - g["D"] * 7.0) < 1e-12,
          "D = W(N) - o_bar, E = D + take(N), mark = D x total lot")
    gf = scale({"W": W, "w": [1.0, 1.0, 1.0], "takes": [5.0, 5.0, 3.0]})
    gd = scale({"W": W, "w": [1.0, 0.8, 0.64], "takes": [5.0, 5.0, 3.0]})
    check(g["D"] < gf["D"] < gd["D"] and abs(gf["D"] - 10.0) < 1e-12, "geometric D < flat D (= half the width) < decreasing D")
    r = retrace(W, w, [5.0, 5.0, 3.0], 3)
    rf = retrace(W, [1.0, 1.0, 1.0], [5.0, 5.0, 3.0], 3)
    check(abs(r["pips"] - (20.0 - (100.0 / 7.0 - 3.0))) < 1e-12 and r["knees"] == 0 and abs(rf["pips"] - 13.0) < 1e-12 and rf["knees"] == 1,
          "retrace to the exit at depth 3: geometric 8.71 pips passing no knee, flat 13 pips passing knee 2")
    # 2. gambler's ruin and optional stopping, analytic and on a +-1 walk
    check(abs(p_run(5.0, 5.0) - 0.5) < 1e-12 and abs(p_run(5.0, 10.0) - 1.0 / 3.0) < 1e-12 and p_run(5.0, 0.0) == 1.0, "P = E/(E+y): 1/2 at y = E, 1/3 at 2E")
    for d, t, s in ((10.0, 2.0, 5.0), (40.0, -3.0, 100.0), (7.0, 0.0, 1.0)):
        st = stop_terms(d, t, s, 1.0)
        check(abs(st["expected"] + d) < 1e-9, "optional stopping: the expectation with a stop at %g is -D = %g whatever the take %g" % (s, -d, t))
    rng = np.random.default_rng(632)
    a_, b_ = 3, 5
    hits, steps, reps = 0, 0, 20000
    pos = np.zeros(reps, dtype=np.int64)
    alive = np.ones(reps, dtype=bool)
    tcount = np.zeros(reps, dtype=np.int64)
    while alive.any():
        pos[alive] += rng.choice((-1, 1), size=int(alive.sum()))
        tcount[alive] += 1
        alive &= (pos > -a_) & (pos < b_)
    p_far = float((pos >= b_).mean())
    check(abs(p_far - a_ / (a_ + b_)) < 0.015, "a +-1 walk from the break: P(5 further before 3 back) = %.4f vs 3/8" % p_far)
    check(abs(tcount.mean() - a_ * b_) < 0.5, "mean exit time between the barriers %.2f vs a x b = 15 (E x s / sigma^2)" % tcount.mean())
    pnl = np.where(pos >= b_, -float(a_ + b_), 0.0)
    # the mark at the break is -D with D = a_ (take 0): exit pays 0 relative to break-even, stop pays -(D + s)
    check(abs(float(pnl.mean()) + a_) < 0.15, "simulated expectation with a stop %.3f vs -D = -3" % float(pnl.mean()))
    # 3. the geometry on a champion-shaped config (AUDCAD buy fields of the T-629 card, built in) against t363_geometry
    base = {"grid_add_pips_base": 13, "grid_level2_add_pips_base": 6, "grid_level2_start_base": 0, "grid_level3_add_pips_base": 0,
            "grid_level3_base": 0, "grid_level_base": 6, "grid_step_base_pips": 14, "grid_stop_base": 0, "lots_base": 0.01,
            "max_lot_base": 8.72, "max_open_orders_base": 15, "mult4_add_base": 0.0, "mult4_base": 0, "mult_start_base": 4,
            "mult_stop_base": 0, "multi_lots_factor_base": 2.262422385854262, "multi_lots_level2_corr_base": 0.017095947308254828,
            "multi_lots_level2_start_base": 9, "multi_lots_level3_base": 0, "multi_lots_level3_corr_base": 0.0,
            "take_proffit_base_pips": 13, "take_proffit_level1_base": 0, "take_proffit_level1_corr_base": 2, "take_proffit_level2_base": 0,
            "take_proffit_level2_corr_base": 0, "take_proffit_level3_base": 0, "take_proffit_level3_fix_pips_base": 0,
            "tp_type_base": "tp_level_without_loss"}                          # the AUDCAD buy fields of the T-629 control card, side suffix added below
    cfg = {"%s_%s" % (k, sd): v for k, v in base.items() for sd in SIDES}
    arms = {a: arm_cfg(cfg, a) for a in ARMS}
    geos = {a: geometry(c, "buy") for a, c in arms.items()}
    for a in ARMS:
        check(t363_mismatch(arms[a], "buy", geos[a]) == 0, "%s ladder: t599 lots and t594 widths = t363_geometry.ladder on all 15 knees" % a)
    gw = geos["champion"]
    check(gw["w"][:3] == [1.0, 1.0, 1.0] and gw["w"][3] >= 2.0 and gw["w"][4] > gw["w"][3], "champion lots flat until mult_start 4, then compounding (%s)" % gw["w"][:5])
    check(all(abs(x - 1.0) < 1e-12 for x in geos["flat"]["w"]), "flat arm: every knee = knee 1")
    check(abs(geos["dec8"]["base"] - 0.2) < 1e-12 and all(geos["dec8"]["w"][i + 1] <= geos["dec8"]["w"][i] + 1e-12 for i in range(14)), "dec8 arm: base x20, non-increasing")
    check(gw["W"][1] == 14.0 and gw["W"][0] == 0.0, "width to knee 2 = step_at_level(2) = the base step 14 (engine convention, not level 1)")
    sc = {a: scale(geos[a]) for a in ARMS}
    check(sc["champion"]["D"] < sc["flat"]["D"] < sc["dec8"]["D"], "built-in AUDCAD buy: champion D < flat D < dec8 D")
    check(abs(pure_shape_on([0.0, 10.0, 20.0], 2.0, "flat") - 10.0) < 1e-12 and pure_shape_on([0.0, 10.0, 20.0], 2.0, "geometric") < 10.0,
          "pure shapes on given widths: flat = half the width, geometric shallower")
    # 4. the scorer on a stub world
    stub = {"legs": {}, "dvol": {}}
    for i, leg in enumerate(LIVE):
        stub["dvol"][leg] = {"early": 50.0, "mid": 50.0, "ours": 50.0}
        stub["legs"][leg] = {}
        for side in SIDES:
            stub["legs"][leg][side] = {"champion": {"D": 200.0, "E": 210.0, "take_N": 10.0, "mark": 200.0 * 50},
                                       "flat": {"D": 500.0, "E": 510.0, "take_N": 10.0, "mark": 500.0 * 15},
                                       "dec8": {"D": 600.0, "E": 610.0, "take_N": 10.0, "mark": 600.0 * 4}}
            if leg == "AUDCAD" and side == "buy":
                stub["legs"][leg][side]["t632"] = {k: {"D": v} for k, v in READER.items()}
    der = derived(stub)
    sc = dict((a, (b, c)) for a, b, c in score(stub, der))
    check(sc["D1"][0] and sc["D2"][0], "stub: D1 and D2 HIT (ratio 2.5 and 1.2 everywhere)")
    check(sc["D3"][0] and "4.00" in sc["D3"][1], "stub: D3 HIT at median 4 daily vols, P(5 dvol) = 210/460 < 0.5")
    check(sc["M1"][0] and sc["M2"][0], "stub: M1 HIT on the reader's numbers, M2 HIT at D = 200 (-16.7 percent from 240)")
    print("SELF-TEST %s: %d failure(s)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--stamp", default=None, help="the time line for the origin (the output of `date`)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        res = build(legs=("AUDCAD",))
        print("\n".join(mini_lines(res)))
        for sid, hit, why in score(res, derived(res)):
            if sid.startswith("M"):
                print("  %s %s: %s" % (sid, "HIT" if hit else "MISS", why))
        return 0
    if a.report:
        res = build()
        der = derived(res)
        text = render(res, der, a.stamp or "stamp not given")
        if a.write:
            with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            with io.open(REPORT_JSON, "w", encoding="utf-8", newline="\n") as f:
                json.dump(to_json(res, der), f, indent=1, default=lambda o: None)
            print("written %s and %s" % (os.path.relpath(REPORT, ROOT), os.path.relpath(REPORT_JSON, ROOT)))
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
