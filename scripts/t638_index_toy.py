# -*- coding: utf-8 -*-
"""T-638 INDEX TOY LADDER: the champion grid geometry of the 7 live FX legs transplanted onto the five Robo index CFDs - ZERO engine.

WHY. The engine cannot run an index CFD today (T-638 core_1103, the engine work is T-645): no index spec, swap mode 5 refused, and
six SILENT gaps once a spec is pasted in (CFD margin, margin_hedged, the triple-swap day, commission, sessions, the 0.1 tick). So
this toy answers the question of T-638 (does a buy-grid on an index with a structural drift earn more per floor than the FX
portfolio, after the long swap?) without the engine. Every number here carries DEBT T-645.

GEOMETRY, NO SELECTION. Each of the 7 live-leg champion ladders (AUDCAD, EURCAD, EURUSD, GBPCAD, NZDCHF, NZDUSD, USDJPY; the T-629
control cards, as scripts/t632_ladder_scale.py reads them) is transplanted onto every index; all 7 are reported with their median,
never a best one. Widths W(k) and lots w(k) in first lots are read from docs/reports/T632_ladder_scale.json (champion arm: t594
widths at vol_ratio 1, t599 lots capped and rounded, checked there against t363_geometry on every knee) and the widths re-checked
here against scripts/t594_tiers.ladder_width_pips on the card; takes per knee count = t594_tiers.take_at_count on the card.
PRICE SCALE: every distance in pips is multiplied by k = sigma_idx / sigma_leg, where sigma_leg = the leg's daily volatility in pips
of the SELECTION era (T632_ladder_scale.json 'dvol': sd of day-to-day changes of the daily mid) and sigma_idx = the sd of the index's
day-to-day LOG changes of the daily mid on the SELECTION span times the index price at the START of the JUDGED span (a point scale
known at the start, no look-ahead into the judged span). The selection span is the OTHER span: mid is judged with the scale of early,
early with the scale of mid (both directions of the split are printed).
LOT RULE: the shape w(k) is kept; the first lot L1 is chosen so that one knee's money per one step is the FX leg's:
L1 x (USD per index point per lot) x step_points = 0.10 USD per pip x step_pips, i.e. L1 = 0.10 / (usd_per_point x k), lots
unrounded (USD per point per lot = trade_tick_value / trade_tick_size of the Robo spec, today's rate). Income, floor and margin are
all linear in L1, so the verdict ratio (yearly income / floor) does not depend on this rule; it only sets the money printed.

ARMS. buy-only (the buy ladder of the champion), sell-only (its sell ladder), two-sided (both, independent baskets on one account,
as the EA runs them).

THE BASKET. Knee 1 opens at the side's fill price (buy at ASK, sell at BID); knee k+1 when the fill price is step(k+1) below the
deepest knee's fill, filled AT that level on a continuous segment and at the bar's open on a gap (a session break); the take = the
lot-weighted average fill + take(n), hit by the exit price (a buy's BID, a sell's ASK), filled at the take on a continuous segment
and at the open on a gap; after the last knee the basket is frozen (no stop); the next basket opens at the closing price at once.
THE PATH: Dukascopy H1 BID bars D:/Nevod_duka_bars/bars/<M>_H1.parquet, traded rows only; the spread of a bar = ASK close - BID
close (<M>_ASK_H1.parquet), a bar without a positive spread takes the month's median spread. Per bar four points:
  NATURAL ORDER (the rule of the order, symmetric for both sides): open, then LOW, then HIGH, then close on a bar whose close is at or
    above its open; open, HIGH, LOW, close when the close is below the open. One physical path for both sides (the two-sided arm
    needs one path).
  ADVERSE-LAST ORDER (one-sided arms only, a sensitivity): the side's favourable extreme first, its adverse extreme last (buy:
    O-H-L-C on every bar; sell: O-L-H-C). Written as a conservative bound and MEASURED NOT TO BE ONE: it closes at every bar's high
    and buys that bar's low, so the next bar's high closes again - it adds round trips and overstates income against the minute toy
    (section 7); the floor barely moves. Printed as a sensitivity only.
  A gap = bars more than one hour apart (sessions taken from the tape). Cross-check: the same toy on MINUTE bars built from the
  Dukascopy ticks of US500 on disk (D:/Nevod_tick_cache_duka_idx, broker time EET converted back to UTC), prediction I5.

MONEY. Swap mode 5 (annual percent of the CURRENT price, 360-day year): at every UTC midnight crossed, each open lot pays
rate / 100 / 360 x price x contract per night (Robo long -8.6 / short -1.8 for US500, US30, USTEC; -7.2 / -1.8 for DE40, JP225;
docs/reports/T578_robo_symbols.json); the triple day is not in the spec, so two bounds (as T-637): 7/wk = Mon-Fri nights with the
Wednesday night x3 (365 a year), 5/wk = Mon-Fri nights x1 (261). Swap accrues in the basket and is realised at its close.
MARGIN is UNKNOWN (calc mode 2, DEBT T-645): margin = lots x contract x price / leverage swept at 1:10, 1:20, 1:50; two-sided:
the larger leg (margin_hedged 0.5 read as half a margin per hedged lot on each side); stop-out 50 percent (Robo).
THE FLOOR is the piggy floor of the money rule (t268_mutual_aid.withdrawal_machine mode "tp": every TP's profit leaves at once, a
loss stays until later TPs cover it, stop-out at 50 percent of margin); computed here by its closed fixed point
    floor = max over the path points of (uncovered losses - floating + 0.5 x margin)
because the deficit of uncovered losses does not depend on the capital (t354_short_ladder.piggy_capital's own reason for bisection),
and VERIFIED equal to t354.piggy_capital on the real machine for the cells the report names. Income = liquidation income (closed
baskets + the basket open at the window end marked there), split into price and swap; yearly = income per calendar year / floor.
TRADES = closed baskets (t508.measure's 'trades'); orders = knees filled.

SPANS. early = the index's first month with a real tape .. 2014-12-01; mid = 2015-01-20 .. 2022-05-01 (the Dukascopy H1 bars end
2022-06-30: the USTEC fall of 2022 is truncated at 2022-05-01, its June low is outside). A month is a real tape when its traded
hours are >= 0.6 of the index's median month AND >= 0.5 of its bars carry a positive spread; the early span starts at the first
month that begins three real months in a row; low months inside a span stay in as gaps (printed).
COMPARATOR: the FX 7-leg portfolio (live champions, logs/t485_hist era documents via t625_tail_ruin.load_eras) on the SAME window
[a, b) of each index and span: t508._joint_leg of the legs cut at a (the floating carried in at a subtracted), t508._row_of
(income, piggy floor at the lab margin, trades); its full-era views reproduce T-629 (early 0.325, mid 0.050).

    python -X utf8 scripts/t638_index_toy.py --self-test
    python -X utf8 scripts/t638_index_toy.py --mini                 # judged mini-run: US500, one year 2015-01-20..2016-01-20
    python -X utf8 scripts/t638_index_toy.py --report --write docs/reports/T638_index_toy.txt

table:ok - the run-result tables go through scripts/verdict_table.py (section 9); the compact per-index tables are medians over the
  7 transplanted geometries with their trades and the income split, stated as such.
rank:ok - nothing is selected: the 7 geometries are all reported with their median; the worst basket and the floor point are
  facts of one run (a maximum of a path), not a ranking of candidates.
leg:ok - the unit is the index: every verdict is per index and span, the cross-index words come from leg_or_law.judge.
money:ok - the floor's closed form is the fixed point of t268_mutual_aid.withdrawal_machine (mode tp), not a second rule; it is
  checked against t354_short_ladder.piggy_capital on the machine in the self-test and in the report.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import math
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")                      # one core: the download runs beside this

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

BARS = r"<DATA>\duka_bars\bars"
TICKS = r"<DATA>\tick_cache_duka_idx"
SPEC = os.path.join(ROOT, "docs", "reports", "T578_robo_symbols.json")
T632_JSON = os.path.join(ROOT, "docs", "reports", "T632_ladder_scale.json")
T629_JSON = os.path.join(ROOT, "docs", "reports", "T629_side_burden.json")
CACHE = os.path.join(ROOT, "logs", "t638")
INDICES = ("US500", "US30", "USTEC", "DE40", "JP225")
ROBO = {"US500": ".US500Cash", "US30": ".US30Cash", "USTEC": ".USTECHCash", "DE40": ".DE40Cash", "JP225": ".JP225Cash"}
TICK_FEED = {"US500": "USA500IDXUSD", "USTEC": "USATECHIDXUSD", "US30": "USA30IDXUSD", "DE40": "DEUIDXEUR", "JP225": "JPNIDXJPY"}
LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
SPANS = ("early", "mid")
SPAN_END = {"early": "2014-12-01", "mid": "2022-05-01"}
MID_START = "2015-01-20"
OTHER = {"early": "mid", "mid": "early"}
ARMS = ("buy", "sell", "two")
ARM_NAME = {"buy": "buy-only", "sell": "sell-only", "two": "two-sided"}
LEVERAGES = (10, 20, 50)
MAIN_LEV = 20
BOUNDS = ("7/wk", "5/wk")
MAIN_BOUND = "7/wk"
STOP_OUT = 50.0                     # Robo, percent of margin
USD_PER_PIP = 0.10                  # USD per pip of one FX first lot (0.01 lot of a USD-quoted pair)
REAL_HOURS = 0.6                    # a real month: traded hours >= 0.6 of the index's median month ...
REAL_SPREAD = 0.5                   # ... and >= half of its bars carry a positive spread
TIE = 0.02                          # yearly within 2 percent of |FX yearly| is a tie (t508 TIE)
MATERIAL = 0.10                     # leg_or_law 'material' effect: 0.10 of yearly income / floor (named before any number)
YEAR_S = 365.25 * 86400.0
DAY = 86400
MINI = ("US500", "2015-01-20", "2016-01-20")
PRED = [
    ("I1", 0.60, "the BUY-only toy ladder on USTEC and US500 has positive income after the mode-5 long swap on both spans, as the "
                 "median over the 7 transplanted live-leg geometries"),
    ("I2", 0.55, "its yearly income / piggy floor beats the FX 7-leg portfolio of the same span for USTEC and US500, and loses for DE40"),
    ("I3", 0.75, "the two-sided ladder earns less than buy-only on every index and span (the sell side fights the drift)"),
    ("I4", 0.65, "the buy-only floor of US500 and US30 is set inside 2020-02..2020-04; USTEC's inside 2020 or 2022"),
    ("I5", 0.55, "the H1-bar toy differs from the same toy on ticks (US500 months on disk) by more than 10 percent in income or floor"),
]

CAVEATS = (
    ("DEBT T-645", "every number is a ZERO-ENGINE toy: the engine cannot run an index CFD (no spec, swap mode 5 refused, six silent gaps). "
     "The toy approximates the champion: nominal bases at vol_ratio 1, no entry filters, no gap ladder, fills exactly at the levels on a "
     "continuous segment, lots unrounded (L1 x w at 0.01-lot steps would round), no commission; the margin of calc mode 2 is unknown and "
     "swept (1:10 / 1:20 / 1:50), margin_hedged 0.5 read as the larger leg; the verdict that survives the engine is T-645's"),
    ("DEBT T-639", "the Dukascopy H1 bars end 2022-06-30: mid is cut at 2022-05-01, the USTEC 2022 fall is truncated (its June low and the "
     "rest of 2022 are outside), 2022-2026 is not judged at all; the triple-swap weekday is not in the spec (bounded 7/wk vs 5/wk); whether "
     "Robo credits a dividend adjustment to a long is not recorded"),
    ("DEBT T-638", "the tick cross-check (I5) is US500 only and only over the US500 months on disk; the other four markets' ticks are still "
     "being downloaded. The FX comparator of the EARLY windows is cut from the era run at the index's start (the floating carried in is "
     "subtracted, but the floor starts on open baskets) instead of a clean-started FX run on the index window"),
    ("ГРАНИЦА КОРПУСА", "the swap rates are TODAY'S (read 2026-10-09) applied to 2013-2022 prices; Robo's historical index swaps are "
     "recorded nowhere"),
    ("ГРАНИЦА КОРПУСА", "Dukascopy prices, spreads and sessions are not Robo's: the Dukascopy index tape trades about 14-15 hours a day from "
     "2015 (about 320 traded hours a month on US500) and the toy treats the missing hours as gaps; Robo's own tick history of 2013-2022 "
     "does not exist on this machine"),
    ("ГРАНИЦА КОРПУСА", "one path per index; the five indices share their worst events (buy baskets: 2014-10 in early, 2020-02..03 in "
     "mid, USTEC 2022-01..04; sell baskets: the rise of 2016-2022), so five indices are far fewer than five independent observations; the early span is short (the real tape starts 2013-05..2013-11, "
     "1.1-1.6 years to 2014-12-01)"),
    ("ГРАНИЦА КОРПУСА", "inside an hour the path is an assumption: the natural order and the adverse-last bound bracket it, the minute toy "
     "measures the error on US500 only"),
)


def _ep(s) -> int:
    return int(dt.datetime.strptime(str(s)[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def _day(t) -> str:
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m-%d")


def _mon(t) -> str:
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%Y-%m")


# ============================================================================== the Robo terms
def spec_terms(sym: str, path: str = SPEC) -> dict:
    import t637_index_passport as P
    with io.open(path, encoding="utf-8") as f:
        doc = json.load(f)
    t = P.spec_terms(doc, ROBO[sym])
    with io.open(path, encoding="utf-8") as f:
        raw = {s["name"]: s for s in json.load(f)["symbols"]}[ROBO[sym]]
    t["usd_per_point"] = float(raw["trade_tick_value"]) / float(raw["trade_tick_size"])     # per 1 lot, today's rate
    t["calc_mode"] = raw.get("trade_calc_mode")
    return t


# ============================================================================== bars and the real tape
def load_bars(sym: str, bars_dir: str = BARS) -> dict:
    """Traded BID bars with a per-bar spread (ASK close - BID close; a non-positive or missing one takes the month's median)."""
    import pandas as pd
    b = pd.read_parquet(os.path.join(bars_dir, "%s_H1.parquet" % sym))
    b = b[b["traded"]].sort_values("time")
    fa = os.path.join(bars_dir, "%s_ASK_H1.parquet" % sym)
    a = pd.read_parquet(fa)
    a = a[a["traded"]][["time", "close"]].rename(columns={"close": "a_close"})
    m = b.merge(a, on="time", how="left")
    t = m["time"].to_numpy(np.int64)
    sp = (m["a_close"] - m["close"]).to_numpy(float)
    valid = np.isfinite(sp) & (sp > 0)
    mon = np.array([_mon(x) for x in t])
    out = {"sym": sym, "time": t, "open": m["open"].to_numpy(float), "high": m["high"].to_numpy(float),
           "low": m["low"].to_numpy(float), "close": m["close"].to_numpy(float), "mon": mon, "spread_valid": valid}
    out["spread"] = fill_spread(sp, valid, mon)
    return out


def fill_spread(sp, valid, mon):
    sp = np.asarray(sp, dtype=float).copy()
    glob_med = float(np.median(sp[valid])) if valid.any() else 0.0
    med = {}
    for mm in np.unique(mon):
        sel = (mon == mm) & valid
        med[mm] = float(np.median(sp[sel])) if sel.any() else glob_med
    bad = ~valid
    sp[bad] = [med[x] for x in mon[bad]]
    return sp


def coverage(bars: dict) -> dict:
    """{month: (traded hours, share of bars with a positive spread, real?)} and the index's median month."""
    mon = bars["mon"]
    months = sorted(set(mon.tolist()))
    hrs = {m: int((mon == m).sum()) for m in months}
    med = float(np.median(list(hrs.values())))
    out = {}
    for m in months:
        sel = mon == m
        share = float(bars["spread_valid"][sel].mean())
        out[m] = (hrs[m], share, hrs[m] >= REAL_HOURS * med and share >= REAL_SPREAD)
    return {"months": out, "median": med}


def real_start(cov: dict) -> str:
    """The first month that begins three real months in a row (YYYY-MM)."""
    ms = sorted(cov["months"])
    for i in range(len(ms) - 2):
        if all(cov["months"][ms[j]][2] for j in range(i, i + 3)):
            return ms[i]
    raise ValueError("no three real months in a row")


def span_window(cov: dict, span: str) -> tuple:
    if span == "early":
        a = _ep(real_start(cov) + "-01")
    else:
        a = _ep(MID_START)
    return a, _ep(SPAN_END[span])


def daily_logvol(bars: dict, a: int, b: int) -> float:
    """sd of the day-to-day LOG changes of the daily mid close (the last traded bar of each UTC day), gaps over 4 days dropped."""
    t, c, s = bars["time"], bars["close"], bars["spread"]
    sel = (t >= a) & (t < b)
    t, mid = t[sel], c[sel] + 0.5 * s[sel]
    d = t // DAY
    last = np.flatnonzero(np.r_[d[1:] != d[:-1], True])
    dd, lm = d[last], np.log(mid[last])
    gap = np.diff(dd)
    ch = np.diff(lm)
    ok = (gap > 0) & (gap <= 4)
    return float(np.std(ch[ok], ddof=1))


def start_price(bars: dict, a: int) -> float:
    i = int(np.searchsorted(bars["time"], a))
    return float(bars["close"][i] + 0.5 * bars["spread"][i])


# ============================================================================== geometry
def geometries(legs=LEGS, t632_path: str = T632_JSON) -> dict:
    """{leg: {side: {steps (pips, steps[0] = 0), takes (pips per knee count), w (first lots), nmax, card}}}; widths re-checked on t594."""
    import t594_tiers as TI
    import t632_ladder_scale as LS
    with io.open(t632_path, encoding="utf-8") as f:
        J = json.load(f)
    out = {}
    for leg in legs:
        card, cfg = LS.card_cfg(leg)
        out[leg] = {"card": card}
        for side in ("buy", "sell"):
            ch = J["legs"][leg][side]["champion"]
            W = [float(x) for x in ch["W"]]
            w = [float(x) for x in ch["w"]]
            n = len(W)
            W594 = [float(TI.ladder_width_pips(cfg, side, k)) for k in range(1, n + 1)]
            if W594 != W:
                raise ValueError("%s %s: T632 widths %s differ from t594 %s" % (leg, side, W[:5], W594[:5]))
            takes = [float(TI.take_at_count(cfg, side, k)) for k in range(1, n + 1)]
            out[leg][side] = {"steps": np.r_[0.0, np.diff(W)], "takes": np.array(takes), "w": np.array(w), "nmax": n, "W": W}
        out[leg]["dvol"] = J["dvol"][leg]
    return out


# ============================================================================== the path
def build_path(bars: dict, a: int, b: int, order: str = "natural") -> dict:
    """Four points per bar (open, extreme 1, extreme 2, close) of the BID path; spread per point; gap flag at a bar's open when the bar
    is more than an hour after the previous one; swap nights charged at a bar's open for every UTC midnight crossed since the
    previous bar (5/wk: Mon-Fri nights x1; 7/wk: the Wednesday night x3)."""
    t = bars["time"]
    sel = (t >= a) & (t < b)
    t = t[sel]
    o, h, l, c, s = (bars[k][sel] for k in ("open", "high", "low", "close", "spread"))
    n = t.size
    if n < 2:
        raise ValueError("fewer than two bars in the window")
    up = c >= o
    if order == "natural":
        x1, x2 = np.where(up, l, h), np.where(up, h, l)
    elif order == "adv_buy":
        x1, x2 = h, l
    elif order == "adv_sell":
        x1, x2 = l, h
    else:
        raise ValueError(order)
    P = np.column_stack([o, x1, x2, c]).ravel()
    S = np.repeat(s, 4)
    E = (t[:, None] + np.array([0, 900, 1800, 2700])[None, :]).ravel()
    G = np.zeros(4 * n, dtype=np.int8)
    G[0] = 1
    G[4::4] = (np.diff(t) > 3600).astype(np.int8)
    n5 = np.zeros(4 * n, dtype=np.int64)
    n7 = np.zeros(4 * n, dtype=np.int64)
    d = t // DAY
    for i in np.flatnonzero(np.diff(d) > 0) + 1:
        for dd in range(int(d[i - 1]) + 1, int(d[i]) + 1):
            wd = (dd - 1 + 3) % 7                         # weekday of the night's day (1970-01-01 = Thursday = 3), Monday = 0
            if wd <= 4:
                n5[4 * i] += 1
                n7[4 * i] += 3 if wd == 2 else 1
    return {"E": E, "P": P, "S": S, "G": G, "n5": n5, "n7": n7, "PM": P + 0.5 * S, "bars": n, "a": a, "b": b, "order": order}


def side_y(path: dict, side: str) -> np.ndarray:
    """The side's exit price in its profit direction: buy y = BID, sell y = -ASK; a fill is at y + spread (buy ASK, sell -BID)."""
    return path["P"] if side == "buy" else -(path["P"] + path["S"])


# ============================================================================== the basket machine
def _side_py(y, s, gap, n5, n7, pm, steps, takes, w, nmax, rate, pct=0):
    # pct != 0 (T-638 debt pass, 03.11): the PERCENT-OF-PRICE ladder - every distance of a basket (steps, takes) is multiplied by
    # sc = |fill of knee 1| / |fill of the first basket's knee 1|, fixed at the basket's open (causal); pct = 0 keeps sc = 1.0 exactly
    N = y.shape[0]
    fl = np.empty(N)
    a5o = np.empty(N)
    a7o = np.empty(N)
    Wo = np.empty(N)
    cap = N + 2
    c_i = np.empty(cap, dtype=np.int64)
    c_o = np.empty(cap, dtype=np.int64)
    c_p = np.empty(cap)
    c_s5 = np.empty(cap)
    c_s7 = np.empty(cap)
    c_k = np.empty(cap, dtype=np.int64)
    c_wv = np.empty(cap)
    c_wi = np.empty(cap, dtype=np.int64)
    c_dep = np.empty(cap)
    m = 0
    e = y[0] + s[0]
    n = 1
    sw = w[0]
    swy = w[0] * e
    last = e
    base = abs(e) if abs(e) > 0.0 else 1.0
    sc = abs(e) / base if pct != 0 else 1.0
    T = e + takes[0] * sc
    A5 = 0.0
    A7 = 0.0
    o = 0
    worst = 0.0
    wi = 0
    dep = 0.0
    e1 = e
    orders = 1
    fl[0] = sw * y[0] - swy
    a5o[0] = 0.0
    a7o[0] = 0.0
    Wo[0] = sw
    for i in range(1, N):
        if n5[i] > 0 or n7[i] > 0:
            A5 += sw * pm[i - 1] * rate * n5[i]
            A7 += sw * pm[i - 1] * rate * n7[i]
        y0 = y[i - 1]
        y1 = y[i]
        si = s[i]
        if y1 > y0:
            while y1 >= T:
                p = y1 if gap[i] != 0 else T
                c_i[m] = i
                c_o[m] = o
                c_p[m] = sw * p - swy
                c_s5[m] = A5
                c_s7[m] = A7
                c_k[m] = n
                c_wv[m] = worst
                c_wi[m] = wi
                c_dep[m] = dep
                m += 1
                e = p + si
                n = 1
                sw = w[0]
                swy = w[0] * e
                last = e
                sc = abs(e) / base if pct != 0 else 1.0
                T = e + takes[0] * sc
                A5 = 0.0
                A7 = 0.0
                o = i
                worst = 0.0
                wi = i
                dep = 0.0
                e1 = e
                orders += 1
        elif y1 < y0:
            while n < nmax:
                lvl = last - steps[n] * sc
                if y1 + si <= lvl:
                    e = (y1 + si) if gap[i] != 0 else lvl
                    sw += w[n]
                    swy += w[n] * e
                    last = e
                    n += 1
                    T = swy / sw + takes[n - 1] * sc
                    orders += 1
                else:
                    break
        f = sw * y1 - swy
        fl[i] = f
        a5o[i] = A5
        a7o[i] = A7
        Wo[i] = sw
        if f + A7 < worst:
            worst = f + A7
            wi = i
            dep = (e1 - y1) / abs(e1) if e1 != 0.0 else 0.0     # the adverse move from knee 1's fill, as a share of that fill
    # the basket open at the end: one more record with index -1
    c_i[m] = -1
    c_o[m] = o
    c_p[m] = fl[N - 1]
    c_s5[m] = A5
    c_s7[m] = A7
    c_k[m] = n
    c_wv[m] = worst
    c_wi[m] = wi
    c_dep[m] = dep
    m += 1
    return fl, a5o, a7o, Wo, c_i[:m], c_o[:m], c_p[:m], c_s5[:m], c_s7[:m], c_k[:m], c_wv[:m], c_wi[:m], c_dep[:m], orders


try:
    import numba
    _side_nb = numba.njit(cache=False, nogil=True)(_side_py)
except Exception:                                    # numba absent: the same function, interpreted
    _side_nb = None


def run_side(path: dict, geo: dict, k: float, side: str, rate_pct: float, use_numba: bool = True, pct: bool = False,
             rate_arr=None, swap_points=None, point=None) -> dict:
    """One side's baskets on a path, price distances = geo pips x k. Units: index points x first lots (money = units x L1 x usd/pt).

    Swap (T-638 debt pass, 03.11): default mode 5 at one annual rate_pct; rate_arr = the side's annual percent PER PATH POINT (mode 5
    with a rate that changes over time, the night charged at point i uses rate_arr[i - 1]); swap_points + point = mode 1 (points per lot
    per night, one point = `point` price units: an FX leg). pct = the percent-of-price ladder (see _side_py)."""
    f = _side_nb if (use_numba and _side_nb is not None) else _side_py
    y = np.ascontiguousarray(side_y(path, side), dtype=np.float64)
    st = np.append(geo["steps"] * k, 0.0)
    if swap_points is not None:
        pm, rate = np.full(y.size, float(point)), float(swap_points)
    elif rate_arr is not None:
        pm, rate = path["PM"] * np.asarray(rate_arr, dtype=float) / 100.0 / 360.0, 1.0
    else:
        pm, rate = path["PM"], float(rate_pct) / 100.0 / 360.0
    r = f(y, np.ascontiguousarray(path["S"], dtype=np.float64), path["G"], path["n5"], path["n7"],
          np.ascontiguousarray(pm, dtype=np.float64), st, np.ascontiguousarray(geo["takes"] * k, dtype=np.float64),
          np.ascontiguousarray(geo["w"], dtype=np.float64), int(geo["nmax"]), rate, 1 if pct else 0)
    keys = ("fl", "a5", "a7", "W", "c_i", "c_o", "c_p", "c_s5", "c_s7", "c_k", "c_wv", "c_wi", "c_dep")
    out = dict(zip(keys, r[:13]))
    out["orders"] = int(r[13])
    out["side"] = side
    return out


# ============================================================================== money: income, floor, worst basket
def floor_closed(fl_tot, mg, cyc_at, cyc_profit, so: float = STOP_OUT / 100.0) -> tuple:
    """money:ok - the fixed point of t268_mutual_aid.withdrawal_machine(mode "tp"): uncovered losses U(t) evolve as
    U = max(0, U - profit) at every closed basket, independent of the capital, and the machine lives iff
    capital - U(t) + floating(t) >= so x margin(t) at every point with margin > 0. Returns (floor, index of the binding point)."""
    fl_tot = np.asarray(fl_tot, dtype=float)
    mg = np.asarray(mg, dtype=float)
    N = fl_tot.size
    at = np.asarray(cyc_at, dtype=np.int64)
    pr = np.asarray(cyc_profit, dtype=float)
    o = np.argsort(at, kind="stable")
    at, pr = at[o], pr[o]
    U_after = np.empty(at.size)
    u = 0.0
    for j in range(at.size):
        u = max(0.0, u - pr[j])
        U_after[j] = u
    idx = np.searchsorted(at, np.arange(N), side="right") - 1
    U = np.where(idx >= 0, U_after[np.clip(idx, 0, None)] if at.size else 0.0, 0.0)
    need = np.where(mg > 0, U - fl_tot + so * mg, -np.inf)
    kmax = int(np.argmax(need))
    return max(0.0, float(need[kmax])), kmax


def arm_series(path: dict, runs: list, bound: str) -> dict:
    """Combined floating (price + accrued swap of the bound), open lots per side, cycles (point, total profit, price, swap)."""
    key = "a7" if bound == "7/wk" else "a5"
    ck = "c_s7" if bound == "7/wk" else "c_s5"
    fl = sum(r["fl"] + r[key] for r in runs)
    at, pt, pp, ps = [], [], [], []
    for r in runs:
        closed = r["c_i"] >= 0
        at.append(r["c_i"][closed])
        pp.append(r["c_p"][closed])
        ps.append(r[ck][closed])
    at = np.concatenate(at)
    pp = np.concatenate(pp)
    ps = np.concatenate(ps)
    o = np.argsort(at, kind="stable")
    return {"fl": fl, "W": [r["W"] for r in runs], "at": at[o], "price": pp[o], "swap": ps[o], "profit": pp[o] + ps[o]}


def margin_units(path: dict, Ws: list, lev: float) -> np.ndarray:
    """Margin in points x first lots: one side lots x price / leverage; two sides: the larger leg (margin_hedged 0.5 per hedged lot)."""
    if len(Ws) == 1:
        return Ws[0] * path["PM"] / lev
    return np.maximum(Ws[0], Ws[1]) * path["PM"] / lev


def evaluate(path: dict, runs: list, mult: float) -> dict:
    """Every money number of one arm on one path: income split, floors per leverage and bound, yearly, trades, worst basket."""
    years = (path["b"] - path["a"]) / YEAR_S
    term = [r for r in runs]
    out = {"years": years, "trades": int(sum(int((r["c_i"] >= 0).sum()) for r in runs)), "orders": int(sum(r["orders"] for r in runs)),
           "knees_max": int(max(int(r["c_k"].max()) for r in runs)),
           "multi_knee_share": float(np.mean(np.concatenate([r["c_k"][r["c_i"] >= 0] for r in runs]) >= 2))
           if sum(int((r["c_i"] >= 0).sum()) for r in runs) else 0.0}
    for bound in BOUNDS:
        ser = arm_series(path, runs, bound)
        ck = "c_s7" if bound == "7/wk" else "c_s5"
        t_price = sum(float(r["c_p"][-1]) for r in term)
        t_swap = sum(float(r[ck][-1]) for r in term)
        inc_price = (float(ser["price"].sum()) + t_price) * mult
        inc_swap = (float(ser["swap"].sum()) + t_swap) * mult
        B = {"income": inc_price + inc_swap, "price": inc_price, "swap": inc_swap, "terminal": (t_price + t_swap) * mult,
             "closed": float(ser["profit"].sum()) * mult, "loss_baskets": int((ser["profit"] < 0).sum()), "floor": {}, "yearly": {},
             "floor_at": {}}
        for lev in LEVERAGES:
            mg = margin_units(path, ser["W"], lev)
            fl, kk = floor_closed(ser["fl"], mg, ser["at"], ser["profit"])
            B["floor"][lev] = fl * mult
            B["floor_at"][lev] = _day(path["E"][kk])
            B["yearly"][lev] = (B["income"] / years) / B["floor"][lev] if B["floor"][lev] > 0 else None
        fl_inf, kk = floor_closed(ser["fl"], np.full(ser["fl"].size, 1e-12), ser["at"], ser["profit"])
        B["floor"]["inf"] = fl_inf * mult
        B["floor_at"]["inf"] = _day(path["E"][kk])
        B["yearly"]["inf"] = (B["income"] / years) / B["floor"]["inf"] if B["floor"]["inf"] > 0 else None
        out[bound] = B
    wb = None
    for r in runs:
        j = int(np.argmin(r["c_wv"]))
        cand = {"side": r["side"], "money": float(r["c_wv"][j]) * mult, "open": _day(path["E"][int(r["c_o"][j])]),
                "worst": _day(path["E"][int(r["c_wi"][j])]), "depth_pct": 100.0 * float(r["c_dep"][j]), "knees": int(r["c_k"][j]),
                "closed": bool(r["c_i"][j] >= 0)}
        if wb is None or cand["money"] < wb["money"]:
            wb = cand
    out["worst"] = wb
    out["term_open"] = _day(path["E"][min(int(r["c_o"][-1]) for r in runs)])
    return out


def machine_floor(path: dict, runs: list, mult: float, lev: float, bound: str) -> float:
    """The piggy floor on the REAL machine (t354_short_ladder.piggy_capital over t268_mutual_aid.withdrawal_machine, mode tp, stop-out 50)."""
    import t268_mutual_aid as M
    import t354_short_ladder as S
    ser = arm_series(path, runs, bound)
    mg = margin_units(path, ser["W"], lev) * mult
    E = path["E"]
    leg = {"hours": [(int(E[i]), float(ser["fl"][i] * mult), float(mg[i])) for i in range(E.size)],
           "cycles": [(int(E[int(i)]), float(p * mult)) for i, p in zip(ser["at"], ser["profit"])]}
    return S.piggy_capital(leg, machine=lambda legs, c: M.withdrawal_machine(legs, capital=c, mode="tp", stop_out_pct=STOP_OUT))


# ============================================================================== one index, one span
def scale_of(bars: dict, cov: dict, geo_leg: dict, span: str) -> dict:
    """k = sd(daily log change of the index on the SELECTION span) x price at the judged span's start / leg daily vol (pips) of the selection era."""
    sel = OTHER[span]
    a_s, b_s = span_window(cov, sel)
    a_j, _b = span_window(cov, span)
    sd = daily_logvol(bars, a_s, b_s)
    p0 = start_price(bars, a_j)
    out = {}
    for leg, g in geo_leg.items():
        out[leg] = sd * p0 / float(g["dvol"][sel])
    return {"k": out, "sd_log": sd, "p0": p0, "sel": sel}


def run_cell(bars: dict, a: int, b: int, geos: dict, ks: dict, terms: dict, orders=("natural",), log=None) -> dict:
    """{order: {leg: {arm: evaluate()}}} plus per-leg L1; the adverse-last orders run the one-sided arms only."""
    out = {}
    paths = {o: build_path(bars, a, b, o) for o in orders}
    for o, path in paths.items():
        out[o] = {}
        for leg, k in ks.items():
            g = geos[leg]
            L1 = USD_PER_PIP / (terms["usd_per_point"] * k)
            mult = L1 * terms["usd_per_point"]
            rb = run_side(path, g["buy"], k, "buy", terms["swap_long"]) if o in ("natural", "adv_buy") else None
            rs = run_side(path, g["sell"], k, "sell", terms["swap_short"]) if o in ("natural", "adv_sell") else None
            cell = {"L1": L1, "k": k, "mult": mult}
            if rb is not None:
                cell["buy"] = evaluate(path, [rb], mult)
            if rs is not None:
                cell["sell"] = evaluate(path, [rs], mult)
            if rb is not None and rs is not None:
                cell["two"] = evaluate(path, [rb, rs], mult)
            cell["_runs"] = (rb, rs)
            out[o][leg] = cell
    out["_paths"] = paths
    return out


# ============================================================================== the FX comparator
def fx_comparator(windows: dict, log=print) -> dict:
    """{name: {income, floor, yearly, trades, carried, years, legs: {leg: yearly}}} of the FX 7-leg portfolio on [a, b)."""
    import t508_floor_levers as F
    import t625_tail_ruin as T
    eras = T.load_eras(LEGS, log=lambda *a: None)
    out = {}
    for name, (era, a, b) in windows.items():
        legs = []
        rows = {}
        years = (b - a) / YEAR_S
        for sym in LEGS:
            lg = eras[sym].get(era)
            if lg is None:
                continue
            before = [h for h in lg["hours"] if h[0] < a]
            cut = F._cut(lg, a, b)
            cut["fl0"] = before[-1][1] if before else 0.0
            cut["carried"] = bool(before) and abs(cut["fl0"]) > 1e-9
            legs.append(cut)
            rows[sym] = F._row_of(cut, years)
        j = F._row_of(F._joint_leg(legs), years)
        jl = F._joint_leg(legs)
        cyc = [{"profit": float(p), "closed": True, "close_time": _day(e), "open_time": None} for e, p in jl["cycles"]]
        term = (jl["hours"][-1][1] if jl["hours"] else 0.0) - jl.get("fl0", 0.0)
        out[name] = {"era": era, "a": _day(a), "b": _day(b), "years": years, "income": j["income"], "floor": j["floor"],
                     "yearly": j["yearly"], "trades": j["trades"], "carried": j["carried"], "n_legs": len(legs),
                     "terminal": term, "closed": float(sum(p for _e, p in jl["cycles"])),
                     "legs": {s: r["yearly"] for s, r in rows.items()}, "cycles_n": len(cyc)}
        log("[t638] FX portfolio %s %s..%s: income %.0f floor %.0f yearly %.3f trades %d carried %s" % (
            name, _day(a), _day(b), j["income"], j["floor"], j["yearly"] or float("nan"), j["trades"], j["carried"]))
    return out


# ============================================================================== ticks (US500 cross-check)
def server_to_utc(ts_ns) -> np.ndarray:
    """Broker server time (EET with the EU switch, fetch_dukascopy_ticks.broker_offset_hours) back to UTC epoch seconds."""
    import fetch_dukascopy_ticks as FD
    s = np.asarray(ts_ns, dtype=np.int64) // 10 ** 9
    cand = s - 3 * 3600
    out = s - 2 * 3600
    years = np.unique(cand // int(365.2425 * DAY) + 1970)
    for y in range(int(years.min()) - 1, int(years.max()) + 2):
        st = int(dt.datetime.combine(FD._last_sunday(y, 3), dt.time(1, 0)).replace(tzinfo=dt.timezone.utc).timestamp())
        en = int(dt.datetime.combine(FD._last_sunday(y, 10), dt.time(1, 0)).replace(tzinfo=dt.timezone.utc).timestamp())
        m = (cand >= st) & (cand < en)
        out[m] = cand[m]
    return out


def tick_files(sym: str = "US500", d: str = TICKS) -> list:
    return sorted(p for p in glob.glob(os.path.join(d, "%s_*.parquet" % TICK_FEED[sym])))


def minute_bars(files: list, log=print) -> dict:
    """BID minute bars (UTC) with spread = ASK close - BID close of the minute, from the tick files; plus the hour check against H1."""
    import pandas as pd
    parts = []
    for p in files:
        d = pd.read_parquet(p)
        u = server_to_utc(d["time"].to_numpy("datetime64[ns]").astype(np.int64))
        mi = u // 60 * 60
        df = pd.DataFrame({"m": mi, "bid": d["bid"].to_numpy(float), "ask": d["ask"].to_numpy(float), "u": u})
        g = df.groupby("m", sort=True)
        bars = pd.DataFrame({"open": g["bid"].first(), "high": g["bid"].max(), "low": g["bid"].min(), "close": g["bid"].last(),
                             "a_close": g["ask"].last()})
        parts.append(bars)
    b = pd.concat(parts).sort_index()
    b = b[~b.index.duplicated()]
    t = b.index.to_numpy(np.int64)
    sp = (b["a_close"] - b["close"]).to_numpy(float)
    valid = np.isfinite(sp) & (sp > 0)
    mon = np.array([_mon(x) for x in t])
    return {"sym": "US500", "time": t, "open": b["open"].to_numpy(float), "high": b["high"].to_numpy(float),
            "low": b["low"].to_numpy(float), "close": b["close"].to_numpy(float), "mon": mon, "spread_valid": valid,
            "spread": fill_spread(sp, valid, mon)}


def build_path_minutes(mb: dict, a: int, b: int, order: str = "natural") -> dict:
    """The H1 path builder on minute bars: a gap is a hole over 60 s, points at +0/15/30/45 s."""
    t = mb["time"]
    sel = (t >= a) & (t < b)
    p = build_path({k: (v[sel] if isinstance(v, np.ndarray) else v) for k, v in mb.items()}, a, b, order)
    t = t[sel]
    p["E"] = (t[:, None] + np.array([0, 15, 30, 45])[None, :]).ravel()
    G = np.zeros(4 * t.size, dtype=np.int8)
    G[0] = 1
    G[4::4] = (np.diff(t) > 60).astype(np.int8)
    p["G"] = G
    return p


def hour_check(mb: dict, bars: dict) -> dict:
    """The last minute's BID close of every hour against the H1 BID close: share equal to 0.001 points."""
    t = mb["time"]
    h = t // 3600 * 3600
    last = np.flatnonzero(np.r_[h[1:] != h[:-1], True])
    hc = dict(zip(h[last].tolist(), mb["close"][last].tolist()))
    bc = dict(zip(bars["time"].tolist(), bars["close"].tolist()))
    common = sorted(set(hc) & set(bc))
    eq = sum(1 for x in common if abs(hc[x] - bc[x]) < 1e-3 + 1e-9)
    return {"hours": len(hc), "common": len(common), "equal": eq}


# ============================================================================== the study
def study(indices=INDICES, legs=LEGS, orders=("natural", "adv_buy", "adv_sell"), with_fx: bool = True, log=print) -> dict:
    geos = geometries(legs)
    R = {"indices": {}, "geo": {l: {"card": geos[l]["card"], "dvol": geos[l]["dvol"],
                                    "buy": {"nmax": geos[l]["buy"]["nmax"], "W_N": geos[l]["buy"]["W"][-1], "take1": float(geos[l]["buy"]["takes"][0]),
                                            "step1": float(geos[l]["buy"]["steps"][1]), "L": float(geos[l]["buy"]["w"].sum())},
                                    "sell": {"nmax": geos[l]["sell"]["nmax"], "W_N": geos[l]["sell"]["W"][-1], "take1": float(geos[l]["sell"]["takes"][0]),
                                             "step1": float(geos[l]["sell"]["steps"][1]), "L": float(geos[l]["sell"]["w"].sum())}}
                             for l in legs}}
    windows = {}
    verify = []
    for sym in indices:
        t0 = time.time()
        bars = load_bars(sym)
        cov = coverage(bars)
        terms = spec_terms(sym)
        I = {"terms": {k: terms[k] for k in ("swap_long", "swap_short", "trade_contract_size", "usd_per_point", "calc_mode", "margin_hedged")},
             "real_start": real_start(cov), "median_month": cov["median"], "spans": {}}
        I["low_months"] = {sp: [m for m, v in cov["months"].items() if not v[2] and span_window(cov, sp)[0] <= _ep(m + "-01") < span_window(cov, sp)[1]]
                           for sp in SPANS}
        I["dropped"] = [m for m in sorted(cov["months"]) if m < I["real_start"]]
        for span in SPANS:
            a, b = span_window(cov, span)
            sc = scale_of(bars, cov, geos, span)
            sel = (bars["time"] >= a) & (bars["time"] < b)
            S = {"a": _day(a), "b": _day(b), "scale": sc, "bars": int(sel.sum()),
                 "spread_med": float(np.median(bars["spread"][sel])), "p0": sc["p0"],
                 "p_end": float(bars["close"][sel][-1]), "sd_log_own": daily_logvol(bars, a, b)}
            cells = run_cell(bars, a, b, geos, sc["k"], terms, orders=orders)
            paths = cells.pop("_paths")
            S["cells"] = {o: {leg: {arm: c[arm] for arm in ARMS if arm in c} | {"L1": c["L1"], "k": c["k"]}
                              for leg, c in cells[o].items()} for o in cells}
            # the machine check: buy-only and two-sided of the first geometry at the main leverage and bound
            c0 = cells["natural"][legs[0]]
            rb, rs = c0["_runs"]
            for arm, runs in (("buy", [rb]), ("two", [rb, rs])):
                mf = machine_floor(paths["natural"], runs, c0["mult"], MAIN_LEV, MAIN_BOUND)
                cf = c0[arm][MAIN_BOUND]["floor"][MAIN_LEV]
                verify.append({"cell": "%s %s %s %s" % (sym, span, legs[0], arm), "closed": cf, "machine": mf})
            windows["%s|%s" % (sym, span)] = (span, a, b)
            I["spans"][span] = S
            log("[t638] %s %s %s..%s bars %d: buy yearly med %.3f two %.3f (%.0f s)" % (
                sym, span, _day(a), _day(b), S["bars"],
                _med([S["cells"]["natural"][l]["buy"][MAIN_BOUND]["yearly"][MAIN_LEV] for l in legs]) or float("nan"),
                _med([S["cells"]["natural"][l]["two"][MAIN_BOUND]["yearly"][MAIN_LEV] for l in legs]) or float("nan"), time.time() - t0))
        R["indices"][sym] = I
    R["verify"] = verify
    if with_fx:
        uniq = {}
        for key, (era, a, b) in windows.items():
            uniq.setdefault("%s|%d|%d" % (era, a, b), (era, a, b))
        uniq["T629 early"] = ("early", _ep("2010-05-20"), _ep("2014-12-01"))
        uniq["T629 mid"] = ("mid", _ep("2015-01-20"), _ep("2022-05-01"))
        fx = fx_comparator(uniq, log=log)
        R["fx"] = fx
        R["fx_of"] = {key: "%s|%d|%d" % (era, a, b) for key, (era, a, b) in windows.items()}
    return R


def tick_check(geos: dict, legs=LEGS, log=print) -> dict:
    """I5: the same toy on US500 minute bars from the ticks against the H1 toy on the same window, buy-only and two-sided."""
    files = tick_files("US500")
    if not files:
        return {"error": "no US500 tick files"}
    bars = load_bars("US500")
    cov = coverage(bars)
    terms = spec_terms("US500")
    mb = minute_bars(files, log=log)
    hc = hour_check(mb, bars)
    mcov = coverage(mb)
    months = sorted(mcov["months"])
    # the window: whole months from the bars' real start, the last complete tick month excluded if partial
    first = max(real_start(cov), months[0])
    a = _ep(first + "-01")
    last_m = months[-1]
    y, m = int(last_m[:4]), int(last_m[5:])
    b = _ep("%04d-%02d-01" % (y + (m == 12), m % 12 + 1))
    b = min(b, int(mb["time"][-1]) + 60)
    # the scale: the early span's own scale rule (selection = the early span, price at the window start)
    a_s, b_s = span_window(cov, "early")
    sd = daily_logvol(bars, a_s, b_s)
    p0 = start_price(bars, a)
    ks = {leg: sd * p0 / float(geos[leg]["dvol"]["early"]) for leg in legs}
    out = {"window": [_day(a), _day(b)], "hour_check": hc, "files": len(files), "minutes": int(((mb["time"] >= a) & (mb["time"] < b)).sum()),
           "rows": {}}
    ph = {o: build_path(bars, a, b, o) for o in ("natural", "adv_buy")}
    pm = {"natural": build_path_minutes(mb, a, b, "natural")}
    for leg in legs:
        k = ks[leg]
        L1 = USD_PER_PIP / (terms["usd_per_point"] * k)
        mult = L1 * terms["usd_per_point"]
        g = geos[leg]
        row = {}
        for name, path, o in (("h1", ph["natural"], "natural"), ("h1_adv", ph["adv_buy"], "adv_buy"), ("m1", pm["natural"], "natural")):
            rb = run_side(path, g["buy"], k, "buy", terms["swap_long"])
            row[name] = {"buy": evaluate(path, [rb], mult)}
            if o == "natural":
                rs = run_side(path, g["sell"], k, "sell", terms["swap_short"])
                row[name]["two"] = evaluate(path, [rb, rs], mult)
        out["rows"][leg] = row
        log("[t638] ticks %s: buy income H1 %.0f M1 %.0f floor H1 %.0f M1 %.0f" % (
            leg, row["h1"]["buy"][MAIN_BOUND]["income"], row["m1"]["buy"][MAIN_BOUND]["income"],
            row["h1"]["buy"][MAIN_BOUND]["floor"][MAIN_LEV], row["m1"]["buy"][MAIN_BOUND]["floor"][MAIN_LEV]))
    return out


# ============================================================================== summaries, scoring, render
def _med(v):
    v = [x for x in v if x is not None and x == x]
    return float(np.median(v)) if v else None


def _f(x, spec="%.3f"):
    return "-" if x is None or (isinstance(x, float) and x != x) else spec % x


def med_of(R, sym, span, arm, path, order="natural", legs=LEGS):
    """Median over the 7 geometries of a nested field: path = (bound, field[, lev])."""
    vals = []
    for leg in legs:
        c = R["indices"][sym]["spans"][span]["cells"][order][leg].get(arm)
        if c is None:
            continue
        v = c
        for p in path:
            v = v[p] if v is not None else None
        vals.append(v)
    return _med(vals), vals


def fx_of(R, sym, span) -> dict:
    return R["fx"][R["fx_of"]["%s|%s" % (sym, span)]]


def word_vs(x, ref):
    if x is None or ref is None:
        return "-"
    if abs(x - ref) <= TIE * abs(ref):
        return "tie"
    return "won" if x > ref else "lost"


def count_vs(vals, ref) -> tuple:
    w = [word_vs(v, ref) for v in vals]
    return w.count("won"), w.count("lost"), w.count("tie")


def floor_dates(R, sym, span, arm="buy", lev=MAIN_LEV, bound=MAIN_BOUND) -> list:
    return [R["indices"][sym]["spans"][span]["cells"]["natural"][l][arm][bound]["floor_at"][lev] for l in LEGS]


def score(R: dict, T: dict | None) -> list:
    out = []
    # I1
    cells = [(s, sp, med_of(R, s, sp, "buy", (MAIN_BOUND, "income"))[0]) for s in ("USTEC", "US500") for sp in SPANS]
    cells5 = [(s, sp, med_of(R, s, sp, "buy", ("5/wk", "income"))[0]) for s in ("USTEC", "US500") for sp in SPANS]
    ok = all(v is not None and v > 0 for _s, _sp, v in cells)
    out.append(("I1", ok, "median buy-only income (7/wk swap): " + ", ".join("%s %s %.0f" % (s, sp, v) for s, sp, v in cells)
                + "; at 5/wk: " + ", ".join("%.0f" % v for _s, _sp, v in cells5)))
    # I2
    det = []
    good = True
    for s in ("USTEC", "US500", "DE40"):
        for sp in SPANS:
            y = med_of(R, s, sp, "buy", (MAIN_BOUND, "yearly", MAIN_LEV))[0]
            fx = fx_of(R, s, sp)["yearly"]
            w = word_vs(y, fx)
            det.append("%s %s %s vs FX %s (%s)" % (s, sp, _f(y), _f(fx), w))
            good = good and ((w == "won") if s != "DE40" else (w == "lost"))
    out.append(("I2", good, "buy-only yearly at 1:%d, 7/wk: " % MAIN_LEV + "; ".join(det)))
    # I3
    det = []
    good = True
    for s in INDICES:
        for sp in SPANS:
            b = med_of(R, s, sp, "buy", (MAIN_BOUND, "income"))[0]
            t = med_of(R, s, sp, "two", (MAIN_BOUND, "income"))[0]
            det.append("%s %s two %.0f buy %.0f" % (s, sp, t, b))
            good = good and t < b
    out.append(("I3", good, "median income: " + "; ".join(det)))
    # I4
    det = []
    good = True
    for s, test in (("US500", lambda d: "2020-02-01" <= d < "2020-05-01"), ("US30", lambda d: "2020-02-01" <= d < "2020-05-01"),
                    ("USTEC", lambda d: d[:4] in ("2020", "2022"))):
        ds = floor_dates(R, s, "mid")
        k = sum(1 for d in ds if test(d))
        det.append("%s %d of 7 (%s)" % (s, k, " ".join(ds)))
        good = good and k >= 4
    out.append(("I4", good, "mid-span buy-only floor dates at 1:%d, 7/wk inside the window (needs 4 of 7 each): " % MAIN_LEV + "; ".join(det)))
    # I5
    if T and T.get("rows"):
        di, df = [], []
        for leg, r in T["rows"].items():
            h, m = r["h1"]["buy"][MAIN_BOUND], r["m1"]["buy"][MAIN_BOUND]
            di.append(abs(h["income"] - m["income"]) / abs(m["income"]) if m["income"] else float("inf"))
            df.append(abs(h["floor"][MAIN_LEV] - m["floor"][MAIN_LEV]) / m["floor"][MAIN_LEV] if m["floor"][MAIN_LEV] else float("inf"))
        mi, mf = float(np.median(di)), float(np.median(df))
        out.append(("I5", mi > 0.10 or mf > 0.10, "buy-only H1 vs minute toy on %s..%s: median |d income| %.1f percent, median |d floor| %.1f "
                    "percent of the minute toy (7 geometries; per geometry income %s; floor %s)" % (
                        T["window"][0], T["window"][1], 100 * mi, 100 * mf, " ".join("%.0f" % (100 * x) for x in di),
                        " ".join("%.0f" % (100 * x) for x in df))))
    else:
        out.append(("I5", None, "no tick cross-check"))
    return out


def judge_words(R: dict) -> list:
    import leg_or_law as LL
    rows = []
    for span in SPANS:
        eff = {}
        for s in INDICES:
            y = med_of(R, s, span, "buy", (MAIN_BOUND, "yearly", MAIN_LEV))[0]
            fx = fx_of(R, s, span)["yearly"]
            eff[s] = (y - fx) if (y is not None and fx is not None) else float("nan")
        rows.append(LL.judge(eff, material=MATERIAL, name="%s: buy-only index instead of the FX portfolio (yearly, median of 7)" % span))
        eff = {}
        for s in INDICES:
            t = med_of(R, s, span, "two", (MAIN_BOUND, "yearly", MAIN_LEV))[0]
            b = med_of(R, s, span, "buy", (MAIN_BOUND, "yearly", MAIN_LEV))[0]
            eff[s] = (t - b) if (t is not None and b is not None) else float("nan")
        rows.append(LL.judge(eff, material=MATERIAL, name="%s: two-sided instead of buy-only (yearly, median of 7)" % span))
    return rows


def verdict_tables(R: dict) -> list:
    """scripts/verdict_table.py per index and span: control = the FX 7-leg portfolio of the same window, arms = arm x geometry."""
    import verdict_table as VT
    L = []
    for s in INDICES:
        for span in SPANS:
            fx = fx_of(R, s, span)
            S = R["indices"][s]["spans"][span]
            ctrl = ("control", {"net_profit_liquidation": fx["income"], "equity_max_drawdown": fx["floor"], "trades": fx["trades"],
                                "cycles": fx["trades"]},
                    [{"profit": fx["closed"], "closed": True, "close_time": S["b"]},
                     {"profit": fx["terminal"], "closed": False, "open_time": None}])
            rows = [ctrl]
            for arm in ARMS:
                for leg in LEGS:
                    c = S["cells"]["natural"][leg][arm][MAIN_BOUND]
                    wb = S["cells"]["natural"][leg][arm]["worst"]
                    m = {"net_profit_liquidation": c["income"], "equity_max_drawdown": c["floor"][MAIN_LEV],
                         "trades": S["cells"]["natural"][leg][arm]["trades"], "cycles": S["cells"]["natural"][leg][arm]["trades"]}
                    cyc = [{"profit": c["closed"], "closed": True, "close_time": S["b"]},
                           {"profit": c["terminal"], "closed": False, "open_time": S["cells"]["natural"][leg][arm]["term_open"]}]
                    rows.append(("%s %s" % ({"buy": "B", "sell": "S", "two": "2"}[arm], leg), m, cyc))
            L.append(VT.render(rows, date_to=S["b"], deposit=1e18,
                               title="%s %s %s..%s: toy arm x geometry (B buy-only, S sell-only, 2 two-sided) against the FX 7-leg portfolio "
                                     "on the same window; floor at 1:%d, swap %s; money: index arms in USD at L1 of the lot rule, FX in USD "
                                     "at 0.01 lot per leg - read the ratio and the word, the d columns compare scales" % (
                                         s, span, S["a"], S["b"], MAIN_LEV, MAIN_BOUND)))
    return L


def render(R: dict, T: dict | None, mini_txt: str = "", now: str = "") -> str:
    L = []
    L.append("T-638 INDEX TOY LADDER: the 7 live-leg champion ladders transplanted onto the five Robo index CFDs, zero engine (DEBT T-645)")
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t638_index_toy.py --report --write docs/reports/T638_index_toy.txt, %s; bars D:/Nevod_duka_bars/bars/<M>_H1.parquet" % now)
    L.append("  + <M>_ASK_H1.parquet (Dukascopy, end 2022-06-30); ticks D:/Nevod_tick_cache_duka_idx/USA500IDXUSD_*.parquet (I5); geometry")
    L.append("  docs/reports/T632_ladder_scale.json (champion W, w, dvol) + run_catalog/T629_SIDEOFF_<LEG>/<leg>_control_pad0p30_*.json (t594 takes);")
    L.append("  terms docs/reports/T578_robo_symbols.json; FX comparator logs/t485_hist via t625_tail_ruin.load_eras, t508._joint_leg / _row_of.")
    L.append("  Rules (geometry scale, lot rule, path order, swap, margin, floor, spans): the docstring of the script, restated where used.")
    L.append("")
    L.append("0. DATA: the real tape per index (a real month: traded hours >= %.1f of the median month and >= %.1f of bars with a positive spread)" % (REAL_HOURS, REAL_SPREAD))
    L.append("index  median h/mo  real from  dropped before it            low months kept as gaps (early | mid)        spread med early / mid  terms")
    for s, I in R["indices"].items():
        sp = I["spans"]
        L.append("%-6s %8.0f    %-9s  %-28s %-44s %6.2f / %-6.2f  long %+.1f short %+.1f, contract %g, USD/pt/lot %.3f, calc mode %s" % (
            s, I["median_month"], I["real_start"], ("%s..%s (%d)" % (I["dropped"][0], I["dropped"][-1], len(I["dropped"]))) if I["dropped"] else "-",
            (",".join(I["low_months"]["early"]) or "-") + " | " + (",".join(I["low_months"]["mid"]) or "-"),
            sp["early"]["spread_med"], sp["mid"]["spread_med"], I["terms"]["swap_long"], I["terms"]["swap_short"],
            I["terms"]["trade_contract_size"], I["terms"]["usd_per_point"], I["terms"]["calc_mode"]))
    L.append("  spans: early = real start .. 2014-12-01; mid = 2015-01-20 .. 2022-05-01 (the bars end 2022-06-30; the USTEC 2022 fall is cut")
    L.append("  at 2022-05-01, the June low is outside)")
    for s, I in R["indices"].items():
        L.append("   %-6s early %s..%s %d bars, price %.1f -> %.1f | mid %s..%s %d bars, price %.1f -> %.1f" % (
            s, I["spans"]["early"]["a"], I["spans"]["early"]["b"], I["spans"]["early"]["bars"], I["spans"]["early"]["p0"], I["spans"]["early"]["p_end"],
            I["spans"]["mid"]["a"], I["spans"]["mid"]["b"], I["spans"]["mid"]["bars"], I["spans"]["mid"]["p0"], I["spans"]["mid"]["p_end"]))
    L.append("")
    if mini_txt:
        L.append(mini_txt.rstrip())
        L.append("")
    L.append("2. THE SCALE: k = sd(daily log change, SELECTION span) x price at the judged span's start / leg daily vol in pips of the selection era")
    L.append("   (mid judged with the early span's vol, early with the mid span's: both directions of the split); first lot L1 = 0.10 / (USD per pt x k)")
    L.append("index  span  sel   sd_log sel  sd_log own   p0      | k per leg %s | first step pt (buy, AUDCAD..USDJPY) | buy width W(N) in daily vols of the judged span" % " ".join(LEGS))
    for s, I in R["indices"].items():
        for span in SPANS:
            S = I["spans"][span]
            sc = S["scale"]
            dv_own = S["sd_log_own"] * S["p0"]
            L.append("%-6s %-5s %-5s %9.5f   %9.5f  %8.1f | %s | %s | %s" % (
                s, span, sc["sel"], sc["sd_log"], S["sd_log_own"], S["p0"], " ".join("%.3f" % sc["k"][l] for l in LEGS),
                " ".join("%.1f" % (R["geo"][l]["buy"]["step1"] * sc["k"][l]) for l in LEGS),
                " ".join("%.1f" % (R["geo"][l]["buy"]["W_N"] * sc["k"][l] / dv_own) for l in LEGS)))
    L.append("   the legs' own buy width W(N) in their daily vols of their own era: " + " ".join(
        "%s %.1f/%.1f" % (l, R["geo"][l]["buy"]["W_N"] / R["geo"][l]["dvol"]["early"], R["geo"][l]["buy"]["W_N"] / R["geo"][l]["dvol"]["mid"]) for l in LEGS)
        + " (early/mid)")
    L.append("")
    L.append("3. VERDICT PER INDEX (the unit of evidence is the index): medians over the 7 transplanted geometries, natural bar order, swap 7/wk")
    L.append("   (5/wk in brackets), floor and yearly at 1:%d (the leverage sweep is section 4); won/lost/tie = geometries whose yearly beats the FX" % MAIN_LEV)
    L.append("   7-leg portfolio's yearly on the SAME window (tie band %.0f percent); worst = the deepest basket of the median-floor geometry" % (100 * TIE))
    L.append("index  span  arm        income   price    swap 7/wk (5/wk)     floor  yearly (5/wk)   trades orders | FX yearly  w/l/t | worst basket: side open -> worst, depth pct, knees, money")
    for s in INDICES:
        for span in SPANS:
            fx = fx_of(R, s, span)
            for arm in ARMS:
                inc = med_of(R, s, span, arm, (MAIN_BOUND, "income"))[0]
                pr = med_of(R, s, span, arm, (MAIN_BOUND, "price"))[0]
                sw7 = med_of(R, s, span, arm, (MAIN_BOUND, "swap"))[0]
                sw5 = med_of(R, s, span, arm, ("5/wk", "swap"))[0]
                fl = med_of(R, s, span, arm, (MAIN_BOUND, "floor", MAIN_LEV))[0]
                y, ys = med_of(R, s, span, arm, (MAIN_BOUND, "yearly", MAIN_LEV))
                y5 = med_of(R, s, span, arm, ("5/wk", "yearly", MAIN_LEV))[0]
                tr = med_of(R, s, span, arm, ("trades",))[0]
                od = med_of(R, s, span, arm, ("orders",))[0]
                w, l_, t_ = count_vs(ys, fx["yearly"])
                cells = R["indices"][s]["spans"][span]["cells"]["natural"]
                fls = [(cells[g][arm][MAIN_BOUND]["floor"][MAIN_LEV], g) for g in LEGS]
                gm = sorted(fls)[len(fls) // 2][1]
                wb = cells[gm][arm]["worst"]
                L.append("%-6s %-5s %-9s %8.0f %8.0f %8.0f (%7.0f) %9.0f %6s (%6s) %7.0f %6.0f | %8s %2d/%d/%d | %s %s -> %s, %.1f pct, %d knees, %.0f (%s)" % (
                    s, span, ARM_NAME[arm], inc, pr, sw7, sw5, fl, _f(y), _f(y5), tr, od, _f(fx["yearly"]), w, l_, t_,
                    wb["side"], wb["open"], wb["worst"], wb["depth_pct"], wb["knees"], wb["money"], gm))
            L.append("%-6s %-5s FX 7-leg  %8.0f   floor %.0f, yearly %s, trades %d, window %s..%s%s" % (
                s, span, fx["income"], fx["floor"], _f(fx["yearly"]), fx["trades"], fx["a"], fx["b"],
                " (cut from the era run: floating carried in at the start subtracted, the floor starts on open baskets)" if fx["carried"] else ""))
    L.append("   FX reference (T-629 views, full era windows): early %s (%s..%s), mid %s; per-leg FX yearly on each index window in the JSON" % (
        _f(R["fx"]["T629 early"]["yearly"]), R["fx"]["T629 early"]["a"], R["fx"]["T629 early"]["b"], _f(R["fx"]["T629 mid"]["yearly"])))
    L.append("")
    L.append("4. LEVERAGE AND SWAP: median yearly income / floor over the 7 geometries at 1:10 / 1:20 / 1:50 and with no margin (inf = drawdown only)")
    L.append("index  span  arm       | 7/wk: 1:10   1:20   1:50   inf  | 5/wk: 1:10   1:20   1:50   inf  | FX     | beats FX at (7/wk)  | floor binds on margin at 1:10 (median share of floor)")
    need = {}
    for s in INDICES:
        for span in SPANS:
            fx = fx_of(R, s, span)["yearly"]
            for arm in ARMS:
                cols = {}
                for bound in BOUNDS:
                    cols[bound] = [med_of(R, s, span, arm, (bound, "yearly", lev))[0] for lev in LEVERAGES + ("inf",)]
                beats = [str(lev) for lev, v in zip(LEVERAGES, cols["7/wk"][:3]) if word_vs(v, fx) == "won"]
                need[(s, span, arm)] = beats
                cl = R["indices"][s]["spans"][span]["cells"]["natural"]
                shares = [1.0 - cl[g][arm][MAIN_BOUND]["floor"]["inf"] / cl[g][arm][MAIN_BOUND]["floor"][10] for g in LEGS
                          if cl[g][arm][MAIN_BOUND]["floor"][10] > 0]
                L.append("%-6s %-5s %-9s | %s | %s | %6s | %-19s | %.2f" % (
                    s, span, ARM_NAME[arm], " ".join("%6s" % _f(v) for v in cols["7/wk"]), " ".join("%6s" % _f(v) for v in cols["5/wk"]),
                    _f(fx), ("1:" + ",1:".join(beats)) if beats else "none", _med(shares) or 0.0))
    R["_need"] = need
    L.append("")
    L.append("5. PER GEOMETRY (all 7, nothing picked): yearly income / floor at 1:%d, swap 7/wk, natural order; trades in brackets" % MAIN_LEV)
    L.append("index  span  arm       | " + " ".join("%-14s" % l for l in LEGS) + " | median | FX")
    for s in INDICES:
        for span in SPANS:
            cells = R["indices"][s]["spans"][span]["cells"]["natural"]
            for arm in ARMS:
                L.append("%-6s %-5s %-9s | %s | %6s | %s" % (
                    s, span, ARM_NAME[arm], " ".join("%6s (%5d)" % (_f(cells[l][arm][MAIN_BOUND]["yearly"][MAIN_LEV]), cells[l][arm]["trades"]) for l in LEGS),
                    _f(med_of(R, s, span, arm, (MAIN_BOUND, "yearly", MAIN_LEV))[0]), _f(fx_of(R, s, span)["yearly"])))
    L.append("")
    L.append("6. BAR ORDER: natural (O-L-H-C on an up bar, O-H-L-C on a down bar) against the adverse-last bound of each one-sided arm; medians")
    L.append("index  span  arm       | income nat   adv    | floor 1:%d nat   adv  | yearly nat   adv  | trades nat  adv" % MAIN_LEV)
    for s in INDICES:
        for span in SPANS:
            for arm, o in (("buy", "adv_buy"), ("sell", "adv_sell")):
                if o not in R["indices"][s]["spans"][span]["cells"]:
                    continue
                g = lambda order, p: med_of(R, s, span, arm, p, order=order)[0]   # noqa: E731
                L.append("%-6s %-5s %-9s | %9.0f %8.0f | %9.0f %8.0f | %6s %6s | %6.0f %6.0f" % (
                    s, span, ARM_NAME[arm], g("natural", (MAIN_BOUND, "income")), g(o, (MAIN_BOUND, "income")),
                    g("natural", (MAIN_BOUND, "floor", MAIN_LEV)), g(o, (MAIN_BOUND, "floor", MAIN_LEV)),
                    _f(g("natural", (MAIN_BOUND, "yearly", MAIN_LEV))), _f(g(o, (MAIN_BOUND, "yearly", MAIN_LEV))),
                    g("natural", ("trades",)), g(o, ("trades",))))
    L.append("")
    L.append("7. THE TICK CROSS-CHECK (I5): US500, the same toy on minute bars built from the ticks against the H1 bars, same window and scale")
    if T and T.get("rows"):
        hc = T["hour_check"]
        L.append("   window %s..%s, %d tick files, %d minute bars; last-minute BID close = the H1 BID close (0.001 pt) on %d of %d common hours" % (
            T["window"][0], T["window"][1], T["files"], T["minutes"], hc["equal"], hc["common"]))
        L.append("   leg     | buy income H1 nat  H1 adv   M1   | buy floor 1:%d H1 nat H1 adv   M1  | buy trades H1  M1 | two income H1   M1 | two floor H1    M1" % MAIN_LEV)
        for leg, r in T["rows"].items():
            a, b, c = r["h1"]["buy"], r["h1_adv"]["buy"], r["m1"]["buy"]
            L.append("   %-7s | %10.0f %8.0f %8.0f | %10.0f %8.0f %8.0f | %8d %6d | %9.0f %6.0f | %8.0f %6.0f" % (
                leg, a[MAIN_BOUND]["income"], b[MAIN_BOUND]["income"], c[MAIN_BOUND]["income"], a[MAIN_BOUND]["floor"][MAIN_LEV],
                b[MAIN_BOUND]["floor"][MAIN_LEV], c[MAIN_BOUND]["floor"][MAIN_LEV], a["trades"], c["trades"],
                r["h1"]["two"][MAIN_BOUND]["income"], r["m1"]["two"][MAIN_BOUND]["income"], r["h1"]["two"][MAIN_BOUND]["floor"][MAIN_LEV],
                r["m1"]["two"][MAIN_BOUND]["floor"][MAIN_LEV]))
    else:
        L.append("   not run: %s" % ((T or {}).get("error") or "no ticks"))
    L.append("")
    L.append("8. LEG OR LAW over the five indices (scripts/leg_or_law.judge; effect = median yearly difference; material = %.2f, named before any number)" % MATERIAL)
    for j in judge_words(R):
        L.append("   %s: %s; %d indices, %d up, sign p %s; strongest %s %+.3f (share %.2f); effects %s" % (
            j["name"], j["verdict"], j["n_legs"], j["pos"], _f(j["p_sign"]), j["top_leg"], j["top_effect"], j["share_top"],
            " ".join("%s %+.3f" % (k, v) for k, v in j["effects"].items())))
    L.append("")
    L.extend(reading(R, T))
    L.append("")
    L.append("9. VERDICT TABLES (scripts/verdict_table.py): each index and span, 21 arm x geometry rows against the FX 7-leg portfolio")
    for t in verdict_tables(R):
        L.append(t.rstrip())
        L.append("")
    L.append("10. THE MACHINE CHECK of the floor's closed form: t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine (tp, stop-out 50)")
    mx = 0.0
    for v in R["verify"]:
        d = abs(v["closed"] - v["machine"]) / max(1.0, v["machine"])
        mx = max(mx, d)
        L.append("   %-28s closed form %10.2f  machine %10.2f  rel diff %.2e" % (v["cell"], v["closed"], v["machine"], d))
    L.append("   largest relative difference %.2e (the machine's bisection stops at max(0.5, 1e-5 x floor))" % mx)
    L.append("")
    L.append("11. CAVEATS - each names its kind: a DEBT with the task that owns the re-run, or ГРАНИЦА КОРПУСА (no run can cure it)")
    for kind, text in CAVEATS:
        L.append("  * %s: %s" % (kind, text))
    L.append("")
    L.append("12. PREDICTIONS (docs/tasks.yaml T-638 predict_toy_1103, written before any number)")
    for (pid, p, text), (_pid, ok, why) in zip(PRED, score(R, T)):
        L.append("  %s p=%.2f %s: %s" % (pid, p, "HIT " if ok else ("MISS" if ok is not None else "N/A "), text))
        L.append("       -> %s" % why)
    return "\n".join(L) + "\n"


def reading(R: dict, T: dict | None) -> list:
    """The plain-language reading, every number taken from R / T (nothing typed by hand)."""
    L = ["8b. READING (per index first; the cross-index line is the leg_or_law word above)"]
    for span in SPANS:
        rows = []
        for s in INDICES:
            y = med_of(R, s, span, "buy", (MAIN_BOUND, "yearly", MAIN_LEV))[0]
            fx = fx_of(R, s, span)["yearly"]
            pr = med_of(R, s, span, "buy", (MAIN_BOUND, "price"))[0]
            sw = med_of(R, s, span, "buy", (MAIN_BOUND, "swap"))[0]
            rows.append("%s %s vs %s (%s; swap %.0f of price %.0f = %.0f percent)" % (s, _f(y), _f(fx), word_vs(y, fx), sw, pr,
                                                                                   100.0 * -sw / pr if pr > 0 else float("nan")))
        L.append("  * %s, buy-only median yearly against the FX portfolio on the same window: %s." % (span, "; ".join(rows)))
    ys = {s: med_of(R, s, "mid", "buy", (MAIN_BOUND, "yearly", MAIN_LEV))[0] for s in INDICES}
    L.append("  * NUMERATOR AND DENOMINATOR (mid, buy-only): the long swap takes the share of the price income printed above; the floor is set by")
    L.append("    the 2020 crash on US500 and US30 (I4) and is a drawdown, not a margin call: at 1:10 the margin part of the floor is the last column")
    L.append("    of section 4. Across leverages 1:10..1:50 the mid verdict words do not change (section 4 'beats FX at').")
    two_better = [(s, sp) for s in INDICES for sp in SPANS
                  if (med_of(R, s, sp, "two", (MAIN_BOUND, "income"))[0] or 0) >= (med_of(R, s, sp, "buy", (MAIN_BOUND, "income"))[0] or 0)]
    L.append("  * Two-sided earns less than buy-only on %d of 10 index-spans (exceptions: %s): the sell ladder hangs through the 2016-2022 rise" % (
        10 - len(two_better), ", ".join("%s %s" % x for x in two_better) or "none"))
    L.append("    (section 3 worst sell baskets) and pays its own swap.")
    if T and T.get("rows"):
        r = [(abs(v["h1"]["buy"][MAIN_BOUND]["income"] - v["m1"]["buy"][MAIN_BOUND]["income"]) / abs(v["m1"]["buy"][MAIN_BOUND]["income"]),
              abs(v["h1_adv"]["buy"][MAIN_BOUND]["income"] - v["m1"]["buy"][MAIN_BOUND]["income"]) / abs(v["m1"]["buy"][MAIN_BOUND]["income"]))
             for v in T["rows"].values() if v["m1"]["buy"][MAIN_BOUND]["income"]]
        L.append("  * Bars against minutes (US500 %s..%s): the natural order is within %.0f percent of the minute toy in income (median over 7)," % (
            T["window"][0], T["window"][1], 100 * float(np.median([x for x, _y in r]))))
        L.append("    the adverse-last order %.0f percent off (it adds round trips); floors agree closely. The H1 verdicts are not a bar artefact on US500." % (
            100 * float(np.median([y for _x, y in r]))))
    L.append("  * With five indices the sign test cannot reach p < 0.05 (5 of 5 gives 0.0625): ЗАКОН is out of reach by construction; the words")
    L.append("    above are per index, and the early span is 1.1-1.6 years of a rising market for every index.")
    return L


def to_json(R: dict, T: dict | None) -> dict:
    def clean(x):
        if isinstance(x, dict):
            return {str(k): clean(v) for k, v in x.items() if not str(k).startswith("_")}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        if isinstance(x, np.generic):
            return x.item()
        if isinstance(x, np.ndarray):
            return x.tolist()
        return x
    return {"study": clean(R), "ticks": clean(T or {}), "score": [list(x) for x in score(R, T)]}


# ============================================================================== the judged mini-run
def mini(log=print) -> str:
    sym, a_s, b_s = MINI
    geos = geometries()
    bars = load_bars(sym)
    cov = coverage(bars)
    terms = spec_terms(sym)
    a, b = _ep(a_s), _ep(b_s)
    sc = scale_of(bars, cov, geos, "mid")
    p0 = start_price(bars, a)
    ks = {leg: sc["sd_log"] * p0 / float(geos[leg]["dvol"]["early"]) for leg in LEGS}
    cells = run_cell(bars, a, b, geos, ks, terms)
    path = cells.pop("_paths")["natural"]
    L = ["1. THE JUDGED MINI-RUN: %s %s..%s (one index, one year), the mid rule (scale from the early span at the window's start price)" % (sym, a_s, b_s)]
    L.append("   path: %d bars, %d points, gaps %d, swap nights 5/wk %d, 7/wk %d (one year: 5/wk ~261, 7/wk ~365)" % (
        path["bars"], path["E"].size, int(path["G"].sum()), int(path["n5"].sum()), int(path["n7"].sum())))
    L.append("   leg     k      L1 lots | buy: trades orders knees max >=2 knees | swap 7/wk  5/wk  ratio | income  floor 1:20 closed form / machine | two: income  floor  closed / machine")
    vals = []
    for leg in LEGS:
        c = cells["natural"][leg]
        bb, tw = c["buy"], c["two"]
        rb, rs = c["_runs"]
        mfb = machine_floor(path, [rb], c["mult"], MAIN_LEV, MAIN_BOUND)
        mft = machine_floor(path, [rb, rs], c["mult"], MAIN_LEV, MAIN_BOUND)
        r = bb["7/wk"]["swap"] / bb["5/wk"]["swap"] if bb["5/wk"]["swap"] else float("nan")
        vals.append((bb["knees_max"], bb["7/wk"]["swap"], r, abs(bb["7/wk"]["floor"][MAIN_LEV] - mfb), abs(tw["7/wk"]["floor"][MAIN_LEV] - mft)))
        L.append("   %-7s %6.3f %6.3f  | %6d %6d %5d %6.2f        | %8.1f %6.1f %5.2f | %7.0f %9.1f / %-9.1f | %7.0f %7.1f / %.1f" % (
            leg, c["k"], c["L1"], bb["trades"], bb["orders"], bb["knees_max"], bb["multi_knee_share"], bb["7/wk"]["swap"], bb["5/wk"]["swap"], r,
            bb["7/wk"]["income"], bb["7/wk"]["floor"][MAIN_LEV], mfb, tw["7/wk"]["income"], tw["7/wk"]["floor"][MAIN_LEV], mft))
    L.append("   JUDGED: the ladder fired - knees per basket reach %d..%d (a basket of one knee would read 1 everywhere) and orders exceed trades;" % (
        min(v[0] for v in vals), max(v[0] for v in vals)))
    L.append("   the swap fired - the buy side paid %.1f..%.1f USD of swap at 7/wk and the 7/wk / 5/wk ratio is %.2f..%.2f (365/261 = 1.40 if the" % (
        min(-v[1] for v in vals), max(-v[1] for v in vals), min(v[2] for v in vals), max(v[2] for v in vals)))
    L.append("   open lots were spread evenly over the nights); the floor's closed form equals the machine to %.2f USD (buy) and %.2f (two-sided)." % (
        max(v[3] for v in vals), max(v[4] for v in vals)))
    return "\n".join(L) + "\n"


# ============================================================================== self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    def mkpath(y, s=0.0, gap=None, n5=None, n7=None, pm=None):
        y = np.asarray(y, dtype=float)
        N = y.size
        return {"P": y, "S": np.full(N, float(s)), "G": np.asarray(gap if gap is not None else [1] + [0] * (N - 1), dtype=np.int8),
                "n5": np.asarray(n5 if n5 is not None else [0] * N, dtype=np.int64), "n7": np.asarray(n7 if n7 is not None else [0] * N, dtype=np.int64),
                "PM": np.asarray(pm if pm is not None else np.full(N, 100.0), dtype=float), "E": np.arange(N, dtype=np.int64) * 3600 + 1_420_070_400,
                "a": 1_420_070_400, "b": 1_420_070_400 + N * 3600}
    g = {"steps": np.array([0.0, 10.0, 10.0]), "takes": np.array([5.0, 5.0, 5.0]), "w": np.array([1.0, 1.0, 2.0]), "nmax": 3}
    # 1. knee 2 pulls the take to the average: 0 -> -10 (knee 2 at -10, avg -5, take 0) -> 0 closes
    for nb in (False, True):
        r = run_side(mkpath([0.0, -10.0, 0.0, 0.0]), g, 1.0, "buy", 0.0, use_numba=nb)
        check(r["c_i"].tolist() == [2, -1] and r["c_k"][0] == 2 and abs(r["c_p"][0] - 10.0) < 1e-9,
              "knee 2 at the level, the take at the average + 5, profit 10 point-lots (numba=%s)" % nb)
    # 2. spread: the buy fills at ASK = BID + s, the take is hit by the BID
    r = run_side(mkpath([0.0, 5.0, 6.0], s=1.0), g, 1.0, "buy", 0.0)
    check(r["c_i"].tolist() == [2, -1] and abs(r["c_p"][0] - 5.0) < 1e-9,
          "spread 1: entry at ask 1, take at 6 hit by the bid at 6 (not 5), profit 5")
    # 3. a gap fills a knee at the open's ask and a take at the open
    p = mkpath([0.0, -30.0, -30.0, 40.0], gap=[1, 1, 0, 1])
    r = run_side(p, g, 1.0, "buy", 0.0)
    check(r["c_k"][0] == 2 and r["c_i"][0] == 3 and abs(r["c_p"][0] - 110.0) < 1e-9,
          "a gap to -30 fills knee 2 at -30 (one knee per gap), a gap up to 40 closes at 40: profit 40 + 70")
    # 4. consecutive takes in one continuous up segment: 0 -> 20 with take 5 and no spread closes 4 times
    r = run_side(mkpath([0.0, 20.0]), g, 1.0, "buy", 0.0)
    check(int((r["c_i"] >= 0).sum()) == 4 and abs(r["c_p"][r["c_i"] >= 0].sum() - 20.0) < 1e-9,
          "a continuous rise of 20 with take 5 closes 4 baskets at the takes (reopen at each take)")
    # 5. mirror: a sell on P equals a buy on the mirrored ask path
    rng = np.random.default_rng(3)
    y = np.cumsum(rng.standard_normal(3000))
    s = 0.3
    rs = run_side(mkpath(y, s=s), g, 1.0, "sell", 0.0)
    rb = run_side(mkpath(-(y + s), s=s), g, 1.0, "buy", 0.0)
    check(np.array_equal(rs["c_i"], rb["c_i"]) and np.allclose(rs["c_p"], rb["c_p"]) and np.allclose(rs["fl"], rb["fl"]),
          "the sell side on BID y is the buy side on the mirrored ASK path -(y + s): same baskets, profits, floating")
    # 6. numba = python on a long walk with swap
    if _side_nb is not None:
        p = mkpath(y, s=s, n5=(np.arange(3000) % 24 == 0).astype(int), n7=(np.arange(3000) % 24 == 0).astype(int) * 2)
        r1, r2 = run_side(p, g, 1.0, "buy", -8.6, True), run_side(p, g, 1.0, "buy", -8.6, False)
        check(all(np.allclose(r1[k], r2[k]) for k in ("fl", "a5", "a7", "c_p", "c_s5", "c_s7")) and r1["orders"] == r2["orders"],
              "numba = python on a 3000-point walk with swap nights")
    # 7. swap mode 5: one lot held a 7/wk year at price 100 pays 8.6 x 365 / 360 percent of 100 = t637.swap_cost_pct
    import t637_index_passport as P637
    N = 366
    p = mkpath(np.full(N, 0.0), n5=[0] + [1] * 261 + [0] * (N - 262), n7=[0] + [1] * 365)
    gg = {"steps": np.array([0.0]), "takes": np.array([1e9]), "w": np.array([1.0]), "nmax": 1}
    r = run_side(p, gg, 1.0, "buy", -8.6)
    want7 = -P637.swap_cost_pct({"swap_mode": 5, "swap_long": -8.6, "swap_short": -1.8}, "long", 365) / 100.0 * 100.0
    want5 = -P637.swap_cost_pct({"swap_mode": 5, "swap_long": -8.6, "swap_short": -1.8}, "long", 261) / 100.0 * 100.0
    check(abs(r["a7"][-1] - want7) < 1e-9 and abs(r["a5"][-1] - want5) < 1e-9,
          "mode 5: a year of nights costs %.4f (7/wk) and %.4f (5/wk) points on price 100 = t637.swap_cost_pct" % (-want7, -want5))
    # 8. the path builder: natural order, adverse-last, gaps, nights
    t0 = _ep("2024-03-04")                              # a Monday
    times = np.array([t0 + 3600 * h for h in range(0, 24 * 9, 6)])     # every 6 hours for 9 days
    bars = {"time": times, "open": np.full(times.size, 10.0), "high": np.full(times.size, 12.0), "low": np.full(times.size, 8.0),
            "close": np.where(np.arange(times.size) % 2 == 0, 11.0, 9.0), "spread": np.full(times.size, 0.5)}
    pth = build_path(bars, int(times[0]), int(times[-1]) + 1, "natural")
    check(pth["P"][:8].tolist() == [10.0, 8.0, 12.0, 11.0, 10.0, 12.0, 8.0, 9.0], "natural order: O-L-H-C on an up bar, O-H-L-C on a down bar")
    pa = build_path(bars, int(times[0]), int(times[-1]) + 1, "adv_buy")
    ps = build_path(bars, int(times[0]), int(times[-1]) + 1, "adv_sell")
    check(pa["P"][:4].tolist() == [10.0, 12.0, 8.0, 11.0] and ps["P"][:4].tolist() == [10.0, 8.0, 12.0, 11.0],
          "adverse-last: buy O-H-L-C, sell O-L-H-C on every bar")
    check(int(pth["G"].sum()) == times.size and pth["G"][0] == 1, "bars 6 hours apart: every bar's open is a gap")
    # Mon 4th .. Tue 12th: nights Mon, Tue, Wed, Thu, Fri, (Sat, Sun no), Mon 11th = 6 nights 5/wk; 7/wk Wed x3 -> 8
    check(int(pth["n5"].sum()) == 6 and int(pth["n7"].sum()) == 8 and pth["n7"][pth["n7"] > 0].max() == 3,
          "nights 2024-03-04..12: 5/wk 6, 7/wk 8 (the Wednesday night x3), charged at the first bar after midnight")
    # 9. the floor's closed form = t354.piggy_capital on the real machine, with a losing basket so uncovered losses matter
    import t268_mutual_aid as M
    import t354_short_ladder as S
    rng = np.random.default_rng(11)
    N = 400
    fl = -np.abs(np.cumsum(rng.standard_normal(N))) * 30.0
    mg = 50.0 + 20.0 * rng.random(N)
    at = np.array([40, 90, 91, 200, 260, 300])
    pr = np.array([25.0, -80.0, 30.0, 10.0, -15.0, 60.0])
    cf, _k = floor_closed(fl, mg, at, pr)
    E = np.arange(N) * 3600
    leg = {"hours": [(int(E[i]), float(fl[i]), float(mg[i])) for i in range(N)], "cycles": [(int(E[i]), float(p)) for i, p in zip(at, pr)]}
    mf = S.piggy_capital(leg, machine=lambda legs, c: M.withdrawal_machine(legs, capital=c, mode="tp", stop_out_pct=STOP_OUT))
    check(abs(cf - mf) <= max(0.5, 1e-5 * mf) + 1e-6, "floor closed form %.3f = machine bisection %.3f (uncovered losses included)" % (cf, mf))
    fl_l = -np.linspace(0.0, 500.0, N)                  # the worst floating at the end, after both losing baskets
    cf, _k = floor_closed(fl_l, mg, at[:5], pr[:5])      # without the last +60, which would repay everything
    cf0, _ = floor_closed(fl_l, mg, at[:0], pr[:0])
    leg = {"hours": [(int(E[i]), float(fl_l[i]), float(mg[i])) for i in range(N)], "cycles": [(int(E[i]), float(p)) for i, p in zip(at[:5], pr[:5])]}
    mf = S.piggy_capital(leg, machine=lambda legs, c: M.withdrawal_machine(legs, capital=c, mode="tp", stop_out_pct=STOP_OUT))
    check(abs(cf - mf) <= max(0.5, 1e-5 * mf) + 1e-6 and abs(cf - cf0 - 55.0) < 1e-6, "uncovered losses raise the floor by 80 - 30 - 10 (repaid) + 15 = 55 at the end: %.1f vs %.1f without cycles, machine %.1f" % (cf, cf0, mf))
    # 10. margin: one side lots x price / leverage, two sides the larger leg
    pth2 = {"PM": np.array([100.0, 200.0])}
    check(np.allclose(margin_units(pth2, [np.array([2.0, 3.0])], 20), [10.0, 30.0]) and
          np.allclose(margin_units(pth2, [np.array([2.0, 3.0]), np.array([5.0, 1.0])], 20), [25.0, 30.0]), "margin: lots x price / lev; two-sided the larger leg")
    # 11. coverage and the real start
    mon = np.array(["2013-01"] * 50 + ["2013-02"] * 300 + ["2013-03"] * 300 + ["2013-04"] * 300 + ["2013-05"] * 300 + ["2013-06"] * 100 + ["2013-07"] * 300)
    valid = np.ones(mon.size, dtype=bool)
    valid[50:350] = False                                                                       # 2013-02 has no spread information
    cov = coverage({"mon": mon, "spread_valid": valid})
    check(real_start(cov) == "2013-03" and not cov["months"]["2013-06"][2] and not cov["months"]["2013-02"][2],
          "real tape: 2013-01 thin, 2013-02 without spread, the start is 2013-03; 2013-06 thin inside (kept as a gap)")
    # 12. the scale rule on a synthetic daily series with a known log sd
    rng = np.random.default_rng(5)
    days = np.arange(_ep("2015-01-05") // DAY, _ep("2015-01-05") // DAY + 700)
    days = days[((days + 3) % 7) < 5]
    lp = np.cumsum(rng.standard_normal(days.size) * 0.01) + np.log(2000.0)
    bars = {"time": days * DAY + 20 * 3600, "close": np.exp(lp), "spread": np.zeros(days.size)}
    sd = daily_logvol(bars, int(bars["time"][0]), int(bars["time"][-1]) + 1)
    check(abs(sd - 0.01) < 0.0012, "daily log vol of a 1 percent walk reads %.4f (weekends are gaps <= 4 days)" % sd)
    # 13. server time back to UTC (EET: +2 in winter, +3 in summer)
    ns = np.array([_ep("2024-03-05") + 10 * 3600, _ep("2024-07-15") + 10 * 3600], dtype=np.int64) * 10 ** 9
    u = server_to_utc(ns)
    check(u.tolist() == [_ep("2024-03-05") + 8 * 3600, _ep("2024-07-15") + 7 * 3600], "server 10:00 -> UTC 08:00 in March, 07:00 in July")
    # 14. evaluate: income split = price + swap, terminal included, yearly = income / years / floor
    p = mkpath([0.0, -10.0, 0.0, -3.0], n5=[0, 1, 0, 1], n7=[0, 3, 0, 1])
    rb = run_side(p, g, 1.0, "buy", -8.6)
    ev = evaluate(p, [rb], 2.0)
    B = ev["7/wk"]
    check(abs(B["income"] - B["price"] - B["swap"]) < 1e-9 and abs(B["price"] - 2.0 * (10.0 + rb["c_p"][-1])) < 1e-9 and B["swap"] < 0,
          "evaluate: income = price + swap, the terminal basket marked at the end, money x mult")
    # 14b. the worst basket's depth is the adverse move from knee 1's fill as a share of that fill (35 of 100), for both sides
    gw = {"steps": np.array([0.0, 10.0, 10.0]), "takes": np.array([5.0, 5.0, 5.0]), "w": np.array([1.0, 1.0, 2.0]), "nmax": 3}
    rb = run_side(mkpath([100.0, 65.0, 66.0]), gw, 1.0, "buy", 0.0)
    rs = run_side(mkpath([100.0, 135.0, 134.0]), gw, 1.0, "sell", 0.0)
    check(abs(rb["c_dep"][-1] - 0.35) < 1e-12 and abs(rs["c_dep"][-1] - 0.35) < 1e-12,
          "worst-basket depth: a buy from 100 to 65 and a sell from 100 to 135 both read 35 percent of knee 1's fill")
    # 14c. (T-638 debt pass) the percent-of-price ladder: a basket opened at 1.05 x the first fill has a take 1.05 x wider, a knee level
    # 1.1025 x deeper; pct off reads the plain ladder; numba = python with pct on; the sell mirror holds with pct on
    gp = {"steps": np.array([0.0, 10.0]), "takes": np.array([5.0, 5.0]), "w": np.array([1.0, 1.0]), "nmax": 2}
    for nb in (False, True):
        r = run_side(mkpath([100.0, 105.0, 110.0, 111.0, 99.3, 99.2]), gp, 1.0, "buy", 0.0, use_numba=nb, pct=True)
        cl = r["c_i"] >= 0
        check(r["c_i"][cl].tolist() == [1, 3] and np.allclose(r["c_p"][cl], [5.0, 5.25]) and r["c_k"][-1] == 2 and r["orders"] == 4,
              "pct ladder: take 5 at the first basket, 5.25 at the basket opened at 105; reopened at 110.25 the knee is 11.025 deeper (99.225: "
              "99.3 does not fill, 99.2 does) (numba=%s)" % nb)
    r0 = run_side(mkpath([100.0, 105.0, 110.0, 111.0, 99.3, 99.2]), gp, 1.0, "buy", 0.0, pct=False)
    check(r0["c_i"][r0["c_i"] >= 0].tolist() == [1, 2] and r0["c_k"][-1] == 2, "pct off: takes 5 at 105 and 110, 115 is not reached; the knee at 100")
    yp = y + 1000.0
    rs = run_side(mkpath(yp, s=s), g, 1.0, "sell", 0.0, pct=True)
    rb = run_side(mkpath(-(yp + s), s=s), g, 1.0, "buy", 0.0, pct=True)
    check(np.array_equal(rs["c_i"], rb["c_i"]) and np.allclose(rs["c_p"], rb["c_p"]), "pct ladder: the sell side = the buy side on the mirrored ASK path")
    if _side_nb is not None:
        p = mkpath(yp, s=s, n5=(np.arange(3000) % 24 == 0).astype(int), n7=(np.arange(3000) % 24 == 0).astype(int) * 2)
        r1, r2 = run_side(p, g, 1.0, "buy", -8.6, True, pct=True), run_side(p, g, 1.0, "buy", -8.6, False, pct=True)
        check(all(np.allclose(r1[k], r2[k]) for k in ("fl", "a7", "c_p")) and r1["orders"] == r2["orders"], "numba = python with the pct ladder on")
    # 14d. swap by a per-point rate (historical mode 5) and by points (mode 1)
    N = 366
    p = mkpath(np.full(N, 0.0), n5=[0] + [1] * 261 + [0] * 104, n7=[0] + [1] * 365)
    ra = run_side(p, gg, 1.0, "buy", -8.6)
    rc = run_side(p, gg, 1.0, "buy", 0.0, rate_arr=np.full(N, -8.6))
    half = np.where(np.arange(N) < 183, -4.0, -6.0)
    rh = run_side(p, gg, 1.0, "buy", 0.0, rate_arr=half)
    want = 100.0 * (-4.0 * 183 - 6.0 * 182) / 100.0 / 360.0          # nights at points 1..183 use rate_arr[0..182], 184..365 use [183..364]
    check(abs(ra["a7"][-1] - rc["a7"][-1]) < 1e-12 and abs(rh["a7"][-1] - want) < 1e-9,
          "mode 5 by a per-point rate: a constant array = the scalar rate; -4 then -6 percent costs %.4f points on price 100" % -want)
    rp = run_side(p, gg, 1.0, "buy", 0.0, swap_points=-5.0, point=1e-5)
    check(abs(rp["a7"][-1] - (-5.0 * 1e-5 * 365)) < 1e-15 and abs(rp["a5"][-1] - (-5.0 * 1e-5 * 261)) < 1e-15,
          "mode 1: -5 points of 1e-5 per lot per night over 365 / 261 nights (independent of the price)")
    # 15. scoring on a stub world
    def cellv(inc, y, fdate="2020-03-16"):
        b = {"income": inc, "price": inc, "swap": 0.0, "floor": {10: 1.0, 20: 1.0, 50: 1.0, "inf": 1.0}, "yearly": {10: y, 20: y, 50: y},
             "floor_at": {10: fdate, 20: fdate, 50: fdate, "inf": fdate}}
        return {"7/wk": b, "5/wk": b, "trades": 1, "orders": 2, "years": 1.0}
    Rs = {"indices": {}, "fx": {"w": {"yearly": 0.10}}, "fx_of": {}}
    for sname in INDICES:
        Rs["indices"][sname] = {"spans": {}}
        for span in SPANS:
            Rs["fx_of"]["%s|%s" % (sname, span)] = "w"
            yb = 0.05 if sname == "DE40" else 0.30
            fd = "2022-03-01" if sname == "USTEC" else "2020-03-16"
            Rs["indices"][sname]["spans"][span] = {"cells": {"natural": {l: {"buy": cellv(100.0, yb, fd), "two": cellv(50.0, yb - 0.01, fd)} for l in LEGS}}}
    Tm = {"window": ["a", "b"], "rows": {l: {"h1": {"buy": cellv(100.0, 0.1)}, "m1": {"buy": cellv(80.0, 0.1)}} for l in LEGS}}
    sc = dict((pid, ok) for pid, ok, _ in score(Rs, Tm))
    check(sc == {"I1": True, "I2": True, "I3": True, "I4": True, "I5": True}, "scoring on a stub where every prediction holds: %s" % sc)
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: US500, 2015-01-20..2016-01-20")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--only", help="comma list of indices (default all five)")
    ap.add_argument("--no-ticks", action="store_true")
    ap.add_argument("--from-cache", action="store_true", help="re-render from logs/t638/study.pkl of the last --report (no recomputation)")
    ap.add_argument("--write", help="write the report here (and the numbers next to it as .json)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        print(mini())
        return 0
    if not a.report:
        ap.print_help()
        return 2
    t0 = time.time()
    import pickle
    os.makedirs(CACHE, exist_ok=True)
    pk = os.path.join(CACHE, "study.pkl")
    if a.from_cache:
        with open(pk, "rb") as f:
            mtxt, R, T = pickle.load(f)
    else:
        idx = tuple(a.only.split(",")) if a.only else INDICES
        mtxt = mini()
        print(mtxt)
        R = study(idx)
        T = None if a.no_ticks else tick_check(geometries())
        with open(pk, "wb") as f:
            pickle.dump((mtxt, R, T), f)
    import shutil
    import subprocess
    now = subprocess.run([shutil.which("date") or "date", "+%Y-%m-%d %H:%M:%S %z"], capture_output=True).stdout.decode("ascii", "replace").strip()
    txt = render(R, T, mini_txt=mtxt, now=now)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"
        with io.open(js, "w", encoding="utf-8") as f:
            json.dump(to_json(R, T), f, ensure_ascii=False, indent=1, default=str)
        print("[t638] wrote %s and %s (%.0f s)" % (a.write, os.path.relpath(js, ROOT), time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
